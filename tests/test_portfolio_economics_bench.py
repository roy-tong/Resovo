"""Tests for V0.3 & V1.0: Portfolio Overlap, Research Economics, and Six-Arm Bench."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from resovo.bench import compute_six_arm_gains, run_builtin_regression_bench
from resovo.capability_log import log_cost_event
from resovo.economics import build_economics_report
from resovo.portfolio import check_cross_paper_overlap, portfolio_overview
from resovo.schemas import Claim
from resovo.store import ResearchStore
from resovo.sync import register_artifact


class TestPortfolioEconomicsBench(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ws1 = self.root / "ws1"
        self.ws2 = self.root / "ws2"
        self.ws1.mkdir()
        self.ws2.mkdir()
        self.store = ResearchStore(self.root / "home")
        self.store.create_project("paper_a", "Paper A", workspace_root=self.ws1)
        self.store.create_project("paper_b", "Paper B", workspace_root=self.ws2)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_cross_paper_overlap_detects_shared_fixture_and_similar_claims(self) -> None:
        (self.ws1 / "data.csv").write_text("x,y\n1,2\n", encoding="utf-8")
        (self.ws2 / "data_copy.csv").write_text("x,y\n1,2\n", encoding="utf-8")
        register_artifact(self.store, "paper_a", self.ws1 / "data.csv", role="dataset")
        register_artifact(self.store, "paper_b", self.ws2 / "data_copy.csv", role="dataset")

        self.store.put_primitive(
            "claim",
            Claim(
                id="CA1",
                project_id="paper_a",
                claim_type="engineering",
                statement="Two verifiers sharing an upstream filter agree on wrong agent bills",
                status="SUPPORTED",
            ).to_dict(),
        )
        self.store.put_primitive(
            "claim",
            Claim(
                id="CB1",
                project_id="paper_b",
                claim_type="engineering",
                statement="Two verifiers sharing an upstream filter agree on wrong agent bills",
                status="SUPPORTED",
            ).to_dict(),
        )

        ov = check_cross_paper_overlap(self.store)
        self.assertFalse(ov["zero_active_artifact_overlap"])
        self.assertEqual(len(ov["shared_active_artifacts"]), 1)
        self.assertEqual(len(ov["similar_claims"]), 1)

        port = portfolio_overview(self.store)
        self.assertEqual(port["project_count"], 2)

    def test_research_economics_detects_diminishing_returns_on_rework(self) -> None:
        log_cost_event(self.store.home, "paper_a", "rework", usd_estimate=2.5, human_minutes=30, is_rework=True)
        log_cost_event(self.store.home, "paper_a", "rework", usd_estimate=2.5, human_minutes=20, is_rework=True)
        log_cost_event(self.store.home, "paper_a", "model", usd_estimate=1.0, human_minutes=10, is_rework=False)

        econ = build_economics_report(self.store, "paper_a")
        self.assertEqual(econ["cost_ledger"]["total_events"], 3)
        self.assertAlmostEqual(econ["cost_ledger"]["total_usd_estimate"], 6.0, places=3)
        self.assertEqual(econ["metrics"]["marginal_progress_signal"], "DIMINISHING_RETURNS_HIGH_REWORK")

    def test_six_arm_gains_and_builtin_regression_bench(self) -> None:
        boat = compute_six_arm_gains(0.50, 0.75, 0.65, 0.95)
        self.assertEqual(boat["classification"], "BOAT_SCALES_WITH_MODEL")
        self.assertAlmostEqual(boat["g_current"], 0.25)
        self.assertAlmostEqual(boat["g_next"], 0.30)

        piling = compute_six_arm_gains(0.50, 0.65, 0.90, 0.88)
        self.assertEqual(piling["classification"], "CANDIDATE_FOR_CAPABILITY_RETIREMENT")

        bench = run_builtin_regression_bench()
        self.assertEqual(bench["verdict"], "PASS")
        self.assertEqual(bench["critical_false_acceptance_rate"], 0.0)
        self.assertEqual(bench["cases_passed"], bench["cases_total"])


if __name__ == "__main__":
    unittest.main()
