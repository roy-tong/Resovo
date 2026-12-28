from __future__ import annotations

import unittest

from resovo.readiness_audit import run_readiness_audit


class ReadinessRegressionTest(unittest.TestCase):
    def test_negative_text_never_passes_signoff_or_counter_evidence(self):
        report = run_readiness_audit(text="没有人工签核，也没有查找任何反证。")
        self.assertEqual("FAIL", report["verdict"])
        self.assertNotIn("门禁通过", report["launch_banner"])

    def test_plain_plan_has_failure_banner(self):
        report = run_readiness_audit(text="项目计划下周开会讨论。")
        self.assertEqual("FAIL", report["verdict"])
        self.assertIn("警告", report["launch_banner"])
        self.assertNotIn("门禁通过", report["launch_banner"])

    def test_text_claim_is_not_a_signed_receipt(self):
        report = run_readiness_audit(text="已完成人工签核，已查找反证。")
        self.assertEqual("PASS_WITH_GAP", report["verdict"])
        self.assertIn("不代表门禁通过", report["launch_banner"])


if __name__ == "__main__":
    unittest.main()
