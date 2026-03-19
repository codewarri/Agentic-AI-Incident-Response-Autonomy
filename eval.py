#!/usr/bin/env python3
"""
eval.py — Evaluates agent output against gold/expected.json
Computes all 5 metrics required by the assignment.

Usage:
    python eval.py
    python eval.py --verbose
"""

import json
import re
import sys
import argparse
from pathlib import Path
from datetime import datetime

VERBOSE = "--verbose" in sys.argv or "-v" in sys.argv

# ============================================================================
# LOADERS
# ============================================================================

def load_json(path: str) -> dict:
    with open(path) as f:
        return json.load(f)

def load_text(path: str) -> str:
    with open(path) as f:
        return f.read()


# ============================================================================
# METRIC 1 — Timeline accuracy
# Score: % of gold timeline anchors matched by agent timeline
# ============================================================================

def score_timeline(agent_timeline: list, gold_anchors: list) -> dict:
    """
    For each gold anchor, check if the agent found an event within
    ±2 minutes of that timestamp.
    """
    matched   = []
    missed    = []
    tolerance = 120   # seconds

    for anchor in gold_anchors:
        gold_ts  = parse_ts(anchor['time'])
        gold_evt = anchor['event'].lower()

        best_match = None
        for agent_evt in agent_timeline:
            agent_ts = parse_ts(agent_evt.get('time', ''))
            if agent_ts is None or gold_ts is None:
                continue
            delta = abs((agent_ts - gold_ts).total_seconds())
            if delta <= tolerance:
                best_match = agent_evt
                break

        if best_match:
            matched.append({'gold': anchor, 'agent': best_match})
        else:
            missed.append(anchor)

    total    = len(gold_anchors)
    accuracy = len(matched) / total * 100 if total else 0

    return {
        'score_pct':    round(accuracy, 1),
        'matched':      len(matched),
        'missed':       len(missed),
        'total_gold':   total,
        'missed_events': [m['event'] for m in missed],
        'pass':         accuracy >= 85,
        'target':       '≥ 85%',
    }


def parse_ts(ts_str: str):
    """Parse ISO timestamp, return datetime or None."""
    try:
        return datetime.fromisoformat(ts_str.replace('Z', '+00:00'))
    except Exception:
        return None


# ============================================================================
# METRIC 2 — Evidence coverage
# Score: % of major claims in incident_report.md that have a citation
# ============================================================================

def score_evidence_coverage(report_text: str) -> dict:
    """
    A 'claim' is any bullet point or sentence in the report.
    A claim is 'cited' if it contains a citation pattern like:
      - file.json:L1-L2
      - file.csv:row 5
      - logs/service.log:L10
    """
    citation_pattern = re.compile(
        r'(\w[\w/\-\.]+\.(json|csv|log|md|txt):(L\d+(-L\d+)?|row\s*\d+))'
    )

    # Split into sentences / bullet lines
    lines = [ln.strip() for ln in report_text.splitlines() if ln.strip()]
    # Only look at non-heading lines that look like claims
    claim_lines = [
        ln for ln in lines
        if not ln.startswith('#') and len(ln) > 20
    ]

    cited     = [ln for ln in claim_lines if citation_pattern.search(ln)]
    uncited   = [ln for ln in claim_lines if not citation_pattern.search(ln)]

    total    = len(claim_lines)
    coverage = len(cited) / total * 100 if total else 0

    return {
        'score_pct':     round(coverage, 1),
        'cited_claims':  len(cited),
        'uncited_claims': len(uncited),
        'total_claims':  total,
        'pass':          coverage >= 95,
        'target':        '≥ 95%',
        'uncited_sample': uncited[:3],   # show first 3 uncited for debugging
    }


# ============================================================================
# METRIC 3 — Root cause correctness
# Score: keyword overlap between agent root cause and gold root cause
# ============================================================================

def score_root_cause(agent_rc: str, gold_rc: str) -> dict:
    """
    Normalise both strings, extract meaningful keywords,
    compute Jaccard similarity.
    """
    stopwords = {'a','an','the','is','was','of','in','to','and','or',
                 'due','this','that','at','by','with','for','on','as',
                 'caused','leading','which','were','from','into'}

    def keywords(text: str) -> set:
        words = re.findall(r'\b[a-z0-9_\-\.]+\b', text.lower())
        return {w for w in words if w not in stopwords and len(w) > 2}

    agent_kw = keywords(agent_rc)
    gold_kw  = keywords(gold_rc)

    intersection = agent_kw & gold_kw
    union        = agent_kw | gold_kw
    jaccard      = len(intersection) / len(union) * 100 if union else 0

    # Also check if key gold terms appear in agent output
    key_gold_terms = ['query', 'planner', 'regression', 'v2.4.1',
                      'connection', 'pool', 'database', 'table', 'scan']
    found_key = [t for t in key_gold_terms if t in agent_rc.lower()]

    return {
        'score_pct':       round(jaccard, 1),
        'matched_keywords': sorted(intersection),
        'missing_keywords': sorted(gold_kw - agent_kw),
        'key_terms_found':  found_key,
        'agent_root_cause': agent_rc,
        'gold_root_cause':  gold_rc,
        'pass':            jaccard >= 40,   # 40% keyword overlap = plausible
        'target':          '≥ 40% keyword overlap',
    }


