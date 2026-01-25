# src/verifier_engine.py
import argparse
import json
import os
import glob
from dotenv import load_dotenv
from anthropic import Anthropic

# Load .env for API Key
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

class KipAgent:
    def __init__(self, ticker, data_dir="data"):
        self.ticker = ticker.upper()
        self.data_dir = data_dir
        self.anthropic = Anthropic()

    def load_files(self):
        """Loads the most recent transcript and the financials JSON."""
        # 1. Find Transcript (Grab the first one found)
        transcript_dir = os.path.join(self.data_dir, self.ticker)
        if not os.path.exists(transcript_dir):
            print(f"❌ Directory not found: {transcript_dir}")
            return None, None
            
        txt_files = glob.glob(os.path.join(transcript_dir, "*.txt"))
        if not txt_files:
            print(f"❌ No transcript files in {transcript_dir}")
            return None, None
            
        transcript_path = txt_files[0] # Just take the first one for now
        print(f"   📄 Reading transcript: {os.path.basename(transcript_path)}")

        with open(transcript_path, 'r') as f:
            transcript_text = f.read()

        # 2. Find Financials
        financials_path = os.path.join(self.data_dir, self.ticker, f"{self.ticker}_financials.json")
        if not os.path.exists(financials_path):
            print(f"❌ Financials not found: {financials_path}")
            return None, None

        with open(financials_path, 'r') as f:
            financials_json = json.load(f)

        return transcript_text, financials_json

    def extract_claims_with_claude(self, transcript):
        """Uses Claude to extract structured data from unstructured text."""
        print("   🧠 Asking Claude to extract claims (Haiku Mode)...")
        
        # PROMPT ENGINEERING: Enforce strict Schema
        system_prompt = """You are a financial auditor. Extract quantitative claims from the text.
        Output a JSON object with a single key "claims" containing a list of claim objects.
        No preamble, no markdown."""
        
        user_prompt = f"""
        Analyze the text below. Extract specific claims about:
        - "revenue"
        - "eps" (Earnings Per Share)
        - "operating_income"
        
        For each claim, output an object with:
        1. "metric": Exact string ("revenue", "eps", or "operating_income")
        2. "claimed_value": Numeric (convert 1.2B to 1200000000)
        3. "quote": The substring
        
        Example Output:
        {{
            "claims": [
                {{ "metric": "revenue", "claimed_value": 100, "quote": "rev was 100" }}
            ]
        }}
        
        TRANSCRIPT:
        {transcript[:15000]}
        """

        try:
            message = self.anthropic.messages.create(
                model="claude-3-haiku-20240307", # Fast & Cheap
                max_tokens=1500,
                temperature=0,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}]
            )
            
            content = message.content[0].text
            # Clean potential Markdown wrappers
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                content = content.split("```")[1].split("```")[0]
            
            return json.loads(content)
        except Exception as e:
            print(f"   ❌ LLM Error: {e}")
            return {"claims": []}

    def verify_logic(self, claims, financials):
        """Compares Claims vs. The Truth (Financials JSON)."""
        report = []
        
        # Helper: Get the most recent quarter from financials (Targeting Q4 2025 based on your data)
        # In a real app, match dates. Here we take the first/most recent entry.
        truth_quarter = financials['financials'][0] 
        print(f"   📊 Comparing against Financial Record: {truth_quarter.get('period')} {truth_quarter.get('date')}")

        for claim in claims:
            # SAFETY CHECK: Ensure claim is a dictionary
            if not isinstance(claim, dict):
                continue
                
            metric = claim.get('metric')
            val_claimed = claim.get('claimed_value')
            
            # Map Transcript Metric -> Financial JSON Key
            key_map = {
                "revenue": "revenue",
                "eps": "eps",
                "operating_income": "operatingIncome"
            }
            
            if metric not in key_map: continue
            
            json_key = key_map[metric]
            
            if json_key not in truth_quarter:
                continue
                
            val_actual = float(truth_quarter[json_key])
            val_claimed = float(val_claimed)
            
            # The Math: Calculate Discrepancy %
            if val_actual == 0: continue
            delta = val_claimed - val_actual
            pct_diff = (delta / val_actual) * 100
            
            # The Logic: Define "Misleading" (>5% variance)
            status = "VERIFIED"
            if abs(pct_diff) > 5.0:
                status = "MISLEADING"
            
            report.append({
                "status": status,
                "metric": metric,
                "claimed": val_claimed,
                "actual": val_actual,
                "diff_pct": round(pct_diff, 2),
                "quote": claim.get('quote', 'N/A')
            })
            
        return report

    def run(self):
        print(f"🕵️  Kip Agent Analyzing: {self.ticker}")
        
        # 1. Load Data
        transcript, financials = self.load_files()
        if not transcript: return

        # 2. Extract Claims
        claims_data = self.extract_claims_with_claude(transcript)
        
        # --- ROBUST PARSING FIX ---
        claims_list = []
        if isinstance(claims_data, dict):
            # Try to find the list inside standard keys
            if "claims" in claims_data:
                claims_list = claims_data["claims"]
            elif "analysis" in claims_data:
                claims_list = claims_data["analysis"]
            else:
                # If it's a dict but no known key, maybe it's a single claim object?
                # or maybe the LLM failed. We print debug info.
                print(f"   ⚠️ Warning: Unexpected JSON structure keys: {claims_data.keys()}")
                claims_list = []
        elif isinstance(claims_data, list):
            claims_list = claims_data
        
        print(f"   📝 Extracted {len(claims_list)} claims.")

        # 3. Verify
        report = self.verify_logic(claims_list, financials)
        
        # 4. Output Result
        print("\n" + "="*50)
        print("FINAL REPORT")
        print("="*50)
        
        if not report:
            print("No verifiable claims found or matched.")
            
        for item in report:
            icon = "✅" if item['status'] == "VERIFIED" else "🚨"
            print(f"{icon} {item['status']}: {item['metric'].upper()}")
            print(f"   Claimed: {item['claimed']:,.2f}")
            print(f"   Actual:  {item['actual']:,.2f}")
            print(f"   Delta:   {item['diff_pct']}%")
            print(f"   Quote:   \"{item['quote']}\"")
            print("-" * 30)
            
        with open('report.json', 'w') as f:
            json.dump(report, f, indent=2)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", required=True)
    args = parser.parse_args()
    
    agent = KipAgent(args.ticker)
    agent.run()