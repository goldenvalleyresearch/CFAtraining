"""
build_market_data.py - builds the data files for the Markets page.

Run it once a day after the market closes:

    python build_market_data.py

It writes:
  site/data/markets.json      prices, day changes and return stats for every ticker
  site/data/bars/<TICKER>.json  daily candles for the chart

Your API key never leaves your computer: the website only sees these finished files.

The first run downloads about 8 years of history per ticker, so it takes a while.
After that it saves a copy in strategy/cache/markets and only adds the new days.

Returns in the stats panel are PRICE returns (split-adjusted, no dividends).
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path

from massive import MassiveClient, MassiveError, massive_ticker

HISTORY_YEARS = 8                                   # enough for the 7-year annualized return
ROOT = Path(__file__).resolve().parent
SITE_DATA = ROOT.parent / "site" / "data"
CACHE = ROOT / "cache" / "markets"

# =====================================================================
# THE TICKER LISTS: edit here to change what shows on the Markets page.
#   (ticker, name shown on the page)
# =====================================================================
TAPE = [
    ("VOO", "S&P 500"), ("QQQ", "Nasdaq 100"), ("DIA", "Dow"), ("IWM", "Russell 2000"),
    ("TLT", "Long Treasuries"), ("UUP", "US Dollar"), ("GLD", "Gold"), ("USO", "Oil"),
    ("VIXY", "Volatility"),
]

GROUPS = [
    {"title": "My Watchlist", "symbols": [
        ("ASX", "ASE Technology"), ("BB", "BlackBerry"), ("COHR", "Coherent"),
        ("CYPH", "Cypherpunk Technologies"), ("EDRY", "EuroDry"), ("FEIM", "Frequency Electronics"),
        ("FRSH", "Freshworks"), ("INFQ", "Infleqtion"), ("INTC", "Intel"),
        ("MCHP", "Microchip Technology"), ("MNOV", "MediciNova"), ("MXL", "MaxLinear"),
        ("NBIS", "Nebius Group"), ("NLST", "Netlist"), ("NVDA", "Nvidia"), ("OABI", "OmniAb"),
        ("ON", "ON Semiconductor"), ("ONDS", "Ondas"), ("PENG", "Penguin Solutions"),
        ("PKX", "POSCO Holdings"), ("PLD", "Prologis"), ("SEZL", "Sezzle"),
        ("SIMO", "Silicon Motion"), ("SNDK", "Sandisk"), ("STIM", "Neuronetics"),
        ("TSM", "Taiwan Semiconductor"), ("WDC", "Western Digital"),
    ]},
    {"title": "US Indexes", "symbols": [
        ("VOO", "S&P 500"), ("QQQ", "Nasdaq 100"), ("DIA", "Dow Jones"),
        ("IWM", "Russell 2000"), ("MDY", "S&P 400 Mid Cap"), ("VIXY", "Volatility"),
    ]},
    {"title": "Sectors", "symbols": [
        ("XLK", "Technology"), ("XLC", "Communication"), ("XLY", "Cons. Discretionary"),
        ("XLF", "Financials"), ("XLV", "Health Care"), ("XLI", "Industrials"), ("XLE", "Energy"),
        ("XLP", "Cons. Staples"), ("XLU", "Utilities"), ("XLB", "Materials"), ("XLRE", "Real Estate"),
    ]},
    {"title": "Fixed Income", "symbols": [
        ("SHY", "1-3Y Treasuries"), ("IEF", "7-10Y Treasuries"), ("TLT", "20+Y Treasuries"),
        ("LQD", "Inv-grade corporates"), ("HYG", "High-yield corporates"),
    ]},
    {"title": "Global", "symbols": [
        ("VGK", "Europe"), ("EWJ", "Japan"), ("FXI", "China"), ("EEM", "Emerging markets"),
        ("EWU", "United Kingdom"), ("INDA", "India"),
    ]},
    {"title": "Commodities & FX", "symbols": [
        ("GLD", "Gold"), ("SLV", "Silver"), ("USO", "Crude oil"),
        ("DBC", "Broad commodities"), ("UUP", "US Dollar"),
    ]},
]


# ---- Dates ------------------------------------------------------------
def months_back(d: date, n: int) -> date:
    """Same day n months earlier (Mar 31 minus 1 month -> Feb 28/29)."""
    y, m = divmod(d.year * 12 + (d.month - 1) - n, 12)
    m += 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue
    raise ValueError(d)


def years_back(d: date, n: int) -> date:
    return months_back(d, 12 * n)


# ---- Downloading, with a local cache ------------------------------------
def load_history(client: MassiveClient, ticker: str) -> dict:
    """Returns {"bars": [[date, o, h, l, c, v], ...], "splits": [...]}."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{ticker}.json"
    cached = json.loads(path.read_text()) if path.exists() else None

    splits = [{"date": s["date"].isoformat(), "from": s["split_from"], "to": s["split_to"]}
              for s in client.splits(ticker)]
    splits.sort(key=lambda s: s["date"])
    today = date.today()

    # A new split changes every past split-adjusted price, so reload the full history.
    if cached and cached.get("splits") == splits and cached.get("bars"):
        start = date.fromisoformat(cached["bars"][-1][0])    # re-fetch the last day too
        bars = [b for b in cached["bars"] if b[0] < start.isoformat()]
    else:
        start = today - timedelta(days=365 * HISTORY_YEARS + 30)
        bars = []

    for b in client.daily_bars(ticker, start, today, adjusted=True):
        bars.append([b["date"].isoformat(), b["o"], b["h"], b["l"], b["c"], int(b["v"] or 0)])

    data = {"bars": bars, "splits": splits}
    path.write_text(json.dumps(data))
    return data


