"""
NSE Data Extractor
------------------
Downloads 20 years of daily OHLC data for an NSE index or stock using yfinance,
adds a Typical Price column ((High + Low + Close) / 3) and saves it to Excel
as "<Company_name>_20y_data.xlsx" in the Data folder next to this script.

Usage:
    python NSE_Data_Extractor.py              -> uses Company_name below
    python NSE_Data_Extractor.py RELIANCE     -> any NSE symbol or known index name
    python NSE_Data_Extractor.py "Tata Steel" -> any Nifty 50 company name (see Nifty50Companies.py)
    python NSE_Data_Extractor.py ALL_NIFTY50  -> every Nifty 50 company
"""

import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import yfinance as yf

from Nifty50Companies import find_ticker, get_nifty50_companies

# ---- Change this to extract another index / stock ----
# Set to ALL_NIFTY50 to extract every Nifty 50 company in one run.
Company_name = "Nifty50"
YEARS = 20
ALL_NIFTY50 = "ALL_NIFTY50"
from nse_paths import CODE_DIR as SCRIPT_DIR, DATA_DIR  # every output file (indices and stocks) is saved here

# Stocks whose Yahoo history has a break that Yahoo does not adjust for (demergers, bad
# data). Rows before these dates are dropped so CCI / EMA are not distorted by the gap.
DATA_START_DATES = {
    "ADANIENT.NS": "2015-06-03",    # demerger
    "BAJAJ-AUTO.NS": "2008-05-26",  # Bajaj group demerger
    "BAJAJFINSV.NS": "2008-05-26",  # Bajaj group demerger
    "NESTLEIND.NS": "2010-01-08",   # bad data on Yahoo before this date
    "TMPV.NS": "2025-10-14",        # Tata Motors demerger (commercial vehicles)
}

# Friendly names for NSE indices -> Yahoo Finance tickers.
# Any name not listed here is treated as an NSE stock symbol (e.g. RELIANCE -> RELIANCE.NS).
INDEX_TICKERS = {
    "NIFTY50": "^NSEI",
    "NIFTY": "^NSEI",
    "BANKNIFTY": "^NSEBANK",
    "NIFTYBANK": "^NSEBANK",
    "NIFTYIT": "^CNXIT",
    "NIFTYNEXT50": "^NSMIDCP",
    "NIFTYMIDCAP100": "NIFTY_MIDCAP_100.NS",
    "NIFTYPHARMA": "^CNXPHARMA",
    "NIFTYAUTO": "^CNXAUTO",
    "NIFTYFMCG": "^CNXFMCG",
    "SENSEX": "^BSESN",
}


def get_ticker(company_name: str) -> str:
    """Map a company/index name to its Yahoo Finance ticker."""
    key = company_name.upper().replace(" ", "").replace("-", "").replace("_", "")
    if key in INDEX_TICKERS:
        return INDEX_TICKERS[key]
    nifty_ticker = find_ticker(company_name)  # Nifty 50 official name, short name or symbol
    if nifty_ticker:
        return nifty_ticker
    if company_name.startswith("^") or ("." in company_name and " " not in company_name):
        return company_name  # already a Yahoo ticker
    return f"{company_name.upper()}.NS"


def safe_name(name: str) -> str:
    """Remove characters that Windows file names or Excel sheet names do not allow."""
    return re.sub(r'[<>:"/\\|?*\[\]]', "_", name).strip()


def extract_data(company_name: str, years: int = YEARS, ticker: str | None = None,
                 out_dir: Path = DATA_DIR) -> Path:
    """Download `years` of daily data for `company_name` and save it to Excel."""
    ticker = ticker or get_ticker(company_name)
    company_name = safe_name(company_name)
    end = date.today()
    start = end.replace(year=end.year - years)

    print(f"Downloading {company_name} ({ticker}) from {start} to {end} ...")
    df = yf.download(ticker, start=start, end=end, interval="1d",
                     auto_adjust=False, progress=False)
    if df.empty:
        raise ValueError(f"No data returned for {company_name} ({ticker}).")

    # yfinance may return MultiIndex columns (Price, Ticker) -> flatten
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df[["Open", "High", "Low", "Close"]].dropna()
    if ticker in DATA_START_DATES:
        df = df[df.index >= DATA_START_DATES[ticker]]
    df["Typical Price"] = (df["High"] + df["Low"] + df["Close"]) / 3
    df = df.round(2)

    df.index = pd.to_datetime(df.index).tz_localize(None).date
    df.index.name = "Date"
    df = df.reset_index()

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{company_name}_{years}y_data.xlsx"
    with pd.ExcelWriter(out_file, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=company_name[:31])
        ws = writer.sheets[company_name[:31]]
        ws.freeze_panes = "A2"
        ws.column_dimensions["A"].width = 12
        for col in "BCDEF":
            ws.column_dimensions[col].width = 14
        for row in ws.iter_rows(min_row=2, min_col=1, max_col=1):
            row[0].number_format = "yyyy-mm-dd"

    print(f"Saved {len(df)} rows ({df['Date'].iloc[0]} to {df['Date'].iloc[-1]}) -> {out_file}")
    return out_file


def extract_all_nifty50(years: int = YEARS) -> None:
    """Extract every current Nifty 50 company into the Data folder."""
    companies = get_nifty50_companies()  # current list from NSE, saved list as fallback
    out_dir = DATA_DIR

    failed = []
    for number, (company, ticker) in enumerate(companies.items(), start=1):
        symbol = ticker.removesuffix(".NS")
        print(f"[{number}/{len(companies)}] {company}")
        try:
            extract_data(symbol, years, ticker=ticker, out_dir=out_dir)
        except Exception as error:  # keep going so one bad ticker does not stop the run
            print(f"    FAILED: {error}")
            failed.append(f"{company} ({ticker})")

    print(f"\nDone: {len(companies) - len(failed)} of {len(companies)} saved in {out_dir}")
    if failed:
        print("Failed: " + ", ".join(failed))


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else Company_name
    if name.upper().replace(" ", "_") == ALL_NIFTY50:
        extract_all_nifty50()
    else:
        extract_data(name)
