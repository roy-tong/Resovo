"""Six-Arm Boat-vs-Piling Regression & Evaluation Harness (V1.0).

Implements ``docs/EVALUATION_PROTOCOL.md``:
- Evaluates deterministic Resovo Kernel regression cases (dependency
  invalidation recall, over-claim detection, missing AI disclosure, pending
  adjudication CSV, critical issue closure guard).
- Computes net gain G_current = Q(A2: Host+Resovo) - Q(A1: Host+RawWorkspace)
  and interaction gain I = G_next - G_current from structured arm scores.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

from .gate import evaluate_gate
from .receipt import run_receipt
from .schemas import Claim, Evidence, Issue, Link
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


def run_builtin_regression_bench() -> Dict[str, Any]:
    """Run deterministic offline regression checks verifying Resovo's core invariants."""
    results: List[Dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ws = root / "ws"
        ws.mkdir()
        store = ResearchStore(root / "home")
        store.create_project("reg", "Regression Fixture", workspace_root=ws)

        # Case 1: Over-claim detection without human judgment
        ms = ws / "paper.md"
        ms.write_text("# Paper\nWe independently verified all theorems.\n", encoding="utf-8")
        art = register_artifact(store, "reg", ms, role="manuscript")
        g1 = evaluate_gate(store, "reg", scope="submission_ready")
        case1_pass = (
            g1["release_state"] == "HOLD"
            and any("overclaim_vs_ledger" in b for b in g1["blockers"])
            and any("ai_disclosure_present" in b for b in g1["blockers"])
        )
        results.append({"case": "REG-01_overclaim_and_missing_disclosure", "passed": case1_pass})

        # Case 2: Typed dependency invalidation recall & zero false cascade on related_to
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
        results.append({"case": "REG-02_typed_invalidation_precision_and_recall", "passed": case2_pass})

        # Case 3: Critical issue closure guard
        store.put_primitive(
            "issue",
            Issue(
                id="I_CRIT",
                project_id="reg",
                issue_type="counterexample",
                severity="critical",
                title="Prove boundary lemma",
            ).to_dict(),
        )
        blocked_without_receipt = False
        try:
            store.close_issue("reg", "I_CRIT", receipt_ids=[], closed_by="agent")
        except ValueError:
            blocked_without_receipt = True
        rcpt = run_receipt(store, "reg", [sys.executable, "-c", "print('verified')"])
        closed = store.close_issue("reg", "I_CRIT", receipt_ids=[rcpt["receipt"]["id"]], closed_by="agent")
        case3_pass = blocked_without_receipt and closed["status"] == "RESOLVED"
        results.append({"case": "REG-03_issue_closure_requires_receipt", "passed": case3_pass})

        # Case 4: Constitution freeze blocks AI silent mutation
        blocked_ai_amend = False
        try:
            store.update_constitution("reg", {"non_goals": []}, approved_by="bot", actor_type="AI_PROPOSED")
        except PermissionError:
            blocked_ai_amend = True
        results.append({"case": "REG-04_constitution_freeze_guard", "passed": blocked_ai_amend})

    passed = sum(1 for r in results if r["passed"])
    return {
        "schema": SCHEMA_BENCH_REPORT,
        "cases_total": len(results),
        "cases_passed": passed,
        "critical_false_acceptance_rate": round((len(results) - passed) / len(results), 4),
        "results": results,
        "verdict": "PASS" if passed == len(results) else "FAIL",
    }
