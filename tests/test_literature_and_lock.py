"""Tests for V0.2 Literature Extraction/Verification & Cross-Platform File Lock."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from resovo.file_lock import file_lock
from resovo.literature import extract_and_register_references, verify_reference_primary
from resovo.store import ResearchStore
from resovo.sync import register_artifact


class TestLiteratureAndLock(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ws = self.root / "ws"
        self.ws.mkdir()
        self.store = ResearchStore(self.root / "home")
        self.store.create_project("lit", "Lit Paper", workspace_root=self.ws)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_extract_and_verify_primary_references(self) -> None:
        ms = self.ws / "paper.md"
        ms.write_text(
            "# Title\nBody text.\n\n## References\n\n"
            "[1] J. C. Knight and N. G. Leveson, Multiversion programming, IEEE TSE, 1986. doi: 10.1109/TSE.1986.6312924\n\n"
            "[2] V. Barres et al., Tau2-Bench, arXiv:2506.07982, 2026.\n",
            encoding="utf-8",
        )
        register_artifact(self.store, "lit", ms, role="manuscript")
        res = extract_and_register_references(self.store, "lit")
        self.assertEqual(res["added_count"], 2)

        # Idempotent second extraction skips existing citations
        res2 = extract_and_register_references(self.store, "lit")
        self.assertEqual(res2["added_count"], 0)
        self.assertEqual(res2["skipped_existing"], 2)

        ev_id = res["added_ids"][0]
        ev = self.store.get_primitive("lit", "evidence", ev_id)
        self.assertEqual(ev["verification_status"], "UNCHECKED")
        self.assertEqual(ev["metadata"]["doi"], "10.1109/TSE.1986.6312924")

        verified = verify_reference_primary(
            self.store, "lit", ev_id, status="PASS", reviewer="Roy.Tong", note="Checked original IEEE PDF"
        )
        self.assertEqual(verified["verification_status"], "PASS")
        self.assertEqual(verified["independence"]["reviewer"], "Roy.Tong")

    def test_file_lock_context_manager(self) -> None:
        lock_file = self.root / "test.lock"
        with file_lock(lock_file):
            self.assertTrue(lock_file.exists())


if __name__ == "__main__":
    unittest.main()
