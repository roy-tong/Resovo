"""Tests for RES-007, RES-008, RES-009: RunReceipts, Issue closure enforcement, Judgments."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from resovo.receipt import run_receipt
from resovo.schemas import Claim, Issue, Judgment
from resovo.store import ResearchStore


class TestReceiptAndIssues(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ws = self.root / "ws"
        self.ws.mkdir()
        self.store = ResearchStore(self.root / "home")
        self.store.create_project("exp", "Experiment Project", workspace_root=self.ws)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_run_receipt_records_pass_and_fail_with_hashes(self) -> None:
        script = self.ws / "check.py"
        script.write_text("print('29/29 PASS')\n", encoding="utf-8")
        self.store.put_primitive(
            "claim",
            Claim(id="CLM-1", project_id="exp", claim_type="engineering", statement="29 cases pass").to_dict(),
        )
        ok = run_receipt(
            self.store,
            "exp",
            [sys.executable, "check.py"],
            input_files=[script],
            claim_ids=["CLM-1"],
            summary="Run check.py",
        )
        self.assertEqual(ok["exit_code"], 0)
        self.assertEqual(ok["verification_status"], "PASS")
        self.assertEqual(len(ok["links"]), 1)
        self.assertIn("check.py", ok["receipt"]["metadata"]["input_digests"])

        fail = run_receipt(
            self.store,
            "exp",
            [sys.executable, "-c", "import sys; sys.exit(3)"],
            summary="Failing test",
        )
        self.assertEqual(fail["exit_code"], 3)
        self.assertEqual(fail["verification_status"], "FAIL")

    def test_critical_issue_cannot_close_without_registered_receipt(self) -> None:
        self.store.put_primitive(
            "issue",
            Issue(
                id="ISS-CRIT",
                project_id="exp",
                issue_type="counterexample",
                severity="critical",
                title="Boundary counterexample fails",
            ).to_dict(),
        )
        with self.assertRaises(ValueError):
            self.store.close_issue("exp", "ISS-CRIT", receipt_ids=[], closed_by="agent")
        with self.assertRaises(ValueError):
            self.store.close_issue("exp", "ISS-CRIT", receipt_ids=["FAKE-ID"], closed_by="agent")

        # Vacuous unrelated receipt MUST be rejected for critical resolution (RES-103/104)
        vacuous = run_receipt(self.store, "exp", [sys.executable, "-c", "print('fixed')"])
        with self.assertRaises(ValueError):
            self.store.close_issue(
                "exp",
                "ISS-CRIT",
                receipt_ids=[vacuous["receipt"]["id"]],
                closed_by="agent",
            )

        # Grounded script input linked to the issue CAN resolve it cleanly
        fix_script = self.ws / "fix_boundary.py"
        fix_script.write_text("assert 2 + 2 == 4\nprint('boundary fixed')\n", encoding="utf-8")
        rcpt = run_receipt(
            self.store,
            "exp",
            [sys.executable, "fix_boundary.py"],
            input_files=[fix_script],
            issue_ids=["ISS-CRIT"],
            summary="Verify boundary counterexample fix",
        )
        closed = self.store.close_issue(
            "exp",
            "ISS-CRIT",
            receipt_ids=[rcpt["receipt"]["id"]],
            closed_by="agent",
        )
        self.assertEqual(closed["status"], "RESOLVED")
        self.assertEqual(closed["resolution_stage"], "SCIENTIFIC_ISSUE_RESOLVED")
        self.assertEqual(closed["closure_receipt_ids"], [rcpt["receipt"]["id"]])


if __name__ == "__main__":
    unittest.main()
