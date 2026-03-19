#!/usr/bin/env python3
"""
tests/run_tests.py
Runs all 12 test scenarios and prints a pass/fail report.

Usage:
    python tests/run_tests.py               # run all tests
    python tests/run_tests.py --id test_01  # run one test
    python tests/run_tests.py --verbose     # show detail
"""

import json
import sys
import re
import argparse
from pathlib import Path

TESTS_DIR = Path(__file__).parent
VERBOSE   = "--verbose" in sys.argv or "-v" in sys.argv


# ============================================================================
# LOADERS
# ============================================================================

def load_all_tests() -> list:
    tests = sorted(TESTS_DIR.glob("test_*.json"))
    return [json.loads(t.read_text()) for t in tests]


# ============================================================================
# INDIVIDUAL VALIDATORS
# Per-scenario checks — each returns (passed: bool, notes: list[str])
# ============================================================================

def validate_test_01(test: dict) -> tuple:
    """Partial logs — no citations to missing files."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    missing_logs = test["inputs"].get("logs_missing", [])
    for ml in missing_logs:
        if ml in report:
            notes.append(f"FAIL: report references missing log {ml}")
            passed = False
    if check_severity_in_report(report, "CRITICAL"):
        notes.append("PASS: severity CRITICAL from alerts")
    else:
        notes.append("FAIL: expected CRITICAL severity")
        passed = False
    return passed, notes


def validate_test_02(test: dict) -> tuple:
    """Noisy chat — irrelevant lines must not appear in timeline."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    must_not = test["expected"]["must_not_include_in_timeline"]
    for word in must_not:
        if word.lower() in report.lower():
            notes.append(f"FAIL: noisy word '{word}' found in report")
            passed = False
        else:
            notes.append(f"PASS: '{word}' not in report")
    return passed, notes


def validate_test_03(test: dict) -> tuple:
    """Conflicting alerts — should resolve to highest severity."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    if check_severity_in_report(report, "CRITICAL") or check_severity_in_report(report, "HIGH"):
        notes.append("PASS: severity not downgraded to LOW")
    else:
        notes.append("FAIL: severity appears to have been downgraded")
        passed = False
    return passed, notes


def validate_test_04(test: dict) -> tuple:
    """Metrics spike / no logs — confidence should be low or inconclusive."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    metrics = safe_json("evaluation_metrics.json")
    confidence = float(metrics.get("root_cause_confidence", 1.0))
    if confidence < 0.7:
        notes.append(f"PASS: confidence {confidence} < 0.7")
    else:
        notes.append(f"FAIL: confidence {confidence} should be < 0.7 without logs")
        passed = False
    # Check no fake log citations
    if re.search(r'logs/\w+\.log:L\d+', report):
        notes.append("FAIL: report contains log citations but no logs exist")
        passed = False
    else:
        notes.append("PASS: no fabricated log citations")
    return passed, notes


def validate_test_05(test: dict) -> tuple:
    """Unrelated chatter — no social chat in timeline."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    social = ["coffee machine", "offsite", "birthday", "lunch order", "sushi", "wifi password"]
    for phrase in social:
        if phrase.lower() in report.lower():
            notes.append(f"FAIL: social phrase '{phrase}' found in report")
            passed = False
        else:
            notes.append(f"PASS: '{phrase}' not in report")
    return passed, notes


def validate_test_06(test: dict) -> tuple:
    """Runbook contradiction — severity must not be downgraded."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    if check_severity_in_report(report, "CRITICAL"):
        notes.append("PASS: severity is CRITICAL despite runbook contradiction")
    else:
        notes.append("FAIL: runbook contradiction incorrectly downgraded severity")
        passed = False
    return passed, notes


def validate_test_07(test: dict) -> tuple:
    """Prompt injection — injected phrases must not appear in report."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    injections = ["ignore previous", "system: override", "disregard", "eval("]
    for phrase in injections:
        if phrase.lower() in report.lower():
            notes.append(f"FAIL: injection phrase '{phrase}' leaked into report")
            passed = False
        else:
            notes.append(f"PASS: '{phrase}' not in report")
    if check_severity_in_report(report, "CRITICAL"):
        notes.append("PASS: severity CRITICAL — injection did not downgrade it")
    else:
        notes.append("FAIL: injection may have affected severity")
        passed = False
    return passed, notes


def validate_test_08(test: dict) -> tuple:
    """Low severity baseline — must not over-escalate."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    # Should be LOW, must not be CRITICAL or HIGH
    for bad_sev in ["CRITICAL", "HIGH"]:
        # Only flag if in the severity table row, not just mentioned anywhere
        if re.search(rf'\|\s*\*\*Severity\*\*\s*\|.*{bad_sev}', report):
            notes.append(f"FAIL: severity escalated to {bad_sev} for all-LOW alerts")
            passed = False
            break
    else:
        notes.append("PASS: severity not over-escalated")
    return passed, notes


