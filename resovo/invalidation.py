"""Typed Dependency Invalidation Engine for Resovo.

Implements V3.0 §6.2 and §12.2:
- Only ``depends_on``, ``computed_from``, and ``verified_against`` auto-propagate
  scientific invalidation (``EXPIRED``).
- ``supported_by`` flags downstream claims for re-evaluation without falsely
  marking them refuted.
- ``aligned_with`` and ``contributed_by`` flag alignment/provenance review.
- ``related_to`` NEVER auto-propagates invalidation.
- Strongly dependent artifacts are marked ``STALE_UPSTREAM`` with an update requirement.
- Distinguishes ``registered_deterministic``, ``inferred_semantic``, and
  ``unknown_scope`` edges so missing links are surfaced rather than hidden.
"""
from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Set, Tuple

from .capability_log import utc_now_iso
from .schemas import INVALIDATING_RELATIONS
from .store import ResearchStore


def propagate_invalidation(
    store: ResearchStore,
    project_id: str,
    changed_ids: List[str],
    *,
    reason: str = "upstream_change",
) -> Dict[str, Any]:
    """Traverse incoming links from ``changed_ids`` and apply typed invalidation."""
    links = store.list_primitives(project_id, "link")
    claims = store.get_latest_map(project_id, "claim")
    evidence = store.get_latest_map(project_id, "evidence")
    artifacts = store.get_latest_map(project_id, "artifact")
    issues = store.get_latest_map(project_id, "issue")

    # Build adjacency: target_id -> list[link] (source depends_on target => target change affects source)
    incoming: Dict[str, List[Dict[str, Any]]] = {}
    for lk in links:
        incoming.setdefault(lk["target_id"], []).append(lk)

    expired_claims: List[str] = []
    expired_evidence: List[str] = []
    stale_artifacts: List[str] = []
    reopened_issues: List[str] = []
    review_flags: List[Dict[str, Any]] = []
    ignored_related: List[str] = []
    inferred_candidates: List[Dict[str, Any]] = []

    visited: Set[str] = set(changed_ids)
    queue: deque[str] = deque(changed_ids)

    while queue:
        current = queue.popleft()
        for lk in incoming.get(current, []):
            src = lk["source_id"]
            rel = lk["relation"]
            conf = lk.get("confidence", "registered_deterministic")

            if rel == "related_to":
                ignored_related.append(src)
                continue

            if conf in ("inferred_semantic", "unknown_scope"):
                inferred_candidates.append(
                    {
                        "link_id": lk["id"],
                        "source_id": src,
                        "target_id": current,
                        "relation": rel,
                        "confidence": conf,
                        "action": "verify_dependency_impact",
                    }
                )
                continue

            if rel in INVALIDATING_RELATIONS:
                mutated = False
                if src in claims and claims[src].get("status") not in ("EXPIRED", "REFUTED"):
                    updated = dict(claims[src])
                    updated["status"] = "EXPIRED"
                    updated["version"] = int(updated.get("version", 1)) + 1
                    updated["recorded_at"] = utc_now_iso()
                    store.put_primitive("claim", updated)
                    claims[src] = updated
                    expired_claims.append(src)
                    mutated = True
                elif src in evidence and evidence[src].get("verification_status") != "EXPIRED":
                    updated = dict(evidence[src])
                    updated["verification_status"] = "EXPIRED"
                    updated["recorded_at"] = utc_now_iso()
                    store.put_primitive("evidence", updated)
                    evidence[src] = updated
                    expired_evidence.append(src)
                    mutated = True
                elif src in artifacts and not (artifacts[src].get("metadata") or {}).get("update_required"):
                    updated = dict(artifacts[src])
                    metadata = dict(updated.get("metadata") or {})
                    metadata.update({"update_required": True, "review_status": "STALE_UPSTREAM", "stale_reason": reason})
                    updated["metadata"] = metadata
                    updated["version"] = int(updated.get("version", 1)) + 1
                    updated["recorded_at"] = utc_now_iso()
                    store.put_primitive("artifact", updated)
                    artifacts[src] = updated
                    stale_artifacts.append(src)
                    mutated = True

                if mutated and src not in visited:
                    visited.add(src)
                    queue.append(src)
            elif rel == "supported_by":
                review_flags.append(
                    {
                        "source_id": src,
                        "target_id": current,
                        "relation": rel,
                        "flag": "reevaluate_support",
                    }
                )
            elif rel == "contradicted_by":
                review_flags.append(
                    {
                        "source_id": src,
                        "target_id": current,
                        "relation": rel,
                        "flag": "contradiction_changed",
                    }
                )
            elif rel == "aligned_with":
                review_flags.append(
                    {
                        "source_id": src,
                        "target_id": current,
                        "relation": rel,
                        "flag": "alignment_recheck_required",
                    }
                )
            elif rel == "contributed_by":
                review_flags.append(
                    {
                        "source_id": src,
                        "target_id": current,
                        "relation": rel,
                        "flag": "contribution_provenance_recheck",
                    }
                )

    # Re-open RESOLVED issues whose affected_ids or closure_receipt_ids were invalidated
    impacted_set = set(changed_ids) | set(expired_claims) | set(expired_evidence) | set(stale_artifacts)
    for iid, iss in issues.items():
        if iss.get("status") != "RESOLVED":
            continue
        affected = set(iss.get("affected_ids", []))
        receipts = set(iss.get("closure_receipt_ids", []))
        if affected & impacted_set or receipts & impacted_set:
            updated = dict(iss)
            updated["status"] = "REOPENED"
            updated["resolution_stage"] = "NONE"
            updated["updated_at"] = utc_now_iso()
            updated["description"] = (
                updated.get("description", "")
                + f"\n[Auto-Reopened] Upstream change ({reason}) impacted {sorted((affected | receipts) & impacted_set)}"
            ).strip()
            store.put_primitive("issue", updated)
            reopened_issues.append(iid)

    # RES-172: coverage. Automatic propagation only follows registered links.
    # A node that names an impacted id in one of its own fields but has no
    # registered link to it is an unregistered dependency: surface it instead
    # of letting it silently keep a stale status.
    registered = {(lk["source_id"], lk["target_id"]) for lk in links}
    unregistered = _find_unregistered_dependents(store, project_id, impacted_set, registered)

    result = {
        "project_id": project_id,
        "changed_ids": changed_ids,
        "reason": reason,
        "expired_claims": expired_claims,
        "expired_evidence": expired_evidence,
        "stale_artifacts": stale_artifacts,
        "reopened_issues": reopened_issues,
        "review_flags": review_flags,
        "inferred_candidates": inferred_candidates,
        "ignored_related": ignored_related,
        "unregistered_dependencies": unregistered,
        "coverage": {
            "status": "partial" if unregistered or inferred_candidates else "complete",
            "impacted_ids": len(impacted_set),
            "nodes_reached_by_registered_edges": len(visited),
            "inferred_edges_pending_review": len(inferred_candidates),
            "unregistered_dependencies": len(unregistered),
            "boundary": (
                "complete means every dependent naming an impacted id is reachable through a "
                "registered deterministic link; partial lists what still needs a human or agent "
                "to register or clear"
            ),
        },
    }
    store._append_event(project_id, "invalidation_propagated", result)
    return result


