#!/usr/bin/env python3
"""
Transcript Fetcher - Downloads earnings call transcripts from Motley Fool

Usage:
    # Fetch by providing URLs directly:
    python fetch_transcripts.py --urls "https://fool.com/..." "https://fool.com/..."

    # Fetch by ticker (searches for URLs automatically):
    python fetch_transcripts.py --ticker AAPL MSFT GOOGL

    # Interactive mode - prompts for URLs:
    python fetch_transcripts.py --interactive
"""

import argparse
import os
import re
import time
import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse


HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}


def extract_transcript_from_fool(url: str) -> dict | None:
    """
    Fetches and extracts transcript text from a Motley Fool URL.
    """
    print(f"   Fetching: {url}")

    try:
        response = requests.get(url, headers=HEADERS, timeout=30)
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"   ❌ Failed to fetch: {e}")
        return None

    soup = BeautifulSoup(response.text, 'html.parser')

    # Extract ticker and quarter from URL
    # Pattern: /apple-aapl-q4-2025-earnings-call-transcript/
    url_path = urlparse(url).path

    # Try to extract ticker from URL
    ticker_match = re.search(r'-([a-z]{1,5})-q([1-4])-(\d{4})', url_path, re.IGNORECASE)
    if ticker_match:
        ticker = ticker_match.group(1).upper()
        quarter = f"Q{ticker_match.group(2)}"
        year = ticker_match.group(3)
    else:
        # Fallback: try to extract from page title
        title = soup.find('title')
        if title:
            title_match = re.search(r'\(([A-Z]{1,5})\).*Q([1-4])\s*(\d{4})', title.text)
            if title_match:
                ticker = title_match.group(1)
                quarter = f"Q{title_match.group(2)}"
                year = title_match.group(3)
            else:
                print("   ❌ Could not parse ticker/quarter from URL or title")
                return None
        else:
            return None

    # Find the main article content
    # Motley Fool uses various containers - try multiple selectors
    content = None

    # Try different content selectors
    selectors = [
        'article.article-content',
        'div.article-body',
        'div.tailwind-article-body',
        'article',
        'div[data-id="article-body"]',
        'main article',
    ]

    for selector in selectors:
        content = soup.select_one(selector)
        if content:
            break

    if not content:
        # Fallback: find the largest text block
        all_divs = soup.find_all('div')
        content = max(all_divs, key=lambda x: len(x.get_text()), default=None)

    if not content:
        print("   ❌ Could not find article content")
        return None

    # Extract text, preserving some structure
    # Remove script and style elements
    for element in content.find_all(['script', 'style', 'nav', 'footer', 'aside']):
        element.decompose()

    # Get text with newlines for paragraphs
    paragraphs = []
    for elem in content.find_all(['p', 'h1', 'h2', 'h3', 'h4', 'li']):
        text = elem.get_text(strip=True)
        if text and len(text) > 10:  # Skip very short elements
            paragraphs.append(text)

    if not paragraphs:
        # Fallback to raw text
        text = content.get_text(separator='\n', strip=True)
    else:
        text = '\n\n'.join(paragraphs)

    # Clean up the text
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r'[ \t]+', ' ', text)

    # Remove common boilerplate
    boilerplate_patterns = [
        r'Image source:.*?\n',
        r'This article represents the opinion.*?\n',
        r'The Motley Fool has positions in.*?\n',
        r'The Motley Fool recommends.*?\n',
        r'\*Average returns of all recommendations.*?\n',
    ]
    for pattern in boilerplate_patterns:
        text = re.sub(pattern, '', text, flags=re.IGNORECASE)

    print(f"   ✅ Extracted {len(text):,} characters for {ticker} {quarter} {year}")

    return {
        "ticker": ticker,
        "quarter": quarter,
        "year": year,
        "content": text,
        "source_url": url
    }


def save_transcript(transcript: dict, output_dir: str) -> str:
    """Saves transcript to the expected directory structure."""
    ticker = transcript["ticker"].upper()
    quarter = transcript["quarter"].upper()
    year = transcript["year"]

    ticker_dir = os.path.join(output_dir, ticker)
    os.makedirs(ticker_dir, exist_ok=True)

    filename = f"{ticker}_{quarter}_{year}.txt"
    filepath = os.path.join(ticker_dir, filename)

    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(f"Source: {transcript['source_url']}\n")
        f.write(f"Ticker: {ticker}\n")
        f.write(f"Quarter: {quarter} {year}\n")
        f.write("=" * 60 + "\n\n")
        f.write(transcript["content"])

    print(f"   💾 Saved: {filepath}")
    return filepath


