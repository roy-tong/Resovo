"""Typed Dependency Invalidation Engine for Resovo.

Implements V3.0 §6.2 and §12.2:
- Only ``depends_on``, ``computed_from``, and ``verified_against`` auto-propagate
  scientific invalidation (``EXPIRED``).
- ``supported_by`` flags downstream claims for re-evaluation without falsely
  marking them refuted.
- ``aligned_with`` and ``contributed_by`` flag alignment/provenance review.
- ``related_to`` NEVER auto-propagates invalidation.
- Distinguishes ``registered_deterministic``, ``inferred_semantic``, and
  ``unknown_scope`` edges so missing links are surfaced rather than hidden.
"""
from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Set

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
    issues = store.get_latest_map(project_id, "issue")

    # Build adjacency: target_id -> list[link] (source depends_on target => target change affects source)
    incoming: Dict[str, List[Dict[str, Any]]] = {}
    for lk in links:
        incoming.setdefault(lk["target_id"], []).append(lk)

    expired_claims: List[str] = []
    expired_evidence: List[str] = []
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
    impacted_set = set(changed_ids) | set(expired_claims) | set(expired_evidence)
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

    result = {
        "project_id": project_id,
        "changed_ids": changed_ids,
        "reason": reason,
        "expired_claims": expired_claims,
        "expired_evidence": expired_evidence,
        "reopened_issues": reopened_issues,
        "review_flags": review_flags,
        "inferred_candidates": inferred_candidates,
        "ignored_related": ignored_related,
    }
    store._append_event(project_id, "invalidation_propagated", result)
    return result
