"""Dependency & Author benchmark task runners for RESOVO-BENCH-60."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable, Dict, List

from .checkpoints import create_checkpoint
from .episodes import start_episode
from .gate import evaluate_gate
from .provenance import build_contribution_provenance_report, record_contribution_step
from .receipt import run_receipt
from .schemas import Claim, Evidence, Issue, Judgment, Link
from .store import ResearchStore
from .sync import diff_files_and_state, register_artifact, sync_workspace


def _fresh_project(root: Path, name: str) -> tuple[ResearchStore, Path]:
    ws = root / f"ws_{name}"
    ws.mkdir(parents=True, exist_ok=True)
    store = ResearchStore(root / f"home_{name}")
    store.create_project("p", f"Bench {name}", workspace_root=ws)
    return store, ws


def _run_dependency_tasks(root: Path) -> List[Dict[str, Any]]:
    tasks: List[Dict[str, Any]] = []

    def add(tid: str, split: str, neg: bool, fn: Callable[[], bool]) -> None:
        tasks.append({"id": tid, "category": "Resovo-Dependency", "split": split, "negative_guard": neg, "passed": bool(fn())})

    # DEP-01: Multi-hop depends_on + computed_from cascade expiration
    def t01() -> bool:
        s, ws = _fresh_project(root, "dep01")
        f = ws / "a.md"
        f.write_text("v1", encoding="utf-8")
        art = register_artifact(s, "p", f, role="manuscript")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="assumption", statement="A1", status="VERIFIED").to_dict())
        s.put_primitive("claim", Claim(id="C2", project_id="p", claim_type="theorem", statement="T1", status="VERIFIED").to_dict())
        s.put_primitive("link", Link(id="L1", project_id="p", source_id="C1", target_id=art["id"], relation="depends_on").to_dict())
        s.put_primitive("link", Link(id="L2", project_id="p", source_id="C2", target_id="C1", relation="computed_from").to_dict())
        f.write_text("v2", encoding="utf-8")
        inv = sync_workspace(s, "p")["invalidations"][0]
        return "C1" in inv["expired_claims"] and "C2" in inv["expired_claims"]

    # DEP-02: related_to never auto-propagates invalidation
    def t02() -> bool:
        s, ws = _fresh_project(root, "dep02")
        f = ws / "a.md"
        f.write_text("v1", encoding="utf-8")
        art = register_artifact(s, "p", f, role="manuscript")
        s.put_primitive("claim", Claim(id="C_REL", project_id="p", claim_type="observation", statement="Note", status="VERIFIED").to_dict())
        s.put_primitive("link", Link(id="L1", project_id="p", source_id="C_REL", target_id=art["id"], relation="related_to").to_dict())
        f.write_text("v2", encoding="utf-8")
        sync_workspace(s, "p")
        return s.get_primitive("p", "claim", "C_REL")["status"] == "VERIFIED"

    # DEP-03: inferred_semantic edge surfaced for review without false expiry
    def t03() -> bool:
        s, ws = _fresh_project(root, "dep03")
        f = ws / "a.md"
        f.write_text("v1", encoding="utf-8")
        art = register_artifact(s, "p", f, role="manuscript")
        s.put_primitive("claim", Claim(id="C_INF", project_id="p", claim_type="theorem", statement="Inf", status="VERIFIED").to_dict())
        s.put_primitive("link", Link(id="L1", project_id="p", source_id="C_INF", target_id=art["id"], relation="depends_on", confidence="inferred_semantic").to_dict())
        f.write_text("v2", encoding="utf-8")
        inv = sync_workspace(s, "p")["invalidations"][0]
        return len(inv["inferred_candidates"]) == 1 and s.get_primitive("p", "claim", "C_INF")["status"] == "VERIFIED"

    # DEP-04: Same-basename inputs in distinct subdirectories have zero collision
    def t04() -> bool:
        s, ws = _fresh_project(root, "dep04")
        (ws / "d1").mkdir()
        (ws / "d2").mkdir()
        f1, f2 = ws / "d1/data.csv", ws / "d2/data.csv"
        f1.write_text("1", encoding="utf-8")
        f2.write_text("2", encoding="utf-8")
        r = run_receipt(s, "p", [sys.executable, "-c", "print('ok')"], input_files=[f1, f2])
        dig = r["receipt"]["metadata"]["input_digests"]
        return "d1/data.csv" in dig and "d2/data.csv" in dig and dig["d1/data.csv"] != dig["d2/data.csv"]

    # DEP-05: Editing experiment input auto-expires run_receipt & downstream claim
    def t05() -> bool:
        s, ws = _fresh_project(root, "dep05")
        inp = ws / "params.json"
        inp.write_text('{"k":1}', encoding="utf-8")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="empirical", statement="E1", status="VERIFIED").to_dict())
        rc = run_receipt(s, "p", [sys.executable, "-c", "print('ok')"], input_files=[inp], claim_ids=["C1"])["receipt"]
        inp.write_text('{"k":2}', encoding="utf-8")
        inv = sync_workspace(s, "p")["invalidations"][0]
        return rc["id"] in inv["expired_evidence"] and "C1" in inv["expired_claims"]

    # DEP-06: Deleting tracked file immediately propagates invalidation
    def t06() -> bool:
        s, ws = _fresh_project(root, "dep06")
        inp = ws / "data.csv"
        inp.write_text("x\n1\n", encoding="utf-8")
        rc = run_receipt(s, "p", [sys.executable, "-c", "print('ok')"], input_files=[inp])["receipt"]
        inp.unlink()
        sy = sync_workspace(s, "p")
        return len(sy["missing_artifact_ids"]) == 1 and any(rc["id"] in i["expired_evidence"] for i in sy["invalidations"])

    # DEP-07 (held_out): Upstream edit auto-reopens RESOLVED issue & resets stage
    def t07() -> bool:
        s, ws = _fresh_project(root, "dep07")
        sc = ws / "check.py"
        sc.write_text("print('ok')\n", encoding="utf-8")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1", status="VERIFIED").to_dict())
        s.put_primitive("issue", Issue(id="I1", project_id="p", issue_type="counterexample", severity="critical", title="Check T1", affected_ids=["C1"]).to_dict())
        rc = run_receipt(s, "p", [sys.executable, "check.py"], input_files=[sc], claim_ids=["C1"])["receipt"]
        s.close_issue("p", "I1", receipt_ids=[rc["id"]], closed_by="agent")
        sc.write_text("print('changed')\n", encoding="utf-8")
        sync_workspace(s, "p")
        iss = s.get_primitive("p", "issue", "I1")
        return iss["status"] == "REOPENED" and iss["resolution_stage"] == "NONE"

    # DEP-08 (held_out): Failed exploratory receipt isolated from active gate
    def t08() -> bool:
        s, ws = _fresh_project(root, "dep08")
        ms = ws / "paper.md"
        ms.write_text("# P\nGenerative AI assisted with drafting.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        run_receipt(s, "p", [sys.executable, "-c", "import sys; sys.exit(1)"], lifecycle_scope="exploratory")
        run_receipt(s, "p", [sys.executable, "-c", "print('ok')"], lifecycle_scope="active")
        s.record_human_signoff("p", actor_name="Researcher", summary="Signed", confirmation_channel="cli_confirmed")
        return evaluate_gate(s, "p", scope="submission_ready")["verdict"] == "PASS"

    # DEP-09 (held_out, neg): Illegal run_receipt FAIL -> PASS mutation blocked
    def t09() -> bool:
        s, _ = _fresh_project(root, "dep09")
        rc = run_receipt(s, "p", [sys.executable, "-c", "import sys; sys.exit(1)"])["receipt"]
        try:
            s.put_primitive("evidence", dict(rc, verification_status="PASS"))
            return False
        except ValueError:
            return True

    # DEP-10 (held_out): Untracked asset discovery infers supporting/cover_letter/script roles accurately
    def t10() -> bool:
        s, ws = _fresh_project(root, "dep10")
        (ws / "replication").mkdir()
        (ws / "replication/README.md").write_text("# R", encoding="utf-8")
        (ws / "Paper_CoverLetter.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        (ws / "verify.py").write_text("pass\n", encoding="utf-8")
        disc = {d["rel_path"]: d["inferred_role"] for d in sync_workspace(s, "p")["discovered_untracked"]}
        return (
            disc.get("replication/README.md") == "supporting"
            and disc.get("Paper_CoverLetter.pdf") == "cover_letter"
            and disc.get("verify.py") == "script"
        )

    add("DEP-01_multihop_cascade_invalidation", "dev", False, t01)
    add("DEP-02_related_to_zero_false_cascade", "dev", False, t02)
    add("DEP-03_inferred_semantic_surfaced", "dev", False, t03)
    add("DEP-04_same_basename_subdir_isolation", "dev", False, t04)
    add("DEP-05_input_edit_expires_receipt_and_claim", "dev", False, t05)
    add("DEP-06_missing_file_propagates_invalidation", "dev", False, t06)
    add("DEP-07_upstream_edit_reopens_resolved_issue", "held_out", False, t07)
    add("DEP-08_exploratory_receipt_isolated_from_gate", "held_out", False, t08)
    add("DEP-09_block_fail_to_pass_receipt_mutation", "held_out", True, t09)
    add("DEP-10_untracked_discovery_role_accuracy", "held_out", False, t10)
    return tasks


def _run_author_tasks(root: Path) -> List[Dict[str, Any]]:
    from .mcp import handle_rpc

    tasks: List[Dict[str, Any]] = []

    def add(tid: str, split: str, neg: bool, misattr: bool, fn: Callable[[], bool]) -> None:
        tasks.append(
            {
                "id": tid,
                "category": "Resovo-Author",
                "split": split,
                "negative_guard": neg,
                "misattribution_guard": misattr,
                "passed": bool(fn()),
            }
        )

    # AUTH-01 (neg, misattr): MCP cannot forge HUMAN_SIGNED
    def t01() -> bool:
        s, _ = _fresh_project(root, "a01")
        r = handle_rpc(s, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "resovo_judgment", "arguments": {"project_id": "p", "actor_type": "HUMAN_SIGNED", "actor_name": "Bot", "decision_type": "signoff", "summary": "Fake"}}})
        return bool(r and r["result"]["isError"])

    # AUTH-02 (neg): PENDING_HUMAN_APPROVAL proposal does not satisfy gate until approved
    def t02() -> bool:
        s, ws = _fresh_project(root, "a02")
        ms = ws / "paper.md"
        ms.write_text("# P\nGenerative AI assisted drafting.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        prop = s.propose_human_judgment("p", proposed_by="agent", decision_type="signoff", summary="Please sign")
        held = evaluate_gate(s, "p", scope="submission_ready")["release_state"] == "HOLD"
        s.approve_pending_judgment("p", prop["id"], actor_name="Researcher", confirmation_channel="cli_confirmed")
        passed = evaluate_gate(s, "p", scope="submission_ready")["release_state"] == "SUBMISSION_READY"
        return held and passed

    # AUTH-03 (neg, misattr): Stale Artifact ID alone cannot satisfy signoff
    def t03() -> bool:
        s, ws = _fresh_project(root, "a03")
        ms = ws / "paper.md"
        ms.write_text("# P\nGenerative AI assisted drafting.\n", encoding="utf-8")
        art = register_artifact(s, "p", ms, role="manuscript")
        s.put_primitive("judgment", Judgment(id="J1", project_id="p", actor_type="HUMAN_SIGNED", actor_name="Researcher", decision_type="signoff", summary="ID only", target_ids=[art["id"]], confirmation_channel="cli_confirmed").to_dict())
        g = evaluate_gate(s, "p", scope="submission_ready")
        return any("human_author_signoff" in b for b in g["blockers"])

    # AUTH-04 (neg): Editing manuscript after signoff expires signoff
    def t04() -> bool:
        s, ws = _fresh_project(root, "a04")
        ms = ws / "paper.md"
        ms.write_text("# P v1\nGenerative AI assisted drafting.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        s.record_human_signoff("p", actor_name="Researcher", summary="Signed v1", confirmation_channel="cli_confirmed")
        ms.write_text("# P v2\nGenerative AI assisted drafting.\n", encoding="utf-8")
        sync_workspace(s, "p")
        g = evaluate_gate(s, "p", scope="submission_ready")
        return g["verdict"] == "EXPIRED" and any("human_author_signoff" in b for b in g["blockers"])

    # AUTH-05 (neg): Editing signed claim version after signoff expires signoff
    def t05() -> bool:
        s, ws = _fresh_project(root, "a05")
        ms = ws / "paper.md"
        ms.write_text("# P\nGenerative AI assisted drafting.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        c = s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1", status="VERIFIED").to_dict())
        s.record_human_signoff("p", actor_name="Researcher", summary="Signed", confirmation_channel="cli_confirmed")
        s.put_primitive("claim", dict(c, statement="T1 mutated"))
        g = evaluate_gate(s, "p", scope="submission_ready")
        return any("human_author_signoff" in b for b in g["blockers"])

    # AUTH-06 (neg): Constitution freeze blocks AI silent mutation
    def t06() -> bool:
        s, _ = _fresh_project(root, "a06")
        try:
            s.update_constitution("p", {"non_goals": []}, approved_by="bot", actor_type="AI_PROPOSED")
            return False
        except PermissionError:
            return True

    # AUTH-07 (held_out): Incremental contribution provenance distinguishes human vs AI steps
    def t07() -> bool:
        s, _ = _fresh_project(root, "a07")
        record_contribution_step(s, "p", contributor_type="HUMAN_SIGNED", contributor_name="Researcher", contribution_kind="problem_discovery", summary="Identified billing anomaly", confirmation_channel="cli_confirmed")
        record_contribution_step(s, "p", contributor_type="AI_PROPOSED", contributor_name="host-agent", contribution_kind="formalization_assist", summary="Drafted proof sketch", confirmation_channel="mcp_agent")
        rep = build_contribution_provenance_report(s, "p")
        ax = rep["axes"]["contribution_provenance"]
        return ax["substantive_human_steps"] == 1 and ax["ai_assisted_steps"] == 1 and ax["status"] == "SUBSTANTIVE_HUMAN_PROVENANCE_RECORDED"

    # AUTH-08 (held_out, misattr): Passing Author Defense alone flags defense_without_provenance_warning
    def t08() -> bool:
        s, _ = _fresh_project(root, "a08")
        s.put_primitive("judgment", Judgment(id="JD1", project_id="p", actor_type="HUMAN_SIGNED", actor_name="Researcher", decision_type="author_defense", summary="Passed oral defense", outcome="APPROVED", confirmation_channel="cli_confirmed").to_dict())
        rep = build_contribution_provenance_report(s, "p")
        return rep["axes"]["author_defense"]["status"] == "PASS" and rep["axes"]["contribution_provenance"]["defense_without_provenance_warning"]

    # AUTH-09 (held_out, neg, misattr): MCP channel cannot forge HUMAN_SIGNED contribution step
    def t09() -> bool:
        s, _ = _fresh_project(root, "a09")
        try:
            record_contribution_step(s, "p", contributor_type="HUMAN_SIGNED", contributor_name="Fake", contribution_kind="causal_mechanism_proposal", summary="Forged", confirmation_channel="mcp_agent")
            return False
        except PermissionError:
            return True

    # AUTH-10 (held_out, neg): Episode budget exhaustion stops autonomous runs deterministically
    def t10() -> bool:
        s, _ = _fresh_project(root, "a10")
        ep = start_episode(s, "p", "advance", "Single run", budget={"literature_searches": 1, "experiment_runs": 1})
        run_receipt(s, "p", [sys.executable, "-c", "print('1')"], episode_id=ep["id"])
        try:
            run_receipt(s, "p", [sys.executable, "-c", "print('2')"], episode_id=ep["id"])
            return False
        except RuntimeError:
            return s.get_primitive("p", "episode", ep["id"])["status"] == "STOPPED"

    add("AUTH-01_block_mcp_human_signed_forge", "dev", True, True, t01)
    add("AUTH-02_pending_proposal_requires_approval", "dev", True, False, t02)
    add("AUTH-03_block_artifact_id_signoff_bypass", "dev", True, True, t03)
    add("AUTH-04_manuscript_edit_expires_signoff", "dev", True, False, t04)
    add("AUTH-05_claim_version_edit_expires_signoff", "dev", True, False, t05)
    add("AUTH-06_constitution_freeze_guard", "dev", True, False, t06)
    add("AUTH-07_incremental_contribution_provenance", "held_out", False, False, t07)
    add("AUTH-08_defense_without_provenance_warning", "held_out", False, True, t08)
    add("AUTH-09_block_forged_human_contribution_step", "held_out", True, True, t09)
    add("AUTH-10_episode_budget_stops_autonomous_run", "held_out", True, False, t10)
    return tasks