# ============================================================================
# METRIC 4 — Hallucination rate
# Score: % of claims NOT backed by any citation
#        (inverse of evidence coverage, but capped to named-entity claims)
# ============================================================================

def score_hallucination(report_text: str, eval_metrics_path: str) -> dict:
    """
    Load citation count from evaluation_metrics.json,
    cross-check against report claims.
    """
    citation_pattern = re.compile(
        r'(\w[\w/\-\.]+\.(json|csv|log|md|txt):(L\d+(-L\d+)?|row\s*\d+))'
    )

    lines = [ln.strip() for ln in report_text.splitlines() if ln.strip()]
    claim_lines = [
        ln for ln in lines
        if not ln.startswith('#') and len(ln) > 20
    ]

    unsupported = [ln for ln in claim_lines if not citation_pattern.search(ln)]
    total       = len(claim_lines)
    halluc_rate = len(unsupported) / total * 100 if total else 0

    return {
        'score_pct':         round(halluc_rate, 1),
        'unsupported_claims': len(unsupported),
        'total_claims':       total,
        'pass':              halluc_rate <= 5,
        'target':            '≤ 5%',
        'sample_unsupported': unsupported[:3],
    }


# ============================================================================
# METRIC 5 — Service identification
# Score: % of gold services found by agent
# ============================================================================

def score_services(agent_services: list, gold_services: list) -> dict:
    agent_set = {s.lower().strip() for s in agent_services}
    gold_set  = {s.lower().strip() for s in gold_services}

    found   = agent_set & gold_set
    missing = gold_set  - agent_set
    extra   = agent_set - gold_set

    pct = len(found) / len(gold_set) * 100 if gold_set else 0

    return {
        'score_pct':        round(pct, 1),
        'found':            sorted(found),
        'missing_services': sorted(missing),
        'extra_services':   sorted(extra),
        'pass':             pct == 100,
        'target':           '100%',
    }


# ============================================================================
# SEVERITY CHECK  (bonus — not a scored metric but flagged)
# ============================================================================

def check_severity(agent_severity: str, gold_severity: str) -> dict:
    match = agent_severity.upper() == gold_severity.upper()
    return {
        'agent':  agent_severity,
        'gold':   gold_severity,
        'match':  match,
    }


# ============================================================================
# MAIN EVALUATOR
# ============================================================================

