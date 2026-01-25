#!/usr/bin/env python3
"""
Financials Fetcher - Downloads Real Data via Yahoo Finance
Why: FMP Free Tier restricts quarterly income statements. yfinance is free and robust.
"""

import argparse
import os
import json
import pandas as pd
import yfinance as yf

def fetch_quarterly_data(ticker_symbol):
    """
    Fetches the last 4 quarters of financials using yfinance.
    Maps Yahoo's keys to our strictly defined JSON schema.
    """
    print(f"   ⬇️  Fetching real data for {ticker_symbol} from Yahoo Finance...")
    
    ticker = yf.Ticker(ticker_symbol)
    
    # 1. Get Quarterly Financials (Income Statement)
    # yfinance returns a DataFrame with dates as columns
    q_financials = ticker.quarterly_financials
    
    if q_financials.empty:
        print(f"   ❌ No financial data found for {ticker_symbol}")
        return []

    # Transpose so rows are dates, columns are metrics
    df = q_financials.T
    
    # Sort by date descending (Newest first)
    df.index = pd.to_datetime(df.index)
    df = df.sort_index(ascending=False)
    
    # Take top 4 (Last 4 quarters)
    df = df.head(4)

    # 2. Map to our JSON Schema
    # Yahoo Keys -> Our Keys
    mapped_data = []
    
    for date, row in df.iterrows():
        # Helper to safely get value (handles NaN)
        def get_val(key):
            try:
                val = row.get(key, 0)
                return float(val) if pd.notnull(val) else 0.0
            except:
                return 0.0

        # Calculate Growth (Simple YoY Logic)
        # Note: In a real app, you'd fetch 5 quarters to calc the 4th quarter's growth.
        # Here we just leave it 0 or calculate if possible.
        
        entry = {
            "date": date.strftime('%Y-%m-%d'),
            "period": f"Q{((date.month - 1) // 3) + 1}", # Approx Calendar Quarter
            "revenue": get_val("Total Revenue"),
            "netIncome": get_val("Net Income"),
            "operatingIncome": get_val("Operating Income"),
            "grossProfit": get_val("Gross Profit"),
            "eps": get_val("Basic EPS") 
        }
        
        # Yahoo sometimes uses 'Basic EPS' or just 'Basic EPS'
        if entry["eps"] == 0:
             entry["eps"] = get_val("Diluted EPS")

        mapped_data.append(entry)

    return mapped_data

def save_financials(ticker, data, base_dir="data"):
    """Saves to data/{TICKER}/{TICKER}_financials.json"""
    if not data:
        return

    ticker = ticker.upper()
    save_dir = os.path.join(base_dir, ticker)
    os.makedirs(save_dir, exist_ok=True)

    filepath = os.path.join(save_dir, f"{ticker}_financials.json")

    # Wrap in a root key for cleaner JSON structure
    output = {"financials": data}

    with open(filepath, 'w') as f:
        json.dump(output, f, indent=2)
    
    print(f"   ✅ Saved: {filepath}")

def main():
    parser = argparse.ArgumentParser(description="Fetch Real Financials via Yahoo")
    parser.add_argument("--tickers", nargs="+", help="List of tickers")
    parser.add_argument("--batch", action="store_true", help="Run for batch (e.g. AAPL)")
    args = parser.parse_args()

    target_tickers = args.tickers or []
    if args.batch:
        target_tickers = ["AAPL"] # Add others like MSFT, GOOGL later

    if not target_tickers:
        print("Usage: python src/fetch_financials.py --tickers AAPL")
        return

    for ticker in target_tickers:
        print(f"\n--- Processing {ticker} ---")
        data = fetch_quarterly_data(ticker)
        if data:
            save_financials(ticker, data)

if __name__ == "__main__":
    main()