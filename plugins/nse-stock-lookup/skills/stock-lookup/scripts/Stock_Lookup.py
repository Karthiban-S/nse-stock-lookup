"""
Stock Lookup
------------
Rates ANY NSE or BSE listed stock with the same stars as the Nifty 50 dashboard
(rules in Rating_Rules.py), plus the untested Quality & value star and a 15% stop loss.

  1. Finds the company from a name ("Tata Elxsi"), an NSE symbol ("IRCTC"), a BSE code
     ("500325") or a Yahoo ticker ("TATAELXSI.NS"). NSE is used when a stock is on both
     exchanges unless BSE is asked for. If several companies match, it asks which one.
  2. Downloads 20 years of prices the first time (later lookups add only the missing days)
     into Data_Lookup/, and adds the indicator columns. Nifty 50 stocks use their files in Data/.
  3. Rates it. Momentum is compared with the 15th-best Nifty 50 stock and the P/E with the
     Nifty 50 stocks of the same sector, both taken from the current Dashboard.html.
  4. Saves Lookup/Lookup_<SYMBOL>_<EXCHANGE>.html and a row in Lookup/Lookup_History.xlsx.

Usage:
    python Stock_Lookup.py --serve            # dashboard with a working search box at http://127.0.0.1:8050
    python Stock_Lookup.py "Tata Elxsi"       # command line; add --bse for the BSE listing
    python Stock_Lookup.py "Tata Elxsi" --json   # full result as JSON (for AI assistants / scripts)

Run Stock_Dashboard.py first (the lookup compares against its Nifty 50 figures).
The server only listens on this computer (127.0.0.1). Stop it with Ctrl+C.
"""

import argparse
import contextlib
import sys
import json
import re
import threading
import webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd
import yfinance as yf

import Indicators_Update as ind
import NSE_Daily_Update as upd
import Rating_Rules as rr
import Stock_Dashboard as dash
from Nifty50Companies import NIFTY50_COMPANIES, SHORT_NAMES

from nse_paths import CODE_DIR as SCRIPT_DIR, HOME
LOOKUP_DIR = HOME / "Lookup"
DATA_LOOKUP = HOME / "Data_Lookup"
HISTORY_FILE = LOOKUP_DIR / "Lookup_History.xlsx"
FUND_LOOKUP = DATA_LOOKUP / "Fundamentals_Lookup.xlsx"
TEMPLATE = SCRIPT_DIR / "lookup_template.html"
PORT = 8050

YEARS = 20
SMALL_COMPANY_CR = 20_000   # below this market cap (Rs crore) the page warns it is a smaller company
BIG_MOVE = 0.30             # one-day Close moves above this are flagged (split, demerger or bad data)
STALE_DAYS = 7              # last price older than this is flagged (suspended / rarely traded)

TICKER_RE = re.compile(r"^[A-Z0-9&\-]{1,20}\.(NS|BO)$")
EXCHANGE_OF = {"NS": "NSE", "BO": "BSE"}
NIFTY_TICKERS = {t: n for n, t in SHORT_NAMES.items()}           # ticker -> short name
NIFTY_BY_KEY = {}                                                 # symbol / names -> ticker
for full, t in NIFTY50_COMPANIES.items():
    NIFTY_BY_KEY[t.removesuffix(".NS").lower()] = t
    NIFTY_BY_KEY[full.lower()] = t
for short, t in SHORT_NAMES.items():
    NIFTY_BY_KEY[short.lower()] = t

LOCK = threading.Lock()   # one lookup at a time (Excel files, Yahoo rate limits)


class LookupError_(Exception):
    """A problem to show to the user as a plain message."""


# ---------------------------------------------------------------- 1. find the company
def candidate(ticker: str, name: str) -> dict:
    return {"ticker": ticker, "name": name, "exchange": EXCHANGE_OF[ticker[-2:]]}


