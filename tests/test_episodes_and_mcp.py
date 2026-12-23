"""Tests for RES-011: Research Episodes, CLI smoke, and MCP JSON-RPC 2.0 server."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from resovo.cli import main as cli_main
from resovo.episodes import finish_episode, record_episode_action, resume_episode, start_episode
from resovo.mcp import MCP_TOOLS, handle_rpc
from resovo.store import ResearchStore


class TestEpisodesAndMCP(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.store = ResearchStore(self.home)
        self.store.create_project("ep_proj", "Episode Test")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_episode_blocks_self_granted_human_permissions_and_enforces_budget(self) -> None:
        with self.assertRaises(PermissionError):
            start_episode(
                self.store,
                "ep_proj",
                "advance",
                "Try to self-approve",
                permissions={"approve_human_decision": True},
            )
        with self.assertRaises(PermissionError):
            start_episode(
                self.store,
                "ep_proj",
                "deliver",
                "Try to self-publish",
                permissions={"publish": True},
            )

        ep = start_episode(
            self.store,
            "ep_proj",
            "challenge",
            "Check novelty of mechanism",
            budget={"literature_searches": 1, "experiment_runs": 1},
        )
        record_episode_action(self.store, "ep_proj", ep["id"], "search prior art", budget_key="literature_searches")
        with self.assertRaises(RuntimeError):
            record_episode_action(self.store, "ep_proj", ep["id"], "second search", budget_key="literature_searches")

        updated = self.store.get_primitive("ep_proj", "episode", ep["id"])
        self.assertEqual(updated["status"], "STOPPED")
        self.assertEqual(updated["stop_reason"], "budget_exhausted")

    def test_mcp_rpc_initialize_list_and_call(self) -> None:
        init = handle_rpc(self.store, {"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init["result"]["serverInfo"]["name"], "resovo-mcp")

        listed = handle_rpc(self.store, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(len(listed["result"]["tools"]), 11)
        self.assertEqual(len(MCP_TOOLS), 11)

        # Call resovo_record + resovo_status + resovo_receipt_run + resovo_gate via MCP
        rec = handle_rpc(
            self.store,
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "resovo_record",
                    "arguments": {
                        "project_id": "ep_proj",
                        "kind": "claim",
                        "payload": {"claim_type": "observation", "statement": "Agents retry external tools."},
                    },
                },
            },
        )
        self.assertFalse(rec["result"]["isError"])

        rcpt = handle_rpc(
            self.store,
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "resovo_receipt_run",
                    "arguments": {
                        "project_id": "ep_proj",
                        "command": [sys.executable, "-c", "print('mcp_ok')"],
                    },
                },
            },
        )
        self.assertFalse(rcpt["result"]["isError"])
        rcpt_data = json.loads(rcpt["result"]["content"][0]["text"])
        self.assertEqual(rcpt_data["verification_status"], "PASS")

        st = handle_rpc(
            self.store,
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "resovo_status", "arguments": {"project_id": "ep_proj", "include_inbox": True}},
            },
        )
        st_data = json.loads(st["result"]["content"][0]["text"])
        self.assertEqual(st_data["counts"]["claims"], 1)
        self.assertEqual(st_data["counts"]["evidence"], 1)
        self.assertIn("inbox", st_data)

    def test_paused_episode_rejects_delayed_writes_until_explicit_resume(self) -> None:
        ep = start_episode(self.store, "ep_proj", "advance", "Pause safely")
        args = {"project_id": "ep_proj", "episode_id": ep["id"]}
        finish_episode(self.store, "ep_proj", ep["id"], status="PAUSED", stop_reason="user_request")
        finish_episode(self.store, "ep_proj", ep["id"], status="PAUSED", stop_reason="user_request")

        reopened = ResearchStore(self.home)
        with self.assertRaises(ValueError):
            record_episode_action(reopened, "ep_proj", ep["id"], "queued action")
        result = handle_rpc(
            reopened,
            {
                "jsonrpc": "2.0",
                "id": 30,
                "method": "tools/call",
                "params": {
                    "name": "resovo_record",
                    "arguments": dict(args, kind="issue", payload={
                        "id": "late-issue", "title": "queued edit", "issue_type": "drift_alert",
                    }),
                },
            },
        )["result"]
        self.assertTrue(result["isError"], result)
        paused = reopened.get_primitive("ep_proj", "episode", ep["id"])
        self.assertEqual("PAUSED", paused["status"])
        self.assertEqual([], paused["actions"])
        self.assertIsNone(reopened.get_primitive("ep_proj", "issue", "late-issue"))

        resumed = resume_episode(reopened, "ep_proj", ep["id"])
        self.assertEqual("ACTIVE", resumed["status"])
        record_episode_action(reopened, "ep_proj", ep["id"], "new action")
        self.assertEqual("ACTIVE", reopened.get_primitive("ep_proj", "episode", ep["id"])["status"])

    def test_cli_end_to_end_smoke(self) -> None:
        h = str(self.root / "cli_home")
        self.assertEqual(cli_main(["--home", h, "init", "--project", "c1", "--title", "CLI Proj"]), 0)
        self.assertEqual(
            cli_main(
                [
                    "--home",
                    h,
                    "record",
                    "claim",
                    "--project",
                    "c1",
                    "--type",
                    "observation",
                    "--statement",
                    "Observed retry storm",
                ]
            ),
            0,
        )
        self.assertEqual(cli_main(["--home", h, "status", "--project", "c1"]), 0)
        self.assertEqual(cli_main(["--home", h, "gate", "--project", "c1", "--scope", "draft"]), 0)


if __name__ == "__main__":
    unittest.main()
