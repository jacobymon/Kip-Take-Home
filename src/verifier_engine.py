# src/verifier_engine.py
from __future__ import annotations
import argparse
import json
import os
from dotenv import load_dotenv
from anthropic import Anthropic
from data_client import DataClient

# Load .env from project root (one level up from src/)
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))


class KipAgent:
    def __init__(self, ticker, transcripts_dir="../data/transcripts"):
        self.ticker = ticker.upper()
        self.client = DataClient(transcripts_dir=transcripts_dir)
        self.anthropic = Anthropic()

    def extract_claims(self, transcript_text: str) -> list[dict]:
        """
        Uses Claude to extract verifiable quantitative claims from transcript text.
        Returns a list of claims with metric names and claimed values.
        """
        prompt = f"""Analyze this earnings call transcript and extract all quantitative financial claims.

For each claim, identify:
1. The metric being discussed. Use these exact field names when applicable:
   - revenue (total revenue)
   - netIncome (net income/profit)
   - operatingIncome (operating income)
   - grossProfit (gross profit)
   - eps (earnings per share)
   - revenueGrowth (year-over-year revenue growth as decimal, e.g., 0.15 for 15%)
2. The claimed numeric value (convert to raw numbers, e.g., "$120 billion" -> 120000000000)
3. The original quote from the transcript

Return ONLY valid JSON in this exact format:
{{
  "claims": [
    {{
      "metric": "revenue",
      "value": 120000000000,
      "quote": "Our revenue grew to $120 billion"
    }}
  ]
}}

Transcript:
{transcript_text}"""

        response = self.anthropic.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}]
        )

        response_text = response.content[0].text
        try:
            # Handle potential markdown code blocks in response
            if "```json" in response_text:
                response_text = response_text.split("```json")[1].split("```")[0]
            elif "```" in response_text:
                response_text = response_text.split("```")[1].split("```")[0]

            parsed = json.loads(response_text.strip())
            return parsed.get("claims", [])
        except json.JSONDecodeError:
            print(f"⚠️  Failed to parse LLM response: {response_text[:200]}...")
            return []

    def verify_claims(self, claims: list[dict], financials: dict) -> list[dict]:
        """
        Compares extracted claims against actual financial data.
        Returns a list of verification results.
        """
        results = []
        for claim in claims:
            metric = claim.get("metric")
            claimed_value = claim.get("value")
            quote = claim.get("quote", "")

            if metric not in financials or financials[metric] is None:
                results.append({
                    "status": "UNVERIFIABLE",
                    "metric": metric,
                    "claimed_value": claimed_value,
                    "quote": quote,
                    "reason": f"Metric '{metric}' not found in financial data"
                })
                continue

            actual_value = financials[metric]

            # Handle potential type mismatches
            try:
                claimed_value = float(claimed_value)
                actual_value = float(actual_value)
            except (ValueError, TypeError):
                results.append({
                    "status": "UNVERIFIABLE",
                    "metric": metric,
                    "claimed_value": claimed_value,
                    "actual_value": actual_value,
                    "quote": quote,
                    "reason": "Could not compare values"
                })
                continue

            # Calculate discrepancy
            if actual_value != 0:
                discrepancy_pct = ((claimed_value - actual_value) / abs(actual_value)) * 100
            else:
                discrepancy_pct = 100 if claimed_value != 0 else 0

            discrepancy = claimed_value - actual_value

            # Flag as misleading if discrepancy > 5%
            is_misleading = abs(discrepancy_pct) > 5

            results.append({
                "status": "MISLEADING" if is_misleading else "VERIFIED",
                "metric": metric,
                "claimed_value": claimed_value,
                "actual_value": actual_value,
                "discrepancy": discrepancy,
                "discrepancy_pct": round(discrepancy_pct, 2),
                "quote": quote
            })

        return results

    def match_quarter_to_financials(self, quarter: str, year: str, financials_list: list) -> dict | None:
        """
        Matches a transcript quarter (e.g., Q4, 2024) to the corresponding financial data.
        """
        quarter_map = {"Q1": "03", "Q2": "06", "Q3": "09", "Q4": "12"}
        target_month = quarter_map.get(quarter.upper(), None)

        if not target_month:
            return financials_list[0] if financials_list else None

        for fin in financials_list:
            fin_date = fin.get("date", "")
            # FMP dates are like "2024-09-30"
            if fin_date.startswith(year) and f"-{target_month}-" in fin_date:
                return fin

        # Fallback: return most recent
        return financials_list[0] if financials_list else None

    def analyze_quarter(self, transcript: dict, financials: dict) -> dict:
        """Analyze a single quarter's transcript against financials."""
        quarter = transcript.get("quarter", "Unknown")
        year = transcript.get("year", "Unknown")

        print(f"\n📄 Analyzing {quarter} {year}...")
        print(f"   Transcript: {transcript.get('source_file', 'N/A')}")

        # Extract claims
        claims = self.extract_claims(transcript["content"])
        print(f"   Found {len(claims)} quantitative claims")

        if not claims:
            return {
                "quarter": quarter,
                "year": year,
                "claims_found": 0,
                "results": [],
                "summary": {"verified": 0, "misleading": 0, "unverifiable": 0}
            }

        # Verify claims
        results = self.verify_claims(claims, financials)

        # Summarize
        summary = {
            "verified": sum(1 for r in results if r["status"] == "VERIFIED"),
            "misleading": sum(1 for r in results if r["status"] == "MISLEADING"),
            "unverifiable": sum(1 for r in results if r["status"] == "UNVERIFIABLE")
        }

        return {
            "quarter": quarter,
            "year": year,
            "claims_found": len(claims),
            "results": results,
            "summary": summary
        }

    def run(self, output_file: str = None):
        """
        Main execution: analyze all available quarters for the ticker.
        """
        print(f"🕵️  Analyzing {self.ticker}...")
        print("=" * 60)

        # Fetch data
        transcripts = self.client.get_transcripts(self.ticker, limit=4)
        financials_list = self.client.get_financials(self.ticker, limit=8)

        if not transcripts:
            print(f"❌ No transcripts found for {self.ticker}")
            print(f"   Add transcript files to: data/transcripts/{self.ticker}/")
            return None

        if not financials_list:
            print(f"❌ Could not fetch financials for {self.ticker}")
            return None

        print(f"📊 Found {len(transcripts)} transcript(s) and {len(financials_list)} financial period(s)")

        # Analyze each quarter
        all_results = []
        for transcript in transcripts:
            quarter = transcript.get("quarter", "Q1")
            year = transcript.get("year", "2024")

            # Match to correct financial quarter
            financials = self.match_quarter_to_financials(quarter, year, financials_list)

            if not financials:
                print(f"⚠️  No matching financials for {quarter} {year}")
                continue

            quarter_result = self.analyze_quarter(transcript, financials)
            all_results.append(quarter_result)

        # Generate report
        report = {
            "ticker": self.ticker,
            "quarters_analyzed": len(all_results),
            "analysis": all_results,
            "overall_summary": {
                "total_claims": sum(q["claims_found"] for q in all_results),
                "verified": sum(q["summary"]["verified"] for q in all_results),
                "misleading": sum(q["summary"]["misleading"] for q in all_results),
                "unverifiable": sum(q["summary"]["unverifiable"] for q in all_results)
            }
        }

        # Print summary
        self._print_report(report)

        # Save to file if specified
        if output_file:
            with open(output_file, "w") as f:
                json.dump(report, f, indent=2)
            print(f"\n💾 Report saved to: {output_file}")

        return report

    def _print_report(self, report: dict):
        """Print a formatted report to console."""
        print("\n" + "=" * 60)
        print(f"📊 VERIFICATION REPORT: {report['ticker']}")
        print("=" * 60)

        for quarter_data in report["analysis"]:
            q = quarter_data["quarter"]
            y = quarter_data["year"]
            s = quarter_data["summary"]

            print(f"\n--- {q} {y} ---")
            print(f"Claims: {quarter_data['claims_found']} | "
                  f"✅ Verified: {s['verified']} | "
                  f"🚨 Misleading: {s['misleading']} | "
                  f"❓ Unverifiable: {s['unverifiable']}")

            # Show misleading claims
            for r in quarter_data["results"]:
                if r["status"] == "MISLEADING":
                    print(f"\n  🚨 MISLEADING: {r['metric']}")
                    print(f"     Claimed: ${r['claimed_value']:,.0f}")
                    print(f"     Actual:  ${r['actual_value']:,.0f}")
                    print(f"     Off by:  {r['discrepancy_pct']}%")
                    if r.get("quote"):
                        print(f"     Quote: \"{r['quote'][:100]}...\"" if len(r.get("quote", "")) > 100 else f"     Quote: \"{r['quote']}\"")

        # Overall summary
        overall = report["overall_summary"]
        print("\n" + "=" * 60)
        print("📈 OVERALL SUMMARY")
        print("=" * 60)
        print(f"Total Claims Analyzed: {overall['total_claims']}")
        print(f"✅ Verified:      {overall['verified']}")
        print(f"🚨 Misleading:    {overall['misleading']}")
        print(f"❓ Unverifiable:  {overall['unverifiable']}")

        if overall['total_claims'] > 0:
            accuracy = (overall['verified'] / overall['total_claims']) * 100
            print(f"\n📊 Accuracy Rate: {accuracy:.1f}%")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify earnings call claims against financial data")
    parser.add_argument("--ticker", default="AAPL", help="Stock ticker symbol")
    parser.add_argument("--output", "-o", help="Output JSON file path")
    args = parser.parse_args()

    agent = KipAgent(args.ticker)
    agent.run(output_file=args.output)
