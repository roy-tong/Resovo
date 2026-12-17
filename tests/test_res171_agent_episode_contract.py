"""RES-171: omitting ``episode_id`` must not bypass Episode permissions or budgets in agent mode."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from resovo.cli import main as cli_main
from resovo.episodes import enforce_episode_guard, episode_contract_required, start_episode
from resovo.mcp import handle_rpc
from resovo.store import ResearchStore

AGENT_MODE = {"RESOVO_AGENT_MODE": "1"}
INTERACTIVE = {"RESOVO_AGENT_MODE": "", "RESOVO_REQUIRE_EPISODE": ""}


def _rpc(name, **arguments):
    return handle_rpc(None, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": name, "arguments": arguments}})


def _call(store, name, **arguments):
    return handle_rpc(store, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": name, "arguments": arguments}})


def _error_text(result):
    return "\n".join(part.get("text", "") for part in result["result"].get("content", []))


class AgentModeEpisodeContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="resovo-res171-")
        self.root = Path(self.tmp.name)
        self.store = ResearchStore(self.root / "home")
        self.store.create_project("p", "Bypass study")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_agent_mode_requires_an_episode_for_every_controlled_mcp_call(self):
        marker = self.root / "ran.txt"
        cases = {
            "resovo_record": {"project_id": "p", "kind": "claim",
                              "payload": {"claim_type": "observation", "statement": "s"}},
            "resovo_judgment": {"project_id": "p", "actor_type": "AI_AGENT", "actor_name": "agent",
                                "decision_type": "note", "summary": "s"},
            "resovo_export": {"project_id": "p", "format": "fact-pack"},
            "resovo_discover": {"project_id": "p", "op": "opportunity", "statement": "a new idea"},
            "resovo_sync_diff": {"project_id": "p"},
            "resovo_receipt_run": {"project_id": "p",
                                   "command": [sys.executable, "-c",
                                               "open(%r, 'w').write('ran')" % str(marker)]},
        }
        with mock.patch.dict(os.environ, AGENT_MODE):
            for name, arguments in cases.items():
                with self.subTest(tool=name):
                    result = _call(self.store, name, **arguments)
                    self.assertTrue(result["result"]["isError"], name)
                    self.assertIn("Episode contract required", _error_text(result))
        # The refused receipt never reached the command.
        self.assertFalse(marker.exists())
        self.assertEqual([], self.store.list_primitives("p", "evidence"))

    def test_agent_mode_denies_permission_and_budget_even_with_an_episode(self):
        locked = start_episode(self.store, "p", "advance", "No artifacts allowed",
                               permissions={"create_artifacts": False})
        zero = start_episode(self.store, "p", "advance", "Zero experiments",
                             budget={"experiment_runs": 0, "literature_searches": 0})
        with mock.patch.dict(os.environ, AGENT_MODE):
            denied = _call(self.store, "resovo_record", project_id="p", kind="claim",
                           payload={"claim_type": "observation", "statement": "s"},
                           episode_id=locked["id"])
            self.assertTrue(denied["result"]["isError"])
            self.assertIn("lacks required permission 'create_artifacts'", _error_text(denied))

            exhausted = _call(self.store, "resovo_receipt_run", project_id="p",
                              command=[sys.executable, "-c", "print('never')"], episode_id=zero["id"])
            self.assertTrue(exhausted["result"]["isError"])
            self.assertIn("budget exhausted", _error_text(exhausted))
        self.assertEqual("STOPPED", self.store.get_primitive("p", "episode", zero["id"])["status"])

    def test_interactive_sessions_keep_the_episode_optional(self):
        with mock.patch.dict(os.environ, INTERACTIVE):
            self.assertFalse(episode_contract_required())
            result = _call(self.store, "resovo_record", project_id="p", kind="claim",
                           payload={"claim_type": "observation", "statement": "s"})
            self.assertFalse(result["result"]["isError"])
            self.assertIsNone(enforce_episode_guard(self.store, "p", None, action="probe"))

    def test_require_episode_env_alone_is_strict(self):
        with mock.patch.dict(os.environ, {"RESOVO_REQUIRE_EPISODE": "1", "RESOVO_AGENT_MODE": ""}):
            self.assertTrue(episode_contract_required())
            with self.assertRaises(PermissionError):
                enforce_episode_guard(self.store, "p", None, action="probe")
        with mock.patch.dict(os.environ, AGENT_MODE):
            with self.assertRaises(PermissionError):
                enforce_episode_guard(self.store, "p", None, action="probe", require_episode=False)

    @staticmethod
    def store_from(home: str) -> ResearchStore:
        return ResearchStore(Path(home))

    def test_cli_receipt_run_cannot_skip_the_contract_in_agent_mode(self):
        home = str(self.root / "cli_home")
        self.assertEqual(cli_main(["--home", home, "init", "--project", "c1", "--title", "CLI"]), 0)
        marker = self.root / "cli_ran.txt"
        argv = ["--home", home, "receipt", "run", "--project", "c1", "--",
                sys.executable, "-c", "open(%r, 'w').write('ran')" % str(marker)]
        import contextlib
        import io

        out = io.StringIO()
        with mock.patch.dict(os.environ, AGENT_MODE), contextlib.redirect_stdout(out):
            code = cli_main(argv)
        self.assertNotEqual(0, code)
        self.assertIn("Episode contract required", out.getvalue())
        self.assertIn("RESOVO_AGENT_MODE=1", out.getvalue())
        self.assertFalse(marker.exists())

        # The same command runs once an active episode is supplied.
        ep = start_episode(self.store_from(home), "c1", "advance", "Run one experiment")
        with mock.patch.dict(os.environ, AGENT_MODE), contextlib.redirect_stdout(io.StringIO()):
            ok = cli_main(["--home", home, "receipt", "run", "--project", "c1", "--episode", ep["id"], "--",
                           sys.executable, "-c", "open(%r, 'w').write('ran')" % str(marker)])
        self.assertEqual(0, ok)
        self.assertTrue(marker.exists())


if __name__ == "__main__":
    unittest.main()
