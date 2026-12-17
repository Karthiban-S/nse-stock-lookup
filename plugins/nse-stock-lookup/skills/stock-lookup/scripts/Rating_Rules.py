"""
Rating Rules
------------
The star rules shared by Stock_Dashboard.py (Nifty 50) and Stock_Lookup.py (any NSE / BSE
stock), so both always rate a stock the same way. Change a setting here and both follow.

Stars (1 each):
  1. CCI         CCI 20 crossed above 0 in the last 10 trading days and is still above 0
  2. Momentum    12-1 month return is positive and in the top 15 of the Nifty 50 stocks
                 (a looked-up stock must beat the 15th-best Nifty 50 return)
  3. 52W-low     touched its 52-week low in the last 3 months (63 trading days) and is now
     bounce      at least 10% above that low
  4. Success     past CCI and MACD buy signals in this stock were profitable more than 50%
     rate        of the time (each needs 8+ past trades). Trade = buy next day's open, hold
                 84 trading days (~4 months), 15% stop, 0.12% cost each side.
  5. Uptrend     Close above its 200-day EMA

Extra star, shown separately because it cannot be back-tested:
  Quality &      ROE >= 15%, Debt to Equity < 1 (not checked for Financial Services) and
  value          P/E no higher than the median P/E of the Nifty 50 stocks in the same sector
                 (whole Nifty 50 if the sector has fewer than 3).

Suggested stop loss = 15% below the latest Close.
"""

from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
from numpy.lib.stride_tricks import sliding_window_view

import Indicators_Update as ind

from nse_paths import CODE_DIR as SCRIPT_DIR, DATA_DIR
FORMER_DIR = DATA_DIR / "Former_Nifty50"
FUND_FILE = DATA_DIR / "Fundamentals.xlsx"

STOP_PCT = 0.15          # suggested stop loss and the stop used in the success-rate test
HOLD_DAYS = 84           # ~4 months of trading days
COST_PCT = 0.12 / 100    # brokerage + taxes, each side
RECENT_DAYS = 10         # CCI star: signal within this many trading days
MOMENTUM_TOP = 15        # Momentum star: rank within the top 15 of the Nifty 50
LOW_LOOKBACK = 63        # 52W-low star: low touched within the last ~3 months
LOW_BOUNCE = 0.10        # ... and now at least 10% above it
SUCCESS_MIN = 50.0       # Success star: both success rates above 50%
MIN_TRADES = 8           # ... with at least 8 past trades each
CHART_DAYS = 252         # one year of data for the charts
ROE_MIN = 15.0           # Quality star: ROE at least 15%
DE_MAX = 1.0             # ... Debt to Equity below 1
SECTOR_MIN_PEERS = 3     # ... P/E vs sector median when the sector has 3+ Nifty 50 stocks
NO_DEBT_TEST_SECTORS = {"Financial Services"}

CCI_COL, EMA_COL = f"CCI {ind.CCI_PERIOD}", f"EMA {ind.TREND_EMA}"

RULES = {"stopPct": STOP_PCT * 100, "holdDays": HOLD_DAYS, "recentDays": RECENT_DAYS,
         "momTop": MOMENTUM_TOP, "lowLookback": LOW_LOOKBACK, "lowBounce": LOW_BOUNCE * 100,
         "successMin": SUCCESS_MIN, "minTrades": MIN_TRADES, "roeMin": ROE_MIN, "deMax": DE_MAX}


# ---------------------------------------------------------------- back-test of signals
def trade_outcomes(o, l, c):
    """For each possible entry day e: % gain (after costs) and exit row of
    'buy at the open of e, 15% stop, else sell at the close of day e+HOLD_DAYS-1'."""
    n_entries = len(c) - HOLD_DAYS + 1
    if n_entries <= 0:
        return np.array([]), np.array([], dtype=int)
    e = np.arange(n_entries)
    stop = o[e] * (1 - STOP_PCT)
    hit = sliding_window_view(l, HOLD_DAYS)[:n_entries] <= stop[:, None]
    any_hit, first = hit.any(axis=1), hit.argmax(axis=1)
    exit_row = np.where(any_hit, e + first, e + HOLD_DAYS - 1)
    stop_fill = np.where(first > 0, np.minimum(o[exit_row], stop), stop)  # gap below the stop
    exit_px = np.where(any_hit, stop_fill, c[e + HOLD_DAYS - 1])
    gain = (exit_px * (1 - COST_PCT) / (o[e] * (1 + COST_PCT)) - 1) * 100
    return gain, exit_row


