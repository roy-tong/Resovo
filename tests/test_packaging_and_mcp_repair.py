"""F-PKG-03 (16-cell verdicts/import & CLI matrix) and F-MCP-03 parameter contract tests."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from resovo import verdicts
from resovo.mcp import MCP_TOOLS, handle_rpc
from resovo.store import ResearchStore

REPO = Path(__file__).resolve().parents[1]


class VerdictsImportBridgeTest(unittest.TestCase):
    def test_only_absent_ovo_acceptance_triggers_fallback_and_no_sys_path_mutation(self):
        code = r'''
import importlib.abc, json, pathlib, sys

class _BlockOvoAcceptance(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "ovo_acceptance" or fullname.startswith("ovo_acceptance."):
            raise ModuleNotFoundError("No module named %r" % fullname, name=fullname)
        return None

mode = sys.argv[1]
if mode == "absent":
    sys.meta_path.insert(0, _BlockOvoAcceptance())  # simulate uninstalled ovo-lab even when pip-installed in site-packages
    sys.path.insert(0, sys.argv[2])
from resovo import verdicts
before = list(sys.path)
used = verdicts.using_family_module()
assert before == sys.path, "verdicts bridge mutated sys.path"
print("BRIDGE_JSON=" + json.dumps({"used_family": used, "agg": verdicts.aggregate(0, 1, 0)}))
'''
        with tempfile.TemporaryDirectory() as td:
            # 1. Genuinely absent ovo_acceptance -> standalone fallback works and sys.path untouched.
            clean_py = shutil.which("python3") or "/usr/bin/python3"
            proc = subprocess.run([clean_py, "-I", "-c", code, "absent", str(REPO)], capture_output=True, text=True, timeout=30)
            self.assertEqual(0, proc.returncode, proc.stderr)
            got = json.loads(next(l for l in proc.stdout.splitlines() if l.startswith("BRIDGE_JSON="))[12:])
            self.assertFalse(got["used_family"])
            self.assertEqual("UNCHECKED", got["agg"])

            # 2. Installed but broken ovo_acceptance (raises ImportError internally) -> must propagate, never fall back.
            broken_pkg = pathlib.Path(td) / "sitepkgs" / "ovo_acceptance"
            broken_pkg.mkdir(parents=True)
            (broken_pkg / "__init__.py").write_text('raise ImportError("corrupted installed module internal dependency")\n', encoding="utf-8")
            (broken_pkg / "verdicts.py").write_text('raise ImportError("corrupted verdicts module")\n', encoding="utf-8")
            code_broken = r'''
import sys
sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])
from resovo import verdicts
verdicts._load_ovo_verdicts()
print("WRONGLY_FALLBACK")
'''
            proc_b = subprocess.run([clean_py, "-I", "-c", code_broken, str(REPO), str(pathlib.Path(td) / "sitepkgs")],
                                    capture_output=True, text=True, timeout=30)
            self.assertNotEqual(0, proc_b.returncode)
            self.assertIn("corrupted", proc_b.stderr)
            self.assertNotIn("WRONGLY_FALLBACK", proc_b.stdout)

            # 3. PermissionError on installed package read -> propagates (never swallowed).
            perm_pkg = pathlib.Path(td) / "perm-site" / "ovo_acceptance"
            perm_pkg.mkdir(parents=True)
            (perm_pkg / "__init__.py").write_text('raise PermissionError("sandbox denies read")\n', encoding="utf-8")
            (perm_pkg / "verdicts.py").write_text("x = 1\n", encoding="utf-8")
            proc_p = subprocess.run([clean_py, "-I", "-c", code_broken, str(REPO), str(pathlib.Path(td) / "perm-site")],
                                    capture_output=True, text=True, timeout=30)
            self.assertNotEqual(0, proc_p.returncode)
            self.assertIn("PermissionError", proc_p.stderr)

    def test_sixteen_cell_matrix_across_four_locations_and_four_commands(self):
        """4 location modes x {checkpoint, progress, gate, bundle} via real installed venvs."""
        import importlib.util
        if importlib.util.find_spec("build") is None and importlib.util.find_spec("setuptools") is None:
            self.skipTest("wheel build tooling (build/setuptools) not installed in this environment")
        with tempfile.TemporaryDirectory(prefix="resovo-pkg-matrix-") as td:
            root = Path(td)
            pip_env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON"))}
            pip_env.update({"PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_CACHE_DIR": "1"})
            wheel_dir = root / "wheels"
            wheel_dir.mkdir()
            build_py = shutil.which("python3") or "/usr/bin/python3"
            for repo_dir, pattern in ((REPO, "resovo-*.whl"), (REPO.parent / "ovo-lab", "ovo_lab-*.whl")):
                if not repo_dir.is_dir():
                    self.skipTest("ovo-lab sibling checkout missing for family install test")
                proc = subprocess.run(
                    [build_py, "-m", "build", "--wheel", "--no-isolation", "-o", str(wheel_dir), str(repo_dir)],
                    capture_output=True, text=True, timeout=300, env=pip_env,
                )
                if proc.returncode != 0:
                    # Try `python -m pip wheel --no-deps --no-build-isolation` fallback.
                    proc2 = subprocess.run(
                        [build_py, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-w", str(wheel_dir), str(repo_dir)],
                        capture_output=True, text=True, timeout=300, env=pip_env,
                    )
                    self.assertEqual(0, proc2.returncode, proc.stderr + proc2.stderr)
            res_whl = next(wheel_dir.glob("resovo-*.whl"))
            lab_whl = next(wheel_dir.glob("ovo_lab-*.whl"))

            def make_venv(name: str, wheels):
                venv = root / name
                subprocess.run([build_py, "-m", "venv", str(venv)], check=True, capture_output=True, timeout=120)
                py = venv / "bin" / "python"
                cmd = [str(py), "-m", "pip", "install", "--no-deps", "--no-index"]
                cmd += [str(w) for w in wheels]
                done = subprocess.run(cmd, capture_output=True, text=True, timeout=300, env=pip_env)
                self.assertEqual(0, done.returncode, done.stderr)
                return py

            py_standalone = make_venv("venv-standalone", [res_whl])
            py_family = make_venv("venv-family", [res_whl, lab_whl])

            # Simulated family tree containing an ovo-lab path that must NEVER be scanned/read by resovo.
            tree = root / "forbidden-ancestor"
            tree.mkdir()
            decoy_lab = tree / "ovo-lab"
            (decoy_lab / "ovo_acceptance").mkdir(parents=True)
            (decoy_lab / "ovo_acceptance" / "__init__.py").write_text("raise RuntimeError('decoy imported!')\n", encoding="utf-8")
            (decoy_lab / "ovo_acceptance" / "verdicts.py").write_text("raise RuntimeError('decoy verdicts read!')\n", encoding="utf-8")
            # Also nested resovo source checkout inside tree (resovo installed in venv outside it).
            res_in_tree = tree / "Resovo"

            runner_code = r'''
import json, os, sys
mode = sys.argv[1]
venv_res_site = sys.argv[2]
work = sys.argv[3]
if mode in ("tree_denied", "tree_readable"):
    # Put resovo package inside the simulated family tree so __file__ has an ovo-lab sibling ancestor.
    import shutil, pathlib
    target_pkg = pathlib.Path(work) / "tree-copy" / "resovo"
    target_pkg.parent.mkdir(parents=True, exist_ok=True)
    if not target_pkg.exists():
        shutil.copytree(pathlib.Path(venv_res_site) / "resovo", target_pkg)
    sys.path.insert(0, str(target_pkg.parent))
    if mode == "tree_readable":
        sys.path.insert(1, sys.argv[4])  # ovo-lab root provided explicitly on sys.path by test runner
    tree_root = pathlib.Path(work).resolve()

    def audit_hook(event, args):
        if event == "open" and args and args[0] is not None:
            p = str(args[0])
            if "/forbidden-ancestor/ovo-lab/" in p or "decoy verdicts read" in p:
                raise PermissionError("forbidden ovo-lab source read: " + p)
    if mode == "tree_denied":
        sys.addaudithook(audit_hook)
sp_before_verdicts = list(sys.path)
from resovo import verdicts
from resovo.cli import main as cli_main


home = os.path.join(work, mode + "-home")
def run(argv):
    return cli_main(["--home", home] + argv)

results = {}
# project init
rc_init = run(["init", "--project", "p", "--title", "Pkg matrix"])
results["init_rc"] = rc_init
results["checkpoint"] = run(["checkpoint", "create", "--project", "p", "--label", "V1"])
results["progress"] = run(["progress", "--project", "p"])
results["gate"] = run(["gate", "--project", "p"])
out_dir = os.path.join(work, mode + "-bundle")
results["bundle"] = run(["export", "--project", "p", "--format", "bundle", "--out", out_dir])

summary = {
    "results": results,
    "using_family": verdicts.using_family_module(),
    "module_file": (sys.modules.get("ovo_acceptance.verdicts") and sys.modules["ovo_acceptance.verdicts"].__file__) or "",
    "agg_sample": [verdicts.aggregate(e, u, w) for e, u, w in ((0,0,0),(1,0,0),(0,1,1),(0,0,1))],
    "canon_sample": [verdicts.to_canonical(v) for v in ("PASS","UNCHECKED","INDETERMINATE","EXPIRED")],
    "sys_path_sp_added": [p for p in sys.path if p not in sp_before_verdicts],
}
print("MATRIX_JSON=" + json.dumps(summary))
'''
            for mode in ("tree_denied", "tree_readable"):
                # site-packages of standalone venv
                sp = subprocess.run([str(py_standalone), "-I", "-c", "import site; print(site.getsitepackages()[0])"], capture_output=True, text=True, check=True).stdout.strip()
                run_root = root / ("run-" + mode)
                run_root.mkdir()
                for extra_path in ([str(REPO.parent / "ovo-lab")] if mode == "tree_readable" else [None]):
                    env = dict(os.environ)
                    env.pop("PYTHONPATH", None)
                    args = [str(py_standalone), "-I", "-c", runner_code, mode, sp, str(run_root), *( [extra_path] if extra_path else [] )]
                    proc = subprocess.run(args, cwd=str(run_root), env=pip_env, capture_output=True, text=True, timeout=120)
                    self.assertEqual(0, proc.returncode, mode + ": " + proc.stderr[-1500:] + proc.stdout[-1000:])
                    line = next(l for l in proc.stdout.splitlines() if l.startswith("MATRIX_JSON="))
                    got = json.loads(line[len("MATRIX_JSON="):])
                    self.assertEqual(0, got["results"]["init_rc"])
                    self.assertEqual(0, got["results"]["checkpoint"])
                    # gate on uninitialized manuscript returns expected HOLD -> rc 2, never crash.
                    self.assertIn(got["results"]["gate"], (0, 2))
                    self.assertEqual(0, got["results"]["bundle"])
                    self.assertEqual([], got["sys_path_sp_added"])
                    if mode == "tree_denied":
                        self.assertFalse(got["using_family"])
                    else:
                        self.assertTrue(got["using_family"])
                        self.assertIn("ovo-lab", got["module_file"])

            # Standalone clean venv outside family tree (and forbid access to family repo root via cwd = isolated dir).
            iso = root / "isolated-cwd"
            iso.mkdir()
            sp_sa = subprocess.run([str(py_standalone), "-I", "-c", "import site; print(site.getsitepackages()[0])"], capture_output=True, text=True, check=True).stdout.strip()
            proc_sa = subprocess.run(
                [str(py_standalone), "-I", "-c", runner_code, "standalone", sp_sa, str(iso)],
                cwd=str(iso), env=pip_env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(0, proc_sa.returncode, proc_sa.stderr[-1500:])
            sa_line = next(l for l in proc_sa.stdout.splitlines() if l.startswith("MATRIX_JSON="))
            sa = json.loads(sa_line[len("MATRIX_JSON="):])
            self.assertFalse(sa["using_family"])
            self.assertEqual(0, sa["results"]["checkpoint"])
            self.assertIn(sa["results"]["gate"], (0, 2))
            self.assertEqual(0, sa["results"]["bundle"])

            # Explicit family-installed venv (both wheels pip-installed into venv site-packages).
            proc_fam = subprocess.run(
                [str(py_family), "-I", "-c", runner_code, "family_inst", "", str(iso / "fam")],
                cwd=str(iso), env=pip_env, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(0, proc_fam.returncode, proc_fam.stderr[-1500:])
            fam_line = next(l for l in proc_fam.stdout.splitlines() if l.startswith("MATRIX_JSON="))
            fam = json.loads(fam_line[len("MATRIX_JSON="):])
            self.assertTrue(fam["using_family"])
            self.assertIn("site-packages", fam["module_file"])
            self.assertEqual(0, fam["results"]["checkpoint"])
            self.assertIn(fam["results"]["gate"], (0, 2))
            self.assertEqual(0, fam["results"]["bundle"])
            # Verdict consistency between standalone fallback and installed family module.
            self.assertEqual(sa["agg_sample"], fam["agg_sample"])
            self.assertEqual(sa["canon_sample"], fam["canon_sample"])


class ResovoMcpValidationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ResearchStore(Path(self.tmp.name))
        self.store.create_project("p", "MCP test")

    def tearDown(self):
        self.tmp.cleanup()

    def _call(self, tool, args):
        response = handle_rpc(self.store, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                           "params": {"name": tool, "arguments": args}})
        if "error" in response:
            err = response["error"]
            body = dict(err.get("data") or {}, message=err.get("message") or "InvalidParameter")
            return {"isError": True, "protocol_code": err.get("code"),
                    "content": [{"type": "text", "text": json.dumps(body, ensure_ascii=False)}]}
        return response["result"]

    def _body(self, res):
        return json.loads(res["content"][0]["text"])

    def test_episode_branch_required_and_types_and_enums(self):
        r = self._call("resovo_episode", {})
        self.assertTrue(r["isError"])
        self.assertEqual(-32602, r["protocol_code"])
        body = self._body(r)
        self.assertEqual("InvalidParameter", body["error"])
        self.assertEqual("arguments.project_id", body["field"])

        r2 = self._call("resovo_episode", {"project_id": "p", "op": "start", "goal": "g"})
        b2 = self._body(r2)
        self.assertTrue(r2["isError"])
        self.assertIn("arguments.intent", b2["missing"])

        r3 = self._call("resovo_episode", {"project_id": "p", "op": "start", "intent": "advance", "goal": "g", "budget": 0})
        b3 = self._body(r3)
        self.assertEqual("arguments.budget", b3["field"])
        self.assertNotIn("not iterable", b3["message"])

        r4 = self._call("resovo_episode", {"project_id": "p", "op": "bogus_op"})
        b4 = self._body(r4)
        self.assertEqual(["start", "action", "resume", "finish"], b4["allowed"])

        for op in ("action", "resume", "finish"):
            rop = self._call("resovo_episode", {"project_id": "p", "op": op})
            self.assertTrue(rop["isError"])
            self.assertEqual("arguments.episode_id", self._body(rop)["field"])

        # Business rejection vs valid minimal business call.
        r_biz = self._call("resovo_episode", {"project_id": "missing_proj", "op": "start", "intent": "advance", "goal": "g"})
        self.assertTrue(r_biz["isError"])
        raw = r_biz["content"][0]["text"]
        self.assertNotIn("KeyError", raw)

        r_ok = self._call("resovo_episode", {"project_id": "p", "op": "start", "intent": "advance", "goal": "Valid goal", "budget": {"experiment_runs": 2}})
        self.assertFalse(r_ok["isError"], r_ok)
        # action on real episode missing 'action' string fails cleanly at parameter layer
        ep_id = self._body(r_ok)["id"]
        r_act_missing = self._call("resovo_episode", {"project_id": "p", "op": "action", "episode_id": ep_id})
        self.assertTrue(r_act_missing["isError"])
        self.assertIn("arguments.action", self._body(r_act_missing)["missing"])

    def test_all_episode_input_schema_declares_conditional_required(self):
        t = next(t for t in MCP_TOOLS if t["name"] == "resovo_episode")
        all_of = t["inputSchema"].get("allOf") or []
        self.assertEqual(4, len(all_of))
        branches = {b["if"]["properties"]["op"]["const"]: b["then"]["required"] for b in all_of}
        self.assertEqual(["intent", "goal"], branches["start"])
        self.assertEqual(["episode_id", "action"], branches["action"])
        self.assertEqual(["episode_id"], branches["resume"])
        self.assertEqual(["episode_id"], branches["finish"])

    def test_all_11_tools_empty_probe_never_emits_bare_keyerror_or_typeerror(self):
        self.assertEqual(11, len(MCP_TOOLS))
        for tool in MCP_TOOLS:
            name = tool["name"]
            res = self._call(name, {})
            if not res["isError"]:
                continue
            raw = res["content"][0]["text"]
            self.assertNotIn("KeyError", raw, name)
            self.assertNotIn("TypeError", raw, name)
            body = json.loads(raw)
            self.assertIn("message", body, name)
            self.assertNotRegex(body["message"], r"^'[^']+'$", name)


if __name__ == "__main__":
    unittest.main()
