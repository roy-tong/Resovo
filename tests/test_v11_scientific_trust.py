"""Comprehensive V1.1 Scientific Trust, Negative Integrity & Adversarial Tests (RES-101..RES-118)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from resovo.bench import evaluate_six_arm_study, run_builtin_regression_bench
from resovo.benchmark_suite import run_full_60_task_benchmark
from resovo.checkpoints import (
    create_checkpoint,
    get_checkpoint,
    list_checkpoints,
    verify_checkpoint_integrity,
)
from resovo.cli import main as cli_main
from resovo.discovery import record_go_no_go, register_opportunity
from resovo.episodes import start_episode
from resovo.gate import evaluate_gate
from resovo.literature import extract_and_register_references
from resovo.mcp import handle_rpc
from resovo.progress import build_progress_report
from resovo.receipt import run_receipt
from resovo.schemas import Claim, Evidence, Issue, Judgment, Link
from resovo.skill_assets import install_skill, verify_skill_bundle
from resovo.store import ResearchStore
from resovo.sync import diff_files_and_state, register_artifact, sync_workspace


def _make_minimal_pdf(lines: list[str]) -> bytes:
    """Create a minimal valid single-page PDF containing literal text lines."""
    escaped = [ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for ln in lines]
    stream_lines = ["BT", "/F1 12 Tf", "72 720 Td"]
    for idx, ln in enumerate(escaped):
        if idx > 0:
            stream_lines.append("0 -16 Td")
        stream_lines.append(f"({ln}) Tj")
    stream_lines.append("ET")
    stream_body = "\n".join(stream_lines).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /Contents 4 0 R >> endobj\n",
        (
            f"4 0 obj << /Length {len(stream_body)} >>\nstream\n".encode("ascii")
            + stream_body
            + b"\nendstream\nendobj\n"
        ),
    ]
    buf = bytearray(b"%PDF-1.4\n")
    for obj in objs:
        buf.extend(obj)
    buf.extend(b"%%EOF\n")
    return bytes(buf)


class TestV11ScientificTrust(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ws = self.root / "ws"
        self.ws.mkdir()
        self.store = ResearchStore(self.root / "home")
        self.store.create_project("p", "Scientific Trust Paper", workspace_root=self.ws)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    # --- RES-101 & RES-102: Immutable Checkpoints & True Inter-Version Delta Q ---
    def test_checkpoints_and_true_delta_q_reject_false_progress(self) -> None:
        # Without any checkpoint, existing verified claim must NOT report 'improved'
        self.store.put_primitive(
            "claim",
            Claim(
                id="CLM-OLD",
                project_id="p",
                claim_type="empirical",
                statement="Pre-existing verified claim from V6",
                status="VERIFIED",
            ).to_dict(),
        )
        no_cp_report = build_progress_report(self.store, "p")
        self.assertEqual(no_cp_report["comparison_mode"], "no_baseline_checkpoint")
        self.assertEqual(no_cp_report["delta_q_vector"]["E_evidence"], "indeterminate")
        self.assertEqual(no_cp_report["overall_scientific_progress"], "NO_VERIFIED_DELTA")

        # Create immutable checkpoint V6
        cp_v6 = create_checkpoint(self.store, "p", label="V6", note="Baseline after V6")
        self.assertTrue(verify_checkpoint_integrity(cp_v6))
        with self.assertRaises(ValueError):
            create_checkpoint(self.store, "p", label="V6")  # immutable duplicate label rejected

        # Tampering detection on checkpoint copy
        tampered = dict(cp_v6)
        tampered["label"] = "V6-hacked"
        self.assertFalse(verify_checkpoint_integrity(tampered))

        # Identical state at V7 => NO_VERIFIED_DELTA, E_evidence == unchanged (NOT improved!)
        prog_same = build_progress_report(self.store, "p", baseline_checkpoint="V6")
        self.assertEqual(prog_same["comparison_mode"], "checkpoint_to_live_delta")
        self.assertEqual(prog_same["overall_scientific_progress"], "NO_VERIFIED_DELTA")
        self.assertEqual(prog_same["delta_q_vector"]["E_evidence"], "unchanged")
        self.assertEqual(prog_same["delta_q_vector"]["T_theory"], "unchanged")

        # Prose-only file diff with no new verification => TEXT_CHANGED_NO_NEW_VERIFICATION
        f1 = self.ws / "v6.md"
        f2 = self.ws / "v7.md"
        f1.write_text("# Paper\nOriginal sentence.\n", encoding="utf-8")
        f2.write_text("# Paper\nPolished sentence.\n", encoding="utf-8")
        diff_res = diff_files_and_state(self.store, "p", f1, f2, from_checkpoint="V6")
        self.assertEqual(diff_res["progress_signal"], "TEXT_CHANGED_NO_NEW_VERIFICATION")

        # Now add genuine new verified theorem & new passing receipt => VERIFIED_ADVANCEMENT
        self.store.put_primitive(
            "claim",
            Claim(
                id="CLM-THM",
                project_id="p",
                claim_type="theorem",
                statement="New Theorem 2 under non-convex cost",
                status="VERIFIED",
            ).to_dict(),
        )
        run_receipt(self.store, "p", [sys.executable, "-c", "print('new_pass')"])
        cp_v7 = create_checkpoint(self.store, "p", label="V7")
        self.assertEqual(len(list_checkpoints(self.store, "p")), 2)
        self.assertEqual(get_checkpoint(self.store, "p", "previous")["label"], "V6")

        prog_v6_v7 = build_progress_report(self.store, "p", baseline_checkpoint="V6", target_checkpoint="V7")
        self.assertEqual(prog_v6_v7["overall_scientific_progress"], "VERIFIED_ADVANCEMENT")
        self.assertEqual(prog_v6_v7["delta_q_vector"]["T_theory"], "improved")
        self.assertEqual(prog_v6_v7["delta_q_vector"]["E_evidence"], "improved")
        self.assertEqual(prog_v6_v7["delta_q_vector"]["R_reproducibility"], "improved")

    # --- RES-103 & RES-104: 3-Tier Issue Closure, Relevance, Validity & Independence ---
    def test_issue_closure_enforces_validity_relevance_independence_and_stages(self) -> None:
        self.store.put_primitive(
            "claim",
            Claim(id="CLM-T1", project_id="p", claim_type="theorem", statement="Boundary lemma", status="PROPOSED").to_dict(),
        )
        self.store.put_primitive(
            "claim",
            Claim(id="CLM-OTHER", project_id="p", claim_type="observation", statement="Other claim", status="OBSERVED").to_dict(),
        )
        self.store.put_primitive(
            "issue",
            Issue(
                id="ISS-LEMMA",
                project_id="p",
                issue_type="counterexample",
                severity="critical",
                title="Prove boundary lemma",
                affected_ids=["CLM-T1"],
            ).to_dict(),
        )

        # 1. Failed receipt MUST be rejected
        failed_rcpt = run_receipt(self.store, "p", [sys.executable, "-c", "import sys; sys.exit(1)"], claim_ids=["CLM-T1"])
        with self.assertRaises(ValueError):
            self.store.close_issue("p", "ISS-LEMMA", receipt_ids=[failed_rcpt["receipt"]["id"]], closed_by="agent")

        # 2. Expired evidence MUST be rejected
        self.store.put_primitive(
            "evidence",
            Evidence(
                id="EVID-EXP",
                project_id="p",
                evidence_class="analytical_proof",
                summary="Old proof",
                verification_status="EXPIRED",
            ).to_dict(),
        )
        self.store.put_primitive(
            "link",
            Link(id="L-EXP", project_id="p", source_id="CLM-T1", target_id="EVID-EXP", relation="verified_against").to_dict(),
        )
        with self.assertRaises(ValueError):
            self.store.close_issue("p", "ISS-LEMMA", receipt_ids=["EVID-EXP"], closed_by="agent")

        # 3. Unrelated passing receipt linked to CLM-OTHER MUST be rejected for ISS-LEMMA
        other_script = self.ws / "other.py"
        other_script.write_text("print('other')\n", encoding="utf-8")
        unrelated = run_receipt(
            self.store,
            "p",
            [sys.executable, "other.py"],
            input_files=[other_script],
            claim_ids=["CLM-OTHER"],
        )
        with self.assertRaises(ValueError):
            self.store.close_issue("p", "ISS-LEMMA", receipt_ids=[unrelated["receipt"]["id"]], closed_by="agent")

        # 4. Ungrounded same-codebase inline command even when linked to CLM-T1 can only reach EXECUTION_COMPLETED, NOT RESOLVED
        inline = run_receipt(
            self.store,
            "p",
            [sys.executable, "-c", "print('verified')"],
            claim_ids=["CLM-T1"],
        )
        staged = self.store.advance_issue_stage(
            "p",
            "ISS-LEMMA",
            stage="EXECUTION_COMPLETED",
            receipt_ids=[inline["receipt"]["id"]],
            actor="agent",
        )
        self.assertEqual(staged["status"], "OPEN")
        self.assertEqual(staged["resolution_stage"], "EXECUTION_COMPLETED")

        with self.assertRaises(ValueError):
            self.store.close_issue("p", "ISS-LEMMA", receipt_ids=[inline["receipt"]["id"]], closed_by="agent")

        # 5. Grounded verification script with declared input_files linked to CLM-T1 succeeds
        lemma_script = self.ws / "check_lemma.py"
        lemma_script.write_text("assert sum([1, 2, 3]) == 6\n", encoding="utf-8")
        grounded = run_receipt(
            self.store,
            "p",
            [sys.executable, "check_lemma.py"],
            input_files=[lemma_script],
            claim_ids=["CLM-T1"],
        )
        ev_accepted = self.store.advance_issue_stage(
            "p",
            "ISS-LEMMA",
            stage="EVIDENCE_ACCEPTED",
            receipt_ids=[grounded["receipt"]["id"]],
            actor="agent",
        )
        self.assertEqual(ev_accepted["status"], "OPEN")
        self.assertEqual(ev_accepted["resolution_stage"], "EVIDENCE_ACCEPTED")

        resolved = self.store.close_issue("p", "ISS-LEMMA", receipt_ids=[grounded["receipt"]["id"]], closed_by="agent")
        self.assertEqual(resolved["status"], "RESOLVED")
        self.assertEqual(resolved["resolution_stage"], "SCIENTIFIC_ISSUE_RESOLVED")

    # --- RES-105 & RES-106: Independent Human Signoff Entry & Strict SHA-256 + Version Binding ---
    def test_mcp_cannot_forge_human_signed_and_signoff_strictly_binds_hash_and_versions(self) -> None:
        ms = self.ws / "paper.md"
        ms.write_text("# Paper\n## AI-Assistance Disclosure\nAI assisted.\n", encoding="utf-8")
        ms_art = register_artifact(self.store, "p", ms, role="manuscript")
        run_receipt(self.store, "p", [sys.executable, "-c", "print('ok')"])
        self.store.put_primitive(
            "claim",
            Claim(id="CLM-1", project_id="p", claim_type="theorem", statement="T1", status="VERIFIED").to_dict(),
        )

        # 1. MCP attempting direct HUMAN_SIGNED must fail
        forged = handle_rpc(
            self.store,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "resovo_judgment",
                    "arguments": {
                        "project_id": "p",
                        "actor_type": "HUMAN_SIGNED",
                        "actor_name": "FakeHuman",
                        "decision_type": "signoff",
                        "summary": "Forged",
                        "target_ids": [ms_art["sha256"]],
                    },
                },
            },
        )
        self.assertTrue(forged["result"]["isError"])

        # 2. MCP CAN submit a PENDING_HUMAN_APPROVAL proposal (does NOT satisfy gate!)
        prop_rpc = handle_rpc(
            self.store,
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "resovo_judgment",
                    "arguments": {
                        "project_id": "p",
                        "actor_type": "AI_PROPOSED",
                        "actor_name": "host-agent",
                        "decision_type": "signoff",
                        "summary": "Ready for human final signoff",
                        "target_ids": ["CLM-1"],
                        "propose_human_approval": True,
                    },
                },
            },
        )
        self.assertFalse(prop_rpc["result"]["isError"])
        prop = json.loads(prop_rpc["result"]["content"][0]["text"])
        self.assertEqual(prop["outcome"], "PENDING_HUMAN_APPROVAL")

        g_before = evaluate_gate(self.store, "p", scope="submission_ready")
        self.assertEqual(g_before["release_state"], "HOLD")

        # 3. Direct Artifact ID signoff without SHA-256 must NOT satisfy gate
        self.store.put_primitive(
            "judgment",
            Judgment(
                id="JDG-ARTID-ONLY",
                project_id="p",
                actor_type="HUMAN_SIGNED",
                actor_name="Roy.Tong",
                decision_type="signoff",
                summary="By ID only",
                target_ids=[ms_art["id"]],
                confirmation_channel="cli_confirmed",
            ).to_dict(),
        )
        g_artid = evaluate_gate(self.store, "p", scope="submission_ready")
        self.assertEqual(g_artid["release_state"], "HOLD")
        self.assertTrue(any("human_author_signoff" in b for b in g_artid["blockers"]))

        # 4. Human approves proposal via CLI `resovo approve --confirm-human` => binds SHA-256 & claim version
        rc = cli_main(
            [
                "--home",
                str(self.store.home),
                "approve",
                "--project",
                "p",
                "--proposal-id",
                prop["id"],
                "--by",
                "Roy.Tong",
                "--confirm-human",
            ]
        )
        self.assertEqual(rc, 0)
        g_signed = evaluate_gate(self.store, "p", scope="submission_ready")
        self.assertEqual(g_signed["release_state"], "SUBMISSION_READY")
        self.assertEqual(g_signed["verdict"], "PASS")

        # 5. Editing manuscript invalidates signoff (EXPIRED) even though Artifact ID stays identical!
        ms.write_text("# Paper v2 edited\n## AI-Assistance Disclosure\nAI assisted.\n", encoding="utf-8")
        sync_workspace(self.store, "p")
        g_after_edit = evaluate_gate(self.store, "p", scope="submission_ready")
        self.assertEqual(g_after_edit["release_state"], "HOLD")
        self.assertEqual(g_after_edit["verdict"], "EXPIRED")
        self.assertTrue(any("human_author_signoff" in b for b in g_after_edit["blockers"]))

        # 6. Re-sign via CLI `resovo signoff --confirm-human`, then edit CLM-1 version => signoff expires!
        rc2 = cli_main(
            [
                "--home",
                str(self.store.home),
                "signoff",
                "--project",
                "p",
                "--by",
                "Roy.Tong",
                "--summary",
                "Signed v2",
                "--confirm-human",
            ]
        )
        self.assertEqual(rc2, 0)
        self.assertEqual(evaluate_gate(self.store, "p", scope="submission_ready")["verdict"], "PASS")

        c_cur = self.store.get_primitive("p", "claim", "CLM-1")
        c_upd = dict(c_cur, statement="T1 silently edited after signoff")
        self.store.put_primitive("claim", c_upd)
        g_after_claim = evaluate_gate(self.store, "p", scope="submission_ready")
        self.assertEqual(g_after_claim["release_state"], "HOLD")
        self.assertTrue(any("human_author_signoff" in b for b in g_after_claim["blockers"]))

    # --- RES-107 & RES-113: Relative-Path Input Keys, Auto-Linking, Missing-File Invalidation & Discovery ---
    def test_input_auto_linking_no_basename_collision_missing_file_invalidation_and_discovery(self) -> None:
        dir_a = self.ws / "exp_a"
        dir_b = self.ws / "exp_b"
        dir_a.mkdir()
        dir_b.mkdir()
        data_a = dir_a / "data.csv"
        data_b = dir_b / "data.csv"
        data_a.write_text("x\n1\n", encoding="utf-8")
        data_b.write_text("x\n2\n", encoding="utf-8")

        self.store.put_primitive(
            "claim",
            Claim(id="CLM-EXP", project_id="p", claim_type="empirical", statement="Dual dataset result", status="VERIFIED").to_dict(),
        )
        res = run_receipt(
            self.store,
            "p",
            [sys.executable, "-c", "print('ran')"],
            input_files=[data_a, data_b],
            claim_ids=["CLM-EXP"],
        )
        digests = res["receipt"]["metadata"]["input_digests"]
        self.assertIn("exp_a/data.csv", digests)
        self.assertIn("exp_b/data.csv", digests)
        self.assertNotEqual(digests["exp_a/data.csv"], digests["exp_b/data.csv"])
        self.assertEqual(len(res["input_links"]), 2)

        # Editing exp_b/data.csv automatically expires BOTH the run_receipt AND downstream CLM-EXP!
        data_b.write_text("x\n999\n", encoding="utf-8")
        sync1 = sync_workspace(self.store, "p")
        self.assertEqual(len(sync1["changed"]), 1)
        inv1 = sync1["invalidations"][0]
        self.assertIn(res["receipt"]["id"], inv1["expired_evidence"])
        self.assertIn("CLM-EXP", inv1["expired_claims"])

        # Re-run fresh receipt & verify missing-file deletion ALSO propagates invalidation!
        cur_exp = self.store.get_primitive("p", "claim", "CLM-EXP")
        self.store.put_primitive("claim", dict(cur_exp, statement="Re-verified", status="VERIFIED"))
        res2 = run_receipt(
            self.store,
            "p",
            [sys.executable, "-c", "print('ran2')"],
            input_files=[data_a],
            claim_ids=["CLM-EXP"],
        )
        data_a.unlink()
        sync2 = sync_workspace(self.store, "p")
        self.assertEqual(len(sync2["missing_artifact_ids"]), 1)
        self.assertTrue(
            any(res2["receipt"]["id"] in inv["expired_evidence"] for inv in sync2["invalidations"])
        )
        self.assertEqual(self.store.get_primitive("p", "claim", "CLM-EXP")["status"], "EXPIRED")

        # RES-113: Untracked new research asset auto-discovered and optionally auto-registered
        new_note = self.ws / "appendix.md"
        new_note.write_text("# Appendix\nProof details.\n", encoding="utf-8")
        sync3 = sync_workspace(self.store, "p")
        self.assertTrue(any(d["rel_path"] == "appendix.md" for d in sync3["discovered_untracked"]))
        sync4 = sync_workspace(self.store, "p", register_discovered=True)
        self.assertTrue(any(r["rel_path"] == "appendix.md" for r in sync4["newly_registered"]))

    # --- RES-108 & RES-112: Exploratory Isolation, STOP Regression Fix & Venue Policy ---
    def test_exploratory_isolation_and_venue_policy_gate(self) -> None:
        ms = self.ws / "manuscript.md"
        ms.write_text("# Paper\nNo disclosure yet.\n", encoding="utf-8")
        register_artifact(self.store, "p", ms, role="manuscript")

        # Venue ISR requires AI disclosure already at review_ready
        g_isr = evaluate_gate(self.store, "p", scope="review_ready", target_venue="ISR")
        self.assertEqual(g_isr["release_state"], "HOLD")
        self.assertEqual(g_isr["venue_policy"]["matched_profile"], "ISR")
        self.assertTrue(any("ai_disclosure_present" in b for b in g_isr["blockers"]))

        # Add disclosure, formal passing receipt, STOP a rejected opportunity, add failed exploratory run
        ms.write_text("# Paper\n## AI-Assistance Disclosure\nAI assisted drafting.\n", encoding="utf-8")
        sync_workspace(self.store, "p")
        run_receipt(self.store, "p", [sys.executable, "-c", "print('active_ok')"], lifecycle_scope="active")
        run_receipt(self.store, "p", [sys.executable, "-c", "import sys; sys.exit(2)"], lifecycle_scope="exploratory")
        opp = register_opportunity(self.store, "p", "Rejected dead-end framing")
        record_go_no_go(self.store, "p", opp["opportunity"]["id"], "STOP", actor_name="Roy.Tong", rationale="Weak tension")
        self.assertEqual(
            self.store.get_primitive("p", "claim", opp["opportunity"]["id"])["lifecycle_scope"],
            "rejected_history",
        )
        self.store.record_human_signoff("p", actor_name="Roy.Tong", summary="Signed", confirmation_channel="cli_confirmed")

        g_sub = evaluate_gate(self.store, "p", scope="submission_ready", target_venue="ISR")
        self.assertEqual(g_sub["release_state"], "SUBMISSION_READY")
        self.assertEqual(g_sub["verdict"], "PASS")
        self.assertEqual(g_sub["excluded_history_counts"]["claims_non_active"], 1)
        self.assertEqual(g_sub["excluded_history_counts"]["evidence_non_active"], 1)

    # --- RES-109 & RES-110: Unified Schema/State-Transition Validation & Episode Enforcement ---
    def test_put_primitive_validation_transitions_versioning_and_episode_enforcement(self) -> None:
        # Invalid schema / enum directly passed to put_primitive MUST be rejected
        with self.assertRaises(ValueError):
            self.store.put_primitive("claim", {"id": "C-BAD", "project_id": "p", "claim_type": "bogus", "statement": "x", "status": "PROPOSED"})

        # Monotonic version increment & illegal state transition REFUTED -> VERIFIED blocked
        c1 = self.store.put_primitive(
            "claim",
            Claim(id="C-TR", project_id="p", claim_type="hypothesis", statement="H1", status="REFUTED").to_dict(),
        )
        self.assertEqual(c1["version"], 1)
        with self.assertRaises(ValueError):
            self.store.put_primitive("claim", dict(c1, status="VERIFIED"))
        c2 = self.store.put_primitive("claim", dict(c1, status="CONTESTED"))
        self.assertEqual(c2["version"], 2)

        # run_receipt FAIL -> PASS mutation MUST be blocked
        fail_r = run_receipt(self.store, "p", [sys.executable, "-c", "import sys; sys.exit(1)"])["receipt"]
        with self.assertRaises(ValueError):
            self.store.put_primitive("evidence", dict(fail_r, verification_status="PASS"))

        # RES-110: Episode budget enforced directly by run_receipt & MCP resovo_receipt_run
        ep = start_episode(
            self.store,
            "p",
            "advance",
            "Run single experiment",
            budget={"literature_searches": 1, "experiment_runs": 1},
        )
        ok_r = run_receipt(self.store, "p", [sys.executable, "-c", "print('1')"], episode_id=ep["id"])
        self.assertEqual(ok_r["verification_status"], "PASS")
        with self.assertRaises(RuntimeError):
            run_receipt(self.store, "p", [sys.executable, "-c", "print('2')"], episode_id=ep["id"])
        ep_after = self.store.get_primitive("p", "episode", ep["id"])
        self.assertEqual(ep_after["status"], "STOPPED")
        self.assertEqual(ep_after["stop_reason"], "budget_exhausted")

        # Stopped episode cannot be revived to ACTIVE via put_primitive
        with self.assertRaises(ValueError):
            self.store.put_primitive("episode", dict(ep_after, status="ACTIVE"))

        # Episode lacking create_artifacts blocks MCP resovo_record
        ro_ep = start_episode(
            self.store,
            "p",
            "challenge",
            "Read-only audit",
            permissions={"create_artifacts": False},
        )
        denied = handle_rpc(
            self.store,
            {
                "jsonrpc": "2.0",
                "id": 77,
                "method": "tools/call",
                "params": {
                    "name": "resovo_record",
                    "arguments": {
                        "project_id": "p",
                        "episode_id": ro_ep["id"],
                        "kind": "claim",
                        "payload": {"claim_type": "observation", "statement": "Should be denied"},
                    },
                },
            },
        )
        self.assertTrue(denied["result"]["isError"])
        self.assertIn("PermissionError", denied["result"]["content"][0]["text"])

    # --- RES-114: PDF Asset Scanning & Reference Extraction ---
    def test_pdf_overclaim_disclosure_and_reference_extraction(self) -> None:
        pdf_path = self.ws / "draft.pdf"
        pdf_path.write_bytes(
            _make_minimal_pdf(
                [
                    "A Study on Agent Economics",
                    "We independently verified all proofs in Section 3.",
                    "References",
                    "[1] Townsend (1979) Costly State Verification, doi: 10.1016/0022-0531(79)90031-0",
                ]
            )
        )
        register_artifact(self.store, "p", pdf_path, role="manuscript")

        # Gate MUST detect over-claim & missing AI disclosure inside the PDF!
        g = evaluate_gate(self.store, "p", scope="submission_ready")
        self.assertEqual(g["release_state"], "HOLD")
        joined = "\n".join(g["blockers"])
        self.assertIn("overclaim_vs_ledger", joined)
        self.assertIn("ai_disclosure_present", joined)

        # Reference extraction MUST extract the DOI reference from the PDF!
        refs = extract_and_register_references(self.store, "p")
        self.assertGreaterEqual(refs["added_count"], 1)

        # Unreadable/corrupt/binary-garbage PDF MUST report UNCHECKED (never silently PASS!)
        ws_bad = self.root / "ws_bad"
        ws_bad.mkdir()
        self.store.create_project("p_bad", "Bad PDF", workspace_root=ws_bad)
        bad_pdf = ws_bad / "scanned.pdf"
        bad_pdf.write_bytes(b"%PDF-1.4\n/Encrypt 1 0 R\n%%EOF\n")
        garbage_pdf = ws_bad / "binary_stream.pdf"
        garbage_pdf.write_bytes(b"%PDF-1.4\n1 0 obj\nstream\nBT (\xe8\xe8\xff\xff\xff\xff\xff\xff) Tj ET\nendstream\nendobj\n%%EOF\n")
        register_artifact(self.store, "p_bad", bad_pdf, role="manuscript")
        register_artifact(self.store, "p_bad", garbage_pdf, role="manuscript")
        g_bad = evaluate_gate(self.store, "p_bad", scope="submission_ready")
        self.assertEqual(g_bad["release_state"], "HOLD")
        overclaim_chk = [c for c in g_bad["checks"] if c["check"] == "overclaim_vs_ledger"][0]
        self.assertEqual(overclaim_chk["status"], "UNCHECKED")
        self.assertIn("binary_stream.pdf", overclaim_chk["detail"])

    # --- RES-115 & RES-117: Bundled Skill Verification & Bench Metric Separation ---
    def test_skill_bundle_install_and_bench_metric_separation(self) -> None:
        info = verify_skill_bundle()
        self.assertTrue(info["valid"])
        self.assertIn("SKILL.md", info["files"])

        dest = self.root / "host_skills"
        installed = install_skill(dest)
        self.assertTrue((Path(installed["destination"]) / "SKILL.md").is_file())
        self.assertTrue((Path(installed["destination"]) / "references" / "author-defense.md").is_file())

        bench = run_builtin_regression_bench()
        self.assertEqual(bench["verdict"], "PASS")
        self.assertEqual(bench["regression_pass_rate"], 1.0)
        self.assertGreaterEqual(bench["critical_negative_cases_total"], 5)
        self.assertEqual(bench["critical_false_acceptances"], 0)
        self.assertEqual(bench["critical_false_acceptance_rate"], 0.0)

    def test_60_task_benchmark_and_six_arm_study_pipeline(self) -> None:
        b60 = run_full_60_task_benchmark()
        self.assertEqual(b60["cases_total"], 60)
        self.assertEqual(b60["cases_passed"], 60, f"Failed benchmark tasks: {b60['failed_task_ids']}")
        self.assertEqual(b60["verdict"], "PASS")
        self.assertEqual(b60["splits"]["dev"]["total"], 36)
        self.assertEqual(b60["splits"]["held_out"]["total"], 24)
        self.assertEqual(b60["scientific_kpis"]["critical_false_acceptance_rate"], 0.0)
        self.assertEqual(b60["scientific_kpis"]["human_misattribution_failures"], 0)

        study = evaluate_six_arm_study(
            [
                {"task_id": "T1", "category": "Resovo-Dependency", "A1": 0.60, "A2": 0.95, "B1": 0.70, "B2": 0.98, "human_minutes_A1": 40, "human_minutes_A2": 20},
                {"task_id": "T2", "category": "Resovo-Heuristic", "A1": 0.70, "A2": 0.75, "B1": 0.92, "B2": 0.88, "human_minutes_A1": 20, "human_minutes_A2": 15},
                {"task_id": "T3", "category": "Resovo-Heuristic", "A1": 0.72, "A2": 0.76, "B1": 0.94, "B2": 0.89, "human_minutes_A1": 20, "human_minutes_A2": 15},
                {"task_id": "T4", "category": "Resovo-Heuristic", "A1": 0.71, "A2": 0.74, "B1": 0.93, "B2": 0.885, "human_minutes_A1": 20, "human_minutes_A2": 15},
            ]
        )
        self.assertIn("Resovo-Heuristic", study["retirement_candidates"])
        self.assertEqual(study["by_category"]["Resovo-Dependency"]["classification"], "DURABLE_FLOOR_VALUE")
        self.assertGreater(study["human_time_reduction_pct_vs_A1"], 30.0)


if __name__ == "__main__":
    unittest.main()
