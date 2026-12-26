"""Tests for RES-010: Graded 4-tier Gate, Over-claim & Disclosure checks, Bundle & Fact Pack."""
from __future__ import annotations
from tests.human_auth_kit import auto_human_signer

import json
import sys
import tempfile
import unittest
from pathlib import Path

from resovo.exporter import export_integrity_bundle, export_scientific_fact_pack
from resovo.gate import evaluate_gate
from resovo.receipt import run_receipt
from resovo.schemas import Claim, Judgment
from resovo.store import ResearchStore
from resovo.sync import register_artifact
from resovo.benchmark_fixtures import seed_verified_claim


class TestGateAndExport(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ws = self.root / "ws"
        self.ws.mkdir()
        self.store = ResearchStore(self.root / "home")
        self.store.create_project("paper", "Test Paper", workspace_root=self.ws)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_gate_catches_overclaim_missing_disclosure_and_pending_csv(self) -> None:
        ms = self.ws / "manuscript.md"
        ms.write_text(
            "# Title\nWe independently checked all derivations and proofs.\n",
            encoding="utf-8",
        )
        csv_file = self.ws / "signoff.csv"
        csv_file.write_text("id,signoff\n0,PENDING\n1,SIGNED\n", encoding="utf-8")

        register_artifact(self.store, "paper", ms, role="manuscript")
        register_artifact(self.store, "paper", csv_file, role="signoff_csv")
        # Honest UNKNOWN claim should NOT by itself fail draft scope
        self.store.put_primitive(
            "claim",
            Claim(
                id="CLM-UNK",
                project_id="paper",
                claim_type="hypothesis",
                statement="External field prevalence remains unknown.",
                status="UNKNOWN",
            ).to_dict(),
        )

        draft_gate = evaluate_gate(self.store, "paper", scope="draft")
        self.assertEqual(draft_gate["release_state"], "DRAFT")

        sub_gate = evaluate_gate(self.store, "paper", scope="submission_ready")
        self.assertEqual(sub_gate["release_state"], "HOLD")
        self.assertEqual(sub_gate["verdict"], "FAIL")
        joined = "\n".join(sub_gate["blockers"])
        self.assertIn("overclaim_vs_ledger", joined)
        self.assertIn("ai_disclosure_present", joined)
        self.assertIn("human_adjudication_tables", joined)
        self.assertIn("human_author_signoff", joined)

    def test_gate_passes_submission_once_legitimately_verified_and_signed(self) -> None:
        ms = self.ws / "manuscript.md"
        ms.write_text(
            "# Title\n## AI-Assistance Disclosure\nGenerative AI tools assisted with drafting.\n",
            encoding="utf-8",
        )
        csv_file = self.ws / "signoff.csv"
        csv_file.write_text("id,signoff\n0,SIGNED\n", encoding="utf-8")

        ms_art = register_artifact(self.store, "paper", ms, role="manuscript")
        register_artifact(self.store, "paper", csv_file, role="signoff_csv")
        run_receipt(self.store, "paper", [sys.executable, "-c", "print('ok')"])
        with auto_human_signer():
            self.store.put_primitive(
                "judgment",
                Judgment(
                    id="JDG-SIGN",
                    project_id="paper",
                    actor_type="HUMAN_SIGNED",
                    actor_name="Roy.Tong",
                    decision_type="signoff",
                    summary="Final author signoff",
                    target_ids=[ms_art["sha256"]],
                    human_contribution_level="H4",
                ).to_dict(),
            )


        sub_gate = evaluate_gate(self.store, "paper", scope="submission_ready")
        self.assertEqual(sub_gate["release_state"], "SUBMISSION_READY")
        self.assertEqual(sub_gate["verdict"], "PASS")

    def test_exports_10_item_bundle_and_filtered_fact_pack(self) -> None:
        seed_verified_claim(self.store, dict(
            id="CLM-SUP",
            project_id="paper",
            claim_type="engineering",
            statement="Two verifiers sharing a filter can agree on the wrong bill.",
            scope="constructed counterexample",
            limitations=["Does not establish real-world enterprise prevalence."],
        ), target_status="SUPPORTED")
        self.store.put_primitive(
            "claim",
            Claim(
                id="CLM-PROP",
                project_id="paper",
                claim_type="hypothesis",
                statement="Unverified speculation",
                status="PROPOSED",
            ).to_dict(),
        )

        bundle = export_integrity_bundle(self.store, "paper", scope="draft")
        bdir = Path(bundle["output_dir"])
        self.assertEqual(len(bundle["manifest"]["files"]), 10)
        for rel in bundle["manifest"]["files"]:
            self.assertTrue((bdir / rel).is_file(), f"Missing bundle file: {rel}")

        fp = export_scientific_fact_pack(self.store, "paper")
        pack = json.loads(Path(fp["output_file"]).read_text(encoding="utf-8"))
        self.assertEqual(pack["schema"], "resovo.scientific-fact-pack/2")
        self.assertTrue(pack["facts"][0]["evidence_records"])
        legacy = export_scientific_fact_pack(self.store, "paper", schema_version="1")
        self.assertEqual(legacy["pack"]["schema"], "resovo.scientific-fact-pack/1")
        self.assertEqual(pack["fact_count"], 1)
        self.assertEqual(pack["facts"][0]["claim_id"], "CLM-SUP")
        self.assertIn("CLM-PROP", pack["excluded_unverified_claim_ids"])
        self.assertTrue(pack["facts"][0]["limitations"])


if __name__ == "__main__":
    unittest.main()
