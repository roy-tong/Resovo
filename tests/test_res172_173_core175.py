"""RES-172 / RES-173 / CORE-175: invalidation coverage, four-axis reference verification, usage export."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from resovo.capability_log import log_cost_event
from resovo.economics import export_execution_usage_records
from resovo.invalidation import propagate_invalidation
from resovo.literature import (
    aggregate_reference_status,
    record_doi_lookup,
    reference_verification_axes,
    verify_reference_primary,
)
from resovo.receipt import run_receipt
from resovo.schemas import Artifact, Claim, Evidence, Link, make_id
from resovo.store import ResearchStore


class InvalidationCoverageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="resovo-res172-")
        self.store = ResearchStore(Path(self.tmp.name))
        self.store.create_project("p", "Coverage")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _artifact(self, aid: str) -> str:
        return self.store.put_primitive(
            "artifact",
            Artifact(id=aid, project_id="p", rel_path=f"data/{aid}.csv", role="data",
                     sha256="h-" + aid, size_bytes=10).to_dict(),
        )["id"]

    def test_unregistered_dependents_are_surfaced_and_coverage_is_partial(self) -> None:
        changed = self._artifact("A1")
        linked = self.store.put_primitive(
            "claim", Claim(id="C-LINKED", project_id="p", claim_type="hypothesis",
                           statement="follows A1 through a registered edge", status="PROPOSED").to_dict(),
        )["id"]
        unlinked = self.store.put_primitive(
            "claim", Claim(id="C-UNLINKED", project_id="p", claim_type="hypothesis",
                           statement="names A1 only in its own metadata", status="PROPOSED").to_dict(),
        )["id"]
        self.store.put_primitive(
            "claim", dict(self.store.get_primitive("p", "claim", unlinked),
                          metadata={"artifact_ids": [changed]}),
        )
        self.store.put_primitive(
            "link",
            Link(id=make_id("LNK"), project_id="p", source_id=linked, target_id=changed,
                 relation="depends_on", confidence="registered_deterministic").to_dict(),
        )

        result = propagate_invalidation(self.store, "p", [changed])
        self.assertEqual([linked], result["expired_claims"])
        self.assertEqual("PROPOSED", self.store.get_primitive("p", "claim", unlinked)["status"])
        self.assertEqual(
            [{"node_id": unlinked, "kind": "claim", "field": "metadata.artifact_ids",
              "referenced_ids": [changed], "current_status": "PROPOSED",
              "action": "register_dependency_or_confirm_independent"}],
            result["unregistered_dependencies"],
        )
        self.assertEqual("partial", result["coverage"]["status"])
        self.assertEqual(1, result["coverage"]["unregistered_dependencies"])

        # Registering the edge moves the dependent into the deterministic cascade.
        self.store.put_primitive(
            "link",
            Link(id=make_id("LNK"), project_id="p", source_id=unlinked, target_id=changed,
                 relation="depends_on", confidence="registered_deterministic").to_dict(),
        )
        complete = propagate_invalidation(self.store, "p", [changed])
        self.assertEqual([], complete["unregistered_dependencies"])
        self.assertEqual("complete", complete["coverage"]["status"])
        self.assertEqual("EXPIRED", self.store.get_primitive("p", "claim", unlinked)["status"])


class ReferenceVerificationAxesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="resovo-res173-")
        self.store = ResearchStore(Path(self.tmp.name))
        self.store.create_project("p", "References")
        self.ev_id = self.store.put_primitive(
            "evidence",
            Evidence(id="REF-1", project_id="p", evidence_class="literature_primary", summary="cite",
                     verification_method="pending_primary_source_check", verification_status="UNCHECKED",
                     verification_scope="citation_existence_and_claim_support",
                     source_citation="Doe (2020). Example. doi:10.1000/xyz",
                     metadata={"doi": "10.1000/xyz"}).to_dict(),
        )["id"]

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_registry_lookup_alone_never_verifies_a_reference(self) -> None:
        updated = record_doi_lookup(
            self.store, "p", self.ev_id,
            {"found": True, "registry": "crossref", "title": "Example", "year": 2020, "status": "PASS"},
        )
        axes = reference_verification_axes(updated)
        self.assertEqual({"existence": "PASS", "metadata": "PASS",
                          "full_text": "UNCHECKED", "claim_support": "UNCHECKED"}, axes)
        self.assertEqual("UNCHECKED", updated["verification_status"])
        self.assertEqual("UNCHECKED", aggregate_reference_status(axes)[0])

    def test_pass_requires_every_axis(self) -> None:
        with self.assertRaises(ValueError):
            verify_reference_primary(self.store, "p", self.ev_id, status="PASS", reviewer="r",
                                     axes={"full_text": "PASS"})
        verified = verify_reference_primary(
            self.store, "p", self.ev_id, status="PASS", reviewer="Roy.Tong",
            axes={"existence": "PASS", "metadata": "PASS", "full_text": "PASS", "claim_support": "PASS"},
        )
        self.assertEqual("PASS", verified["verification_status"])
        rejected = verify_reference_primary(
            self.store, "p", self.ev_id, status="FAIL", reviewer="Roy.Tong",
            axes={"claim_support": "FAIL"},
        )
        self.assertEqual("FAIL", rejected["verification_status"])
        self.assertEqual("failed axes: claim_support", rejected["metadata"]["verification_status_reason"])

    def test_legacy_single_verdict_keeps_its_meaning(self) -> None:
        legacy = verify_reference_primary(self.store, "p", self.ev_id, status="PASS", reviewer="Roy.Tong")
        self.assertEqual("PASS", legacy["verification_status"])
        self.assertTrue(all(v == "PASS" for v in reference_verification_axes(legacy).values()))

    def test_not_found_is_a_failed_existence_axis(self) -> None:
        updated = record_doi_lookup(
            self.store, "p", self.ev_id,
            {"found": False, "registry": "crossref", "status": "INDETERMINATE", "error": "HTTP Error 404: Not Found"},
        )
        self.assertEqual("FAIL", reference_verification_axes(updated)["existence"])
        self.assertEqual("FAIL", updated["verification_status"])


class ExecutionUsageExportTest(unittest.TestCase):
    def test_receipts_and_token_events_export_as_unfinancialized_usage(self) -> None:
        with tempfile.TemporaryDirectory(prefix="resovo-core175-") as tmp:
            store = ResearchStore(Path(tmp))
            store.create_project("p", "Usage")
            import sys

            run_receipt(store, "p", [sys.executable, "-c", "print('ok')"])
            log_cost_event(store.home, "p", "model", activity="draft", model="m-1",
                           tokens_in=120, tokens_out=40)
            log_cost_event(store.home, "p", "human_judgment", human_minutes=10.0)
            records = export_execution_usage_records(store, "p")
            again = export_execution_usage_records(store, "p")
        # One receipt + one token-bearing cost event; the human-only event carries no quantity.
        self.assertEqual(2, len(records))
        self.assertEqual(sorted(r["usage_id"] for r in records), sorted(r["usage_id"] for r in again))
        for record in records:
            self.assertEqual("ovo.execution-usage/1", record["schema"])
            self.assertEqual("resovo", record["product"])
            self.assertFalse(record["financialized"])
            self.assertEqual("pending", record["outcome"]["acceptance_state"])
            self.assertGreaterEqual(record["resources"]["wall_seconds"], 0)
            self.assertGreaterEqual(record["attempts"]["count"], 1)
        receipt = next(r for r in records if r["usage_id"].startswith("resovo-receipt"))
        self.assertEqual("succeeded", receipt["outcome"]["status"])
        self.assertGreater(receipt["resources"]["wall_seconds"], 0.0)
        self.assertIn("started_at", receipt["timing"])
        tokens = next(r for r in records if r["usage_id"].startswith("resovo-cost"))
        self.assertEqual(120, tokens["resources"]["tokens_in"])
        self.assertEqual(40, tokens["resources"]["tokens_out"])
        self.assertIn("wall_seconds", tokens["quantity_notes"])
    def test_unscoped_models_have_distinct_stable_run_ids(self) -> None:
        with tempfile.TemporaryDirectory(prefix="resovo-multimodel-") as tmp:
            store = ResearchStore(Path(tmp))
            store.create_project("p", "Usage")
            log_cost_event(store.home, "p", "model", activity="draft", model="m-1",
                           tokens_in=120, tokens_out=40)
            log_cost_event(store.home, "p", "model", activity="draft", model="m-2",
                           tokens_in=100, tokens_out=30)
            records = export_execution_usage_records(store, "p")
            again = export_execution_usage_records(store, "p")
        self.assertEqual(2, len({r["run_id"] for r in records}))
        self.assertEqual(
            sorted((r["usage_id"], r["run_id"]) for r in records),
            sorted((r["usage_id"], r["run_id"]) for r in again),
        )


if __name__ == "__main__":
    unittest.main()
