"""
sec_pull.py - STEP 1: download company data from the SEC (free, no API key).

What it does, in order:
  1. Downloads the SEC's list of every ticker and its CIK (company ID).
  2. For each company you ask for, downloads its filing history
     ("submissions"): industry code, every 10-Q / 10-K / 8-K.
  3. If the company has filed a new 10-Q or 10-K since we last checked,
     downloads all its XBRL financial facts ("companyfacts") and saves
     them, untouched, into the xbrl_facts table.

Examples (run from the strategy folder, with the virtual environment on):
    python sec_pull.py --tickers AAPL               # one company (start here)
    python sec_pull.py --tickers AAPL MSFT INTC     # a few
    python sec_pull.py --all --limit 50             # first 50 companies
    python sec_pull.py --all                        # everything (~1-2 hours)
    python sec_pull.py --tickers AAPL --force       # re-download even if nothing new
    python sec_pull.py --tickers AAPL --save-raw    # also save the JSON files in raw/

SEC rules this code follows:
  - every request sends a User-Agent with your name + email (from .env)
  - at most ~8 requests per second (limit is 10)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, timedelta

import requests
from psycopg2.extras import execute_values

from config import (RAW_DIR, SEC_COMPANY_LIST_URL, SEC_COMPANYFACTS_URL,
                    SEC_SECONDS_BETWEEN_REQUESTS, SEC_SUBMISSIONS_URL,
                    SEC_USER_AGENT)
from db import connect

# Only these forms matter for fundamentals. 10-K/A and 10-Q/A are amendments.
FACT_FORMS = {"10-Q", "10-K", "10-Q/A", "10-K/A"}
# Filings we keep a record of (8-K = earnings releases and other news)
FILING_FORMS = FACT_FORMS | {"8-K", "8-K/A"}
# Units we keep. Money, share counts, and per-share amounts in US dollars.
FACT_UNITS = {"USD", "shares", "USD/shares"}


class SecBlocked(Exception):
    """The SEC refused us (403). Stop everything rather than keep hammering."""


# ---------------------------------------------------------------------------
# The SEC client: one place that handles headers, speed limit and retries
# ---------------------------------------------------------------------------
class SecClient:
    def __init__(self, save_raw: bool = False):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": SEC_USER_AGENT,
            "Accept-Encoding": "gzip, deflate",
        })
        self._last_request = 0.0
        self.save_raw = save_raw

    def get_json(self, url: str, raw_name: str | None = None):
        """Download one JSON file. Returns None if the SEC has no such file (404)."""
        for attempt in range(5):
            # wait so we never go faster than the SEC allows
            wait = SEC_SECONDS_BETWEEN_REQUESTS - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            try:
                resp = self.session.get(url, timeout=60)
            except requests.RequestException as e:
                print(f"    network problem ({e}); retrying...")
                time.sleep(2 ** attempt)
                continue
            finally:
                self._last_request = time.monotonic()

            if resp.status_code == 200:
                data = resp.json()
                if self.save_raw and raw_name:
                    RAW_DIR.mkdir(exist_ok=True)
                    (RAW_DIR / raw_name).write_text(json.dumps(data), encoding="utf-8")
                return data
            if resp.status_code == 404:
                return None
            if resp.status_code == 403:
                raise SecBlocked(
                    "The SEC returned 403 (forbidden). Usually this means the "
                    "SEC_USER_AGENT in .env is missing a real email, or we went "
                    "too fast. Wait 10 minutes before trying again."
                )
            if resp.status_code == 429 or resp.status_code >= 500:
                pause = 5 * (attempt + 1)
                print(f"    SEC busy (HTTP {resp.status_code}); waiting {pause}s...")
                time.sleep(pause)
                continue
            resp.raise_for_status()
        raise RuntimeError(f"Gave up after 5 tries: {url}")


def cik10(cik) -> str:
    """The SEC uses 10-digit CIKs with leading zeros: 320193 -> '0000320193'."""
    return str(int(cik)).zfill(10)


# ---------------------------------------------------------------------------
# 1. Company list + ticker history
# ---------------------------------------------------------------------------
def refresh_company_list(conn, client: SecClient) -> int:
    """
    Downloads every current ticker -> CIK pair from the SEC and updates:
      companies   : adds new companies
      ticker_map  : opens rows for new tickers, closes rows for tickers
                    that disappeared or moved to a different company
    Returns the number of tickers in the SEC list.
    """
    print("Downloading the SEC company list...")
    data = client.get_json(SEC_COMPANY_LIST_URL, "company_tickers.json")
    if not data:
        sys.exit("ERROR: could not download the SEC company list.")

    # The file looks like: {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}, ...}
    rows = {}
    for entry in data.values():
        ticker = str(entry["ticker"]).upper().strip()
        rows[ticker] = (ticker, cik10(entry["cik_str"]), str(entry["title"]).strip())
    rows = list(rows.values())

    today = date.today()
    yesterday = today - timedelta(days=1)
    with conn, conn.cursor() as cur:
        # First run ever? Then we don't know when tickers started; use 1900-01-01
        # to mean "already trading before we started tracking".
        cur.execute("SELECT COUNT(*) FROM ticker_map")
        first_run = cur.fetchone()[0] == 0
        start = date(1900, 1, 1) if first_run else today

        cur.execute("CREATE TEMP TABLE tmp_tickers (ticker TEXT, cik CHAR(10), name TEXT) ON COMMIT DROP")
        execute_values(cur, "INSERT INTO tmp_tickers VALUES %s", rows)

        # new companies
        cur.execute("""
            INSERT INTO companies (cik, name)
            SELECT DISTINCT ON (cik) cik, name FROM tmp_tickers
            ON CONFLICT (cik) DO UPDATE SET name = EXCLUDED.name, is_active = TRUE
        """)
        # close tickers that vanished from the list, or now belong to another company
        cur.execute("""
            UPDATE ticker_map tm SET end_date = %s
            WHERE tm.end_date IS NULL
              AND NOT EXISTS (SELECT 1 FROM tmp_tickers t
                              WHERE t.ticker = tm.ticker AND t.cik = tm.cik)
        """, (yesterday,))
        closed = cur.rowcount
        # open rows for tickers we haven't seen with this company before
        cur.execute("""
            INSERT INTO ticker_map (ticker, cik, start_date)
            SELECT t.ticker, t.cik, %s FROM tmp_tickers t
            WHERE NOT EXISTS (SELECT 1 FROM ticker_map tm
                              WHERE tm.ticker = t.ticker AND tm.cik = t.cik
                                AND tm.end_date IS NULL)
            ON CONFLICT DO NOTHING
        """, (start,))
        opened = cur.rowcount
        # a company with no open tickers is no longer trading
        cur.execute("""
            UPDATE companies c SET is_active = FALSE,
                   delisted_date = COALESCE(c.delisted_date, %s)
            WHERE c.is_active
              AND NOT EXISTS (SELECT 1 FROM ticker_map tm
                              WHERE tm.cik = c.cik AND tm.end_date IS NULL)
        """, (yesterday,))
        delisted = cur.rowcount

    print(f"  {len(rows):,} tickers in SEC list | {opened:,} new ticker rows | "
          f"{closed:,} closed | {delisted:,} companies marked inactive")
    return len(rows)


# ---------------------------------------------------------------------------
# 2. Submissions: industry code + filing history
# ---------------------------------------------------------------------------
def pull_submissions(conn, client: SecClient, cik: str, save_raw_name: str | None):
    """
    Saves the company's industry (SIC) and its recent filings.
    Returns the date of its newest 10-Q/10-K filing (or None).
    """
    data = client.get_json(SEC_SUBMISSIONS_URL.format(cik=cik), save_raw_name)
    if not data:
        return None

    sic = str(data.get("sic") or "").strip()
    sic_desc = data.get("sicDescription")
    # SIC 6000-6799 = finance, insurance, real estate (banks, insurers, REITs,
    # SPACs). Their statements work differently, so v1 leaves them out.
    is_financial = sic.isdigit() and 6000 <= int(sic) <= 6799

    recent = data.get("filings", {}).get("recent", {})
    forms = recent.get("form", [])
    rows = []
    newest_10x = None
    for i, form in enumerate(forms):
        if form not in FILING_FORMS:
            continue
        filed = recent["filingDate"][i]
        report = (recent.get("reportDate") or [None] * len(forms))[i] or None
        items = (recent.get("items") or [""] * len(forms))[i] or None
        rows.append((recent["accessionNumber"][i], cik, form, filed, report, items))
        if form in FACT_FORMS and (newest_10x is None or filed > newest_10x):
            newest_10x = filed
    # Note: "recent" holds the last ~1,000 filings, which covers 10+ years for
    # almost every company. Older ones are in extra files we can add later.

    with conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE companies SET sic_code = %s, sic_description = %s, is_financial = %s WHERE cik = %s",
            (sic or None, sic_desc, is_financial, cik))
        if rows:
            execute_values(cur, """
                INSERT INTO filings (accession_no, cik, form, filing_date, report_date, items)
                VALUES %s ON CONFLICT (accession_no) DO NOTHING
            """, rows)
    return date.fromisoformat(newest_10x) if newest_10x else None


# ---------------------------------------------------------------------------
# 3. Company facts: every XBRL number the company ever reported
# ---------------------------------------------------------------------------
def wanted_concepts(conn) -> set[tuple[str, str]]:
    """The (taxonomy, concept) pairs listed in concept_map. Everything else is skipped."""
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT taxonomy, concept FROM concept_map")
        return {(t, c) for t, c in cur.fetchall()}


def pull_facts(conn, client: SecClient, cik: str, concepts, newest_10x,
               save_raw_name: str | None) -> int:
    """Replaces this company's rows in xbrl_facts with a fresh download. Returns row count."""
    data = client.get_json(SEC_COMPANYFACTS_URL.format(cik=cik), save_raw_name)
    rows = []
    if data:
        for taxonomy, by_concept in data.get("facts", {}).items():
            for concept, body in by_concept.items():
                if (taxonomy, concept) not in concepts:
                    continue
                for unit, facts in body.get("units", {}).items():
                    if unit not in FACT_UNITS:
                        continue
                    for f in facts:
                        if f.get("form") not in FACT_FORMS:
                            continue
                        rows.append((
                            cik, taxonomy, concept, unit,
                            f.get("start"),          # missing for balance-sheet items
                            f["end"], f["val"],
                            f.get("fy"), f.get("fp"), f["form"],
                            f["filed"], f["accn"],
                        ))

    # Delete + re-insert in one transaction: if anything fails, nothing changes.
    with conn, conn.cursor() as cur:
        cur.execute("DELETE FROM xbrl_facts WHERE cik = %s", (cik,))
        if rows:
            execute_values(cur, """
                INSERT INTO xbrl_facts (cik, taxonomy, concept, unit, period_start,
                    period_end, value, fiscal_year, fiscal_period, form,
                    filed_date, accession_no)
                VALUES %s
            """, rows, page_size=5000)
        cur.execute(
            "UPDATE companies SET facts_pulled_at = NOW(), facts_through = %s WHERE cik = %s",
            (newest_10x, cik))
    return len(rows)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def resolve_targets(conn, tickers: list[str] | None, limit: int | None):
    """Turn tickers into CIKs (or list every active non-financial company for --all)."""
    with conn.cursor() as cur:
        if tickers:
            targets, missing = [], []
            for t in tickers:
                cur.execute(
                    "SELECT cik FROM ticker_map WHERE ticker = %s ORDER BY end_date IS NULL DESC, start_date DESC LIMIT 1",
                    (t.upper(),))
                r = cur.fetchone()
                (targets.append((t.upper(), r[0])) if r else missing.append(t.upper()))
            if missing:
                print(f"  Not in the SEC ticker list (check spelling): {', '.join(missing)}")
            return targets
        cur.execute("""
            SELECT MIN(tm.ticker), c.cik FROM companies c
            JOIN ticker_map tm ON tm.cik = c.cik AND tm.end_date IS NULL
            WHERE c.is_active
            GROUP BY c.cik ORDER BY c.cik
        """)
        rows = cur.fetchall()
        return rows[:limit] if limit else rows


