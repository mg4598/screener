"""
fetch_data.py  —  Run this once to generate data.json for the screener.
Scrapes Screener.in for FII%, DII%, PEG, price, market cap.

Usage:
    pip install requests beautifulsoup4
    python fetch_data.py
    # Outputs data.json — copy it next to index.html and deploy.
"""

import requests
import json
import time
from bs4 import BeautifulSoup
from datetime import datetime

WATCHLIST = [
    ("RELIANCE",   "Reliance Industries",   "Energy"),
    ("INFY",       "Infosys",               "IT"),
    ("HDFCBANK",   "HDFC Bank",             "Banking"),
    ("TCS",        "TCS",                   "IT"),
    ("ICICIBANK",  "ICICI Bank",            "Banking"),
    ("SBIN",       "State Bank of India",   "Banking"),
    ("BAJFINANCE", "Bajaj Finance",         "NBFC"),
    ("AXISBANK",   "Axis Bank",             "Banking"),
    ("SUNPHARMA",  "Sun Pharma",            "Pharma"),
    ("DRREDDY",    "Dr Reddys Labs",        "Pharma"),
    ("WIPRO",      "Wipro",                 "IT"),
    ("HCLTECH",    "HCL Technologies",      "IT"),
    ("MARUTI",     "Maruti Suzuki",         "Auto"),
    ("TATAMOTORS", "Tata Motors",           "Auto"),
    ("M&M",        "Mahindra Mahindra",     "Auto"),
    ("COALINDIA",  "Coal India",            "Commodities"),
    ("NTPC",       "NTPC",                  "Power"),
    ("POWERGRID",  "Power Grid Corp",       "Power"),
    ("ONGC",       "ONGC",                  "Energy"),
    ("BHARTIARTL", "Bharti Airtel",         "Telecom"),
    ("TITAN",      "Titan Company",         "Consumer"),
    ("HINDUNILVR", "Hindustan Unilever",    "FMCG"),
    ("NESTLEIND",  "Nestle India",          "FMCG"),
    ("LTIM",       "LTIMindtree",           "IT"),
    ("TECHM",      "Tech Mahindra",         "IT"),
    ("DIVISLAB",   "Divis Laboratories",    "Pharma"),
    ("CIPLA",      "Cipla",                 "Pharma"),
    ("GRASIM",     "Grasim Industries",     "Diversified"),
    ("ADANIPORTS", "Adani Ports",           "Infrastructure"),
    ("ASIANPAINT", "Asian Paints",          "Consumer"),
    ("BAJAJFINSV", "Bajaj Finserv",         "NBFC"),
    ("KOTAKBANK",  "Kotak Mahindra Bank",   "Banking"),
    ("LT",         "Larsen Toubro",         "Infrastructure"),
    ("ULTRACEMCO", "UltraTech Cement",      "Cement"),
    ("JSWSTEEL",   "JSW Steel",             "Metals"),
    ("TATASTEEL",  "Tata Steel",            "Metals"),
    ("HINDALCO",   "Hindalco",              "Metals"),
    ("BPCL",       "BPCL",                  "Energy"),
    ("IOC",        "Indian Oil Corp",       "Energy"),
    ("HDFCLIFE",   "HDFC Life Insurance",   "Insurance"),
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.screener.in/",
}

session = requests.Session()
session.headers.update(HEADERS)

def get_float(text):
    """Extract float from text like '45.23%' or '1,234.56'"""
    try:
        return float(text.replace(",", "").replace("%", "").strip())
    except:
        return None