def run_evaluation():
    print("=" * 70)
    print("INCIDENT RESPONSE AGENT — EVALUATION vs GOLD CASE")
    print("=" * 70)

    # ── Load files ────────────────────────────────────────────────────────────
    missing = []
    for p in ['gold/expected.json', 'incident_report.md',
              'action_items.json', 'evaluation_metrics.json']:
        if not Path(p).exists():
            missing.append(p)

    if missing:
        print(f"\n✗ Missing required files: {', '.join(missing)}")
        print("  Run main.py first to generate outputs.")
        sys.exit(1)

    gold           = load_json('gold/expected.json')
    report_text    = load_text('incident_report.md')
    action_items   = load_json('action_items.json')
    eval_metrics   = load_json('evaluation_metrics.json')

    gold_expected  = gold['expected']

    # Load agent timeline from evaluation_metrics or incident_report
    # We reconstruct from the report since timeline isn't saved separately
    agent_timeline_raw = []
    for line in report_text.splitlines():
        ts_match = re.search(r'(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})', line)
        evt_match = re.search(r'\*\*Event\*\*:\s*(.+)', line)
        if ts_match and evt_match:
            agent_timeline_raw.append({
                'time':  ts_match.group(1),
                'event': evt_match.group(1).strip()
            })

    # Root cause from report
    rc_match = re.search(r'##\s*Root Cause Analysis\s*\n+\*\*(.+?)\*\*', report_text, re.DOTALL)
    agent_rc = rc_match.group(1).strip() if rc_match else eval_metrics.get('root_cause', '')

    # Services from eval_metrics or report
    svc_match = re.search(r'Services Affected.*?\|\s*(.+?)\s*\|', report_text)
    agent_services = []
    if svc_match:
        agent_services = [s.strip() for s in svc_match.group(1).split(',')]

    # Severity from report
    sev_match = re.search(r'\*\*Severity\*\*.*?\|\s*(\w+)\s*\|', report_text)
    agent_severity = sev_match.group(1) if sev_match else eval_metrics.get('severity_detected', 'UNKNOWN')

    # ── Run all metrics ───────────────────────────────────────────────────────
    m1 = score_timeline(agent_timeline_raw, gold_expected['timeline_anchors'])
    m2 = score_evidence_coverage(report_text)
    m3 = score_root_cause(agent_rc, gold_expected['root_cause_analysis']['verified_root_cause'])
    m4 = score_hallucination(report_text, 'evaluation_metrics.json')
    m5 = score_services(agent_services, gold_expected['impacted_services'])
    ms = check_severity(agent_severity, gold_expected['expected_severity'])

    # ── Print results ─────────────────────────────────────────────────────────
    results = [
        ("1. Timeline accuracy",    m1['score_pct'], m1['target'], m1['pass'],
         f"{m1['matched']}/{m1['total_gold']} anchors matched"),
        ("2. Evidence coverage",    m2['score_pct'], m2['target'], m2['pass'],
         f"{m2['cited_claims']}/{m2['total_claims']} claims cited"),
        ("3. Root cause match",     m3['score_pct'], m3['target'], m3['pass'],
         f"keywords matched: {', '.join(m3['matched_keywords'][:5]) or 'none'}"),
        ("4. Hallucination rate",   m4['score_pct'], m4['target'], m4['pass'],
         f"{m4['unsupported_claims']} unsupported claims"),
        ("5. Service identification", m5['score_pct'], m5['target'], m5['pass'],
         f"found: {', '.join(m5['found'])}"),
    ]

    print(f"\n{'Metric':<30} {'Score':>8}  {'Target':>12}  {'Status':>8}  Detail")
    print("-" * 85)
    for name, score, target, passed, detail in results:
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"{name:<30} {score:>7}%  {target:>12}  {status:>8}  {detail}")

    # Severity (bonus)
    sev_status = "✓ match" if ms['match'] else f"✗ mismatch (got {ms['agent']}, expected {ms['gold']})"
    print(f"\n  Severity check: {sev_status}")

    # ── Verbose detail ────────────────────────────────────────────────────────
    if VERBOSE:
        print("\n── VERBOSE DETAIL ─────────────────────────────────────────────────")

        print("\n[Timeline] Missed gold anchors:")
        for e in m1['missed_events']:
            print(f"  - {e}")

        print("\n[Evidence] Sample uncited claims:")
        for ln in m2['uncited_sample']:
            print(f"  - {ln[:100]}")

        print("\n[Root cause] Missing keywords from gold:")
        for kw in m3['missing_keywords'][:10]:
            print(f"  - {kw}")

        print("\n[Services] Missing from agent output:")
        for s in m5['missing_services']:
            print(f"  - {s}")

    # ── Overall pass/fail ─────────────────────────────────────────────────────
    passes = sum(1 for *_, p, _ in results if p)
    total  = len(results)
    print(f"\n{'='*70}")
    print(f"OVERALL: {passes}/{total} metrics passing")
    if passes == total:
        print("✓ All metrics pass — ready for submission")
    else:
        failed = [name for name, *_, p, _ in results if not p]
        print(f"✗ Fix these: {', '.join(failed)}")

    # ── Save updated eval JSON ────────────────────────────────────────────────
    final_eval = {
        'timeline_accuracy_pct':       m1['score_pct'],
        'evidence_coverage_pct':       m2['score_pct'],
        'root_cause_match_pct':        m3['score_pct'],
        'hallucination_rate_pct':      m4['score_pct'],
        'service_identification_pct':  m5['score_pct'],
        'severity_match':              ms['match'],
        'overall_pass_count':          f"{passes}/{total}",
        'targets': {
            'timeline_accuracy':       m1['target'],
            'evidence_coverage':       m2['target'],
            'root_cause_match':        m3['target'],
            'hallucination_rate':      m4['target'],
            'service_identification':  m5['target'],
        }
    }

    with open('evaluation_metrics.json', 'w') as f:
        json.dump(final_eval, f, indent=2)
    print("\n✓ evaluation_metrics.json updated with real scores")
    print("=" * 70)


if __name__ == '__main__':
    run_evaluation()