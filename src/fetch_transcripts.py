#!/usr/bin/env python3
"""
Transcript Fetcher (Manual JSON Mode)
Goal: Scrape user-provided URLs and save them into a single structured JSON file.
Output: data/{TICKER}/{TICKER}_transcripts.json
"""

import argparse
import os
import re
import json
import requests
from bs4 import BeautifulSoup
from typing import Optional, List

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
}

def scrape_url(url: str, ticker_hint: str) -> Optional[dict]:
    """Scrapes a single Motley Fool URL and returns a structured dict."""
    print(f"   ⬇️  Fetching: {url}")
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=10)
        response.raise_for_status()
    except Exception as e:
        print(f"   ❌ Error: {e}")
        return None

    soup = BeautifulSoup(response.text, 'html.parser')

    # 1. Parse Title for Metadata (Quarter/Year)
    title = soup.find('title').text
    # Regex for "Q1 2025" or similar
    q_match = re.search(r'Q([1-4])\s*(\d{4})', title)
    
    if q_match:
        quarter = f"Q{q_match.group(1)}"
        year = q_match.group(2)
    else:
        # Fallback: ask user if regex fails
        print(f"   ⚠️  Could not auto-detect Quarter from title: '{title}'")
        quarter = input("   👉 Enter Quarter (e.g. Q3): ").strip()
        year = input("   👉 Enter Year (e.g. 2025): ").strip()

    # 2. Extract Content
    # Motley Fool specific selectors
    container = soup.select_one('div.article-body, div.tailwind-article-body, article.article-content')
    
    if not container:
        print("   ❌ Content not found in HTML.")
        return None

    # Cleanup junk
    for tag in container.find_all(['script', 'style', 'div.eras']):
        tag.decompose()
        
    raw_text = container.get_text(separator='\n', strip=True)
    
    # 3. Trim Metadata (Keep only the call)
    marker = "Full Conference Call Transcript"
    if marker in raw_text:
        raw_text = marker + raw_text.split(marker, 1)[1]
        print("   ✂️  Trimmed intro/takeaways.")
    
    # Remove boilerplate
    raw_text = re.sub(r'Image source:.*', '', raw_text)
    raw_text = re.sub(r'Copyright.*?The Motley Fool', '', raw_text)

    return {
        "quarter": quarter,
        "year": year,
        "date": f"{year}-{quarter}", # Helpful key for matching
        "url": url,
        "content": raw_text[:50000] # Safety cap
    }

def save_to_json(ticker, transcripts, base_dir="data"):
    """Saves the list of transcript objects to a single JSON file."""
    ticker = ticker.upper()
    save_dir = os.path.join(base_dir, ticker)
    os.makedirs(save_dir, exist_ok=True)
    
    filepath = os.path.join(save_dir, f"{ticker}_transcripts.json")
    
    # Structure matches financials: Root key "transcripts" holds the list
    output = {
        "ticker": ticker,
        "count": len(transcripts),
        "transcripts": transcripts
    }
    
    with open(filepath, 'w') as f:
        json.dump(output, f, indent=2)
        
    print(f"\n✅ Successfully saved {len(transcripts)} transcripts to:")
    print(f"   📂 {filepath}")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", required=True, help="Ticker symbol (e.g. AAPL)")
    args = parser.parse_args()
    
    ticker = args.ticker.upper()
    print(f"\n=== Transcript Assembler for {ticker} ===")
    print("Paste your Motley Fool URLs below.")
    print("Enter 'DONE' when finished.\n")
    
    urls = []
    while True:
        val = input("🔗 Paste URL: ").strip()
        if val.lower() == 'done' or val == "":
            break
        urls.append(val)
        
    if not urls:
        print("No URLs provided.")
        return

    # Process all links
    results = []
    for u in urls:
        data = scrape_url(u, ticker)
        if data:
            results.append(data)
            
    # Save Combined JSON
    if results:
        save_to_json(ticker, results)

if __name__ == "__main__":
    main()