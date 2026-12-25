"""Tests for RES-004 & RES-006: Passive sync, diff, and typed dependency invalidation."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from resovo.invalidation import propagate_invalidation
from resovo.schemas import Claim, Evidence, Issue, Link
from resovo.store import ResearchStore
from resovo.sync import diff_files_and_state, register_artifact, sync_workspace
from resovo.benchmark_fixtures import seed_verified_claim


class TestInvalidationAndDiff(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ws = self.root / "paper_ws"
        self.ws.mkdir()
        self.home = self.root / "resovo-home"
        self.store = ResearchStore(self.home)
        self.store.create_project("p1", "Paper One", workspace_root=self.ws)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_typed_invalidation_cascades_deterministically_and_ignores_related_to(self) -> None:
        ms = self.ws / "manuscript.md"
        ms.write_text("# Draft v1\nAssumption A1 holds.\n", encoding="utf-8")
        art = register_artifact(self.store, "p1", ms, role="manuscript")

        # Claim A depends on artifact; Claim B depends on Claim A; Claim C is only related_to Claim A
        from resovo.benchmark_fixtures import seed_verified_claim
        for cid, st in (("CLM-A", "VERIFIED"), ("CLM-B", "VERIFIED"), ("CLM-C", "VERIFIED"), ("CLM-D", "VERIFIED")):
            seed_verified_claim(self.store, dict(id=cid, project_id="p1", claim_type="theorem", statement=cid))
        self.store.put_primitive(
            "evidence",
            Evidence(
                id="EVID-R",
                project_id="p1",
                evidence_class="analytical_proof",
                summary="old proof check",
                verification_status="PASS",
            ).to_dict(),
        )
        # Links
        self.store.put_primitive(
            "link", Link(id="L1", project_id="p1", source_id="CLM-A", target_id=art["id"], relation="depends_on").to_dict()
        )
        self.store.put_primitive(
            "link", Link(id="L2", project_id="p1", source_id="CLM-B", target_id="CLM-A", relation="computed_from").to_dict()
        )
        self.store.put_primitive(
            "link", Link(id="L3", project_id="p1", source_id="CLM-C", target_id="CLM-A", relation="related_to").to_dict()
        )
        self.store.put_primitive(
            "link", Link(id="L5", project_id="p1", source_id="CLM-A", target_id="EVID-R", relation="verified_against").to_dict()
        )
        self.store.put_primitive(
            "link",
            Link(
                id="L4",
                project_id="p1",
                source_id="CLM-D",
                target_id="CLM-A",
                relation="depends_on",
                confidence="inferred_semantic",
            ).to_dict(),
        )

        # Create & close an issue tied to CLM-A
        self.store.put_primitive(
            "issue",
            Issue(
                id="ISS-1",
                project_id="p1",
                issue_type="review_defect",
                severity="critical",
                title="Verify Theorem A",
                affected_ids=["CLM-A"],
            ).to_dict(),
        )
        self.store.close_issue("p1", "ISS-1", receipt_ids=["EVID-R"], closed_by="tester")
        self.assertEqual(self.store.get_primitive("p1", "issue", "ISS-1")["status"], "RESOLVED")

        # Edit file directly on disk (simulating Host Agent editing without telling Resovo)
        ms.write_text("# Draft v2\nAssumption A1 weakened.\n", encoding="utf-8")
        sync_res = sync_workspace(self.store, "p1")
        self.assertEqual(len(sync_res["changed"]), 1)
        inv = sync_res["invalidations"][0]

        # CLM-A and CLM-B must expire; CLM-C (related_to) stays VERIFIED; CLM-D surfaced as inferred candidate
        self.assertIn("CLM-A", inv["expired_claims"])
        self.assertIn("CLM-B", inv["expired_claims"])
        self.assertNotIn("CLM-C", inv["expired_claims"])
        self.assertEqual(self.store.get_primitive("p1", "claim", "CLM-C")["status"], "VERIFIED")
        self.assertEqual(len(inv["inferred_candidates"]), 1)
        self.assertEqual(inv["inferred_candidates"][0]["source_id"], "CLM-D")

        # Resolved issue touching CLM-A must auto-reopen
        self.assertIn("ISS-1", inv["reopened_issues"])
        self.assertEqual(self.store.get_primitive("p1", "issue", "ISS-1")["status"], "REOPENED")

    def test_diff_separates_prose_change_from_scientific_progress(self) -> None:
        v1 = self.ws / "v1.md"
        v2 = self.ws / "v2.md"
        v1.write_text("Line 1\nLine 2\n", encoding="utf-8")
        v2.write_text("Line 1\nLine 2 polished\n", encoding="utf-8")
        res = diff_files_and_state(self.store, "p1", v1, v2)
        self.assertEqual(res["progress_signal"], "TEXT_CHANGED_NO_NEW_VERIFICATION")
        self.assertEqual(res["text_diff"]["lines_added"], 1)


if __name__ == "__main__":
    unittest.main()