def resolve(query: str, exchange: str = "") -> tuple[dict | None, list[dict]]:
    """(chosen candidate, []) or (None, candidates to choose from)."""
    q = query.strip()
    want_bse = exchange.upper() == "BSE"
    if not q:
        raise LookupError_("Type a company name, NSE symbol or BSE code.")
    if TICKER_RE.match(q.upper()):
        return candidate(q.upper(), q.upper()), []
    if re.fullmatch(r"\d{6}", q):                                   # BSE scrip code
        raise LookupError_(f"Yahoo Finance doesn't recognise BSE codes such as {q}. Type the company name "
                           "or symbol instead and choose BSE as the exchange.")
    nifty = NIFTY_BY_KEY.get(q.lower())
    if nifty:
        base = nifty.removesuffix(".NS")
        return candidate(base + (".BO" if want_bse else ".NS"), NIFTY_TICKERS.get(nifty, base)), []

    groups = search(q)
    guessed = False
    if not groups and re.fullmatch(r"[A-Za-z0-9&\-]{2,20}", q):     # not found by name: try as a symbol
        groups = {q.upper(): {"NS": q.upper(), "BO": q.upper()}}
    if not groups and " " in q:                                     # misspelt? search the first word
        groups, guessed = search(q.split()[0]), True
    if not groups:
        raise LookupError_(f'No NSE or BSE stock found for "{q}". Check the spelling or use the NSE symbol.')

    def pick(base, listings):
        suffix = "BO" if (want_bse and "BO" in listings) or "NS" not in listings else "NS"
        return candidate(f"{base}.{suffix}", listings[suffix])

    exact = [b for b in groups if b.lower() == q.lower()]
    if not guessed and (len(groups) == 1 or exact):
        base = exact[0] if exact else next(iter(groups))
        return pick(base, groups[base]), []
    return None, [pick(b, l) for b, l in list(groups.items())[:8]]


def search(q: str) -> dict:
    """Yahoo search -> {base symbol: {"NS"/"BO": company name}} for NSE / BSE listings."""
    try:
        quotes = yf.Search(q, max_results=12).quotes
    except Exception as error:
        raise LookupError_(f"Yahoo search failed ({error}). Try the NSE symbol instead.")
    groups: dict[str, dict] = {}
    for x in quotes:
        sym, ex = x.get("symbol", ""), x.get("exchange")
        if ex not in ("NSI", "BSE") or not TICKER_RE.match(sym):
            continue
        base = sym.rsplit(".", 1)[0]
        groups.setdefault(base, {})[sym[-2:]] = x.get("longname") or x.get("shortname") or base
    return groups


# ---------------------------------------------------------------- 2. prices + indicators
def file_key(ticker: str) -> str:
    base, suffix = ticker.rsplit(".", 1)
    return f"{re.sub(r'[^A-Za-z0-9]+', '_', base)}_{EXCHANGE_OF[suffix]}"


def price_file(ticker: str) -> tuple[Path, list[str]]:
    """Path of an up-to-date price + indicator file for the ticker, and any warnings."""
    notes = []
    if ticker in NIFTY50_COMPANIES.values():                     # Nifty 50: kept current by the daily update
        path = rr.DATA_DIR / f"{ticker.removesuffix('.NS')}_20y_data.xlsx"
        if path.exists():
            if not ind.is_current(path):
                ind.update_file(path)
            return path, notes

    DATA_LOOKUP.mkdir(parents=True, exist_ok=True)
    path = DATA_LOOKUP / f"{file_key(ticker)}_{YEARS}y_data.xlsx"
    until = upd.last_complete_day()
    if path.exists():
        old = pd.read_excel(path)[ind.PRICE_COLS]
        old["Date"] = pd.to_datetime(old["Date"])
        new = upd.fetch_new_rows(ticker, old["Date"].iloc[-1].date(), until)
        if new.empty and ind.is_current(path):
            return path, notes
    else:
        old = pd.DataFrame(columns=ind.PRICE_COLS)
        start = until - timedelta(days=round(365.25 * YEARS) + 1)
        new = upd.fetch_new_rows(ticker, start, until)
        if new.empty:
            raise LookupError_(f"Yahoo Finance has no price data for {ticker}.")
    if not new.empty:
        new = new.reset_index().rename(columns={"index": "Date"})
        new["Date"] = pd.to_datetime(new["Date"])
        old = pd.concat([old, new], ignore_index=True) if len(old) else new
    old[ind.PRICE_COLS].to_excel(path, sheet_name=file_key(ticker)[:31], index=False)
    print("  " + ind.update_file(path))
    return path, notes


