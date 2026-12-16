"""Research Alignment (Drift Detection) & Non-Compensatory Scientific Progress Report.

Implements V3.0 §6.2, §7.4, §7.5, and §7.6:
- Checks active claims against frozen ``constitution.yaml`` objectives and
  ``non_goals`` across the 7 Drift categories.
- Computes the 5-axis non-compensatory scientific progress vector
  DeltaQ = (DeltaN, DeltaT, DeltaE, DeltaR, DeltaI) without collapsing into
  a fake weighted score.
- Diagnoses the primary scientific bottleneck (and advises stopping prose
  polishing when theory, originality, or evidence is the true blocker).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from .capability_log import log_capability, utc_now_iso
from .gate import evaluate_gate
from .store import ResearchStore

SCHEMA_ALIGNMENT_REPORT = "resovo.alignment-report/1"
SCHEMA_PROGRESS_REPORT = "resovo.progress-report/1"

DRIFT_TYPES = (
    "problem_drift",
    "objective_drift",
    "theory_drift",
    "evidence_drift",
    "method_drift",
    "publication_drift",
    "portfolio_drift",
)


def _tokenize(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zA-Z0-9_\u4e00-\u9fff]{2,}", text.lower())}


def check_alignment(store: ResearchStore, project_id: str) -> Dict[str, Any]:
    """Compare current claims, issues, and pivot judgments against frozen Constitution."""
    const = store.get_constitution(project_id)
    claims = store.list_primitives(project_id, "claim")
    issues = store.list_primitives(project_id, "issue")
    judgments = store.list_primitives(project_id, "judgment")

    objectives = list(const.get("scientific_objectives", []))
    non_goals = list(const.get("non_goals", []))
    obj_tokens = _tokenize(" ".join(objectives + list(const.get("original_motivation", []))))

    unmapped_claims: List[str] = []
    low_overlap_claims: List[Dict[str, Any]] = []
    for c in claims:
        if not c.get("objective_ref"):
            unmapped_claims.append(c["id"])
        ctoks = _tokenize(c.get("statement", "") + " " + c.get("scope", ""))
        overlap = len(ctoks & obj_tokens)
        if obj_tokens and ctoks and overlap == 0:
            low_overlap_claims.append(
                {"claim_id": c["id"], "statement": c["statement"][:120], "token_overlap": 0}
            )

    drift_issues = [
        i for i in issues if i.get("issue_type") == "drift_alert" and i.get("status") in ("OPEN", "REOPENED")
    ]
    approved_pivots = [
        j
        for j in judgments
        if j.get("actor_type") == "HUMAN_SIGNED"
        and j.get("decision_type") in ("pivot_approval", "constitution_amendment")
    ]

    if drift_issues:
        alignment_status = "UNAPPROVED_DRIFT_DETECTED"
    elif low_overlap_claims:
        alignment_status = "REVIEW_POTENTIAL_DRIFT"
    elif const.get("approved_by") == "HUMAN_PENDING":
        alignment_status = "CONSTITUTION_UNAPPROVED"
    else:
        alignment_status = "ALIGNED"

    report = {
        "schema": SCHEMA_ALIGNMENT_REPORT,
        "at": utc_now_iso(),
        "project_id": project_id,
        "constitution_version": const.get("version", 1),
        "constitution_approved_by": const.get("approved_by", "HUMAN_PENDING"),
        "alignment_status": alignment_status,
        "objectives_count": len(objectives),
        "non_goals_count": len(non_goals),
        "approved_pivots_count": len(approved_pivots),
        "open_drift_issues": [i["id"] for i in drift_issues],
        "unmapped_claim_ids": unmapped_claims,
        "low_overlap_claims": low_overlap_claims,
        "boundary": "Lexical overlap is a screening signal only; legitimate scientific pivots require human constitution amendment.",
    }
    log_capability(store.home, "resovo_alignment_check", "ok", detail=f"{project_id}:{alignment_status}")
    return report


def build_progress_report(store: ResearchStore, project_id: str) -> Dict[str, Any]:
    """Compute non-compensatory 5-axis Scientific Progress Report & bottleneck diagnosis."""
    claims = store.list_primitives(project_id, "claim")
    evidence = store.list_primitives(project_id, "evidence")
    issues = store.list_primitives(project_id, "issue")
    judgments = store.list_primitives(project_id, "judgment")
    gate = evaluate_gate(store, project_id, scope="submission_ready")
    alignment = check_alignment(store, project_id)

    open_issues = [i for i in issues if i.get("status") in ("OPEN", "REOPENED")]
    resolved_issues = [i for i in issues if i.get("status") == "RESOLVED"]
    critical_open = [i for i in open_issues if i.get("severity") == "critical"]

    novelty_open = [i for i in open_issues if i.get("issue_type") == "novelty_challenge"]
    theory_open = [
        i for i in open_issues if i.get("issue_type") in ("counterexample", "review_defect")
    ]
    lit_verified = [
        e
        for e in evidence
        if e.get("evidence_class") == "literature_primary" and e.get("verification_status") == "PASS"
    ]
    rcpt_pass = [
        e
        for e in evidence
        if e.get("evidence_class") == "run_receipt" and e.get("verification_status") == "PASS"
    ]
    rcpt_fail_or_exp = [
        e
        for e in evidence
        if e.get("evidence_class") == "run_receipt"
        and e.get("verification_status") in ("FAIL", "EXPIRED")
    ]
    expired_claims = [c for c in claims if c.get("status") == "EXPIRED"]
    verified_or_supported = [c for c in claims if c.get("status") in ("SUPPORTED", "VERIFIED", "OBSERVED")]
    human_judgments = [j for j in judgments if j.get("actor_type") == "HUMAN_SIGNED"]

    # Five non-compensatory axes: N (Novelty), T (Theory), E (Evidence), R (Reproducibility), I (Integrity)
    delta_vector = {
        "N_novelty": "degraded" if novelty_open else ("improved" if lit_verified else "indeterminate"),
        "T_theory": "degraded" if (theory_open or expired_claims) else ("improved" if any(c.get("claim_type") == "theorem" and c.get("status") == "VERIFIED" for c in claims) else "indeterminate"),
        "E_evidence": "improved" if verified_or_supported else "indeterminate",
        "R_reproducibility": "degraded" if rcpt_fail_or_exp else ("improved" if rcpt_pass else "indeterminate"),
        "I_integrity": "improved" if (gate["verdict"] == "PASS" and human_judgments) else ("degraded" if gate["verdict"] == "FAIL" else "unchanged"),
    }

    # Primary scientific bottleneck routing (V3.0 §7.5)
    if critical_open:
        bottleneck = {
            "category": "critical_scientific_defect",
            "stop_prose_polishing": True,
            "recommended_next_action": f"Resolve {len(critical_open)} critical issue(s) with executable or analytical receipts before further drafting.",
        }
    elif expired_claims or rcpt_fail_or_exp:
        bottleneck = {
            "category": "expired_or_failed_verification",
            "stop_prose_polishing": True,
            "recommended_next_action": "Re-run expired/failed verification receipts via `resovo receipt run`.",
        }
    elif novelty_open:
        bottleneck = {
            "category": "novelty_unresolved",
            "stop_prose_polishing": True,
            "recommended_next_action": "Complete 7-layer Novelty Dossier with primary competing literature before expanding manuscript.",
        }
    elif gate["blocker_count"] > 0:
        bottleneck = {
            "category": "integrity_or_human_signoff_gap",
            "stop_prose_polishing": True,
            "recommended_next_action": f"Clear {gate['blocker_count']} L1–L4 gate blocker(s): {gate['blockers'][0]}",
        }
    else:
        bottleneck = {
            "category": "ready_for_external_review_or_delivery",
            "stop_prose_polishing": False,
            "recommended_next_action": "Proceed to external human peer review or submission export.",
        }

    overall_scientific_progress = (
        "BLOCKED_OR_REGRESSED"
        if any(v == "degraded" for v in delta_vector.values())
        else ("VERIFIED_ADVANCEMENT" if any(v == "improved" for v in delta_vector.values()) else "NO_VERIFIED_DELTA")
    )

    report = {
        "schema": SCHEMA_PROGRESS_REPORT,
        "at": utc_now_iso(),
        "project_id": project_id,
        "overall_scientific_progress": overall_scientific_progress,
        "delta_q_vector": delta_vector,
        "counts": {
            "claims_total": len(claims),
            "claims_verified_or_supported": len(verified_or_supported),
            "claims_expired": len(expired_claims),
            "issues_resolved": len(resolved_issues),
            "issues_open": len(open_issues),
            "issues_critical_open": len(critical_open),
            "receipts_pass": len(rcpt_pass),
            "receipts_fail_or_expired": len(rcpt_fail_or_exp),
            "human_judgments": len(human_judgments),
        },
        "alignment_status": alignment["alignment_status"],
        "gate_state": gate["release_state"],
        "gate_verdict": gate["verdict"],
        "bottleneck": bottleneck,
        "boundary": "Non-compensatory 5-axis vector: prose polish never offsets critical theory, novelty, or integrity defects.",
    }
    log_capability(store.home, "resovo_progress_report", "ok", detail=f"{project_id}:{overall_scientific_progress}")
    return report