# ---- Return stats (price return) -----------------------------------------
SLACK_DAYS = 7   # if history starts a few days short of a window, still use the first day


def stats(data: dict) -> dict:
    bars = data["bars"]
    dates = [b[0] for b in bars]
    closes = [b[4] for b in bars]
    last = date.fromisoformat(dates[-1])
    first = date.fromisoformat(dates[0])

    def close_on_or_before(target: date):
        t = target.isoformat()
        if t < dates[0]:
            return closes[0] if (first - target).days <= SLACK_DAYS else None
        lo, hi = 0, len(dates) - 1
        while lo < hi:                                     # last date <= target
            mid = (lo + hi + 1) // 2
            if dates[mid] <= t:
                lo = mid
            else:
                hi = mid - 1
        return closes[lo]

    def ret(then):
        return None if not then else round(closes[-1] / then - 1, 6)

    def annualized(years: int):
        then = close_on_or_before(years_back(last, years))
        return None if not then else round((closes[-1] / then) ** (1 / years) - 1, 6)

    return {
        "d1": ret(closes[-2]) if len(closes) > 1 else None,
        "d5": ret(closes[-6]) if len(closes) > 5 else None,
        "m1": ret(close_on_or_before(months_back(last, 1))),
        "m3": ret(close_on_or_before(months_back(last, 3))),
        "ytd": ret(close_on_or_before(date(last.year, 1, 1) - timedelta(days=1))),
        "y1": ret(close_on_or_before(years_back(last, 1))),
        "a3": annualized(3),
        "a5": annualized(5),
        "a7": annualized(7),
    }


# ---- Writing the website files ------------------------------------------
def r4(x):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 4)


def main():
    client = MassiveClient()
    names: dict[str, str] = {}
    for t, n in TAPE:
        names.setdefault(t, n)
    for g in GROUPS:
        for t, n in g["symbols"]:
            names.setdefault(t, n)

    (SITE_DATA / "bars").mkdir(parents=True, exist_ok=True)
    info: dict[str, dict] = {}
    failed = []
    for n, ticker in enumerate(names, 1):
        print(f"[{n}/{len(names)}] {ticker}")
        try:
            data = load_history(client, ticker)
        except MassiveError as e:
            print(f"    skipped: {e}")
            failed.append(ticker)
            continue
        if len(data["bars"]) < 2:
            print("    skipped: no price data")
            failed.append(ticker)
            continue
        bars = data["bars"]
        (SITE_DATA / "bars" / f"{ticker}.json").write_text(json.dumps(
            {"t": ticker, "bars": [[b[0], r4(b[1]), r4(b[2]), r4(b[3]), r4(b[4]), b[5]] for b in bars]},
            separators=(",", ":")))
        info[ticker] = {
            "t": ticker, "name": names[ticker], "asOf": bars[-1][0],
            "price": r4(bars[-1][4]), "chg": round(bars[-1][4] / bars[-2][4] - 1, 6),
            "stats": stats(data),
        }

    def entry(t, label):
        if t not in info:
            return {"t": t, "name": label, "missing": True}
        return {**info[t], "name": label}      # each list keeps its own label

    out = {
        "asOf": max((v["asOf"] for v in info.values()), default=None),
        "generated": datetime.now().isoformat(timespec="minutes"),
        "tape": [entry(t, n) for t, n in TAPE],
        "groups": [{"title": g["title"], "symbols": [entry(t, n) for t, n in g["symbols"]]} for g in GROUPS],
    }
    (SITE_DATA / "markets.json").write_text(json.dumps(out, indent=1))
    print(f"\nDone. Data as of {out['asOf']}. Wrote {len(info)} tickers to {SITE_DATA}")
    if failed:
        print("No data for:", ", ".join(failed), "(they show as 'no data' on the page)")


if __name__ == "__main__":
    main()
