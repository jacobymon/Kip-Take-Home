# src/verifier_engine.py
import argparse
import json
import os
from dotenv import load_dotenv
from anthropic import Anthropic

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

class KipAgent:
    def __init__(self, ticker, data_dir="data"):
        self.ticker = ticker.upper()
        self.data_dir = data_dir
        self.anthropic = Anthropic()

    def load_data(self):
        """Loads both JSON files: Transcripts and Financials."""
        base = os.path.join(self.data_dir, self.ticker)
        
        # 1. Load Transcripts JSON
        trans_path = os.path.join(base, f"{self.ticker}_transcripts.json")
        if not os.path.exists(trans_path):
            print(f"❌ Transcripts file missing: {trans_path}")
            return [], []
            
        with open(trans_path, 'r') as f:
            t_data = json.load(f)
            transcripts = t_data.get("transcripts", [])

        # 2. Load Financials JSON
        fin_path = os.path.join(base, f"{self.ticker}_financials.json")
        if not os.path.exists(fin_path):
            print(f"❌ Financials file missing: {fin_path}")
            return [], []

        with open(fin_path, 'r') as f:
            f_data = json.load(f)
            financials = f_data.get("financials", [])
            
        return transcripts, financials

    def find_matching_financials(self, t_quarter, t_year, financials_list):
        """
        Matches a Transcript Quarter (e.g. 'Q4', '2025') to a Financial Entry.
        Simple Logic: Look for matching 'period' and 'date' year.
        """
        for fin in financials_list:
            # Check period match (Q4 == Q4)
            if fin.get('period') == t_quarter:
                # Check year match (2025 in '2025-09-30')
                if t_year in fin.get('date', ''):
                    return fin
        return None

    def extract_claims(self, text, quarter_label):
        """Extracts claims using Claude (Haiku)."""
        print(f"   🧠 Extracting claims for {quarter_label}...")
        
        system = "You are a financial auditor. Output JSON only. Key: 'claims'."
        prompt = f"""
        Extract quantitative claims for: 'revenue', 'eps', 'operating_income'.
        Format: {{ "metric": "revenue", "claimed_value": 123000, "quote": "..." }}
        
        TRANSCRIPT (Excerpt):
        {text[:15000]}
        """
        
        try:
            msg = self.anthropic.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=1000,
                system=system,
                messages=[{"role": "user", "content": prompt}]
            )
            # Rough JSON parsing
            content = msg.content[0].text
            if "```" in content:
                content = content.split("```json")[-1].split("```")[0]
            
            data = json.loads(content)
            return data.get("claims", [])
        except Exception as e:
            print(f"   ⚠️ Extraction failed: {e}")
            return []

    def verify(self, claims, financial_record):
        """Compares extracted claims to the financial record."""
        results = []
        for claim in claims:
            metric = claim.get('metric')
            # Mapping
            key_map = {"revenue": "revenue", "eps": "eps", "operating_income": "operatingIncome"}
            fin_key = key_map.get(metric)
            
            if not fin_key or fin_key not in financial_record:
                continue

            actual = float(financial_record[fin_key])
            claimed = float(claim.get('claimed_value', 0))
            
            if actual == 0: continue
            
            diff = (claimed - actual) / actual
            status = "MISLEADING" if abs(diff) > 0.05 else "VERIFIED"
            
            results.append({
                "status": status,
                "metric": metric,
                "claimed": claimed,
                "actual": actual,
                "diff_pct": round(diff * 100, 2),
                "quote": claim.get('quote')
            })
        return results

    def run(self):
        print(f"🕵️  Kip Agent: Verifying {self.ticker} (Batch Mode)")
        transcripts, financials = self.load_data()
        
        if not transcripts:
            print("No transcripts found. Run fetch_transcripts.py first.")
            return

        full_report = []

        # Loop through EVERY transcript in the JSON
        for t in transcripts:
            q_label = f"{t['quarter']} {t['year']}"
            print(f"\n📄 Processing: {q_label}")
            
            # 1. Match Data
            fin_record = self.find_matching_financials(t['quarter'], t['year'], financials)
            if not fin_record:
                print(f"   ⚠️  No matching financials found for {q_label}. Skipping.")
                continue
                
            # 2. Extract
            claims = self.extract_claims(t['content'], q_label)
            
            # 3. Verify
            results = self.verify(claims, fin_record)
            
            # Print specific discrepancies for this quarter
            for r in results:
                icon = "✅" if r['status'] == "VERIFIED" else "🚨"
                print(f"   {icon} {r['metric']}: {r['claimed']:,.0f} vs {r['actual']:,.0f} ({r['diff_pct']}%)")
            
            full_report.extend(results)

        # Save Report
        with open("report.json", "w") as f:
            json.dump(full_report, f, indent=2)
        print(f"\n📄 Final Report saved with {len(full_report)} verification points.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", required=True)
    args = parser.parse_args()
    
    KipAgent(args.ticker).run()