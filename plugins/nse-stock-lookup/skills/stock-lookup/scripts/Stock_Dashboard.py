"""
Stock Dashboard
---------------
Rates every Nifty 50 stock out of 5 stars (plus the untested "Quality & value" star) for a
3-4 month hold, using the indicator columns written by Indicators_Update.py, and builds
Dashboard.html in the project folder. The rules and their settings are in Rating_Rules.py
(shared with Stock_Lookup.py, which rates any NSE / BSE stock).

Fundamentals come from yfinance on each run and are saved to Data/Fundamentals.xlsx;
if a fetch fails the last saved values are used.

Run order each day:
    python NSE_Daily_Update.py      # new prices
    python Stock_Dashboard.py       # indicator columns (stale files only) + Dashboard.html
Then open Dashboard.html, or run `python Stock_Lookup.py --serve` to use the stock search box.
"""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

import Indicators_Update as ind
import Rating_Rules as rr
from Nifty50Companies import NIFTY50_COMPANIES, SHORT_NAMES

from nse_paths import CODE_DIR as SCRIPT_DIR, HOME
DATA_DIR = rr.DATA_DIR
OUT_FILE = HOME / "Dashboard.html"
TEMPLATE = SCRIPT_DIR / "dashboard_template.html"
COMMON = SCRIPT_DIR / "dashboard_common.html"   # CSS + chart / detail code shared with the lookup page


def fundamentals(tickers) -> dict:
    """{symbol: row}; fresh from yfinance, falling back to the last saved values."""
    saved = rr.saved_fundamentals()
    print(f"Fetching fundamentals for {len(tickers)} stocks ...")
    with ThreadPoolExecutor(max_workers=8) as pool:
        fresh = {t.removesuffix(".NS"): r for t, r in zip(tickers, pool.map(rr.fetch_fundamentals, tickers)) if r}
    missing = [t.removesuffix(".NS") for t in tickers if t.removesuffix(".NS") not in fresh]
    if missing:
        print(f"  no fresh data for {', '.join(missing)} - using saved values where available")
    rows = {**saved, **fresh}
    try:
        pd.DataFrame(rows.values()).sort_values("Symbol").to_excel(rr.FUND_FILE, index=False)
    except PermissionError:
        print(f"  {rr.FUND_FILE.name} is open in Excel - not saved")
    return rows


def build() -> dict:
    ind.update_all(only_stale=True)  # make sure every file has today's indicator values
    names = {t: n for n, t in SHORT_NAMES.items()}
    stocks = []
    for full_name, ticker in NIFTY50_COMPANIES.items():
        symbol = ticker.removesuffix(".NS")
        path = DATA_DIR / f"{symbol}_20y_data.xlsx"
        if not path.exists():
            print(f"  {symbol}: no data file - skipped")
            continue
        stocks.append(rr.rate_stock(names.get(ticker, full_name), symbol, rr.load(path)))

    rows = fundamentals([s["symbol"] + ".NS" for s in stocks])
    nifty_rows = {s["symbol"]: rows[s["symbol"]] for s in stocks if s["symbol"] in rows}
    moms = [s["mom"] for s in stocks]
    for s in stocks:
        rr.finish(s, rows.get(s["symbol"]), nifty_rows, moms)
    stocks.sort(key=lambda s: (-s["stars"], -s["quality"]["star"], -(s["mom"] if s["mom"] is not None else -1e9)))

    nifty = rr.load(DATA_DIR / "Nifty50_20y_data.xlsx").iloc[-1]
    return {
        "asOf": stocks[0]["chart"]["dates"][-1],
        "built": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "nifty": {"close": float(nifty["Close"]), "ema": float(nifty[rr.EMA_COL]),
                  "ret6m": float(nifty["Return 6M %"])},
        "rules": rr.RULES,
        "stocks": stocks,
    }


def render(template: Path, data: dict) -> str:
    """Fill a page template: shared CSS/JS + the data as JSON."""
    page = template.read_text(encoding="utf-8").replace("__COMMON__", COMMON.read_text(encoding="utf-8"))
    return page.replace("__DATA__", json.dumps(rr.clean(data), separators=(",", ":")))


def main():
    data = build()
    OUT_FILE.write_text(render(TEMPLATE, data), encoding="utf-8")
    print(f"\nData up to {data['asOf']}. Top 10 by stars:")
    for s in data["stocks"][:10]:
        marks = "".join("*" if s["star"][k] else "." for k in ("cci", "mom", "low", "success", "trend"))
        q = "Q" if s["quality"]["star"] else " "
        print(f"  {s['stars']}/5 [{marks}] {q} {s['name']:<22} {s['close']:>10,.2f}  stop {s['stop']:>10,.2f}")
    print(f"\nSaved: {OUT_FILE}")


if __name__ == "__main__":
    main()
