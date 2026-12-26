from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from resovo.cli import main as cli_main
from resovo.human_auth import issue_human_approval_receipt, verify_human_approval_receipt
from resovo.provenance import record_contribution_step
from resovo.schemas import Judgment
from resovo.store import ResearchStore
from tests.human_auth_kit import SEED, signoff, signoff_receipt


class HumanApprovalReceiptTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = ResearchStore(self.root / "home")
        self.store.create_project("p", "Paper")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_confirm_flag_env_and_direct_put_cannot_create_human_signoff(self):
        env = {"RESOVO_AGENT_MODE": ""}
        old = os.environ.get("RESOVO_AGENT_MODE")
        try:
            os.environ["RESOVO_AGENT_MODE"] = ""
            with self.assertRaises(PermissionError):
                self.store.record_human_signoff(
                    "p", actor_name="Agent", summary="Self", confirmation_channel="cli_confirmed"
                )
            with self.assertRaises(PermissionError):
                record_contribution_step(
                    self.store, "p", contributor_type="HUMAN_SIGNED", contributor_name="Agent",
                    contribution_kind="problem_discovery", summary="Self",
                )
            j = Judgment(
                id="J-FAKE", project_id="p", actor_type="HUMAN_SIGNED", actor_name="Agent",
                decision_type="signoff", summary="Self", human_contribution_level="H4",
                confirmation_channel="cli_confirmed",
            ).to_dict()
            with self.assertRaises(PermissionError):
                self.store.put_primitive("judgment", j)
            rc = cli_main([
                "--home", str(self.store.home), "signoff", "--project", "p", "--by", "Agent",
                "--summary", "Self", "--confirm-human",
            ])
            self.assertEqual(1, rc)
            self.assertFalse(any(x["actor_type"] == "HUMAN_SIGNED" for x in self.store.list_primitives("p", "judgment")))
        finally:
            if old is None:
                os.environ.pop("RESOVO_AGENT_MODE", None)
            else:
                os.environ["RESOVO_AGENT_MODE"] = old

    def test_valid_receipt_binds_targets_and_cli_records_verified_channel(self):
        receipt = signoff_receipt(self.store, "p")
        saved = self.store.record_human_signoff(
            "p", actor_name="Roy.Tong", summary="External approval", approval_receipt=receipt
        )
        self.assertEqual("HUMAN_SIGNED", saved["actor_type"])
        self.assertEqual("verified_human_receipt", saved["confirmation_channel"])
        self.assertEqual(receipt["public_key_hex"], saved["approval_receipt"]["public_key_hex"])
        self.assertTrue(saved["human_signer_id"])

        path = self.root / "receipt.json"
        path.write_text(json.dumps(receipt), encoding="utf-8")
        self.assertEqual(1, cli_main([
            "--home", str(self.store.home), "signoff", "--project", "p", "--by", "Wrong",
            "--summary", "Wrong actor", "--approval-receipt", str(path),
        ]))

    def test_tamper_and_untrusted_signer_fail(self):
        receipt = signoff_receipt(self.store, "p")
        tampered = dict(receipt, human_contribution_level="H3")
        with self.assertRaises(PermissionError):
            verify_human_approval_receipt(
                tampered, project_id="p", target_versions=receipt["target_versions"],
                artifact_hashes=[], issue_scope=receipt["issue_scope"], decision_type="signoff",
                actor_name="Roy.Tong", human_contribution_level="H3",
            )
        outsider = issue_human_approval_receipt(
            bytes(range(40, 72)), actor_name="Roy.Tong", decision_type="signoff", project_id="p",
            target_versions=receipt["target_versions"], artifact_hashes=[], issue_scope=receipt["issue_scope"],
            human_contribution_level="H4",
        )
        with self.assertRaises(PermissionError):
            self.store.record_human_signoff(
                "p", actor_name="Roy.Tong", summary="Outsider", approval_receipt=outsider
            )


if __name__ == "__main__":
    unittest.main()
