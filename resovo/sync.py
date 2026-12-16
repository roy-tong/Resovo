"""Passive Workspace Sync & Structured Multi-Axis Version Diff.

Addresses zero-friction capture: never rely solely on an agent remembering to
record file edits. ``sync_workspace`` scans tracked artifacts on disk, hashes
them, bumps versions on drift, and triggers typed dependency invalidation.
"""
from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .invalidation import propagate_invalidation
from .schemas import Artifact, make_id
from .store import ResearchStore, sha256_file


def register_artifact(
    store: ResearchStore,
    project_id: str,
    file_path: Path,
    *,
    role: str = "manuscript",
    artifact_id: Optional[str] = None,
    seal: bool = False,
    capture_status: str = "CAPTURED",
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Register or update a tracked file artifact relative to project workspace."""
    meta = store.get_project(project_id)
    ws = Path(meta["workspace_root"]).resolve()
    resolved = file_path.resolve()
    try:
        rel_path = resolved.relative_to(ws).as_posix()
    except ValueError:
        rel_path = resolved.name

    if seal:
        digest, size, _ = store.seal_blob(resolved)
    else:
        digest, size = sha256_file(resolved)

    existing_map = store.get_latest_map(project_id, "artifact")
    prev = None
    if artifact_id and artifact_id in existing_map:
        prev = existing_map[artifact_id]
    else:
        for rec in existing_map.values():
            if rec.get("rel_path") == rel_path:
                prev = rec
                break

    if prev is not None and prev.get("sha256") == digest:
        return prev

    version = int(prev["version"]) + 1 if prev else 1
    aid = prev["id"] if prev else (artifact_id or make_id("ART"))
    art = Artifact(
        id=aid,
        project_id=project_id,
        rel_path=rel_path,
        role=prev["role"] if prev else role,
        sha256=digest,
        size_bytes=size,
        version=version,
        capture_status=capture_status,
        metadata=metadata or (prev.get("metadata", {}) if prev else {}),
    )
    record = store.put_primitive("artifact", art.to_dict())
    if prev is not None:
        propagate_invalidation(
            store, project_id, [aid], reason=f"artifact_updated:{rel_path}@v{version}"
        )
    return record


def sync_workspace(store: ResearchStore, project_id: str, *, seal: bool = False) -> Dict[str, Any]:
    """Passively detect changed or missing tracked files on disk and propagate invalidation."""
    meta = store.get_project(project_id)
    ws = Path(meta["workspace_root"]).resolve()
    artifacts = store.list_primitives(project_id, "artifact")

    unchanged: List[str] = []
    changed: List[Dict[str, Any]] = []
    missing: List[str] = []
    invalidations: List[Dict[str, Any]] = []

    for art in artifacts:
        if art.get("source_kind") != "workspace_file":
            continue
        target = ws / art["rel_path"]
        if not target.is_file():
            missing.append(art["id"])
            continue
        digest, size = sha256_file(target)
        if digest == art["sha256"]:
            unchanged.append(art["id"])
            continue
        if seal:
            store.seal_blob(target)
        bumped = dict(art)
        bumped["sha256"] = digest
        bumped["size_bytes"] = size
        bumped["version"] = int(art.get("version", 1)) + 1
        bumped["recorded_at"] = utc_now_iso()
        store.put_primitive("artifact", bumped)
        inv = propagate_invalidation(
            store,
            project_id,
            [art["id"]],
            reason=f"sync_detected_edit:{art['rel_path']}@v{bumped['version']}",
        )
        changed.append(
            {
                "artifact_id": art["id"],
                "rel_path": art["rel_path"],
                "old_version": art["version"],
                "new_version": bumped["version"],
                "old_sha256": art["sha256"][:12],
                "new_sha256": digest[:12],
            }
        )
        invalidations.append(inv)

    summary = {
        "project_id": project_id,
        "unchanged_count": len(unchanged),
        "changed": changed,
        "missing_artifact_ids": missing,
        "invalidations": invalidations,
    }
    log_capability(
        store.home,
        "resovo_sync",
        "ok",
        detail=f"{project_id}: changed={len(changed)}, missing={len(missing)}",
    )
    return summary


def diff_files_and_state(
    store: ResearchStore,
    project_id: str,
    file_a: Path,
    file_b: Path,
) -> Dict[str, Any]:
    """Compare two manuscript/document versions across text diff + current graph status."""
    lines_a = file_a.read_text(encoding="utf-8", errors="replace").splitlines()
    lines_b = file_b.read_text(encoding="utf-8", errors="replace").splitlines()
    udiff = list(
        difflib.unified_diff(
            lines_a, lines_b, fromfile=file_a.name, tofile=file_b.name, n=2
        )
    )
    added = sum(1 for ln in udiff if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in udiff if ln.startswith("-") and not ln.startswith("---"))

    claims = store.list_primitives(project_id, "claim")
    issues = store.list_primitives(project_id, "issue")
    evidence = store.list_primitives(project_id, "evidence")

    claim_by_status: Dict[str, int] = {}
    for c in claims:
        st = c.get("status", "UNKNOWN")
        claim_by_status[st] = claim_by_status.get(st, 0) + 1

    open_issues = [i for i in issues if i.get("status") in ("OPEN", "REOPENED")]
    resolved_issues = [i for i in issues if i.get("status") == "RESOLVED"]
    expired_evidence = [e for e in evidence if e.get("verification_status") == "EXPIRED"]

    # Conservative scientific progress verdict (never conflate prose edits with scientific progress)
    if any(i.get("severity") == "critical" for i in open_issues) or claim_by_status.get("EXPIRED", 0) > 0:
        progress_signal = "REGRESSION_OR_UNVERIFIED_CHANGES"
    elif resolved_issues and not open_issues:
        progress_signal = "VERIFIED_PROGRESS"
    elif added > 0 or removed > 0:
        progress_signal = "TEXT_CHANGED_NO_NEW_VERIFICATION"
    else:
        progress_signal = "NO_CHANGE"

    return {
        "project_id": project_id,
        "from_file": file_a.name,
        "to_file": file_b.name,
        "text_diff": {
            "lines_added": added,
            "lines_removed": removed,
            "preview": udiff[:60],
        },
        "claim_status_counts": claim_by_status,
        "open_issues_count": len(open_issues),
        "resolved_issues_count": len(resolved_issues),
        "expired_evidence_count": len(expired_evidence),
        "progress_signal": progress_signal,
        "note": "Text diff alone cannot establish scientific progress; pair with verified Evidence & Issue closures.",
    }
