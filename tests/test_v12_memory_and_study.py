"""V1.2 tests: Research Memory, Failure-Route Reuse, Cross-Session Handoff,
CLI Six-Arm Study Runner, Elsevier Parenthesized DOI Extraction & New Skills
(RES-214 / RES-215 / RES-217 / RES-218 / RES-219 / RES-220).
"""
from __future__ import annotations
from tests.human_auth_kit import with_auto_signer

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from resovo.checkpoints import create_checkpoint
from resovo.cli import main as cli_main
from resovo.discovery import record_go_no_go, register_opportunity
from resovo.literature import parse_references_from_text
from resovo.mcp import MCP_TOOLS, handle_rpc
from resovo.memory import (
    build_research_memory,
    build_session_handoff,
    extract_failure_memory,
    query_cross_project_failures,
)
from resovo.receipt import run_receipt
from resovo.schemas import Claim, Evidence, Issue
from resovo.skill_assets import verify_skill_bundle
from resovo.store import ResearchStore


class TestV12MemoryAndStudy(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.home = self.root / "resovo-home"
        self.store = ResearchStore(self.home)
        self.store.init_home()
        self.ws_a = self.root / "ws-a"
        self.ws_b = self.root / "ws-b"
        self.ws_a.mkdir()
        self.ws_b.mkdir()
        self.store.create_project("proj-a", "Project Alpha", workspace_root=self.ws_a)
        self.store.create_project("proj-b", "Project Beta", workspace_root=self.ws_b)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_elsevier_parenthesized_doi_extraction(self) -> None:
        md = """# Paper

## References

[1] Townsend, R. M. (1979). Optimal contracts and competitive markets with costly state verification. Journal of Economic Theory. https://doi.org/10.1016/0022-0531(79)90031-0

[2] Aghion, P., & Tirole, J. (1997). [Formal and Real Authority](https://doi.org/10.1086/262063).

[3] Verrecchia, R. E. (1983). Discretionary disclosure. doi:10.1016/0165-4101(83)90011-3.
"""
        refs = parse_references_from_text(md)
        dois = [r["doi"] for r in refs]
        self.assertEqual(
            dois,
            [
                "10.1016/0022-0531(79)90031-0",
                "10.1086/262063",
                "10.1016/0165-4101(83)90011-3",
            ],
        )

    @with_auto_signer
    def test_failure_memory_cross_project_reuse_and_handoff(self) -> None:
        # Project A: refuted mechanism, STOP Go/No-Go, exploratory failure, passing L2 receipt, literature
        self.store.put_primitive(
            "claim",
            Claim(
                id="CLM-DEAD",
                project_id="proj-a",
                claim_type="hypothesis",
                statement="Pure static threshold pricing dominates adaptive escrow under endogenous tool choice.",
                status="REFUTED",
                lifecycle_scope="rejected_history",
            ).to_dict(),
        )
        opp = register_opportunity(self.store, "proj-a", "Naive unverified billing heuristic")
        record_go_no_go(
            self.store,
            "proj-a",
            opp["opportunity"]["id"],
            "STOP",
            actor_name="Researcher",
            rationale="Collapsed under counterexample",
        )
        script = self.ws_a / "verify.py"
        script.write_text("print('ok')\n", encoding="utf-8")
        run_receipt(
            self.store,
            "proj-a",
            [sys.executable, "verify.py"],
            input_files=[script],
            summary="Deterministic numerical check",
        )
        run_receipt(
            self.store,
            "proj-a",
            [sys.executable, "-c", "import sys; sys.exit(1)"],
            summary="Failed exploratory sweep",
            lifecycle_scope="exploratory",
        )
        self.store.put_primitive(
            "issue",
            Issue(
                id="ISS-NOV-1",
                project_id="proj-a",
                issue_type="novelty_challenge",
                severity="critical",
                title="Prove non-reducibility to Townsend 1979 CSV",
            ).to_dict(),
        )
        self.store.put_primitive(
            "evidence",
            Evidence(
                id="REF-PASS",
                project_id="proj-a",
                evidence_class="literature_primary",
                summary="Aghion & Tirole 1997",
                verification_status="PASS",
            ).to_dict(),
        )
        self.store.put_primitive(
            "evidence",
            Evidence(
                id="REF-FAIL",
                project_id="proj-a",
                evidence_class="literature_primary",
                summary="Broken DOI reference",
                verification_status="FAIL",
            ).to_dict(),
        )
        create_checkpoint(self.store, "proj-a", label="cp-v1")

        fm = extract_failure_memory(self.store, "proj-a")
        self.assertGreaterEqual(fm["total_failure_records"], 4)
        self.assertTrue(any("CLM-DEAD" in w for w in fm["avoidance_warnings"]))
        self.assertTrue(any("ISS-NOV-1" in w for w in fm["avoidance_warnings"]))

        mem = build_research_memory(self.store, "proj-a")
        self.assertEqual(mem["schema"], "resovo.research-memory/1")
        self.assertEqual(mem["literature_memory"]["verified_count"], 1)
        self.assertEqual(mem["literature_memory"]["failed_count"], 1)
        self.assertEqual(len(mem["experiment_memory"]["verified_passing_receipts"]), 1)

        # Cross-project query from Project B finds Project A's dead-end pricing mechanism
        cross = query_cross_project_failures(self.store, query="escrow pricing", exclude_project="proj-b")
        self.assertEqual(cross["projects_matched"], 1)
        self.assertEqual(cross["projects"][0]["project_id"], "proj-a")

        # Cross-session handoff on Project B surfaces cross-project failure warnings;
        # on Project A lists already-verified passing receipt (do not repeat) + prioritized blockers
        ho_a = build_session_handoff(self.store, "proj-a")
        self.assertEqual(ho_a["schema"], "resovo.session-handoff/1")
        self.assertEqual(ho_a["latest_checkpoint"]["label"], "cp-v1")
        self.assertEqual(len(ho_a["already_verified_do_not_repeat"]), 1)
        self.assertIn("verify.py", ho_a["already_verified_do_not_repeat"][0]["command"])
        self.assertIn("verify.py", ho_a["already_verified_do_not_repeat"][0]["inputs"])
        self.assertEqual(ho_a["open_blockers_prioritized"][0]["id"], "ISS-NOV-1")
        self.assertTrue(any("failed literature" in a.lower() for a in ho_a["recommended_next_actions"]))

        ho_b = build_session_handoff(self.store, "proj-b")
        self.assertEqual(ho_b["cross_project_failure_summary"]["projects_with_failures"], 1)
        self.assertTrue(any("proj-a" in w for w in ho_b["cross_project_failure_summary"]["warnings"]))

    def test_mcp_memory_and_handoff_without_increasing_tool_count(self) -> None:
        self.assertEqual(len(MCP_TOOLS), 11)
        resp = handle_rpc(
            self.store,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "resovo_status",
                    "arguments": {
                        "project_id": "proj-a",
                        "include_handoff": True,
                        "include_memory": True,
                    },
                },
            },
        )
        self.assertIsNotNone(resp)
        assert resp is not None
        self.assertFalse(resp["result"]["isError"])
        payload = json.loads(resp["result"]["content"][0]["text"])
        self.assertEqual(payload["handoff"]["schema"], "resovo.session-handoff/1")
        self.assertEqual(payload["memory"]["schema"], "resovo.research-memory/1")

        resp2 = handle_rpc(
            self.store,
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "resovo_portfolio_economics",
                    "arguments": {"include_cross_project_failures": True},
                },
            },
        )
        self.assertIsNotNone(resp2)
        assert resp2 is not None
        self.assertFalse(resp2["result"]["isError"])
        payload2 = json.loads(resp2["result"]["content"][0]["text"])
        self.assertIn("cross_project_failures", payload2)

    def test_cli_memory_and_bench_study(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--home", str(self.home), "memory", "handoff", "--project", "proj-a"])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["schema"], "resovo.session-handoff/1")

        # Write a paired study file and evaluate via CLI `resovo bench --study`
        study_file = self.root / "study.json"
        study_file.write_text(
            json.dumps(
                {
                    "tasks": [
                        {"task_id": "T1", "category": "novelty", "difficulty": "hard", "A1": 0.60, "A2": 0.85, "B1": 0.72, "B2": 0.92},
                        {"task_id": "T2", "category": "progress", "difficulty": "medium", "A1": 0.65, "A2": 0.90, "B1": 0.75, "B2": 0.94},
                        {"task_id": "T3", "category": "integrity", "difficulty": "hard", "A1": 0.58, "A2": 0.88, "B1": 0.70, "B2": 0.91},
                        {"task_id": "T4", "category": "decision", "difficulty": "medium", "A1": 0.62, "A2": 0.84, "B1": 0.74, "B2": 0.90},
                    ]
                }
            ),
            encoding="utf-8",
        )
        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = cli_main(["--home", str(self.home), "bench", "--study", str(study_file)])
        self.assertEqual(rc2, 0)
        study_res = json.loads(buf2.getvalue())
        self.assertEqual(study_res["tasks_evaluated"], 4)
        self.assertTrue(study_res["confidence_intervals_95"]["g_next"]["significant_positive"])
        self.assertIn(
            study_res["statistical_verdict"],
            ("CONFIRMED_BOAT_SCALES_WITH_MODEL", "CONFIRMED_DURABLE_FLOOR_VALUE"),
        )

    def test_skill_bundle_includes_v12_protocols(self) -> None:
        res = verify_skill_bundle()
        self.assertTrue(res["valid"], res)
        self.assertIn("references/hypothesis-search.md", res["files"])
        self.assertIn("references/voi-decision.md", res["files"])


if __name__ == "__main__":
    unittest.main()
