"""Research Economics Module (V3.0 §12).

Maintains non-double-counted cost ledgers alongside verified scientific value
ledgers so independent researchers detect diminishing marginal research
progress (e.g., repeated prose iterations without closing scientific issues).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .store import ResearchStore

SCHEMA_ECONOMICS_REPORT = "resovo.economics-report/1"
EXECUTION_USAGE_SCHEMA = "ovo.execution-usage/1"


def _read_cost_events(store: ResearchStore, project_id: Optional[str] = None) -> List[Dict[str, Any]]:
    path = store.home / "cost_events.jsonl"
    if not path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        row = json.loads(s)
        if project_id is None or row.get("project_id") == project_id:
            out.append(row)
    return out


def build_economics_report(
    store: ResearchStore,
    project_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute cost ledger, value ledger, and marginal progress metrics."""
    events = _read_cost_events(store, project_id=project_id)
    target_projects = [project_id] if project_id else [m["project_id"] for m in store.list_projects()]

    # Cost ledger (single primary category per event -> zero double-counting)
    cost_by_category: Dict[str, Dict[str, Any]] = {}
    total_usd = 0.0
    total_human_min = 0.0
    total_tokens_in = 0
    total_tokens_out = 0
    rework_events = 0
    rework_usd = 0.0

    for ev in events:
        cat = ev.get("category", "unknown")
        bucket = cost_by_category.setdefault(
            cat, {"events": 0, "usd_estimate": 0.0, "human_minutes": 0.0, "tokens_in": 0, "tokens_out": 0}
        )
        usd = float(ev.get("usd_estimate") or 0.0)
        hmin = float(ev.get("human_minutes") or 0.0)
        tin = int(ev.get("tokens_in") or 0)
        tout = int(ev.get("tokens_out") or 0)
        bucket["events"] += 1
        bucket["usd_estimate"] = round(bucket["usd_estimate"] + usd, 4)
        bucket["human_minutes"] = round(bucket["human_minutes"] + hmin, 2)
        bucket["tokens_in"] += tin
        bucket["tokens_out"] += tout

        total_usd += usd
        total_human_min += hmin
        total_tokens_in += tin
        total_tokens_out += tout
        if ev.get("is_rework") or cat == "rework":
            rework_events += 1
            rework_usd += usd

    # Value ledger across target project(s)
    total_claims = 0
    verified_claims = 0
    falsified_hypotheses = 0
    passing_receipts = 0
    resolved_issues = 0
    open_verification_debt = 0
    human_judgments = 0

    for pid in target_projects:
        claims = store.list_primitives(pid, "claim")
        evidence = store.list_primitives(pid, "evidence")
        issues = store.list_primitives(pid, "issue")
        judgments = store.list_primitives(pid, "judgment")

        total_claims += len(claims)
        verified_claims += sum(1 for c in claims if c.get("status") in ("VERIFIED", "SUPPORTED", "OBSERVED"))
        falsified_hypotheses += sum(
            1 for c in claims if c.get("claim_type") == "hypothesis" and c.get("status") == "REFUTED"
        )
        passing_receipts += sum(
            1
            for e in evidence
            if e.get("evidence_class") == "run_receipt" and e.get("verification_status") == "PASS"
        )
        resolved_issues += sum(1 for i in issues if i.get("status") == "RESOLVED")
        open_verification_debt += sum(
            1 for i in issues if i.get("status") in ("OPEN", "REOPENED")
        ) + sum(1 for c in claims if c.get("status") == "EXPIRED")
        human_judgments += sum(1 for j in judgments if j.get("actor_type") == "HUMAN_SIGNED")

    accepted_outcomes = verified_claims + resolved_issues + falsified_hypotheses
    claim_coverage = round(verified_claims / total_claims, 3) if total_claims else None
    rework_ratio = round(rework_events / len(events), 3) if events else 0.0
    human_min_per_outcome = (
        round(total_human_min / accepted_outcomes, 2) if accepted_outcomes else None
    )
    usd_per_outcome = round(total_usd / accepted_outcomes, 4) if accepted_outcomes else None

    if rework_ratio >= 0.4 and resolved_issues == 0:
        marginal_signal = "DIMINISHING_RETURNS_HIGH_REWORK"
    elif accepted_outcomes > 0:
        marginal_signal = "POSITIVE_VERIFIED_OUTPUT"
    else:
        marginal_signal = "NO_ACCEPTED_OUTCOMES_YET"

    report = {
        "schema": SCHEMA_ECONOMICS_REPORT,
        "at": utc_now_iso(),
        "scope_project_id": project_id or "ALL_PROJECTS",
        "cost_ledger": {
            "total_events": len(events),
            "total_usd_estimate": round(total_usd, 4),
            "total_human_minutes": round(total_human_min, 2),
            "total_tokens_in": total_tokens_in,
            "total_tokens_out": total_tokens_out,
            "rework_events": rework_events,
            "rework_usd_estimate": round(rework_usd, 4),
            "by_category": cost_by_category,
        },
        "value_ledger": {
            "claims_total": total_claims,
            "verified_or_supported_claims": verified_claims,
            "falsified_hypotheses": falsified_hypotheses,
            "passing_run_receipts": passing_receipts,
            "resolved_issues": resolved_issues,
            "human_judgments": human_judgments,
            "accepted_outcomes_total": accepted_outcomes,
        },
        "metrics": {
            "verified_core_claim_coverage": claim_coverage,
            "verification_debt": open_verification_debt,
            "rework_event_ratio": rework_ratio,
            "human_minutes_per_accepted_outcome": human_min_per_outcome,
            "usd_per_accepted_outcome": usd_per_outcome,
            "marginal_progress_signal": marginal_signal,
        },
        "boundary": "Unlogged off-system effort or unpriced local runs remain uncollected and are not estimated by heuristics.",
    }
    log_capability(store.home, "resovo_economics_report", "ok", detail=marginal_signal)
    return report


