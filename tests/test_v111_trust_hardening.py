"""Targeted V1.1.1 Scientific Trust Hardening Negative & Adversarial Tests (RES-201..RES-215)."""
from __future__ import annotations
from tests.human_auth_kit import contribution_receipt, with_auto_signer

import os
import sys
import tempfile
import unittest
from pathlib import Path

from resovo.bench import evaluate_six_arm_study
from resovo.checkpoints import create_checkpoint
from resovo.cli import main as cli_main
from resovo.discovery import build_novelty_dossier
from resovo.episodes import start_episode
from resovo.gate import evaluate_gate
from resovo.mcp import handle_rpc
from resovo.progress import build_progress_report
from resovo.provenance import record_contribution_step
from resovo.receipt import run_receipt
from resovo.schemas import Claim, Evidence, Issue, Judgment, Link
from resovo.store import ResearchStore
from resovo.sync import register_artifact
from resovo.benchmark_fixtures import seed_verified_claim


class TestV111TrustHardening(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ws = self.root / "ws"
        self.ws.mkdir()
        self.store = ResearchStore(self.root / "home")
        self.store.create_project("p", "Trust Hardening Paper", workspace_root=self.ws)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    # --- RES-201: Separate Claim Proposal Authority from Scientific Verification Authority ---
    def test_mcp_cannot_self_verify_claims_evidence_or_deterministic_links(self) -> None:
        r_claim = handle_rpc(
            self.store,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "resovo_record",
                    "arguments": {
                        "project_id": "p",
                        "kind": "claim",
                        "payload": {"claim_type": "theorem", "statement": "Self-verified theorem", "status": "VERIFIED"},
                    },
                },
            },
        )
        self.assertTrue(r_claim["result"]["isError"])
        self.assertIn("PermissionError", r_claim["result"]["content"][0]["text"])

        r_ev = handle_rpc(
            self.store,
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "resovo_record",
                    "arguments": {
                        "project_id": "p",
                        "kind": "evidence",
                        "payload": {"evidence_class": "analytical_proof", "summary": "Self-asserted PASS", "verification_status": "PASS"},
                    },
                },
            },
        )
        self.assertTrue(r_ev["result"]["isError"])
        self.assertIn("PermissionError", r_ev["result"]["content"][0]["text"])

        r_lnk = handle_rpc(
            self.store,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "resovo_record",
                    "arguments": {
                        "project_id": "p",
                        "kind": "link",
                        "payload": {
                            "source_id": "C1",
                            "target_id": "E1",
                            "relation": "verified_against",
                            "confidence": "registered_deterministic",
                        },
                    },
                },
            },
        )
        self.assertTrue(r_lnk["result"]["isError"])
        self.assertIn("PermissionError", r_lnk["result"]["content"][0]["text"])

    # --- RES-202: Exclude related_to & Enforce Item-by-Item closure_criteria ---
    def test_related_to_cannot_close_issue_and_closure_criteria_enforced(self) -> None:
        self.store.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1").to_dict())
        self.store.put_primitive(
            "issue",
            Issue(
                id="I1",
                project_id="p",
                issue_type="counterexample",
                severity="critical",
                title="Prove boundary lemma",
                affected_ids=["C1"],
                closure_criteria=["Boundary holds at alpha=0", "Numerical check passes"],
            ).to_dict(),
        )
        script = self.ws / "check.py"
        script.write_text("assert True\n", encoding="utf-8")
        rcpt = run_receipt(self.store, "p", [sys.executable, "check.py"], input_files=[script])["receipt"]
        # Link ONLY via related_to => MUST be rejected!
        self.store.put_primitive(
            "link",
            Link(id="L-REL", project_id="p", source_id="C1", target_id=rcpt["id"], relation="related_to").to_dict(),
        )
        with self.assertRaises(ValueError):
            self.store.close_issue(
                "p",
                "I1",
                receipt_ids=[rcpt["id"]],
                closed_by="agent",
                satisfied_criteria=["Boundary holds at alpha=0", "Numerical check passes"],
            )

        # Now add substantive verified_against link, but omit one closure_criterion => MUST fail!
        self.store.put_primitive(
            "link",
            Link(id="L-VER", project_id="p", source_id="C1", target_id=rcpt["id"], relation="verified_against").to_dict(),
        )
        with self.assertRaises(ValueError):
            self.store.close_issue(
                "p",
                "I1",
                receipt_ids=[rcpt["id"]],
                closed_by="agent",
                satisfied_criteria=["Boundary holds at alpha=0"],
            )

        # Satisfy ALL declared criteria => succeeds!
        closed = self.store.close_issue(
            "p",
            "I1",
            receipt_ids=[rcpt["id"]],
            closed_by="agent",
            criteria_evidence_map={
                "Boundary holds at alpha=0": rcpt["id"],
                "Numerical check passes": rcpt["id"],
            },
        )
        self.assertEqual(closed["status"], "RESOLVED")
        self.assertEqual(len(closed["satisfied_criteria"]), 2)

    # --- RES-203, RES-204, RES-205: Agent-Mode CLI Block, Full Claim Signoff Coverage & Whole-Manuscript Derivation Scope ---
    @with_auto_signer
    def test_signoff_full_claim_coverage_whole_manuscript_derivation_and_agent_mode_guard(self) -> None:
        ms = self.ws / "paper.md"
        ms.write_text(
            "# Paper\nWe independently verified all theorems.\n## AI-Assistance Disclosure\nGenerative AI assisted drafting.\n",
            encoding="utf-8",
        )
        register_artifact(self.store, "p", ms, role="manuscript")
        run_receipt(self.store, "p", [sys.executable, "-c", "print('ok')"])
        seed_verified_claim(self.store, dict(id="THM-1", project_id="p", claim_type="theorem", statement="Theorem 1"))
        seed_verified_claim(self.store, dict(id="THM-2", project_id="p", claim_type="theorem", statement="Theorem 2"))

        # RES-203: EXTERNAL_REVIEWED with empty source_ref and rationale MUST be rejected
        with self.assertRaises(ValueError):
            self.store.put_primitive(
                "judgment",
                Judgment(
                    id="J-EXT-EMPTY",
                    project_id="p",
                    actor_type="EXTERNAL_REVIEWED",
                    actor_name="Reviewer 1",
                    decision_type="claim_verification",
                    summary="Checked",
                    rationale="",
                    source_ref="",
                ).to_dict(),
            )

        # RES-205: Verifying ONLY THM-1 does NOT clear whole-manuscript "verified all theorems" over-claim!
        self.store.put_primitive(
            "judgment",
            Judgment(
                id="J-PARTIAL",
                project_id="p",
                actor_type="HUMAN_SIGNED",
                actor_name="Roy.Tong",
                decision_type="claim_verification",
                summary="Verified THM-1 only",
                target_ids=["THM-1"],
                target_versions={"THM-1": int(self.store.get_primitive("p", "claim", "THM-1")["version"])},
                confirmation_channel="cli_confirmed",
            ).to_dict(),
        )
        g_partial = evaluate_gate(self.store, "p", scope="submission_ready")
        self.assertTrue(any("overclaim_vs_ledger" in b and "THM-2" in b for b in g_partial["blockers"]))

        # Covering THM-2 as well clears overclaim_vs_ledger
        self.store.put_primitive(
            "judgment",
            Judgment(
                id="J-THM2",
                project_id="p",
                actor_type="HUMAN_SIGNED",
                actor_name="Roy.Tong",
                decision_type="claim_verification",
                summary="Verified THM-2",
                target_ids=["THM-2"],
                target_versions={"THM-2": int(self.store.get_primitive("p", "claim", "THM-2")["version"])},
                confirmation_channel="cli_confirmed",
            ).to_dict(),
        )

        # RES-203: RESOVO_AGENT_MODE=1 blocks --confirm-human
        old_env = os.environ.get("RESOVO_AGENT_MODE")
        try:
            os.environ["RESOVO_AGENT_MODE"] = "1"
            rc_blocked = cli_main(["--home", str(self.store.home), "signoff", "--project", "p", "--by", "Bot", "--summary", "Spoof", "--confirm-human"])
            self.assertEqual(rc_blocked, 1)
        finally:
            if old_env is None:
                os.environ.pop("RESOVO_AGENT_MODE", None)
            else:
                os.environ["RESOVO_AGENT_MODE"] = old_env

        # Real signoff covers THM-1 & THM-2 and generates approval_receipt_sha256
        sig = self.store.record_human_signoff("p", actor_name="Roy.Tong", summary="Signed", confirmation_channel="cli_confirmed")
        self.assertEqual(len(sig["approval_receipt_sha256"]), 64)
        self.assertEqual(evaluate_gate(self.store, "p", scope="submission_ready")["verdict"], "PASS")

        # RES-204: Adding a NEW active claim THM-3 AFTER signoff MUST invalidate signoff!
        self.store.put_primitive("claim", Claim(id="THM-3", project_id="p", claim_type="empirical", statement="New post-signoff claim", status="OBSERVED").to_dict())
        g_new_claim = evaluate_gate(self.store, "p", scope="submission_ready")
        self.assertEqual(g_new_claim["release_state"], "HOLD")
        self.assertTrue(any("human_author_signoff" in b and "THM-3" in b for b in g_new_claim["blockers"]))

    # --- RES-206: Paper-Level Claim Manifest & Cross-Paper Gate Isolation ---
    @with_auto_signer
    def test_paper_level_manifest_isolates_paper_a_gate_from_paper_b_defects(self) -> None:
        (self.ws / "paper_a").mkdir()
        (self.ws / "paper_b").mkdir()
        ms_a = self.ws / "paper_a/manuscript.md"
        ms_b = self.ws / "paper_b/manuscript.md"
        ms_a.write_text("# Paper A\nGenerative AI assisted drafting.\n", encoding="utf-8")
        ms_b.write_text("# Paper B\nBroken paper.\n", encoding="utf-8")
        art_a = register_artifact(self.store, "p", ms_a, role="manuscript")
        art_b = register_artifact(self.store, "p", ms_b, role="manuscript")

        # Paper A has valid claim + passing receipt; Paper B has REFUTED claim + FAILED receipt
        seed_verified_claim(self.store, dict(id="CLM-A", project_id="p", claim_type="empirical", statement="Paper A claim", manuscript_id=art_a["id"]))
        self.store.put_primitive("claim", Claim(id="CLM-B", project_id="p", claim_type="theorem", statement="Paper B broken theorem", status="REFUTED", manuscript_id=art_b["id"]).to_dict())
        run_receipt(self.store, "p", [sys.executable, "-c", "print('a_ok')"], claim_ids=["CLM-A"], manuscript_id=art_a["id"])
        run_receipt(self.store, "p", [sys.executable, "-c", "import sys; sys.exit(1)"], claim_ids=["CLM-B"], manuscript_id=art_b["id"])
        self.store.record_human_signoff("p", actor_name="Roy.Tong", summary="Sign Paper A", manuscript_ids=[art_a["id"]], claim_ids=["CLM-A"], confirmation_channel="cli_confirmed")

        # Paper A gate MUST PASS completely isolated from Paper B!
        g_a = evaluate_gate(self.store, "p", scope="submission_ready", manuscript_ids=[art_a["id"]])
        self.assertEqual(g_a["release_state"], "SUBMISSION_READY")
        self.assertEqual(g_a["verdict"], "PASS")
        self.assertEqual(g_a["closure_counts"]["claims"], 1)

        # Paper B gate MUST FAIL!
        g_b = evaluate_gate(self.store, "p", scope="submission_ready", manuscript_ids=[art_b["id"]])
        self.assertEqual(g_b["release_state"], "HOLD")
        self.assertEqual(g_b["verdict"], "FAIL")

    # --- RES-207 & RES-211: Zero-Budget Enforcement, Require-Episode Mode & Missing Input/Output Failure ---
    def test_zero_budget_blocks_immediately_require_episode_and_missing_io_fails_receipt(self) -> None:
        # Zero budget MUST deny the very first experiment (not unlimited!)
        ep0 = start_episode(self.store, "p", "challenge", "Zero-run budget", budget={"experiment_runs": 0, "literature_searches": 0})
        with self.assertRaises(RuntimeError):
            run_receipt(self.store, "p", [sys.executable, "-c", "print('should_block')"], episode_id=ep0["id"])

        # require_episode=True blocks unscoped calls
        with self.assertRaises(PermissionError):
            run_receipt(self.store, "p", [sys.executable, "-c", "print('unscoped')"], require_episode=True)

        # RES-211: Missing declared input or missing declared output MUST FAIL receipt!
        r_miss_in = run_receipt(self.store, "p", [sys.executable, "-c", "print('ok')"], input_files=[self.ws / "nonexistent.csv"])
        self.assertEqual(r_miss_in["verification_status"], "FAIL")
        self.assertTrue(r_miss_in["receipt"]["metadata"]["missing_inputs"])

        r_miss_out = run_receipt(self.store, "p", [sys.executable, "-c", "print('ok')"], output_files=[self.ws / "not_created.json"])
        self.assertEqual(r_miss_out["verification_status"], "FAIL")
        self.assertTrue(r_miss_out["receipt"]["metadata"]["missing_outputs"])

    # --- RES-208 & RES-209: Pure Historical Checkpoint Isolation & 3-Way Scientific Progress ---
    def test_historical_checkpoint_pair_isolated_from_later_activity_and_three_way_progress(self) -> None:
        ms = self.ws / "paper.md"
        ms.write_text("# Paper\nGenerative AI assisted drafting.\n", encoding="utf-8")
        register_artifact(self.store, "p", ms, role="manuscript")
        create_checkpoint(self.store, "p", label="V6")
        seed_verified_claim(self.store, dict(id="C-V7", project_id="p", claim_type="theorem", statement="Theorem V7"))
        create_checkpoint(self.store, "p", label="V7")

        rep_before_v8 = build_progress_report(self.store, "p", baseline_checkpoint="V6", target_checkpoint="V7")
        self.assertTrue(rep_before_v8["historical_isolated"])
        self.assertEqual(rep_before_v8["overall_scientific_progress"], "VERIFIED_ADVANCEMENT")
        self.assertEqual(rep_before_v8["progress_dimensions"]["knowledge_progress"], "positive")
        self.assertEqual(rep_before_v8["progress_dimensions"]["manuscript_progress"], "improved")

        # Now add a critical counterexample AFTER V7 (in V8)!
        self.store.put_primitive("issue", Issue(id="I-V8", project_id="p", issue_type="counterexample", severity="critical", title="V8 counterexample").to_dict())

        # Comparing V6 -> V7 MUST remain 100% IDENTICAL and unaffected by V8!
        rep_after_v8 = build_progress_report(self.store, "p", baseline_checkpoint="V6", target_checkpoint="V7")
        self.assertEqual(rep_after_v8["overall_scientific_progress"], rep_before_v8["overall_scientific_progress"])
        self.assertEqual(rep_after_v8["counts"]["issues_critical_open"], 0)
        self.assertEqual(rep_after_v8["bottleneck"]["category"], rep_before_v8["bottleneck"]["category"])

        # Meanwhile V7 -> live (V8) shows positive knowledge_progress + degraded manuscript_progress!
        rep_v8 = build_progress_report(self.store, "p", baseline_checkpoint="V7")
        self.assertEqual(rep_v8["progress_dimensions"]["knowledge_progress"], "positive")
        self.assertEqual(rep_v8["progress_dimensions"]["manuscript_progress"], "degraded")

    # --- RES-210 & RES-212 & RES-215: Per-Layer Novelty Evidence, Provenance Binding & Paired 95% CI ---
    @with_auto_signer
    def test_per_layer_novelty_strict_provenance_binding_and_six_arm_paired_ci(self) -> None:
        self.store.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="Mechanism").to_dict())
        self.store.put_primitive("evidence", Evidence(id="R1", project_id="p", evidence_class="literature_primary", summary="Ref 1", verification_status="PASS").to_dict())
        self.store.put_primitive("link", Link(id="L1", project_id="p", source_id="C1", target_id="R1", relation="related_to").to_dict())

        # Generic linked ref MUST NOT satisfy N3_mechanism when layer omits its own evidence_ids!
        d = build_novelty_dossier(
            self.store,
            "p",
            "C1",
            layer_assessments={"N3_mechanism": {"status": "CHECKED", "claimed_delta": "New mechanism"}},
            adversarial_attacks={"direct_deduction": {"outcome": "SURVIVED"}},
        )
        self.assertEqual(d["layers"]["N3_mechanism"]["status"], "UNCHECKED")
        self.assertEqual(d["adversarial_checks"]["direct_deduction"]["outcome"], "UNCHECKED")

        # RES-212: Provenance step rejects nonexistent source_evidence_ids and binds real ones
        with self.assertRaises(KeyError):
            record_contribution_step(
                self.store, "p", contributor_type="HUMAN_SIGNED", contributor_name="Roy.Tong",
                contribution_kind="counterexample_discovery", summary="Found counterexample",
                source_evidence_ids=["MISSING-EV"], confirmation_channel="cli_confirmed",
            )
        receipt = contribution_receipt(
            self.store, "p", contributor_type="HUMAN_SIGNED", contributor_name="Roy.Tong",
            contribution_kind="counterexample_discovery", target_ids=["C1"], source_evidence_ids=["R1"],
        )
        step = record_contribution_step(
            self.store, "p", contributor_type="HUMAN_SIGNED", contributor_name="Roy.Tong",
            contribution_kind="counterexample_discovery", summary="Found counterexample",
            target_ids=["C1"], source_evidence_ids=["R1"], confirmation_channel="cli_confirmed",
            approval_receipt=receipt,
        )
        self.assertIn("R1", step["contribution"]["target_ids"])

        # RES-215: Six-arm study with paired 95% CI, multiple raters & difficulty strata
        study = evaluate_six_arm_study(
            [
                {"task_id": "T1", "category": "Dependency", "difficulty": "hard", "rater_id": "r1", "A1": 0.50, "A2": 0.90, "B1": 0.60, "B2": 0.95},
                {"task_id": "T1", "category": "Dependency", "difficulty": "hard", "rater_id": "r2", "A1": 0.50, "A2": 0.88, "B1": 0.60, "B2": 0.95},
                {"task_id": "T2", "category": "Dependency", "difficulty": "hard", "rater_id": "r1", "A1": 0.55, "A2": 0.92, "B1": 0.62, "B2": 0.96},
                {"task_id": "T3", "category": "Dependency", "difficulty": "medium", "rater_id": "r1", "A1": 0.52, "A2": 0.91, "B1": 0.58, "B2": 0.94},
                {"task_id": "T4", "category": "Dependency", "difficulty": "medium", "rater_id": "r1", "A1": 0.48, "A2": 0.89, "B1": 0.59, "B2": 0.95},
            ]
        )
        self.assertEqual(study["tasks_evaluated"], 4)
        self.assertTrue(study["confidence_intervals_95"]["g_next"]["significant_positive"])
        self.assertTrue(study["statistical_verdict"].startswith("CONFIRMED_"))
        self.assertAlmostEqual(study["inter_rater_mean_spread"], 0.02, places=3)
        self.assertIn("hard", study["by_difficulty"])


if __name__ == "__main__":
    unittest.main()