def search_google_for_transcripts(ticker: str, num_quarters: int = 4) -> list[str]:
    """
    Searches Google for Motley Fool transcript URLs.
    Returns list of URLs found.
    """
    print(f"\n🔍 Searching for {ticker} transcripts...")

    # This is a simplified approach - Google may block automated requests
    # In practice, you'd want to use a proper search API

    search_query = f"site:fool.com {ticker} earnings call transcript"
    search_url = f"https://www.google.com/search?q={search_query.replace(' ', '+')}"

    try:
        response = requests.get(search_url, headers=HEADERS, timeout=10)
        soup = BeautifulSoup(response.text, 'html.parser')

        # Extract URLs from search results
        urls = []
        for link in soup.find_all('a', href=True):
            href = link['href']
            if 'fool.com' in href and 'earnings-call-transcript' in href:
                # Extract actual URL from Google redirect
                url_match = re.search(r'(https://www\.fool\.com/[^&]+)', href)
                if url_match:
                    urls.append(url_match.group(1))

        # Deduplicate while preserving order
        seen = set()
        unique_urls = []
        for url in urls:
            if url not in seen:
                seen.add(url)
                unique_urls.append(url)

        return unique_urls[:num_quarters]

    except Exception as e:
        print(f"   ⚠️ Google search failed: {e}")
        return []


def get_fool_transcript_urls(ticker: str, num_quarters: int = 4) -> list[str]:
    """
    Attempts to find transcript URLs for a ticker.
    Uses multiple strategies.
    """
    urls = []

    # Strategy 1: Try common URL patterns
    years = [2025, 2024]
    quarters = ["q4", "q3", "q2", "q1"]

    ticker_lower = ticker.lower()
    ticker_name_map = {
        "AAPL": "apple",
        "MSFT": "microsoft",
        "GOOGL": "alphabet",
        "GOOG": "alphabet",
        "AMZN": "amazon",
        "META": "meta-platforms",
        "NVDA": "nvidia",
        "TSLA": "tesla",
        "JPM": "jpmorgan-chase",
        "V": "visa",
        "JNJ": "johnson-johnson",
        "WMT": "walmart",
        "PG": "procter-gamble",
        "MA": "mastercard",
        "UNH": "unitedhealth-group",
        "HD": "home-depot",
        "DIS": "walt-disney",
        "BAC": "bank-of-america",
        "NFLX": "netflix",
        "ADBE": "adobe",
        "CRM": "salesforce",
        "CSCO": "cisco-systems",
        "PFE": "pfizer",
        "TMO": "thermo-fisher",
        "ABT": "abbott-laboratories",
        "COST": "costco-wholesale",
        "AVGO": "broadcom",
        "NKE": "nike",
        "MRK": "merck",
        "PEP": "pepsico",
        "KO": "coca-cola",
        "LLY": "eli-lilly",
        "ORCL": "oracle",
        "ACN": "accenture",
        "MCD": "mcdonalds",
        "INTC": "intel",
        "AMD": "amd",
    }

    company_name = ticker_name_map.get(ticker.upper(), ticker_lower)

    count = 0
    for year in years:
        for q in quarters:
            if count >= num_quarters:
                break

            # Try different URL patterns
            patterns = [
                f"https://www.fool.com/earnings/call-transcripts/{year}/*//{company_name}-{ticker_lower}-{q}-{year}-earnings-call-transcript/",
                f"https://www.fool.com/earnings/call-transcripts/{year}/*/*/{ticker_lower}-{q}-{year}-earnings-call-transcript/",
            ]

            # We can't easily enumerate dates, so we'll rely on search
            count += 1
        if count >= num_quarters:
            break

    # Strategy 2: Use search
    search_urls = search_google_for_transcripts(ticker, num_quarters)
    urls.extend(search_urls)

    return urls[:num_quarters]


