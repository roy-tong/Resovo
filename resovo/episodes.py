"""Goal-Driven Research Episode Manager (V3.0 §14, V1.1.1 RES-207).

Enforces autonomous execution boundaries:
- Explicit goal, intent (discover / advance / challenge / deliver), and success conditions
- Atomic budget accounting (literature_searches, experiment_runs) including strict
  zero-budget enforcement (budget=0 denies all calls instead of unlimited!)
- Permission boundaries (approve_human_decision, modify_constitution, publish default False)
- Resumable persistent state across sessions and host agents
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .file_lock import file_lock
from .schemas import DEFAULT_EPISODE_BUDGET, DEFAULT_EPISODE_PERMISSIONS, ResearchEpisode, make_id
from .store import ResearchStore


def start_episode(
    store: ResearchStore,
    project_id: str,
    intent: str,
    goal: str,
    *,
    success_conditions: Optional[List[str]] = None,
    budget: Optional[Dict[str, int]] = None,
    permissions: Optional[Dict[str, bool]] = None,
) -> Dict[str, Any]:
    """Create and persist a new ACTIVE Research Episode."""
    default_perms = dict(DEFAULT_EPISODE_PERMISSIONS)
    if permissions:
        for k, v in permissions.items():
            if k in ("approve_human_decision", "modify_constitution", "publish") and v:
                raise PermissionError(
                    f"Episode permission '{k}' cannot be granted to autonomous agent execution."
                )
            default_perms[k] = bool(v)

    resolved_budget = (
        dict(budget) if budget is not None else dict(DEFAULT_EPISODE_BUDGET)
    )
    for bk, bv in resolved_budget.items():
        if int(bv) < 0:
            raise ValueError(f"Episode budget for '{bk}' cannot be negative: {bv}")

    ep = ResearchEpisode(
        id=make_id("EP"),
        project_id=project_id,
        intent=intent,
        goal=goal,
        success_conditions=success_conditions or [],
        budget=resolved_budget,
        permissions=default_perms,
    )
    record = store.put_primitive("episode", ep.to_dict())
    log_capability(store.home, f"resovo_episode_{intent}", "ok", detail=ep.id)
    return record


def record_episode_action(
    store: ResearchStore,
    project_id: str,
    episode_id: str,
    action: str,
    *,
    budget_key: Optional[str] = None,
    outcome: str = "ok",
    artifact_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Atomically append an action to an Episode and enforce budget limits (including 0-budget; RES-207)."""
    with file_lock(store.home / ".resovo-episode.lock"):
        ep = store.get_primitive(project_id, "episode", episode_id)
        if ep is None:
            raise KeyError(f"Unknown episode: {episode_id}")
        if ep["status"] != "ACTIVE":
            raise ValueError(
                f"Episode {episode_id} is {ep['status']} and cannot accept new actions; resume it explicitly first."
            )

        updated = dict(ep)
        usage = dict(updated.get("usage", {}))
        budget = dict(updated.get("budget", {}))
        if budget_key:
            current = int(usage.get(budget_key, 0))
            if budget_key in budget:
                limit = int(budget[budget_key])
                # RES-207: limit == 0 MUST block immediately (never treat 0 as unlimited!)
                if current >= limit:
                    updated["status"] = "STOPPED"
                    updated["stop_reason"] = "budget_exhausted"
                    updated["updated_at"] = utc_now_iso()
                    store.put_primitive("episode", updated)
                    raise RuntimeError(
                        f"Episode {episode_id} budget exhausted for '{budget_key}' ({current}/{limit})."
                    )
            usage[budget_key] = current + 1

        actions = list(updated.get("actions", []))
        actions.append(
            {
                "at": utc_now_iso(),
                "action": action,
                "budget_key": budget_key or "",
                "outcome": outcome,
                "artifact_ids": artifact_ids or [],
            }
        )
        updated["usage"] = usage
        updated["actions"] = actions
        updated["status"] = "ACTIVE"
        updated["updated_at"] = utc_now_iso()
        return store.put_primitive("episode", updated)


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


def episode_contract_required() -> bool:
    """Whether controlled execution needs an Episode contract at all.

    ``RESOVO_REQUIRE_EPISODE=1`` turns the contract on explicitly. In an
    autonomous agent environment (``RESOVO_AGENT_MODE=1``) the contract is
    required as well: an agent that simply omits ``episode_id`` must not be
    able to step around permission boundaries and budgets (RES-171). Human
    interactive sessions keep the contract optional.
    """
    return _env_flag("RESOVO_REQUIRE_EPISODE") or _env_flag("RESOVO_AGENT_MODE")


