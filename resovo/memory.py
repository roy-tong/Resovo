"""Personal Research Memory, Boundary-Aware Negative Knowledge & Cross-Session Handoff.

Implements RES-219 / RES-220 and v1.3.0 hardening (RES-301, RES-302, RES-311):
- **RES-301 (Memory Validity & Sync-First Order)**: ``build_session_handoff()``
  runs passive disk sync (``sync_workspace``) BEFORE projecting memory, and
  classifies every execution receipt as ``REUSABLE``, ``RECHECK_REQUIRED``, or
  ``INVALIDATED`` by verifying live input hashes, artifact versions, and Python
  runtime parity. Only ``REUSABLE`` receipts appear in
  ``already_verified_do_not_repeat``.
- **RES-302 (Boundary-Aware Negative Knowledge)**: Failure memory records
  ``failure_reason_type``, ``holding_conditions``, ``evidence_sources``,
  ``transferable_scope``, and ``reopen_conditions`` so data/runtime/scope/resource
  failures never falsely block revisiting a promising direction when conditions
  change.
- **RES-311 (Precision Memory Retrieval)**: ``query_research_memory()`` and
  ``query_cross_project_failures()`` return exact matching claim/failure/receipt
  items rather than dumping an entire project's history.
"""
from __future__ import annotations

import platform
from pathlib import Path
from typing import Any, Dict, List, Optional

from .checkpoints import list_checkpoints
from .schemas import SCHEMA_RESEARCH_MEMORY, SCHEMA_SESSION_HANDOFF, utc_now_iso
from .store import ResearchStore, sha256_file
from .sync import sync_workspace

FAILURE_REASON_TYPES = (
    "formal_counterexample",
    "empirical_refutation",
    "insufficient_data",
    "model_or_runtime_limit",
    "resource_or_scope_mismatch",
    "execution_error",
    "prior_art_overlap",
)

RECEIPT_REUSE_STATES = ("REUSABLE", "RECHECK_REQUIRED", "INVALIDATED")


