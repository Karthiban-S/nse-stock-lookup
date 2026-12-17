"""
Nifty 50 Companies
------------------
Maps each Nifty 50 constituent (company name) to its Yahoo Finance ticker.

Source: NSE Indices official constituent list (NIFTY50_CSV_URL below).
Saved list as of 12-Dec-2026 (after the 30-Sep-2026 rebalance: BSE in, Wipro out).
The index is reviewed every March and September. get_nifty50_companies() downloads
the current list from NSE and falls back to the saved list if that fails.

Usage:
    from Nifty50Companies import NIFTY50_COMPANIES, get_nifty50_companies, find_ticker
    NIFTY50_COMPANIES["Reliance Industries Ltd."]  # -> "RELIANCE.NS" (saved list)
    get_nifty50_companies()                         # -> current list from NSE
    find_ticker("Reliance")                         # -> "RELIANCE.NS" (short names, symbols too)

Run directly to print the current list:
    python Nifty50Companies.py
"""

import csv
import io
import re
import urllib.request

NIFTY50_CSV_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv"

# Saved list (fallback when NSE cannot be reached).
NIFTY50_COMPANIES = {
    "Adani Enterprises Ltd.": "ADANIENT.NS",
    "Adani Ports and Special Economic Zone Ltd.": "ADANIPORTS.NS",
    "Apollo Hospitals Enterprise Ltd.": "APOLLOHOSP.NS",
    "Asian Paints Ltd.": "ASIANPAINT.NS",
    "Axis Bank Ltd.": "AXISBANK.NS",
    "BSE Ltd.": "BSE.NS",
    "Bajaj Auto Ltd.": "BAJAJ-AUTO.NS",
    "Bajaj Finance Ltd.": "BAJFINANCE.NS",
    "Bajaj Finserv Ltd.": "BAJAJFINSV.NS",
    "Bharat Electronics Ltd.": "BEL.NS",
    "Bharti Airtel Ltd.": "BHARTIARTL.NS",
    "Cipla Ltd.": "CIPLA.NS",
    "Coal India Ltd.": "COALINDIA.NS",
    "Dr. Reddy's Laboratories Ltd.": "DRREDDY.NS",
    "Eicher Motors Ltd.": "EICHERMOT.NS",
    "Eternal Ltd.": "ETERNAL.NS",
    "Grasim Industries Ltd.": "GRASIM.NS",
    "HCL Technologies Ltd.": "HCLTECH.NS",
    "HDFC Bank Ltd.": "HDFCBANK.NS",
    "HDFC Life Insurance Company Ltd.": "HDFCLIFE.NS",
    "Hindalco Industries Ltd.": "HINDALCO.NS",
    "Hindustan Unilever Ltd.": "HINDUNILVR.NS",
    "ICICI Bank Ltd.": "ICICIBANK.NS",
    "ITC Ltd.": "ITC.NS",
    "Infosys Ltd.": "INFY.NS",
    "InterGlobe Aviation Ltd.": "INDIGO.NS",
    "JSW Steel Ltd.": "JSWSTEEL.NS",
    "Jio Financial Services Ltd.": "JIOFIN.NS",
    "Kotak Mahindra Bank Ltd.": "KOTAKBANK.NS",
    "Larsen & Toubro Ltd.": "LT.NS",
    "Mahindra & Mahindra Ltd.": "M&M.NS",
    "Maruti Suzuki India Ltd.": "MARUTI.NS",
    "Max Healthcare Institute Ltd.": "MAXHEALTH.NS",
    "NTPC Ltd.": "NTPC.NS",
    "Nestle India Ltd.": "NESTLEIND.NS",
    "Oil & Natural Gas Corporation Ltd.": "ONGC.NS",
    "Power Grid Corporation of India Ltd.": "POWERGRID.NS",
    "Reliance Industries Ltd.": "RELIANCE.NS",
    "SBI Life Insurance Company Ltd.": "SBILIFE.NS",
    "Shriram Finance Ltd.": "SHRIRAMFIN.NS",
    "State Bank of India": "SBIN.NS",
    "Sun Pharmaceutical Industries Ltd.": "SUNPHARMA.NS",
    "Tata Consultancy Services Ltd.": "TCS.NS",
    "Tata Consumer Products Ltd.": "TATACONSUM.NS",
    "Tata Motors Passenger Vehicles Ltd.": "TMPV.NS",
    "Tata Steel Ltd.": "TATASTEEL.NS",
    "Tech Mahindra Ltd.": "TECHM.NS",
    "Titan Company Ltd.": "TITAN.NS",
    "Trent Ltd.": "TRENT.NS",
    "UltraTech Cement Ltd.": "ULTRACEMCO.NS",
}

