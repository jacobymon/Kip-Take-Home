"""
Test agent routing and verification quality.

Two tests:
1. SEC Routing - Verify claims with SEC metrics route to QUANT_SEC
2. LLM Support - Evaluate LLM-verified claims (QUAL_LLM, QUANT_LLM) and their sources
"""

import json
import re
from pathlib import Path

# SEC-verifiable metrics (must match verifier_engine.py)
SEC_FINANCIAL_KEYS = {
    "revenue", "total revenue", "net sales",
    "eps", "earnings per share", "diluted eps",
    "net income", "net profit",
    "operating income",
    "gross profit"
}


def load_report(path: str = "report.json") -> list:
    """Load report.json from project root."""
    report_path = Path(__file__).parent.parent / path
    with open(report_path, 'r') as f:
        return json.load(f)


def contains_digits(text: str) -> bool:
    """Check if text contains numeric digits."""
    return bool(re.search(r'\d', text))


def is_sec_metric(metric: str) -> bool:
    """Check if metric name matches SEC-verifiable keys."""
    if not metric:
        return False
    return metric.lower().strip() in SEC_FINANCIAL_KEYS


# =============================================================================
# TEST 1: SEC Quantitative Routing
# =============================================================================

def test_sec_routing():
    """
    Test that claims with SEC-verifiable metrics AND numeric values
    were routed to QUANT_SEC.

    A claim SHOULD be QUANT_SEC if:
    - metric is in SEC_FINANCIAL_KEYS (revenue, eps, net income, etc.)
    - quote contains numeric digits
    - actual type is QUANT_SEC
    """
    report = load_report()

    results = {
        "correct": [],      # SEC metric → QUANT_SEC
        "missed": [],       # SEC metric → something else (potential bug)
        "non_sec": []       # Non-SEC metric (not tested)
    }

    for i, entry in enumerate(report):
        quote = entry.get("quote", "")
        metric = entry.get("metric", "")
        actual_type = entry.get("type", "")

        # Only test entries with SEC-verifiable metrics AND numbers
        if is_sec_metric(metric) and contains_digits(quote):
            if actual_type == "QUANT_SEC":
                results["correct"].append({
                    "index": i,
                    "metric": metric,
                    "quote": quote[:60] + "..." if len(quote) > 60 else quote
                })
            else:
                results["missed"].append({
                    "index": i,
                    "metric": metric,
                    "actual_type": actual_type,
                    "status": entry.get("status", ""),
                    "quote": quote[:60] + "..." if len(quote) > 60 else quote
                })
        else:
            results["non_sec"].append({
                "index": i,
                "metric": metric,
                "type": actual_type
            })

    return results


# =============================================================================
# TEST 2: LLM Claim Support Evaluation (by status)
# =============================================================================

# LLM claim types (not SEC-verified)
LLM_TYPES = {"QUAL_LLM", "QUANT_LLM"}

# Statuses that indicate the claim was successfully verified/supported
SUPPORTED_STATUSES = {
    "VERIFIED_TRANSCRIPT",   # LLM verified against source
    "SUPPORTED",             # Qualitative claim supported
    "PLAUSIBLE",             # Likely correct based on evidence
}

# Statuses that indicate the claim could not be verified
UNSUPPORTED_STATUSES = {
    "UNVERIFIABLE",          # No evidence found
    "CONTRADICTED",          # Evidence contradicts claim
    "UNSUPPORTED",           # No support found
}

# Statuses for claims intentionally skipped
SKIPPED_STATUSES = {
    "OPINION",               # Opinion statement
    "FORWARD_LOOKING",       # Forward-looking statement
}


