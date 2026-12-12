"""
build_quarters.py - STEP 2: turn raw SEC facts into one clean row per quarter.

Reads xbrl_facts (from Step 1) and writes fundamentals_quarterly.

The four problems it solves (see the walkthrough, Step 2):
  1. Different tags for the same thing  -> concept_map, tried in priority order
  2. Cash flow is year-to-date          -> subtract to get single quarters
     and there is no Q4 10-Q            -> Q4 = full year minus 9 months
  3. Restatements                       -> always use the EARLIEST-filed number
  4. Missing totals                     -> handled later in the SQL view

Examples:
    python build_quarters.py --tickers AAPL
    python build_quarters.py --all
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from psycopg2.extras import execute_values

from config import LOG_DIR
from db import connect

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
# Period lengths in days. 52/53-week fiscal years make these a little fuzzy.
DURATION_CLASSES = {
    "Q":  (80, 100),     # one quarter (3 months)
    "H":  (170, 195),    # 6 months year-to-date
    "9M": (260, 285),    # 9 months year-to-date
    "FY": (350, 380),    # full year
}

FLOW_ITEMS = ["revenue", "cost_of_revenue", "gross_profit", "operating_income",
              "interest_expense", "net_income", "eps_diluted", "diluted_shares",
              "cfo", "capex"]
BALANCE_ITEMS = ["cash", "receivables", "inventory", "current_assets",
                 "total_assets", "current_liabilities", "total_liabilities",
                 "long_term_debt", "retained_earnings", "stockholders_equity"]

# You can't subtract these: EPS and average share counts don't add up across quarters.
NON_ADDITIVE = {"eps_diluted", "diluted_shares"}

UNIT_FOR = {"eps_diluted": "USD/shares", "diluted_shares": "shares", "shares_outstanding": "shares"}

# How late an individual number may first appear and still count for a quarter.
# If a number only shows up months later (e.g. as a comparison in next year's
# report), the market didn't have it when the quarter was filed, so we leave it out.
LATE_TOLERANCE = timedelta(days=30)

OUTPUT_COLUMNS = ["cik", "period_end", "filed_date", "form"] + FLOW_ITEMS + BALANCE_ITEMS + [
    "shares_outstanding", "q4_derived"]


@dataclass
class Fact:
    value: float
    filed: date
    accn: str
    form: str


def duration_class(start: date, end: date) -> str | None:
    days = (end - start).days
    for name, (lo, hi) in DURATION_CLASSES.items():
        if lo <= days <= hi:
            return name
    return None


# ---------------------------------------------------------------------------
# Load + organize one company's facts
# ---------------------------------------------------------------------------
def load_concept_map(conn) -> dict[str, list[tuple[str, str]]]:
    """line_item -> [(taxonomy, concept), ...] in priority order."""
    out = defaultdict(list)
    with conn.cursor() as cur:
        cur.execute("SELECT line_item, taxonomy, concept FROM concept_map ORDER BY line_item, priority")
        for item, tax, concept in cur.fetchall():
            out[item].append((tax, concept))
    return out


def load_facts(conn, cik: str):
    """
    Returns {(taxonomy, concept, unit): {(start, end): Fact}} keeping, for every
    period, only the EARLIEST-filed version (problem 3: restatements).
    """
    facts = defaultdict(dict)
    with conn.cursor() as cur:
        cur.execute("""
            SELECT taxonomy, concept, unit, period_start, period_end, value,
                   filed_date, accession_no, form
            FROM xbrl_facts WHERE cik = %s
            ORDER BY filed_date, accession_no
        """, (cik,))
        for tax, concept, unit, start, end, value, filed, accn, form in cur.fetchall():
            key = (start, end)
            bucket = facts[(tax, concept, unit)]
            if key not in bucket:                   # rows come oldest-filed first
                bucket[key] = Fact(float(value), filed, accn, form)
    return facts


def by_priority(facts, concept_map, item):
    """
    For one line item, merge the company's different tags into one series.
    For each period: the EARLIEST-filed number wins, whatever tag it used;
    tag priority only breaks ties between numbers from the same filing date.

    Why: companies switch tags over the years (e.g. SalesRevenueNet before
    2018, RevenueFromContractWithCustomer... after), and a restatement filed
    years later often uses the NEW tag. Ranking by tag first would let that
    later, restated number replace what the market actually saw at the time.
    Returns {(start, end): Fact}
    """
    unit = UNIT_FOR.get(item, "USD")
    merged = {}
    for tax, concept in concept_map.get(item, []):          # priority order
        for key, fact in facts.get((tax, concept, unit), {}).items():
            current = merged.get(key)
            if current is None or fact.filed < current.filed:
                merged[key] = fact
    return merged


# ---------------------------------------------------------------------------
# Single-quarter values (problem 2)
# ---------------------------------------------------------------------------
def single_quarter(periods: dict, end: date, item: str):
    """
    Returns (value, filed_date, derived_from_full_year) for the 3 months ending
    on `end`, or None.

      direct:   a fact covering exactly ~3 months ending on `end`
      derived:  YTD ending on `end` minus YTD ending one quarter earlier,
                both starting on the same fiscal-year start date
                (Q2 = 6M - Q1, Q3 = 9M - 6M, Q4 = FY - 9M)
    """
    ending_here = [(k, f) for k, f in periods.items() if k[0] and k[1] == end]

    # 1. Direct 3-month number
    direct = [f for k, f in ending_here if duration_class(k[0], k[1]) == "Q"]
    if direct:
        f = min(direct, key=lambda x: x.filed)
        return f.value, f.filed, False

    # EPS and average shares can't be subtracted
    if item in NON_ADDITIVE:
        if item == "diluted_shares":
            # Q4 fallback: the full-year average share count. Close enough
            # for measuring dilution year over year (Q4 vs Q4).
            fy = [f for k, f in ending_here if duration_class(k[0], k[1]) == "FY"]
            if fy:
                f = min(fy, key=lambda x: x.filed)
                return f.value, f.filed, True
        return None

    # 2. Derive from year-to-date numbers
    ytd = [(k, f) for k, f in ending_here if duration_class(k[0], k[1]) in ("H", "9M", "FY")]
    for (start, _), f in sorted(ytd, key=lambda kf: kf[1].filed):
        earlier = [pf for (ps, pe), pf in periods.items()
                   if ps == start and pe < end and 80 <= (end - pe).days <= 100]
        if earlier:
            pf = min(earlier, key=lambda x: x.filed)
            return (f.value - pf.value,
                    max(f.filed, pf.filed),          # known only once BOTH were filed
                    duration_class(start, end) == "FY")

    # 3. Backup for Q4: full year minus the three 3-month quarters before it
    #    (for companies that report quarters but no 9-month year-to-date)
    for (start, _), f in ytd:
        if duration_class(start, end) != "FY":
            continue
        prior = {}
        for (ps, pe), pf in periods.items():
            if ps and ps >= start and pe < end and duration_class(ps, pe) == "Q":
                if pe not in prior or pf.filed < prior[pe].filed:
                    prior[pe] = pf
        if len(prior) == 3:
            return (f.value - sum(p.value for p in prior.values()),
                    max([f.filed] + [p.filed for p in prior.values()]),
                    True)
    return None


# ---------------------------------------------------------------------------
# Build all quarters for one company
# ---------------------------------------------------------------------------
def build_company(conn, cik: str, concept_map) -> tuple[list[dict], list[str]]:
    facts = load_facts(conn, cik)
    flows = {item: by_priority(facts, concept_map, item) for item in FLOW_ITEMS}
    balances = {item: by_priority(facts, concept_map, item) for item in BALANCE_ITEMS}

    # Which dates are quarter ends? Any date where revenue, net income or
    # operating income has a quarter, half-year, 9-month or full-year figure.
    quarter_ends = set()
    for item in ("revenue", "net_income", "operating_income"):
        for (start, end) in flows[item]:
            if start and duration_class(start, end):
                quarter_ends.add(end)

    # When did the market first see each quarter? = earliest filing containing
    # ANY of our numbers for that end date. That filing is the quarter's 10-Q/10-K.
    first_seen: dict[date, Fact] = {}
    for item_periods in list(flows.values()) + list(balances.values()):
        for (_, end), f in item_periods.items():
            if end in quarter_ends and (end not in first_seen or f.filed < first_seen[end].filed):
                first_seen[end] = f

    # Shares outstanding come from the cover page (dei), dated a few weeks
    # AFTER the quarter ends, so we match them by filing (accession number).
    cover_shares = {}
    for tax, concept in concept_map.get("shares_outstanding", []):
        for (_, _), f in facts.get((tax, concept, "shares"), {}).items():
            cover_shares.setdefault(f.accn, f.value)

    rows, warnings = [], []
    for end in sorted(quarter_ends):
        primary = first_seen[end]
        cutoff = primary.filed + LATE_TOLERANCE
        row = {"cik": cik, "period_end": end, "filed_date": primary.filed,
               "form": primary.form, "q4_derived": False}

        for item in FLOW_ITEMS:
            got = single_quarter(flows[item], end, item)
            if got and got[1] <= cutoff:
                row[item] = got[0]
                if got[2] and item in ("revenue", "net_income"):
                    row["q4_derived"] = True
            else:
                row[item] = None

        for item in BALANCE_ITEMS:
            f = balances[item].get((None, end))
            row[item] = f.value if f and f.filed <= cutoff else None

        # cover-page shares from this quarter's filing; if the company doesn't
        # report one (common for multi-class stocks), use diluted average shares
        row["shares_outstanding"] = cover_shares.get(primary.accn, row["diluted_shares"])

        if row["revenue"] is None and row["net_income"] is None:
            continue          # not a real quarter for us (e.g. odd transition period)
        rows.append(row)

    warnings += sanity_checks(cik, rows, flows["revenue"])
    return rows, warnings


# ---------------------------------------------------------------------------
# Sanity checks: catch bad data before it reaches the score
# ---------------------------------------------------------------------------
def sanity_checks(cik: str, rows: list[dict], revenue_periods: dict) -> list[str]:
    w = []
    by_end = {r["period_end"]: r for r in rows}

    # 1. Four quarters of revenue should add up to the 10-K annual revenue
    for (start, end), f in revenue_periods.items():
        if not start or duration_class(start, end) != "FY":
            continue
        qs = [r for e, r in by_end.items() if start < e <= end and r["revenue"] is not None]
        if len(qs) == 4:
            total = sum(r["revenue"] for r in qs)
            if f.value and abs(total / f.value - 1) > 0.01:
                w.append(f"{cik} FY ending {end}: quarters add to {total:,.0f} "
                         f"but annual revenue is {f.value:,.0f} (off {total / f.value - 1:+.1%})")

    for r in rows:
        tag = f"{cik} {r['period_end']}"
        rev, gp, cogs = r["revenue"], r["gross_profit"], r["cost_of_revenue"]
        if rev is not None and rev < 0:
            w.append(f"{tag}: negative revenue {rev:,.0f}")
        gross = gp if gp is not None else (rev - cogs if rev is not None and cogs is not None else None)
        if rev and gross is not None and not -1 <= gross / rev <= 1:
            w.append(f"{tag}: gross margin {gross / rev:.0%} is outside -100%..100%")
        if (r["total_assets"] is not None and r["current_assets"] is not None
                and r["current_assets"] > r["total_assets"] * 1.001):
            w.append(f"{tag}: current assets larger than total assets")
    return w


# ---------------------------------------------------------------------------
# Save
# ---------------------------------------------------------------------------
def save_company(conn, cik: str, rows: list[dict]) -> None:
    with conn, conn.cursor() as cur:
        cur.execute("DELETE FROM fundamentals_quarterly WHERE cik = %s", (cik,))
        if rows:
            cols = ", ".join(OUTPUT_COLUMNS)
            execute_values(cur, f"INSERT INTO fundamentals_quarterly ({cols}) VALUES %s",
                           [tuple(r[c] for c in OUTPUT_COLUMNS) for r in rows])


def main() -> None:
    ap = argparse.ArgumentParser(description="Step 2: build clean quarterly fundamentals")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--tickers", nargs="+")
    group.add_argument("--all", action="store_true", help="every company with facts")
    args = ap.parse_args()

    conn = connect()
    concept_map = load_concept_map(conn)
    with conn.cursor() as cur:
        if args.tickers:
            targets = []
            for t in args.tickers:
                cur.execute("SELECT cik FROM ticker_map WHERE ticker = %s "
                            "ORDER BY end_date IS NULL DESC, start_date DESC LIMIT 1", (t.upper(),))
                r = cur.fetchone()
                if r:
                    targets.append((t.upper(), r[0]))
                else:
                    print(f"  {t.upper()}: unknown ticker. Run sec_pull.py for it first.")
        else:
            cur.execute("""SELECT COALESCE(MIN(tm.ticker), c.cik), c.cik FROM companies c
                           LEFT JOIN ticker_map tm ON tm.cik = c.cik
                           WHERE EXISTS (SELECT 1 FROM xbrl_facts x WHERE x.cik = c.cik)
                           GROUP BY c.cik ORDER BY c.cik""")
            targets = cur.fetchall()

    all_warnings = []
    print(f"Building quarters for {len(targets):,} companies...")
    for n, (ticker, cik) in enumerate(targets, 1):
        try:
            rows, warnings = build_company(conn, cik, concept_map)
            save_company(conn, cik, rows)
            all_warnings += [f"{ticker}: {w}" for w in warnings]
            if args.tickers or n % 100 == 0:
                span = f"{rows[0]['period_end']} to {rows[-1]['period_end']}" if rows else "no quarters"
                print(f"  [{n}/{len(targets)}] {ticker:<6} {len(rows):>3} quarters ({span})"
                      f"{'  - ' + str(len(warnings)) + ' warnings' if warnings else ''}")
        except Exception as e:
            conn.rollback()
            print(f"  [{n}/{len(targets)}] {ticker:<6} FAILED: {type(e).__name__}: {e}")

    if all_warnings:
        LOG_DIR.mkdir(exist_ok=True)
        path = LOG_DIR / f"quarter_warnings_{datetime.now():%Y%m%d_%H%M}.csv"
        with open(path, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows([[w] for w in all_warnings])
        print(f"\n{len(all_warnings)} data warnings written to {path}")
        for w in all_warnings[:10]:
            print("  ", w)
    print("Done.")
    conn.close()


if __name__ == "__main__":
    main()