def data_warnings(df: pd.DataFrame, until) -> list[str]:
    notes = []
    if len(df) < ind.YEAR_DAYS:
        notes.append(f"Only {len(df)} trading days of prices (listed recently?). The EMA 200, momentum and "
                     "52-week figures need about a year, so those stars may be missing.")
    last = df["Date"].iloc[-1].date()
    if (until - last).days > STALE_DAYS:
        notes.append(f"The last price is from {last:%d %b %Y}. The stock may be suspended or rarely traded.")
    moves = df["Close"].pct_change().abs()
    recent = df.loc[(moves > BIG_MOVE) & (df["Date"] >= df["Date"].iloc[-1] - pd.Timedelta(days=730)), "Date"]
    if len(recent):
        days = ", ".join(f"{d:%d %b %Y}" for d in recent.head(3))
        notes.append(f"The close moved more than {BIG_MOVE:.0%} in one day on {days}: possibly a split, "
                     "demerger or bad data, so indicators around that date may be wrong.")
    return notes


# ---------------------------------------------------------------- 3. fundamentals
def lookup_fundamentals(ticker: str) -> dict | None:
    DATA_LOOKUP.mkdir(parents=True, exist_ok=True)
    saved = rr.saved_fundamentals(FUND_LOOKUP)
    row = rr.fetch_fundamentals(ticker)
    if row:
        row["Symbol"] = ticker
        saved[ticker] = row
        try:
            pd.DataFrame(saved.values()).sort_values("Symbol").to_excel(FUND_LOOKUP, index=False)
        except PermissionError:
            print(f"  {FUND_LOOKUP.name} is open in Excel - not saved")
    return saved.get(ticker)


def dashboard_reference() -> dict:
    """Nifty 50 figures the lookup is compared with: from the current Dashboard.html."""
    if not dash.OUT_FILE.exists():
        raise LookupError_("Dashboard.html not found. First run: python Stock_Lookup.py --setup")
    html = dash.OUT_FILE.read_text(encoding="utf-8")
    data = json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S).group(1))
    symbols = {s["symbol"] for s in data["stocks"]}
    fund = {k: v for k, v in rr.saved_fundamentals().items() if k in symbols}
    return {"asOf": data["asOf"], "moms": [s["mom"] for s in data["stocks"]], "fund": fund}


# ---------------------------------------------------------------- 4. rate + save
def rate(chosen: dict, query: str) -> dict:
    ticker = chosen["ticker"]
    ref = dashboard_reference()
    print(f"Rating {ticker} ...")
    path, notes = price_file(ticker)
    df = rr.load(path)
    if ticker.endswith(".BO") and len(df) < ind.YEAR_DAYS:      # Yahoo often has little BSE history
        try:
            ns_path, _ = price_file(ticker[:-3] + ".NS")
            ns_df = rr.load(ns_path)
        except LookupError_:
            ns_df = None
        if ns_df is not None and len(ns_df) > len(df):
            notes.append(f"Yahoo has only {len(df)} days of BSE prices for this stock, so the rating uses its "
                         f"NSE prices ({len(ns_df)} days). The same share trades at nearly the same price on both.")
            df = ns_df
    if len(df) < 40:
        raise LookupError_(f"{ticker} has only {len(df)} days of prices - too few to rate.")
    fund = lookup_fundamentals(ticker)
    name = NIFTY_TICKERS.get(ticker) or NIFTY_TICKERS.get(ticker[:-3] + ".NS") \
        or (fund or {}).get("Name") or chosen["name"]
    stock = rr.rate_stock(name, ticker.rsplit(".", 1)[0], df)
    rr.finish(stock, fund, ref["fund"], ref["moms"])

    in_nifty = ticker[:-3] + ".NS" in NIFTY50_COMPANIES.values()
    notes += data_warnings(df, upd.last_complete_day())
    if not in_nifty:
        notes.append("Not a Nifty 50 stock: these rules were only ever tested on Nifty 50 stocks.")
    cap = (fund or {}).get("Market Cap Cr")
    if cap is not None and cap < SMALL_COMPANY_CR:
        notes.append(f"Smaller company (market cap about Rs {cap:,.0f} crore): prices can move more sharply, "
                     "so a 15% stop may be hit more often.")
    if not fund:
        notes.append("Yahoo has no fundamentals for this stock, so the Quality & value star can't be checked.")
    if stock["lastDate"] != ref["asOf"]:
        notes.append(f"Momentum is compared with the Nifty 50 dashboard of {ref['asOf']}; prices here are up to "
                     f"{stock['lastDate']}. Rebuild the dashboard to compare the same day.")
    stock.update({"ticker": ticker, "exchange": EXCHANGE_OF[ticker[-2:]], "inNifty": in_nifty, "notes": notes})
    stock = rr.clean(stock)

    LOOKUP_DIR.mkdir(parents=True, exist_ok=True)
    page = f"Lookup_{file_key(ticker)}.html"
    data = {"stock": stock, "rules": rr.RULES, "built": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "dashboardAsOf": ref["asOf"]}
    (LOOKUP_DIR / page).write_text(dash.render(TEMPLATE, data), encoding="utf-8")
    save_history(query, stock, page)
    return {"status": "ok", "stock": stock, "page": page}


