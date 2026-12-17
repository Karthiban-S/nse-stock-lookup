---
name: stock-lookup
description: Rate any NSE or BSE listed Indian stock with a 5-star checklist (CCI, momentum, 52-week-low bounce, past CCI/MACD success, uptrend) plus an untested Quality & value star and a 15% stop loss, then explain the result in plain words. Use when the user asks to rate, check, score, look up or analyse a named Indian stock or company, e.g. "rate Tata Elxsi", "how many stars does IRCTC get", "check Reliance on BSE", or "/stock-lookup Swiggy". Also sets up, updates or opens the local Nifty 50 dashboard.
---

# Stock lookup

Rates one NSE or BSE company with the same rules as the bundled Nifty 50 dashboard and explains it.
All the work is done by the Python scripts in the `scripts` folder next to this file; this skill
only runs them and explains the output.

- **Scripts:** `<this skill's folder>/scripts` (the folder this SKILL.md is in, plus `/scripts`).
  Quote the path when it contains spaces. Below, `SCRIPTS` means that folder.
- **Python:** use `python`; if that is not found, use `python3`.
- **Working folder:** downloads and results go to `~/NSE-Stock-Lookup`
  (or the folder in the `NSE_LOOKUP_HOME` environment variable).

## First use

1. Install the Python packages once (needs Python 3.10+):
   ```
   python -m pip install -r "SCRIPTS/requirements.txt"
   ```
   Ask the user before installing packages.
2. If `~/NSE-Stock-Lookup/Dashboard.html` does not exist, download the Nifty 50 data and build
   the dashboard (about 3-5 minutes, 20 years of prices from Yahoo Finance for 51 files):
   ```
   python "SCRIPTS/Stock_Lookup.py" --setup
   ```

## Rating a stock

1. **Get the company.** Take the company name, NSE symbol or Yahoo ticker from the request.
   If the user wants the BSE listing, add `--bse`. If no company was named, ask for one.
   A 6-digit BSE code (like 500325) does not work on Yahoo: ask for the company name instead.

2. **Make sure the Nifty 50 figures are current** (momentum and P/E are compared with them).
   Find `"asOf":"YYYY-MM-DD"` in `~/NSE-Stock-Lookup/Dashboard.html`. If it is older than the
   last trading day (weekdays; Indian market prices are final after 4 pm IST), run:
   ```
   python "SCRIPTS/Stock_Lookup.py" --update
   ```
   It may report a company as "skipped (big price change)" (a one-day move above 30%, usually a
   split or demerger); tell the user.

3. **Run the lookup** (the first lookup of a stock takes 10-30 seconds):
   ```
   python "SCRIPTS/Stock_Lookup.py" "<company>" --json
   ```
   Progress messages go to stderr; stdout is one JSON object with `status`:
   - `"ok"`: the rating is in `stock`, the saved page path in `page`, the rule settings in `rules`.
   - `"choose"`: several companies match. Show `candidates` (name + ticker) and ask the user which
     one, then run again with the chosen ticker, e.g. `python "SCRIPTS/Stock_Lookup.py" TATAELXSI.NS --json`.
     Never pick one yourself unless one name matches the request exactly.
   - `"error"`: tell the user the `message` in plain words.

4. **Explain the result** using the fields below. Keep it short and plain.

## Reading the JSON (`stock`)

| Field | Meaning |
|---|---|
| `name`, `ticker`, `exchange`, `lastDate`, `close` | company, listing, date and price used |
| `stop` | suggested stop loss = 15% below `close` |
| `stars` | tested stars out of 5 |
| `star.cci` | CCI 20 crossed above 0 in the last 10 days and is above 0 (`cci` = today's value) |
| `star.mom` | 12-1 month return `mom` is positive and at least `momCutoff` (the 15th-best Nifty 50 stock); `momRank` of `momOf` is where it would rank among them |
| `star.low` | touched its 52-week low `lowValue` within 63 days (`daysSinceLow`) and is now 10%+ above it (`aboveLowPct`) |
| `star.success` | past CCI and MACD buy signals both won more than 50% (`cciSuccess`/`cciTrades`, `macdSuccess`/`macdTrades`, each needs 8+ trades; test trade = buy next open, hold 84 trading days, 15% stop, 0.12% costs); `anyDay` = how often buying on any random day won |
| `star.trend` | close above the 200-day EMA (`ema`) |
| `quality.star` | extra, untested star: ROE `quality.roe` >= 15%, Debt/Equity `quality.de` < 1 (skipped for financial companies, `quality.deSkipped`), P/E `quality.pe` <= `quality.peBench` (`quality.peBenchName`) |
| `macdState` | MACD above (Bullish) or below (Bearish) its signal line |
| `notes` | warnings: always pass every one on to the user |

## How to write the answer

- Start with one line: company, stars out of 5, "+ Quality" if `quality.star`, price and stop loss
  (for example: "Tata Elxsi (NSE): 1/5 stars, price Rs 3,658.60 on 16 Dec 2026, stop loss Rs 3,109.81").
- Then a small table of the 5 stars + Quality: got it or not, and the one-line reason with the numbers.
- Pass on every item in `notes`.
- If `star.success` is true but `cciSuccess`/`macdSuccess` are not clearly above `anyDay`,
  say the signals did no better than buying on a random day.
- Give the saved page path (`page`); it has price, CCI and MACD charts. For the full dashboard with
  a search box, the user can run `python "SCRIPTS/Stock_Lookup.py" --serve`
  (opens http://127.0.0.1:8050; it only listens on their own computer; Ctrl+C stops it).
- End with: "Past results don't guarantee future performance, and this isn't investment advice."

## Rules

- Do not tell the user to buy or sell, or how much to invest. Describe what the rules say.
  If asked for personal advice, say you are not a licensed adviser and suggest a SEBI-registered
  investment adviser.
- Do not change the rule settings (in `SCRIPTS/Rating_Rules.py`) unless the user asks.
- When relevant, remind the user that the rules were back-tested only on Nifty 50 stocks and that,
  tested fairly (after costs and tax, on years they were not tuned on), none of them beat simply
  holding the Nifty 50.
