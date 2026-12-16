"""Goal-Driven Research Episode Manager (V3.0 §14).

Enforces autonomous execution boundaries:
- Explicit goal, intent (discover / advance / challenge / deliver), and success conditions
- Budget accounting (literature_searches, experiment_runs)
- Permission boundaries (approve_human_decision, modify_constitution, publish default False)
- Resumable persistent state across sessions and host agents
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .schemas import ResearchEpisode, make_id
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
    default_perms = {
        "read_research_workspace": True,
        "create_artifacts": True,
        "modify_manuscript": False,
        "modify_constitution": False,
        "approve_human_decision": False,
        "publish": False,
    }
    if permissions:
        # Guard hard safety boundaries: never allow AI episode to self-grant human approval
        for k, v in permissions.items():
            if k in ("approve_human_decision", "modify_constitution", "publish") and v:
                raise PermissionError(
                    f"Episode permission '{k}' cannot be granted to autonomous agent execution."
                )
            default_perms[k] = bool(v)

    ep = ResearchEpisode(
        id=make_id("EP"),
        project_id=project_id,
        intent=intent,
        goal=goal,
        success_conditions=success_conditions or [],
        budget=budget or {"literature_searches": 20, "experiment_runs": 10},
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
    """Append an action to an Episode and enforce budget limits."""
    ep = store.get_primitive(project_id, "episode", episode_id)
    if ep is None:
        raise KeyError(f"Unknown episode: {episode_id}")
    if ep["status"] not in ("ACTIVE", "PAUSED"):
        raise ValueError(f"Episode {episode_id} is {ep['status']} and cannot accept new actions.")

    updated = dict(ep)
    usage = dict(updated.get("usage", {}))
    budget = dict(updated.get("budget", {}))
    if budget_key:
        current = int(usage.get(budget_key, 0))
        limit = int(budget.get(budget_key, 0))
        if limit > 0 and current >= limit:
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


def enforce_episode_guard(
    store: ResearchStore,
    project_id: str,
    episode_id: Optional[str],
    *,
    action: str,
    required_permission: Optional[str] = None,
    budget_key: Optional[str] = None,
    artifact_ids: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Enforce Episode permissions and budget across execution entry points (RES-110).

    When ``episode_id`` is provided, verifies the Episode is ACTIVE/PAUSED,
    checks ``required_permission``, and atomically records & deducts ``budget_key``.
    Returns the updated episode dict, or ``None`` if no ``episode_id`` was supplied.
    """
    if not episode_id:
        return None
    ep = store.get_primitive(project_id, "episode", episode_id)
    if ep is None:
        raise KeyError(f"Unknown episode: {episode_id}")
    if ep.get("status") not in ("ACTIVE", "PAUSED"):
        raise PermissionError(
            f"Episode {episode_id} is '{ep.get('status')}' (stop_reason='{ep.get('stop_reason', '')}') "
            "and cannot execute new actions."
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
    return record_episode_action(
        store,
        project_id,
        episode_id,
        action,
        budget_key=budget_key,
        artifact_ids=artifact_ids,
    )


def finish_episode(
    store: ResearchStore,
    project_id: str,
    episode_id: str,
    *,
    status: str = "COMPLETED",
    stop_reason: str = "sufficient_evidence",
) -> Dict[str, Any]:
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
