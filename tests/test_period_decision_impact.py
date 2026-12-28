from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from resovo.decision_impact import ingest_period_change, period_evidence_id
from resovo.mcp import MCP_TOOLS, dispatch_tool
from resovo.schemas import Claim, Link
from resovo.store import ResearchStore
from resovo.sync import register_artifact


def ledger(ledger_id, profit, created_at="2026-12-28T00:00:00Z"):
    revision = int(ledger_id.rsplit("-", 1)[1])
    return {
        "schema": "adovo.attribution-ledger/1",
        "plan_id": "plan-1",
        "period_id": "plan-1",
        "ledger_revision": revision,
        "ledger_id": ledger_id,
        "supersedes_ledger_id": "ldg-%d" % (revision - 1) if revision > 1 else None,
        "summary": {"total_verified_gross_profit_minor": profit},
        "created_at": created_at,
    }


class PeriodDecisionImpactTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.workspace = root / "study"
        self.workspace.mkdir()
        self.store = ResearchStore(root / "home")
        self.store.create_project("p1", "Period study", workspace_root=self.workspace)

    def tearDown(self):
        self.tmp.cleanup()

    def test_revision_expires_strong_dependencies_and_marks_artifacts(self):
        first = ingest_period_change(self.store, "p1", ledger("ldg-1", 5200))
        evidence_id = first["evidence_id"]
        self.assertEqual(period_evidence_id("plan-1"), evidence_id)
        for claim_id in ("CLM-A", "CLM-B", "CLM-C", "CLM-D"):
            self.store.put_primitive("claim", Claim(id=claim_id, project_id="p1", claim_type="observation", statement=claim_id).to_dict())
        self.store.put_primitive("link", Link(id="L-A", project_id="p1", source_id="CLM-A", target_id=evidence_id, relation="depends_on").to_dict())
        self.store.put_primitive("link", Link(id="L-B", project_id="p1", source_id="CLM-B", target_id="CLM-A", relation="computed_from").to_dict())
        self.store.put_primitive("link", Link(id="L-C", project_id="p1", source_id="CLM-C", target_id="CLM-A", relation="related_to").to_dict())
        report_path = self.workspace / "report.md"
        report_path.write_text("Two customers", encoding="utf-8")
        artifact = register_artifact(self.store, "p1", report_path, role="report")
        self.store.put_primitive("link", Link(id="L-R", project_id="p1", source_id=artifact["id"], target_id=evidence_id, relation="depends_on").to_dict())

        second = ingest_period_change(self.store, "p1", ledger("ldg-2", 3200))
        self.assertEqual({"CLM-A", "CLM-B"}, set(second["expired_claims"]))
        self.assertEqual([artifact["id"]], second["stale_artifacts"])
        self.assertIn("CLM-C", second["unchanged_claims"])
        self.assertIn("CLM-D", second["unchanged_claims"])
        self.assertEqual("PROPOSED", self.store.get_primitive("p1", "claim", "CLM-C")["status"])
        metadata = self.store.get_primitive("p1", "artifact", artifact["id"])["metadata"]
        self.assertTrue(metadata["update_required"])
        self.assertEqual("ldg-1", second["source"]["previous_ref"])

        replay = ingest_period_change(self.store, "p1", ledger("ldg-2", 3200))
        self.assertFalse(replay["changed"])
        self.assertEqual([], replay["expired_claims"])

    def test_timestamp_replay_and_stale_revision_do_not_mutate(self):
        first = ingest_period_change(self.store, "p1", ledger("ldg-1", 5200))
        self.store.put_primitive("claim", Claim(id="CLM-A", project_id="p1", claim_type="observation", statement="A").to_dict())
        self.store.put_primitive("link", Link(id="L-A", project_id="p1", source_id="CLM-A", target_id=first["evidence_id"], relation="depends_on").to_dict())
        timestamp = ingest_period_change(self.store, "p1", ledger("ldg-1", 5200, "2026-12-28T23:59:59Z"))
        self.assertFalse(timestamp["changed"])
        self.assertEqual([], timestamp["expired_claims"])

        second = ingest_period_change(self.store, "p1", ledger("ldg-2", 3200))
        self.assertEqual(["CLM-A"], second["expired_claims"])
        stale = ingest_period_change(self.store, "p1", ledger("ldg-1", 5200))
        self.assertFalse(stale["changed"])
        self.assertTrue(stale["stale_ignored"])
        current = self.store.get_primitive("p1", "evidence", first["evidence_id"])
        self.assertEqual("ldg-2", current["metadata"]["source_ref"])

        gap = ingest_period_change(self.store, "p1", ledger("ldg-4", 1200))
        self.assertFalse(gap["changed"])
        self.assertEqual("missing_intermediate_revision", gap["coverage"]["reason"])

    def test_mcp_period_impact_uses_the_same_kernel(self):
        self.assertLessEqual(len(MCP_TOOLS), 15)
        result = dispatch_tool(self.store, "resovo_sync_diff", {"project_id": "p1", "document": ledger("ldg-1", 5200)})
        self.assertEqual("resovo.decision-impact/1", result["schema"])
        self.assertEqual(period_evidence_id("plan-1"), result["evidence_id"])

    def test_episode_guard_applies_before_external_ingest(self):
        with patch.dict(os.environ, {"RESOVO_REQUIRE_EPISODE": "1"}):
            with self.assertRaises(PermissionError):
                ingest_period_change(self.store, "p1", ledger("ldg-1", 5200))
        self.assertIsNone(self.store.get_primitive("p1", "evidence", period_evidence_id("plan-1")))

    def test_missing_revision_and_parent_are_quarantined(self):
        missing = ledger("ldg-1", 5200)
        del missing["ledger_revision"]
        result = ingest_period_change(self.store, "p1", missing)
        self.assertFalse(result["changed"])
        self.assertEqual("revision_missing", result["coverage"]["reason"])
        self.assertIsNone(self.store.get_primitive("p1", "evidence", result["evidence_id"]))

        ingest_period_change(self.store, "p1", ledger("ldg-1", 5200))
        second = ledger("ldg-2", 3200)
        del second["supersedes_ledger_id"]
        result = ingest_period_change(self.store, "p1", second)
        self.assertFalse(result["changed"])
        self.assertEqual("parent_revision_missing", result["coverage"]["reason"])
        current = self.store.get_primitive("p1", "evidence", result["evidence_id"])
        self.assertEqual("ldg-1", current["metadata"]["source_ref"])
        result = ingest_period_change(self.store, "p1", missing)
        self.assertFalse(result["changed"])
        self.assertEqual("ldg-1", self.store.get_primitive("p1", "evidence", result["evidence_id"])["metadata"]["source_ref"])

    def test_same_period_id_from_two_accounts_is_isolated(self):
        first = dict(ledger("ldg-1", 5200), account_id="account-a")
        other = dict(ledger("ldg-1", 3200), account_id="account-b")
        result_a = ingest_period_change(self.store, "p1", first)
        result_b = ingest_period_change(self.store, "p1", other)
        self.assertNotEqual(result_a["evidence_id"], result_b["evidence_id"])
        self.assertNotEqual(result_a["series_key"], result_b["series_key"])
        self.assertEqual(1, self.store.get_primitive("p1", "evidence", result_b["evidence_id"])["metadata"]["source_revision"])


if __name__ == "__main__":
    unittest.main()
