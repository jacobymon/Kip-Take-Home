import json
import os

class MockFMPClient:
    def __init__(self, data_dir="data"):
        self.data_dir = data_dir

    def get_transcripts(self, ticker, limit=4):
        """
        Simulates fetching the last N transcripts.
        Reads from text files named {TICKER}_Q{N}_{YEAR}.txt
        """
        transcripts = []
        # In a real app, you'd calculate dates. 
        # For this mock, we just grab specific files we know exist.
        filenames = [f"{ticker}_Q4_2025.txt", f"{ticker}_Q3_2025.txt"]
        
        for fname in filenames[:limit]:
            path = os.path.join(self.data_dir, fname)
            if os.path.exists(path):
                with open(path, "r") as f:
                    # Return structure mimics FMP API response
                    transcripts.append({
                        "symbol": ticker,
                        "content": f.read(),
                        "date": "2025-12-01" # Mock date
                    })
            else:
                print(f"Warning: Mock file {path} not found.")
        
        return transcripts

    def get_financials(self, ticker, limit=4):
        """
        Simulates fetching structured income statements.
        Reads from a single JSON file named {TICKER}_financials.json
        """
        path = os.path.join(self.data_dir, f"{ticker}_financials.json")
        if os.path.exists(path):
            with open(path, "r") as f:
                data = json.load(f)
                # Ensure we return the list of reports, just like the API
                return data.get("financials", [])[:limit]
        return []