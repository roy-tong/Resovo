"""Shared claim support, verification receipt and withdrawal trust rules (F-AUTH-01).

Pure functions over primitive dictionaries so store writes, fact-pack export,
progress views and offline consumers evaluate the exact same canonical digests.
No environment variable relaxes these rules; RESOVO_AGENT_MODE only tightens.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

PLACEHOLDER_TOKENS = {
    "",
    "unspecified",
    "unspecified_scope",
    "unspecified scope",
    "placeholder",
    "todo",
    "tbd",
    "n/a",
    "na",
    "none",
    "-",
}

SUPPORT_LINK_RELATIONS = ("supported_by", "verified_against")
INDEPENDENT_EVIDENCE_AUTHORITIES = (
    "MACHINE_CHECKED",
    "INDEPENDENTLY_CHECKED",
    "HUMAN_ACCEPTED",
    "EXTERNAL_REVIEWED",
)
VERIFIED_JUDGMENT_ACTORS = ("HUMAN_SIGNED", "EXTERNAL_REVIEWED")


class ClaimTransitionError(PermissionError, ValueError):
    """A claim status transition lacks required evidence or independent receipt."""


def canonical_sha256(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def with_record_digest(record: Mapping[str, Any]) -> Dict[str, Any]:
    body = {k: v for k, v in record.items() if k != "record_sha256"}
    out = dict(body)
    out["record_sha256"] = canonical_sha256(body)
    return out


def verify_record_digest(record: Mapping[str, Any]) -> bool:
    expected = record.get("record_sha256")
    if not isinstance(expected, str) or not expected:
        return False
    return expected == canonical_sha256({k: v for k, v in record.items() if k != "record_sha256"})


def is_placeholder_text(value: Any) -> bool:
    if value is None:
        return True
    return str(value).strip().lower() in PLACEHOLDER_TOKENS


def claim_statement_digest(
    statement: Any,
    scope: Any,
    conditions: Optional[Iterable[Any]] = None,
    limitations: Optional[Iterable[Any]] = None,
) -> str:
    return canonical_sha256(
        {
            "statement": str(statement or "").strip(),
            "scope": str(scope or "").strip(),
            "conditions": [str(c) for c in (conditions or [])],
            "limitations": [str(x) for x in (limitations or [])],
        }
    )


def record_statement_digest(claim: Mapping[str, Any]) -> str:
    return claim_statement_digest(
        claim.get("statement"),
        claim.get("scope"),
        claim.get("conditions"),
        claim.get("limitations"),
    )


def fact_statement_digest(fact: Mapping[str, Any]) -> str:
    return claim_statement_digest(
        fact.get("claim"),
        fact.get("scope"),
        fact.get("conditions"),
        fact.get("limitations"),
    )


def _valid_evidence_row(
    ev: Mapping[str, Any],
    project_id: str,
    *,
    require_runner_or_checked: bool = False,
) -> bool:
    if ev.get("project_id") != project_id:
        return False
    if ev.get("lifecycle_scope", "active") != "active":
        return False
    if ev.get("capture_status", "CAPTURED") != "CAPTURED":
        return False
    if ev.get("verification_status") != "PASS":
        return False
    if is_placeholder_text(ev.get("summary")):
        return False
    auth = str(ev.get("verification_authority") or "EVIDENCE_ATTACHED")
    if auth == "PROPOSED":
        return False
    is_runner = (
        ev.get("evidence_class") == "run_receipt"
        and ev.get("verification_method") == "resovo_receipt_runner"
    )
    if require_runner_or_checked and not is_runner and auth not in INDEPENDENT_EVIDENCE_AUTHORITIES:
        return False
    return True


def is_grounded_run_receipt(ev: Mapping[str, Any]) -> bool:
    if not (
        ev.get("evidence_class") == "run_receipt"
        and ev.get("verification_method") == "resovo_receipt_runner"
        and ev.get("verification_status") == "PASS"
    ):
        return False
    meta = ev.get("metadata") or {}
    if meta.get("exit_code") != 0 or meta.get("timed_out"):
        return False
    if meta.get("missing_inputs") or meta.get("missing_outputs") or meta.get("stale_outputs"):
        return False
    return bool(meta.get("input_digests"))


def is_independent_judgment_for_claim(
    jdg: Mapping[str, Any],
    claim_id: str,
    claim_version: Optional[int] = None,
) -> bool:
    if jdg.get("actor_type") not in VERIFIED_JUDGMENT_ACTORS:
        return False
    if jdg.get("outcome") in ("PENDING_HUMAN_APPROVAL", "REJECTED"):
        return False
    if jdg.get("confirmation_channel") == "mcp_agent":
        return False
    if not str(jdg.get("approval_receipt_sha256") or "").strip():
        return False
    if claim_id not in (jdg.get("target_ids") or []):
        return False
    versions = jdg.get("target_versions") or {}
    if claim_version is not None and claim_id in versions:
        allowed = {int(claim_version), max(1, int(claim_version) - 1)}
        try:
            if int(versions[claim_id]) not in allowed:
                return False
        except (TypeError, ValueError):
            return False
    return True


def evaluate_claim_support_data(
    claim: Mapping[str, Any],
    *,
    project_id: str,
    evidence_by_id: Mapping[str, Mapping[str, Any]],
    links: Iterable[Mapping[str, Any]],
    judgments: Optional[Iterable[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Evaluate SUPPORTED/VERIFIED eligibility purely from current graph records."""
    claim_id = str(claim.get("id") or "")
    stmt_digest = record_statement_digest(claim)
    scope_ok = not is_placeholder_text(claim.get("scope"))
    limitations = [str(x) for x in (claim.get("limitations") or []) if str(x).strip()]
    reasons: List[str] = []
    if not scope_ok:
        reasons.append("claim scope is missing or placeholder")
    if not limitations:
        reasons.append("claim limitations are required so downstream cannot over-generalize")

    supporting_ev: Dict[str, Dict[str, Any]] = {}
    support_links: List[Dict[str, Any]] = []
    independent_receipts: Dict[str, Dict[str, Any]] = {}

    for lk in links:
        if lk.get("source_id") != claim_id or lk.get("target_id") not in evidence_by_id:
            continue
        rel = lk.get("relation")
        if rel not in SUPPORT_LINK_RELATIONS:
            continue
        if lk.get("confidence", "registered_deterministic") != "registered_deterministic":
            reasons.append(f"link {lk.get('id')} uses non-deterministic confidence")
            continue
        if lk.get("claim_digest") != stmt_digest:
            reasons.append(f"link {lk.get('id')} is not bound to current claim content digest")
            continue
        ev = evidence_by_id[lk["target_id"]]
        if not _valid_evidence_row(ev, project_id):
            reasons.append(f"evidence {ev.get('id')} is not active PASS CAPTURED evidence in this project")
            continue
        supporting_ev[ev["id"]] = dict(ev)
        support_links.append(with_record_digest(dict(lk)))
        if rel == "verified_against" and is_grounded_run_receipt(ev):
            if ev.get("verification_authority") == "INDEPENDENTLY_CHECKED" or is_grounded_run_receipt(ev):
                independent_receipts[ev["id"]] = dict(ev)

    # Human / external verification receipts bound to this claim version.
    for jdg in judgments or []:
        if is_independent_judgment_for_claim(jdg, claim_id, int(claim.get("version", 1))):
            independent_receipts[jdg["id"]] = dict(jdg)

    if not supporting_ev:
        reasons.append("no non-empty valid evidence linked by supported_by/verified_against at current claim digest")

    can_supported = scope_ok and bool(limitations) and bool(supporting_ev)
    can_verified = can_supported and bool(independent_receipts)

    derived_authority = str(claim.get("verification_authority") or "PROPOSED")
    if independent_receipts:
        has_human = any(r.get("schema", "").endswith("judgment/1") or "actor_type" in r for r in independent_receipts.values())
        if any(r.get("actor_type") == "EXTERNAL_REVIEWED" for r in independent_receipts.values()):
            derived_authority = "EXTERNAL_REVIEWED"
        elif has_human:
            derived_authority = "HUMAN_ACCEPTED"
        else:
            derived_authority = "INDEPENDENTLY_CHECKED"
    elif supporting_ev:
        derived_authority = (
            "INDEPENDENTLY_CHECKED"
            if any(ev.get("verification_authority") == "INDEPENDENTLY_CHECKED" for ev in supporting_ev.values())
            else "MACHINE_CHECKED"
        )
    else:
        derived_authority = "PROPOSED"

    return {
        "can_supported": can_supported,
        "can_verified": can_verified,
        "reasons": reasons,
        "statement_digest": stmt_digest,
        "supporting_evidence": list(supporting_ev.values()),
        "support_links": support_links,
        "verification_receipts": list(independent_receipts.values()),
        "derived_authority": derived_authority,
    }


