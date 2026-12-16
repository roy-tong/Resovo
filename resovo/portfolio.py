"""Personal Research Lab Portfolio & Cross-Paper Overlap Detection (V0.3).

Aggregates all projects inside ``RESOVO_HOME`` and inspects cross-paper
overlaps across registered artifacts (exact SHA-256 fixture/data sharing),
primary citations, and core claims to prevent accidental duplicate submission
or undisclosed data reuse.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Set

from .capability_log import log_capability, utc_now_iso
from .gate import evaluate_gate
from .store import ResearchStore

SCHEMA_PORTFOLIO_REPORT = "resovo.portfolio-report/1"


def _norm_tokens(text: str) -> Set[str]:
    return {w for w in re.findall(r"[a-zA-Z0-9_\u4e00-\u9fff]{3,}", text.lower())}


def portfolio_overview(store: ResearchStore) -> Dict[str, Any]:
    """Summarize health, readiness, and cross-paper overlaps across all projects."""
    projects = store.list_projects()
    summaries: List[Dict[str, Any]] = []

    for meta in projects:
        pid = meta["project_id"]
        const = store.get_constitution(pid)
        claims = store.list_primitives(pid, "claim")
        issues = store.list_primitives(pid, "issue")
        judgments = store.list_primitives(pid, "judgment")
        gate = evaluate_gate(store, pid, scope="submission_ready")

        open_crit = sum(
            1
            for i in issues
            if i.get("status") in ("OPEN", "REOPENED") and i.get("severity") == "critical"
        )
        expired_clm = sum(1 for c in claims if c.get("status") == "EXPIRED")
        human_jdg = sum(1 for j in judgments if j.get("actor_type") == "HUMAN_SIGNED")

        summaries.append(
            {
                "project_id": pid,
                "title": meta["title"],
                "target_venue": const.get("target_venue", ""),
                "constitution_approved": const.get("approved_by") != "HUMAN_PENDING",
                "claims_count": len(claims),
                "expired_claims": expired_clm,
                "open_critical_issues": open_crit,
                "human_judgments": human_jdg,
                "submission_gate_state": gate["release_state"],
                "submission_gate_verdict": gate["verdict"],
                "blocker_count": gate["blocker_count"],
            }
        )

    overlaps = check_cross_paper_overlap(store)
    report = {
        "schema": SCHEMA_PORTFOLIO_REPORT,
        "at": utc_now_iso(),
        "project_count": len(summaries),
        "projects": summaries,
        "cross_paper_overlap": overlaps,
        "boundary": "Portfolio overlap detection inspects registered artifacts and claims; unindexed local files are outside coverage.",
    }
    log_capability(store.home, "resovo_portfolio_overview", "ok", detail=f"projects={len(summaries)}")
    return report


def check_cross_paper_overlap(
    store: ResearchStore,
    *,
    claim_jaccard_threshold: float = 0.55,
) -> Dict[str, Any]:
    """Detect shared non-archive artifact hashes and high-overlap claims across projects."""
    projects = [m["project_id"] for m in store.list_projects()]
    # 1. Shared non-archive artifact hashes (potential dataset/manuscript leakage)
    hash_to_projects: Dict[str, List[Dict[str, str]]] = {}
    for pid in projects:
        for art in store.list_primitives(pid, "artifact"):
            if art.get("role") == "archive_snapshot":
                continue
            hash_to_projects.setdefault(art["sha256"], []).append(
                {"project_id": pid, "rel_path": art["rel_path"], "role": art["role"]}
            )

    shared_artifacts = [
        {"sha256": h[:16], "occurrences": occs}
        for h, occs in hash_to_projects.items()
        if len({o["project_id"] for o in occs}) > 1
    ]

    # 2. High-overlap claims across distinct projects
    project_claims = {
        pid: store.list_primitives(pid, "claim") for pid in projects
    }
    similar_claims: List[Dict[str, Any]] = []
    for i, pid_a in enumerate(projects):
        for pid_b in projects[i + 1 :]:
            for ca in project_claims[pid_a]:
                ta = _norm_tokens(ca.get("statement", ""))
                if len(ta) < 4:
                    continue
                for cb in project_claims[pid_b]:
                    tb = _norm_tokens(cb.get("statement", ""))
                    if len(tb) < 4:
                        continue
                    jacc = len(ta & tb) / float(len(ta | tb))
                    if jacc >= claim_jaccard_threshold:
                        similar_claims.append(
                            {
                                "project_a": pid_a,
                                "claim_a": ca["id"],
                                "project_b": pid_b,
                                "claim_b": cb["id"],
                                "jaccard": round(jacc, 3),
                            }
                        )

    return {
        "shared_active_artifacts": shared_artifacts,
        "similar_claims": similar_claims,
        "zero_active_artifact_overlap": len(shared_artifacts) == 0,
    }
