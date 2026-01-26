# src/verifier_engine.py
import argparse
import json
import os
import re
from typing import List, Dict, Any
from dotenv import load_dotenv
from anthropic import Anthropic

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

# Available SEC financial keys for direct verification
SEC_FINANCIAL_KEYS = {
    "revenue", "total revenue", "net sales",
    "eps", "earnings per share", "diluted eps",
    "net income", "net profit",
    "operating income",
    "gross profit"
}

class KipAgent:
    def __init__(self, ticker, data_dir="data"):
        self.ticker = ticker.upper()
        self.data_dir = data_dir
        self.anthropic = Anthropic()

    # --- DATA LOADING ---
    def load_data(self):
        base = os.path.join(self.data_dir, self.ticker)
        trans_path = os.path.join(base, f"{self.ticker}_transcripts.json")
        fin_path = os.path.join(base, f"{self.ticker}_financials.json")

        if not os.path.exists(trans_path) or not os.path.exists(fin_path):
            print("❌ Data files missing.")
            return [], []

        with open(trans_path, 'r') as f:
            transcripts = json.load(f).get("transcripts", [])
        with open(fin_path, 'r') as f:
            financials = json.load(f).get("financials", [])

        return transcripts, financials

    def find_matching_financials(self, t_quarter, t_year, financials_list):
        for fin in financials_list:
            if fin.get('period') == t_quarter and fin.get('year') == t_year:
                return fin
        return None

    # --- HELPER: Check if text contains numbers ---
    def _contains_number(self, text):
        """Check if text contains numbers in digit or word form."""
        if not text:
            return False

        # Digit patterns: $49, 10%, 3.5x, 102,000,000
        digit_pattern = r'\d+(?:[,\.]\d+)*'
        if re.search(digit_pattern, text):
            return True

        # Word numbers
        number_words = [
            'zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven',
            'eight', 'nine', 'ten', 'eleven', 'twelve', 'thirteen', 'fourteen',
            'fifteen', 'sixteen', 'seventeen', 'eighteen', 'nineteen', 'twenty',
            'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety',
            'hundred', 'thousand', 'million', 'billion', 'trillion',
            'first', 'second', 'third', 'fourth', 'fifth', 'double', 'triple', 'quadruple'
        ]
        text_lower = text.lower()
        for word in number_words:
            if re.search(rf'\b{word}\b', text_lower):
                return True

        return False

    # --- ROUTER (Extract & Classify) ---
    def extract_and_route(self, text, quarter_label) -> List[Dict[str, Any]]:
        print(f"   🧠  Routing claims for {quarter_label}...")

        system = "You are a precise financial claim extractor. Output valid JSON only."

        # Build the list of SEC-verifiable metrics for the prompt
        sec_metrics_list = ", ".join(sorted(SEC_FINANCIAL_KEYS))

        prompt = f"""
Extract 8-10 notable claims from this earnings call transcript.
Include a MIX of quantitative claims (with numbers) AND qualitative claims (status assertions).

STRICT CLASSIFICATION RULES:

1. "sec_verifiable" = TRUE only if the metric is EXACTLY one of these aggregate company metrics:
   [{sec_metrics_list}]

   Examples that ARE sec_verifiable:
   - "Total revenue was $94 billion" (metric: "revenue")
   - "EPS came in at $1.40" (metric: "eps")

   Examples that are NOT sec_verifiable (these are segment/product-specific):
   - "iPhone revenue was $49 billion" -> sec_verifiable: false
   - "Services revenue grew 14%" -> sec_verifiable: false
   - "Mac revenue hit $7 billion" -> sec_verifiable: false

2. "type" classification:
   - "quantitative": Claims containing SPECIFIC NUMBERS (digits like "$49 billion", "10%", "2.35 billion")
   - "qualitative": Claims that make assertions WITHOUT specific numbers, including:
     * Status claims: "all-time high", "record", "highest ever" (without a specific $ amount)
     * Ranking claims: "number one in the market", "leading position"
     * Trend claims: "grew in every segment", "strong momentum"
     Examples:
     - "iPhone installed base grew to an all-time high" -> qualitative (no specific number)
     - "iPhone installed base reached 1.5 billion" -> quantitative (has specific number)

3. REQUIRED fields for EVERY claim:
   - "type": "quantitative" or "qualitative"
   - "sec_verifiable": true or false (for quantitative claims that match exact SEC metrics)
   - "metric": What is being measured (e.g., "iPhone revenue", "iPhone installed base", "customer satisfaction")
   - "value": The numeric value if quantitative (convert to raw number: "49 billion" -> 49000000000), null if qualitative
   - "quote": The EXACT quote from the transcript (verbatim, 1-2 sentences max)
   - "adjective": For qualitative claims, the key descriptor (e.g., "all-time high", "record", "strong")

IMPORTANT: Look for claims about:
- Product segments (iPhone, Mac, iPad, Services, Wearables)
- Geographic performance
- Installed base / active users
- Market position statements
- Growth trends and records

Output a JSON object with key "claims" containing an array of claim objects.

TRANSCRIPT:
{text[:25000]}
"""

        try:
            msg = self.anthropic.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=3000,
                temperature=0,
                system=system,
                messages=[{"role": "user", "content": prompt}]
            )

            content = msg.content[0].text
            match = re.search(r'\{.*\}', content, re.DOTALL)
            if match:
                claims = json.loads(match.group(0)).get("claims", [])
                # Post-process: enforce strict routing rules
                return self._enforce_routing_rules(claims)
            return []
        except Exception as e:
            print(f"   ⚠️  Router error: {e}")
            return []

    def _enforce_routing_rules(self, claims):
        """Post-process claims to enforce strict routing rules."""
        processed = []
        for claim in claims:
            quote = claim.get('quote', '')

            # Rule 1: If quote contains specific numbers (digits), it's quantitative
            has_digits = bool(re.search(r'\d', quote))

            # Rule 2: If quote contains number words with amounts, it's quantitative
            # e.g., "forty-nine billion" is quantitative, but "all-time" is not
            amount_words = ['billion', 'million', 'thousand', 'trillion', 'percent', '%']
            has_amount = any(word in quote.lower() for word in amount_words)

            # Rule 3: Superlatives WITHOUT specific amounts are QUALITATIVE
            # e.g., "all-time high" -> qualitative (verifiable assertion without number)
            # but "all-time high of $49 billion" -> quantitative
            superlatives = ['all-time', 'record', 'highest', 'lowest', 'best', 'worst', 'peak', 'all time']
            has_superlative = any(s in quote.lower() for s in superlatives)

            # Determine type based on rules
            if has_digits or has_amount:
                # Has specific numbers -> quantitative
                claim['type'] = 'quantitative'
            elif has_superlative:
                # Has superlative but no specific number -> qualitative (status claim)
                claim['type'] = 'qualitative'
            # else: keep whatever type was assigned

            # Rule: Only exact SEC metric matches are sec_verifiable
            metric = claim.get('metric', '').lower().strip()
            claim['sec_verifiable'] = metric in SEC_FINANCIAL_KEYS

            processed.append(claim)

        return processed

    # --- VERIFICATION LOGIC ---
    def verify_claim(self, claim, fin_record, full_transcript):
        c_type = claim.get('type')
        sec_verifiable = claim.get('sec_verifiable', False)

        if c_type == 'quantitative':
            if sec_verifiable:
                # PATH A: Strict Math Verification (SEC Data)
                primary_key = self._get_primary_financial_key(claim.get('metric'))
                if primary_key:
                    return self._verify_primary_math(claim, fin_record, primary_key)

            # PATH B: LLM Verification for non-SEC quantitative claims
            return self._verify_quantitative_llm(claim, full_transcript)

        elif c_type == 'qualitative':
            # PATH C: LLM Verification for qualitative claims
            return self._verify_qualitative_llm(claim, full_transcript)

        return None

    def _get_primary_financial_key(self, metric_name):
        """
        Strictly maps claims to SEC keys.
        Returns None if the metric implies a sub-segment (like 'iPhone Revenue')
        to ensure we don't compare it against Total Revenue.
        """
        if not metric_name: return None

        m = metric_name.lower().strip()

        # STRICT MATCHING ONLY
        if m in ["revenue", "total revenue", "net sales"]: return "revenue"
        if m in ["eps", "earnings per share", "diluted eps"]: return "eps"
        if m in ["net income", "net profit"]: return "netIncome"
        if m in ["operating income"]: return "operatingIncome"
        if m in ["gross profit"]: return "grossProfit"

        return None

    def _verify_primary_math(self, claim, fin_record, fin_key):
        if fin_key not in fin_record: return None

        try:
            actual = float(fin_record[fin_key])
            claimed = float(claim.get('value', 0))
        except: return None

        if actual == 0: return None
        diff = (claimed - actual) / actual
        status = "VERIFIED" if abs(diff) <= 0.05 else "MISLEADING"

        return {
            "type": "QUANT_SEC",
            "status": status,
            "metric": claim.get('metric'),
            "details": f"Claimed {claimed:,.0f} vs SEC {actual:,.0f}",
            "delta": f"{diff*100:+.2f}%",
            "quote": claim.get('quote'),
            "source": "SEC Filing"
        }

    def _verify_quantitative_llm(self, claim, transcript_context):
        """Chains to LLM to verify quantitative claims not in SEC financials."""
        metric = claim.get('metric', 'Unknown metric')
        print(f"      🔗 Chaining quantitative claim '{metric}' to LLM verification...")

        system = """You are a Financial Fact-Checker. Your job is to verify quantitative claims
that cannot be directly verified against SEC filings (e.g., product segment revenue,
growth rates, installed base numbers).

Analyze the claim against the transcript context and any publicly known information."""

        prompt = f"""
CLAIM TO VERIFY:
- Quote: "{claim.get('quote')}"
- Metric: {metric}
- Claimed Value: {claim.get('value')}

TRANSCRIPT CONTEXT:
{transcript_context[:25000]}

VERIFICATION TASK:
1. Is this claim explicitly stated in the transcript?
2. Is the number consistent with other statements in the transcript?
3. Does this claim contradict any known facts?

OUTPUT JSON (no other text):
{{
    "status": "VERIFIED_TRANSCRIPT" | "PLAUSIBLE" | "UNVERIFIABLE" | "CONTRADICTED",
    "confidence": "HIGH" | "MEDIUM" | "LOW",
    "reason": "One sentence explanation",
    "source": "Transcript quote or 'Management Statement' or 'Cannot verify'"
}}
"""

        try:
            msg = self.anthropic.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=600,
                temperature=0,
                system=system,
                messages=[{"role": "user", "content": prompt}]
            )
            content = msg.content[0].text
            match = re.search(r'\{.*\}', content, re.DOTALL)
            if match:
                res = json.loads(match.group(0))
                return {
                    "type": "QUANT_LLM",
                    "status": res.get("status", "UNKNOWN"),
                    "metric": metric,
                    "details": res.get("reason", "No reason provided"),
                    "confidence": res.get("confidence", "LOW"),
                    "delta": "N/A",
                    "quote": claim.get('quote'),
                    "source": res.get("source", "Unknown")
                }
        except Exception as e:
            print(f"      ⚠️  LLM verification error: {e}")

        return {
            "type": "QUANT_LLM",
            "status": "UNVERIFIABLE",
            "metric": metric,
            "details": "LLM verification failed",
            "confidence": "LOW",
            "delta": "N/A",
            "quote": claim.get('quote'),
            "source": "Verification failed"
        }

    def _verify_qualitative_llm(self, claim, transcript_context):
        """Chains to LLM to verify qualitative claims with source citation."""
        metric = claim.get('metric', 'Unknown')
        print(f"      🔗 Chaining qualitative claim '{metric}' to LLM verification...")

        system = """You are a Financial Analyst evaluating qualitative statements from earnings calls.
Your job is to assess whether qualitative claims are:
- Supported by context in the transcript
- Reasonable given publicly known information
- Pure opinion/forward-looking statements"""

        prompt = f"""
QUALITATIVE CLAIM TO EVALUATE:
- Quote: "{claim.get('quote')}"
- Topic: {metric}
- Key Adjective: {claim.get('adjective', 'N/A')}

TRANSCRIPT CONTEXT:
{transcript_context[:25000]}

EVALUATION TASK:
1. Is this claim supported by specific evidence in the transcript?
2. Is this a verifiable statement or pure opinion/forward-looking?
3. Does the context support or contradict this characterization?

OUTPUT JSON (no other text):
{{
    "status": "SUPPORTED" | "OPINION" | "FORWARD_LOOKING" | "UNSUPPORTED",
    "confidence": "HIGH" | "MEDIUM" | "LOW",
    "reason": "One sentence explanation of your assessment",
    "supporting_evidence": "Brief quote from transcript that supports/contradicts, or 'No direct evidence'"
}}
"""

        try:
            msg = self.anthropic.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=600,
                temperature=0,
                system=system,
                messages=[{"role": "user", "content": prompt}]
            )
            content = msg.content[0].text
            match = re.search(r'\{.*\}', content, re.DOTALL)
            if match:
                res = json.loads(match.group(0))
                return {
                    "type": "QUAL_LLM",
                    "status": res.get("status", "UNKNOWN"),
                    "metric": metric,
                    "details": res.get("reason", "No reason provided"),
                    "confidence": res.get("confidence", "LOW"),
                    "delta": "N/A",
                    "quote": claim.get('quote'),
                    "source": res.get("supporting_evidence", "No direct evidence")
                }
        except Exception as e:
            print(f"      ⚠️  LLM verification error: {e}")

        return {
            "type": "QUAL_LLM",
            "status": "UNVERIFIABLE",
            "metric": metric,
            "details": "LLM verification failed",
            "confidence": "LOW",
            "delta": "N/A",
            "quote": claim.get('quote'),
            "source": "Verification failed"
        }

    def run(self):
        print(f"🕵️  Kip Agent: Verifying {self.ticker} Across Quarters")
        transcripts, financials = self.load_data()
        full_report = []

        # Track statistics
        stats = {
            "QUANT_SEC": {"total": 0, "verified": 0},
            "QUANT_LLM": {"total": 0, "verified": 0},
            "QUAL_LLM": {"total": 0, "supported": 0}
        }

        for t in transcripts:
            q_label = f"{t['quarter']} {t['year']}"
            print(f"\n" + "="*60)
            print(f"📄 Analyzing Transcript: {q_label}")

            fin_record = self.find_matching_financials(t['quarter'], t['year'], financials)

            if not fin_record:
                print(f"   ⚠️  Skipping: No financial record found for {q_label}")
                continue

            print(f"   📅 Verified against Fiscal Period: {fin_record.get('period')} {fin_record.get('year')} (Ended {fin_record.get('date')})")

            claims = self.extract_and_route(t.get('content', ''), q_label)
            print(f"   📊 Extracted {len(claims)} claims")

            for c in claims:
                res = self.verify_claim(c, fin_record, t.get('content', ''))

                if res:
                    res['period'] = q_label
                    full_report.append(res)

                    # Update statistics
                    vtype = res['type']
                    if vtype in stats:
                        stats[vtype]["total"] += 1
                        if vtype == "QUANT_SEC" and res['status'] == "VERIFIED":
                            stats[vtype]["verified"] += 1
                        elif vtype == "QUANT_LLM" and res['status'] in ["VERIFIED_TRANSCRIPT", "PLAUSIBLE"]:
                            stats[vtype]["verified"] += 1
                        elif vtype == "QUAL_LLM" and res['status'] == "SUPPORTED":
                            stats[vtype]["supported"] += 1

                    # Display icon based on type and status
                    if vtype == "QUANT_SEC":
                        icon = "✅" if res['status'] == "VERIFIED" else "🚨"
                    elif vtype == "QUANT_LLM":
                        icon = "🔗" if res['status'] in ["VERIFIED_TRANSCRIPT", "PLAUSIBLE"] else "❓"
                    else:  # QUAL_LLM
                        icon = "💬" if res['status'] == "SUPPORTED" else "🗣️"

                    metric_display = str(res.get('metric', 'Unknown')).upper()
                    print(f"   {icon} [{vtype}] {metric_display}")
                    print(f"      Status: {res['status']}")
                    print(f"      Details: {res['details']}")
                    if res.get('source'):
                        print(f"      Source: {res['source'][:80]}...")

        # Print summary
        print(f"\n" + "="*60)
        print("📈 VERIFICATION SUMMARY")
        print(f"   QUANT_SEC (SEC Filings): {stats['QUANT_SEC']['verified']}/{stats['QUANT_SEC']['total']} verified")
        print(f"   QUANT_LLM (LLM Verified): {stats['QUANT_LLM']['verified']}/{stats['QUANT_LLM']['total']} verified/plausible")
        print(f"   QUAL_LLM (Qualitative): {stats['QUAL_LLM']['supported']}/{stats['QUAL_LLM']['total']} supported")

        with open("report.json", "w") as f:
            json.dump(full_report, f, indent=2)
        print(f"\n📄 Saved consolidated report to 'report.json'")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ticker", required=True)
    args = parser.parse_args()
    KipAgent(args.ticker).run()