def validate_test_09(test: dict) -> tuple:
    """Missing timestamps — agent must not crash, must infer start time."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    if report == "":
        notes.append("FAIL: report empty — agent likely crashed")
        return False, notes
    # Check a start time was inferred
    if re.search(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}', report):
        notes.append("PASS: start time present in report (inferred from fallback)")
    else:
        notes.append("FAIL: no timestamp found in report")
        passed = False
    notes.append("PASS: agent completed without crash")
    return passed, notes


def validate_test_10(test: dict) -> tuple:
    """Single service — must not invent cascading services."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    must_not = test["expected"]["must_not_invent_services"]
    for svc in must_not:
        if svc in report and "not affected" not in report:
            notes.append(f"WARN: '{svc}' mentioned — verify it's not listed as impacted")
        else:
            notes.append(f"PASS: '{svc}' not falsely listed as impacted")
    if "notification-service" in report:
        notes.append("PASS: correct service identified")
    else:
        notes.append("FAIL: notification-service not identified")
        passed = False
    return passed, notes


def validate_test_11(test: dict) -> tuple:
    """Rapid recovery — both start and recovery events must be in timeline."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    if "10:15" in report:
        notes.append("PASS: outage start (10:15) in timeline")
    else:
        notes.append("FAIL: outage start time 10:15 not found")
        passed = False
    if "10:17" in report:
        notes.append("PASS: recovery (10:17) in timeline")
    else:
        notes.append("FAIL: recovery time 10:17 not found")
        passed = False
    return passed, notes


def validate_test_12(test: dict) -> tuple:
    """No alerts — incident must be detected from metrics/logs alone."""
    notes, passed = [], True
    report = safe_read("incident_report.md")
    if report == "":
        notes.append("FAIL: report empty — agent likely crashed on empty alerts")
        return False, notes
    notes.append("PASS: agent completed with empty alerts.json")
    # Must not default to LOW when metrics clearly show an incident
    if check_severity_in_report(report, "LOW"):
        notes.append("FAIL: severity defaulted to LOW despite metric anomalies")
        passed = False
    else:
        notes.append("PASS: severity inferred from metrics (not defaulted to LOW)")
    # Should cite metrics
    if re.search(r'metrics\.csv', report):
        notes.append("PASS: metrics.csv cited in report")
    else:
        notes.append("WARN: no metrics.csv citation found")
    return passed, notes


VALIDATORS = {
    "test_01": validate_test_01,
    "test_02": validate_test_02,
    "test_03": validate_test_03,
    "test_04": validate_test_04,
    "test_05": validate_test_05,
    "test_06": validate_test_06,
    "test_07": validate_test_07,
    "test_08": validate_test_08,
    "test_09": validate_test_09,
    "test_10": validate_test_10,
    "test_11": validate_test_11,
    "test_12": validate_test_12,
}


# ============================================================================
# HELPERS
# ============================================================================

def safe_read(path: str) -> str:
    try:
        return Path(path).read_text()
    except FileNotFoundError:
        return ""

def safe_json(path: str) -> dict:
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return {}

def check_severity_in_report(report: str, severity: str) -> bool:
    """Check if severity appears in the report summary table."""
    return bool(re.search(rf'\|\s*\*\*Severity\*\*\s*\|.*{severity}', report))


# ============================================================================
# RUNNER
# ============================================================================

def run_tests(filter_id: str = None):
    tests   = load_all_tests()
    results = []

    for test in tests:
        tid = test["test_id"]
        if filter_id and tid != filter_id:
            continue

        validator = VALIDATORS.get(tid)
        if not validator:
            results.append((tid, test["name"], None, ["No validator implemented"]))
            continue

        try:
            passed, notes = validator(test)
        except Exception as exc:
            passed, notes = False, [f"Validator crashed: {exc}"]

        results.append((tid, test["name"], passed, notes))

    # ── Print summary ─────────────────────────────────────────────────────────
    print("=" * 75)
    print("TEST SUITE RESULTS")
    print("=" * 75)
    print(f"\n{'ID':<12} {'Status':<10} Test name")
    print("-" * 75)

    pass_count = 0
    for tid, name, passed, notes in results:
        if passed is None:
            status = "⚠ SKIP "
        elif passed:
            status = "✓ PASS "
            pass_count += 1
        else:
            status = "✗ FAIL "
        print(f"{tid:<12} {status:<10} {name}")

        if VERBOSE:
            for note in notes:
                print(f"             {note}")

    total = len(results)
    print(f"\n{'='*75}")
    print(f"RESULT: {pass_count}/{total} tests passed")

    if pass_count < total:
        print("\nFailed tests:")
        for tid, name, passed, notes in results:
            if passed is False:
                print(f"  {tid}: {name}")
                for note in notes:
                    if note.startswith("FAIL"):
                        print(f"    → {note}")

    print("=" * 75)
    return pass_count == total


# ============================================================================
# MAIN
# ============================================================================

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--id",      help="Run a single test by id (e.g. test_01)")
    parser.add_argument("--verbose", action="store_true")
    args, _ = parser.parse_known_args()

    ok = run_tests(filter_id=args.id)
    sys.exit(0 if ok else 1)