def save_history(query: str, s: dict, page: str) -> None:
    q = s["quality"]
    row = {"When": datetime.now().strftime("%Y-%m-%d %H:%M"), "Query": query, "Ticker": s["ticker"],
           "Name": s["name"], "Exchange": s["exchange"], "Price Date": s["lastDate"], "Price": s["close"],
           "Stop Loss": s["stop"], "Stars": s["stars"],
           "CCI": s["star"]["cci"], "Momentum": s["star"]["mom"], "52W-low Bounce": s["star"]["low"],
           "Success > 50%": s["star"]["success"], "Uptrend": s["star"]["trend"], "Quality & Value": q["star"],
           "ROE %": q["roe"], "Debt to Equity": q["de"], "P/E": q["pe"], "Sector P/E": q["peBench"], "Page": page}
    history = pd.DataFrame([row])
    if HISTORY_FILE.exists():
        history = pd.concat([pd.read_excel(HISTORY_FILE), history], ignore_index=True)
    try:
        history.to_excel(HISTORY_FILE, index=False)
    except PermissionError:
        print(f"  {HISTORY_FILE.name} is open in Excel - this lookup was not added to it")


def recent(limit: int = 12) -> list[dict]:
    if not HISTORY_FILE.exists():
        return []
    h = pd.read_excel(HISTORY_FILE).iloc[::-1].drop_duplicates("Ticker").head(limit)
    return [{"ticker": r["Ticker"], "name": r["Name"], "stars": int(r["Stars"]),
             "quality": bool(r["Quality & Value"]), "when": r["When"]} for _, r in h.iterrows()]


def lookup(query: str = "", exchange: str = "", ticker: str = "") -> dict:
    """Entry point for the server and the command line."""
    with LOCK:
        try:
            if ticker:
                if not TICKER_RE.match(ticker):
                    raise LookupError_("Unknown ticker format.")
                chosen, choices = candidate(ticker, ticker), []
            else:
                chosen, choices = resolve(query, exchange)
            if chosen is None:
                return {"status": "choose", "candidates": choices}
            return rate(chosen, query or ticker)
        except LookupError_ as error:
            return {"status": "error", "message": str(error)}
        except Exception as error:  # show unexpected problems instead of crashing the server
            return {"status": "error", "message": f"Lookup failed: {error}"}


# ---------------------------------------------------------------- local server
class Handler(BaseHTTPRequestHandler):
    def send(self, body: bytes, kind: str, code: int = 200):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data):
        self.send(json.dumps(data, separators=(",", ":")).encode(), "application/json")

    def do_GET(self):
        url = urlparse(self.path)
        args = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path in ("/", "/Dashboard.html"):
            if not dash.OUT_FILE.exists():
                return self.send(b"Dashboard.html not found - run python Stock_Dashboard.py", "text/plain", 404)
            return self.send(dash.OUT_FILE.read_bytes(), "text/html; charset=utf-8")
        if url.path == "/api/lookup":
            return self.send_json(lookup(args.get("q", ""), args.get("exchange", ""), args.get("ticker", "")))
        if url.path == "/api/history":
            return self.send_json({"items": recent()})
        page = re.fullmatch(r"/Lookup/(Lookup_[A-Za-z0-9_]+\.html)", url.path)
        if page and (LOOKUP_DIR / page.group(1)).exists():
            return self.send((LOOKUP_DIR / page.group(1)).read_bytes(), "text/html; charset=utf-8")
        self.send(b"Not found", "text/plain", 404)

    def log_message(self, fmt, *args):  # one short line per lookup only
        if "/api/lookup" in self.path:
            print(f"  {datetime.now():%H:%M:%S} {urlparse(self.path).query}")