def signal_success(signal_rows, gain, exit_row):
    """Success % and trade count of non-overlapping trades started the day after each signal."""
    wins = trades = 0
    free_from = 0
    for t in signal_rows:
        entry = t + 1
        if entry >= len(gain):
            break
        if entry < free_from:
            continue
        trades += 1
        wins += gain[entry] > 0
        free_from = exit_row[entry] + 1
    return (100 * wins / trades if trades else np.nan), trades


def crosses_above(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    out = np.zeros(len(a), dtype=bool)
    out[1:] = (a[:-1] < b[:-1]) & (a[1:] >= b[1:])
    return out


def success_rates(df):
    """CCI-signal, MACD-signal and any-day success % over the stock's whole history."""
    o, l, c = (df[k].to_numpy(float) for k in ("Open", "Low", "Close"))
    gain, exit_row = trade_outcomes(o, l, c)
    cci_rows = np.flatnonzero(crosses_above(df[CCI_COL], np.zeros(len(df))))
    macd_rows = np.flatnonzero(crosses_above(df["MACD"], df["MACD Signal"]))
    cci_rate, cci_n = signal_success(cci_rows, gain, exit_row)
    macd_rate, macd_n = signal_success(macd_rows, gain, exit_row)
    any_rate = 100 * np.mean(gain > 0) if len(gain) else np.nan
    return cci_rate, cci_n, macd_rate, macd_n, any_rate


# ---------------------------------------------------------------- per stock
def load(path: Path) -> pd.DataFrame:
    df = pd.read_excel(path)
    df["Date"] = pd.to_datetime(df["Date"])
    return df


def backtest_history(symbol: str, df: pd.DataFrame) -> pd.DataFrame:
    """Longest price history for the success-rate test (Tata Motors: demerger-adjusted file)."""
    adjusted = FORMER_DIR / f"{symbol}_demerger_adjusted_20y_data.xlsx"
    if adjusted.exists():
        return ind.add_indicators(load(adjusted))
    return df


def num(value):
    return None if value is None or pd.isna(value) else float(value)


def rate_stock(name: str, symbol: str, df: pd.DataFrame) -> dict:
    """Everything except the momentum and quality stars, which need the other stocks."""
    last = df.iloc[-1]
    close = float(last["Close"])
    cci_now = num(last[CCI_COL])
    cci_cross = crosses_above(df[CCI_COL], np.zeros(len(df)))
    recent_cross = bool(cci_cross[-RECENT_DAYS:].any())
    year = df.tail(ind.YEAR_DAYS)
    low_row = int(year["Low"].to_numpy().argmin())
    low_value = float(year["Low"].iloc[low_row])
    days_since_low = len(year) - 1 - low_row
    cci_rate, cci_n, macd_rate, macd_n, any_rate = success_rates(backtest_history(symbol, df))
    macd, signal, ema_now = num(last["MACD"]), num(last["MACD Signal"]), num(last[EMA_COL])
    chart = df.tail(CHART_DAYS)
    return {
        "name": name, "symbol": symbol, "close": close, "stop": round(close * (1 - STOP_PCT), 2),
        "lastDate": df["Date"].iloc[-1].strftime("%Y-%m-%d"), "rows": len(df),
        "cci": cci_now, "macd": macd, "macdSignal": signal,
        "macdState": None if macd is None or signal is None else ("Bullish" if macd >= signal else "Bearish"),
        "mom": num(last["Momentum 12-1M %"]), "ret6m": num(last["Return 6M %"]),
        "ema": ema_now, "high52": float(last["52W High"]), "low52": float(last["52W Low"]),
        "lowValue": low_value, "daysSinceLow": days_since_low,
        "aboveLowPct": (close / low_value - 1) * 100,
        "cciSuccess": cci_rate, "cciTrades": cci_n, "macdSuccess": macd_rate, "macdTrades": macd_n,
        "anyDay": any_rate,
        "star": {
            "cci": bool(recent_cross and cci_now is not None and cci_now > 0),
            "low": days_since_low <= LOW_LOOKBACK and close >= low_value * (1 + LOW_BOUNCE),
            "success": bool(cci_n >= MIN_TRADES and macd_n >= MIN_TRADES
                            and cci_rate > SUCCESS_MIN and macd_rate > SUCCESS_MIN),
            "trend": ema_now is not None and close > ema_now,
        },
        "chart": {
            "dates": chart["Date"].dt.strftime("%Y-%m-%d").tolist(),
            "close": chart["Close"].round(2).tolist(), "ema": chart[EMA_COL].round(2).tolist(),
            "cci": chart[CCI_COL].round(1).tolist(), "macd": chart["MACD"].round(2).tolist(),
            "signal": chart["MACD Signal"].round(2).tolist(), "hist": chart["MACD Histogram"].round(2).tolist(),
        },
    }


def momentum_cutoff(nifty_moms) -> float | None:
    """12-1M return of the MOMENTUM_TOP-th best Nifty 50 stock."""
    moms = sorted((m for m in nifty_moms if m is not None), reverse=True)
    return moms[MOMENTUM_TOP - 1] if len(moms) >= MOMENTUM_TOP else None


def finish(stock: dict, fund_row: dict | None, nifty_fund_rows: dict, nifty_moms) -> dict:
    """Add the momentum star, the star count and the quality star."""
    mom = stock["mom"]
    cutoff = momentum_cutoff(nifty_moms)
    stock["momCutoff"] = cutoff
    stock["momRank"] = None if mom is None else 1 + sum(m is not None and m > mom for m in nifty_moms)
    stock["momOf"] = sum(m is not None for m in nifty_moms)
    stock["star"]["mom"] = bool(mom is not None and cutoff is not None and mom > 0 and mom >= cutoff)
    stock["stars"] = sum(stock["star"].values())
    stock["quality"] = quality(fund_row or {}, nifty_fund_rows)
    return stock


# ---------------------------------------------------------------- fundamentals (Quality & value star)
def fetch_fundamentals(ticker: str) -> dict | None:
    try:
        info = yf.Ticker(ticker).info
    except Exception:
        return None
    if info.get("trailingPE") is None and info.get("returnOnEquity") is None:
        return None
    pct = lambda v, k=100: None if v is None else round(float(v) * k, 2)
    return {"Symbol": ticker.removesuffix(".NS"), "Name": info.get("longName") or info.get("shortName"),
            "Sector": info.get("sector"), "Industry": info.get("industry"),
            "P/E": pct(info.get("trailingPE"), 1), "P/B": pct(info.get("priceToBook"), 1),
            "ROE %": pct(info.get("returnOnEquity")),
            "Debt to Equity": pct(info.get("debtToEquity"), 0.01),  # Yahoo gives it in %
            "Dividend Yield %": pct(info.get("dividendYield"), 1),
            "Market Cap Cr": pct(info.get("marketCap"), 1e-7),
            "Fetched": datetime.now().strftime("%Y-%m-%d")}


def saved_fundamentals(path: Path = FUND_FILE) -> dict:
    if not path.exists():
        return {}
    rows = pd.read_excel(path).to_dict("records")
    return {r["Symbol"]: {c: (None if isinstance(v, float) and np.isnan(v) else v) for c, v in r.items()} for r in rows}


def pe_benchmark(sector, nifty_fund_rows: dict):
    valid = [r for r in nifty_fund_rows.values() if r.get("P/E") is not None and r["P/E"] > 0]
    peers = [r["P/E"] for r in valid if sector and r.get("Sector") == sector]
    if len(peers) >= SECTOR_MIN_PEERS:
        return float(np.median(peers)), f"{sector} median ({len(peers)} stocks)"
    if not valid:
        return None, "no Nifty 50 P/E data"
    return float(np.median([r["P/E"] for r in valid])), "Nifty 50 median"


def quality(r: dict, nifty_fund_rows: dict) -> dict:
    sector = r.get("Sector")
    bench, bench_name = pe_benchmark(sector, nifty_fund_rows)
    roe, de, p = r.get("ROE %"), r.get("Debt to Equity"), r.get("P/E")
    de_skipped = sector in NO_DEBT_TEST_SECTORS
    q = {"roe": roe, "de": de, "pe": p, "pb": r.get("P/B"), "div": r.get("Dividend Yield %"),
         "marketCapCr": r.get("Market Cap Cr"),
         "sector": sector, "industry": r.get("Industry"), "fetched": r.get("Fetched"),
         "peBench": None if bench is None else round(bench, 2), "peBenchName": bench_name, "deSkipped": de_skipped,
         "roeOk": roe is not None and roe >= ROE_MIN,
         "deOk": de_skipped or (de is not None and de < DE_MAX),
         "peOk": p is not None and bench is not None and 0 < p <= bench}
    q["star"] = bool(r) and q["roeOk"] and q["deOk"] and q["peOk"]
    return q


def clean(value):
    """JSON-safe: NaN -> null, numpy types -> Python types."""
    if isinstance(value, float) and np.isnan(value):
        return None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return clean(float(value))
    return value