def enforce_episode_guard(
    store: ResearchStore,
    project_id: str,
    episode_id: Optional[str],
    *,
    action: str,
    required_permission: Optional[str] = None,
    budget_key: Optional[str] = None,
    artifact_ids: Optional[List[str]] = None,
    require_episode: bool = False,
) -> Optional[Dict[str, Any]]:
    """Enforce Episode permissions and atomic budget across execution entry points (RES-207).

    When ``require_episode=True``, ``RESOVO_REQUIRE_EPISODE=1`` or
    ``RESOVO_AGENT_MODE=1`` is set, calls without an ``episode_id`` are
    rejected with ``PermissionError`` before anything executes.
    """
    strict = require_episode or episode_contract_required()
    if not episode_id:
        if strict:
            trigger = (
                "RESOVO_AGENT_MODE=1" if _env_flag("RESOVO_AGENT_MODE")
                else "RESOVO_REQUIRE_EPISODE is enabled" if _env_flag("RESOVO_REQUIRE_EPISODE")
                else "the caller requires it"
            )
            raise PermissionError(
                f"Episode contract required for '{action}': provide an active episode_id ({trigger})."
            )
        return None
    with file_lock(store.home / ".resovo-episode.lock"):
        ep = store.get_primitive(project_id, "episode", episode_id)
        if ep is None:
            raise KeyError(f"Unknown episode: {episode_id}")
        if ep.get("status") != "ACTIVE":
            raise PermissionError(
                f"Episode {episode_id} is '{ep.get('status')}' (stop_reason='{ep.get('stop_reason', '')}') "
                "and cannot execute new actions; resume it explicitly first."
            )
        if required_permission:
            perms = ep.get("permissions", {}) or {}
            if not perms.get(required_permission, False):
                store._append_event(
                    project_id,
                    "episode_permission_denied",
                    {
                        "episode_id": episode_id,
                        "action": action,
                        "required_permission": required_permission,
                    },
                )
                raise PermissionError(
                    f"Episode {episode_id} lacks required permission '{required_permission}' for action '{action}'."
                )

        # Inline atomic budget deduction while holding .resovo-episode.lock
        updated = dict(ep)
        usage = dict(updated.get("usage", {}))
        budget = dict(updated.get("budget", {}))
        if budget_key:
            current = int(usage.get(budget_key, 0))
            if budget_key in budget:
                limit = int(budget[budget_key])
                if current >= limit:
                    updated["status"] = "STOPPED"
                    updated["stop_reason"] = "budget_exhausted"
                    updated["updated_at"] = utc_now_iso()
                    store.put_primitive("episode", updated)
                    raise RuntimeError(
                        f"Episode {episode_id} budget exhausted for '{budget_key}' ({current}/{limit})."
                    )
            usage[budget_key] = current + 1

        actions = list(updated.get("actions", []))
        actions.append(
            {
                "at": utc_now_iso(),
                "action": action,
                "budget_key": budget_key or "",
                "outcome": "ok",
                "artifact_ids": artifact_ids or [],
            }
        )
        updated["usage"] = usage
        updated["actions"] = actions
        updated["status"] = "ACTIVE"
        updated["updated_at"] = utc_now_iso()
        return store.put_primitive("episode", updated)


def resume_episode(
    store: ResearchStore,
    project_id: str,
    episode_id: str,
) -> Dict[str, Any]:
    with file_lock(store.home / ".resovo-episode.lock"):
        ep = store.get_primitive(project_id, "episode", episode_id)
        if ep is None:
            raise KeyError(f"Unknown episode: {episode_id}")
        if ep.get("status") == "ACTIVE":
            return ep
        if ep.get("status") != "PAUSED":
            raise ValueError(f"Episode {episode_id} is {ep.get('status')} and cannot be resumed.")
        updated = dict(ep)
        updated["status"] = "ACTIVE"
        updated["stop_reason"] = ""
        updated["updated_at"] = utc_now_iso()
        return store.put_primitive("episode", updated)


def finish_episode(
    store: ResearchStore,
    project_id: str,
    episode_id: str,
    *,
    status: str = "COMPLETED",
    stop_reason: str = "sufficient_evidence",
) -> Dict[str, Any]:
    with file_lock(store.home / ".resovo-episode.lock"):
        ep = store.get_primitive(project_id, "episode", episode_id)
        if ep is None:
            raise KeyError(f"Unknown episode: {episode_id}")
        if status not in ("PAUSED", "COMPLETED", "STOPPED", "FAILED"):
            raise ValueError(f"Invalid finish status: {status}")
        updated = dict(ep)
        updated["status"] = status
        updated["stop_reason"] = stop_reason
        updated["updated_at"] = utc_now_iso()
        return store.put_primitive("episode", updated)