#: Fields on each primitive kind that name other nodes without a Link record.
_REFERENCE_FIELDS = {
    "evidence": [("artifact_refs", "list"), ("metadata.claim_ids", "list"), ("metadata.issue_ids", "list")],
    "issue": [("affected_ids", "list"), ("closure_receipt_ids", "list")],
    "judgment": [("target_ids", "list")],
    "claim": [("metadata.artifact_ids", "list")],
}


def _referenced_ids(record: Dict[str, Any], field: str) -> List[str]:
    if field.startswith("metadata."):
        container = (record.get("metadata") or {}).get(field.split(".", 1)[1])
    else:
        container = record.get(field)
    if not isinstance(container, list):
        return []
    return [str(x) for x in container if isinstance(x, str) and x.strip()]


def _find_unregistered_dependents(
    store: ResearchStore,
    project_id: str,
    impacted: Set[str],
    registered: Set[Tuple[str, str]],
) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    seen = set()
    for kind, fields in _REFERENCE_FIELDS.items():
        for node_id, record in store.get_latest_map(project_id, kind).items():
            if node_id in impacted:
                continue
            for field, _ in fields:
                hits = sorted(set(_referenced_ids(record, field)) & impacted)
                if not hits:
                    continue
                linked = all((node_id, hit) in registered for hit in hits)
                key = (node_id, field)
                if linked or key in seen:
                    continue
                seen.add(key)
                found.append(
                    {
                        "node_id": node_id,
                        "kind": kind,
                        "field": field,
                        "referenced_ids": hits,
                        "current_status": str(record.get("status") or record.get("verification_status") or ""),
                        "action": "register_dependency_or_confirm_independent",
                    }
                )
    return found
