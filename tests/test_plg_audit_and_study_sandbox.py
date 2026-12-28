"""Tests for Resovo Zero-Login Evidence Audit (/audit), Outreach Composer, Hamilton Study Sandbox (/studies/new), and Strict CSP."""
from __future__ import annotations

import json
import re
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from resovo.readiness_audit import (
    AUDIT_PRESETS,
    READINESS_WARNING_THRESHOLD,
    compose_research_outreach,
    list_readiness_presets,
    run_async_deep_review,
    run_readiness_audit,
)
from resovo.schemas import Claim, Evidence
from resovo.store import ResearchStore
from resovo.study_pacing import build_study_pacing_plan, compute_curve_weights, hamilton_allocate_int
from resovo.web_console import create_server


class ResovoPlgAuditAndStudySandboxTest(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.home = Path(self._td.name)
        self.store = ResearchStore(self.home)

    def tearDown(self) -> None:
        self._td.cleanup()

    def test_hamilton_exact_integer_zero_drift_across_curves_and_days(self) -> None:
        for shape in ("flat", "ramp", "bell"):
            for days in (1, 3, 7, 14, 29, 30):
                weights = compute_curve_weights(days, shape)
                for total in (1, 7, 50, 137, 999):
                    alloc = hamilton_allocate_int(total, weights)
                    self.assertEqual(days, len(alloc))
                    self.assertEqual(total, sum(alloc))
                    self.assertTrue(all(isinstance(v, int) and v >= 0 for v in alloc))

    def test_study_pacing_fold_back_and_honest_boundaries(self) -> None:
        # Total 100, secondary 15% = 15 < min floor 25 -> automatically folded back into primary_empirical
        plan = build_study_pacing_plan(
            total_quota=100,
            days=14,
            shape="ramp",
            unit_kind="verification_runs",
            secondary_tracks=[{"track": "counter_evidence_sweep", "share_pct": 15}],
            min_track_quota=25,
            readiness_score=58,
        )
        self.assertTrue(plan["exact_sum_verified"])
        self.assertEqual({"primary_empirical": 100}, plan["track_allocations"])
        self.assertEqual(1, len(plan["rollovers"]))
        self.assertEqual("counter_evidence_sweep", plan["rollovers"][0]["from_track"])
        self.assertEqual("primary_empirical", plan["rollovers"][0]["to_track"])
        self.assertTrue(plan["readiness_gate"]["pre_decision_warning"])
        self.assertTrue(plan["chart_contract"]["plots_deterministic_quota_only"])
        self.assertFalse(plan["chart_contract"]["projected_closures_plotted"])
        self.assertTrue(plan["estimated_closures"]["not_a_discovery_guarantee"])
        self.assertTrue(plan["estimated_closures"]["display_range"].startswith("≈ "))

        # Larger quota: secondary 25% of 203 = 50 >= 25 survives, and daily track sums match exactly
        split = build_study_pacing_plan(
            total_quota=203,
            days=19,
            shape="bell",
            unit_kind="primary_samples",
            secondary_tracks=[{"track": "secondary_ablation", "share_pct": 25}],
            min_track_quota=25,
        )
        self.assertTrue(split["exact_sum_verified"])
        self.assertEqual(0, len(split["rollovers"]))
        self.assertEqual(203, sum(split["track_allocations"].values()))
        for day in split["schedule"]:
            self.assertEqual(day["committed_quota"], sum(day["track_quota"].values()))
        self.assertEqual(203, split["schedule"][-1]["cumulative_quota"])

    def test_five_presets_project_audit_and_timeout_race(self) -> None:
        self.assertEqual(5, len(list_readiness_presets()))
        self.assertEqual(5, len(AUDIT_PRESETS))

        trap = run_readiness_audit(self.store, preset_id="market-synthetic-trap")
        self.assertLess(trap["score"], READINESS_WARNING_THRESHOLD)
        self.assertTrue(trap["pre_decision_warning"])
        self.assertEqual("BLOCKED", trap["verdict"])
        bads = [c for c in trap["checks"] if c["status"] == "bad"]
        self.assertGreaterEqual(len(bads), 3)
        self.assertTrue(all(c["auto_expand"] is True for c in bads))

        clean = run_readiness_audit(self.store, preset_id="empirical-clean-baseline")
        self.assertGreaterEqual(clean["score"], 95)
        self.assertFalse(clean["pre_decision_warning"])
        self.assertEqual("PASS", clean["verdict"])

        # Audit a real ResearchStore project with a DOI-only citation and stale claim
        self.store.create_project("proj-audit", "Pricing Paper")
        self.store.put_primitive("claim", Claim(
            id="CLM-1", project_id="proj-audit", claim_type="empirical",
            statement="Conversion improved by 42% after launch", status="EXPIRED",
        ).to_dict())
        self.store.put_primitive("evidence", Evidence(
            id="EVD-1", project_id="proj-audit", evidence_class="literature_primary",
            summary="DOI resolved only", verification_status="UNCHECKED",
            metadata={"verification_axes": {"existence": "PASS", "metadata": "PASS", "full_text": "UNCHECKED"}},
        ).to_dict())
        proj_rep = run_readiness_audit(self.store, project_id="proj-audit")
        self.assertEqual("resovo_project", proj_rep["source_mode"])
        self.assertTrue(proj_rep["pre_decision_warning"])
        self.assertEqual("BLOCKED", proj_rep["verdict"])

        # Async deep review timeout fallback
        def slow_reviewer(_rep):
            time.sleep(0.30)
            return {"headline": "late", "notes": []}

        timed = run_async_deep_review(trap, timeout_ms=60, reviewer=slow_reviewer)
        self.assertTrue(timed["timed_out"])
        self.assertEqual("timeout_fallback", timed["status"])
        self.assertEqual("UNCHECKED", timed["verdict"])

    def test_outreach_composer_draft_only_and_overclaim_guard(self) -> None:
        rep = run_readiness_audit(self.store, preset_id="paper-stale-receipt")
        draft = compose_research_outreach(rep, template_id="coauthor_memo_en", recipient_name="Dr. Lin")
        self.assertEqual("draft_only", draft["delivery_mode"])
        self.assertFalse(draft["auto_send"])
        self.assertIn(str(rep["score"]), draft["rendered_subject"])
        self.assertEqual("PASS", draft["verdict"])

        hype = compose_research_outreach(
            rep,
            template_id="coauthor_memo_en",
            custom_body="This gives guaranteed acceptance and is 100% proven.",
        )
        self.assertEqual("PASS_WITH_GAP", hype["verdict"])
        self.assertGreaterEqual(len(hype["guard_warnings"]), 1)

    def test_strict_csp_web_console_routes_and_api_flow(self) -> None:
        server, _app = create_server(host="127.0.0.1", port=0, home=self.home)
        port = server.server_address[1]
        base = "http://127.0.0.1:%d" % port
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            for route in ("/", "/audit", "/studies/new", "/app/studies/new"):
                with urllib.request.urlopen(base + route, timeout=5) as resp:
                    self.assertEqual(200, resp.status)
                    csp = resp.headers.get("Content-Security-Policy", "")
                    self.assertIn("script-src 'self'", csp)
                    self.assertIn("style-src 'self'", csp)
                    self.assertEqual("nosniff", resp.headers.get("X-Content-Type-Options"))
                    self.assertEqual("DENY", resp.headers.get("X-Frame-Options"))
                    html = resp.read().decode("utf-8")
                    self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)", html, re.I))
                    self.assertNotIn("onclick=", html.lower())
                    self.assertNotIn("style=", html.lower())

            for static_path in ("/static/resovo-ui.css", "/static/audit.js", "/static/sandbox.js"):
                with urllib.request.urlopen(base + static_path, timeout=5) as resp:
                    self.assertEqual(200, resp.status)
                    self.assertGreater(len(resp.read()), 100)

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(base + "/static/../web_console.py", timeout=5)
            self.assertEqual(404, ctx.exception.code)

            def post(path: str, payload: dict) -> dict:
                req = urllib.request.Request(
                    base + path,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=5) as r:
                    return json.loads(r.read().decode("utf-8"))

            audit_res = post("/api/audit/run", {"preset_id": "doi-only-citation"})
            self.assertTrue(audit_res["pre_decision_warning"])

            deep_res = post("/api/audit/deep-review", {"audit_id": audit_res["audit_id"]})
            self.assertEqual("UNCHECKED", deep_res["verdict"])

            out_res = post("/api/audit/outreach", {"audit_id": audit_res["audit_id"], "template_id": "coauthor_memo_zh"})
            self.assertFalse(out_res["auto_send"])

            sim_res = post("/api/studies/simulate", {
                "total_quota": 100,
                "days": 10,
                "shape": "ramp",
                "secondary_tracks": [{"track": "counter_evidence_sweep", "share_pct": 15}],
                "min_track_quota": 25,
            })
            self.assertTrue(sim_res["exact_sum_verified"])
            self.assertTrue(sim_res["readiness_gate"]["pre_decision_warning"])
            self.assertEqual(1, len(sim_res["rollovers"]))
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