# Common short names -> Yahoo Finance ticker. Used by find_ticker() alongside the
# official names and NSE symbols. Kept separate so looping over NIFTY50_COMPANIES
# still gives exactly one entry per company.
SHORT_NAMES = {
    "Adani Enterprises": "ADANIENT.NS",
    "Adani Ports": "ADANIPORTS.NS",
    "Apollo Hospitals": "APOLLOHOSP.NS",
    "Apollo": "APOLLOHOSP.NS",
    "Asian Paints": "ASIANPAINT.NS",
    "Axis Bank": "AXISBANK.NS",
    "Axis": "AXISBANK.NS",
    "Bajaj Auto": "BAJAJ-AUTO.NS",
    "Bajaj Finance": "BAJFINANCE.NS",
    "Bajaj Finserv": "BAJAJFINSV.NS",
    "Bharat Electronics": "BEL.NS",
    "Airtel": "BHARTIARTL.NS",
    "Bharti Airtel": "BHARTIARTL.NS",
    "Coal India": "COALINDIA.NS",
    "Dr Reddy's": "DRREDDY.NS",
    "Dr Reddys": "DRREDDY.NS",
    "Eicher": "EICHERMOT.NS",
    "Eicher Motors": "EICHERMOT.NS",
    "Eternal": "ETERNAL.NS",
    "Zomato": "ETERNAL.NS",
    "Grasim": "GRASIM.NS",
    "HCL": "HCLTECH.NS",
    "HCL Tech": "HCLTECH.NS",
    "HDFC Bank": "HDFCBANK.NS",
    "HDFC Life": "HDFCLIFE.NS",
    "Hindalco": "HINDALCO.NS",
    "HUL": "HINDUNILVR.NS",
    "Hindustan Unilever": "HINDUNILVR.NS",
    "ICICI": "ICICIBANK.NS",
    "ICICI Bank": "ICICIBANK.NS",
    "Infosys": "INFY.NS",
    "IndiGo": "INDIGO.NS",
    "InterGlobe": "INDIGO.NS",
    "JSW Steel": "JSWSTEEL.NS",
    "Jio Financial": "JIOFIN.NS",
    "Jio Finance": "JIOFIN.NS",
    "Kotak": "KOTAKBANK.NS",
    "Kotak Bank": "KOTAKBANK.NS",
    "Kotak Mahindra": "KOTAKBANK.NS",
    "L&T": "LT.NS",
    "Larsen": "LT.NS",
    "Larsen & Toubro": "LT.NS",
    "Mahindra": "M&M.NS",
    "Mahindra & Mahindra": "M&M.NS",
    "Maruti": "MARUTI.NS",
    "Maruti Suzuki": "MARUTI.NS",
    "Max Healthcare": "MAXHEALTH.NS",
    "Nestle": "NESTLEIND.NS",
    "Nestle India": "NESTLEIND.NS",
    "Power Grid": "POWERGRID.NS",
    "Reliance": "RELIANCE.NS",
    "RIL": "RELIANCE.NS",
    "SBI": "SBIN.NS",
    "SBI Life": "SBILIFE.NS",
    "Shriram Finance": "SHRIRAMFIN.NS",
    "Sun Pharma": "SUNPHARMA.NS",
    "Tata Consultancy": "TCS.NS",
    "Tata Consumer": "TATACONSUM.NS",
    "Tata Motors": "TMPV.NS",
    "Tata Motors PV": "TMPV.NS",
    "Tata Steel": "TATASTEEL.NS",
    "Tech Mahindra": "TECHM.NS",
    "TechM": "TECHM.NS",
    "Titan": "TITAN.NS",
    "Trent": "TRENT.NS",
    "UltraTech": "ULTRACEMCO.NS",
    "UltraTech Cement": "ULTRACEMCO.NS",
}


def fetch_nifty50_companies(timeout: float = 15) -> dict:
    """Download the current Nifty 50 list from NSE Indices -> {company name: ticker}.

    Raises an exception if the download fails or the file does not look right.
    """
    request = urllib.request.Request(NIFTY50_CSV_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        text = response.read().decode("utf-8-sig")

    rows = list(csv.DictReader(io.StringIO(text)))
    companies = {
        row["Company Name"].strip(): f"{row['Symbol'].strip()}.NS"
        for row in rows
        if row.get("Company Name") and row.get("Symbol")
    }
    if not 45 <= len(companies) <= 55:
        raise ValueError(f"Unexpected NSE file: {len(companies)} companies found")
    return companies


def get_nifty50_companies(live: bool = True) -> dict:
    """Current Nifty 50 list from NSE, or the saved list if NSE cannot be reached."""
    if live:
        try:
            return fetch_nifty50_companies()
        except Exception as error:  # network error, blocked request, changed file format
            print(f"Could not download the Nifty 50 list from NSE ({error}); using the saved list.")
    return dict(NIFTY50_COMPANIES)


def _normalise(name: str) -> str:
    """'Dr. Reddy's Laboratories Ltd.' -> 'drreddyslaboratories' for loose matching."""
    key = re.sub(r"[\s.,'\-_()]", "", name.lower())
    return re.sub(r"(ltd|limited)$", "", key)


def find_ticker(name: str, companies: dict | None = None):
    """Yahoo ticker for an official name, short name or NSE symbol; None if not a Nifty 50 name.

    `companies` defaults to the saved list; pass get_nifty50_companies() for the current one.
    """
    companies = companies if companies is not None else NIFTY50_COMPANIES
    key = _normalise(name)
    for lookup in (companies, SHORT_NAMES):
        for company, ticker in lookup.items():
            if _normalise(company) == key:
                return ticker
    for ticker in companies.values():  # NSE symbol, e.g. "RELIANCE" or "bajaj-auto"
        if _normalise(ticker.removesuffix(".NS")) == key:
            return ticker
    return None


if __name__ == "__main__":
    current = get_nifty50_companies()
    print(f"{len(current)} companies")
    for company, ticker in current.items():
        print(f"{ticker:<16} {company}")

    added = sorted(set(current.values()) - set(NIFTY50_COMPANIES.values()))
    removed = sorted(set(NIFTY50_COMPANIES.values()) - set(current.values()))
    if added or removed:
        print(f"\nNSE list differs from the saved list. Added: {added}  Removed: {removed}")
        print("Update NIFTY50_COMPANIES (and SHORT_NAMES) in this file.")