def fetch_screener(symbol):
    url = f"https://www.screener.in/company/{symbol}/consolidated/"
    try:
        r = session.get(url, timeout=15)
        if r.status_code == 404:
            url = f"https://www.screener.in/company/{symbol}/"
            r = session.get(url, timeout=15)
        if not r.ok:
            return None
        soup = BeautifulSoup(r.text, "html.parser")

        # ── Price ──────────────────────────────────────────
        price = None
        price_el = soup.select_one("#top-ratios .number")
        if price_el:
            price = get_float(price_el.get_text())

        # ── Key ratios (top section) ──────────────────────
        ratios = {}
        for li in soup.select("#top-ratios li"):
            name_el = li.select_one(".name")
            val_el  = li.select_one(".number")
            if name_el and val_el:
                ratios[name_el.get_text(strip=True).lower()] = val_el.get_text(strip=True)

        mkt_cap_text = ratios.get("market cap", ratios.get("mkt cap", ""))
        mkt_cap_cr   = get_float(mkt_cap_text)
        pe           = get_float(ratios.get("stock p/e", ratios.get("p/e", "")))

        # ── Shareholding table ────────────────────────────
        fii_history, dii_history = [], []
        dates = []

        sh_section = soup.find("section", id="shareholding")
        if sh_section:
            tables = sh_section.find_all("table")
            for table in tables:
                headers_row = table.find("tr")
                if not headers_row:
                    continue
                ths = [th.get_text(strip=True) for th in headers_row.find_all("th")]
                # dates are in header
                if len(ths) > 1:
                    dates = ths[1:]

                rows = table.find_all("tr")[1:]
                for row in rows:
                    cells = row.find_all("td")
                    if not cells:
                        continue
                    label = cells[0].get_text(strip=True).lower()
                    vals  = [get_float(c.get_text(strip=True)) for c in cells[1:]]

                    if "fii" in label or "foreign" in label:
                        fii_history = vals
                    elif "dii" in label or "domestic inst" in label:
                        dii_history = vals

        # Compute deltas
        def delta(history, periods):
            h = [v for v in history if v is not None]
            if len(h) < 2:
                return None
            latest = h[0]   # Screener shows newest first
            if len(h) > periods:
                past = h[periods]
            else:
                past = h[-1]
            return round(latest - past, 2)

        fii_pct    = fii_history[0] if fii_history else None
        dii_pct    = dii_history[0] if dii_history else None
        # Screener quarterly: 8 quarters = 2y, 2 quarters = 6m
        fii_chg_2y = delta(fii_history, 8)
        dii_chg_6m = delta(dii_history, 2)

        # ── PEG from EPS growth ──────────────────────────
        # Screener doesn't show PEG directly; compute from P/E and growth
        peg = None
        eps_growth = None
        for li in soup.select("#top-ratios li"):
            name = li.select_one(".name")
            val  = li.select_one(".number")
            if name and val:
                n = name.get_text(strip=True).lower()
                if "eps growth" in n or "profit growth" in n:
                    eps_growth = get_float(val.get_text(strip=True))
        if pe and eps_growth and eps_growth > 0:
            peg = round(pe / eps_growth, 2)

        # Signal
        def signal(fii_c, dii_c):
            if fii_c is None or dii_c is None:
                return "N/A"
            if fii_c > 2 and dii_c > 1:
                return "Strong buy"
            if fii_c > 0 and dii_c > 0:
                return "Buy"
            if fii_c > 0 or dii_c > 0:
                return "Partial buy"
            return "Neutral"

        return {
            "ticker":    symbol,
            "price":     price,
            "mktCapCr":  mkt_cap_cr,
            "pe":        pe,
            "peg":       peg,
            "fiiPct":    fii_pct,
            "diiPct":    dii_pct,
            "fiiChg2y":  fii_chg_2y,
            "diiChg6m":  dii_chg_6m,
            "fiiHistory": fii_history[:8],
            "signal":    signal(fii_chg_2y, dii_chg_6m),
        }

    except Exception as e:
        print(f"  ERROR {symbol}: {e}")
        return None


def main():
    results = []
    total = len(WATCHLIST)

    for i, (symbol, name, sector) in enumerate(WATCHLIST):
        print(f"[{i+1}/{total}] {symbol}...", end=" ", flush=True)
        data = fetch_screener(symbol)
        if data:
            data["name"]   = name
            data["sector"] = sector
            results.append(data)
            print(f"✓  PEG={data['peg']}  FII Δ2y={data['fiiChg2y']}%  DII Δ6m={data['diiChg6m']}%")
        else:
            print("✗ failed")
            results.append({"ticker": symbol, "name": name, "sector": sector,
                            "price": None, "mktCapCr": None, "pe": None, "peg": None,
                            "fiiPct": None, "diiPct": None, "fiiChg2y": None, "diiChg6m": None,
                            "fiiHistory": [], "signal": "N/A"})
        time.sleep(1.2)  # be polite to screener.in

    output = {
        "data": results,
        "meta": {
            "fetched_at": datetime.now().isoformat(),
            "total": len(results),
            "source": "screener.in"
        }
    }

    with open("data.json", "w") as f:
        json.dump(output, f, indent=2)

    ok = sum(1 for r in results if r.get("peg") is not None)
    print(f"\n✅ Done. {ok}/{total} stocks with PEG data. Saved to data.json")
    print("   Copy data.json next to index.html and deploy to Netlify.")

if __name__ == "__main__":
    main()
