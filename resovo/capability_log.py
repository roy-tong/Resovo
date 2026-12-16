"""OVO Family capability usage & research cost ledger for Resovo.

Writes append-only JSONL records to:
- ``$RESOVO_HOME/capabilities.jsonl`` using schema ``ovo.capability-usage/1``
- ``$RESOVO_HOME/cost_events.jsonl`` using schema ``resovo.cost-event/1``

Boundary rule (inherited from OVO Family):
Usage telemetry is NOT a scientific or business outcome; fallback and failure
must be recorded explicitly and never folded into ``ok``.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

CAPABILITY_SCHEMA = "ovo.capability-usage/1"
COST_SCHEMA = "resovo.cost-event/1"
PRODUCT = "resovo"
BOUNDARY = "使用记录不是科研结论；回退与失败分开记，不折进 ok"

MAX_RECORDS = 5000
KEEP_RECORDS = 2500


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _append_jsonl(path: Path, record: Dict[str, Any], max_records: int = MAX_RECORDS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) > max_records:
            trimmed = lines[-KEEP_RECORDS:]
            path.write_text("\n".join(trimmed) + "\n", encoding="utf-8")
    except OSError:
        pass


def log_capability(
    home: Path,
    capability: str,
    status: str = "ok",
    *,
    host: str = "",
    duration_ms: Optional[int] = None,
    fallback: str = "",
    detail: str = "",
) -> Dict[str, Any]:
    """Append a single ``ovo.capability-usage/1`` event."""
    if status not in ("ok", "fallback", "failed", "unavailable"):
        raise ValueError(f"Unsupported capability status: {status}")
    record: Dict[str, Any] = {
        "schema": CAPABILITY_SCHEMA,
        "at": utc_now_iso(),
        "capability": capability,
        "product": PRODUCT,
        "host": host or os.environ.get("RESOVO_HOST", ""),
        "status": status,
        "duration_ms": duration_ms,
        "fallback": fallback,
        "detail": detail,
        "boundary": BOUNDARY,
    }
    _append_jsonl(home / "capabilities.jsonl", record)
    return record


def log_cost_event(
    home: Path,
    project_id: str,
    category: str,
    *,
    episode_id: str = "",
    activity: str = "",
    model: str = "",
    tokens_in: int = 0,
    tokens_out: int = 0,
    human_minutes: float = 0.0,
    usd_estimate: Optional[float] = None,
    is_rework: bool = False,
    note: str = "",
) -> Dict[str, Any]:
    """Append a ``resovo.cost-event/1`` record for Research Economics tracking."""
    valid_categories = (
        "model",
        "tool",
        "experiment",
        "verification",
        "human_judgment",
        "rework",
        "external_review",
    )
    if category not in valid_categories:
        raise ValueError(f"Unsupported cost category: {category}")
    record: Dict[str, Any] = {
        "schema": COST_SCHEMA,
        "at": utc_now_iso(),
        "product": PRODUCT,
        "project_id": project_id,
        "episode_id": episode_id,
        "category": category,
        "activity": activity,
        "model": model,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "human_minutes": human_minutes,
        "usd_estimate": usd_estimate,
        "is_rework": is_rework,
        "note": note,
        "boundary": "成本事件不能重复计入总成本；单条记录仅归属一个主分类",
    }
    _append_jsonl(home / "cost_events.jsonl", record)
    return record
