#!/usr/bin/env python3
"""
Financials Fetcher - Transcript Aware
Goal: Fetch financial data ONLY for the quarters present in the transcripts file.
"""

import argparse
import os
import json
import pandas as pd
import yfinance as yf

# Companies with non-calendar fiscal years
# Apple: fiscal year ends September 30
APPLE_FISCAL_TICKERS = {"AAPL"}

def get_fiscal_period(date, ticker=""):
    """
    Returns (Fiscal Quarter, Fiscal Year) based on company's fiscal calendar.
    - Apple (AAPL): Year ends Sept 30
    - Most others (including TSLA): Calendar year (ends Dec 31)
    """
    month = date.month
    year = date.year

    if ticker.upper() in APPLE_FISCAL_TICKERS:
        # Apple fiscal calendar: year ends September 30
        if month in [10, 11, 12]:
            return "Q1", str(year + 1)  # Oct 2024 is Q1 2025
        elif month in [1, 2, 3]:
            return "Q2", str(year)
        elif month in [4, 5, 6]:
            return "Q3", str(year)
        elif month in [7, 8, 9]:
            return "Q4", str(year)
    else:
        # Standard calendar fiscal year (most companies including TSLA)
        if month in [1, 2, 3]:
            return "Q1", str(year)
        elif month in [4, 5, 6]:
            return "Q2", str(year)
        elif month in [7, 8, 9]:
            return "Q3", str(year)
        elif month in [10, 11, 12]:
            return "Q4", str(year)

    return "Unknown", str(year)

def get_needed_quarters(ticker, base_dir="data"):
    path = os.path.join(base_dir, ticker, f"{ticker}_transcripts.json")
    if not os.path.exists(path):
        print(f"   ⚠️  No transcripts found at {path}")
        return set()
    
    with open(path, 'r') as f:
        data = json.load(f)
        
    needed = set()
    for t in data.get('transcripts', []):
        needed.add((t['quarter'], t['year']))
    
    print(f"   🎯 Needed Quarters: {needed}")
    return needed

def fetch_and_filter(ticker_symbol, needed_quarters):
    print(f"   ⬇️  Fetching data for {ticker_symbol} from Yahoo Finance...")
    ticker = yf.Ticker(ticker_symbol)

    # FETCH 8 QUARTERS to be safe (covers 2 years)
    q_financials = ticker.quarterly_financials
    if q_financials.empty: return []

    df = q_financials.T
    df.index = pd.to_datetime(df.index)

    mapped_data = []

    for date, row in df.iterrows():
        f_quarter, f_year = get_fiscal_period(date, ticker_symbol)
        
        if (f_quarter, f_year) in needed_quarters:
            print(f"      ✅ Match: {f_quarter} {f_year} (Cal: {date.date()})")
            
            def get_val(key):
                val = row.get(key, 0)
                return float(val) if pd.notnull(val) else 0.0

            entry = {
                "date": date.strftime('%Y-%m-%d'),
                "period": f_quarter,
                "year": f_year, # Critical for matching
                "revenue": get_val("Total Revenue"),
                "netIncome": get_val("Net Income"),
                "operatingIncome": get_val("Operating Income"),
                "grossProfit": get_val("Gross Profit"),
                "eps": get_val("Basic EPS") or get_val("Diluted EPS")
            }
            mapped_data.append(entry)

    return mapped_data

def save_financials(ticker, data, base_dir="data"):
    if not data: return
    ticker = ticker.upper()
    path = os.path.join(base_dir, ticker, f"{ticker}_financials.json")
    
    output = {"financials": data}
    with open(path, 'w') as f:
        json.dump(output, f, indent=2)
    print(f"   💾 Saved: {path}")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", help="Single ticker to fetch financials for (reads quarters from {ticker}_transcripts.json)")
    parser.add_argument("--tickers", nargs="+", help="Multiple tickers for batch processing")
    parser.add_argument("--batch", action="store_true", help="Enable batch mode with --tickers")
    args = parser.parse_args()

    target_tickers = []

    if args.ticker:
        # Single ticker mode - read quarters from transcript file
        target_tickers = [args.ticker.upper()]
    elif args.batch and args.tickers:
        # Batch mode with multiple tickers
        target_tickers = [t.upper() for t in args.tickers]

    if not target_tickers:
        print("Usage: --ticker TSLA  or  --batch --tickers AAPL TSLA MSFT")
        return

    for ticker in target_tickers:
        print(f"\n📊 Processing {ticker}...")
        needed = get_needed_quarters(ticker)
        if needed:
            data = fetch_and_filter(ticker, needed)
            if data:
                save_financials(ticker, data)
            else:
                print(f"   ⚠️  No matching financial data found for {ticker}")
        else:
            print(f"   ⚠️  Skipping {ticker} - no transcript data available")

if __name__ == "__main__":
    main()