# src/verifier_engine.py
import argparse
import json
from mock_client import MockFMPClient  # <--- Import your new mock

class KipAgent:
    def __init__(self, ticker):
        self.ticker = ticker
        # SWAP: Use Mock client instead of requests
        self.client = MockFMPClient() 

    def run(self):
        print(f"🕵️  Analyzing {self.ticker} using MOCK data...")
        
        # 1. Fetch Data
        transcripts = self.client.get_transcripts(self.ticker)
        financials = self.client.get_financials(self.ticker)
        
        if not transcripts or not financials:
            print("❌ Error: Missing mock data files.")
            return

        # 2. The Logic (Simplified for demonstration)
        # In the next step, we will use Claude to extract this claim dynamically.
        # For now, we hardcode the claim found in the text file above.
        claim_metric = "operatingIncome"
        claim_value = 45000000000  # CEO said $45B
        
        actual_value = financials[0]['operatingIncome'] # Truth is $40B (from JSON)

        # 3. Verification
        discrepancy = claim_value - actual_value
        is_misleading = abs(discrepancy) > 1000000000 # Flag if > $1B difference

        report = {
            "status": "MISLEADING" if is_misleading else "VERIFIED",
            "claim": f"CEO claimed {claim_metric} was ${claim_value/1e9}B",
            "truth": f"Financials show ${actual_value/1e9}B",
            "delta": f"${discrepancy/1e9}B discrepancy detected"
        }

        print(json.dumps(report, indent=2))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", default="AAPL")
    args = parser.parse_args()
    
    agent = KipAgent(args.ticker)
    agent.run()