def main() -> None:
    ap = argparse.ArgumentParser(description="Step 1: pull SEC data")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--tickers", nargs="+", help="one or more tickers, e.g. AAPL MSFT")
    group.add_argument("--all", action="store_true", help="every active company")
    ap.add_argument("--limit", type=int, help="with --all: only the first N companies")
    ap.add_argument("--force", action="store_true", help="re-download facts even if no new filing")
    ap.add_argument("--save-raw", action="store_true", help="also save the SEC JSON files in raw/")
    ap.add_argument("--skip-list", action="store_true", help="don't re-download the company list")
    args = ap.parse_args()

    conn = connect()
    client = SecClient(save_raw=args.save_raw)

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM ticker_map")
            have_list = cur.fetchone()[0] > 0
        if not (args.skip_list and have_list):
            refresh_company_list(conn, client)

        concepts = wanted_concepts(conn)
        if not concepts:
            sys.exit("ERROR: concept_map is empty. Run  python setup_db.py  first.")

        targets = resolve_targets(conn, args.tickers, args.limit)
        print(f"Pulling {len(targets):,} companies...")
        started = time.monotonic()
        pulled = skipped = failed = 0

        for n, (ticker, cik) in enumerate(targets, 1):
            try:
                newest = pull_submissions(conn, client, cik,
                                          f"submissions_{ticker}.json" if args.save_raw else None)
                with conn.cursor() as cur:
                    cur.execute("SELECT facts_through, is_financial FROM companies WHERE cik = %s", (cik,))
                    facts_through, is_fin = cur.fetchone()

                if is_fin and not args.tickers:
                    skipped += 1             # --all skips banks/insurers/REITs
                    continue
                if not args.force and facts_through and newest and newest <= facts_through:
                    skipped += 1             # nothing new since last time
                    status = "up to date"
                else:
                    count = pull_facts(conn, client, cik, concepts, newest,
                                       f"companyfacts_{ticker}.json" if args.save_raw else None)
                    pulled += 1
                    status = f"{count:,} facts" if count else "no XBRL facts (company may not file them)"
                if args.tickers or n % 25 == 0:
                    rate = n / max(time.monotonic() - started, 1)
                    print(f"  [{n}/{len(targets)}] {ticker:<6} {status}"
                          + ("" if args.tickers else f"   (~{(len(targets) - n) / rate / 60:.0f} min left)"))
            except SecBlocked as e:
                print(f"\nSTOPPED: {e}")
                break
            except Exception as e:  # one bad company shouldn't stop the whole run
                conn.rollback()
                failed += 1
                print(f"  [{n}/{len(targets)}] {ticker:<6} FAILED: {type(e).__name__}: {e}")

        print(f"\nDone. Downloaded facts for {pulled:,} | skipped {skipped:,} | failed {failed:,}")
        if failed:
            print("Send Claude the FAILED lines above if you want help with them.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
