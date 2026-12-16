"""Non-Destructive In-Place Workspace Importer (RES-001 / RES-002).

Takes over an existing research folder without moving or mutating any files:
- Seeds a draft Constitution (``approved_by: HUMAN_PENDING``) from AGENTS.md / README.md
- Registers declared manuscripts, appendices, scripts, signoff CSVs, and archive snapshots
- Marks pre-cutover historical items explicitly as ``UNCAPTURED_LEGACY``
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from .capability_log import log_capability
from .schemas import Constitution
from .store import ResearchStore
from .sync import register_artifact


def import_workspace(
    store: ResearchStore,
    project_id: str,
    workspace_root: Path,
    *,
    title: str = "",
    target_venue: str = "",
    manuscript_paths: Optional[List[str]] = None,
    extra_artifacts: Optional[List[Dict[str, str]]] = None,
    archive_dir: Optional[str] = None,
    motivation: Optional[List[str]] = None,
    objectives: Optional[List[str]] = None,
    non_goals: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Import an existing research workspace in-place without moving files."""
    ws = workspace_root.resolve()
    if not ws.is_dir():
        raise FileNotFoundError(f"Workspace directory not found: {ws}")

    inferred_title = title or ws.name
    const = Constitution(
        project_id=project_id,
        title=inferred_title,
        research_program=project_id,
        original_motivation=motivation or ["UNCAPTURED_LEGACY — confirm original motivation via human amendment"],
        scientific_objectives=objectives or ["Establish verifiable scientific claims and reproducible evidence"],
        non_goals=non_goals or [
            "Do not fabricate historical decisions or evidence",
            "Do not over-claim unverified derivations or real-world prevalence",
        ],
        target_venue=target_venue,
        approved_by="HUMAN_PENDING",
    )
    store.create_project(project_id, inferred_title, workspace_root=ws, constitution=const)

    registered: List[Dict[str, Any]] = []
    for rel in manuscript_paths or []:
        fp = (ws / rel).resolve()
        if fp.is_file():
            registered.append(
                register_artifact(store, project_id, fp, role="manuscript", capture_status="CAPTURED")
            )

    for item in extra_artifacts or []:
        rel = item["path"]
        role = item.get("role", "supporting")
        cap = item.get("capture_status", "CAPTURED")
        fp = (ws / rel).resolve()
        if fp.is_file():
            registered.append(
                register_artifact(store, project_id, fp, role=role, capture_status=cap)
            )

    archived_count = 0
    if archive_dir:
        arch_root = (ws / archive_dir).resolve()
        if arch_root.is_dir():
            for child in sorted(arch_root.iterdir()):
                if child.name.startswith("."):
                    continue
                if child.is_file():
                    registered.append(
                        register_artifact(
                            store,
                            project_id,
                            child,
                            role="archive_snapshot",
                            capture_status="UNCAPTURED_LEGACY",
                        )
                    )
                    archived_count += 1
                elif child.is_dir():
                    # Record top-level markdown/pdf snapshot representatives without exploding noise
                    for cand in sorted(child.glob("*.md"))[:3]:
                        registered.append(
                            register_artifact(
                                store,
                                project_id,
                                cand,
                                role="archive_snapshot",
                                capture_status="UNCAPTURED_LEGACY",
                            )
                        )
                        archived_count += 1

    log_capability(
        store.home,
        "resovo_import",
        "ok",
        detail=f"{project_id}: registered={len(registered)}, archives={archived_count}",
    )
    return {
        "project_id": project_id,
        "workspace_root": str(ws),
        "registered_artifacts": len(registered),
        "archived_snapshots": archived_count,
        "constitution_approved_by": const.approved_by,
    }
