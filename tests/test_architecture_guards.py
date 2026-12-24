"""OVO Family Architecture Guardrails for Resovo.

Enforces the four OVO Lab redlines:
1. Zero private paths in repo source/docs/tests.
2. Zero cross-product direct Python imports.
3. Single source file <= 1,500 lines and MCP tools <= 15.
4. Canonical OVO verdict vocabulary only (no PASS_WITH_WARNING / PASS_WITH_WARNINGS).
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

from resovo.mcp import MCP_TOOLS
from resovo.verdicts import CANONICAL, CHECK_LEVEL

REPO_ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_PATH_TOKENS = (
    "/Users/",
    "05-工具中心",
    "03-个人与求职",
    "03-个人思考",
    "AI 工作台",
)
SIBLING_PRODUCTS = ("askovo", "growovo", "verovo", "folovo", "vidovo", "adovo")


class TestArchitectureGuards(unittest.TestCase):
    def test_zero_private_paths(self) -> None:
        skip_dirs = {".git", ".venv", "build", "dist", "__pycache__"}
        for ext in ("*.py", "*.md", "*.toml", "*.txt"):
            for path in REPO_ROOT.rglob(ext):
                if any(part in skip_dirs or part.endswith(".egg-info") for part in path.parts):
                    continue
                if "tests" in path.parts and path.name == "test_architecture_guards.py":
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
                for tok in FORBIDDEN_PATH_TOKENS:
                    self.assertNotIn(tok, text, f"Forbidden private path token '{tok}' in {path}")

    def test_file_line_limit_under_1500(self) -> None:
        for path in (REPO_ROOT / "resovo").rglob("*.py"):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(len(lines), 1500, f"{path.name} exceeds 1500 lines ({len(lines)})")

    def test_mcp_tool_count_at_most_15(self) -> None:
        self.assertLessEqual(len(MCP_TOOLS), 15)
        self.assertEqual(len(MCP_TOOLS), 11)

    def test_zero_cross_product_imports(self) -> None:
        for path in (REPO_ROOT / "resovo").rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, SIBLING_PRODUCTS, f"Cross-product import {top} in {path}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, SIBLING_PRODUCTS, f"Cross-product import {top} in {path}")

    def test_canonical_verdicts_only(self) -> None:
        self.assertEqual(
            CANONICAL,
            ("PASS", "PASS_WITH_GAP", "FAIL", "BLOCKED", "UNPROVEN", "EXPIRED", "NOT_APPLICABLE"),
        )
        self.assertEqual(
            CHECK_LEVEL,
            ("PASS", "FAIL", "UNCHECKED", "INDETERMINATE", "EXPIRED"),
        )
        for path in (REPO_ROOT / "resovo").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("PASS_WITH_WARNING", text, f"Legacy verdict spelling in {path}")

    def test_drift_types_and_episode_defaults_ssot(self) -> None:
        import tempfile
        from resovo import cli, episodes, progress, schemas
        from resovo.store import ResearchStore

        # Episode defaults SSOT: ResearchEpisode factory uses schemas constants
        ep = schemas.ResearchEpisode(id="EP-1", project_id="p1", intent="discover", goal="g")
        self.assertEqual(schemas.DEFAULT_EPISODE_BUDGET, ep.budget)
        self.assertEqual(schemas.DEFAULT_EPISODE_PERMISSIONS, ep.permissions)

        # DRIFT_TYPES actively populated by check_alignment
        with tempfile.TemporaryDirectory() as td:
            store = ResearchStore(Path(td))
            const = schemas.Constitution(
                project_id="p1",
                title="Test",
                scientific_objectives=["causal inference"],
                non_goals=["pure ui"],
            )
            store.create_project("p1", "Test", constitution=const)
            store.put_primitive(
                "claim",
                schemas.Claim(id="C-1", project_id="p1", claim_type="empirical", statement="pure ui layout tweak").to_dict(),
            )
            rep = progress.check_alignment(store, "p1")
            self.assertTrue(rep["detected_drift_types"])
            self.assertTrue(set(rep["detected_drift_types"]) <= set(progress.DRIFT_TYPES))
            self.assertIn("problem_drift", rep["detected_drift_types"])
            self.assertIn("objective_drift", rep["detected_drift_types"])

            for index, drift_type in enumerate(progress.DRIFT_TYPES):
                issue = schemas.Issue(
                    id=f"I-{index}", project_id="p1", issue_type="drift_alert",
                    severity="major", title=drift_type, drift_type=drift_type,
                )
                store.put_primitive("issue", issue.to_dict())
                reopened = ResearchStore(Path(td))
                self.assertEqual(drift_type, reopened.get_primitive("p1", "issue", issue.id)["drift_type"])
                self.assertIn(drift_type, progress.check_alignment(reopened, "p1")["detected_drift_types"])
            with self.assertRaises(ValueError):
                schemas.Issue(
                    id="I-unknown", project_id="p1", issue_type="drift_alert",
                    severity="major", title="unknown", drift_type="unknown_drift",
                ).to_dict()

        # CLI references verify exposes --axes and discover exposes voi
        parser = cli.build_parser()
        args = parser.parse_args(["references", "verify", "--project", "p1", "--evidence-id", "E-1", "--status", "VERIFIED_PRIMARY", "--reviewer", "r", "--axes", "{}"])
        self.assertEqual("{}", args.axes)
        voi_args = parser.parse_args(["discover", "voi", "--project", "p1", "--action", "run", "--predicted-voi", "high", "--realized-outcome", "ok"])
        self.assertEqual("voi", voi_args.disc_cmd)


if __name__ == "__main__":
    unittest.main()
