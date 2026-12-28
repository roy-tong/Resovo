"""Deterministic Study Pacing & Sample/Compute Quota Sandbox (`resovo.study-pacing-plan/1`).

Applies exact-integer Hamilton Largest Remainder apportionment (`divmod`, zero float drift)
to empirical & scientific research planning:
- Allocates exact integer study quota (e.g. primary buyer reviews, replication runs, or
  ResearchEpisode tool-call budgets) across 1-30 research days using `flat`, `ramp`, or `bell`.
- Anti-fragmentation fold-back: when a secondary research track (e.g. secondary literature sweep,
  counter-evidence stress test, or Deck compilation) receives fewer units than its minimum
  statistically/epistemically viable floor, it automatically folds back into the primary track.
- Honest boundaries: chart plots ONLY exact committed daily quota; projected closed claims /
  verified insights are deliberately coarsely rounded and prefixed with `≈` (never a guarantee
  of discovery or journal acceptance).
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .schemas import make_id, utc_now_iso
from .verdicts import aggregate as aggregate_verdicts

SCHEMA_STUDY_PACING_PLAN = "resovo.study-pacing-plan/1"
PACING_SHAPES = ("flat", "ramp", "bell")
SHAPE_DESCRIPTIONS: Dict[str, str] = {
    "flat": "Even daily verification/sampling quota across the full study window.",
    "ramp": "Start with a small pilot sample and scale up after instrumentation/hypotheses stabilize.",
    "bell": "Ramp into peak replication/analysis density before tapering for signoff and freeze.",
}
UNIT_KINDS = ("verification_runs", "primary_samples", "episode_tool_calls")
_WEIGHT_SCALE = 10000


def compute_curve_weights(days: int, shape: str) -> List[int]:
    """Return strictly positive integer daily weights for `flat`, `ramp`, or `bell`."""
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 30:
        raise ValueError("days must be an integer between 1 and 30")
    normalized = (shape or "flat").strip().lower()
    if normalized not in PACING_SHAPES:
        raise ValueError("shape must be one of %s" % ", ".join(PACING_SHAPES))
    if days == 1:
        return [_WEIGHT_SCALE]
    weights: List[int] = []
    for idx in range(days):
        if normalized == "flat":
            w = _WEIGHT_SCALE
        elif normalized == "ramp":
            w = 5500 + (9000 * idx) // (days - 1)
        else:
            x = idx / float(days - 1)
            w = max(1000, int(round((math.exp(-(((x - 0.5) / 0.24) ** 2) / 2.0) + 0.15) * _WEIGHT_SCALE)))
        weights.append(w)
    return weights


def hamilton_allocate_int(total_units: int, weights: Sequence[int]) -> List[int]:
    """Exact-integer Hamilton largest-remainder apportionment (`divmod` only, zero float drift)."""
    if isinstance(total_units, bool) or not isinstance(total_units, int) or total_units < 0:
        raise ValueError("total_units must be a non-negative integer")
    if not weights:
        raise ValueError("weights must be non-empty")
    int_weights: List[int] = []
    for w in weights:
        if isinstance(w, bool) or not isinstance(w, int) or w < 0:
            raise ValueError("weights must be non-negative integers")
        int_weights.append(w)
    weight_sum = sum(int_weights)
    if weight_sum <= 0:
        raise ValueError("weights must sum to a positive integer")

    floors: List[int] = []
    remainders: List[Tuple[int, int, int, int]] = []
    for idx, w in enumerate(int_weights):
        quot, rem = divmod(total_units * w, weight_sum)
        floors.append(quot)
        remainders.append((rem, w, -idx, idx))

    leftover = total_units - sum(floors)
    remainders.sort(reverse=True)
    for k in range(leftover):
        floors[remainders[k][3]] += 1
    return floors


def _coarse_round(val: float) -> int:
    q = max(0, int(round(val)))
    if q < 10:
        return q
    if q < 50:
        return int(round(q / 5.0)) * 5
    if q < 200:
        return int(round(q / 10.0)) * 10
    return int(round(q / 25.0)) * 25


def build_study_pacing_plan(
    *,
    total_quota: int,
    days: int = 14,
    shape: str = "ramp",
    unit_kind: str = "verification_runs",
    primary_track: str = "primary_empirical",
    secondary_tracks: Optional[Sequence[Mapping[str, Any]]] = None,
    min_track_quota: int = 15,
    units_per_claim_closure: int = 10,
    readiness_score: Optional[int] = None,
    start_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute exact integer study pacing schedule with anti-fragmentation fold-back and honest boundaries."""
    if isinstance(total_quota, bool) or not isinstance(total_quota, int) or total_quota <= 0:
        raise ValueError("total_quota must be a positive integer")
    if isinstance(min_track_quota, bool) or not isinstance(min_track_quota, int) or min_track_quota < 0:
        raise ValueError("min_track_quota must be a non-negative integer")
    if isinstance(units_per_claim_closure, bool) or not isinstance(units_per_claim_closure, int) or units_per_claim_closure <= 0:
        raise ValueError("units_per_claim_closure must be a positive integer")
    norm_unit = (unit_kind or "verification_runs").strip().lower()
    if norm_unit not in UNIT_KINDS:
        raise ValueError("unit_kind must be one of %s" % ", ".join(UNIT_KINDS))
    prim = (primary_track or "primary_empirical").strip()
    norm_shape = (shape or "ramp").strip().lower()
    weights = compute_curve_weights(days, norm_shape)

    # Track allocation with deterministic minimum-sample fold-back into primary track
    track_allocations: Dict[str, int] = {}
    rollovers: List[Dict[str, Any]] = []
    remaining_for_primary = total_quota
    seen = {prim}
    total_sec_bps = 0

    for item in secondary_tracks or ():
        tr = str(item.get("track") or "").strip()
        if not tr or tr in seen:
            continue
        seen.add(tr)
        share_pct = float(item.get("share_pct") or 0.0)
        if share_pct <= 0.0:
            continue
        share_bps = int(round(share_pct * 100))
        total_sec_bps += share_bps
        if total_sec_bps > 8000:
            raise ValueError("secondary track shares cannot exceed 80%")
        allocated = (total_quota * share_bps) // 10000
        floor = int(item["min_quota"]) if item.get("min_quota") is not None else min_track_quota
        if allocated <= 0 or (floor > 0 and allocated < floor):
            rollovers.append({
                "from_track": tr,
                "to_track": prim,
                "requested_share_pct": round(share_pct, 2),
                "attempted_quota": allocated,
                "required_min_quota": floor,
                "reason": "below_minimum_statistical_power_floor_folded_to_primary",
            })
        else:
            track_allocations[tr] = allocated
            remaining_for_primary -= allocated

    track_allocations = {prim: remaining_for_primary, **track_allocations}

    # Exact Hamilton daily schedule per surviving track (zero drift both per-day and overall)
    per_track_daily = {
        tr: hamilton_allocate_int(q, weights)
        for tr, q in track_allocations.items()
    }
    daily_totals = [
        sum(per_track_daily[tr][idx] for tr in track_allocations)
        for idx in range(days)
    ]

    start = date.fromisoformat(start_date) if start_date else (date.today() + timedelta(days=1))
    schedule: List[Dict[str, Any]] = []
    cumulative = 0
    for idx, day_units in enumerate(daily_totals):
        cumulative += day_units
        schedule.append({
            "day_index": idx + 1,
            "date": (start + timedelta(days=idx)).isoformat(),
            "committed_quota": day_units,
            "cumulative_quota": cumulative,
            "weight": round(weights[idx] / float(_WEIGHT_SCALE), 4),
            "track_quota": {tr: per_track_daily[tr][idx] for tr in track_allocations},
        })

    readiness_gate: Dict[str, Any] = {
        "score": readiness_score,
        "threshold": 75,
        "status": "NOT_PROVIDED",
        "pre_decision_warning": False,
        "warning": None,
    }
    readiness_factor = 1.0
    if readiness_score is not None:
        if isinstance(readiness_score, bool) or not isinstance(readiness_score, int) or not 0 <= readiness_score <= 100:
            raise ValueError("readiness_score must be an integer between 0 and 100")
        readiness_factor = max(0.55, min(1.10, readiness_score / 85.0))
        if readiness_score >= 75:
            readiness_gate["status"] = "READY"
        else:
            readiness_gate["status"] = "NEEDS_EVIDENCE_FIX"
            readiness_gate["pre_decision_warning"] = True
            readiness_gate["warning"] = (
                "立项 / 实验前警告：证据体检分 %d/100 低于 75 分门槛，建议先修复合成伪证、缺失分母或过期回执再投入研究资源。"
                % readiness_score
            )

    base_closures = (track_allocations[prim] / float(units_per_claim_closure)) * readiness_factor
    lo = _coarse_round(base_closures * 0.70)
    hi = max(lo, _coarse_round(base_closures * 1.25))

    insufficient_primary = min_track_quota > 0 and track_allocations[prim] < min_track_quota
    gaps = int(bool(readiness_gate["pre_decision_warning"])) + int(bool(rollovers))
    verdict = "BLOCKED" if insufficient_primary else aggregate_verdicts(warnings=gaps)

    return {
        "schema": SCHEMA_STUDY_PACING_PLAN,
        "plan_id": make_id("SPL"),
        "created_at": utc_now_iso(),
        "verdict": verdict,
        "unit_kind": norm_unit,
        "committed_total_quota": total_quota,
        "average_daily_quota": total_quota // days,
        "days": days,
        "shape": norm_shape,
        "shape_description": SHAPE_DESCRIPTIONS[norm_shape],
        "start_date": start.isoformat(),
        "end_date": (start + timedelta(days=days - 1)).isoformat(),
        "primary_track": prim,
        "min_track_quota": min_track_quota,
        "track_allocations": track_allocations,
        "rollovers": rollovers,
        "readiness_gate": readiness_gate,
        "chart_contract": {
            "plots_deterministic_quota_only": True,
            "projected_closures_plotted": False,
            "note": "图表仅绘制确定性整数配额（样本数/复算次数/调用额度）；预期闭环主张区间故意粗取整并标 ≈，绝非发现或录用承诺。",
        },
        "estimated_closures": {
            "metric": "potentially_closable_claims",
            "units_per_claim_closure": units_per_claim_closure,
            "approx_low": lo,
            "approx_high": hi,
            "display_range": "≈ %d–%d" % (lo, hi),
            "not_a_discovery_guarantee": True,
            "framing_note": "确定性配额按 Hamilton 最大余数法严丝合缝；预期可闭环主张数仅作研究规划参考（≈），不构成统计显著或顶刊录用承诺。",
        },
        "schedule": schedule,
        "exact_sum_verified": sum(daily_totals) == total_quota and cumulative == total_quota,
    }
