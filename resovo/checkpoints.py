"""Immutable Scientific Checkpoints & Inter-Version State Diff (RES-101 / RES-102).

A Scientific Checkpoint freezes the complete scientific state of a project at a
point in time with a canonical SHA-256 content digest, stored append-only in
``projects/<project_id>/checkpoints.jsonl``. Comparing two checkpoints (or a
baseline checkpoint against live state) enables true non-compensatory
inter-version Delta Q measurement instead of mistaking old static evidence for
new progress.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .capability_log import log_capability, utc_now_iso
from .file_lock import file_lock
from .schemas import SCHEMA_CHECKPOINT, make_id
from .store import ResearchStore, _append_jsonl, _read_jsonl


def _canonical_sha256(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _checkpoints_path(store: ResearchStore, project_id: str) -> Path:
    return store.project_dir(project_id) / "checkpoints.jsonl"


def build_live_snapshot(
    store: ResearchStore,
    project_id: str,
    *,
    gate_report: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a deterministic snapshot of the project's current scientific state."""
    const = store.get_constitution(project_id)
    artifacts = store.list_primitives(project_id, "artifact")
    claims = store.list_primitives(project_id, "claim")
    evidence = store.list_primitives(project_id, "evidence")
    issues = store.list_primitives(project_id, "issue")
    judgments = store.list_primitives(project_id, "judgment")
    links = store.list_primitives(project_id, "link")

    if gate_report is None:
        from .gate import evaluate_gate

        gate_report = evaluate_gate(store, project_id, scope="submission_ready")

    snap: Dict[str, Any] = {
        "constitution": {
            "version": int(const.get("version", 1)),
            "approved_by": const.get("approved_by", "HUMAN_PENDING"),
            "target_venue": const.get("target_venue", ""),
            "objectives_count": len(const.get("scientific_objectives", [])),
            "non_goals_count": len(const.get("non_goals", [])),
        },
        "artifacts": {
            a["id"]: {
                "rel_path": a.get("rel_path", ""),
                "role": a.get("role", ""),
                "version": int(a.get("version", 1)),
                "sha256": a.get("sha256", ""),
                "lifecycle_scope": a.get("lifecycle_scope", "active"),
            }
            for a in sorted(artifacts, key=lambda x: x["id"])
        },
        "claims": {
            c["id"]: {
                "claim_type": c.get("claim_type", ""),
                "status": c.get("status", "PROPOSED"),
                "version": int(c.get("version", 1)),
                "statement": c.get("statement", ""),
                "scope": c.get("scope", ""),
                "conditions": list(c.get("conditions", [])),
                "limitations": list(c.get("limitations", [])),
                "origin_actor": c.get("origin_actor", "AI_PROPOSED"),
                "lifecycle_scope": c.get("lifecycle_scope", "active"),
            }
            for c in sorted(claims, key=lambda x: x["id"])
        },
        "evidence": {
            e["id"]: {
                "evidence_class": e.get("evidence_class", ""),
                "verification_status": e.get("verification_status", "UNCHECKED"),
                "version": int(e.get("version", 1)),
                "lifecycle_scope": e.get("lifecycle_scope", "active"),
                "source_citation": e.get("source_citation", ""),
                "independence": dict(e.get("independence", {})),
            }
            for e in sorted(evidence, key=lambda x: x["id"])
        },
        "issues": {
            i["id"]: {
                "issue_type": i.get("issue_type", ""),
                "severity": i.get("severity", "major"),
                "status": i.get("status", "OPEN"),
                "resolution_stage": i.get("resolution_stage", "NONE"),
                "version": int(i.get("version", 1)),
                "affected_ids": list(i.get("affected_ids", [])),
                "closure_receipt_ids": list(i.get("closure_receipt_ids", [])),
            }
            for i in sorted(issues, key=lambda x: x["id"])
        },
        "judgments": {
            j["id"]: {
                "actor_type": j.get("actor_type", ""),
                "actor_name": j.get("actor_name", ""),
                "decision_type": j.get("decision_type", ""),
                "outcome": j.get("outcome", "RECORDED"),
                "human_contribution_level": j.get("human_contribution_level", "N/A"),
                "confirmation_channel": j.get("confirmation_channel", "kernel_api"),
                "target_ids": list(j.get("target_ids", [])),
                "artifact_hashes": list(j.get("artifact_hashes", [])),
            }
            for j in sorted(judgments, key=lambda x: x["id"])
        },
        "links": [
            {
                "id": lk["id"],
                "source_id": lk["source_id"],
                "target_id": lk["target_id"],
                "relation": lk["relation"],
                "confidence": lk.get("confidence", "registered_deterministic"),
            }
            for lk in sorted(links, key=lambda x: x["id"])
        ],
        "gate_summary": {
            "scope": gate_report.get("scope", "submission_ready"),
            "release_state": gate_report.get("release_state", "HOLD"),
            "verdict": gate_report.get("verdict", "UNPROVEN"),
            "blocker_count": int(gate_report.get("blocker_count", 0)),
        },
    }
    return snap


