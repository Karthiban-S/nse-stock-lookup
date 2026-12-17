"""
NSE Daily Update
----------------
Brings every Nifty 50 company file (and the index files in INDICES) in the
Data folder up to date:
  1. Loops through the indices in INDICES, then the companies in Nifty50Companies.py
  2. Reads the last row (date) of each company's Excel file
  3. Downloads the missing days from yfinance up to today
  4. Appends them (Date, Open, High, Low, Close, Typical Price) to the same file

If any new day's Close moves more than 30% from the previous Close (usually a
demerger, split or bad data), it shows the move and asks whether to continue
updating that company.

A company with no file yet (e.g. a new Nifty 50 entrant) gets a full 20-year
download through NSE_Data_Extractor.py.

Usage:
    python NSE_Daily_Update.py
"""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import openpyxl
import pandas as pd
import yfinance as yf

import NSE_Data_Extractor as extractor  # reuse its settings and full-download function
from Nifty50Companies import get_nifty50_companies

PRICE_CHANGE_LIMIT = 0.30  # ask before appending a day that moves more than 30%
IST = timezone(timedelta(hours=5, minutes=30))
MARKET_DATA_READY = (16, 0)  # after 4:00 pm IST today's candle is treated as final

# Indices updated along with the companies: file name -> Yahoo Finance ticker.
# Their files are named after the key (e.g. Data/Nifty50_20y_data.xlsx).
INDICES = {
    "Nifty50": "^NSEI",
}


def file_name(company: str, ticker: str) -> str:
    """Name the extractor uses for the file: index name for indices, else the NSE symbol."""
    return company if company in INDICES else ticker.removesuffix(".NS")


def data_file(company: str, ticker: str, data_dir: Path) -> Path:
    """Path of a company's / index's Excel file, named the same way the extractor names it."""
    return data_dir / f"{extractor.safe_name(file_name(company, ticker))}_{extractor.YEARS}y_data.xlsx"


def last_complete_day() -> date:
    """Today in IST once the market data is final, otherwise yesterday."""
    now = datetime.now(IST)
    if (now.hour, now.minute) >= MARKET_DATA_READY:
        return now.date()
    return now.date() - timedelta(days=1)


def fetch_new_rows(ticker: str, after: date, until: date) -> pd.DataFrame:
    """Daily OHLC + Typical Price for the days after `after` up to and including `until`."""
    if after >= until:
        return pd.DataFrame()
    df = yf.download(ticker, start=after + timedelta(days=1), end=until + timedelta(days=1),
                     interval="1d", auto_adjust=False, progress=False)
    if df.empty:
        return df
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    df = df[["Open", "High", "Low", "Close"]].dropna()
    df["Typical Price"] = (df["High"] + df["Low"] + df["Close"]) / 3
    df = df.round(2)
    df.index = pd.to_datetime(df.index).tz_localize(None).date
    return df[(df.index > after) & (df.index <= until)]


def big_moves(df: pd.DataFrame, previous_close: float) -> list[str]:
    """Describe each new day whose Close moved more than PRICE_CHANGE_LIMIT."""
    closes = [previous_close] + df["Close"].tolist()
    moves = []
    for day, before, after in zip(df.index, closes, closes[1:]):
        change = after / before - 1
        if abs(change) > PRICE_CHANGE_LIMIT:
            moves.append(f"{day}: Close {before:,.2f} -> {after:,.2f} ({change:+.1%})")
    return moves


def ask_to_continue(company: str, moves: list[str]) -> bool:
    print(f"    WARNING: price change above {PRICE_CHANGE_LIMIT:.0%} for {company}:")
    for move in moves:
        print(f"      {move}")
    try:
        answer = input(f"    Continue updating {company}? (y/n): ")
    except EOFError:  # no keyboard (e.g. run by a scheduler) -> do not append
        answer = "n"
    return answer.strip().lower() in ("y", "yes")


def update_company(company: str, ticker: str, data_dir: Path, until: date) -> str:
    """Append the missing days to one company file. Returns a short status."""
    path = data_file(company, ticker, data_dir)
    if not path.exists():
        print("    No data file yet -> downloading full history")
        extractor.extract_data(file_name(company, ticker), ticker=ticker, out_dir=data_dir)
        return "created"

    wb = openpyxl.load_workbook(path)
    ws = wb.active
    last_row = ws.max_row
    last_date = ws.cell(last_row, 1).value
    last_date = last_date.date() if isinstance(last_date, datetime) else last_date
    last_close = ws.cell(last_row, 5).value

    new_rows = fetch_new_rows(ticker, last_date, until)
    if new_rows.empty:
        print(f"    Up to date (last row {last_date})")
        return "up to date"

    moves = big_moves(new_rows, last_close)
    if moves and not ask_to_continue(company, moves):
        print("    Skipped - file not changed")
        return "skipped (big price change)"

    for day, row in new_rows.iterrows():
        ws.append([day, row["Open"], row["High"], row["Low"], row["Close"], row["Typical Price"]])
        ws.cell(ws.max_row, 1).number_format = "yyyy-mm-dd"
    wb.save(path)
    print(f"    Added {len(new_rows)} row(s): {new_rows.index[0]} to {new_rows.index[-1]}")
    return f"added {len(new_rows)}"


def update_all(data_dir: Path = extractor.DATA_DIR) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    # indices first, then the current Nifty 50 list from NSE (saved list as fallback)
    companies = {**INDICES, **get_nifty50_companies()}
    until = last_complete_day()
    print(f"Updating {len(INDICES)} index(es) and {len(companies) - len(INDICES)} companies "
          f"in {data_dir} up to {until}\n")

    results = {}
    for number, (company, ticker) in enumerate(companies.items(), start=1):
        print(f"[{number}/{len(companies)}] {company} ({ticker})")
        try:
            results[company] = update_company(company, ticker, data_dir, until)
        except PermissionError:
            print("    FAILED: file is open in Excel - close it and run again")
            results[company] = "failed (file open)"
        except Exception as error:  # keep going so one company does not stop the run
            print(f"    FAILED: {error}")
            results[company] = "failed"

    print("\nSummary")
    for status in sorted(set(results.values())):
        names = [c for c, s in results.items() if s == status]
        shown = ", ".join(names) if len(names) <= 10 else f"{len(names)} companies"
        print(f"  {status}: {shown}")


if __name__ == "__main__":
    update_all()
