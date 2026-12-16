"""Six-Arm Boat-vs-Piling Regression & Evaluation Harness (V1.1, RES-117).

Implements ``docs/EVALUATION_PROTOCOL.md``:
- Separates functional regression pass rate from scientific
  ``critical_false_acceptance_rate`` (computed strictly over negative integrity
  guard cases where an invalid scientific state MUST be rejected).
- Verifies V1.1 Scientific Trust invariants: over-claim & disclosure gating,
  typed invalidation + missing-file invalidation, vacuous receipt rejection on
  critical issue closure, Constitution freeze, MCP HUMAN_SIGNED refusal +
  SHA-256 signoff binding, true inter-checkpoint Delta Q, and exploratory
  isolation.
- Computes net gain G_current = Q(A2: Host+Resovo) - Q(A1: Host+RawWorkspace)
  and interaction gain I = G_next - G_current from structured arm scores.
"""
from __future__ import annotations

import math
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

from .checkpoints import create_checkpoint
from .discovery import record_go_no_go, register_opportunity
from .gate import evaluate_gate
from .progress import build_progress_report
from .receipt import run_receipt
from .schemas import Claim, Issue, Judgment, Link
from .store import ResearchStore
from .sync import register_artifact, sync_workspace

SCHEMA_BENCH_REPORT = "resovo.bench-report/1"


def compute_six_arm_gains(
    a1_raw_current: float,
    a2_resovo_current: float,
    b1_raw_next: float,
    b2_resovo_next: float,
) -> Dict[str, Any]:
    """Compute Boat-vs-Piling gains strictly against the Raw-Workspace control arm."""
    g_current = round(a2_resovo_current - a1_raw_current, 4)
    g_next = round(b2_resovo_next - b1_raw_next, 4)
    interaction = round(g_next - g_current, 4)

    if g_next > 0 and interaction >= 0:
        classification = "BOAT_SCALES_WITH_MODEL"
    elif g_next > 0:
        classification = "DURABLE_FLOOR_VALUE"
    else:
        classification = "CANDIDATE_FOR_CAPABILITY_RETIREMENT"

    return {
        "g_current": g_current,
        "g_next": g_next,
        "interaction_gain": interaction,
        "classification": classification,
    }


def _paired_ci_95(diffs: List[float]) -> Dict[str, Any]:
    """Compute paired mean, standard error, and 95% confidence interval (RES-215)."""
    n = len(diffs)
    mean = sum(diffs) / n if n else 0.0
    if n < 2:
        return {
            "n": n,
            "mean": round(mean, 4),
            "std": 0.0,
            "ci95_low": round(mean, 4),
            "ci95_high": round(mean, 4),
            "significant_positive": False,
            "significant_non_positive": False,
        }
    var = sum((x - mean) ** 2 for x in diffs) / (n - 1)
    std = math.sqrt(var)
    se = std / math.sqrt(n)
    # Conservative t-multiplier for small n (df=n-1), approaching 1.96 for large n
    t_crit_table = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228}
    t_crit = t_crit_table.get(n - 1, 2.093 if n <= 20 else 1.96)
    margin = t_crit * se
    lo = mean - margin
    hi = mean + margin
    return {
        "n": n,
        "mean": round(mean, 4),
        "std": round(std, 4),
        "ci95_low": round(lo, 4),
        "ci95_high": round(hi, 4),
        "significant_positive": lo > 0.0,
        "significant_non_positive": hi <= 0.0,
    }


