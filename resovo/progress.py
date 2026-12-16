"""Research Alignment (Drift Detection) & Non-Compensatory Scientific Progress Report.

Implements V3.0 §6.2, §7.4, §7.5, §7.6 and V1.1 RES-101 / RES-102:
- Checks active claims against frozen ``constitution.yaml`` objectives and
  ``non_goals`` across the 7 Drift categories.
- Computes the TRUE inter-version 5-axis non-compensatory scientific progress
  vector DeltaQ = (DeltaN, DeltaT, DeltaE, DeltaR, DeltaI) by comparing two
  Scientific Checkpoints (or a baseline checkpoint against live state), rather
  than mistaking pre-existing static evidence for new progress.
- Diagnoses the primary scientific bottleneck (and advises stopping prose
  polishing when theory, originality, or evidence is the true blocker).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .checkpoints import build_live_snapshot, diff_snapshots, get_checkpoint, list_checkpoints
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
    """Compare active claims, issues, and pivot judgments against frozen Constitution."""
    const = store.get_constitution(project_id)
    claims = [
        c for c in store.list_primitives(project_id, "claim") if c.get("lifecycle_scope", "active") == "active"
    ]
    issues = store.list_primitives(project_id, "issue")
    judgments = store.list_primitives(project_id, "judgment")

    objectives = list(const.get("scientific_objectives", []))
    non_goals = list(const.get("non_goals", []))
    obj_tokens = _tokenize(" ".join(objectives + list(const.get("original_motivation", []))))
    non_goal_tokens = _tokenize(" ".join(non_goals))

    unmapped_claims: List[str] = []
    low_overlap_claims: List[Dict[str, Any]] = []
    non_goal_overlap_claims: List[Dict[str, Any]] = []
    for c in claims:
        if not c.get("objective_ref"):
            unmapped_claims.append(c["id"])
        ctoks = _tokenize(c.get("statement", "") + " " + c.get("scope", ""))
        overlap = len(ctoks & obj_tokens)
        if obj_tokens and ctoks and overlap == 0:
            low_overlap_claims.append(
                {"claim_id": c["id"], "statement": c["statement"][:120], "token_overlap": 0}
            )
        ng_hits = sorted(ctoks & non_goal_tokens)
        if len(ng_hits) >= 2:
            non_goal_overlap_claims.append(
                {"claim_id": c["id"], "statement": c["statement"][:120], "matched_non_goal_tokens": ng_hits[:8]}
            )

    drift_issues = [
        i for i in issues if i.get("issue_type") == "drift_alert" and i.get("status") in ("OPEN", "REOPENED")
    ]
    approved_pivots = [
        j
        for j in judgments
        if j.get("actor_type") == "HUMAN_SIGNED"
        and j.get("outcome") not in ("PENDING_HUMAN_APPROVAL", "REJECTED")
        and j.get("decision_type") in ("pivot_approval", "constitution_amendment")
    ]

    if drift_issues:
        alignment_status = "UNAPPROVED_DRIFT_DETECTED"
    elif low_overlap_claims or non_goal_overlap_claims:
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
        "non_goal_overlap_claims": non_goal_overlap_claims,
        "architecture_layer": "temporary_heuristic",
        "retirable_under_benchmark": True,
        "boundary": "Lexical overlap is a screening heuristic only (temporary layer); semantic alignment and legitimate pivots belong to Host Agent + Human constitution amendment.",
    }
    log_capability(store.home, "resovo_alignment_check", "ok", detail=f"{project_id}:{alignment_status}")
    return report


def _analyze_checkpoint_trajectory(
    checkpoints: List[Dict[str, Any]],
    live_state: Dict[str, Any],
) -> Dict[str, Any]:
    """Detect diminishing-returns scientific plateaus across consecutive checkpoints (§5.3)."""
    if not checkpoints:
        return {
            "steps_analyzed": 0,
            "consecutive_no_delta_steps": 0,
            "prose_only_revisions": 0,
            "plateau_detected": False,
            "strategic_decision": "RECORD_BASELINE_CHECKPOINT",
            "rationale": "Record at least one Scientific Checkpoint to track multi-revision progress trajectory.",
        }

    states = [cp["state"] for cp in checkpoints] + [live_state]
    consecutive_no_core_delta = 0
    prose_only_revisions = 0

    for idx in range(1, len(states)):
        d = diff_snapshots(states[idx - 1], states[idx])
        core_advancement = bool(
            d["claims_newly_verified_or_supported"]
            or d["theory_claims_newly_verified"]
            or d["theory_boundaries_refined"]
            or d["lit_newly_verified"]
            or d["evidence_newly_passed"]
            or any(
                i["issue_type"] in ("counterexample", "review_defect", "novelty_challenge")
                for i in d["issues_resolved"]
            )
        )
        manuscript_edited = bool(d["artifacts_changed"])
        if core_advancement:
            consecutive_no_core_delta = 0
        else:
            consecutive_no_core_delta += 1
            if manuscript_edited:
                prose_only_revisions += 1

    if consecutive_no_core_delta >= 3:
        plateau = True
        decision = "PIVOT_NARROW_OR_STOP"
        rationale = (
            f"{consecutive_no_core_delta} consecutive intervals produced zero verified Novelty/Theory/Evidence "
            f"advancement ({prose_only_revisions} prose-only edits). Stop polishing; restructure theory, run a decisive "
            "experiment, narrow scope, or terminate this line."
        )
    elif consecutive_no_core_delta >= 2 or prose_only_revisions >= 2:
        plateau = True
        decision = "STOP_PROSE_POLISHING"
        rationale = (
            f"Diminishing scientific returns detected ({consecutive_no_core_delta} no-delta intervals, "
            f"{prose_only_revisions} prose-only revisions). Halt manuscript polishing until a new theoretical "
            "mechanism, counterexample resolution, or empirical test lands."
        )
    else:
        plateau = False
        decision = "CONTINUE_TARGETED_RESEARCH"
        rationale = "No multi-revision scientific plateau detected."

    return {
        "steps_analyzed": len(states) - 1,
        "consecutive_no_delta_steps": consecutive_no_core_delta,
        "prose_only_revisions": prose_only_revisions,
        "plateau_detected": plateau,
        "strategic_decision": decision,
        "rationale": rationale,
    }


def build_progress_report(
    store: ResearchStore,
    project_id: str,
    *,
    baseline_checkpoint: Optional[str] = None,
    target_checkpoint: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute TRUE inter-version 5-axis Scientific Progress Report & bottleneck diagnosis (RES-102)."""
    all_claims = store.list_primitives(project_id, "claim")
    claims = [c for c in all_claims if c.get("lifecycle_scope", "active") == "active"]
    all_evidence = store.list_primitives(project_id, "evidence")
    evidence = [e for e in all_evidence if e.get("lifecycle_scope", "active") == "active"]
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
    human_judgments = [
        j
        for j in judgments
        if j.get("actor_type") == "HUMAN_SIGNED"
        and j.get("outcome") not in ("PENDING_HUMAN_APPROVAL", "REJECTED")
    ]

    # Resolve baseline & target snapshots for true Delta Q
    checkpoints = list_checkpoints(store, project_id)
    baseline_cp: Optional[Dict[str, Any]] = None
    target_cp: Optional[Dict[str, Any]] = None

    if baseline_checkpoint is not None:
        baseline_cp = get_checkpoint(store, project_id, baseline_checkpoint)
    elif checkpoints:
        baseline_cp = checkpoints[-1]

    if target_checkpoint is not None:
        target_cp = get_checkpoint(store, project_id, target_checkpoint)

    live_snapshot = build_live_snapshot(store, project_id, gate_report=gate)
    trajectory = _analyze_checkpoint_trajectory(checkpoints, live_snapshot)

    delta_details: Optional[Dict[str, Any]] = None
    if baseline_cp is not None:
        to_state = target_cp["state"] if target_cp is not None else live_snapshot
        delta_details = diff_snapshots(baseline_cp["state"], to_state)
        comparison_mode = "checkpoint_delta"

        new_nov_open = [
            i for i in (delta_details["issues_opened"] + delta_details["issues_reopened"])
            if i["issue_type"] == "novelty_challenge"
        ]
        new_nov_resolved = [
            i for i in delta_details["issues_resolved"] if i["issue_type"] == "novelty_challenge"
        ]
        new_theory_open = [
            i for i in (delta_details["issues_opened"] + delta_details["issues_reopened"])
            if i["issue_type"] in ("counterexample", "review_defect")
        ]
        new_theory_resolved = [
            i for i in delta_details["issues_resolved"] if i["issue_type"] in ("counterexample", "review_defect")
        ]

        # True inter-version 5-axis non-compensatory Delta Q
        if new_nov_open:
            n_axis = "degraded"
        elif delta_details["lit_newly_verified"] or new_nov_resolved:
            n_axis = "improved"
        else:
            n_axis = "unchanged"

        if new_theory_open or any(
            to_state["claims"].get(cid, {}).get("claim_type") in ("theorem", "assumption", "boundary")
            for cid in delta_details["claims_newly_degraded"]
        ):
            t_axis = "degraded"
        elif (
            delta_details["theory_claims_newly_verified"]
            or delta_details["theory_boundaries_refined"]
            or new_theory_resolved
        ):
            t_axis = "improved"
        else:
            t_axis = "unchanged"

        if delta_details["claims_newly_degraded"]:
            e_axis = "degraded"
        elif delta_details["claims_newly_verified_or_supported"] or delta_details["evidence_newly_passed"]:
            e_axis = "improved"
        else:
            e_axis = "unchanged"

        if delta_details["receipts_newly_failed_or_expired"]:
            r_axis = "degraded"
        elif delta_details["receipts_newly_passed"]:
            r_axis = "improved"
        else:
            r_axis = "unchanged"

        blocker_delta = delta_details["gate_blocker_delta"]
        if blocker_delta > 0:
            i_axis = "degraded"
        elif (
            blocker_delta < 0
            or delta_details["new_human_judgments"]
            or delta_details["new_external_reviews"]
        ):
            i_axis = "improved"
        else:
            i_axis = "unchanged"

        delta_vector = {
            "N_novelty": n_axis,
            "T_theory": t_axis,
            "E_evidence": e_axis,
            "R_reproducibility": r_axis,
            "I_integrity": i_axis,
        }
    else:
        # Without a baseline checkpoint, NEVER fabricate "improved" from static pre-existing state!
        comparison_mode = "no_baseline_checkpoint"
        delta_vector = {
            "N_novelty": "degraded" if novelty_open else "indeterminate",
            "T_theory": "degraded" if (theory_open or expired_claims) else "indeterminate",
            "E_evidence": "degraded" if expired_claims else "indeterminate",
            "R_reproducibility": "degraded" if rcpt_fail_or_exp else "indeterminate",
            "I_integrity": "degraded" if gate["verdict"] == "FAIL" else "indeterminate",
        }

    # Primary scientific bottleneck routing (V3.0 §7.5)
    if critical_open:
        bottleneck = {
            "category": "critical_scientific_defect",
            "stop_prose_polishing": True,
            "recommended_next_action": f"Resolve {len(critical_open)} critical issue(s) with grounded, relevant receipts or independent verification before further drafting.",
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

    if any(v == "degraded" for v in delta_vector.values()) or critical_open or expired_claims or rcpt_fail_or_exp:
        overall_scientific_progress = "BLOCKED_OR_REGRESSED"
    elif any(v == "improved" for v in delta_vector.values()):
        overall_scientific_progress = "VERIFIED_ADVANCEMENT"
    else:
        overall_scientific_progress = "NO_VERIFIED_DELTA"

    report = {
        "schema": SCHEMA_PROGRESS_REPORT,
        "at": utc_now_iso(),
        "project_id": project_id,
        "comparison_mode": comparison_mode,
        "baseline_checkpoint": (
            {"id": baseline_cp["id"], "label": baseline_cp["label"], "created_at": baseline_cp["created_at"]}
            if baseline_cp
            else None
        ),
        "target_checkpoint": (
            {"id": target_cp["id"], "label": target_cp["label"], "created_at": target_cp["created_at"]}
            if target_cp
            else "live"
        ),
        "overall_scientific_progress": overall_scientific_progress,
        "delta_q_vector": delta_vector,
        "delta_details": delta_details,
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
            "checkpoints_total": len(checkpoints),
        },
        "alignment_status": alignment["alignment_status"],
        "gate_state": gate["release_state"],
        "gate_verdict": gate["verdict"],
        "bottleneck": bottleneck,
        "trajectory": trajectory,
        "boundary": (
            "Non-compensatory 5-axis Delta Q requires a Scientific Checkpoint baseline; "
            "static pre-existing evidence or prose edits never count as verified progress."
        ),
    }
    log_capability(store.home, "resovo_progress_report", "ok", detail=f"{project_id}:{overall_scientific_progress}")
    return report
