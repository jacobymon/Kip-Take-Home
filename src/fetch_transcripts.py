#!/usr/bin/env python3
"""
Transcript Fetcher - Robust Scraper for Motley Fool
Updates:
- TRIMMING ADDED: Removes "Takeaways" and metadata, keeping only the "Full Conference Call Transcript".
- Fixed Metadata Error: Uses 'known_ticker' fallback.
- Manual Fallback: asks for URL if DuckDuckGo blocks you.
"""

import argparse
import os
import re
import time
import requests
from bs4 import BeautifulSoup
from typing import Optional, List

# Try to import DuckDuckGo for reliable searching
try:
    from duckduckgo_search import DDGS
    HAS_DDGS = True
except ImportError:
    HAS_DDGS = False

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
}

def extract_transcript_from_fool(url: str, known_ticker: str = None) -> Optional[dict]:
    """Fetches and extracts transcript text from a Motley Fool URL."""
    print(f"   ⬇️  Fetching: {url}")
    
    try:
        response = requests.get(url, headers=HEADERS, timeout=30)
        if response.status_code == 403:
            print("   ⛔️ Blocked (403). Try waiting or changing IP.")
            return None
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"   ❌ Failed to fetch: {e}")
        return None

    soup = BeautifulSoup(response.text, 'html.parser')

    # Extract ticker/quarter from Title
    title = soup.find('title').text if soup.find('title') else ""
    
    # Try to find (AAPL) in title
    ticker_match = re.search(r'\(([A-Z]{1,5})\)', title)
    
    # Try to find Q4 2025 in title
    q_match = re.search(r'Q([1-4])\s*(\d{4})', title)

    # Use regex if found, otherwise fallback to known_ticker
    extracted_ticker = ticker_match.group(1) if ticker_match else known_ticker

    if extracted_ticker and q_match:
        ticker = extracted_ticker
        quarter = f"Q{q_match.group(1)}"
        year = q_match.group(2)
    else:
        print(f"   ⚠️  Could not parse metadata from title: '{title}'")
        print(f"       (Regex failed and no known_ticker provided)" if not known_ticker else "")
        return None

    # Find content
    content = None
    selectors = ['div.article-body', 'div.tailwind-article-body', 'article.article-content']
    
    for selector in selectors:
        content = soup.select_one(selector)
        if content: break

    if not content:
        print("   ❌ Could not find transcript body.")
        return None

    # Clean HTML elements
    for element in content.find_all(['script', 'style', 'div.eras', 'div.interad']):
        element.decompose()
        
    text = content.get_text(separator='\n', strip=True)
    
    # --- NEW CLEANING LOGIC START ---
    # Find the specific marker that separates the "Takeaways" from the "Transcript"
    start_marker = "Full Conference Call Transcript"
    
    if start_marker in text:
        # Split the text at the marker and take the second part
        # We add the marker back so the text starts with "Full Conference Call Transcript"
        parts = text.split(start_marker, 1)
        text = start_marker + parts[1]
        print("   ✂️  Successfully trimmed metadata/takeaways.")
    else:
        print("   ⚠️  'Full Conference Call Transcript' marker not found. Keeping full text.")
    # --- NEW CLEANING LOGIC END ---

    # Remove Motley Fool Boilerplate at the end
    text = re.sub(r'Image source:.*', '', text)
    text = re.sub(r'Copyright.*?The Motley Fool', '', text)

    return {
        "ticker": ticker.upper(),
        "quarter": quarter,
        "year": year,
        "content": text,
        "source_url": url
    }

def save_transcript(transcript: dict, base_dir: str):
    """Saves to data/{TICKER}/{TICKER}_{Q}_{Y}.txt"""
    ticker = transcript['ticker']
    save_dir = os.path.join(base_dir, ticker)
    os.makedirs(save_dir, exist_ok=True)

    filename = f"{ticker}_{transcript['quarter']}_{transcript['year']}.txt"
    filepath = os.path.join(save_dir, filename)

    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(f"URL: {transcript['source_url']}\n")
        f.write(f"Quarter: {transcript['quarter']} {transcript['year']}\n")
        f.write("-" * 50 + "\n")
        f.write(transcript['content'])
    
    print(f"   ✅ Saved: {filepath}")

def find_urls(ticker: str, limit: int = 4) -> List[str]:
    """Finds transcript URLs. Falls back to manual input if blocked."""
    print(f"\n🔍 Searching for {ticker} transcripts...")
    urls = []
    
    # Attempt 1: Automated DuckDuckGo Search
    if HAS_DDGS:
        try:
            results = DDGS().text(f"site:fool.com {ticker} earnings call transcript", max_results=10)
            for r in results:
                if "earnings-call-transcript" in r['href']:
                    urls.append(r['href'])
        except Exception as e:
            print(f"   ⚠️  Automated Search Failed: {e}")
    
    # Attempt 2: Manual Fallback
    if not urls:
        print(f"\n   🛑 AUTOMATION BLOCKED. Please manually paste a Motley Fool URL for {ticker}.")
        print(f"      (e.g., https://www.fool.com/.../apple-aapl-q4-...)")
        
        user_input = input(f"   👉 Paste URL(s) for {ticker}: ").strip()
        if user_input:
            urls = [u.strip() for u in user_input.split(',')]
    
    unique_urls = []
    seen = set()
    for u in urls:
        if u not in seen:
            unique_urls.append(u)
            seen.add(u)
    
    return unique_urls[:limit]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tickers", nargs="+")
    parser.add_argument("--batch", action="store_true")
    args = parser.parse_args()

    target_tickers = args.tickers or []
    if args.batch:
        target_tickers = ["AAPL"] 

    if not target_tickers:
        print("Usage: python src/fetch_transcripts.py --tickers AAPL or --batch")
        return

    base_output = "data"
    
    for ticker in target_tickers:
        print(f"\n--- Processing {ticker} ---")
        urls = find_urls(ticker)
        
        if not urls:
            continue

        for url in urls:
            data = extract_transcript_from_fool(url, known_ticker=ticker)
            if data:
                save_transcript(data, base_output)
            time.sleep(2)

if __name__ == "__main__":
    main()