def interactive_mode(output_dir: str):
    """Interactive mode for entering URLs manually."""
    print("\n" + "=" * 60)
    print("📝 INTERACTIVE MODE")
    print("=" * 60)
    print("""
Enter Motley Fool transcript URLs one per line.
Enter 'done' when finished.
Enter 'search TICKER' to get search links.

Example URL:
https://www.fool.com/earnings/call-transcripts/2025/10/31/apple-q4-2025-earnings-call-transcript/
""")

    urls = []
    while True:
        try:
            user_input = input("\nURL (or 'done'/'search TICKER'): ").strip()
        except EOFError:
            break

        if user_input.lower() == 'done':
            break
        elif user_input.lower().startswith('search '):
            ticker = user_input.split()[1].upper()
            print(f"\n🔍 Search for {ticker} transcripts:")
            print(f"   https://www.google.com/search?q=site:fool.com+{ticker}+earnings+call+transcript+2025")
            print(f"   https://www.google.com/search?q=site:fool.com+{ticker}+earnings+call+transcript+2024")
            continue
        elif user_input.startswith('http'):
            urls.append(user_input)
            print(f"   Added ({len(urls)} URLs total)")
        else:
            print("   ⚠️ Please enter a valid URL starting with http")

    if urls:
        print(f"\n📥 Processing {len(urls)} URLs...")
        for url in urls:
            transcript = extract_transcript_from_fool(url)
            if transcript:
                save_transcript(transcript, output_dir)
            time.sleep(1)  # Be polite to the server


def fetch_from_urls(urls: list[str], output_dir: str):
    """Fetch transcripts from a list of URLs."""
    print(f"\n📥 Fetching {len(urls)} transcripts...")

    for url in urls:
        transcript = extract_transcript_from_fool(url)
        if transcript:
            save_transcript(transcript, output_dir)
        time.sleep(1)  # Be polite to the server


def print_search_links(tickers: list[str]):
    """Print Google search links for finding transcripts."""
    print("\n" + "=" * 60)
    print("🔍 SEARCH LINKS FOR TRANSCRIPTS")
    print("=" * 60)
    print("""
Open these links in your browser, then copy the transcript URLs
and run this script with --urls flag.
""")

    for ticker in tickers:
        print(f"\n{ticker}:")
        print(f"   2025: https://www.google.com/search?q=site:fool.com+{ticker}+earnings+call+transcript+2025")
        print(f"   2024: https://www.google.com/search?q=site:fool.com+{ticker}+earnings+call+transcript+2024")


def main():
    parser = argparse.ArgumentParser(
        description="Fetch earnings call transcripts from Motley Fool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Interactive mode - enter URLs one by one:
  python fetch_transcripts.py --interactive

  # Fetch from specific URLs:
  python fetch_transcripts.py --urls "https://fool.com/..." "https://fool.com/..."

  # Get search links for multiple tickers:
  python fetch_transcripts.py --ticker AAPL MSFT GOOGL --search-only
        """
    )
    parser.add_argument("--ticker", "-t", nargs="+",
                        help="Stock ticker(s) to search for")
    parser.add_argument("--urls", "-u", nargs="+",
                        help="Direct URLs to Motley Fool transcripts")
    parser.add_argument("--interactive", "-i", action="store_true",
                        help="Interactive mode - enter URLs manually")
    parser.add_argument("--search-only", "-s", action="store_true",
                        help="Only print search links, don't fetch")
    parser.add_argument("--output", "-o", default="../data/transcripts",
                        help="Output directory (default: ../data/transcripts)")

    args = parser.parse_args()

    # Ensure output directory exists
    os.makedirs(args.output, exist_ok=True)

    if args.interactive:
        interactive_mode(args.output)
    elif args.urls:
        fetch_from_urls(args.urls, args.output)
    elif args.ticker:
        if args.search_only:
            print_search_links(args.ticker)
        else:
            # Try to find and fetch transcripts
            for ticker in args.ticker:
                urls = get_fool_transcript_urls(ticker)
                if urls:
                    fetch_from_urls(urls, args.output)
                else:
                    print(f"\n⚠️ Could not find URLs automatically for {ticker}")
                    print(f"   Try: python fetch_transcripts.py --ticker {ticker} --search-only")
    else:
        parser.print_help()
        print("\n💡 Quick start:")
        print("   python fetch_transcripts.py --interactive")


if __name__ == "__main__":
    main()