def test_claim_support():
    """
    Evaluate LLM claim support based on verification STATUS.

    Only tests claims verified by LLM APIs (QUAL_LLM, QUANT_LLM).
    Excludes SEC-verified claims (QUANT_SEC).

    Categories:
    - supported: Status indicates claim was verified (VERIFIED_TRANSCRIPT, SUPPORTED, etc.)
    - unsupported: Status indicates claim could not be verified (UNVERIFIABLE, etc.)
    - skipped: Opinion or forward-looking statements (intentionally not verified)
    """
    report = load_report()

    results = {
        "supported": [],
        "unsupported": [],
        "skipped": [],
        "unknown": []
    }

    for i, entry in enumerate(report):
        claim_type = entry.get("type", "")

        # Only test LLM-verified claims
        if claim_type not in LLM_TYPES:
            continue

        status = entry.get("status", "")
        source = entry.get("source", "")

        record = {
            "index": i,
            "metric": entry.get("metric", ""),
            "type": claim_type,
            "status": status,
            "source": source,
            "details": entry.get("details", "")[:60] + "..." if len(entry.get("details", "")) > 60 else entry.get("details", ""),
            "quote": entry.get("quote", "")[:50] + "..."
        }

        if status in SUPPORTED_STATUSES:
            results["supported"].append(record)
        elif status in UNSUPPORTED_STATUSES:
            results["unsupported"].append(record)
        elif status in SKIPPED_STATUSES:
            results["skipped"].append(record)
        else:
            results["unknown"].append(record)

    return results


# =============================================================================
# Output Formatting
# =============================================================================

def print_sec_results(results: dict):
    """Print SEC routing test results."""
    total_sec = len(results["correct"]) + len(results["missed"])

    print("\n" + "="*60)
    print("TEST 1: SEC QUANTITATIVE ROUTING")
    print("="*60)
    print(f"\nClaims with SEC metrics: {total_sec}")
    print(f"  Correctly routed to QUANT_SEC: {len(results['correct'])}")
    print(f"  Missed (routed elsewhere):     {len(results['missed'])}")

    if results["correct"]:
        print(f"\n✓ CORRECT ({len(results['correct'])}):")
        for r in results["correct"]:
            print(f"    [{r['index']}] {r['metric']}: \"{r['quote']}\"")

    if results["missed"]:
        print(f"\n✗ MISSED ({len(results['missed'])}):")
        for r in results["missed"]:
            print(f"    [{r['index']}] {r['metric']} → {r['actual_type']} ({r['status']})")
            print(f"        \"{r['quote']}\"")

    accuracy = len(results["correct"]) / total_sec * 100 if total_sec > 0 else 0
    print(f"\nSEC Routing Accuracy: {accuracy:.1f}%")


def print_support_results(results: dict):
    """Print LLM claim support evaluation results."""
    total = sum(len(v) for v in results.values())
    verifiable = len(results["supported"]) + len(results["unsupported"])

    print("\n" + "="*60)
    print("TEST 2: LLM CLAIM SUPPORT EVALUATION (by status)")
    print("="*60)
    print(f"\nTotal LLM claims: {total}")
    print(f"  Supported:            {len(results['supported'])}")
    print(f"  Unsupported:          {len(results['unsupported'])}")
    print(f"  Skipped (opinion/FL): {len(results['skipped'])}")
    if results["unknown"]:
        print(f"  Unknown status:       {len(results['unknown'])}")

    if results["supported"]:
        print(f"\n✓ SUPPORTED ({len(results['supported'])}):")
        for r in results["supported"]:
            print(f"    [{r['index']}] {r['type']} | {r['status']} | {r['metric']}")
            if r.get("source") and r["source"] not in ("No search needed", "N/A", ""):
                print(f"        Source: {r['source']}")

    if results["unsupported"]:
        print(f"\n✗ UNSUPPORTED ({len(results['unsupported'])}):")
        for r in results["unsupported"]:
            print(f"    [{r['index']}] {r['type']} | {r['status']} | {r['metric']}")
            print(f"        Details: {r['details']}")
            if r.get("source") and r["source"] not in ("No search needed", "N/A", ""):
                print(f"        Source: {r['source']}")

    if results["skipped"]:
        print(f"\n⏭ SKIPPED ({len(results['skipped'])}):")
        for r in results["skipped"]:
            print(f"    [{r['index']}] {r['status']} | {r['metric']}")

    # Support rate among verifiable claims (excludes skipped)
    support_rate = len(results["supported"]) / verifiable * 100 if verifiable > 0 else 0
    print(f"\nSupport Rate (excluding skipped): {support_rate:.1f}% ({len(results['supported'])}/{verifiable})")


def run_tests():
    """Run all tests and print results."""
    sec_results = test_sec_routing()
    print_sec_results(sec_results)

    support_results = test_claim_support()
    print_support_results(support_results)

    # Return exit code based on SEC routing accuracy
    missed = len(sec_results["missed"])
    return 0 if missed == 0 else 1


if __name__ == "__main__":
    exit(run_tests())