def create_checkpoint(
    store: ResearchStore,
    project_id: str,
    *,
    label: str = "",
    note: str = "",
) -> Dict[str, Any]:
    """Create and persist an immutable Scientific Checkpoint."""
    store.get_project(project_id)
    existing = list_checkpoints(store, project_id)
    if label:
        for cp in existing:
            if cp.get("label") == label:
                raise ValueError(f"Checkpoint label '{label}' already exists and is immutable.")

    state = build_live_snapshot(store, project_id)
    created_at = utc_now_iso()
    cp_id = make_id("CHK")
    final_label = label or f"v{len(existing) + 1}"
    digest_basis = {
        "project_id": project_id,
        "label": final_label,
        "created_at": created_at,
        "state": state,
    }
    checkpoint = {
        "schema": SCHEMA_CHECKPOINT,
        "id": cp_id,
        "project_id": project_id,
        "sequence": len(existing) + 1,
        "label": final_label,
        "note": note,
        "created_at": created_at,
        "content_sha256": _canonical_sha256(digest_basis),
        "state": state,
    }
    with file_lock(store.home / ".resovo.lock"):
        _append_jsonl(_checkpoints_path(store, project_id), checkpoint)
        store._append_event(
            project_id,
            "checkpoint_created",
            {
                "checkpoint_id": cp_id,
                "label": checkpoint["label"],
                "content_sha256": checkpoint["content_sha256"][:16],
            },
        )
    log_capability(
        store.home,
        "resovo_checkpoint_create",
        "ok",
        detail=f"{project_id}:{cp_id}({checkpoint['label']})",
    )
    return checkpoint


def list_checkpoints(store: ResearchStore, project_id: str) -> List[Dict[str, Any]]:
    """Return all recorded immutable checkpoints for ``project_id`` in creation order."""
    store.get_project(project_id)
    return _read_jsonl(_checkpoints_path(store, project_id))


def get_checkpoint(store: ResearchStore, project_id: str, ref: str) -> Dict[str, Any]:
    """Lookup checkpoint by ID, label, or special aliases ``latest`` / ``previous``."""
    cps = list_checkpoints(store, project_id)
    if not cps:
        raise KeyError(f"No checkpoints recorded for project '{project_id}'.")
    if ref == "latest":
        return cps[-1]
    if ref == "previous":
        if len(cps) < 2:
            raise KeyError(f"Fewer than 2 checkpoints recorded for project '{project_id}'.")
        return cps[-2]
    for cp in cps:
        if cp.get("id") == ref or cp.get("label") == ref:
            return cp
    raise KeyError(f"Unknown checkpoint '{ref}' in project '{project_id}'.")


