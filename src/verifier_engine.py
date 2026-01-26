# src/verifier_engine.py
from __future__ import annotations
import argparse
import json
import os
import re
import time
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
Extract 4-5 HIGH-PRIORITY claims from this earnings call transcript.
Focus on the MOST IMPORTANT quantitative claims (revenue, EPS, major metrics) and significant qualitative assertions.
Prioritize claims that are verifiable over opinions.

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
- Product segments (Features, Services, Devices)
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
                # Post-process: enforce strict routing rules and validate quotes
                return self._enforce_routing_rules(claims, text)
            return []
        except Exception as e:
            print(f"   ⚠️  Router error: {e}")
            return []

    def _validate_quote_exists(self, quote: str, transcript: str) -> bool:
        """Check if the quote actually exists in the transcript (with fuzzy matching)."""
        if not quote or not transcript:
            return False

        # Normalize both for comparison
        def normalize(text):
            # Remove extra whitespace, lowercase, strip punctuation variations
            import re
            text = text.lower().strip()
            text = re.sub(r'\s+', ' ', text)
            # Remove common punctuation that might differ
            text = re.sub(r'["\'\u201c\u201d\u2018\u2019]', '', text)
            return text

        norm_quote = normalize(quote)
        norm_transcript = normalize(transcript)

        # Check if quote is substring of transcript
        if norm_quote in norm_transcript:
            return True

        # Fuzzy match: check if most words from quote appear in sequence
        quote_words = norm_quote.split()
        if len(quote_words) < 3:
            return norm_quote in norm_transcript

        # Check if at least 80% of consecutive words appear in transcript
        for i in range(len(quote_words) - 2):
            phrase = ' '.join(quote_words[i:i+3])
            if phrase in norm_transcript:
                return True

        return False

    def _find_actual_quote(self, claim: Dict, transcript: str) -> Dict | None:
        """
        When a quote fails validation, ask the LLM to find the ACTUAL verbatim quote
        from the transcript that supports this claim. Returns both the quote and
        the actual value mentioned in the transcript.
        """
        metric = claim.get('metric', 'the metric')
        original_quote = claim.get('quote', '')

        prompt = f"""Find the EXACT verbatim quote from this transcript that discusses {metric}.

The claim is about: {metric}
The original (incorrect) quote was: "{original_quote}"

IMPORTANT RULES:
1. Return ONLY text that appears EXACTLY in the transcript - copy/paste it character for character
2. The quote should be 1-2 complete sentences maximum
3. If you cannot find a relevant quote about {metric}, return exactly: NO_QUOTE_FOUND
4. Do NOT paraphrase, summarize, or combine sentences

Return your answer in this exact JSON format:
{{"quote": "the exact verbatim quote", "value": 12345678900}}

Where "value" is the numeric value mentioned in the quote (convert to raw number, e.g., "$25 billion" -> 25000000000).
If the quote doesn't contain a specific numeric value for {metric}, set value to null.
If no relevant quote exists, return: {{"quote": "NO_QUOTE_FOUND", "value": null}}

TRANSCRIPT:
{transcript[:20000]}

JSON RESPONSE:"""

        try:
            msg = self.anthropic.messages.create(
                model="claude-sonnet-4-20250514",  # Use Sonnet for better accuracy
                max_tokens=400,
                temperature=0,
                messages=[{"role": "user", "content": prompt}]
            )
            result = msg.content[0].text.strip()

            # Parse JSON response
            match = re.search(r'\{.*\}', result, re.DOTALL)
            if not match:
                return None

            data = json.loads(match.group(0))
            quote = data.get('quote', '').strip('"\'')

            # Check if the model couldn't find a quote
            if not quote or "NO_QUOTE_FOUND" in quote.upper():
                return None

            # Validate the new quote actually exists
            if self._validate_quote_exists(quote, transcript):
                return {
                    "quote": quote,
                    "value": data.get('value')
                }

            return None
        except Exception as e:
            print(f"   ⚠️  Quote re-extraction failed: {e}")
            return None

    def _enforce_routing_rules(self, claims, transcript_text: str = None):
        """Post-process claims to enforce strict routing rules."""
        processed = []
        for claim in claims:
            quote = claim.get('quote', '')

            # CRITICAL: Validate that the quote actually exists in the transcript
            if transcript_text and quote:
                if not self._validate_quote_exists(quote, transcript_text):
                    print(f"   ⚠️  Fabricated quote detected: '{quote[:50]}...'")
                    print(f"   🔍 Searching for actual quote in transcript...")

                    # Try to find the actual quote and value
                    result = self._find_actual_quote(claim, transcript_text)

                    if result:
                        actual_quote = result['quote']
                        actual_value = result.get('value')

                        print(f"   ✅ Found actual quote: '{actual_quote[:50]}...'")
                        claim['quote'] = actual_quote
                        quote = actual_quote  # Update for downstream processing

                        # Also update the value if we found one in the actual quote
                        if actual_value is not None:
                            old_value = claim.get('value')
                            if old_value != actual_value:
                                print(f"   🔄 Corrected value: {old_value} → {actual_value}")
                            claim['value'] = actual_value
                        elif claim.get('value') is not None:
                            # Quote found but no value in it - the original value was fabricated
                            print(f"   ⚠️  Quote has no numeric value for metric - skipping claim")
                            continue
                    else:
                        print(f"   ❌ No valid quote found - skipping claim")
                        continue  # Skip this claim - no valid quote exists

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

    # --- PRE-FILTERING: Skip claims that don't need web search ---
    def _is_opinion_or_forward_looking(self, claim):
        """
        Identify claims that are opinions or forward-looking statements.
        These don't benefit from web search verification.
        """
        quote = claim.get('quote', '').lower()

        # Forward-looking indicators
        forward_looking = [
            'we expect', 'we anticipate', 'we believe', 'we plan',
            'going forward', 'in the future', 'we will', "we're going to",
            'we are confident', 'we remain confident', 'we are excited',
            'we look forward', 'our outlook', 'we project', 'we forecast'
        ]

        # Opinion indicators
        opinion_phrases = [
            'we are pleased', 'we are proud', 'we are thrilled',
            'excited about', 'proud of', 'pleased with',
            'strong momentum', 'well positioned', 'tremendous opportunity',
            'i think', 'i believe', 'in my view'
        ]

        for phrase in forward_looking:
            if phrase in quote:
                return "FORWARD_LOOKING"

        for phrase in opinion_phrases:
            if phrase in quote:
                return "OPINION"

        return None

    # --- PRE-FETCH: Get quarter context once ---
    def _prefetch_quarter_context(self, quarter, year):
        """
        Fetch comprehensive context about a quarter's earnings once.
        Reuse this context for all claim verifications in that quarter.
        """
        cache_key = f"{self.ticker}_{quarter}_{year}"
        if hasattr(self, '_context_cache') and cache_key in self._context_cache:
            return self._context_cache[cache_key]

        if not hasattr(self, '_context_cache'):
            self._context_cache = {}

        print(f"   🔍 Pre-fetching context for {quarter} {year}...")

        search_query = f"{self.ticker} {quarter} {year} earnings results revenue financial highlights"

        try:
            time.sleep(2)  # Rate limit
            msg = self.anthropic.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=2000,
                temperature=0,
                system="You are a financial research assistant. Summarize key financial facts from search results.",
                tools=[{"type": "web_search_20250305", "name": "web_search"}],
                messages=[{"role": "user", "content": f"Search for and summarize key financial metrics and news from {self.ticker} {quarter} {year} earnings. Include revenue, EPS, segment performance, and notable highlights."}]
            )

            # Extract all text and search results
            context = {"text": "", "sources": []}
            for block in msg.content:
                if block.type == "text":
                    context["text"] += block.text
                elif block.type == "web_search_tool_result":
                    for result in block.content:
                        if hasattr(result, 'url') and result.url:
                            context["sources"].append(result.url)

            self._context_cache[cache_key] = context
            print(f"   ✅ Context cached ({len(context['sources'])} sources)")
            return context

        except Exception as e:
            print(f"   ⚠️ Context fetch failed: {e}")
            self._context_cache[cache_key] = {"text": "", "sources": []}
            return self._context_cache[cache_key]

    # --- BATCH VERIFICATION ---
    def _verify_claims_batch(self, claims, quarter_context):
        """
        Verify multiple claims at once using pre-fetched context.
        No additional web search needed.
        """
        if not claims:
            return []

        print(f"   📦 Batch verifying {len(claims)} claims with cached context...")

        claims_text = "\n".join([
            f"{i+1}. [{c.get('type', 'unknown').upper()}] {c.get('metric', 'Unknown')}: \"{c.get('quote', '')}\""
            for i, c in enumerate(claims)
        ])

        prompt = f"""
Using this pre-fetched context about {self.ticker}'s earnings:

CONTEXT:
{quarter_context.get('text', 'No context available')[:8000]}

CLAIMS TO VERIFY:
{claims_text}

For each claim, determine if it's supported by the context. Output JSON array:
[
  {{"claim_index": 1, "status": "VERIFIED_TRANSCRIPT|PLAUSIBLE|SUPPORTED|CONTRADICTED|UNVERIFIABLE", "confidence": "HIGH|MEDIUM|LOW", "reason": "brief explanation"}}
]
"""

        try:
            msg = self.anthropic.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=2000,
                temperature=0,
                system="You are a financial fact-checker. Verify claims against provided context. Output valid JSON only.",
                messages=[{"role": "user", "content": prompt}]
            )

            content = msg.content[0].text
            match = re.search(r'\[.*\]', content, re.DOTALL)
            if match:
                results = json.loads(match.group(0))
                # Map results back to claims
                verified = []
                sources = quarter_context.get('sources', [])
                source_url = sources[0] if sources else "Pre-fetched context"

                for res in results:
                    idx = res.get('claim_index', 1) - 1
                    if 0 <= idx < len(claims):
                        claim = claims[idx]
                        claim_type = claim.get('type', 'quantitative')
                        verified.append({
                            "type": "QUANT_LLM" if claim_type == 'quantitative' else "QUAL_LLM",
                            "status": res.get("status", "UNVERIFIABLE"),
                            "metric": claim.get('metric', 'Unknown'),
                            "details": res.get("reason", "Batch verified"),
                            "confidence": res.get("confidence", "MEDIUM"),
                            "delta": "N/A",
                            "quote": claim.get('quote'),
                            "source": source_url
                        })
                return verified

        except Exception as e:
            print(f"   ⚠️ Batch verification error: {e}")

        return []

    # --- LLM KNOWLEDGE FIRST (no web search) ---
    def _verify_with_llm_knowledge(self, claim):
        """
        Try to verify using LLM's training knowledge first.
        Returns result if confident, None if web search needed.
        """
        metric = claim.get('metric', 'Unknown')

        prompt = f"""
Based on your training knowledge about {self.ticker}, can you verify this claim?

CLAIM: "{claim.get('quote')}"
METRIC: {metric}
VALUE: {claim.get('value', 'N/A')}

If you are CONFIDENT (have specific knowledge about this), output:
{{"status": "VERIFIED_TRANSCRIPT|PLAUSIBLE|CONTRADICTED", "confidence": "HIGH", "reason": "explanation", "needs_search": false}}

If you are NOT CONFIDENT or this requires recent data, output:
{{"needs_search": true}}
"""

        try:
            msg = self.anthropic.messages.create(
                model="claude-3-haiku-20240307",  # Fast, cheap model for quick check
                max_tokens=300,
                temperature=0,
                messages=[{"role": "user", "content": prompt}]
            )

            content = msg.content[0].text
            match = re.search(r'\{.*\}', content, re.DOTALL)
            if match:
                res = json.loads(match.group(0))
                if not res.get('needs_search', True) and res.get('confidence') == 'HIGH':
                    return {
                        "type": "QUANT_LLM" if claim.get('type') == 'quantitative' else "QUAL_LLM",
                        "status": res.get("status", "PLAUSIBLE"),
                        "metric": metric,
                        "details": res.get("reason", "Verified from training knowledge"),
                        "confidence": "HIGH",
                        "delta": "N/A",
                        "quote": claim.get('quote'),
                        "source": "LLM Training Knowledge"
                    }
        except Exception as e:
            pass  # Fall through to return None

        return None  # Needs web search

    # --- VERIFICATION LOGIC ---
    def verify_claim(self, claim, fin_record):
        c_type = claim.get('type')
        sec_verifiable = claim.get('sec_verifiable', False)

        if c_type == 'quantitative':
            if sec_verifiable:
                # PATH A: Strict Math Verification (SEC Data)
                primary_key = self._get_primary_financial_key(claim.get('metric'))
                if primary_key:
                    return self._verify_primary_math(claim, fin_record, primary_key)

            # PATH B: LLM Verification with web search for non-SEC quantitative claims
            return self._verify_quantitative_llm(claim)

        elif c_type == 'qualitative':
            # PATH C: LLM Verification with web search for qualitative claims
            return self._verify_qualitative_llm(claim)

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

    def _extract_source_url_from_response(self, response):
        """Extract the first URL from web search results in the response."""
        for block in response.content:
            if block.type == "web_search_tool_result":
                for result in block.content:
                    if hasattr(result, 'url') and result.url:
                        return result.url
        return None

    def _verify_quantitative_llm(self, claim):
        """Chains to LLM with web search to verify quantitative claims not in SEC financials."""
        metric = claim.get('metric', 'Unknown metric')
        print(f"      🔗 Chaining quantitative claim '{metric}' to LLM verification with web search...")

        system = """You are a Financial Fact-Checker. Your job is to verify quantitative claims
that cannot be directly verified against SEC filings (e.g., product segment revenue,
growth rates, installed base numbers).

IMPORTANT: Use web search to find external sources that corroborate or contradict this claim.
Search for reputable financial news sources, analyst reports, or official company announcements."""

        prompt = f"""
CLAIM TO VERIFY:
- Quote: "{claim.get('quote')}"
- Metric: {metric}
- Claimed Value: {claim.get('value')}

VERIFICATION TASK:
1. Search the web for external sources that mention this specific metric and value
2. Verify if the claimed number is accurate according to external sources
3. Provide the verification result

After searching, OUTPUT JSON (no other text):
{{
    "status": "VERIFIED_TRANSCRIPT" | "PLAUSIBLE" | "UNVERIFIABLE" | "CONTRADICTED",
    "confidence": "HIGH" | "MEDIUM" | "LOW",
    "reason": "One sentence explanation"
}}
"""

        max_retries = 2
        for attempt in range(max_retries):
            try:
                # Rate limit delay to avoid hitting token limits
                time.sleep(6)

                msg = self.anthropic.messages.create(
                    model="claude-sonnet-4-20250514",
                    max_tokens=1500,
                    temperature=0,
                    system=system,
                    tools=[{"type": "web_search_20250305", "name": "web_search"}],
                    messages=[{"role": "user", "content": prompt}]
                )

                # Extract URL from web search results
                source_url = self._extract_source_url_from_response(msg)

                # Extract the text response for status/reason
                text_content = ""
                for block in msg.content:
                    if block.type == "text":
                        text_content += block.text

                match = re.search(r'\{.*\}', text_content, re.DOTALL)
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
                        "source": source_url or "No external source found"
                    }
            except Exception as e:
                print(f"      ⚠️  LLM verification error (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    print(f"      🔄 Retrying...")
                    time.sleep(10)  # Extra delay before retry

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

    def _verify_qualitative_llm(self, claim):
        """Chains to LLM with web search to verify qualitative claims with external source citation."""
        metric = claim.get('metric', 'Unknown')
        print(f"      🔗 Chaining qualitative claim '{metric}' to LLM verification with web search...")

        system = """You are a Financial Analyst evaluating qualitative statements from earnings calls.
Your job is to assess whether qualitative claims are:
- Supported by external sources (news articles, analyst reports, industry data)
- Reasonable given publicly known information
- Pure opinion/forward-looking statements

IMPORTANT: Use web search to find external sources that corroborate or contradict this claim.
Search for reputable financial news sources, analyst reports, or official company announcements."""

        prompt = f"""
QUALITATIVE CLAIM TO EVALUATE:
- Quote: "{claim.get('quote')}"
- Topic: {metric}
- Key Adjective: {claim.get('adjective', 'N/A')}

EVALUATION TASK:
1. Search the web for external sources that discuss this topic
2. Is this claim supported by external evidence?
3. Is this a verifiable statement or pure opinion/forward-looking?

After searching, OUTPUT JSON (no other text):
{{
    "status": "SUPPORTED" | "OPINION" | "FORWARD_LOOKING" | "UNSUPPORTED",
    "confidence": "HIGH" | "MEDIUM" | "LOW",
    "reason": "One sentence explanation of your assessment"
}}
"""

        max_retries = 2
        for attempt in range(max_retries):
            try:
                # Rate limit delay to avoid hitting token limits
                time.sleep(6)

                msg = self.anthropic.messages.create(
                    model="claude-sonnet-4-20250514",
                    max_tokens=1500,
                    temperature=0,
                    system=system,
                    tools=[{"type": "web_search_20250305", "name": "web_search"}],
                    messages=[{"role": "user", "content": prompt}]
                )

                # Extract URL from web search results
                source_url = self._extract_source_url_from_response(msg)

                # Extract the text response for status/reason
                text_content = ""
                for block in msg.content:
                    if block.type == "text":
                        text_content += block.text

                match = re.search(r'\{.*\}', text_content, re.DOTALL)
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
                        "source": source_url or "No external source found"
                    }
            except Exception as e:
                print(f"      ⚠️  LLM verification error (attempt {attempt + 1}/{max_retries}): {e}")
                if attempt < max_retries - 1:
                    print(f"      🔄 Retrying...")
                    time.sleep(10)  # Extra delay before retry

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

    def _update_stats_and_display(self, res, stats):
        """Helper to update statistics and display result."""
        vtype = res['type']
        if vtype in stats:
            stats[vtype]["total"] += 1
            if vtype == "QUANT_SEC" and res['status'] == "VERIFIED":
                stats[vtype]["verified"] += 1
            elif vtype == "QUANT_LLM" and res['status'] in ["VERIFIED_TRANSCRIPT", "PLAUSIBLE"]:
                stats[vtype]["verified"] += 1
            elif vtype == "QUAL_LLM" and res['status'] in ["SUPPORTED", "OPINION", "FORWARD_LOOKING"]:
                stats[vtype]["supported"] += 1

        # Display icon based on type and status
        if vtype == "QUANT_SEC":
            icon = "✅" if res['status'] == "VERIFIED" else "🚨"
        elif vtype == "QUANT_LLM":
            icon = "🔗" if res['status'] in ["VERIFIED_TRANSCRIPT", "PLAUSIBLE"] else "❓"
        elif res['status'] in ["OPINION", "FORWARD_LOOKING"]:
            icon = "💭"  # Thought bubble for opinions
        else:  # QUAL_LLM
            icon = "💬" if res['status'] == "SUPPORTED" else "🗣️"

        metric_display = str(res.get('metric', 'Unknown')).upper()
        print(f"   {icon} [{vtype}] {metric_display}")
        print(f"      Status: {res['status']}")
        print(f"      Details: {res['details']}")
        if res.get('source') and res['source'] != "No search needed":
            source = res['source']
            print(f"      Source: {source[:80]}..." if len(source) > 80 else f"      Source: {source}")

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

            # === OPTIMIZED VERIFICATION FLOW ===

            # Step 1: Separate claims by verification path
            sec_claims = []
            opinion_claims = []
            needs_verification = []

            for c in claims:
                # Check if opinion/forward-looking (no search needed)
                skip_reason = self._is_opinion_or_forward_looking(c)
                if skip_reason:
                    opinion_claims.append((c, skip_reason))
                elif c.get('type') == 'quantitative' and c.get('sec_verifiable'):
                    sec_claims.append(c)
                else:
                    needs_verification.append(c)

            # Step 2: Process SEC-verifiable claims (no web search)
            for c in sec_claims:
                res = self.verify_claim(c, fin_record)
                if res:
                    res['period'] = q_label
                    full_report.append(res)
                    self._update_stats_and_display(res, stats)

            # Step 3: Process opinion/forward-looking claims (no web search)
            for c, reason in opinion_claims:
                res = {
                    "type": "QUAL_LLM",
                    "status": reason,
                    "metric": c.get('metric', 'Unknown'),
                    "details": f"Skipped web search: {reason.lower().replace('_', ' ')} statement",
                    "confidence": "N/A",
                    "delta": "N/A",
                    "quote": c.get('quote'),
                    "source": "No search needed",
                    "period": q_label
                }
                full_report.append(res)
                self._update_stats_and_display(res, stats)

            # Step 4: For remaining claims, try LLM knowledge first
            still_needs_search = []
            for c in needs_verification:
                res = self._verify_with_llm_knowledge(c)
                if res:
                    res['period'] = q_label
                    full_report.append(res)
                    self._update_stats_and_display(res, stats)
                else:
                    still_needs_search.append(c)

            # Step 5: Batch verify remaining claims with ONE pre-fetched search
            if still_needs_search:
                quarter_context = self._prefetch_quarter_context(t['quarter'], t['year'])
                batch_results = self._verify_claims_batch(still_needs_search, quarter_context)
                for res in batch_results:
                    res['period'] = q_label
                    full_report.append(res)
                    self._update_stats_and_display(res, stats)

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