def evaluate_store_claim(store: Any, project_id: str, claim: Mapping[str, Any]) -> Dict[str, Any]:
    return evaluate_claim_support_data(
        claim,
        project_id=project_id,
        evidence_by_id=store.get_latest_map(project_id, "evidence"),
        links=store.list_primitives(project_id, "link"),
        judgments=store.list_primitives(project_id, "judgment"),
    )


def find_authorized_withdrawal(
    claim: Mapping[str, Any],
    judgments: Iterable[Mapping[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Return an approved human/external judgment authorizing retraction, if any."""
    claim_id = str(claim.get("id") or "")
    eligible_state = (
        claim.get("status") in ("REFUTED", "EXPIRED")
        or claim.get("lifecycle_scope", "active") in ("superseded", "rejected_history")
    )
    if not eligible_state:
        return None
    candidates = [j for j in judgments if is_independent_judgment_for_claim(j, claim_id)]
    if not candidates:
        return None
    jdg = sorted(candidates, key=lambda j: str(j.get("occurred_at") or j.get("recorded_at") or ""))[-1]
    return with_record_digest(dict(jdg))


__all__ = [
    "ClaimTransitionError",
    "canonical_sha256",
    "with_record_digest",
    "verify_record_digest",
    "is_placeholder_text",
    "claim_statement_digest",
    "record_statement_digest",
    "fact_statement_digest",
    "is_grounded_run_receipt",
    "is_independent_judgment_for_claim",
    "evaluate_claim_support_data",
    "evaluate_store_claim",
    "find_authorized_withdrawal",
]
