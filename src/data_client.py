import os
import glob
import requests


class DataClient:
    """
    Hybrid data client:
    - Transcripts: Local files (downloaded from open source datasets)
    - Financials: FMP API (free tier)
    """

    FMP_BASE_URL = "https://financialmodelingprep.com/api/v3"

    def __init__(self, transcripts_dir="data/transcripts"):
        self.transcripts_dir = transcripts_dir
        self.fmp_api_key = os.getenv("FMP_API_KEY")
        if not self.fmp_api_key:
            raise ValueError("FMP_API_KEY environment variable not set")

    def get_transcripts(self, ticker, limit=4):
        """
        Reads transcript files from local directory.
        Expected structure: data/transcripts/{TICKER}/{TICKER}_Q{N}_{YEAR}.txt

        Returns list of dicts with 'content', 'date', 'quarter', 'year' keys.
        """
        ticker_dir = os.path.join(self.transcripts_dir, ticker.upper())

        if not os.path.exists(ticker_dir):
            print(f"⚠️  No transcript directory found: {ticker_dir}")
            print(f"   Please add transcript files to: {ticker_dir}/")
            return []

        # Find all transcript files for this ticker
        pattern = os.path.join(ticker_dir, f"{ticker.upper()}_Q*_*.txt")
        files = sorted(glob.glob(pattern), reverse=True)  # Most recent first

        if not files:
            print(f"⚠️  No transcript files found matching: {pattern}")
            return []

        transcripts = []
        for filepath in files[:limit]:
            filename = os.path.basename(filepath)
            # Parse filename: TICKER_Q{N}_{YEAR}.txt
            parts = filename.replace(".txt", "").split("_")
            if len(parts) >= 3:
                quarter = parts[1]  # e.g., "Q4"
                year = parts[2]     # e.g., "2024"
            else:
                quarter, year = "Unknown", "Unknown"

            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()

            transcripts.append({
                "symbol": ticker.upper(),
                "content": content,
                "quarter": quarter,
                "year": year,
                "date": f"{year}-{quarter}",
                "source_file": filepath
            })

        return transcripts

    def get_financials(self, ticker, limit=4, period="quarter"):
        """
        Fetches income statement data from FMP API (free tier).

        Args:
            ticker: Stock symbol
            limit: Number of periods to fetch
            period: 'quarter' or 'annual'
        """
        url = f"{self.FMP_BASE_URL}/income-statement/{ticker}"
        params = {
            "apikey": self.fmp_api_key,
            "limit": limit,
            "period": period
        }

        try:
            response = requests.get(url, params=params)
            response.raise_for_status()
            data = response.json()
        except requests.exceptions.RequestException as e:
            print(f"⚠️  FMP API error for {ticker}: {e}")
            return []

        if not data:
            print(f"⚠️  No financial data found for {ticker}")
            return []

        # Map FMP fields to our expected structure
        financials = []
        for item in data[:limit]:
            financials.append({
                "date": item.get("date"),
                "period": item.get("period"),
                "revenue": item.get("revenue"),
                "netIncome": item.get("netIncome"),
                "operatingIncome": item.get("operatingIncome"),
                "grossProfit": item.get("grossProfit"),
                "eps": item.get("eps"),
                "epsdiluted": item.get("epsdiluted"),
                "revenueGrowth": item.get("revenueGrowth"),
            })

        return financials

    def list_available_tickers(self):
        """Returns list of tickers that have local transcript data."""
        if not os.path.exists(self.transcripts_dir):
            return []

        return [
            d for d in os.listdir(self.transcripts_dir)
            if os.path.isdir(os.path.join(self.transcripts_dir, d))
        ]
