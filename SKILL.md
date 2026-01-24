---
name: kip-verifier
description: Extracts and verifies financial claims from earnings transcripts against SEC-grade data.
---

# Kip Financial Verifier
Use this skill to fact-check executive claims. 

## Capabilities
1. **Extract Claims**: Identify quantitative statements in transcripts (e.g., "Revenue grew 10%").
2. **Verify**: Compare claims against structured financial statements.
3. **Analyze**: Flag discrepancies or "misleading" framing.

## Usage
When the user asks to "Verify [Ticker]", you should:
1. Run `python verifier_engine.py --ticker [TICKER]`
2. Read the resulting `report.json`.
3. Present the findings to the user, highlighting the "Misleading" flags.