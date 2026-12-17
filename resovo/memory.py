"""Personal Research Memory, Failure-Route Reuse & Cross-Session Handoff (RES-219 / RES-220).

Projects Resovo's typed 7-primitive graph into seven durable memory views so new
sessions, upgraded foundation models, or sibling papers never repeat solved
verifications or previously refuted dead-end mechanisms:

1. ``problem_memory``    — research questions, opportunities, active bottlenecks
2. ``theory_memory``     — hypotheses, theorems, assumptions, boundaries
3. ``failure_memory``    — refuted claims, rejected_history routes, STOP decisions,
                           counterexamples, failed exploratory experiments
4. ``experiment_memory`` — passing L2 receipts (do not waste time re-running when
                           inputs are unchanged) vs failed/expired runs
5. ``literature_memory`` — primary-verified vs unchecked references
6. ``author_memory``     — human-originated contributions & signoffs
7. ``decision_memory``   — Go/No-Go decisions, pivots, constitution amendments
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from .checkpoints import list_checkpoints
from .schemas import SCHEMA_RESEARCH_MEMORY, SCHEMA_SESSION_HANDOFF, utc_now_iso
from .store import ResearchStore


def extract_failure_memory(store: ResearchStore, project_id: str) -> Dict[str, Any]:
    """Extract structured failure routes & avoidance warnings for one project (RES-219)."""
    claims = store.list_primitives(project_id, "claim")
    issues = store.list_primitives(project_id, "issue")
    evidence = store.list_primitives(project_id, "evidence")
    judgments = store.list_primitives(project_id, "judgment")

    refuted_or_rejected_claims = [
        {
            "id": c["id"],
            "claim_type": c.get("claim_type"),
            "status": c.get("status"),
            "lifecycle_scope": c.get("lifecycle_scope", "active"),
            "statement": c.get("statement", ""),
            "limitations": c.get("limitations", []),
        }
        for c in claims
        if c.get("status") == "REFUTED" or c.get("lifecycle_scope") == "rejected_history"
    ]

    counterexample_issues = [
        {
            "id": i["id"],
            "issue_type": i.get("issue_type"),
            "severity": i.get("severity"),
            "status": i.get("status"),
            "title": i.get("title", ""),
            "affected_ids": i.get("affected_ids", []),
        }
        for i in issues
        if i.get("issue_type") in ("counterexample", "novelty_challenge", "theory_gap")
    ]

    stopped_decisions = [
        {
            "id": j["id"],
            "decision_type": j.get("decision_type"),
            "actor_name": j.get("actor_name", ""),
            "summary": j.get("summary", ""),
            "rationale": j.get("rationale", ""),
            "target_ids": j.get("target_ids", []),
            "updated_at": j.get("updated_at", ""),
        }
        for j in judgments
        if j.get("decision_type") == "go_no_go"
        and any(tok in str(j.get("summary", "")).upper() for tok in ("STOP", "NO-GO", "NO_GO", "NARROW", "REJECT"))
    ]

    failed_explorations = [
        {
            "id": e["id"],
            "evidence_class": e.get("evidence_class"),
            "lifecycle_scope": e.get("lifecycle_scope", "active"),
            "verification_status": e.get("verification_status"),
            "summary": e.get("summary", ""),
        }
        for e in evidence
        if e.get("verification_status") == "FAIL"
        and e.get("lifecycle_scope") in ("exploratory", "rejected_history", "superseded")
    ]

    avoidance_warnings: List[str] = []
    for c in refuted_or_rejected_claims:
        avoidance_warnings.append(
            f"Do not re-propose [{c['id']}] ({c['status']}/{c['lifecycle_scope']}): {c['statement'][:140]}"
        )
    for j in stopped_decisions:
        avoidance_warnings.append(
            f"Prior STOP/NARROW decision [{j['id']}]: {j['summary'][:120]} ({j['rationale'][:100]})"
        )
    for i in counterexample_issues:
        if i.get("status") in ("OPEN", "REOPENED"):
            avoidance_warnings.append(
                f"Unresolved {i['issue_type']} [{i['id']}] ({i['severity']}): {i['title'][:120]}"
            )

    return {
        "project_id": project_id,
        "refuted_or_rejected_claims": refuted_or_rejected_claims,
        "counterexample_and_novelty_issues": counterexample_issues,
        "stopped_decisions": stopped_decisions,
        "failed_explorations": failed_explorations,
        "total_failure_records": (
            len(refuted_or_rejected_claims)
            + len(counterexample_issues)
            + len(stopped_decisions)
            + len(failed_explorations)
        ),
        "avoidance_warnings": avoidance_warnings,
    }


def query_cross_project_failures(
    store: ResearchStore,
    *,
    query: str = "",
    exclude_project: str = "",
) -> Dict[str, Any]:
    """Retrieve reusable failure memories across all projects in the personal lab (RES-219)."""
    terms = [t.strip().lower() for t in query.split() if t.strip()]
    matches: List[Dict[str, Any]] = []

    for proj in store.list_projects():
        pid = proj["project_id"]
        if exclude_project and pid == exclude_project:
            continue
        fm = extract_failure_memory(store, pid)
        if fm["total_failure_records"] == 0:
            continue
        if not terms:
            matches.append(fm)
            continue
        blob = " ".join(
            [
                *[c["statement"] for c in fm["refuted_or_rejected_claims"]],
                *[i["title"] for i in fm["counterexample_and_novelty_issues"]],
                *[f"{j['summary']} {j['rationale']}" for j in fm["stopped_decisions"]],
                *[e["summary"] for e in fm["failed_explorations"]],
            ]
        ).lower()
        if any(t in blob for t in terms):
            matches.append(fm)

    return {
        "query": query,
        "projects_matched": len(matches),
        "total_failure_records": sum(m["total_failure_records"] for m in matches),
        "projects": matches,
    }


def build_research_memory(store: ResearchStore, project_id: str) -> Dict[str, Any]:
    """Build the 7-bucket Personal Research Memory projection for a project."""
    meta = store.get_project(project_id)
    claims = store.list_primitives(project_id, "claim")
    evidence = store.list_primitives(project_id, "evidence")
    issues = store.list_primitives(project_id, "issue")
    judgments = store.list_primitives(project_id, "judgment")

    problem_memory = {
        "questions_and_opportunities": [
            {"id": c["id"], "claim_type": c["claim_type"], "status": c["status"], "statement": c["statement"]}
            for c in claims
            if c.get("claim_type") in ("observation", "question", "opportunity")
        ],
        "open_issues": [
            {
                "id": i["id"],
                "severity": i["severity"],
                "issue_type": i["issue_type"],
                "status": i["status"],
                "title": i["title"],
            }
            for i in issues
            if i.get("status") in ("OPEN", "REOPENED")
        ],
    }

    theory_memory = [
        {
            "id": c["id"],
            "claim_type": c["claim_type"],
            "status": c["status"],
            "lifecycle_scope": c.get("lifecycle_scope", "active"),
            "verification_authority": c.get("verification_authority", "PROPOSED"),
            "statement": c["statement"],
            "conditions": c.get("conditions", []),
            "limitations": c.get("limitations", []),
        }
        for c in claims
        if c.get("claim_type") in ("hypothesis", "assumption", "theorem", "boundary")
    ]

    failure_memory = extract_failure_memory(store, project_id)

    experiment_memory = {
        "verified_passing_receipts": [
            {
                "id": e["id"],
                "summary": e.get("summary", ""),
                "command": (
                    " ".join(str(x) for x in (e.get("metadata") or {}).get("command", []))
                    if isinstance((e.get("metadata") or {}).get("command"), list)
                    else str((e.get("metadata") or {}).get("command", e.get("command", "")))
                ),
                "duration_ms": (e.get("metadata") or {}).get("duration_ms", e.get("duration_ms")),
                "inputs": sorted(((e.get("metadata") or {}).get("input_digests") or {}).keys()),
                "outputs": sorted(((e.get("metadata") or {}).get("output_digests") or {}).keys()),
            }
            for e in evidence
            if e.get("evidence_class") == "run_receipt"
            and e.get("verification_status") == "PASS"
            and e.get("lifecycle_scope", "active") == "active"
        ],
        "failed_or_expired_receipts": [
            {
                "id": e["id"],
                "status": e.get("verification_status"),
                "lifecycle_scope": e.get("lifecycle_scope", "active"),
                "summary": e.get("summary", ""),
            }
            for e in evidence
            if e.get("evidence_class") == "run_receipt"
            and e.get("verification_status") in ("FAIL", "EXPIRED")
        ],
    }

    literature_memory = {
        "verified_count": sum(
            1
            for e in evidence
            if e.get("evidence_class") == "literature_primary" and e.get("verification_status") == "PASS"
        ),
        "unchecked_count": sum(
            1
            for e in evidence
            if e.get("evidence_class") == "literature_primary" and e.get("verification_status") == "UNCHECKED"
        ),
        "failed_count": sum(
            1
            for e in evidence
            if e.get("evidence_class") == "literature_primary" and e.get("verification_status") == "FAIL"
        ),
    }

    author_memory = [
        {
            "id": j["id"],
            "decision_type": j.get("decision_type"),
            "actor_type": j.get("actor_type"),
            "actor_name": j.get("actor_name"),
            "summary": j.get("summary", ""),
            "target_ids": j.get("target_ids", []),
            "updated_at": j.get("updated_at", ""),
        }
        for j in judgments
        if j.get("actor_type") == "HUMAN_SIGNED"
    ]

    decision_memory = [
        {
            "id": j["id"],
            "decision_type": j.get("decision_type"),
            "actor_type": j.get("actor_type"),
            "summary": j.get("summary", ""),
            "rationale": j.get("rationale", ""),
            "updated_at": j.get("updated_at", ""),
        }
        for j in judgments
        if j.get("decision_type") in ("go_no_go", "pivot", "constitution_amendment", "signoff")
    ]

    return {
        "schema": SCHEMA_RESEARCH_MEMORY,
        "generated_at": utc_now_iso(),
        "project_id": project_id,
        "title": meta.get("title", project_id),
        "problem_memory": problem_memory,
        "theory_memory": theory_memory,
        "failure_memory": failure_memory,
        "experiment_memory": experiment_memory,
        "literature_memory": literature_memory,
        "author_memory": author_memory,
        "decision_memory": decision_memory,
    }


def build_session_handoff(
    store: ResearchStore,
    project_id: str,
    *,
    include_cross_project_failures: bool = True,
) -> Dict[str, Any]:
    """Generate a compact cross-session / cross-model continuity brief (RES-220).

    Explicitly lists already-verified receipts (do not re-run unless inputs changed),
    open blockers, rejected dead-end mechanisms, and prioritized next actions so a
    fresh session or upgraded model resumes cleanly without repeating completed work.
    """
    memory = build_research_memory(store, project_id)
    checkpoints = list_checkpoints(store, project_id)
    latest_cp = checkpoints[-1] if checkpoints else None
    episodes = store.list_primitives(project_id, "episode")
    active_eps = [ep for ep in episodes if ep.get("status") == "ACTIVE"]

    do_not_repeat_verified = [
        {
            "evidence_id": r["id"],
            "summary": r["summary"],
            "command": r["command"],
            "inputs": r["inputs"],
        }
        for r in memory["experiment_memory"]["verified_passing_receipts"]
    ]

    open_issues = sorted(
        memory["problem_memory"]["open_issues"],
        key=lambda x: {"critical": 0, "major": 1, "minor": 2}.get(x.get("severity", "minor"), 3),
    )

    next_actions: List[str] = []
    if active_eps:
        next_actions.append(
            f"Inspect or finish {len(active_eps)} active episode(s): {[e['id'] for e in active_eps]}"
        )
    for iss in open_issues[:5]:
        next_actions.append(f"Resolve [{iss['severity']}] {iss['id']}: {iss['title']}")
    if memory["literature_memory"]["failed_count"] > 0:
        next_actions.append(
            f"Investigate {memory['literature_memory']['failed_count']} failed literature citation(s)."
        )
    if memory["literature_memory"]["unchecked_count"] > 0:
        next_actions.append(
            f"Primary-source verify remaining {memory['literature_memory']['unchecked_count']} unchecked reference(s)."
        )
    if not memory["author_memory"]:
        next_actions.append("No HUMAN_SIGNED author verification or final signoff recorded yet.")

    cross_failures: Optional[Dict[str, Any]] = None
    if include_cross_project_failures:
        cross_failures = query_cross_project_failures(store, exclude_project=project_id)

    return {
        "schema": SCHEMA_SESSION_HANDOFF,
        "generated_at": utc_now_iso(),
        "project_id": project_id,
        "title": memory["title"],
        "latest_checkpoint": {
            "id": latest_cp["id"],
            "label": latest_cp.get("label", ""),
            "created_at": latest_cp.get("created_at", ""),
        }
        if latest_cp
        else None,
        "active_episodes": [
            {"id": ep["id"], "intent": ep.get("intent"), "goal": ep.get("goal")} for ep in active_eps
        ],
        "already_verified_do_not_repeat": do_not_repeat_verified,
        "open_blockers_prioritized": open_issues,
        "failure_avoidance_warnings": memory["failure_memory"]["avoidance_warnings"],
        "literature_status": memory["literature_memory"],
        "human_signoffs_recorded": len(memory["author_memory"]),
        "recommended_next_actions": next_actions,
        "cross_project_failure_summary": (
            {
                "projects_with_failures": cross_failures["projects_matched"],
                "total_failure_records": cross_failures["total_failure_records"],
                "warnings": [
                    f"[{p['project_id']}] {w}"
                    for p in cross_failures["projects"]
                    for w in p["avoidance_warnings"][:3]
                ][:10],
            }
            if cross_failures
            else None
        ),
    }
