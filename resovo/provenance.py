"""Human Contribution Provenance Ledger (V1.2 §5.4).

Explicitly separates three distinct scientific accountability questions:
1. **Author Defense**: Does the human author understand the manuscript?
2. **Independent Verification**: Did a human or independent implementation
   verify the derivations, proofs, and experiments?
3. **Contribution Provenance**: What substantive original scientific
   contributions did the human make *during* the research process (problem
   discovery, rejecting AI candidate theories, proposing causal mechanisms,
   finding counterexamples, revising boundaries) vs. AI assistance?
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .schemas import Judgment, Link, make_id
from .store import ResearchStore

SCHEMA_CONTRIBUTION_LEDGER = "resovo.contribution-ledger/1"

CONTRIBUTION_KINDS = (
    "problem_discovery",
    "anomaly_identification",
    "theory_rejection",
    "causal_mechanism_proposal",
    "formalization_assist",
    "counterexample_discovery",
    "boundary_revision",
    "experimental_design",
    "independent_verification",
    "prose_drafting",
)

SUBSTANTIVE_ORIGINAL_KINDS = frozenset(
    {
        "problem_discovery",
        "anomaly_identification",
        "theory_rejection",
        "causal_mechanism_proposal",
        "counterexample_discovery",
        "boundary_revision",
        "experimental_design",
    }
)


def record_contribution_step(
    store: ResearchStore,
    project_id: str,
    *,
    contributor_type: str,
    contributor_name: str,
    contribution_kind: str,
    summary: str,
    target_ids: Optional[List[str]] = None,
    source_evidence_ids: Optional[List[str]] = None,
    artifact_refs: Optional[List[str]] = None,
    rationale: str = "",
    human_contribution_level: str = "N/A",
    confirmation_channel: str = "cli_confirmed",
    approval_receipt: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Record a chronological human-or-AI research contribution step bound to real objects (RES-212)."""
    if contribution_kind not in CONTRIBUTION_KINDS:
        raise ValueError(
            f"Invalid contribution_kind '{contribution_kind}'. Choose from {CONTRIBUTION_KINDS}."
        )
    if contributor_type == "HUMAN_SIGNED" and confirmation_channel == "mcp_agent":
        raise PermissionError(
            "MCP agents cannot self-record HUMAN_SIGNED contribution steps; "
            "record AI steps with actor_type='AI_PROPOSED' or submit a PENDING_HUMAN_APPROVAL proposal."
        )
    level = human_contribution_level
    if contributor_type == "HUMAN_SIGNED" and level == "N/A":
        level = "H3" if contribution_kind in SUBSTANTIVE_ORIGINAL_KINDS else "H2"

    # RES-212: Validate bound source evidence & artifact references exist in project
    ev_map = store.get_latest_map(project_id, "evidence")
    art_map = store.get_latest_map(project_id, "artifact")
    claim_map = store.get_latest_map(project_id, "claim")
    bound_ev_ids = list(source_evidence_ids or [])
    bound_art_ids = list(artifact_refs or [])
    for eid in bound_ev_ids:
        if eid not in ev_map:
            raise KeyError(f"Unknown source_evidence_id for contribution provenance: {eid}")
    artifact_hashes: List[str] = []
    for aid in bound_art_ids:
        if aid not in art_map:
            raise KeyError(f"Unknown artifact_ref for contribution provenance: {aid}")
        artifact_hashes.append(art_map[aid]["sha256"])

    targets = list(target_ids or [])
    target_versions: Dict[str, Any] = {
        "contribution_kind": contribution_kind,
        "source_evidence_ids": bound_ev_ids,
        "artifact_refs": bound_art_ids,
    }
    for tid in targets:
        if tid in claim_map:
            target_versions[tid] = int(claim_map[tid].get("version", 1))
        elif tid in art_map:
            target_versions[tid] = {"version": int(art_map[tid].get("version", 1)), "sha256": art_map[tid]["sha256"]}
            artifact_hashes.append(art_map[tid]["sha256"])

    j = Judgment(
        id=make_id("CTR"),
        project_id=project_id,
        actor_type=contributor_type,
        actor_name=contributor_name,
        decision_type="contribution_attestation",
        summary=f"[{contribution_kind}] {summary}",
        rationale=rationale or f"contribution_kind={contribution_kind}",
        target_ids=list(dict.fromkeys(targets + bound_ev_ids + bound_art_ids)),
        target_versions=target_versions,
        artifact_hashes=list(dict.fromkeys(artifact_hashes)),
        outcome="APPROVED" if contributor_type == "HUMAN_SIGNED" else "RECORDED",
        human_contribution_level=level,
        confirmation_channel=confirmation_channel,
    )
    payload = j.to_dict()
    if contributor_type == "HUMAN_SIGNED":
        if not isinstance(approval_receipt, dict):
            raise PermissionError("Human contribution provenance requires an external approval receipt")
        payload["approval_receipt"] = dict(approval_receipt)
    saved = store.put_primitive("judgment", payload)

    created_links: List[str] = []
    for tid in targets:
        lk = Link(
            id=make_id("LNK"),
            project_id=project_id,
            source_id=tid,
            target_id=saved["id"],
            relation="contributed_by",
            confidence="registered_deterministic",
            note=f"Contribution provenance: {contribution_kind} ({contributor_type})",
        )
        store.put_primitive("link", lk.to_dict())
        created_links.append(lk.id)

    log_capability(
        store.home,
        "resovo_contribution_step",
        "ok",
        detail=f"{project_id}:{contribution_kind}:{contributor_type}",
    )
    return {"contribution": saved, "links": created_links}


