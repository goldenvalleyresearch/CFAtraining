"""
show_company.py - eyeball check. Prints a company's last quarters and metrics
so you can compare them against its actual 10-Q / 10-K.

    python show_company.py AAPL
    python show_company.py AAPL --quarters 12
"""
from __future__ import annotations

import argparse

from db import connect


def fmt_money(x):
    if x is None:
        return "-"
    x = float(x)
    for unit, div in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(x) >= div:
            return f"{x / div:,.2f}{unit}"
    return f"{x:,.0f}"


def fmt_pct(x):
    return "-" if x is None else f"{float(x):+.1%}"


def fmt_num(x, digits=1):
    return "-" if x is None else f"{float(x):,.{digits}f}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ticker")
    ap.add_argument("--quarters", type=int, default=8)
    args = ap.parse_args()

    conn = connect()
    with conn.cursor() as cur:
        cur.execute("SELECT c.cik, c.name, c.sic_description, c.is_financial FROM ticker_map tm "
                    "JOIN companies c USING (cik) WHERE tm.ticker = %s "
                    "ORDER BY tm.end_date IS NULL DESC LIMIT 1", (args.ticker.upper(),))
        r = cur.fetchone()
        if not r:
            print("Unknown ticker. Run sec_pull.py first.")
            return
        cik, name, sic, is_fin = r
        print(f"\n{args.ticker.upper()}  {name}  (CIK {cik})  {sic or ''}"
              f"{'  [FINANCIAL - excluded from scan]' if is_fin else ''}\n")

        cur.execute("""
            SELECT period_end, filed_date, form, q4_derived, revenue, gross_profit,
                   operating_income, net_income, cfo, capex, cash, total_assets,
                   diluted_shares
            FROM fundamentals_quarterly WHERE cik = %s
            ORDER BY period_end DESC LIMIT %s
        """, (cik, args.quarters))
        rows = cur.fetchall()[::-1]
        if not rows:
            print("No quarters yet. Run build_quarters.py for this ticker.")
            return

        print("RAW QUARTERS (single-quarter values; * = Q4 derived from the 10-K)")
        hdr = ["quarter end", "filed", "form", "revenue", "gross prof", "op income",
               "net income", "cash ops", "capex", "cash", "assets", "dil shares"]
        print(" | ".join(f"{h:>11}" for h in hdr))
        for (pe, filed, form, q4, rev, gp, oi, ni, cfo, capex, cash, ta, sh) in rows:
            vals = [f"{pe}{'*' if q4 else ' '}", str(filed), form] + [
                fmt_money(v) for v in (rev, gp, oi, ni, cfo, capex, cash, ta, sh)]
            print(" | ".join(f"{v:>11}" for v in vals))

        cur.execute("""
            SELECT period_end, yoy_valid, ttm_valid, rev_growth_yoy, rev_growth_accel,
                   gross_margin, gm_change_yoy, op_margin, om_change_yoy,
                   accruals_ratio, dso_change_yoy, cash_runway_q,
                   share_dilution_yoy, interest_coverage, piotroski_f
            FROM v_quarterly_metrics WHERE cik = %s
            ORDER BY period_end DESC LIMIT %s
        """, (cik, args.quarters))
        mrows = cur.fetchall()[::-1]

        print("\nMETRICS (blank = not enough history yet; need 5+ quarters for year-over-year)")
        hdr = ["quarter end", "rev growth", "accel", "gross mgn", "chg yoy", "op mgn",
               "chg yoy", "accruals", "DSO chg", "runway q", "dilution", "int cover", "F-score"]
        print(" | ".join(f"{h:>11}" for h in hdr))
        for (pe, yv, tv, g, acc, gm, dgm, om, dom, accr, ddso, run, dil, cov, f) in mrows:
            vals = [str(pe), fmt_pct(g), fmt_pct(acc), fmt_pct(gm), fmt_pct(dgm), fmt_pct(om),
                    fmt_pct(dom), fmt_num(accr, 3), fmt_num(ddso),
                    "no burn" if run is not None and float(run) >= 999 else fmt_num(run),
                    fmt_pct(dil), fmt_num(cov), "-" if f is None else str(f)]
            print(" | ".join(f"{v:>11}" for v in vals))
    conn.close()
    print("\nCheck a couple of quarters against the company's actual 10-Q/10-K.")


if __name__ == "__main__":
    main()
