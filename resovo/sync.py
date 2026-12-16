"""Passive Workspace Sync, Untracked Asset Discovery & Checkpoint-Backed Diff.

Addresses:
- Zero-friction capture: scans tracked artifacts on disk, hashes them, bumps
  versions on drift, and propagates typed invalidation on BOTH edits AND
  missing files (RES-107).
- Auto-discovery of new untracked workspace research assets (RES-113).
- True inter-version scientific diff backed by Scientific Checkpoints (RES-102).
"""
from __future__ import annotations

import difflib
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .checkpoints import build_live_snapshot, diff_snapshots, get_checkpoint, list_checkpoints
from .invalidation import propagate_invalidation
from .pdf_text import extract_text_from_file
from .schemas import Artifact, make_id
from .store import ResearchStore, sha256_file

DISCOVERABLE_EXTENSIONS: Dict[str, str] = {
    ".md": "manuscript",
    ".tex": "manuscript",
    ".pdf": "manuscript",
    ".txt": "supporting",
    ".csv": "dataset",
    ".tsv": "dataset",
    ".json": "dataset",
    ".jsonl": "dataset",
    ".py": "script",
    ".r": "script",
    ".ipynb": "script",
    ".bib": "bibliography",
    ".yaml": "config",
    ".yml": "config",
}

IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".resovo",
    "resovo-home",
    ".mypy_cache",
    ".pytest_cache",
    "build",
    "dist",
}


def _infer_role(rel_path: str) -> str:
    lower = rel_path.lower()
    p = Path(rel_path)
    name = p.name.lower()
    compact = name.replace("-", "").replace("_", "")
    suffix = p.suffix.lower()

    if ("signoff" in compact or "adjudication" in compact or "核签" in name) and suffix == ".csv":
        return "signoff_csv"
    if "coverletter" in compact:
        return "cover_letter"
    if "titlepage" in compact:
        return "title_page"
    if any(tok in compact for tok in ("disclosure", "editornote", "contribution")):
        return "disclosure"
    if suffix in (".md", ".tex", ".pdf"):
        if (
            len(p.parts) > 1
            or any(
                tok in compact
                for tok in ("readme", "appendix", "review", "workshop", "notes", "changelog", "总览", "指引", "记录", "核对", "清单")
            )
        ):
            return "supporting"
        if any(tok in compact for tok in ("manuscript", "paper", "draft")):
            return "manuscript"
        return "supporting"
    return DISCOVERABLE_EXTENSIONS.get(suffix, "supporting")


