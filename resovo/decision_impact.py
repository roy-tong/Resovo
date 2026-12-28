"""Turn versioned external period evidence into scoped research decision impacts."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Optional, Tuple

from .capability_log import utc_now_iso
from .episodes import enforce_episode_guard
from .invalidation import propagate_invalidation
from .schemas import Evidence
from .store import ResearchStore

SCHEMA = "resovo.decision-impact/1"


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def period_evidence_id(period_id: str) -> str:
    if not period_id.strip():
        raise ValueError("period evidence requires a stable plan_id or period_id")
    return "EVID-PERIOD-" + _digest(period_id.strip())[:16].upper()


def _source(document: Dict[str, Any]) -> Tuple[str, str, str, str, str]:
    schema = str(document.get("schema") or "")
    if schema == "adovo.attribution-ledger/1":
        return (
            str(document.get("period_id") or document.get("plan_id") or ""),
            str(document.get("ledger_id") or ""),
            str(document.get("supersedes_ledger_id") or ""),
            schema,
            "adovo",
        )
    if schema == "verovo.period-recalculation/1":
        return (
            str(document.get("period_id") or document.get("current_ledger_id") or ""),
            str(document.get("current_ledger_id") or ""),
            str(document.get("previous_ledger_id") or ""),
            schema,
            "verovo",
        )
    raise ValueError("expected adovo.attribution-ledger/1 or verovo.period-recalculation/1")


def _series_key(document: Dict[str, Any], period_id: str) -> str:
    account_id = str(document.get("account_id") or document.get("mandate_id") or "")
    if not account_id:
        return period_id
    return json.dumps({
        "account_id": account_id,
        "period_id": period_id,
        "currency": str(document.get("currency") or ""),
        "minor_unit": document.get("minor_unit", 2),
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _business_projection(document: Dict[str, Any]) -> Dict[str, Any]:
    if document.get("schema") == "adovo.attribution-ledger/1":
        fields = (
            "plan_id", "period_id", "account_id", "currency", "as_of_date", "cohort_state",
            "summary", "rows", "by_pain", "order_lines", "reconciliation_issues",
        )
        return {field: document.get(field) for field in fields}
    fields = (
        "period_id", "account_id", "minor_unit", "currency", "financial_recalculation",
        "previous_financial_recalculation", "settlement_eligibility", "delivery_acceptance",
        "comparability", "order_changes", "profit_delta_minor", "requires_resettlement",
        "recommendation_withdrawal_required",
    )
    return {field: document.get(field) for field in fields}


def _revision(document: Dict[str, Any]) -> Optional[int]:
    value = document.get("ledger_revision", document.get("revision"))
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def ingest_period_change(
    store: ResearchStore,
    project_id: str,
    document: Dict[str, Any],
    *,
    episode_id: Optional[str] = None,
    required_permission: Optional[str] = None,
) -> Dict[str, Any]:
    """Apply only a valid newer business revision; replay and stale input never rewrite current evidence."""
    enforce_episode_guard(store, project_id, episode_id, action="period_evidence_change", required_permission=required_permission)
    period_id, current_ref, previous_ref, source_schema, source_product = _source(document)
    series_key = _series_key(document, period_id)
    evidence_id = period_evidence_id(series_key)
    current_digest = _digest(_business_projection(document))
    current_revision = _revision(document)
    previous = store.get_primitive(project_id, "evidence", evidence_id)
    previous_metadata = dict((previous or {}).get("metadata") or {})
    previous_digest = str(previous_metadata.get("source_digest") or "")
    previous_revision = previous_metadata.get("source_revision")
    impact_id = "IMP-" + _digest({"project": project_id, "period": period_id, "digest": current_digest})[:20].upper()
    base = {
        "schema": SCHEMA,
        "impact_id": impact_id,
        "project_id": project_id,
        "period_id": period_id,
        "series_key": series_key,
        "evidence_id": evidence_id,
        "source": {
            "product": source_product,
            "schema": source_schema,
            "source_ref": current_ref,
            "previous_ref": previous_ref,
            "source_digest": current_digest,
            "previous_digest": previous_digest,
        },
        "changed": False,
        "recommendation_withdrawal_required": False,
        "created_at": utc_now_iso(),
    }

    def noop(reason: str, *, partial: bool = False, stale: bool = False) -> Dict[str, Any]:
        base.update({
            "expired_claims": [],
            "expired_evidence": [],
            "stale_artifacts": [],
            "reopened_issues": [],
            "review_flags": [],
            "unchanged_claims": sorted(store.get_latest_map(project_id, "claim")),
            "coverage": {"status": "partial" if partial else "complete", "reason": reason},
            "stale_ignored": stale,
        })
        return base

    if previous and current_digest == previous_digest:
        return noop("identical_replay")
    if current_revision is None or previous and not isinstance(previous_revision, int):
        return noop("revision_missing", partial=True, stale=True)
    if previous:
        if current_revision < previous_revision:
            return noop("stale_revision_ignored", stale=True)
        if current_revision == previous_revision:
            return noop("revision_conflict", partial=True, stale=True)
        if current_revision != previous_revision + 1:
            return noop("missing_intermediate_revision", partial=True, stale=True)
        old_ref = str(previous_metadata.get("source_ref") or "")
        if current_revision > 1 and not previous_ref:
            return noop("parent_revision_missing", partial=True, stale=True)
        if previous_ref and old_ref and previous_ref != old_ref:
            return noop("parent_revision_mismatch", partial=True, stale=True)

    base["changed"] = True
    evidence = Evidence(
        id=evidence_id,
        project_id=project_id,
        evidence_class="primary_empirical",
        summary="Period evidence revision %s" % current_ref,
        artifact_refs=[current_ref] if current_ref else [],
        verification_method="external_period_record",
        verification_status="UNCHECKED",
        verification_scope="Only the supplied period revision and its declared calculations.",
        verification_authority="EVIDENCE_ATTACHED",
        limitations=["External product evidence does not constitute buyer acceptance.", "Only registered deterministic dependencies propagate automatically."],
        source_citation="%s:%s" % (source_schema, current_ref),
        version=int((previous or {}).get("version") or 0) + 1,
        metadata={
            "period_id": period_id,
            "series_key": series_key,
            "source_schema": source_schema,
            "source_digest": current_digest,
            "previous_digest": previous_digest,
            "source_ref": current_ref,
            "previous_ref": previous_ref,
            "source_revision": current_revision,
        },
    ).to_dict()
    store.put_primitive("evidence", evidence)
    invalidation = propagate_invalidation(store, project_id, [evidence_id], reason="period_evidence_changed:%s" % current_ref) if previous else {
        "expired_claims": [],
        "expired_evidence": [],
        "stale_artifacts": [],
        "reopened_issues": [],
        "review_flags": [],
        "inferred_candidates": [],
        "unregistered_dependencies": [],
        "coverage": {"status": "complete", "reason": "initial_period_capture"},
    }
    impacted = set(invalidation["expired_claims"])
    unchanged = sorted(
        claim_id for claim_id, claim in store.get_latest_map(project_id, "claim").items()
        if claim_id not in impacted and claim.get("status") not in ("EXPIRED", "REFUTED")
    )
    base.update(invalidation)
    base["unchanged_claims"] = unchanged
    base["affected_decision_ids"] = sorted(impacted | {str(item.get("source_id")) for item in invalidation.get("review_flags", [])})
    base["recommendation_withdrawal_required"] = bool(
        previous and (
            impacted
            or invalidation.get("stale_artifacts")
            or invalidation.get("review_flags")
            or document.get("recommendation_withdrawal_required") is True
        )
    )
    store._append_event(project_id, "period_decision_impact", base)
    return base
