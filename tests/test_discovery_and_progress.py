"""Tests for V0.2: Discovery (8-dim screening, 7-layer Novelty, MVR, Go/No-Go) & Progress/Alignment."""
from __future__ import annotations
from tests.human_auth_kit import with_auto_signer

import tempfile
import unittest
from pathlib import Path

from resovo.discovery import build_novelty_dossier, record_go_no_go, register_opportunity
from resovo.progress import build_progress_report, check_alignment
from resovo.schemas import Claim, Evidence, Issue, Link
from resovo.store import ResearchStore


class TestDiscoveryAndProgress(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = ResearchStore(self.root / "home")
        self.store.create_project("p1", "Agent Economics")
        self.store.update_constitution(
            "p1",
            {
                "original_motivation": ["Audit AI agent external tool bills"],
                "scientific_objectives": ["Explain meter failure under autonomous tool retries"],
                "non_goals": ["Do not drift into unrelated abstract toy models"],
                "target_venue": "ISR",
            },
            approved_by="Roy.Tong",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    @with_auto_signer
    def test_opportunity_screening_and_go_no_go_stop(self) -> None:
        res = register_opportunity(
            self.store,
            "p1",
            "Retry-induced billing mismatch in autonomous agent tool calls",
            dimensions={
                "phenomenon_significance": "STRONG",
                "theoretical_tension": "STRONG",
                "originality": "MODERATE",
                "generalizability": "STRONG",
                "falsifiability": "STRONG",
                "evidence_availability": "MODERATE",
                "researcher_advantage": "STRONG",
                "opportunity_cost": "MODERATE",
            },
            mvr_plan=["Construct 5 counterexample scenarios comparing request vs attempt meters"],
        )
        self.assertEqual(res["dossier"]["recommendation"], "READY_FOR_MVR_VALIDATION")
        opp_id = res["opportunity"]["id"]

        # Record a STOP decision and ensure claim status flips to REFUTED
        dec = record_go_no_go(
            self.store,
            "p1",
            opp_id,
            "STOP",
            actor_name="Roy.Tong",
            rationale="Superseded by stronger mechanism",
        )
        self.assertEqual(dec["decision"], "STOP")
        self.assertEqual(self.store.get_primitive("p1", "claim", opp_id)["status"], "REFUTED")

    def test_novelty_dossier_links_competing_literature_and_challenges(self) -> None:
        c = Claim(
            id="CLM-N1",
            project_id="p1",
            claim_type="theorem",
            statement="Meter choice switches non-monotonically under split log custody.",
            status="PROPOSED",
        )
        e = Evidence(
            id="REF-1",
            project_id="p1",
            evidence_class="literature_primary",
            summary="Classic costly state verification model",
            verification_status="PASS",
            source_citation="Townsend (1979), Journal of Economic Theory",
        )
        lk = Link(
            id="LNK-N1",
            project_id="p1",
            source_id="CLM-N1",
            target_id="REF-1",
            relation="related_to",
        )
        iss = Issue(
            id="ISS-NOV",
            project_id="p1",
            issue_type="novelty_challenge",
            severity="major",
            title="Check equivalence with Townsend (1979)",
            affected_ids=["CLM-N1"],
        )
        self.store.put_primitive("claim", c.to_dict())
        self.store.put_primitive("evidence", e.to_dict())
        self.store.put_primitive("link", lk.to_dict())
        self.store.put_primitive("issue", iss.to_dict())

        dossier = build_novelty_dossier(
            self.store,
            "p1",
            "CLM-N1",
            layer_assessments={
                "N3_mechanism": {
                    "status": "CHECKED",
                    "evidence_ids": ["REF-1"],
                    "closest_prior_art": ["Townsend 1979"],
                    "claimed_delta": "Two-party split log custody introduces common-mode omission.",
                    "overlap_risk": "MODERATE",
                }
            },
        )
        self.assertEqual(dossier["checked_layers_count"], 1)
        self.assertEqual(dossier["linked_literature_count"], 1)
        self.assertIn("ISS-NOV", dossier["open_novelty_challenges"])

    def test_alignment_and_non_compensatory_progress_bottleneck(self) -> None:
        self.store.put_primitive(
            "claim",
            Claim(
                id="CLM-DRIFT",
                project_id="p1",
                claim_type="hypothesis",
                statement="Quantum cryptography lattice bounds in astrophysics",
                status="PROPOSED",
            ).to_dict(),
        )
        align = check_alignment(self.store, "p1")
        self.assertEqual(align["alignment_status"], "REVIEW_POTENTIAL_DRIFT")
        self.assertEqual(len(align["low_overlap_claims"]), 1)

        self.store.put_primitive(
            "issue",
            Issue(
                id="ISS-C1",
                project_id="p1",
                issue_type="counterexample",
                severity="critical",
                title="Proposition 2 fails when proof cost is non-convex",
            ).to_dict(),
        )
        prog = build_progress_report(self.store, "p1")
        self.assertEqual(prog["overall_scientific_progress"], "BLOCKED_OR_REGRESSED")
        self.assertEqual(prog["delta_q_vector"]["T_theory"], "degraded")
        self.assertTrue(prog["bottleneck"]["stop_prose_polishing"])
        self.assertEqual(prog["bottleneck"]["category"], "critical_scientific_defect")


if __name__ == "__main__":
    unittest.main()