def _extract_kind(judgment: Dict[str, Any]) -> str:
    tv = judgment.get("target_versions") or {}
    if isinstance(tv, dict) and tv.get("contribution_kind") in CONTRIBUTION_KINDS:
        return str(tv["contribution_kind"])
    summary = str(judgment.get("summary", ""))
    for k in CONTRIBUTION_KINDS:
        if summary.startswith(f"[{k}]"):
            return k
    return "unspecified"


def build_contribution_provenance_report(store: ResearchStore, project_id: str) -> Dict[str, Any]:
    """Assemble the 3-axis Accountability & Contribution Provenance Report."""
    judgments = store.list_primitives(project_id, "judgment")
    evidence = store.list_primitives(project_id, "evidence")

    approved_human = [
        j
        for j in judgments
        if j.get("actor_type") == "HUMAN_SIGNED"
        and j.get("outcome") not in ("PENDING_HUMAN_APPROVAL", "REJECTED")
        and j.get("confirmation_channel") != "mcp_agent"
    ]
    external_reviews = [
        j
        for j in judgments
        if j.get("actor_type") == "EXTERNAL_REVIEWED"
        and j.get("outcome") not in ("PENDING_HUMAN_APPROVAL", "REJECTED")
    ]

    # Axis 1: Author Defense (understanding)
    defense_records = [j for j in approved_human if j.get("decision_type") == "author_defense"]

    # Axis 2: Independent Verification
    verif_judgments = [
        j for j in (approved_human + external_reviews) if j.get("decision_type") == "claim_verification"
    ]
    independent_receipts = [
        e
        for e in evidence
        if e.get("lifecycle_scope", "active") == "active"
        and e.get("verification_status") == "PASS"
        and (
            (e.get("independence") or {}).get("implementation") not in ("same_codebase", "unknown", "")
            or (e.get("independence") or {}).get("reviewer") not in ("machine_runner", "none", "")
        )
    ]

    # Axis 3: Chronological Contribution Provenance Ledger
    lineage: List[Dict[str, Any]] = []
    human_substantive: List[Dict[str, Any]] = []
    ai_steps: List[Dict[str, Any]] = []
    for j in sorted(judgments, key=lambda x: x.get("occurred_at", "")):
        if j.get("decision_type") != "contribution_attestation":
            continue
        if j.get("outcome") in ("PENDING_HUMAN_APPROVAL", "REJECTED"):
            continue
        kind = _extract_kind(j)
        entry = {
            "id": j["id"],
            "at": j.get("occurred_at", ""),
            "actor_type": j["actor_type"],
            "actor_name": j["actor_name"],
            "contribution_kind": kind,
            "human_contribution_level": j.get("human_contribution_level", "N/A"),
            "summary": j["summary"],
            "target_ids": j.get("target_ids", []),
        }
        lineage.append(entry)
        if j["actor_type"] == "HUMAN_SIGNED" and kind in SUBSTANTIVE_ORIGINAL_KINDS:
            human_substantive.append(entry)
        elif j["actor_type"] == "AI_PROPOSED":
            ai_steps.append(entry)

    # Misattribution risk: passing Author Defense alone does NOT prove substantive originality!
    defense_without_provenance = bool(defense_records) and not bool(human_substantive)
    provenance_status = (
        "SUBSTANTIVE_HUMAN_PROVENANCE_RECORDED"
        if human_substantive
        else ("DEFENSE_ONLY_NO_ORIGINAL_PROVENANCE" if defense_without_provenance else "UNCAPTURED_OR_PENDING")
    )

    return {
        "schema": SCHEMA_CONTRIBUTION_LEDGER,
        "at": utc_now_iso(),
        "project_id": project_id,
        "axes": {
            "author_defense": {
                "status": "PASS" if defense_records else "UNCHECKED",
                "count": len(defense_records),
                "judgment_ids": [j["id"] for j in defense_records],
                "question": "Does the human author understand the paper's claims, proofs, and limits?",
            },
            "independent_verification": {
                "status": "PASS" if (verif_judgments or independent_receipts) else "UNCHECKED",
                "judgment_count": len(verif_judgments),
                "independent_evidence_count": len(independent_receipts),
                "question": "Were derivations and experiments independently verified?",
            },
            "contribution_provenance": {
                "status": provenance_status,
                "substantive_human_steps": len(human_substantive),
                "ai_assisted_steps": len(ai_steps),
                "total_lineage_steps": len(lineage),
                "defense_without_provenance_warning": defense_without_provenance,
                "question": "What substantive original scientific contributions came from the human during research?",
            },
        },
        "lineage": lineage,
        "boundary": (
            "Passing Author Defense shows comprehension but does not establish original authorship; "
            "record substantive human contributions incrementally during research."
        ),
    }
