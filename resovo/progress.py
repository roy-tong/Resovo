"""Research Alignment (Drift Detection) & Non-Compensatory Scientific Progress Report.

Implements V3.0 §6.2, §7.4–§7.6 and V1.1.1 RES-208 / RES-209:
- Separates PURE historical checkpoint-to-checkpoint comparison from live
  project diagnostics (historical V6 -> V7 comparisons are immutable and NEVER
  contaminated by subsequent V8+ edits).
- Distinguishes three scientific progress axes alongside Delta Q:
  1. ``knowledge_progress`` (new counterexamples, refutations, primary lit, mechanisms, boundaries)
  2. ``manuscript_progress`` (active manuscript claim support & theory/novelty closure)
  3. ``release_progress`` (reproducibility receipts, disclosures, signoffs, gate blockers)
- Detects multi-revision diminishing-returns plateaus and advises stopping
  prose polishing or pivoting/narrowing/stopping.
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

    detected_drift_types: List[str] = []
    if non_goal_overlap_claims:
        detected_drift_types.append("problem_drift")
    if unmapped_claims or low_overlap_claims:
        detected_drift_types.append("objective_drift")
    for issue in drift_issues:
        tag = str(issue.get("drift_type") or "").strip()
        if tag in DRIFT_TYPES and tag not in detected_drift_types:
            detected_drift_types.append(tag)
        elif not tag and "objective_drift" not in detected_drift_types:
            detected_drift_types.append("objective_drift")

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
        "detected_drift_types": detected_drift_types,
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
    end_state: Dict[str, Any],
    *,
    include_end_state: bool = True,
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

    states = [cp["state"] for cp in checkpoints] + ([end_state] if include_end_state else [])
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
        "steps_analyzed": max(0, len(states) - 1),
        "consecutive_no_delta_steps": consecutive_no_core_delta,
        "prose_only_revisions": prose_only_revisions,
        "plateau_detected": plateau,
        "strategic_decision": decision,
        "rationale": rationale,
    }


def _compute_three_way_progress(
    delta_details: Optional[Dict[str, Any]],
    delta_vector: Dict[str, str],
) -> Dict[str, Any]:
    """Distinguish Knowledge Progress, Manuscript Progress, and Release Progress (RES-209)."""
    if delta_details is None:
        return {
            "knowledge_progress": "indeterminate",
            "manuscript_progress": "degraded" if any(delta_vector[k] == "degraded" for k in ("N_novelty", "T_theory", "E_evidence")) else "indeterminate",
            "release_progress": "degraded" if any(delta_vector[k] == "degraded" for k in ("R_reproducibility", "I_integrity")) else "indeterminate",
            "note": "Record a baseline checkpoint to separate Knowledge, Manuscript, and Release deltas.",
        }

    # Knowledge Progress: discovering counterexamples, refutations, verified literature, new mechanisms/claims, or boundary refinements IS positive knowledge!
    new_counterexamples_or_nov = [
        i for i in delta_details["issues_opened"] if i["issue_type"] in ("counterexample", "novelty_challenge")
    ]
    knowledge_positive = bool(
        new_counterexamples_or_nov
        or delta_details["lit_newly_verified"]
        or delta_details["claims_added"]
        or delta_details["theory_boundaries_refined"]
        or delta_details["claims_newly_verified_or_supported"]
        or delta_details["evidence_newly_passed"]
        or delta_details["claims_newly_degraded"]
    )
    knowledge_progress = "positive" if knowledge_positive else "unchanged"

    # Manuscript Progress: active paper's scientific claims, novelty, and theory readiness
    ms_axes = (delta_vector["N_novelty"], delta_vector["T_theory"], delta_vector["E_evidence"])
    if "degraded" in ms_axes:
        manuscript_progress = "degraded"
    elif "improved" in ms_axes:
        manuscript_progress = "improved"
    else:
        manuscript_progress = "unchanged"

    # Release Progress: reproducibility receipts, disclosures, signoffs, gate blockers
    rel_axes = (delta_vector["R_reproducibility"], delta_vector["I_integrity"])
    if "degraded" in rel_axes:
        release_progress = "degraded"
    elif "improved" in rel_axes:
        release_progress = "improved"
    else:
        release_progress = "unchanged"

    return {
        "knowledge_progress": knowledge_progress,
        "manuscript_progress": manuscript_progress,
        "release_progress": release_progress,
        "note": (
            "Counterexamples or competing prior art can produce positive knowledge_progress "
            "while temporarily degrading manuscript_progress and release_progress."
        ),
    }


def _extract_state_views(state: Dict[str, Any]) -> Dict[str, Any]:
    """Extract normalized counts, open issues, and gate summary purely from a snapshot state (RES-208)."""
    claims = [c for c in state.get("claims", {}).values() if c.get("lifecycle_scope", "active") == "active"]
    evidence = [e for e in state.get("evidence", {}).values() if e.get("lifecycle_scope", "active") == "active"]
    issues = list(state.get("issues", {}).values())
    judgments = list(state.get("judgments", {}).values())
    gate_sum = state.get("gate_summary", {})

    open_issues = [i for i in issues if i.get("status") in ("OPEN", "REOPENED")]
    resolved_issues = [i for i in issues if i.get("status") == "RESOLVED"]
    critical_open = [i for i in open_issues if i.get("severity") == "critical"]
    novelty_open = [i for i in open_issues if i.get("issue_type") == "novelty_challenge"]
    theory_open = [i for i in open_issues if i.get("issue_type") in ("counterexample", "review_defect")]
    rcpt_pass = [
        e for e in evidence if e.get("evidence_class") == "run_receipt" and e.get("verification_status") == "PASS"
    ]
    rcpt_fail_or_exp = [
        e
        for e in evidence
        if e.get("evidence_class") == "run_receipt" and e.get("verification_status") in ("FAIL", "EXPIRED")
    ]
    expired_claims = [c for c in claims if c.get("status") == "EXPIRED"]
    verified_or_supported = [c for c in claims if c.get("status") in ("SUPPORTED", "VERIFIED", "OBSERVED")]
    human_judgments = [
        j
        for j in judgments
        if j.get("actor_type") == "HUMAN_SIGNED"
        and j.get("outcome") not in ("PENDING_HUMAN_APPROVAL", "REJECTED")
        and j.get("confirmation_channel") != "mcp_agent"
    ]
    return {
        "claims": claims,
        "evidence": evidence,
        "open_issues": open_issues,
        "resolved_issues": resolved_issues,
        "critical_open": critical_open,
        "novelty_open": novelty_open,
        "theory_open": theory_open,
        "rcpt_pass": rcpt_pass,
        "rcpt_fail_or_exp": rcpt_fail_or_exp,
        "expired_claims": expired_claims,
        "verified_or_supported": verified_or_supported,
        "human_judgments": human_judgments,
        "gate_state": gate_sum.get("release_state", "HOLD"),
        "gate_verdict": gate_sum.get("verdict", "UNPROVEN"),
        "gate_blocker_count": int(gate_sum.get("blocker_count", 0)),
    }


def build_progress_report(
    store: ResearchStore,
    project_id: str,
    *,
    baseline_checkpoint: Optional[str] = None,
    target_checkpoint: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute TRUE inter-version 5-axis Delta Q + 3-way Scientific Progress Report (RES-208 / RES-209).

    When ``target_checkpoint`` is explicitly supplied, ALL metrics, bottlenecks,
    and trajectories are computed purely from historical snapshots up to
    ``target_checkpoint`` — completely isolated from subsequent live activity!
    """
    checkpoints = list_checkpoints(store, project_id)
    baseline_cp: Optional[Dict[str, Any]] = None
    target_cp: Optional[Dict[str, Any]] = None

    if baseline_checkpoint is not None:
        baseline_cp = get_checkpoint(store, project_id, baseline_checkpoint)
    elif checkpoints:
        baseline_cp = checkpoints[-1]

    if target_checkpoint is not None:
        target_cp = get_checkpoint(store, project_id, target_checkpoint)

    historical_only = target_cp is not None
    if historical_only:
        to_state = target_cp["state"]
        # Only include checkpoints up to target_cp for historical trajectory analysis
        target_seq = int(target_cp.get("sequence", len(checkpoints)))
        scoped_cps = [cp for cp in checkpoints if int(cp.get("sequence", 0)) <= target_seq]
        trajectory = _analyze_checkpoint_trajectory(scoped_cps, to_state, include_end_state=False)
        alignment_status = "HISTORICAL_SNAPSHOT_MODE"
        first_blocker = f"{to_state.get('gate_summary', {}).get('blocker_count', 0)} blocker(s) at {target_cp['label']}"
    else:
        gate = evaluate_gate(store, project_id, scope="submission_ready")
        alignment = check_alignment(store, project_id)
        to_state = build_live_snapshot(store, project_id, gate_report=gate)
        trajectory = _analyze_checkpoint_trajectory(checkpoints, to_state, include_end_state=True)
        alignment_status = alignment["alignment_status"]
        first_blocker = gate["blockers"][0] if gate.get("blockers") else ""

    view = _extract_state_views(to_state)

    delta_details: Optional[Dict[str, Any]] = None
    if baseline_cp is not None:
        delta_details = diff_snapshots(baseline_cp["state"], to_state)
        comparison_mode = "historical_checkpoint_pair" if historical_only else "checkpoint_to_live_delta"

        new_nov_open = [
            i
            for i in (delta_details["issues_opened"] + delta_details["issues_reopened"])
            if i["issue_type"] == "novelty_challenge"
        ]
        new_nov_resolved = [
            i for i in delta_details["issues_resolved"] if i["issue_type"] == "novelty_challenge"
        ]
        new_theory_open = [
            i
            for i in (delta_details["issues_opened"] + delta_details["issues_reopened"])
            if i["issue_type"] in ("counterexample", "review_defect")
        ]
        new_theory_resolved = [
            i for i in delta_details["issues_resolved"] if i["issue_type"] in ("counterexample", "review_defect")
        ]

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
        comparison_mode = "no_baseline_checkpoint"
        delta_vector = {
            "N_novelty": "degraded" if view["novelty_open"] else "indeterminate",
            "T_theory": "degraded" if (view["theory_open"] or view["expired_claims"]) else "indeterminate",
            "E_evidence": "degraded" if view["expired_claims"] else "indeterminate",
            "R_reproducibility": "degraded" if view["rcpt_fail_or_exp"] else "indeterminate",
            "I_integrity": "degraded" if view["gate_verdict"] == "FAIL" else "indeterminate",
        }

    progress_dimensions = _compute_three_way_progress(delta_details, delta_vector)

    # Primary scientific bottleneck routing (computed purely from target snapshot state!)
    if view["critical_open"]:
        bottleneck = {
            "category": "critical_scientific_defect",
            "stop_prose_polishing": True,
            "recommended_next_action": f"Resolve {len(view['critical_open'])} critical issue(s) with grounded, relevant receipts or independent verification before further drafting.",
        }
    elif view["expired_claims"] or view["rcpt_fail_or_exp"]:
        bottleneck = {
            "category": "expired_or_failed_verification",
            "stop_prose_polishing": True,
            "recommended_next_action": "Re-run expired/failed verification receipts via `resovo receipt run`.",
        }
    elif view["novelty_open"]:
        bottleneck = {
            "category": "novelty_unresolved",
            "stop_prose_polishing": True,
            "recommended_next_action": "Complete 7-layer Novelty Dossier with per-layer verified competing literature before expanding manuscript.",
        }
    elif view["gate_blocker_count"] > 0:
        bottleneck = {
            "category": "integrity_or_human_signoff_gap",
            "stop_prose_polishing": True,
            "recommended_next_action": f"Clear {view['gate_blocker_count']} L1–L4 gate blocker(s): {first_blocker}",
        }
    else:
        bottleneck = {
            "category": "ready_for_external_review_or_delivery",
            "stop_prose_polishing": False,
            "recommended_next_action": "Proceed to external human peer review or submission export.",
        }

    if (
        any(v == "degraded" for v in delta_vector.values())
        or view["critical_open"]
        or view["expired_claims"]
        or view["rcpt_fail_or_exp"]
    ):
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
        "historical_isolated": historical_only,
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
        "progress_dimensions": progress_dimensions,
        "delta_q_vector": delta_vector,
        "delta_details": delta_details,
        "counts": {
            "claims_total": len(view["claims"]),
            "claims_verified_or_supported": len(view["verified_or_supported"]),
            "claims_expired": len(view["expired_claims"]),
            "issues_resolved": len(view["resolved_issues"]),
            "issues_open": len(view["open_issues"]),
            "issues_critical_open": len(view["critical_open"]),
            "receipts_pass": len(view["rcpt_pass"]),
            "receipts_fail_or_expired": len(view["rcpt_fail_or_exp"]),
            "human_judgments": len(view["human_judgments"]),
            "checkpoints_total": len(checkpoints),
        },
        "alignment_status": alignment_status,
        "gate_state": view["gate_state"],
        "gate_verdict": view["gate_verdict"],
        "bottleneck": bottleneck,
        "trajectory": trajectory,
        "boundary": (
            "Historical checkpoint pairs are evaluated purely from frozen snapshots; "
            "progress separates Knowledge, Manuscript, and Release dimensions."
        ),
    }
    log_capability(store.home, "resovo_progress_report", "ok", detail=f"{project_id}:{overall_scientific_progress}")
    return report
