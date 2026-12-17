"""
Indicators Update
-----------------
Adds (or refreshes) indicator columns in the data sheet of every file in Data/
(Nifty 50 companies + the Nifty 50 index), next to Date, Open, High, Low, Close, Typical Price:

  CCI 20                CCI of the Typical Price, 20 days (same formula as CCI_EMA_Analysis.py)
  EMA 200               200-day EMA of Close (seeded with the SMA, same as the old script)
  MACD, MACD Signal,    MACD = EMA 12 - EMA 26 of Close, Signal = 9-day EMA of MACD,
  MACD Histogram        Histogram = MACD - Signal
  52W High, 52W Low     highest High / lowest Low of the last 252 trading days
  Return 6M %           Close vs Close 126 trading days ago
  Momentum 12-1M %      return from 12 months ago to 1 month ago (skips the last month,
                        the momentum measure used in Momentum_Analysis.py)

Run it after NSE_Daily_Update.py (which appends only the price columns). It rewrites each
file completely, so close the files in Excel first. Stock_Dashboard.py uses these columns.

Usage:
    python Indicators_Update.py
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd


from nse_paths import DATA_DIR

CCI_CONSTANT = 0.015


def cci(tp: pd.Series, period: int) -> tuple[pd.Series, pd.Series, pd.Series]:
    """SMA, Mean Deviation and CCI of the Typical Price."""
    sma = tp.rolling(period).mean()
    mean_dev = tp.rolling(period).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True)
    value = (tp - sma) / (CCI_CONSTANT * mean_dev)
    return sma, mean_dev, value.replace([np.inf, -np.inf], np.nan)


def ema(close: pd.Series, period: int) -> pd.Series:
    """EMA seeded with the SMA of the first `period` values, then x*k + prevEMA*(1-k)."""
    values = close.to_numpy(dtype=float)
    out = np.full(len(values), np.nan)
    if len(values) < period:
        return pd.Series(out, index=close.index)
    out[period - 1] = values[:period].mean()
    k = 2 / (period + 1)
    for i in range(period, len(values)):
        out[i] = values[i] * k + out[i - 1] * (1 - k)
    return pd.Series(out, index=close.index)

PRICE_COLS = ["Date", "Open", "High", "Low", "Close", "Typical Price"]

CCI_PERIOD = 20
TREND_EMA = 200
MACD_FAST, MACD_SLOW, MACD_SIGNAL = 12, 26, 9
YEAR_DAYS, HALF_YEAR_DAYS, MONTH_DAYS = 252, 126, 21

INDICATOR_COLS = [f"CCI {CCI_PERIOD}", f"EMA {TREND_EMA}", "MACD", "MACD Signal", "MACD Histogram",
                  "52W High", "52W Low", "Return 6M %", "Momentum 12-1M %"]


def ema_skip_nan(values: pd.Series, period: int) -> pd.Series:
    """EMA of a series that starts with NaNs (e.g. the MACD line)."""
    valid = values.dropna()
    return ema(valid, period).reindex(values.index)


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Return the price columns plus the indicator columns."""
    out = df[PRICE_COLS].copy()
    close = out["Close"]
    out[f"CCI {CCI_PERIOD}"] = cci(out["Typical Price"], CCI_PERIOD)[2]
    out[f"EMA {TREND_EMA}"] = ema(close, TREND_EMA)
    macd = ema(close, MACD_FAST) - ema(close, MACD_SLOW)
    out["MACD"] = macd
    out["MACD Signal"] = ema_skip_nan(macd, MACD_SIGNAL)
    out["MACD Histogram"] = out["MACD"] - out["MACD Signal"]
    out["52W High"] = out["High"].rolling(YEAR_DAYS, min_periods=1).max()
    out["52W Low"] = out["Low"].rolling(YEAR_DAYS, min_periods=1).min()
    out["Return 6M %"] = (close / close.shift(HALF_YEAR_DAYS) - 1) * 100
    out["Momentum 12-1M %"] = (close.shift(MONTH_DAYS) / close.shift(YEAR_DAYS) - 1) * 100
    return out


def is_current(path: Path) -> bool:
    """True if the file already has indicator values on its last row."""
    ws = openpyxl.load_workbook(path, read_only=True).active
    header = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    if header[:len(PRICE_COLS) + len(INDICATOR_COLS)] != PRICE_COLS + INDICATOR_COLS:
        return False
    last = None
    for last in ws.iter_rows(min_row=ws.max_row, max_row=ws.max_row, values_only=True):
        pass
    return last is not None and last[header.index(f"EMA {TREND_EMA}")] is not None


def update_file(path: Path) -> str:
    """Recompute the indicators of one file and save it (same sheet name)."""
    sheet = openpyxl.load_workbook(path, read_only=True).sheetnames[0]
    df = pd.read_excel(path, sheet_name=sheet)
    df["Date"] = pd.to_datetime(df["Date"])
    out = add_indicators(df)
    out[INDICATOR_COLS] = out[INDICATOR_COLS].round(2)
    try:
        with pd.ExcelWriter(path, engine="openpyxl") as w:
            out.to_excel(w, sheet_name=sheet, index=False)
            ws = w.sheets[sheet]
            ws.freeze_panes = "B2"
            ws.column_dimensions["A"].width = 12
            for i in range(2, len(out.columns) + 1):
                ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 15
            for (cell,) in ws.iter_rows(min_row=2, max_col=1):
                cell.number_format = "yyyy-mm-dd"
    except PermissionError:
        return f"{path.name}: NOT SAVED - file is open in Excel"
    return f"{path.name}: {len(out)} rows, last {out['Date'].iloc[-1].date()}"


def data_files() -> list[Path]:
    return sorted(DATA_DIR.glob("*_20y_data.xlsx"))


def update_all(only_stale: bool = False) -> None:
    files = data_files()
    if only_stale:
        files = [f for f in files if not is_current(f)]
    if not files:
        return
    print(f"Updating indicators in {len(files)} file(s) ...")
    with ProcessPoolExecutor(max_workers=7) as pool:
        for message in pool.map(update_file, files):
            print("  " + message)


if __name__ == "__main__":
    update_all()