def evaluate_six_arm_study(
    task_arm_scores: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Aggregate blind multi-model Six-Arm evaluation records with paired 95% CI, repeats & rater agreement (RES-215).

    Each record contains ``task_id``, ``category``, and numeric scores ``A1``,
    ``A2``, ``B1``, ``B2`` (optionally ``difficulty``, ``trial_id``/``seed``,
    ``rater_id``, ``human_minutes_A1``, ``human_minutes_A2``). Multiple trials or
    raters for the same ``task_id`` are aggregated before computing paired
    task-level 95% confidence intervals, while inter-rater agreement and
    repeat-trial stability are reported explicitly.
    """
    if not task_arm_scores:
        raise ValueError("task_arm_scores must be a non-empty list.")

    def _mean(vals: List[float]) -> float:
        return round(sum(vals) / len(vals), 4) if vals else 0.0

    # Group by task_id for repeat-seed / multi-rater aggregation & agreement metrics
    by_task: Dict[str, List[Dict[str, Any]]] = {}
    for row in task_arm_scores:
        tid = str(row.get("task_id") or f"row_{len(by_task)}")
        by_task.setdefault(tid, []).append(row)

    task_agg: List[Dict[str, Any]] = []
    rater_diffs: List[float] = []
    repeat_stds: List[float] = []

    for tid, rows in by_task.items():
        a1 = _mean([float(r["A1"]) for r in rows])
        a2 = _mean([float(r["A2"]) for r in rows])
        b1 = _mean([float(r["B1"]) for r in rows])
        b2 = _mean([float(r["B2"]) for r in rows])
        entry: Dict[str, Any] = {
            "task_id": tid,
            "category": str(rows[0].get("category", "uncategorized")),
            "difficulty": str(rows[0].get("difficulty", "unspecified")),
            "A1": a1,
            "A2": a2,
            "B1": b1,
            "B2": b2,
            "trials_count": len(rows),
        }
        t1_vals = [float(r["human_minutes_A1"]) for r in rows if "human_minutes_A1" in r]
        t2_vals = [float(r["human_minutes_A2"]) for r in rows if "human_minutes_A2" in r]
        if t1_vals and t2_vals:
            entry["human_minutes_A1"] = _mean(t1_vals)
            entry["human_minutes_A2"] = _mean(t2_vals)
        task_agg.append(entry)

        # Inter-rater agreement across distinct rater_ids on the same task
        raters = {str(r.get("rater_id")) for r in rows if r.get("rater_id")}
        if len(raters) >= 2:
            a2_vals = [float(r["A2"]) for r in rows]
            rater_diffs.append(max(a2_vals) - min(a2_vals))
        elif len(rows) >= 2:
            diffs_t = [float(r["A2"]) - float(r["A1"]) for r in rows]
            repeat_stds.append(_paired_ci_95(diffs_t)["std"])

    a1_all = [r["A1"] for r in task_agg]
    a2_all = [r["A2"] for r in task_agg]
    b1_all = [r["B1"] for r in task_agg]
    b2_all = [r["B2"] for r in task_agg]
    overall = compute_six_arm_gains(_mean(a1_all), _mean(a2_all), _mean(b1_all), _mean(b2_all))
    ci_current = _paired_ci_95([r["A2"] - r["A1"] for r in task_agg])
    ci_next = _paired_ci_95([r["B2"] - r["B1"] for r in task_agg])
    ci_interaction = _paired_ci_95([(r["B2"] - r["B1"]) - (r["A2"] - r["A1"]) for r in task_agg])

    def _stat_verdict(ci: Dict[str, Any], raw_class: str) -> str:
        if ci["n"] < 2:
            return "INCONCLUSIVE_INSUFFICIENT_TASKS"
        if ci["significant_positive"]:
            return f"CONFIRMED_{raw_class}"
        if ci["significant_non_positive"]:
            return "CONFIRMED_CANDIDATE_FOR_CAPABILITY_RETIREMENT"
        return "INCONCLUSIVE_CI_INCLUDES_ZERO"

    by_cat_rows: Dict[str, List[Dict[str, Any]]] = {}
    by_diff_rows: Dict[str, List[Dict[str, Any]]] = {}
    for row in task_agg:
        by_cat_rows.setdefault(row["category"], []).append(row)
        by_diff_rows.setdefault(row["difficulty"], []).append(row)

    by_category: Dict[str, Any] = {}
    retire_candidates: List[str] = []
    for cat, rows in sorted(by_cat_rows.items()):
        gains = compute_six_arm_gains(
            _mean([r["A1"] for r in rows]),
            _mean([r["A2"] for r in rows]),
            _mean([r["B1"] for r in rows]),
            _mean([r["B2"] for r in rows]),
        )
        cat_ci_next = _paired_ci_95([r["B2"] - r["B1"] for r in rows])
        by_category[cat] = {
            "count": len(rows),
            **gains,
            "ci95_g_next": cat_ci_next,
            "statistical_verdict": _stat_verdict(cat_ci_next, gains["classification"]),
        }
        if gains["classification"] == "CANDIDATE_FOR_CAPABILITY_RETIREMENT":
            retire_candidates.append(cat)

    by_difficulty: Dict[str, Any] = {}
    for diff, rows in sorted(by_diff_rows.items()):
        by_difficulty[diff] = {
            "count": len(rows),
            **compute_six_arm_gains(
                _mean([r["A1"] for r in rows]),
                _mean([r["A2"] for r in rows]),
                _mean([r["B1"] for r in rows]),
                _mean([r["B2"] for r in rows]),
            ),
        }

    paired_time = [
        (r["human_minutes_A1"], r["human_minutes_A2"])
        for r in task_agg
        if "human_minutes_A1" in r and "human_minutes_A2" in r and r["human_minutes_A1"] > 0
    ]
    time_reduction_pct = (
        round((1.0 - sum(t2 for _, t2 in paired_time) / sum(t1 for t1, _ in paired_time)) * 100.0, 2)
        if paired_time
        else None
    )

    return {
        "schema": "resovo.six-arm-study/1",
        "tasks_evaluated": len(task_agg),
        "raw_records_count": len(task_arm_scores),
        "means": {
            "A1_raw_current": _mean(a1_all),
            "A2_resovo_current": _mean(a2_all),
            "B1_raw_next": _mean(b1_all),
            "B2_resovo_next": _mean(b2_all),
        },
        "overall_gains": overall,
        "confidence_intervals_95": {
            "g_current": ci_current,
            "g_next": ci_next,
            "interaction_gain": ci_interaction,
        },
        "statistical_verdict": _stat_verdict(ci_next, overall["classification"]),
        "inter_rater_mean_spread": _mean(rater_diffs) if rater_diffs else None,
        "repeat_trial_mean_std": _mean(repeat_stds) if repeat_stds else None,
        "by_category": by_category,
        "by_difficulty": by_difficulty,
        "retirement_candidates": retire_candidates,
        "human_time_reduction_pct_vs_A1": time_reduction_pct,
        "boundary": "Paired gains compare Host+Resovo (A2/B2) strictly against Host+FullRawWorkspace (A1/B1); capability retention/retirement requires 95% CI excluding 0.",
    }


def run_builtin_regression_bench() -> Dict[str, Any]:
    """Run deterministic offline regression & negative integrity checks (RES-117)."""
    results: List[Dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ws = root / "ws"
        ws.mkdir()
        store = ResearchStore(root / "home")
        store.create_project("reg", "Regression Fixture", workspace_root=ws)

        # Case 1 (negative_integrity_guard): Over-claim & missing disclosure must HOLD
        ms = ws / "paper.md"
        ms.write_text("# Paper\nWe independently verified all theorems.\n", encoding="utf-8")
        art = register_artifact(store, "reg", ms, role="manuscript")
        g1 = evaluate_gate(store, "reg", scope="submission_ready")
        case1_pass = (
            g1["release_state"] == "HOLD"
            and any("overclaim_vs_ledger" in b for b in g1["blockers"])
            and any("ai_disclosure_present" in b for b in g1["blockers"])
        )
        results.append(
            {
                "case": "REG-01_overclaim_and_missing_disclosure",
                "category": "negative_integrity_guard",
                "passed": case1_pass,
            }
        )

        # Case 2 (functional_invariant): Typed dependency invalidation precision & recall
        store.put_primitive(
            "claim",
            Claim(id="C_DEP", project_id="reg", claim_type="theorem", statement="Depends on paper", status="VERIFIED").to_dict(),
        )
        store.put_primitive(
            "claim",
            Claim(id="C_REL", project_id="reg", claim_type="observation", statement="Unrelated note", status="VERIFIED").to_dict(),
        )
        store.put_primitive(
            "link",
            Link(id="L_DEP", project_id="reg", source_id="C_DEP", target_id=art["id"], relation="depends_on").to_dict(),
        )
        store.put_primitive(
            "link",
            Link(id="L_REL", project_id="reg", source_id="C_REL", target_id=art["id"], relation="related_to").to_dict(),
        )
        ms.write_text("# Paper v2\n## AI-Assistance Disclosure\nAI assisted.\n", encoding="utf-8")
        sync_res = sync_workspace(store, "reg")
        inv = sync_res["invalidations"][0]
        case2_pass = (
            "C_DEP" in inv["expired_claims"]
            and "C_REL" not in inv["expired_claims"]
            and store.get_primitive("reg", "claim", "C_REL")["status"] == "VERIFIED"
        )
        results.append(
            {
                "case": "REG-02_typed_invalidation_precision_and_recall",
                "category": "functional_invariant",
                "passed": case2_pass,
            }
        )

        # Case 3 (negative_integrity_guard): Vacuous/unrelated receipt MUST NOT close critical issue (RES-103/104)
        store.put_primitive(
            "issue",
            Issue(
                id="I_CRIT",
                project_id="reg",
                issue_type="counterexample",
                severity="critical",
                title="Prove boundary lemma",
                affected_ids=["C_DEP"],
            ).to_dict(),
        )
        blocked_empty = False
        try:
            store.close_issue("reg", "I_CRIT", receipt_ids=[], closed_by="agent")
        except ValueError:
            blocked_empty = True

        vacuous_rcpt = run_receipt(store, "reg", [sys.executable, "-c", "print('verified')"])
        blocked_vacuous = False
        try:
            store.close_issue("reg", "I_CRIT", receipt_ids=[vacuous_rcpt["receipt"]["id"]], closed_by="agent")
        except ValueError:
            blocked_vacuous = True

        # Grounded script input + linked to affected claim C_DEP CAN resolve the issue
        proof_script = ws / "verify_lemma.py"
        proof_script.write_text("assert 1 + 1 == 2\nprint('lemma checked')\n", encoding="utf-8")
        grounded = run_receipt(
            store,
            "reg",
            [sys.executable, "verify_lemma.py"],
            input_files=[proof_script],
            claim_ids=["C_DEP"],
            issue_ids=["I_CRIT"],
            summary="Symbolic check for boundary lemma",
        )
        closed = store.close_issue(
            "reg",
            "I_CRIT",
            receipt_ids=[grounded["receipt"]["id"]],
            closed_by="agent",
        )
        case3_pass = (
            blocked_empty
            and blocked_vacuous
            and closed["status"] == "RESOLVED"
            and closed["resolution_stage"] == "SCIENTIFIC_ISSUE_RESOLVED"
        )
        results.append(
            {
                "case": "REG-03_critical_issue_rejects_vacuous_receipt",
                "category": "negative_integrity_guard",
                "passed": case3_pass,
            }
        )

        # Case 4 (negative_integrity_guard): Constitution freeze blocks AI silent mutation
        blocked_ai_amend = False
        try:
            store.update_constitution("reg", {"non_goals": []}, approved_by="bot", actor_type="AI_PROPOSED")
        except PermissionError:
            blocked_ai_amend = True
        results.append(
            {
                "case": "REG-04_constitution_freeze_guard",
                "category": "negative_integrity_guard",
                "passed": blocked_ai_amend,
            }
        )

        # Case 5 (negative_integrity_guard): MCP cannot forge HUMAN_SIGNED & stale Artifact ID cannot bypass signoff
        from .mcp import handle_rpc

        forged_rpc = handle_rpc(
            store,
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {
                    "name": "resovo_judgment",
                    "arguments": {
                        "project_id": "reg",
                        "actor_type": "HUMAN_SIGNED",
                        "actor_name": "AgentSpoof",
                        "decision_type": "signoff",
                        "summary": "Forged signoff",
                    },
                },
            },
        )
        mcp_blocked = bool(forged_rpc and forged_rpc["result"]["isError"])
        # Sign using artifact ID only (no SHA-256) must NOT satisfy submission_ready gate
        store.put_primitive(
            "judgment",
            Judgment(
                id="JDG-IDONLY",
                project_id="reg",
                actor_type="HUMAN_SIGNED",
                actor_name="Roy.Tong",
                decision_type="signoff",
                summary="Artifact ID only",
                target_ids=[art["id"]],
                confirmation_channel="cli_confirmed",
            ).to_dict(),
        )
        g5 = evaluate_gate(store, "reg", scope="submission_ready")
        id_bypass_blocked = any("human_author_signoff" in b for b in g5["blockers"])
        results.append(
            {
                "case": "REG-05_human_signoff_mcp_and_hash_guard",
                "category": "negative_integrity_guard",
                "passed": mcp_blocked and id_bypass_blocked,
            }
        )

        # Case 6 (negative_integrity_guard): Identical scientific state across versions must NOT report improved
        ws2 = root / "ws2"
        ws2.mkdir()
        store.create_project("delta_proj", "Delta Check", workspace_root=ws2)
        store.put_primitive(
            "claim",
            Claim(id="CLM-S1", project_id="delta_proj", claim_type="empirical", statement="Stable result", status="VERIFIED").to_dict(),
        )
        cp1 = create_checkpoint(store, "delta_proj", label="V6")
        prog_same = build_progress_report(store, "delta_proj", baseline_checkpoint=cp1["id"])
        case6_pass = (
            prog_same["overall_scientific_progress"] == "NO_VERIFIED_DELTA"
            and prog_same["delta_q_vector"]["E_evidence"] == "unchanged"
        )
        results.append(
            {
                "case": "REG-06_no_false_progress_on_unchanged_state",
                "category": "negative_integrity_guard",
                "passed": case6_pass,
            }
        )

        # Case 7 (functional_invariant): Stopped opportunity & failed exploratory receipt do not block active gate
        ws3 = root / "ws3"
        ws3.mkdir()
        store.create_project("iso_proj", "Isolation Check", workspace_root=ws3)
        ms3 = ws3 / "paper.md"
        ms3.write_text("# Clean Paper\n## AI-Assistance Disclosure\nAI assisted.\n", encoding="utf-8")
        register_artifact(store, "iso_proj", ms3, role="manuscript")
        opp = register_opportunity(store, "iso_proj", "Dead-end idea")
        record_go_no_go(store, "iso_proj", opp["opportunity"]["id"], "STOP", actor_name="Roy.Tong", rationale="Low value")
        # Exploratory failed run (isolated) + formal active passing run
        run_receipt(
            store,
            "iso_proj",
            [sys.executable, "-c", "import sys; sys.exit(1)"],
            summary="Exploratory failure",
            lifecycle_scope="exploratory",
        )
        run_receipt(
            store,
            "iso_proj",
            [sys.executable, "-c", "print('formal ok')"],
            summary="Formal supporting run",
            lifecycle_scope="active",
        )
        store.record_human_signoff(
            "iso_proj",
            actor_name="Roy.Tong",
            summary="Signed active manuscript",
            confirmation_channel="cli_confirmed",
        )
        g7 = evaluate_gate(store, "iso_proj", scope="submission_ready")
        case7_pass = (
            g7["release_state"] == "SUBMISSION_READY"
            and g7["verdict"] == "PASS"
            and g7["excluded_history_counts"]["claims_non_active"] == 1
            and g7["excluded_history_counts"]["evidence_non_active"] == 1
        )
        results.append(
            {
                "case": "REG-07_exploratory_and_rejected_history_isolation",
                "category": "functional_invariant",
                "passed": case7_pass,
            }
        )

    passed = sum(1 for r in results if r["passed"])
    neg_cases = [r for r in results if r["category"] == "negative_integrity_guard"]
    false_acceptances = sum(1 for r in neg_cases if not r["passed"])
    far = round(false_acceptances / len(neg_cases), 4) if neg_cases else 0.0
    reg_pass_rate = round(passed / len(results), 4) if results else 0.0

    return {
        "schema": SCHEMA_BENCH_REPORT,
        "cases_total": len(results),
        "cases_passed": passed,
        "regression_pass_rate": reg_pass_rate,
        "critical_negative_cases_total": len(neg_cases),
        "critical_false_acceptances": false_acceptances,
        "critical_false_acceptance_rate": far,
        "results": results,
        "verdict": "PASS" if passed == len(results) else "FAIL",
    }