def verify_checkpoint_integrity(checkpoint: Dict[str, Any]) -> bool:
    """Verify a checkpoint's content_sha256 matches its canonical state payload."""
    basis = {
        "project_id": checkpoint.get("project_id", ""),
        "label": checkpoint.get("label", ""),
        "created_at": checkpoint.get("created_at", ""),
        "state": checkpoint.get("state", {}),
    }
    return checkpoint.get("content_sha256") == _canonical_sha256(basis)


def diff_snapshots(from_state: Dict[str, Any], to_state: Dict[str, Any]) -> Dict[str, Any]:
    """Compute structured scientific state deltas between two snapshots (RES-102)."""
    old_claims = from_state.get("claims", {})
    new_claims = to_state.get("claims", {})
    old_ev = from_state.get("evidence", {})
    new_ev = to_state.get("evidence", {})
    old_iss = from_state.get("issues", {})
    new_iss = to_state.get("issues", {})
    old_jdg = from_state.get("judgments", {})
    new_jdg = to_state.get("judgments", {})
    old_art = from_state.get("artifacts", {})
    new_art = to_state.get("artifacts", {})

    supported_states = {"OBSERVED", "SUPPORTED", "VERIFIED"}
    theory_types = {"theorem", "assumption", "boundary"}

    claims_added: List[str] = []
    claims_removed: List[str] = []
    claims_newly_verified_or_supported: List[str] = []
    theory_claims_newly_verified: List[str] = []
    theory_boundaries_refined: List[str] = []
    claims_newly_degraded: List[str] = []
    claims_status_transitions: List[Dict[str, Any]] = []

    for cid, nc in new_claims.items():
        if nc.get("lifecycle_scope", "active") != "active":
            continue
        oc = old_claims.get(cid)
        if oc is None:
            claims_added.append(cid)
            if nc["status"] in supported_states:
                claims_newly_verified_or_supported.append(cid)
                if nc["claim_type"] in theory_types:
                    theory_claims_newly_verified.append(cid)
            if nc["status"] in ("EXPIRED", "REFUTED", "CONTESTED"):
                claims_newly_degraded.append(cid)
            continue

        if oc["status"] != nc["status"]:
            claims_status_transitions.append(
                {"claim_id": cid, "from": oc["status"], "to": nc["status"]}
            )
            if nc["status"] in supported_states and oc["status"] not in supported_states:
                claims_newly_verified_or_supported.append(cid)
                if nc["claim_type"] in theory_types:
                    theory_claims_newly_verified.append(cid)
            elif nc["status"] == "VERIFIED" and oc["status"] in ("OBSERVED", "SUPPORTED"):
                claims_newly_verified_or_supported.append(cid)
                if nc["claim_type"] in theory_types:
                    theory_claims_newly_verified.append(cid)
            if nc["status"] in ("EXPIRED", "REFUTED", "CONTESTED") and oc["status"] not in (
                "EXPIRED",
                "REFUTED",
                "CONTESTED",
            ):
                claims_newly_degraded.append(cid)

        # Boundary / assumptions / conditions refinement on active theory claims
        if nc["claim_type"] in theory_types and nc["status"] in supported_states:
            if (
                nc.get("conditions") != oc.get("conditions")
                or nc.get("scope") != oc.get("scope")
                or nc.get("limitations") != oc.get("limitations")
            ):
                theory_boundaries_refined.append(cid)

    for cid, oc in old_claims.items():
        if oc.get("lifecycle_scope", "active") == "active" and cid not in new_claims:
            claims_removed.append(cid)

    # Evidence deltas (active only for positive advancement; newly failed/expired on active)
    lit_newly_verified: List[str] = []
    evidence_newly_passed: List[str] = []
    receipts_newly_passed: List[str] = []
    receipts_newly_failed_or_expired: List[str] = []

    for eid, ne in new_ev.items():
        if ne.get("lifecycle_scope", "active") != "active":
            continue
        oe = old_ev.get(eid)
        old_st = oe.get("verification_status") if oe else None
        new_st = ne.get("verification_status")
        eclass = ne.get("evidence_class")
        if new_st == "PASS" and old_st != "PASS":
            if eclass == "literature_primary":
                lit_newly_verified.append(eid)
            elif eclass == "run_receipt":
                receipts_newly_passed.append(eid)
            else:
                evidence_newly_passed.append(eid)
        if eclass == "run_receipt" and new_st in ("FAIL", "EXPIRED") and old_st not in ("FAIL", "EXPIRED"):
            receipts_newly_failed_or_expired.append(eid)

    # Issue deltas
    issues_opened: List[Dict[str, str]] = []
    issues_reopened: List[Dict[str, str]] = []
    issues_resolved: List[Dict[str, str]] = []
    for iid, ni in new_iss.items():
        oi = old_iss.get(iid)
        info = {"id": iid, "issue_type": ni["issue_type"], "severity": ni["severity"]}
        if oi is None:
            if ni["status"] in ("OPEN", "REOPENED"):
                issues_opened.append(info)
            elif ni["status"] == "RESOLVED":
                issues_resolved.append(info)
            continue
        if oi["status"] != ni["status"]:
            if ni["status"] == "RESOLVED":
                issues_resolved.append(info)
            elif ni["status"] == "REOPENED":
                issues_reopened.append(info)
            elif ni["status"] == "OPEN":
                issues_opened.append(info)

    # Human & external judgment deltas
    new_human_judgments: List[str] = []
    new_external_reviews: List[str] = []
    for jid, nj in new_jdg.items():
        if jid in old_jdg:
            continue
        if nj.get("outcome") in ("PENDING_HUMAN_APPROVAL", "REJECTED"):
            continue
        if nj.get("actor_type") == "HUMAN_SIGNED":
            new_human_judgments.append(jid)
        elif nj.get("actor_type") == "EXTERNAL_REVIEWED":
            new_external_reviews.append(jid)

    # Artifact hash changes
    artifacts_changed: List[Dict[str, Any]] = []
    for aid, na in new_art.items():
        oa = old_art.get(aid)
        if oa is None:
            artifacts_changed.append({"artifact_id": aid, "rel_path": na["rel_path"], "change": "added"})
        elif oa.get("sha256") != na.get("sha256"):
            artifacts_changed.append(
                {
                    "artifact_id": aid,
                    "rel_path": na["rel_path"],
                    "change": "modified",
                    "from_version": oa.get("version", 1),
                    "to_version": na.get("version", 1),
                }
            )

    old_gate = from_state.get("gate_summary", {})
    new_gate = to_state.get("gate_summary", {})
    blocker_delta = int(new_gate.get("blocker_count", 0)) - int(old_gate.get("blocker_count", 0))

    return {
        "claims_added": claims_added,
        "claims_removed": claims_removed,
        "claims_status_transitions": claims_status_transitions,
        "claims_newly_verified_or_supported": claims_newly_verified_or_supported,
        "theory_claims_newly_verified": theory_claims_newly_verified,
        "theory_boundaries_refined": theory_boundaries_refined,
        "claims_newly_degraded": claims_newly_degraded,
        "lit_newly_verified": lit_newly_verified,
        "evidence_newly_passed": evidence_newly_passed,
        "receipts_newly_passed": receipts_newly_passed,
        "receipts_newly_failed_or_expired": receipts_newly_failed_or_expired,
        "issues_opened": issues_opened,
        "issues_reopened": issues_reopened,
        "issues_resolved": issues_resolved,
        "new_human_judgments": new_human_judgments,
        "new_external_reviews": new_external_reviews,
        "artifacts_changed": artifacts_changed,
        "gate_blocker_delta": blocker_delta,
        "gate_from": old_gate,
        "gate_to": new_gate,
    }
