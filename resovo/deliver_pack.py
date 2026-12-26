"""Single-call research checkpoint packer (`resovo deliver-pack`).

Supports explicit ``--schema-version 1|2|both`` so downstream hosts never hit
implicit schema drift when exporting a research pack.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence


def _render_v1(pack_id: str, title: str, claims: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {
        "pack_version": "1",
        "pack_id": pack_id,
        "title": title,
        "claims": [
            {"id": c.get("id"), "text": c.get("text"), "status": c.get("status", "UNPROVEN")}
            for c in claims
        ],
    }


def _render_v2(pack_id: str, title: str, claims: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {
        "pack_version": "2",
        "pack_id": pack_id,
        "title": title,
        "claims": [
            {
                "id": c.get("id"),
                "text": c.get("text"),
                "status": c.get("status", "UNPROVEN"),
                "evidence_refs": list(c.get("evidence_refs") or ()),
                "assumptions": list(c.get("assumptions") or ()),
            }
            for c in claims
        ],
    }


def deliver_pack(
    *,
    pack_id: str,
    title: str,
    claims: Sequence[Mapping[str, Any]],
    schema_version: str = "2",
    out_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    ver = str(schema_version or "2").strip().lower()
    if ver not in ("1", "2", "both"):
        raise ValueError("schema_version must be '1', '2', or 'both'")
    artifacts: Dict[str, Dict[str, Any]] = {}
    if ver in ("1", "both"):
        artifacts["pack-v1.json"] = _render_v1(pack_id, title, claims)
    if ver in ("2", "both"):
        artifacts["pack-v2.json"] = _render_v2(pack_id, title, claims)

    if out_dir is not None:
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        for name, doc in artifacts.items():
            (dest / name).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "pack_id": pack_id,
        "schema_version": ver,
        "files": sorted(artifacts.keys()),
        "claims_count": len(claims),
        "artifacts": artifacts,
        "boundary": "Deterministic pack export; preserves claim status without promoting UNPROVEN to PASS.",
    }
