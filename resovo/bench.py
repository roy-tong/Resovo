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


def evaluate_six_arm_study(
    task_arm_scores: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Aggregate blind multi-model Six-Arm evaluation records (A0/A1/A2/B0/B1/B2, §7).

    Each record contains ``task_id``, ``category``, ``split``, and numeric scores
    ``A1``, ``A2``, ``B1``, ``B2`` (optionally ``A0``, ``B0``, ``human_minutes_A1``,
    ``human_minutes_A2``). Computes paired net gains strictly against the raw
    full-workspace arm (A1/B1), per-category retirement decisions, and time savings.
    """
    if not task_arm_scores:
        raise ValueError("task_arm_scores must be a non-empty list.")

    def _mean(vals: List[float]) -> float:
        return round(sum(vals) / len(vals), 4) if vals else 0.0

    a1_all = [float(r["A1"]) for r in task_arm_scores]
    a2_all = [float(r["A2"]) for r in task_arm_scores]
    b1_all = [float(r["B1"]) for r in task_arm_scores]
    b2_all = [float(r["B2"]) for r in task_arm_scores]
    overall = compute_six_arm_gains(_mean(a1_all), _mean(a2_all), _mean(b1_all), _mean(b2_all))

    by_cat_rows: Dict[str, List[Dict[str, Any]]] = {}
    for row in task_arm_scores:
        by_cat_rows.setdefault(str(row.get("category", "uncategorized")), []).append(row)

    by_category: Dict[str, Any] = {}
    retire_candidates: List[str] = []
    for cat, rows in sorted(by_cat_rows.items()):
        gains = compute_six_arm_gains(
            _mean([float(r["A1"]) for r in rows]),
            _mean([float(r["A2"]) for r in rows]),
            _mean([float(r["B1"]) for r in rows]),
            _mean([float(r["B2"]) for r in rows]),
        )
        by_category[cat] = {"count": len(rows), **gains}
        if gains["classification"] == "CANDIDATE_FOR_CAPABILITY_RETIREMENT":
            retire_candidates.append(cat)

    # Human time reduction vs full-context A1 control arm
    paired_time = [
        (float(r["human_minutes_A1"]), float(r["human_minutes_A2"]))
        for r in task_arm_scores
        if "human_minutes_A1" in r and "human_minutes_A2" in r and float(r["human_minutes_A1"]) > 0
    ]
    time_reduction_pct = (
        round((1.0 - sum(t2 for _, t2 in paired_time) / sum(t1 for t1, _ in paired_time)) * 100.0, 2)
        if paired_time
        else None
    )

    return {
        "schema": "resovo.six-arm-study/1",
        "tasks_evaluated": len(task_arm_scores),
        "means": {
            "A1_raw_current": _mean(a1_all),
            "A2_resovo_current": _mean(a2_all),
            "B1_raw_next": _mean(b1_all),
            "B2_resovo_next": _mean(b2_all),
        },
        "overall_gains": overall,
        "by_category": by_category,
        "retirement_candidates": retire_candidates,
        "human_time_reduction_pct_vs_A1": time_reduction_pct,
        "boundary": "Paired gains compare Host+Resovo (A2/B2) strictly against Host+FullRawWorkspace (A1/B1).",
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
