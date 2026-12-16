"""OVO Family canonical verdict bridge for Resovo.

Tries to import ``ovo_acceptance.verdicts`` when ``ovo-lab`` is available on
``sys.path`` or in a sibling directory, and falls back to the exact canonical
OVO Lab verdict vocabulary so Resovo stays zero-dependency standalone.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from typing import Any, Optional

CANONICAL = (
    "PASS",
    "PASS_WITH_GAP",
    "FAIL",
    "BLOCKED",
    "UNPROVEN",
    "EXPIRED",
    "NOT_APPLICABLE",
)

CHECK_LEVEL = (
    "PASS",
    "FAIL",
    "UNCHECKED",
    "INDETERMINATE",
    "EXPIRED",
)

CHECK_TO_CANONICAL = {
    "PASS": "PASS",
    "FAIL": "FAIL",
    "UNCHECKED": "UNPROVEN",
    "INDETERMINATE": "UNPROVEN",
    "EXPIRED": "EXPIRED",
}

PASSING = ("PASS", "PASS_WITH_GAP")

_ovo_verdicts: Optional[Any] = None
_loaded = False


def _load_ovo_verdicts() -> Optional[Any]:
    global _ovo_verdicts, _loaded
    if _loaded:
        return _ovo_verdicts
    _loaded = True
    try:
        _ovo_verdicts = importlib.import_module("ovo_acceptance.verdicts")
        return _ovo_verdicts
    except ImportError:
        pass
    env = os.environ.get("OVO_LAB_HOME") or os.environ.get("OVO_ACCEPTANCE_HOME")
    candidates = []
    if env:
        candidates.append(Path(env).expanduser())
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "ovo-lab"
        if (candidate / "ovo_acceptance" / "verdicts.py").is_file():
            candidates.append(candidate)
    for root in candidates:
        root_str = str(root)
        added = root_str not in sys.path
        if added:
            sys.path.insert(0, root_str)
        try:
            _ovo_verdicts = importlib.import_module("ovo_acceptance.verdicts")
            return _ovo_verdicts
        except ImportError:
            if added and root_str in sys.path:
                sys.path.remove(root_str)
    return None


def aggregate(errors: int = 0, unchecked: int = 0, warnings: int = 0) -> str:
    """Aggregate finding counts into check-level verdict."""
    mod = _load_ovo_verdicts()
    if mod is not None:
        return str(mod.aggregate(errors=errors, unchecked=unchecked, warnings=warnings))
    if errors:
        return "FAIL"
    if unchecked:
        return "UNCHECKED"
    if warnings:
        return "PASS_WITH_GAP"
    return "PASS"


def to_canonical(verdict: str) -> str:
    """Translate check-level verdict to canonical OVO Family aggregate verdict."""
    mod = _load_ovo_verdicts()
    if mod is not None:
        return str(mod.to_canonical(verdict))
    return CHECK_TO_CANONICAL.get(verdict, verdict)


def is_pass(verdict: Optional[str]) -> bool:
    return verdict in PASSING


def using_family_module() -> bool:
    return _load_ovo_verdicts() is not None


__all__ = [
    "CANONICAL",
    "CHECK_LEVEL",
    "CHECK_TO_CANONICAL",
    "PASSING",
    "aggregate",
    "to_canonical",
    "is_pass",
    "using_family_module",
]
