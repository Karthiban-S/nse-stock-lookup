# NSE Stock Lookup: a Claude Code plugin

Rate any **NSE or BSE** listed Indian stock out of **5 stars** for a 3–4 month hold, with a suggested **stop loss**. You can ask Claude, run one command, or use a local dashboard with a search box.

> **Not investment advice.** This is a research tool. Past results don't guarantee future performance. In the author's back-tests (Nifty 50, 2008–2026, after costs and tax, judged on years the rules weren't tuned on), none of these indicator rules beat simply holding the Nifty 50 index. For decisions about your money, talk to a SEBI-registered investment adviser.

## What you get

| Star | Rule |
|---|---|
| **CCI** | CCI 20 crossed above 0 in the last 10 trading days and is still above 0 |
| **Momentum** | 12-month return (skipping the last month) is positive and at least as high as the 15th-best Nifty 50 stock |
| **52-week low bounce** | Touched its 52-week low in the last 3 months and is now at least 10% above it |
| **Success rate** | In the stock's own history, both CCI buy signals (CCI crossing above 0) and MACD buy signals (MACD crossing its signal line) made money more than 50% of the time, with at least 8 trades each. Each test trade buys at the next day's open, holds 84 trading days, uses a 15% stop and pays 0.12% costs each way. |
| **Uptrend** | Close above the 200-day EMA |
| **+ Quality** (extra, untested) | ROE at least 15%, Debt to Equity below 1 (not checked for banks and finance companies), and P/E no higher than the median P/E of Nifty 50 stocks in the same sector |

**Suggested stop loss:** 15% below the latest close.

**Warnings the tool shows when they apply:**
- The stock isn't a Nifty 50 stock (the rules were only tested on those).
- Less than a year of prices.
- A smaller company (under ₹20,000 crore).
- Old prices (possibly suspended).
- A one-day move above 30% in the last 2 years (split, demerger or bad data).
- No fundamentals available.

## Install

### In Claude Code

```
/plugin marketplace add Karthiban-S/nse-stock-lookup
/plugin install nse-stock-lookup@nse-stock-lookup
```

Then ask Claude, for example *"rate Tata Elxsi"* or *"check Reliance on BSE"*, or type `/stock-lookup IRCTC`. The first time, Claude asks before installing the Python packages. It then downloads the Nifty 50 data, which takes about 3–5 minutes.

### Without Claude

You need Python 3.10 or newer. The scripts are in `plugins/nse-stock-lookup/skills/stock-lookup/scripts/`.

```
cd plugins/nse-stock-lookup/skills/stock-lookup/scripts
python -m pip install -r requirements.txt
python Stock_Lookup.py --setup                # first time: 20 years of Nifty 50 data (3–5 min) + dashboard
python Stock_Lookup.py "Tata Elxsi"           # rate a stock (add --bse for the BSE listing)
python Stock_Lookup.py --serve                # dashboard with a search box at http://127.0.0.1:8050
python Stock_Lookup.py --update               # each trading day after 4 pm IST: latest prices + dashboard
python Stock_Lookup.py "Tata Elxsi" --json    # full result as JSON, for other AI tools or programs
```

**Other AI assistants:** `skills/stock-lookup/SKILL.md` is plain Markdown. Any assistant that can run shell commands can follow it, including tools that use local models. If yours doesn't load skills, paste the file into its instructions.

## Where files go

Downloads and results are kept outside the plugin, in `~/NSE-Stock-Lookup`. Set the `NSE_LOOKUP_HOME` environment variable to use another folder.

```
NSE-Stock-Lookup/
├── Dashboard.html                 Nifty 50 dashboard (all 50 stocks rated)
├── Data/                          20 years of prices + indicators for the Nifty 50 and the index
├── Data_Lookup/                   prices + indicators for each stock you look up
└── Lookup/                        one result page per stock + Lookup_History.xlsx
```

## Limits

- **Data source:** prices and fundamentals come from Yahoo Finance via the `yfinance` library. Data can have gaps or errors, and Yahoo's fundamentals can include items such as leases or a finance arm.
- **BSE scrip codes** (such as 500325) aren't recognised by Yahoo, so use the company name.
- **Short BSE history:** for some BSE listings Yahoo has only about a month of prices. The tool then rates the stock on its NSE prices and says so.
- **Untested quality star:** the quality & value star uses today's fundamentals only, because past fundamentals aren't freely available.
- **Nifty 50 list:** the list is built in (as of December 2026) and is checked against NSE's website when possible. NSE reviews it every March and September.

## License

MIT. See [LICENSE](LICENSE).
