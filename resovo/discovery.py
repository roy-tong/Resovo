"""Research Discovery, 7-Layer Evidence-Grounded Novelty Adversary & MVR (V1.2 §5.1–§5.2).

Implements:
- Active opportunity discovery: observed anomaly, competing theories,
  explanatory gap, non-compensatory 8-dimension screening, and falsifiable
  Minimum Viable Research (MVR) execution binding.
- 7-layer Novelty Dossier (N1 Concept .. N7 Evidence) with mandatory primary
  literature evidence grounding (ungrounded claims of novelty are downgraded
  to UNCHECKED) and the 6-attack Novelty Adversary falsification checklist.
- Go / No-Go human decision logging (`STOP` isolated as `rejected_history`).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .schemas import Claim, Judgment, Link, make_id
from .store import ResearchStore

SCHEMA_OPPORTUNITY_DOSSIER = "resovo.opportunity-dossier/1"
SCHEMA_NOVELTY_DOSSIER = "resovo.novelty-dossier/1"

VALUE_DIMENSIONS = (
    "phenomenon_significance",
    "theoretical_tension",
    "originality",
    "generalizability",
    "falsifiability",
    "evidence_availability",
    "researcher_advantage",
    "opportunity_cost",
)

DIMENSION_RATINGS = ("STRONG", "MODERATE", "WEAK", "UNKNOWN")

NOVELTY_LAYERS = (
    "N1_concept",
    "N2_question",
    "N3_mechanism",
    "N4_method",
    "N5_result",
    "N6_boundary",
    "N7_evidence",
)

# 6 adversarial attacks attempting to DISPROVE novelty (Review §5.2)
ADVERSARIAL_NOVELTY_TESTS = (
    "concept_renaming",
    "direct_deduction",
    "variable_substitution",
    "cross_discipline_isomorphism",
    "existing_empirical_result",
    "no_new_testable_prediction",
)

ADVERSARIAL_OUTCOMES = ("UNCHECKED", "SURVIVED", "VULNERABLE", "REFUTED_AS_DUPLICATE")

GO_NO_GO_DECISIONS = ("PROCEED", "NARROW", "MERGE", "PAUSE", "STOP")


def register_opportunity(
    store: ResearchStore,
    project_id: str,
    statement: str,
    *,
    dimensions: Optional[Dict[str, str]] = None,
    mvr_plan: Optional[List[str]] = None,
    observed_anomaly: str = "",
    competing_theories: Optional[List[str]] = None,
    explanatory_gap: str = "",
    origin_actor: str = "AI_PROPOSED",
    scope: str = "",
) -> Dict[str, Any]:
    """Register a candidate research opportunity grounded in anomaly, competing theories & MVR."""
    eval_dims: Dict[str, str] = {}
    for d in VALUE_DIMENSIONS:
        val = (dimensions or {}).get(d, "UNKNOWN").upper()
        if val not in DIMENSION_RATINGS:
            raise ValueError(f"Invalid rating '{val}' for dimension '{d}'. Use {DIMENSION_RATINGS}.")
        eval_dims[d] = val

    conditions = list(
        mvr_plan or ["Define falsifiable Minimum Viable Research (MVR) test before full drafting."]
    )
    if observed_anomaly:
        conditions.append(f"anomaly={observed_anomaly}")
    if explanatory_gap:
        conditions.append(f"explanatory_gap={explanatory_gap}")

    opp = Claim(
        id=make_id("OPP"),
        project_id=project_id,
        claim_type="opportunity",
        statement=statement,
        status="PROPOSED",
        scope=scope or "candidate_research_opportunity",
        conditions=conditions,
        limitations=[f"{k}={v}" for k, v in eval_dims.items() if v in ("WEAK", "UNKNOWN")],
        origin_actor=origin_actor,
    )
    record = store.put_primitive("claim", opp.to_dict())

    weak_dims = [k for k, v in eval_dims.items() if v == "WEAK"]
    unknown_dims = [k for k, v in eval_dims.items() if v == "UNKNOWN"]
    if len(weak_dims) >= 2:
        recommendation = "STOP_OR_NARROW"
    elif weak_dims or len(unknown_dims) >= 4:
        recommendation = "RUN_MVR_FIRST"
    else:
        recommendation = "READY_FOR_MVR_VALIDATION"

    dossier = {
        "schema": SCHEMA_OPPORTUNITY_DOSSIER,
        "at": utc_now_iso(),
        "project_id": project_id,
        "opportunity_id": opp.id,
        "statement": statement,
        "observed_anomaly": observed_anomaly,
        "competing_theories": list(competing_theories or []),
        "explanatory_gap": explanatory_gap,
        "dimensions": eval_dims,
        "weak_dimensions": weak_dims,
        "unknown_dimensions": unknown_dims,
        "mvr_plan": opp.conditions,
        "recommendation": recommendation,
        "architecture_layer": "skill_assisted_screening",
        "boundary": "Non-compensatory screening; requires falsifiable MVR execution and human Go/No-Go judgment.",
    }
    log_capability(store.home, "resovo_discover_opportunity", "ok", detail=f"{project_id}:{opp.id}")
    return {"opportunity": record, "dossier": dossier}


def record_mvr_result(
    store: ResearchStore,
    project_id: str,
    opportunity_id: str,
    *,
    evidence_id: str,
    supports_opportunity: bool,
    note: str = "",
) -> Dict[str, Any]:
    """Bind a real executed MVR receipt/evidence to a candidate research opportunity (§5.1)."""
    opp = store.get_primitive(project_id, "claim", opportunity_id)
    if opp is None:
        raise KeyError(f"Unknown opportunity claim: {opportunity_id}")
    ev = store.get_primitive(project_id, "evidence", evidence_id)
    if ev is None:
        raise KeyError(f"Unknown MVR evidence: {evidence_id}")
    if ev.get("verification_status") != "PASS":
        raise ValueError(
            f"MVR evidence {evidence_id} has verification_status='{ev.get('verification_status')}' (must be PASS)."
        )

    relation = "supported_by" if supports_opportunity else "contradicted_by"
    lk = Link(
        id=make_id("LNK"),
        project_id=project_id,
        source_id=opportunity_id,
        target_id=evidence_id,
        relation=relation,
        confidence="registered_deterministic",
        note=note or f"MVR falsification test ({relation})",
    )
    saved_link = store.put_primitive("link", lk.to_dict())

    updated = dict(opp)
    updated["status"] = "SUPPORTED" if supports_opportunity else "CONTESTED"
    updated["recorded_at"] = utc_now_iso()
    saved_opp = store.put_primitive("claim", updated)
    log_capability(store.home, "resovo_mvr_result", "ok", detail=f"{project_id}:{opportunity_id}:{relation}")
    return {"opportunity": saved_opp, "link": saved_link, "mvr_outcome": relation}


def build_novelty_dossier(
    store: ResearchStore,
    project_id: str,
    target_claim_id: str,
    *,
    layer_assessments: Optional[Dict[str, Dict[str, Any]]] = None,
    adversarial_attacks: Optional[Dict[str, Dict[str, Any]]] = None,
    unsearched_scope: Optional[List[str]] = None,
    out_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Assemble an evidence-grounded 7-layer Novelty Dossier & 6-attack Adversary audit (§5.2).

    Strict grounding rule: any layer asserting CHECKED / PASS / NOVEL / DEFENDED
    MUST be backed by at least one verified (PASS) ``literature_primary`` Evidence
    ID (either explicitly cited via ``evidence_ids`` or deterministically linked
    to ``target_claim_id``). Ungrounded novelty assertions are downgraded to
    ``UNCHECKED`` and flagged in ``ungrounded_layers``.
    """
    claim = store.get_primitive(project_id, "claim", target_claim_id)
    if claim is None:
        raise KeyError(f"Unknown claim: {target_claim_id}")

    evidence_map = store.get_latest_map(project_id, "evidence")
    links = store.list_primitives(project_id, "link")
    issues = store.list_primitives(project_id, "issue")

    competing_refs = [
        e
        for e in evidence_map.values()
        if e.get("evidence_class") == "literature_primary"
    ]
    linked_ids = {
        lk["target_id"]
        for lk in links
        if lk["source_id"] == target_claim_id
    } | {
        lk["source_id"]
        for lk in links
        if lk["target_id"] == target_claim_id
    }
    linked_lit = [e for e in competing_refs if e["id"] in linked_ids]
    verified_linked_ids = {
        e["id"] for e in linked_lit if e.get("verification_status") == "PASS"
    }

    novelty_issues = [
        i
        for i in issues
        if i.get("issue_type") == "novelty_challenge"
        and (not i.get("affected_ids") or target_claim_id in i.get("affected_ids", []))
    ]

    layers: Dict[str, Dict[str, Any]] = {}
    ungrounded_layers: List[str] = []
    for layer in NOVELTY_LAYERS:
        provided = (layer_assessments or {}).get(layer, {})
        raw_status = str(provided.get("status", "UNCHECKED")).upper()
        cited_ev_ids = list(provided.get("evidence_ids", []))

        # RES-210: Strict per-layer primary literature grounding (NO fallback to generic claim-linked refs!)
        verified_ev_ids: List[str] = []
        invalid_ev_ids: List[str] = []
        for eid in cited_ev_ids:
            ev = evidence_map.get(eid)
            if ev and ev.get("evidence_class") == "literature_primary" and ev.get("verification_status") == "PASS":
                verified_ev_ids.append(eid)
            else:
                invalid_ev_ids.append(eid)

        claimed_delta = str(provided.get("claimed_delta", "")).strip()
        grounded = bool(verified_ev_ids) and not bool(invalid_ev_ids) and (bool(claimed_delta) or bool(provided.get("closest_prior_art")))

        if raw_status in ("CHECKED", "PASS", "NOVEL", "DEFENDED") and not grounded:
            effective_status = "UNCHECKED"
            grounding_note = (
                f"Downgraded from {raw_status}: layer '{layer}' requires its own explicit verified (PASS) "
                f"literature_primary evidence_ids and delta/prior_art comparison (cited={cited_ev_ids}, invalid={invalid_ev_ids})."
            )
            ungrounded_layers.append(layer)
        else:
            effective_status = raw_status
            grounding_note = (
                "Grounded in layer-specific verified primary literature."
                if effective_status != "UNCHECKED"
                else "Not yet checked."
            )

        layers[layer] = {
            "status": effective_status,
            "requested_status": raw_status,
            "grounded": grounded if raw_status != "UNCHECKED" else False,
            "grounding_note": grounding_note,
            "verified_evidence_ids": verified_ev_ids if raw_status != "UNCHECKED" else [],
            "closest_prior_art": provided.get("closest_prior_art", []),
            "claimed_delta": claimed_delta,
            "overlap_risk": provided.get("overlap_risk", "UNKNOWN"),
        }

    # 6-Attack Novelty Adversary checklist (§5.2 / RES-210: per-attack explicit primary literature required)
    adversary: Dict[str, Dict[str, Any]] = {}
    vulnerable_attacks: List[str] = []
    survived_attacks = 0
    for atk in ADVERSARIAL_NOVELTY_TESTS:
        item = (adversarial_attacks or {}).get(atk, {})
        outcome = str(item.get("outcome", "UNCHECKED")).upper()
        if outcome not in ADVERSARIAL_OUTCOMES:
            raise ValueError(f"Invalid adversarial outcome '{outcome}' for '{atk}'. Use {ADVERSARIAL_OUTCOMES}.")
        ev_ids = [
            eid
            for eid in item.get("evidence_ids", [])
            if eid in evidence_map
            and evidence_map[eid].get("evidence_class") == "literature_primary"
            and evidence_map[eid].get("verification_status") == "PASS"
        ]
        # Surviving an adversarial attack requires attack-specific verified primary literature!
        effective_outcome = outcome
        if outcome == "SURVIVED" and not ev_ids:
            effective_outcome = "UNCHECKED"
        if effective_outcome == "SURVIVED":
            survived_attacks += 1
        if effective_outcome in ("VULNERABLE", "REFUTED_AS_DUPLICATE"):
            vulnerable_attacks.append(atk)
        adversary[atk] = {
            "outcome": effective_outcome,
            "counter_evidence_ids": ev_ids,
            "note": item.get("note", ""),
        }

    open_challenges = [i["id"] for i in novelty_issues if i.get("status") in ("OPEN", "REOPENED")]
    checked_layers = sum(1 for v in layers.values() if v["status"] != "UNCHECKED")

    dossier = {
        "schema": SCHEMA_NOVELTY_DOSSIER,
        "at": utc_now_iso(),
        "project_id": project_id,
        "target_claim_id": target_claim_id,
        "statement": claim["statement"],
        "layers": layers,
        "checked_layers_count": checked_layers,
        "ungrounded_layers": ungrounded_layers,
        "adversarial_checks": adversary,
        "adversarial_survived_count": survived_attacks,
        "adversarial_vulnerable": vulnerable_attacks,
        "linked_literature_count": len(linked_lit),
        "verified_literature_count": len(verified_linked_ids),
        "linked_literature": [
            {
                "id": e["id"],
                "citation": e.get("source_citation", ""),
                "verification_status": e.get("verification_status", "UNCHECKED"),
                "summary": e.get("summary", ""),
            }
            for e in linked_lit
        ],
        "open_novelty_challenges": open_challenges,
        "unsearched_scope": unsearched_scope or [
            "Non-English literature, unpublished working papers, and paywalled full texts not directly inspected."
        ],
        "boundary": (
            "Novelty claims are accepted only when grounded in verified primary literature and "
            "tested against the 6-attack Novelty Adversary checklist; no search proves absolute global originality."
        ),
    }
    if out_file is not None:
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(json.dumps(dossier, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log_capability(store.home, "resovo_novelty_dossier", "ok", detail=f"{project_id}:{target_claim_id}")
    return dossier


def record_go_no_go(
    store: ResearchStore,
    project_id: str,
    opportunity_id: str,
    decision: str,
    *,
    actor_name: str,
    rationale: str,
    actor_type: str = "HUMAN_SIGNED",
) -> Dict[str, Any]:
    """Record a Go/No-Go decision on a candidate research opportunity."""
    dec = decision.upper()
    if dec not in GO_NO_GO_DECISIONS:
        raise ValueError(f"Invalid decision '{dec}'. Choose from {GO_NO_GO_DECISIONS}.")
    opp = store.get_primitive(project_id, "claim", opportunity_id)
    if opp is None:
        raise KeyError(f"Unknown opportunity claim: {opportunity_id}")

    j = Judgment(
        id=make_id("JDG"),
        project_id=project_id,
        actor_type=actor_type,
        actor_name=actor_name,
        decision_type="go_no_go",
        summary=f"Opportunity {opportunity_id}: {dec}",
        rationale=rationale,
        target_ids=[opportunity_id],
        outcome=dec,
        human_contribution_level="H3" if actor_type == "HUMAN_SIGNED" else "N/A",
    )
    j_rec = store.put_primitive("judgment", j.to_dict())

    if dec == "STOP":
        updated = dict(opp)
        updated["status"] = "REFUTED"
        updated["lifecycle_scope"] = "rejected_history"
        updated["version"] = int(updated.get("version", 1)) + 1
        updated["recorded_at"] = utc_now_iso()
        store.put_primitive("claim", updated)

    return {"judgment": j_rec, "decision": dec, "opportunity_id": opportunity_id}


def record_voi_calibration(
    store: ResearchStore,
    project_id: str,
    *,
    recommended_action: str,
    predicted_voi: str,
    realized_outcome: str,
    uncertainty_reduced: bool,
    cost_saved_or_spent: str = "",
    lesson_for_next_decision: str = "",
    actor_name: str = "researcher",
    actor_type: str = "AI_PROPOSED",
    target_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Record post-hoc VOI calibration feedback: Decision -> Execution -> Outcome -> Calibration (RES-313)."""
    outcome_label = "CALIBRATED_POSITIVE_VOI" if uncertainty_reduced else "CALIBRATED_LOW_OR_NEGATIVE_VOI"
    summary = f"VOI Calibration ({outcome_label}): {recommended_action[:100]}"
    rationale = (
        f"predicted_voi={predicted_voi} | realized_outcome={realized_outcome} | "
        f"cost={cost_saved_or_spent or 'unlogged'} | lesson={lesson_for_next_decision or 'none'}"
    )
    j = Judgment(
        id=make_id("JDG"),
        project_id=project_id,
        actor_type=actor_type,
        actor_name=actor_name,
        decision_type="voi_calibration",
        summary=summary,
        rationale=rationale,
        target_ids=list(target_ids or []),
        outcome=outcome_label,
        human_contribution_level="H3" if actor_type == "HUMAN_SIGNED" else "N/A",
    )
    saved = store.put_primitive("judgment", j.to_dict())
    log_capability(store.home, "resovo_voi_calibration", "ok", detail=f"{project_id}:{outcome_label}")
    return {"judgment": saved, "outcome": outcome_label, "uncertainty_reduced": uncertainty_reduced}
