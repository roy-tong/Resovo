"""Tests for RES-001..RES-005: 7 typed primitives, dual-write store, Constitution freeze."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from resovo.schemas import Claim, Evidence, Issue, Judgment, Link, make_id
from resovo.store import ResearchStore


class TestPrimitivesAndStore(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "resovo-home"
        self.store = ResearchStore(self.home)
        self.store.create_project("demo", "Demo Research Project")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_constitution_freeze_requires_human_signed_approval(self) -> None:
        with self.assertRaises(PermissionError):
            self.store.update_constitution(
                "demo",
                {"target_venue": "Nature"},
                approved_by="agent",
                actor_type="AI_PROPOSED",
            )
        with self.assertRaises(PermissionError):
            self.store.update_constitution(
                "demo",
                {"target_venue": "Nature"},
                approved_by="   ",
                actor_type="HUMAN_SIGNED",
            )
        updated = self.store.update_constitution(
            "demo",
            {"target_venue": "IEEE Software", "non_goals": ["No fake data"]},
            approved_by="Roy.Tong",
            rationale="Set initial target venue",
        )
        self.assertEqual(updated["version"], 2)
        self.assertEqual(updated["target_venue"], "IEEE Software")
        judgments = self.store.list_primitives("demo", "judgment")
        self.assertEqual(len(judgments), 1)
        self.assertEqual(judgments[0]["decision_type"], "constitution_amendment")

    def test_typed_validation_rejects_invalid_enums(self) -> None:
        with self.assertRaises(ValueError):
            Claim(id="C1", project_id="demo", claim_type="invalid_type", statement="x").to_dict()
        with self.assertRaises(ValueError):
            Evidence(
                id="E1",
                project_id="demo",
                evidence_class="run_receipt",
                summary="s",
                verification_status="PASS_WITH_WARNINGS",
            ).to_dict()
        with self.assertRaises(ValueError):
            Judgment(
                id="J1",
                project_id="demo",
                actor_type="HUMAN_SIGNED",
                actor_name="",
                decision_type="signoff",
                summary="missing human name",
            ).to_dict()

    def test_sqlite_index_rebuilds_cleanly_from_jsonl(self) -> None:
        c = Claim(
            id="CLM-1",
            project_id="demo",
            claim_type="theorem",
            statement="Theorem 1 holds under convex proof costs.",
            status="PROPOSED",
        )
        e = Evidence(
            id="EVID-1",
            project_id="demo",
            evidence_class="analytical_proof",
            summary="Symbolic verification",
            verification_status="PASS",
        )
        lk = Link(
            id="LNK-1",
            project_id="demo",
            source_id="CLM-1",
            target_id="EVID-1",
            relation="verified_against",
        )
        self.store.put_primitive("claim", c.to_dict())
        self.store.put_primitive("evidence", e.to_dict())
        self.store.put_primitive("link", lk.to_dict())

        # Destroy SQLite DB and rebuild from JSONL ground truth
        self.store.db_path.unlink()
        counts = self.store.rebuild_index()
        self.assertEqual(counts["projects"], 1)
        self.assertEqual(counts["nodes"], 3)
        self.assertEqual(counts["links"], 1)
        self.assertIsNotNone(self.store.get_primitive("demo", "claim", "CLM-1"))

    def test_capability_log_matches_ovo_schema(self) -> None:
        cap_file = self.home / "capabilities.jsonl"
        self.assertTrue(cap_file.is_file())
        rows = [json.loads(ln) for ln in cap_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertGreaterEqual(len(rows), 1)
        self.assertEqual(rows[0]["schema"], "ovo.capability-usage/1")
        self.assertEqual(rows[0]["product"], "resovo")


if __name__ == "__main__":
    unittest.main()