def serve(port: int, open_browser: bool):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}"
    print(f"Dashboard with stock lookup: {url}   (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


# ---------------------------------------------------------------- command line
def print_result(r: dict):
    s = r["stock"]
    print(f"\n{s['name']} ({s['ticker']}) - {s['stars']}/5 stars" + (" + Quality" if s["quality"]["star"] else ""))
    for key, label in (("cci", "CCI"), ("mom", "Momentum"), ("low", "52W-low bounce"),
                       ("success", "Success > 50%"), ("trend", "Uptrend")):
        print(f"  {'*' if s['star'][key] else '-'} {label}")
    print(f"  {'*' if s['quality']['star'] else '-'} Quality & value (untested)")
    print(f"Price Rs {s['close']:,.2f} on {s['lastDate']}   stop loss Rs {s['stop']:,.2f}")
    for note in s["notes"]:
        print("  ! " + note)
    print(f"Saved: {LOOKUP_DIR / r['page']}")


def setup(update_only: bool = False):
    """Download (setup) or update the Nifty 50 data, then rebuild Dashboard.html."""
    import NSE_Data_Extractor as extractor
    if update_only:
        upd.update_all()
    else:
        missing = [t for t in NIFTY50_COMPANIES.values()
                   if not (rr.DATA_DIR / f"{t.removesuffix('.NS')}_{YEARS}y_data.xlsx").exists()]
        if missing:
            extractor.extract_all_nifty50()
        if not (rr.DATA_DIR / f"Nifty50_{YEARS}y_data.xlsx").exists():
            extractor.extract_data("Nifty50")
        upd.update_all()  # the download stops at yesterday; add the latest complete day
    dash.main()


def print_json(query: str, exchange: str):
    """For AI assistants and other programs: one JSON object, no prompts, no chart data."""
    with contextlib.redirect_stdout(sys.stderr):
        r = lookup(query, exchange)
    if r["status"] == "ok":
        r["stock"].pop("chart", None)
        r["page"] = str(LOOKUP_DIR / r["page"])
        r["rules"] = rr.RULES
    print(json.dumps(r, indent=1, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description="Rate any NSE / BSE stock with the dashboard's stars.")
    parser.add_argument("query", nargs="?", help='company name, NSE symbol or BSE code, e.g. "Tata Elxsi"')
    parser.add_argument("--bse", action="store_true", help="use the BSE listing")
    parser.add_argument("--serve", action="store_true", help="start the dashboard with the search box")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser with --serve")
    parser.add_argument("--setup", action="store_true",
                        help="first run: download 20 years of Nifty 50 data (a few minutes) and build the dashboard")
    parser.add_argument("--update", action="store_true",
                        help="add the latest prices to the Nifty 50 files and rebuild the dashboard")
    parser.add_argument("--json", action="store_true",
                        help="print the full result as JSON on stdout (progress goes to stderr); never asks questions")
    a = parser.parse_args()
    if a.setup or a.update:
        return setup(update_only=a.update)
    if a.serve:
        return serve(a.port, not a.no_browser)
    if not a.query:
        parser.error('give a company, e.g. python Stock_Lookup.py "Tata Elxsi", or use --serve')
    if a.json:
        return print_json(a.query, "BSE" if a.bse else "")
    r = lookup(a.query, "BSE" if a.bse else "")
    if r["status"] == "choose":
        for i, c in enumerate(r["candidates"], 1):
            print(f"  {i}. {c['name']} ({c['ticker']})")
        try:
            pick = int(input("Which one? ")) - 1
            r = lookup(ticker=r["candidates"][pick]["ticker"])
        except (EOFError, ValueError, IndexError):
            return print("No choice made.")
    if r["status"] == "error":
        return print(r["message"])
    print_result(r)


if __name__ == "__main__":
    main()
