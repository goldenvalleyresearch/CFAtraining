"""
company_story.py - STEP 3: read every company like a story.

For each company it looks at the last 12 months (trailing twelve months,
"TTM" = the last 4 quarters added together) and compares them with the
12 months before that, answering four questions:

  1. Is it growing?                     revenue and earnings vs a year ago
  2. Is growth speeding up?             this year's growth rate vs last year's
  3. Is it getting more profitable?     operating margin expanding?
  4. Is the cash real?                  free cash flow up, and cash >= profits

Then it labels the company's stage:
  Accelerating | Prospering | Maturing | Turnaround | Struggling | Distressed
and writes a short plain-English story from the numbers.

Examples:
    python company_story.py --tickers AAPL MSFT     # print stories in the terminal
    python company_story.py                         # every company -> website files

Website files (in CFAtraining\\site\\data\\stories\\):
    summary.json              every company: stage + key numbers (for a table)
    stage_accelerating.json   full stories for each stage (one file per stage)
    stage_prospering.json  ... etc.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime

from config import WEBSITE_STORIES_DIR
from db import connect

# ---------------------------------------------------------------------------
# The rules. Change these numbers to make the stages stricter or looser.
# ---------------------------------------------------------------------------
GROWING = 0.05            # revenue up at least 5% vs a year ago = "growing"
ACCELERATING = 0.02       # growth rate up at least 2 percentage points vs last year
MARGIN_UP = 0.005         # operating margin up at least 0.5 points = "expanding"
MARGIN_DOWN = -0.01       # operating margin down 1 point or more = "shrinking"
MIN_CASH_CONVERSION = 0.8 # operating cash >= 80% of net income = profits backed by cash
RUNWAY_QUARTERS = 4       # burning cash with < 4 quarters of cash left = distressed
HEAVY_DILUTION = 0.10     # share count up 10%+ in a year

STAGES = ["Accelerating", "Prospering", "Maturing", "Turnaround", "Struggling", "Distressed"]


# ---------------------------------------------------------------------------
# Trailing-twelve-month numbers
# ---------------------------------------------------------------------------
def ttm(rows: list[dict], i: int, field: str, missing_as_zero: bool = False):
    """Sum of `field` over quarters i-3..i, or None if any quarter is missing
    or the 4 quarters aren't back-to-back (a skipped filing would make this
    a 15-month total instead of 12)."""
    if i < 3:
        return None
    window = rows[i - 3:i + 1]
    span = (window[-1]["period_end"] - window[0]["period_end"]).days
    if not 250 <= span <= 300:
        return None
    vals = [r[field] for r in window]
    if missing_as_zero:
        vals = [0.0 if v is None else v for v in vals]
    if any(v is None for v in vals):
        return None
    return sum(vals)


def year_apart(rows, i, j) -> bool:
    return j >= 0 and 350 <= (rows[i]["period_end"] - rows[j]["period_end"]).days <= 380


def growth(now, before):
    """% change, only when the starting point is positive (growth from a loss is meaningless)."""
    if now is None or before is None or before <= 0:
        return None
    return now / before - 1


def ratio(a, b):
    if a is None or b is None or b == 0:
        return None
    return a / b


def metrics_at(rows: list[dict], i: int) -> dict:
    """All the story numbers as of quarter i."""
    m = {"period_end": rows[i]["period_end"], "filed_date": rows[i]["filed_date"]}
    j = i - 4 if year_apart(rows, i, i - 4) else None    # same quarter last year
    k = i - 8 if j is not None and year_apart(rows, j, i - 8) else None

    def t(field, idx, zero=False):
        return None if idx is None else ttm(rows, idx, field, zero)

    m["revenue"], m["revenue_prev"], m["revenue_prev2"] = t("revenue", i), t("revenue", j), t("revenue", k)
    m["net_income"], m["net_income_prev"] = t("net_income", i), t("net_income", j)
    m["op_income"], m["op_income_prev"] = t("operating_income", i), t("operating_income", j)
    m["profit_label"] = "Operating income"
    if m["op_income"] is None or m["op_income_prev"] is None:
        # some companies never report an operating income line; use net income instead
        m["op_income"], m["op_income_prev"] = m["net_income"], m["net_income_prev"]
        m["profit_label"] = "Net income"
    m["cfo"], m["cfo_prev"] = t("cfo", i), t("cfo", j)
    capex, capex_prev = t("capex", i, True), t("capex", j, True)   # no capex reported = 0
    m["fcf"] = None if m["cfo"] is None else m["cfo"] - (capex or 0)
    m["fcf_prev"] = None if m["cfo_prev"] is None else m["cfo_prev"] - (capex_prev or 0)

    m["rev_growth"] = growth(m["revenue"], m["revenue_prev"])
    m["rev_growth_prev"] = growth(m["revenue_prev"], m["revenue_prev2"])
    m["rev_accel"] = (None if m["rev_growth"] is None or m["rev_growth_prev"] is None
                      else m["rev_growth"] - m["rev_growth_prev"])
    m["op_income_growth"] = growth(m["op_income"], m["op_income_prev"])
    m["net_income_growth"] = growth(m["net_income"], m["net_income_prev"])
    m["fcf_growth"] = growth(m["fcf"], m["fcf_prev"])

    m["op_margin"] = ratio(m["op_income"], m["revenue"])
    m["op_margin_prev"] = ratio(m["op_income_prev"], m["revenue_prev"])
    m["op_margin_change"] = (None if m["op_margin"] is None or m["op_margin_prev"] is None
                             else m["op_margin"] - m["op_margin_prev"])
    m["net_margin"] = ratio(m["net_income"], m["revenue"])
    m["fcf_margin"] = ratio(m["fcf"], m["revenue"])
    m["cash_conversion"] = (ratio(m["cfo"], m["net_income"])
                            if m["net_income"] is not None and m["net_income"] > 0 else None)

    m["cash"] = rows[i]["cash"]
    m["runway_quarters"] = (m["cash"] / (-m["fcf"] / 4)
                            if m["fcf"] is not None and m["fcf"] < 0 and m["cash"] is not None else None)
    shares = rows[i]["shares_outstanding"] or rows[i]["diluted_shares"]
    shares_prev = None if j is None else (rows[j]["shares_outstanding"] or rows[j]["diluted_shares"])
    m["dilution"] = growth(shares, shares_prev)
    return m


# ---------------------------------------------------------------------------
# Stage rules (checked in this order; first match wins)
# ---------------------------------------------------------------------------
def classify(m: dict) -> tuple[str | None, str]:
    if m["revenue"] is None or m["revenue_prev"] is None or m["op_income"] is None:
        return None, "not enough history (needs 8 back-to-back quarters)"

    fcf, runway, dil = m["fcf"], m["runway_quarters"], m["dilution"]
    rev_g, rev_g_prev, accel = m["rev_growth"], m["rev_growth_prev"], m["rev_accel"]
    mchg = m["op_margin_change"]
    oi, oi_prev = m["op_income"], m["op_income_prev"]

    # 1. DISTRESSED: burning cash and running out, or burning cash + losing money + issuing stock
    if fcf is not None and fcf < 0:
        if runway is not None and runway < RUNWAY_QUARTERS:
            return "Distressed", f"burning cash with about {runway:.1f} quarters of cash left"
        if dil is not None and dil > HEAVY_DILUTION and oi < 0:
            return "Distressed", f"losing money, burning cash, and share count up {dil:.0%}"

    growing = rev_g is not None and rev_g >= GROWING
    speeding_up = accel is not None and accel >= ACCELERATING
    margins_up = mchg is not None and mchg >= MARGIN_UP
    margins_down = mchg is not None and mchg <= MARGIN_DOWN
    earnings_up = oi > 0 and oi_prev is not None and oi > oi_prev
    cash_strong = (fcf is not None and fcf > 0 and m["fcf_prev"] is not None and fcf >= m["fcf_prev"]
                   and (m["cash_conversion"] is None or m["cash_conversion"] >= MIN_CASH_CONVERSION))

    # 2. ACCELERATING: every box checked
    if growing and speeding_up and margins_up and earnings_up and cash_strong:
        return "Accelerating", "growth speeding up, margins expanding, cash flow strong and rising"

    # 3. TURNAROUND: was weak a year ago, clearly better now
    was_weak = (rev_g_prev is not None and rev_g_prev < 0) or (oi_prev is not None and oi_prev <= 0)
    improving = (mchg is not None and mchg > 0
                 and (rev_g is None or rev_g_prev is None or rev_g > rev_g_prev)
                 and (rev_g is None or rev_g > -0.05))
    if was_weak and improving:
        return "Turnaround", "was shrinking or losing money a year ago, now improving"

    # 4. STRUGGLING: shrinking, or profits and margins both falling
    if rev_g is not None and rev_g < 0:
        return "Struggling", f"revenue down {abs(rev_g):.0%} from a year ago"
    if margins_down and oi_prev is not None and oi < oi_prev:
        return "Struggling", "profits and margins both falling"
    if oi <= 0 and not improving:
        return "Struggling", "losing money and not improving"

    # 5. PROSPERING: solid growth, profitable, cash-generative, margins holding
    if growing and not margins_down and oi > 0 and fcf is not None and fcf > 0:
        return "Prospering", "solid growth with healthy margins and cash flow, but not speeding up"

    # 6. MATURING: everything else that's still profitable
    return "Maturing", "still profitable, but growth or margins are flattening"


# ---------------------------------------------------------------------------
# The story
# ---------------------------------------------------------------------------
def money(x) -> str:
    if x is None:
        return "n/a"
    sign = "-" if x < 0 else ""
    x = abs(x)
    for unit, div in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if x >= div:
            return f"{sign}${x / div:,.1f}{unit}"
    return f"{sign}${x:,.0f}"


def growth_words(x) -> str:
    """0.12 -> '12% growth', -0.05 -> 'a 5% decline'"""
    return f"{x:.0%} growth" if x >= 0 else f"a {abs(x):.0%} decline"


def pct(x, signed=True) -> str:
    return "n/a" if x is None else (f"{x:+.0%}" if signed else f"{x:.1%}")


def write_story(m: dict, stage: str | None, reason: str) -> list[str]:
    s = []

    # Growth
    g, gp = m["rev_growth"], m["rev_growth_prev"]
    if g is not None:
        line = f"Revenue over the last 12 months was {money(m['revenue'])}, {'up' if g >= 0 else 'down'} {abs(g):.0%} from a year ago."
        if gp is not None:
            if m["rev_accel"] >= ACCELERATING:
                line += f" That's better than {growth_words(gp)} the year before, so growth is accelerating."
            elif m["rev_accel"] <= -ACCELERATING:
                line += f" That's worse than {growth_words(gp)} the year before, so growth is slowing."
            else:
                line += f" About the same pace as the year before ({growth_words(gp)})."
        s.append(line)

    # Profitability
    oi, oip, label = m["op_income"], m["op_income_prev"], m["profit_label"]
    if oi is not None and oip is not None:
        if oip > 0 and oi > 0:
            line = f"{label} {'grew' if oi >= oip else 'fell'} {abs(m['op_income_growth']):.0%} to {money(oi)}."
        elif oip <= 0 < oi:
            line = f"The company turned profitable: {label.lower()} went from {money(oip)} to {money(oi)}."
        elif oi <= 0 and oip <= 0:
            line = f"Still losing money: the loss {'narrowed' if oi > oip else 'widened'} from {money(oip)} to {money(oi)}."
        else:
            line = f"Profits disappeared: {label.lower()} went from {money(oip)} to {money(oi)}."
        if m["op_margin"] is not None and m["op_margin_prev"] is not None and label == "Operating income":
            mc = m["op_margin_change"]
            word = "expanded" if mc >= MARGIN_UP else "shrank" if mc <= MARGIN_DOWN else "held steady"
            line += f" Operating margin {word}: {pct(m['op_margin_prev'], False)} to {pct(m['op_margin'], False)}."
        s.append(line)

    # Cash
    fcf, fcfp = m["fcf"], m["fcf_prev"]
    if fcf is not None:
        line = f"Free cash flow was {money(fcf)}"
        if m["fcf_growth"] is not None and fcf > 0:
            line += f", {'up' if fcf >= fcfp else 'down'} {abs(m['fcf_growth']):.0%} from {money(fcfp)}"
        elif fcfp is not None:
            line += f" (a year ago: {money(fcfp)})"
        line += "."
        if m["cash_conversion"] is not None:
            cc = m["cash_conversion"]
            if cc >= MIN_CASH_CONVERSION:
                line += f" Operating cash was {cc:.1f}x net income, so profits are backed by real cash."
            elif cc < 0:
                line += " Operating cash flow was negative even though the company reported a profit, so the profits aren't turning into cash."
            else:
                line += f" Operating cash was only {cc:.1f}x net income, so reported profits aren't fully turning into cash."
        s.append(line)

    # Balance sheet
    if m["runway_quarters"] is not None and m["runway_quarters"] < 12:
        s.append(f"It has {money(m['cash'])} in cash. At the current burn rate that lasts about "
                 f"{m['runway_quarters']:.1f} quarters.")
    if m["dilution"] is not None and m["dilution"] > 0.05:
        s.append(f"Share count is up {m['dilution']:.0%} in a year, so the company is issuing stock.")

    s.append(f"Stage: {stage}, {reason}." if stage else f"No stage yet: {reason}.")
    return s


# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------
FIELDS = ["period_end", "filed_date", "revenue", "operating_income", "net_income",
          "cfo", "capex", "cash", "shares_outstanding", "diluted_shares"]


def load_companies(conn, tickers: list[str] | None):
    with conn.cursor() as cur:
        sql = """
            SELECT c.cik, MIN(tm.ticker) AS ticker, c.name, c.sic_description
            FROM companies c
            JOIN ticker_map tm ON tm.cik = c.cik AND tm.end_date IS NULL
            WHERE c.is_active AND EXISTS (SELECT 1 FROM fundamentals_quarterly f WHERE f.cik = c.cik)
        """
        params = []
        if tickers:
            sql += " AND c.cik IN (SELECT cik FROM ticker_map WHERE ticker = ANY(%s))"
            params.append([t.upper() for t in tickers])
        else:
            sql += " AND NOT c.is_financial"
        sql += " GROUP BY c.cik, c.name, c.sic_description ORDER BY MIN(tm.ticker)"
        cur.execute(sql, params)
        return cur.fetchall()


def load_quarters(conn, cik: str) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(f"SELECT {', '.join(FIELDS)} FROM fundamentals_quarterly "
                    "WHERE cik = %s ORDER BY period_end", (cik,))
        rows = []
        for r in cur.fetchall():
            d = dict(zip(FIELDS, r))
            for f in FIELDS[2:]:
                d[f] = None if d[f] is None else float(d[f])
            rows.append(d)
        return rows


# ---------------------------------------------------------------------------
# Website output
# ---------------------------------------------------------------------------
def clean(x, digits=4):
    if isinstance(x, float):
        return round(x, digits)
    if hasattr(x, "isoformat"):
        return x.isoformat()
    return x


def history(rows):
    """Last 12 quarters of TTM revenue, operating margin and FCF, for charts."""
    out = []
    for i in range(max(0, len(rows) - 12), len(rows)):
        rev, oi = ttm(rows, i, "revenue"), ttm(rows, i, "operating_income")
        cfo, capex = ttm(rows, i, "cfo"), ttm(rows, i, "capex", True)
        out.append({"quarter": clean(rows[i]["period_end"]),
                    "revenue_ttm": clean(rev, 0),
                    "op_margin_ttm": clean(ratio(oi, rev)),
                    "fcf_ttm": clean(None if cfo is None else cfo - (capex or 0), 0)})
    return out


SUMMARY_KEYS = ["revenue", "rev_growth", "rev_accel", "op_margin", "op_margin_change",
                "fcf", "fcf_growth", "cash_conversion"]


def main() -> None:
    ap = argparse.ArgumentParser(description="Step 3: company stories and stages")
    ap.add_argument("--tickers", nargs="+", help="print these companies' stories (no files written)")
    args = ap.parse_args()

    conn = connect()
    companies = load_companies(conn, args.tickers)
    results = []
    for cik, ticker, name, industry in companies:
        rows = load_quarters(conn, cik)
        if not rows:
            continue
        m = metrics_at(rows, len(rows) - 1)
        stage, reason = classify(m)
        story = write_story(m, stage, reason)
        results.append({"ticker": ticker, "name": name, "industry": industry, "cik": cik,
                        "stage": stage, "reason": reason, "metrics": m, "story": story,
                        "history": history(rows)})
    conn.close()

    # Terminal mode: just print
    if args.tickers:
        if not results:
            print("No data for those tickers. Run sec_pull.py and build_quarters.py for them first.")
        for r in results:
            m = r["metrics"]
            print(f"\n{r['ticker']}  {r['name']}  |  latest quarter {m['period_end']} (filed {m['filed_date']})")
            print(f"STAGE: {r['stage'] or 'n/a'}")
            for line in r["story"]:
                print("  -", line)
        return

    # Website mode: write the files
    WEBSITE_STORIES_DIR.mkdir(parents=True, exist_ok=True)
    generated = datetime.now().isoformat(timespec="seconds")
    staged = [r for r in results if r["stage"]]
    counts = Counter(r["stage"] for r in staged)

    summary = {
        "generated_at": generated,
        "companies": len(staged),
        "stage_counts": {s: counts.get(s, 0) for s in STAGES},
        "rows": [{"ticker": r["ticker"], "name": r["name"], "industry": r["industry"],
                  "stage": r["stage"], "quarter": clean(r["metrics"]["period_end"]),
                  **{k: clean(r["metrics"][k]) for k in SUMMARY_KEYS}}
                 for r in staged],
    }
    (WEBSITE_STORIES_DIR / "summary.json").write_text(json.dumps(summary), encoding="utf-8")

    for stage in STAGES:
        members = [r for r in staged if r["stage"] == stage]
        # fastest-accelerating first; companies without the number go last
        members.sort(key=lambda r: (r["metrics"]["rev_accel"] is None, -(r["metrics"]["rev_accel"] or 0)))
        payload = {"generated_at": generated, "stage": stage, "count": len(members),
                   "companies": [{"ticker": r["ticker"], "name": r["name"], "industry": r["industry"],
                                  "reason": r["reason"], "story": r["story"],
                                  "quarter": clean(r["metrics"]["period_end"]),
                                  "filed": clean(r["metrics"]["filed_date"]),
                                  "metrics": {k: clean(v) for k, v in r["metrics"].items()
                                              if k not in ("period_end", "filed_date")},
                                  "history": r["history"]} for r in members]}
        (WEBSITE_STORIES_DIR / f"stage_{stage.lower()}.json").write_text(json.dumps(payload), encoding="utf-8")

    print(f"Wrote stories for {len(staged):,} companies to {WEBSITE_STORIES_DIR}")
    for s in STAGES:
        print(f"  {s:<13} {counts.get(s, 0):>5,}")
    skipped = len(results) - len(staged)
    if skipped:
        print(f"  (no stage yet, not enough history: {skipped:,})")


if __name__ == "__main__":
    main()
