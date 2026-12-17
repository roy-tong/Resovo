"""Bundled Host-Agent Skill Asset Locator & Installer (RES-115).

Ensures ``skills/resovo/SKILL.md`` and its ``references/*.md`` work identically
both from a source checkout and from an installed wheel outside the repository.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Dict, List


def locate_skill_root() -> Path:
    """Locate the bundled ``resovo`` skill directory."""
    pkg_dir = Path(__file__).resolve().parent
    # 1. Wheel-bundled package directory (`resovo/_skills`)
    bundled = pkg_dir / "_skills"
    if (bundled / "SKILL.md").is_file():
        return bundled
    # 2. Source checkout directory (`<repo>/skills/resovo`)
    repo_skills = pkg_dir.parent / "skills" / "resovo"
    if (repo_skills / "SKILL.md").is_file():
        return repo_skills
    raise FileNotFoundError(
        "Resovo skill bundle not found (checked package '_skills/' and repo 'skills/resovo/')."
    )


def list_skill_files() -> List[str]:
    """List relative paths of all Markdown files in the bundled skill."""
    root = locate_skill_root()
    return sorted(
        p.relative_to(root).as_posix()
        for p in root.rglob("*.md")
        if p.is_file()
    )


def verify_skill_bundle() -> Dict[str, Any]:
    """Verify SKILL.md and all core research reference files are present."""
    root = locate_skill_root()
    files = list_skill_files()
    required = {
        "SKILL.md",
        "references/discover.md",
        "references/hypothesis-search.md",
        "references/synthesis.md",
        "references/voi-decision.md",
        "references/decision-calibration.md",
        "references/advance.md",
        "references/challenge.md",
        "references/deliver.md",
        "references/author-defense.md",
    }
    missing = sorted(required - set(files))
    return {
        "skill_root": str(root),
        "files": files,
        "missing": missing,
        "valid": not missing,
    }


def install_skill(target_dir: Path, *, overwrite: bool = False) -> Dict[str, Any]:
    """Copy the bundled ``resovo`` skill into ``target_dir / 'resovo'`` (or directly if named ``resovo``)."""
    src = locate_skill_root()
    resolved = target_dir.expanduser().resolve()
    dest = resolved if resolved.name == "resovo" else (resolved / "resovo")
    if dest.exists() and not overwrite:
        raise FileExistsError(
            f"Destination skill directory already exists: {dest}. Pass overwrite=True / --overwrite to replace."
        )
    dest.mkdir(parents=True, exist_ok=True)
    copied: List[str] = []
    for rel in list_skill_files():
        src_file = src / rel
        dst_file = dest / rel
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst_file)
        copied.append(rel)
    return {
        "source": str(src),
        "destination": str(dest),
        "files_copied": copied,
    }
