"""Tests for Resovo v1.3.0 hardening & capabilities (RES-301 through RES-314)."""
from __future__ import annotations
from tests.human_auth_kit import with_auto_signer

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from resovo.bench import evaluate_six_arm_study
from resovo.cli import main as cli_main
from resovo.discovery import record_voi_calibration
from resovo.gate import evaluate_gate
from resovo.memory import (
    build_research_memory,
    build_session_handoff,
    classify_receipt_reusability,
    extract_failure_memory,
    query_cross_project_failures,
    query_research_memory,
)
from resovo.receipt import run_receipt
from resovo.schemas import Claim, Evidence, Issue, Judgment, Link
from resovo.skill_assets import verify_skill_bundle
from resovo.store import ResearchStore
from resovo.sync import register_artifact


class TestV13TrustMemoryStats(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ws = self.root / "ws"
        self.ws.mkdir()
        self.home = self.root / "home"
        self.store = ResearchStore(self.home)
        self.store.create_project("p1", "Agent Economics", workspace_root=self.ws)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_res301_memory_sync_first_and_receipt_reuse_classification(self) -> None:
        script = self.ws / "run_check.py"
        script.write_text("print('v1 ok')\n", encoding="utf-8")

        rcpt_with_input = run_receipt(
            self.store,
            "p1",
            [sys.executable, "run_check.py"],
            input_files=[script],
            summary="Grounded check",
        )
        rcpt_no_input = run_receipt(
            self.store,
            "p1",
            [sys.executable, "-c", "print('no inputs')"],
            summary="Unbound check",
        )

        # Before edit: grounded receipt is REUSABLE, unbound receipt is RECHECK_REQUIRED
        c1 = classify_receipt_reusability(self.store, "p1", rcpt_with_input["receipt"])
        c2 = classify_receipt_reusability(self.store, "p1", rcpt_no_input["receipt"])
        self.assertEqual(c1["reuse_status"], "REUSABLE")
        self.assertEqual(c2["reuse_status"], "RECHECK_REQUIRED")

        ho1 = build_session_handoff(self.store, "p1", include_cross_project_failures=False)
        self.assertTrue(ho1["sync_performed_before_projection"])
        self.assertEqual(len(ho1["already_verified_do_not_repeat"]), 1)
        self.assertEqual(ho1["already_verified_do_not_repeat"][0]["evidence_id"], rcpt_with_input["receipt"]["id"])
        self.assertEqual(len(ho1["recheck_required_receipts"]), 1)

        # Edit input script on disk -> handoff MUST auto-sync and move receipt out of REUSABLE into INVALIDATED!
        script.write_text("print('v2 changed')\n", encoding="utf-8")
        ho2 = build_session_handoff(self.store, "p1", include_cross_project_failures=False)
        self.assertEqual(ho2["sync_changes_detected"], 1)
        self.assertEqual(len(ho2["already_verified_do_not_repeat"]), 0)
        self.assertTrue(
            any(r["evidence_id"] == rcpt_with_input["receipt"]["id"] for r in ho2["invalidated_receipts"])
        )

    def test_res302_and_res311_boundary_aware_failure_memory_and_precision_query(self) -> None:
        self.store.put_primitive(
            "claim",
            Claim(
                id="CLM-MATH-NO",
                project_id="p1",
                claim_type="theorem",
                statement="Convex proof cost lemma fails by counterexample under discontinuous jumps.",
                status="REFUTED",
                lifecycle_scope="rejected_history",
                conditions=["Continuous cost assumption"],
            ).to_dict(),
        )
        self.store.put_primitive(
            "evidence",
            Evidence(
                id="EVID-PY39",
                project_id="p1",
                evidence_class="run_receipt",
                summary="Failed on Python 3.9 AttributeError int.bit_count",
                verification_status="FAIL",
                lifecycle_scope="exploratory",
            ).to_dict(),
        )

        fm = extract_failure_memory(self.store, "p1")
        by_id = {r["id"]: r for r in fm["negative_knowledge_records"]}
        self.assertEqual(by_id["CLM-MATH-NO"]["failure_reason_type"], "formal_counterexample")
        self.assertEqual(by_id["CLM-MATH-NO"]["blocks_future_work"], "conditional_under_assumptions")
        self.assertEqual(by_id["EVID-PY39"]["failure_reason_type"], "model_or_runtime_limit")
        self.assertEqual(by_id["EVID-PY39"]["blocks_future_work"], "do_not_block_revisit_when_conditions_change")

        # RES-311: Precision retrieval returns ONLY matching items, not unrelated items in the same project
        q_fail = query_cross_project_failures(self.store, query="bit_count")
        self.assertEqual(q_fail["total_failure_records"], 1)
        self.assertEqual(q_fail["items"][0]["id"], "EVID-PY39")

        q_mem = query_research_memory(self.store, query="counterexample", project_id="p1")
        self.assertGreaterEqual(q_mem["hits_count"], 1)
        self.assertTrue(all(h["item"]["id"] != "EVID-PY39" for h in q_mem["hits"]))

    def test_res303_unified_write_authority_blocks_cli_and_api_in_agent_mode(self) -> None:
        with mock.patch.dict(os.environ, {"RESOVO_AGENT_MODE": "1"}):
            # Python API blocked from self-stamping VERIFIED Claim
            with self.assertRaises(PermissionError):
                self.store.put_primitive(
                    "claim",
                    Claim(id="C-FORGE", project_id="p1", claim_type="theorem", statement="x", status="VERIFIED").to_dict(),
                )
            # CLI record judgment blocked from forging HUMAN_SIGNED
            rc = cli_main(
                [
                    "--home",
                    str(self.home),
                    "record",
                    "judgment",
                    "--project",
                    "p1",
                    "--actor-type",
                    "HUMAN_SIGNED",
                    "--actor-name",
                    "Spoof",
                    "--decision-type",
                    "signoff",
                    "--summary",
                    "Forged CLI signoff",
                ]
            )
            self.assertEqual(rc, 1)

    def test_res304_critical_issue_rejects_bare_satisfied_criteria_without_evidence_map(self) -> None:
        script = self.ws / "proof.py"
        script.write_text("print('checked')\n", encoding="utf-8")
        self.store.put_primitive(
            "claim",
            Claim(id="CLM-1", project_id="p1", claim_type="theorem", statement="Lemma 1").to_dict(),
        )
        self.store.put_primitive(
            "issue",
            Issue(
                id="ISS-1",
                project_id="p1",
                issue_type="counterexample",
                severity="critical",
                title="Verify Lemma 1 boundary",
                affected_ids=["CLM-1"],
                closure_criteria=["proof_checked", "boundary_tested"],
            ).to_dict(),
        )
        rcpt = run_receipt(
            self.store,
            "p1",
            [sys.executable, "proof.py"],
            input_files=[script],
            claim_ids=["CLM-1"],
            issue_ids=["ISS-1"],
        )
        rid = rcpt["receipt"]["id"]

        # Bare self-declared satisfied_criteria strings MUST FAIL on critical issue
        with self.assertRaises(ValueError):
            self.store.close_issue(
                "p1",
                "ISS-1",
                receipt_ids=[rid],
                closed_by="agent",
                satisfied_criteria=["proof_checked", "boundary_tested"],
            )

        # Explicit criteria_evidence_map binding every criterion to validated receipt succeeds
        closed = self.store.close_issue(
            "p1",
            "ISS-1",
            receipt_ids=[rid],
            closed_by="agent",
            criteria_evidence_map={"proof_checked": rid, "boundary_tested": rid},
        )
        self.assertEqual(closed["status"], "RESOLVED")

    def test_res305_six_arm_separates_gain_from_interaction_and_ci_retirement(self) -> None:
        # Positive G_B (~+0.20) in every task, but interaction G_B - G_A oscillates around 0!
        # Must confirm G_B > 0 (DURABLE_FLOOR_VALUE), NOT Boat scaling!
        rows = [
            {"task_id": "T1", "category": "integrity", "A1": 0.50, "A2": 0.75, "B1": 0.70, "B2": 0.90, "trial_id": "s1", "rater_id": "r1"},
            {"task_id": "T1", "category": "integrity", "A1": 0.50, "A2": 0.73, "B1": 0.70, "B2": 0.90, "trial_id": "s1", "rater_id": "r2"},
            {"task_id": "T2", "category": "integrity", "A1": 0.55, "A2": 0.70, "B1": 0.72, "B2": 0.92, "trial_id": "s1", "rater_id": "r1"},
            {"task_id": "T3", "category": "integrity", "A1": 0.48, "A2": 0.72, "B1": 0.68, "B2": 0.89, "trial_id": "s1", "rater_id": "r1"},
            {"task_id": "T4", "category": "integrity", "A1": 0.52, "A2": 0.70, "B1": 0.70, "B2": 0.91, "trial_id": "s1", "rater_id": "r1"},
            # Noisy slightly negative category whose CI crosses 0 -> must NOT be retired!
            {"task_id": "T5", "category": "noisy", "A1": 0.80, "A2": 0.85, "B1": 0.90, "B2": 0.75, "trial_id": "s1", "rater_id": "r1"},
            {"task_id": "T6", "category": "noisy", "A1": 0.80, "A2": 0.85, "B1": 0.85, "B2": 0.95, "trial_id": "s1", "rater_id": "r1"},
        ]
        res = evaluate_six_arm_study(rows)
        self.assertEqual(res["by_category"]["integrity"]["next_model_gain_verdict"], "CONFIRMED_POSITIVE_NET_GAIN")
        self.assertEqual(
            res["by_category"]["integrity"]["boat_scaling_interaction_verdict"],
            "INCONCLUSIVE_INTERACTION_CI_INCLUDES_ZERO",
        )
        self.assertEqual(
            res["by_category"]["integrity"]["statistical_verdict"],
            "CONFIRMED_DURABLE_FLOOR_VALUE",
        )
        # Noisy category with CI spanning 0 must NOT be in retirement_candidates
        self.assertNotIn("noisy", res["retirement_candidates"])
        # Inter-rater spread on T1 trial s1 is |0.75 - 0.73| = 0.02
        self.assertAlmostEqual(res["inter_rater_mean_spread"], 0.02, places=3)

    @with_auto_signer
    def test_res306_and_res308_manifest_coverage_and_version_bound_human_verification(self) -> None:
        ms = self.ws / "paper.md"
        ms.write_text(
            "# Paper\n**Theorem 1.** Proof holds.\n**Proposition 2.** Frontier holds.\n"
            "We independently checked all derivations.\n## AI-Assistance Disclosure\nAI assisted.\n",
            encoding="utf-8",
        )
        register_artifact(self.store, "p1", ms, role="manuscript")
        self.store.put_primitive(
            "claim",
            Claim(
                id="CLM-THM1",
                project_id="p1",
                claim_type="theorem",
                statement="Theorem 1 holds under convexity.",
                manuscript_anchor="Theorem 1",
            ).to_dict(),
        )
        # Human verifies CLM-THM1 at v1
        self.store.record_human_signoff(
            "p1",
            actor_name="Roy.Tong",
            summary="Verified Theorem 1 v1",
            decision_type="claim_verification",
            claim_ids=["CLM-THM1"],
            confirmation_channel="cli_confirmed",
        )
        # Now edit CLM-THM1 to v2 -> old v1 verification MUST NOT cover v2!
        self.store.put_primitive(
            "claim",
            Claim(
                id="CLM-THM1",
                project_id="p1",
                claim_type="theorem",
                statement="Theorem 1 strengthened to non-convex cost.",
                manuscript_anchor="Theorem 1",
                version=2,
            ).to_dict(),
        )
        g = evaluate_gate(self.store, "p1", scope="submission_ready")
        # RES-306: Proposition 2 detected in manuscript but missing from Claim Manifest
        self.assertIn("Proposition 2", g["coverage_metrics"]["unregistered_manuscript_claims"])
        self.assertEqual(g["coverage_metrics"]["claim_manifest_coverage"], 0.5)
        # RES-308: Stale v1 verification fails overclaim_vs_ledger after CLM-THM1 bumped to v2
        overclaim_chk = next(c for c in g["checks"] if c["check"] == "overclaim_vs_ledger")
        self.assertEqual(overclaim_chk["status"], "FAIL")
        self.assertIn("stale_versions", overclaim_chk["detail"])

    def test_res307_stale_untouched_output_fails_receipt(self) -> None:
        out_file = self.ws / "stale_result.json"
        out_file.write_text('{"old": true}\n', encoding="utf-8")

        # Command exits 0 WITHOUT touching stale_result.json -> MUST FAIL!
        stale_res = run_receipt(
            self.store,
            "p1",
            [sys.executable, "-c", "print('did nothing')"],
            output_files=[out_file],
        )
        self.assertEqual(stale_res["verification_status"], "FAIL")
        self.assertEqual(
            stale_res["receipt"]["metadata"]["output_provenance"]["stale_result.json"],
            "stale_untouched",
        )

        # Command freshly creates a new output file -> PASS with created_fresh!
        fresh_file = self.ws / "fresh_result.json"
        fresh_res = run_receipt(
            self.store,
            "p1",
            [sys.executable, "-c", "from pathlib import Path; Path('fresh_result.json').write_text('{\"ok\":1}')"],
            output_files=[fresh_file],
        )
        self.assertEqual(fresh_res["verification_status"], "PASS")
        self.assertEqual(
            fresh_res["receipt"]["metadata"]["output_provenance"]["fresh_result.json"],
            "created_fresh",
        )

    def test_res312_res313_skills_and_voi_calibration(self) -> None:
        sk = verify_skill_bundle()
        self.assertTrue(sk["valid"], f"Missing skills: {sk['missing']}")
        self.assertIn("references/synthesis.md", sk["files"])
        self.assertIn("references/decision-calibration.md", sk["files"])

        cal = record_voi_calibration(
            self.store,
            "p1",
            recommended_action="Run counterexample search on Prop 2",
            predicted_voi="High — avoids 2 weeks of invalid proof writing",
            realized_outcome="Found boundary counterexample in 10 minutes",
            uncertainty_reduced=True,
            cost_saved_or_spent="Saved ~10 hours",
            lesson_for_next_decision="Always run symbolic boundary sweep before writing full appendix proofs",
        )
        self.assertEqual(cal["outcome"], "CALIBRATED_POSITIVE_VOI")
        mem = build_research_memory(self.store, "p1")
        self.assertTrue(any(d["decision_type"] == "voi_calibration" for d in mem["decision_memory"]))

    def test_res309_study_bundle_and_datacite_doi_fallback(self) -> None:
        import io
        import json
        import urllib.error
        from unittest.mock import patch

        from resovo.literature import lookup_doi_crossref

        # 1. Crossref 404 -> automatic DataCite fallback succeeds on LIPIcs / arXiv DOIs
        datacite_json = json.dumps(
            {
                "data": {
                    "attributes": {
                        "titles": [{"title": "Hitting and Covering Affine Families"}],
                        "publicationYear": 2025,
                        "types": {"resourceTypeGeneral": "ConferencePaper"},
                    }
                }
            }
        ).encode("utf-8")

        class _FakeResp:
            def __enter__(self) -> "_FakeResp":
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def read(self) -> bytes:
                return datacite_json

        def _fake_urlopen(req, timeout=8):  # type: ignore[no-untyped-def]
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "api.crossref.org" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b""))
            return _FakeResp()

        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            res = lookup_doi_crossref("10.4230/LIPIcs.MFCS.2025.33")
        self.assertTrue(res["found"])
        self.assertEqual(res["registry"], "datacite")
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["year"], 2025)

        # 2. Auditable Study Bundle reproduces cleanly via `evaluate_six_arm_study`
        bundle = Path(__file__).resolve().parents[1] / "docs" / "studies" / "v12-dual-model-pilot-20261217" / "study-scores.json"
        self.assertTrue(bundle.is_file(), f"Missing auditable study bundle: {bundle}")
        raw = json.loads(bundle.read_text(encoding="utf-8"))
        study = evaluate_six_arm_study(raw["tasks"])
        self.assertEqual(study["tasks_evaluated"], 4)
        self.assertEqual(study["next_model_gain_verdict"], "CONFIRMED_POSITIVE_NET_GAIN")
        self.assertEqual(study["boat_scaling_interaction_verdict"], "INCONCLUSIVE_INTERACTION_CI_INCLUDES_ZERO")


if __name__ == "__main__":
    unittest.main()
