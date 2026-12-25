"""OVO Family canonical verdict bridge for Resovo.

Tries to import ``ovo_acceptance.verdicts`` when ``ovo-lab`` is available on
``sys.path`` or in a sibling directory, and falls back to the exact canonical
OVO Lab verdict vocabulary so Resovo stays zero-dependency standalone.
"""
from __future__ import annotations

import importlib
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
    """Use an installed ovo-lab verdicts module, else the canonical standalone fallback.

    Never scans ancestor directories or mutates sys.path. Only a genuinely absent
    ovo_acceptance package triggers the zero-dependency fallback; PermissionError,
    SyntaxError or broken installed-package imports propagate and are reported.
    """
    global _ovo_verdicts, _loaded
    if _loaded:
        return _ovo_verdicts
    try:
        _ovo_verdicts = importlib.import_module("ovo_acceptance.verdicts")
    except ModuleNotFoundError as exc:
        if exc.name and (exc.name == "ovo_acceptance" or exc.name.startswith("ovo_acceptance.")):
            _ovo_verdicts = None
        else:
            _loaded = True
            raise
    _loaded = True
    return _ovo_verdicts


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
