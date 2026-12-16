"""Research Discovery, 7-Layer Novelty Dossier & Minimum Viable Research (MVR).

Implements V3.0 §5 and §16:
- 8-dimension Research Opportunity screening (non-compensatory: preserves every
  dimension rather than collapsing to a single fake score).
- 7-layer Novelty Dossier (N1 Concept .. N7 Evidence) grounded in registered
  competing literature and explicit unsearched boundaries.
- Minimum Viable Research (MVR) plan + Go / No-Go human decision logging.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .schemas import Claim, Issue, Judgment, Link, make_id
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

GO_NO_GO_DECISIONS = ("PROCEED", "NARROW", "MERGE", "PAUSE", "STOP")


def register_opportunity(
    store: ResearchStore,
    project_id: str,
    statement: str,
    *,
    dimensions: Optional[Dict[str, str]] = None,
    mvr_plan: Optional[List[str]] = None,
    origin_actor: str = "AI_PROPOSED",
    scope: str = "",
) -> Dict[str, Any]:
    """Register a candidate research opportunity and evaluate 8 value dimensions."""
    eval_dims: Dict[str, str] = {}
    for d in VALUE_DIMENSIONS:
        val = (dimensions or {}).get(d, "UNKNOWN").upper()
        if val not in DIMENSION_RATINGS:
            raise ValueError(f"Invalid rating '{val}' for dimension '{d}'. Use {DIMENSION_RATINGS}.")
        eval_dims[d] = val

    opp = Claim(
        id=make_id("OPP"),
        project_id=project_id,
        claim_type="opportunity",
        statement=statement,
        status="PROPOSED",
        scope=scope or "candidate_research_opportunity",
        conditions=mvr_plan or ["Define falsifiable Minimum Viable Research (MVR) test before full drafting."],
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
        "dimensions": eval_dims,
        "weak_dimensions": weak_dims,
        "unknown_dimensions": unknown_dims,
        "mvr_plan": opp.conditions,
        "recommendation": recommendation,
        "boundary": "Non-compensatory screening; requires human Go/No-Go judgment and MVR execution.",
    }
    log_capability(store.home, "resovo_discover_opportunity", "ok", detail=f"{project_id}:{opp.id}")
    return {"opportunity": record, "dossier": dossier}


def build_novelty_dossier(
    store: ResearchStore,
    project_id: str,
    target_claim_id: str,
    *,
    layer_assessments: Optional[Dict[str, Dict[str, Any]]] = None,
    unsearched_scope: Optional[List[str]] = None,
    out_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Assemble a 7-layer Novelty Dossier grounded in registered competing literature."""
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
    novelty_issues = [
        i
        for i in issues
        if i.get("issue_type") == "novelty_challenge"
        and (not i.get("affected_ids") or target_claim_id in i.get("affected_ids", []))
    ]

    layers: Dict[str, Dict[str, Any]] = {}
    for layer in NOVELTY_LAYERS:
        provided = (layer_assessments or {}).get(layer, {})
        layers[layer] = {
            "status": provided.get("status", "UNCHECKED"),
            "closest_prior_art": provided.get("closest_prior_art", []),
            "claimed_delta": provided.get("claimed_delta", ""),
            "overlap_risk": provided.get("overlap_risk", "UNKNOWN"),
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
        "linked_literature_count": len(linked_lit),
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
        "boundary": "No search system can prove absolute global originality; this dossier documents checked competitors, deltas, and remaining unknowns.",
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
        updated["version"] = int(updated.get("version", 1)) + 1
        updated["recorded_at"] = utc_now_iso()
        store.put_primitive("claim", updated)

    return {"judgment": j_rec, "decision": dec, "opportunity_id": opportunity_id}
