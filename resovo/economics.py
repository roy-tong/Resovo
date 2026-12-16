"""Research Economics Module (V3.0 §12).

Maintains non-double-counted cost ledgers alongside verified scientific value
ledgers so independent researchers detect diminishing marginal research
progress (e.g., repeated prose iterations without closing scientific issues).
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .store import ResearchStore

SCHEMA_ECONOMICS_REPORT = "resovo.economics-report/1"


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