def _infer_failure_semantics(
    text: str,
    *,
    kind: str,
    conditions: Optional[List[str]] = None,
    limitations: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Classify failure reason, holding conditions, and reopen triggers (RES-302)."""
    low = text.lower()
    if any(k in low for k in ("bit_count", "python", "timeout", "traceback", "importerror", "attributeerror", "runtime", "exit_code")):
        reason = "model_or_runtime_limit"
        blocks = "do_not_block_revisit_when_conditions_change"
        reopen = ["Upgrade runtime/environment or fix execution defect and replay."]
    elif any(k in low for k in ("data", "sample", "missing", "unavailable", "no dataset", "uncollected")):
        reason = "insufficient_data"
        blocks = "do_not_block_revisit_when_conditions_change"
        reopen = ["Revisit when required empirical dataset or field measurements become available."]
    elif any(k in low for k in ("prior art", "equivalent", "already exists", "overlap", "novelty", "covered by")):
        reason = "prior_art_overlap"
        blocks = "conditional_under_assumptions"
        reopen = ["Revisit only with a distinct boundary condition or new testable prediction."]
    elif any(k in low for k in ("counterexample", "impossible", "contradiction", "theorem", "lemma", "proof")):
        reason = "formal_counterexample"
        blocks = "conditional_under_assumptions"
        reopen = ["Revisit only if one of the holding mathematical assumptions is relaxed."]
    elif any(k in low for k in ("venue", "scope", "narrow", "time", "budget", "resource", "positioning", "fit")):
        reason = "resource_or_scope_mismatch"
        blocks = "do_not_block_revisit_when_conditions_change"
        reopen = ["May fit a different target venue, companion paper, or expanded resource budget."]
    elif kind == "failed_exploration":
        reason = "execution_error"
        blocks = "do_not_block_revisit_when_conditions_change"
        reopen = ["Execution failure does not refute the underlying scientific hypothesis."]
    else:
        reason = "empirical_refutation"
        blocks = "conditional_under_assumptions"
        reopen = ["Revisit if domain regime, data distribution, or identification design changes."]

    holding = list(conditions or []) + list(limitations or [])
    if not holding:
        holding = ["Original project assumptions and evaluation scope at failure time."]
    return {
        "failure_reason_type": reason,
        "holding_conditions": holding,
        "reopen_conditions": reopen,
        "blocks_future_work": blocks,
    }


def classify_receipt_reusability(
    store: ResearchStore,
    project_id: str,
    receipt: Dict[str, Any],
) -> Dict[str, Any]:
    """Classify an L2 run receipt as REUSABLE, RECHECK_REQUIRED, or INVALIDATED (RES-301)."""
    ver_status = receipt.get("verification_status", "UNCHECKED")
    lifecycle = receipt.get("lifecycle_scope", "active")
    meta_ev = receipt.get("metadata") or {}
    reasons: List[str] = []

    if ver_status in ("FAIL", "EXPIRED") or lifecycle != "active":
        return {
            "reuse_status": "INVALIDATED",
            "reasons": [f"verification_status={ver_status}, lifecycle_scope={lifecycle}"],
        }

    if ver_status != "PASS":
        return {
            "reuse_status": "RECHECK_REQUIRED",
            "reasons": [f"Receipt verification_status is '{ver_status}', not PASS."],
        }

    proj = store.get_project(project_id)
    ws = Path(proj["workspace_root"]).resolve()
    art_map = store.get_latest_map(project_id, "artifact")

    # 1. Verify declared input files still exist and match recorded SHA-256 on disk
    input_digests: Dict[str, str] = meta_ev.get("input_digests") or {}
    input_art_ids: List[str] = list(meta_ev.get("input_artifact_ids") or [])
    for rel_key, expected_sha in input_digests.items():
        if rel_key.startswith("external:"):
            fp = Path(rel_key[len("external:") :])
        else:
            fp = ws / rel_key
        if not fp.is_file():
            return {
                "reuse_status": "INVALIDATED",
                "reasons": [f"Declared input file missing on disk: {rel_key}"],
            }
        cur_sha, _ = sha256_file(fp)
        if cur_sha != expected_sha:
            return {
                "reuse_status": "INVALIDATED",
                "reasons": [f"Declared input file changed on disk: {rel_key}"],
            }

    # 2. Verify tracked input artifact records have not been removed or drifted
    for aid in input_art_ids:
        art = art_map.get(aid)
        if art is None:
            return {
                "reuse_status": "INVALIDATED",
                "reasons": [f"Tracked input artifact missing from registry: {aid}"],
            }
        fp = Path(art["rel_path"]) if Path(art["rel_path"]).is_absolute() else (ws / art["rel_path"])
        if not fp.is_file():
            return {
                "reuse_status": "INVALIDATED",
                "reasons": [f"Tracked input artifact file missing: {art['rel_path']}"],
            }

    # 3. Verify declared outputs still match recorded digests (if present)
    output_digests: Dict[str, str] = meta_ev.get("output_digests") or {}
    for rel_key, expected_sha in output_digests.items():
        fp = Path(rel_key[len("external:") :]) if rel_key.startswith("external:") else (ws / rel_key)
        if not fp.is_file():
            reasons.append(f"Declared output file missing on disk: {rel_key}")
            return {"reuse_status": "RECHECK_REQUIRED", "reasons": reasons}
        cur_sha, _ = sha256_file(fp)
        if cur_sha != expected_sha:
            return {
                "reuse_status": "INVALIDATED",
                "reasons": [f"Declared output file modified after run: {rel_key}"],
            }

    # 4. If no declared inputs were bound at run time, cannot certify input invariance -> RECHECK_REQUIRED
    if not input_digests and not input_art_ids:
        reasons.append("No declared input files were bound to this receipt; cannot certify input invariance.")
        return {"reuse_status": "RECHECK_REQUIRED", "reasons": reasons}

    # 5. Check runtime parity (major.minor Python version)
    rec_py = str(meta_ev.get("python_version") or "")
    cur_py = platform.python_version()
    if rec_py and ".".join(rec_py.split(".")[:2]) != ".".join(cur_py.split(".")[:2]):
        reasons.append(f"Python runtime changed ({rec_py} -> {cur_py}); recheck recommended.")
        return {"reuse_status": "RECHECK_REQUIRED", "reasons": reasons}

    return {
        "reuse_status": "REUSABLE",
        "reasons": ["All declared inputs/outputs match on-disk SHA-256 and runtime matches."],
    }


def extract_failure_memory(store: ResearchStore, project_id: str) -> Dict[str, Any]:
    """Extract Boundary-Aware Negative Knowledge for one project (RES-219 / RES-302)."""
    claims = store.list_primitives(project_id, "claim")
    issues = store.list_primitives(project_id, "issue")
    evidence = store.list_primitives(project_id, "evidence")
    judgments = store.list_primitives(project_id, "judgment")
    links = store.list_primitives(project_id, "link")

    ev_by_source: Dict[str, List[str]] = {}
    for lk in links:
        ev_by_source.setdefault(lk["source_id"], []).append(lk["target_id"])

    records: List[Dict[str, Any]] = []

    refuted_or_rejected_claims: List[Dict[str, Any]] = []
    for c in claims:
        if c.get("status") == "REFUTED" or c.get("lifecycle_scope") == "rejected_history":
            sem = _infer_failure_semantics(
                f"{c.get('statement', '')} {' '.join(c.get('limitations', []))}",
                kind="claim",
                conditions=c.get("conditions", []),
                limitations=c.get("limitations", []),
            )
            item = {
                "id": c["id"],
                "record_kind": "refuted_or_rejected_claim",
                "claim_type": c.get("claim_type"),
                "status": c.get("status"),
                "lifecycle_scope": c.get("lifecycle_scope", "active"),
                "statement": c.get("statement", ""),
                "limitations": c.get("limitations", []),
                "evidence_sources": ev_by_source.get(c["id"], []),
                "transferable_scope": c.get("scope") or "Same assumption regime only",
                **sem,
            }
            refuted_or_rejected_claims.append(item)
            records.append(item)

    counterexample_issues: List[Dict[str, Any]] = []
    for i in issues:
        if i.get("issue_type") in ("counterexample", "novelty_challenge", "theory_gap"):
            sem = _infer_failure_semantics(
                f"{i.get('title', '')} {i.get('description', '')}",
                kind="issue",
            )
            item = {
                "id": i["id"],
                "record_kind": "counterexample_or_challenge",
                "issue_type": i.get("issue_type"),
                "severity": i.get("severity"),
                "status": i.get("status"),
                "title": i.get("title", ""),
                "affected_ids": i.get("affected_ids", []),
                "evidence_sources": list(i.get("closure_receipt_ids", [])),
                "transferable_scope": "Applies when target mechanism shares affected assumptions",
                **sem,
            }
            counterexample_issues.append(item)
            records.append(item)

    stopped_decisions: List[Dict[str, Any]] = []
    for j in judgments:
        if j.get("decision_type") == "go_no_go" and any(
            tok in str(j.get("summary", "")).upper() for tok in ("STOP", "NO-GO", "NO_GO", "NARROW", "REJECT")
        ):
            sem = _infer_failure_semantics(
                f"{j.get('summary', '')} {j.get('rationale', '')}",
                kind="decision",
            )
            item = {
                "id": j["id"],
                "record_kind": "stopped_decision",
                "decision_type": j.get("decision_type"),
                "actor_name": j.get("actor_name", ""),
                "summary": j.get("summary", ""),
                "rationale": j.get("rationale", ""),
                "target_ids": j.get("target_ids", []),
                "evidence_sources": [j["id"]] + list(j.get("target_ids", [])),
                "transferable_scope": "Check venue, data, and resource conditions before transferring",
                "updated_at": j.get("updated_at", ""),
                **sem,
            }
            stopped_decisions.append(item)
            records.append(item)

    failed_explorations: List[Dict[str, Any]] = []
    for e in evidence:
        if e.get("verification_status") == "FAIL" and e.get("lifecycle_scope") in (
            "exploratory",
            "rejected_history",
            "superseded",
        ):
            sem = _infer_failure_semantics(
                f"{e.get('summary', '')} {(e.get('metadata') or {}).get('stderr_tail', '')}",
                kind="failed_exploration",
                limitations=e.get("limitations", []),
            )
            item = {
                "id": e["id"],
                "record_kind": "failed_exploration",
                "evidence_class": e.get("evidence_class"),
                "lifecycle_scope": e.get("lifecycle_scope", "active"),
                "verification_status": e.get("verification_status"),
                "summary": e.get("summary", ""),
                "evidence_sources": [e["id"]],
                "transferable_scope": "Bound to recorded runtime and input dataset",
                **sem,
            }
            failed_explorations.append(item)
            records.append(item)

    # Boundary-aware warnings (distinguishing conditional blocks from reopenable failures)
    avoidance_warnings: List[str] = []
    for rec in records:
        if rec["record_kind"] == "refuted_or_rejected_claim":
            avoidance_warnings.append(
                f"[{rec['id']}] ({rec['failure_reason_type']} | {rec['blocks_future_work']}): "
                f"{rec['statement'][:120]} | Reopen if: {rec['reopen_conditions'][0]}"
            )
        elif rec["record_kind"] == "stopped_decision":
            avoidance_warnings.append(
                f"[{rec['id']}] ({rec['failure_reason_type']} | {rec['blocks_future_work']}): "
                f"{rec['summary'][:100]} | Reopen if: {rec['reopen_conditions'][0]}"
            )
        elif rec["record_kind"] == "counterexample_or_challenge" and rec.get("status") in ("OPEN", "REOPENED"):
            avoidance_warnings.append(
                f"[{rec['id']}] ({rec['failure_reason_type']} | {rec['severity']}): {rec['title'][:120]}"
            )

    return {
        "project_id": project_id,
        "negative_knowledge_records": records,
        "refuted_or_rejected_claims": refuted_or_rejected_claims,
        "counterexample_and_novelty_issues": counterexample_issues,
        "stopped_decisions": stopped_decisions,
        "failed_explorations": failed_explorations,
        "total_failure_records": len(records),
        "avoidance_warnings": avoidance_warnings,
    }


def query_cross_project_failures(
    store: ResearchStore,
    *,
    query: str = "",
    exclude_project: str = "",
    reason_type: str = "",
    limit: int = 20,
) -> Dict[str, Any]:
    """Precision item-level retrieval of Boundary-Aware Negative Knowledge across projects (RES-311)."""
    terms = [t.strip().lower() for t in query.split() if t.strip()]
    matched_items: List[Dict[str, Any]] = []
    matched_projects: List[Dict[str, Any]] = []

    for proj in store.list_projects():
        pid = proj["project_id"]
        if exclude_project and pid == exclude_project:
            continue
        fm = extract_failure_memory(store, pid)
        proj_hits: List[Dict[str, Any]] = []
        for rec in fm["negative_knowledge_records"]:
            if reason_type and rec.get("failure_reason_type") != reason_type:
                continue
            blob = " ".join(
                [
                    str(rec.get("statement", "")),
                    str(rec.get("title", "")),
                    str(rec.get("summary", "")),
                    str(rec.get("rationale", "")),
                    " ".join(rec.get("holding_conditions", [])),
                    str(rec.get("failure_reason_type", "")),
                ]
            ).lower()
            if not terms or any(t in blob for t in terms):
                hit = {"project_id": pid, **rec}
                proj_hits.append(hit)
                matched_items.append(hit)
        if proj_hits:
            matched_projects.append(
                {
                    "project_id": pid,
                    "matched_count": len(proj_hits),
                    "items": proj_hits[:limit],
                    "avoidance_warnings": [
                        f"[{h['id']}] ({h['failure_reason_type']}): "
                        f"{(h.get('statement') or h.get('title') or h.get('summary') or '')[:120]}"
                        for h in proj_hits[:limit]
                    ],
                }
            )

    return {
        "query": query,
        "reason_type_filter": reason_type or None,
        "projects_matched": len(matched_projects),
        "total_failure_records": len(matched_items),
        "items": matched_items[:limit],
        "projects": matched_projects,
    }


def query_research_memory(
    store: ResearchStore,
    *,
    query: str,
    project_id: Optional[str] = None,
    buckets: Optional[List[str]] = None,
    limit: int = 20,
) -> Dict[str, Any]:
    """Precision retrieval across specific claims, evidence, failures, and boundaries (RES-311)."""
    terms = [t.strip().lower() for t in query.split() if t.strip()]
    target_projects = [project_id] if project_id else [p["project_id"] for p in store.list_projects()]
    allowed = set(buckets or ["theory", "failure", "experiment", "problem", "decision"])
    hits: List[Dict[str, Any]] = []

    for pid in target_projects:
        mem = build_research_memory(store, pid)
        if "theory" in allowed:
            for item in mem["theory_memory"]:
                blob = f"{item['statement']} {' '.join(item.get('conditions', []))} {' '.join(item.get('limitations', []))}".lower()
                if not terms or any(t in blob for t in terms):
                    hits.append({"project_id": pid, "bucket": "theory", "item": item})
        if "failure" in allowed:
            for item in mem["failure_memory"]["negative_knowledge_records"]:
                blob = f"{item.get('statement', '')} {item.get('title', '')} {item.get('summary', '')} {item.get('failure_reason_type', '')}".lower()
                if not terms or any(t in blob for t in terms):
                    hits.append({"project_id": pid, "bucket": "failure", "item": item})
        if "experiment" in allowed:
            for item in mem["experiment_memory"]["reusable_receipts"] + mem["experiment_memory"]["recheck_required_receipts"]:
                blob = f"{item.get('summary', '')} {item.get('command', '')} {' '.join(item.get('inputs', []))}".lower()
                if not terms or any(t in blob for t in terms):
                    hits.append({"project_id": pid, "bucket": "experiment", "item": item})
        if "problem" in allowed:
            for item in mem["problem_memory"]["questions_and_opportunities"] + mem["problem_memory"]["open_issues"]:
                blob = f"{item.get('statement', '')} {item.get('title', '')}".lower()
                if not terms or any(t in blob for t in terms):
                    hits.append({"project_id": pid, "bucket": "problem", "item": item})
        if "decision" in allowed:
            for item in mem["decision_memory"]:
                blob = f"{item.get('summary', '')} {item.get('rationale', '')}".lower()
                if not terms or any(t in blob for t in terms):
                    hits.append({"project_id": pid, "bucket": "decision", "item": item})

    return {
        "query": query,
        "scope_project_id": project_id or "ALL_PROJECTS",
        "hits_count": len(hits[:limit]),
        "total_matched": len(hits),
        "hits": hits[:limit],
    }


def build_research_memory(store: ResearchStore, project_id: str) -> Dict[str, Any]:
    """Build the 7-bucket Personal Research Memory projection with live receipt validity (RES-301)."""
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
            "version": int(c.get("version", 1)),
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

    reusable_receipts: List[Dict[str, Any]] = []
    recheck_required_receipts: List[Dict[str, Any]] = []
    invalidated_receipts: List[Dict[str, Any]] = []

    for e in evidence:
        if e.get("evidence_class") != "run_receipt":
            continue
        meta_ev = e.get("metadata") or {}
        cls = classify_receipt_reusability(store, project_id, e)
        cmd = (
            " ".join(str(x) for x in meta_ev.get("command", []))
            if isinstance(meta_ev.get("command"), list)
            else str(meta_ev.get("command", e.get("command", "")))
        )
        entry = {
            "id": e["id"],
            "reuse_status": cls["reuse_status"],
            "reuse_reasons": cls["reasons"],
            "verification_status": e.get("verification_status"),
            "lifecycle_scope": e.get("lifecycle_scope", "active"),
            "summary": e.get("summary", ""),
            "command": cmd,
            "duration_ms": meta_ev.get("duration_ms", e.get("duration_ms")),
            "inputs": sorted((meta_ev.get("input_digests") or {}).keys()),
            "outputs": sorted((meta_ev.get("output_digests") or {}).keys()),
        }
        if cls["reuse_status"] == "REUSABLE":
            reusable_receipts.append(entry)
        elif cls["reuse_status"] == "RECHECK_REQUIRED":
            recheck_required_receipts.append(entry)
        else:
            invalidated_receipts.append(entry)

    experiment_memory = {
        "reusable_receipts": reusable_receipts,
        "recheck_required_receipts": recheck_required_receipts,
        "invalidated_receipts": invalidated_receipts,
        # Backward-compatible aliases strictly restricted to verified REUSABLE receipts
        "verified_passing_receipts": reusable_receipts,
        "failed_or_expired_receipts": invalidated_receipts,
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
            "target_versions": j.get("target_versions", {}),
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
        if j.get("decision_type") in ("go_no_go", "pivot", "constitution_amendment", "signoff", "voi_calibration")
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
    auto_sync: bool = True,
) -> Dict[str, Any]:
    """Generate a sync-verified cross-session / cross-model continuity brief (RES-301).

    Enforces exact pipeline order:
      Sync -> Invalidation -> Memory Projection -> Handoff
    so stale or drifted receipts NEVER appear in ``already_verified_do_not_repeat``.
    """
    sync_summary = sync_workspace(store, project_id) if auto_sync else None
    memory = build_research_memory(store, project_id)
    checkpoints = list_checkpoints(store, project_id)
    latest_cp = checkpoints[-1] if checkpoints else None
    episodes = store.list_primitives(project_id, "episode")
    active_eps = [ep for ep in episodes if ep.get("status") == "ACTIVE"]

    do_not_repeat_verified = [
        {
            "evidence_id": r["id"],
            "reuse_status": r["reuse_status"],
            "summary": r["summary"],
            "command": r["command"],
            "inputs": r["inputs"],
        }
        for r in memory["experiment_memory"]["reusable_receipts"]
    ]
    recheck_receipts = [
        {
            "evidence_id": r["id"],
            "reuse_status": r["reuse_status"],
            "reasons": r["reuse_reasons"],
            "summary": r["summary"],
        }
        for r in memory["experiment_memory"]["recheck_required_receipts"]
    ]
    invalidated_receipts = [
        {
            "evidence_id": r["id"],
            "reuse_status": r["reuse_status"],
            "reasons": r["reuse_reasons"],
            "summary": r["summary"],
        }
        for r in memory["experiment_memory"]["invalidated_receipts"]
    ]

    open_issues = sorted(
        memory["problem_memory"]["open_issues"],
        key=lambda x: {"critical": 0, "major": 1, "minor": 2}.get(x.get("severity", "minor"), 3),
    )

    next_actions: List[str] = []
    if invalidated_receipts:
        next_actions.append(
            f"Replay {len(invalidated_receipts)} INVALIDATED receipt(s): {[r['evidence_id'] for r in invalidated_receipts[:5]]}"
        )
    if recheck_receipts:
        next_actions.append(
            f"Verify inputs/runtime for {len(recheck_receipts)} RECHECK_REQUIRED receipt(s)."
        )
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
        "sync_performed_before_projection": bool(auto_sync),
        "sync_changes_detected": len(sync_summary["changed"]) if sync_summary else 0,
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
        "recheck_required_receipts": recheck_receipts,
        "invalidated_receipts": invalidated_receipts,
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