def register_artifact(
    store: ResearchStore,
    project_id: str,
    file_path: Path,
    *,
    role: str = "manuscript",
    artifact_id: Optional[str] = None,
    seal: bool = False,
    capture_status: str = "CAPTURED",
    lifecycle_scope: str = "active",
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Register or update a tracked file artifact relative to project workspace."""
    meta = store.get_project(project_id)
    ws = Path(meta["workspace_root"]).resolve()
    resolved = file_path.resolve()
    try:
        rel_path = resolved.relative_to(ws).as_posix()
    except ValueError:
        try:
            rel_path = Path(os.path.relpath(resolved, ws)).as_posix()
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
        lifecycle_scope=prev.get("lifecycle_scope", lifecycle_scope) if prev else lifecycle_scope,
        metadata=metadata or (prev.get("metadata", {}) if prev else {}),
    )
    record = store.put_primitive("artifact", art.to_dict())
    if prev is not None:
        propagate_invalidation(
            store, project_id, [aid], reason=f"artifact_updated:{rel_path}@v{version}"
        )
    return record


def discover_untracked_assets(store: ResearchStore, project_id: str) -> List[Dict[str, str]]:
    """Scan project workspace for untracked research assets (RES-113)."""
    meta = store.get_project(project_id)
    ws = Path(meta["workspace_root"]).resolve()
    if not ws.is_dir():
        return []

    tracked_paths = {
        a.get("rel_path", "")
        for a in store.list_primitives(project_id, "artifact")
        if a.get("source_kind") == "workspace_file"
    }
    discovered: List[Dict[str, str]] = []
    for fp in sorted(ws.rglob("*")):
        if not fp.is_file():
            continue
        rel = fp.relative_to(ws)
        if any(part.startswith(".") or part in IGNORED_DIRS for part in rel.parts):
            continue
        if fp.suffix.lower() not in DISCOVERABLE_EXTENSIONS:
            continue
        rel_posix = rel.as_posix()
        if rel_posix in tracked_paths:
            continue
        discovered.append({"rel_path": rel_posix, "inferred_role": _infer_role(rel_posix)})
    return discovered


def sync_workspace(
    store: ResearchStore,
    project_id: str,
    *,
    seal: bool = False,
    discover_new: bool = True,
    register_discovered: bool = False,
) -> Dict[str, Any]:
    """Passively detect changed/missing tracked files, propagate invalidation, and surface new assets."""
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
        target = Path(art["rel_path"]) if Path(art["rel_path"]).is_absolute() else (ws / art["rel_path"])
        if not target.is_file():
            missing.append(art["id"])
            # RES-107: Missing registered artifacts MUST immediately propagate invalidation
            inv = propagate_invalidation(
                store,
                project_id,
                [art["id"]],
                reason=f"sync_detected_missing:{art['rel_path']}",
            )
            invalidations.append(inv)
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

    discovered_untracked: List[Dict[str, str]] = (
        discover_untracked_assets(store, project_id) if (discover_new or register_discovered) else []
    )
    newly_registered: List[Dict[str, Any]] = []
    if register_discovered and discovered_untracked:
        for item in discovered_untracked:
            rec = register_artifact(
                store,
                project_id,
                ws / item["rel_path"],
                role=item["inferred_role"],
                seal=seal,
            )
            newly_registered.append(
                {"artifact_id": rec["id"], "rel_path": rec["rel_path"], "role": rec["role"]}
            )
        discovered_untracked = []

    summary = {
        "project_id": project_id,
        "unchanged_count": len(unchanged),
        "changed": changed,
        "missing_artifact_ids": missing,
        "invalidations": invalidations,
        "discovered_untracked": discovered_untracked,
        "newly_registered": newly_registered,
    }
    log_capability(
        store.home,
        "resovo_sync",
        "ok",
        detail=f"{project_id}: changed={len(changed)}, missing={len(missing)}, discovered={len(discovered_untracked)}",
    )
    return summary


def diff_files_and_state(
    store: ResearchStore,
    project_id: str,
    file_a: Path,
    file_b: Path,
    *,
    from_checkpoint: Optional[str] = None,
    to_checkpoint: Optional[str] = None,
) -> Dict[str, Any]:
    """Compare two manuscript versions (MD/TEX/TXT/PDF) paired with true checkpoint state diff (RES-102)."""
    text_a, ext_a = extract_text_from_file(file_a)
    text_b, ext_b = extract_text_from_file(file_b)
    lines_a = text_a.splitlines()
    lines_b = text_b.splitlines()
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
        if c.get("lifecycle_scope", "active") != "active":
            continue
        st = c.get("status", "UNKNOWN")
        claim_by_status[st] = claim_by_status.get(st, 0) + 1

    open_issues = [i for i in issues if i.get("status") in ("OPEN", "REOPENED")]
    resolved_issues = [i for i in issues if i.get("status") == "RESOLVED"]
    expired_evidence = [
        e
        for e in evidence
        if e.get("lifecycle_scope", "active") == "active" and e.get("verification_status") == "EXPIRED"
    ]

    # Resolve checkpoints for true inter-version scientific delta
    checkpoints = list_checkpoints(store, project_id)
    scientific_delta: Optional[Dict[str, Any]] = None
    checkpoint_refs: Dict[str, Optional[str]] = {"from": None, "to": None}

    if from_checkpoint is not None or checkpoints:
        cp_from = get_checkpoint(store, project_id, from_checkpoint or "latest")
        checkpoint_refs["from"] = cp_from["id"]
        if to_checkpoint is not None:
            cp_to = get_checkpoint(store, project_id, to_checkpoint)
            checkpoint_refs["to"] = cp_to["id"]
            to_state = cp_to["state"]
        else:
            checkpoint_refs["to"] = "live"
            to_state = build_live_snapshot(store, project_id)
        scientific_delta = diff_snapshots(cp_from["state"], to_state)

    if any(i.get("severity") == "critical" for i in open_issues) or claim_by_status.get("EXPIRED", 0) > 0:
        progress_signal = "REGRESSION_OR_UNVERIFIED_CHANGES"
    elif scientific_delta is not None:
        has_regression = bool(
            scientific_delta["claims_newly_degraded"]
            or scientific_delta["receipts_newly_failed_or_expired"]
            or scientific_delta["issues_reopened"]
            or any(i["severity"] == "critical" for i in scientific_delta["issues_opened"])
        )
        has_advancement = bool(
            scientific_delta["claims_newly_verified_or_supported"]
            or scientific_delta["theory_claims_newly_verified"]
            or scientific_delta["lit_newly_verified"]
            or scientific_delta["evidence_newly_passed"]
            or scientific_delta["receipts_newly_passed"]
            or scientific_delta["issues_resolved"]
        )
        if has_regression:
            progress_signal = "REGRESSION_OR_UNVERIFIED_CHANGES"
        elif has_advancement:
            progress_signal = "VERIFIED_PROGRESS"
        elif added > 0 or removed > 0:
            progress_signal = "TEXT_CHANGED_NO_NEW_VERIFICATION"
        else:
            progress_signal = "NO_CHANGE"
    elif added > 0 or removed > 0:
        progress_signal = "TEXT_CHANGED_NO_NEW_VERIFICATION"
    else:
        progress_signal = "NO_CHANGE"

    return {
        "project_id": project_id,
        "from_file": file_a.name,
        "to_file": file_b.name,
        "extractors": {"from": ext_a, "to": ext_b},
        "checkpoints": checkpoint_refs,
        "text_diff": {
            "lines_added": added,
            "lines_removed": removed,
            "preview": udiff[:60],
        },
        "scientific_delta": scientific_delta,
        "claim_status_counts": claim_by_status,
        "open_issues_count": len(open_issues),
        "resolved_issues_count": len(resolved_issues),
        "expired_evidence_count": len(expired_evidence),
        "progress_signal": progress_signal,
        "note": "Scientific progress requires a verified inter-checkpoint delta; prose edits alone never count as verified advancement.",
    }