def _usage_key(prefix: str, *parts: Any) -> str:
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]
    return "%s:%s" % (prefix, digest)


def export_execution_usage_records(store: ResearchStore, project_id: str) -> List[Dict[str, Any]]:
    """Project Resovo's receipts and cost events into ``ovo.execution-usage/1`` records (CORE-175).

    Quantities only: wall time and tokens carry no price, every record is
    ``financialized: false``, and Resovo's own gate is recorded as product
    acceptance ``pending`` so a consumer (Verovo) never mistakes it for buyer
    verification. Receipts become one record per execution; cost events that
    carry tokens become one record each, keyed by content so re-exporting is
    idempotent.
    """
    records: List[Dict[str, Any]] = []
    task_id = "resovo:%s" % project_id
    for ev_id, ev in store.get_latest_map(project_id, "evidence").items():
        if ev.get("evidence_class") != "run_receipt":
            continue
        meta = ev.get("metadata") or {}
        duration_ms = int(meta.get("duration_ms") or 0)
        recorded_at = str(ev.get("recorded_at") or utc_now_iso())
        try:
            completed = datetime.fromisoformat(recorded_at)
        except ValueError:
            completed = datetime.now().astimezone()
        started = completed - timedelta(milliseconds=duration_ms)
        exit_code = meta.get("exit_code")
        succeeded = exit_code == 0 and str(ev.get("verification_status") or "") == "PASS"
        command = meta.get("command") or []
        records.append(
            {
                "schema": EXECUTION_USAGE_SCHEMA,
                "usage_id": _usage_key("resovo-receipt", project_id, ev_id),
                "task_id": task_id,
                "run_id": "resovo-episode:%s" % (meta.get("episode_id") or ev_id),
                "step_id": "receipt:%s" % (str(command[0]) if isinstance(command, list) and command else "command"),
                "product": "resovo",
                "occurred_at": recorded_at,
                "provider": {
                    "provider_ref": "local-execution",
                    "capability_id": "resovo.receipt-run",
                },
                "resources": {"wall_seconds": round(duration_ms / 1000.0, 3)},
                "attempts": {"count": 1, "retries": 0, "failures": 0 if succeeded else 1},
                "timing": {"started_at": started.isoformat(), "completed_at": completed.isoformat()},
                "outcome": {"status": "succeeded" if succeeded else "failed", "acceptance_state": "pending"},
                "financialized": False,
                "cost_refs": [],
                "evidence_refs": ["resovo-evidence:%s" % ev_id],
            }
        )

    for event in _read_cost_events(store, project_id=project_id):
        tokens_in = int(event.get("tokens_in") or 0)
        tokens_out = int(event.get("tokens_out") or 0)
        if not (tokens_in or tokens_out):
            continue
        at = str(event.get("at") or utc_now_iso())
        provider_ref = str(event.get("model") or "unspecified-model")
        episode_id = str(event.get("episode_id") or "").strip()
        if episode_id:
            run_id = _usage_key("resovo-episode", project_id, episode_id, provider_ref)
        else:
            run_id = _usage_key(
                "resovo-episode", project_id, "unscoped", at, event.get("category"),
                event.get("activity"), provider_ref, tokens_in, tokens_out,
            )
        records.append(
            {
                "schema": EXECUTION_USAGE_SCHEMA,
                "usage_id": _usage_key(
                    "resovo-cost", project_id, event.get("at"), event.get("category"),
                    event.get("activity"), event.get("model"), tokens_in, tokens_out,
                ),
                "task_id": task_id,
                "run_id": run_id,
                "step_id": "cost:%s" % (event.get("activity") or event.get("category") or "unknown"),
                "product": "resovo",
                "occurred_at": at,
                "provider": {
                    "provider_ref": provider_ref,
                    "capability_id": "resovo.cost-event:%s" % (event.get("category") or "unknown"),
                },
                # Token counts are the measured quantity here; wall time is not
                # captured for a cost event, so the required field is 0 and the
                # gap is named rather than filled with human minutes.
                "resources": {
                    "wall_seconds": 0.0,
                    "tokens_in": tokens_in,
                    "tokens_out": tokens_out,
                },
                "quantity_notes": {"wall_seconds": "not measured for resovo.cost-event/1"},
                "attempts": {"count": 1, "retries": 1 if event.get("is_rework") else 0, "failures": 0},
                "outcome": {"status": "succeeded", "acceptance_state": "pending"},
                "financialized": False,
                "cost_refs": [],
                "evidence_refs": ["resovo-cost-event:%s" % event.get("at")],
            }
        )
    return records
