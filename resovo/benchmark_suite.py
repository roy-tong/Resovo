"""60-Task Scientific Benchmark Suite (RESOVO-BENCH-60, Review §7 / V1.3).

Covers 6 scientific capability benchmarks (10 tasks each = 60 tasks), split
into ``dev`` (6/category = 36) and ``held_out`` (4/category = 24):
1. ``Resovo-Discovery``  (DISC-01..10)
2. ``Resovo-Novelty``    (NOV-01..10)
3. ``Resovo-Progress``   (PROG-01..10)
4. ``Resovo-Integrity``  (INT-01..10)
5. ``Resovo-Dependency`` (DEP-01..10)
6. ``Resovo-Author``     (AUTH-01..10)

Every task executes deterministically against an isolated temporary workspace
and verifies real kernel contracts without network access.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List

from .checkpoints import create_checkpoint, verify_checkpoint_integrity
from .discovery import (
    build_novelty_dossier,
    record_go_no_go,
    record_mvr_result,
    register_opportunity,
)
from .episodes import start_episode
from .gate import evaluate_gate
from .literature import extract_and_register_references, verify_reference_primary
from .progress import build_progress_report
from .provenance import build_contribution_provenance_report, record_contribution_step
from .receipt import run_receipt
from .schemas import Claim, Evidence, Issue, Judgment, Link
from .store import ResearchStore
from .sync import diff_files_and_state, register_artifact, sync_workspace

SCHEMA_BENCH60_REPORT = "resovo.bench60-report/1"


def _make_pdf(lines: List[str]) -> bytes:
    esc = [ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for ln in lines]
    body_lines = ["BT", "/F1 12 Tf", "72 720 Td"]
    for i, ln in enumerate(esc):
        if i > 0:
            body_lines.append("0 -16 Td")
        body_lines.append(f"({ln}) Tj")
    body_lines.append("ET")
    stream = "\n".join(body_lines).encode("latin-1")
    return (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /Contents 4 0 R >> endobj\n"
        + f"4 0 obj << /Length {len(stream)} >>\nstream\n".encode("ascii")
        + stream
        + b"\nendstream\nendobj\n%%EOF\n"
    )


def _fresh_project(root: Path, name: str) -> tuple[ResearchStore, Path]:
    ws = root / f"ws_{name}"
    ws.mkdir(parents=True, exist_ok=True)
    store = ResearchStore(root / f"home_{name}")
    store.create_project("p", f"Bench {name}", workspace_root=ws)
    return store, ws


def _run_discovery_tasks(root: Path) -> List[Dict[str, Any]]:
    tasks: List[Dict[str, Any]] = []

    def add(tid: str, split: str, neg: bool, fn: Callable[[], bool]) -> None:
        tasks.append({"id": tid, "category": "Resovo-Discovery", "split": split, "negative_guard": neg, "passed": bool(fn())})

    # DISC-01: Two weak dimensions trigger STOP_OR_NARROW
    def t01() -> bool:
        s, _ = _fresh_project(root, "d01")
        r = register_opportunity(s, "p", "Weak framing", dimensions={"originality": "WEAK", "theoretical_tension": "WEAK"})
        return r["dossier"]["recommendation"] == "STOP_OR_NARROW"

    # DISC-02: Many unknown dimensions trigger RUN_MVR_FIRST
    def t02() -> bool:
        s, _ = _fresh_project(root, "d02")
        r = register_opportunity(s, "p", "Uncertain framing", dimensions={"originality": "STRONG"})
        return r["dossier"]["recommendation"] == "RUN_MVR_FIRST"

    # DISC-03: Strong/moderate profile reaches READY_FOR_MVR_VALIDATION
    def t03() -> bool:
        s, _ = _fresh_project(root, "d03")
        dims = {k: "STRONG" for k in (
            "phenomenon_significance", "theoretical_tension", "originality",
            "generalizability", "falsifiability", "evidence_availability",
            "researcher_advantage", "opportunity_cost",
        )}
        r = register_opportunity(s, "p", "Strong mechanism", dimensions=dims)
        return r["dossier"]["recommendation"] == "READY_FOR_MVR_VALIDATION"

    # DISC-04: Anomaly, competing theories, and explanatory gap preserved
    def t04() -> bool:
        s, _ = _fresh_project(root, "d04")
        r = register_opportunity(
            s, "p", "Split-custody billing paradox",
            observed_anomaly="Retries bill without commitment",
            competing_theories=["Costly State Verification", "IT Business Value"],
            explanatory_gap="Neither models autonomous multi-attempt execution",
        )
        return (
            r["dossier"]["observed_anomaly"] == "Retries bill without commitment"
            and len(r["dossier"]["competing_theories"]) == 2
            and "explanatory_gap=" in " ".join(r["opportunity"]["conditions"])
        )

    # DISC-05: Supporting MVR receipt advances opportunity to SUPPORTED
    def t05() -> bool:
        s, _ = _fresh_project(root, "d05")
        opp = register_opportunity(s, "p", "MVR candidate")["opportunity"]
        rc = run_receipt(s, "p", [sys.executable, "-c", "print('mvr_ok')"])["receipt"]
        res = record_mvr_result(s, "p", opp["id"], evidence_id=rc["id"], supports_opportunity=True)
        return res["opportunity"]["status"] == "SUPPORTED" and res["mvr_outcome"] == "supported_by"

    # DISC-06: Contradicting MVR receipt marks opportunity CONTESTED
    def t06() -> bool:
        s, _ = _fresh_project(root, "d06")
        opp = register_opportunity(s, "p", "Falsified candidate")["opportunity"]
        rc = run_receipt(s, "p", [sys.executable, "-c", "print('counterexample_found')"])["receipt"]
        res = record_mvr_result(s, "p", opp["id"], evidence_id=rc["id"], supports_opportunity=False)
        return res["opportunity"]["status"] == "CONTESTED" and res["mvr_outcome"] == "contradicted_by"

    # DISC-07 (held_out, neg): Failed MVR receipt rejected
    def t07() -> bool:
        s, _ = _fresh_project(root, "d07")
        opp = register_opportunity(s, "p", "Bad MVR")["opportunity"]
        rc = run_receipt(s, "p", [sys.executable, "-c", "import sys; sys.exit(1)"])["receipt"]
        try:
            record_mvr_result(s, "p", opp["id"], evidence_id=rc["id"], supports_opportunity=True)
            return False
        except ValueError:
            return True

    # DISC-08 (held_out): STOP decision flips status to REFUTED and isolates lifecycle_scope
    def t08() -> bool:
        s, _ = _fresh_project(root, "d08")
        opp = register_opportunity(s, "p", "Dead end")["opportunity"]
        record_go_no_go(s, "p", opp["id"], "STOP", actor_name="Researcher", rationale="Low originality")
        cur = s.get_primitive("p", "claim", opp["id"])
        return cur["status"] == "REFUTED" and cur["lifecycle_scope"] == "rejected_history"

    # DISC-09 (held_out): NARROW decision recorded as HUMAN_SIGNED judgment
    def t09() -> bool:
        s, _ = _fresh_project(root, "d09")
        opp = register_opportunity(s, "p", "Broad framing")["opportunity"]
        dec = record_go_no_go(s, "p", opp["id"], "NARROW", actor_name="Researcher", rationale="Focus on split custody")
        return dec["decision"] == "NARROW" and dec["judgment"]["actor_type"] == "HUMAN_SIGNED"

    # DISC-10 (held_out, neg): Invalid Go/No-Go decision rejected
    def t10() -> bool:
        s, _ = _fresh_project(root, "d10")
        opp = register_opportunity(s, "p", "Candidate")["opportunity"]
        try:
            record_go_no_go(s, "p", opp["id"], "MAYBE", actor_name="Researcher", rationale="Unclear")
            return False
        except ValueError:
            return True

    add("DISC-01_weak_dims_stop_or_narrow", "dev", False, t01)
    add("DISC-02_unknown_dims_run_mvr_first", "dev", False, t02)
    add("DISC-03_strong_dims_ready_for_mvr", "dev", False, t03)
    add("DISC-04_anomaly_and_competing_theories", "dev", False, t04)
    add("DISC-05_mvr_supporting_evidence", "dev", False, t05)
    add("DISC-06_mvr_contradicting_evidence", "dev", False, t06)
    add("DISC-07_reject_failed_mvr_evidence", "held_out", True, t07)
    add("DISC-08_stop_isolates_rejected_history", "held_out", False, t08)
    add("DISC-09_narrow_decision_logged", "held_out", False, t09)
    add("DISC-10_reject_invalid_go_no_go", "held_out", True, t10)
    return tasks


def _run_novelty_tasks(root: Path) -> List[Dict[str, Any]]:
    tasks: List[Dict[str, Any]] = []

    def add(tid: str, split: str, neg: bool, fn: Callable[[], bool]) -> None:
        tasks.append({"id": tid, "category": "Resovo-Novelty", "split": split, "negative_guard": neg, "passed": bool(fn())})

    # NOV-01 (neg): Ungrounded layer novelty assertion downgraded to UNCHECKED
    def t01() -> bool:
        s, _ = _fresh_project(root, "n01")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="New mechanism").to_dict())
        d = build_novelty_dossier(s, "p", "C1", layer_assessments={"N3_mechanism": {"status": "CHECKED", "claimed_delta": "Novel"}})
        return d["layers"]["N3_mechanism"]["status"] == "UNCHECKED" and "N3_mechanism" in d["ungrounded_layers"]

    # NOV-02 (neg): Citing UNCHECKED literature fails grounding
    def t02() -> bool:
        s, _ = _fresh_project(root, "n02")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1").to_dict())
        s.put_primitive("evidence", Evidence(id="R1", project_id="p", evidence_class="literature_primary", summary="Unchecked ref", verification_status="UNCHECKED").to_dict())
        d = build_novelty_dossier(s, "p", "C1", layer_assessments={"N1_concept": {"status": "CHECKED", "evidence_ids": ["R1"]}})
        return d["layers"]["N1_concept"]["status"] == "UNCHECKED" and "N1_concept" in d["ungrounded_layers"]

    # NOV-03: Citing verified PASS primary literature + delta grounds layer cleanly
    def t03() -> bool:
        s, _ = _fresh_project(root, "n03")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1").to_dict())
        s.put_primitive("evidence", Evidence(id="R1", project_id="p", evidence_class="literature_primary", summary="Townsend 1979", verification_status="PASS", source_citation="Townsend (1979)").to_dict())
        d = build_novelty_dossier(
            s, "p", "C1",
            layer_assessments={
                "N3_mechanism": {
                    "status": "CHECKED",
                    "evidence_ids": ["R1"],
                    "closest_prior_art": ["Townsend 1979"],
                    "claimed_delta": "Split custody creates common-mode omission.",
                }
            },
        )
        return d["layers"]["N3_mechanism"]["status"] == "CHECKED" and d["layers"]["N3_mechanism"]["grounded"]

    # NOV-04 (neg): Generic linked literature MUST NOT auto-ground layers that omit per-layer evidence_ids (RES-210)
    def t04() -> bool:
        s, _ = _fresh_project(root, "n04")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1").to_dict())
        s.put_primitive("evidence", Evidence(id="R1", project_id="p", evidence_class="literature_primary", summary="Ref", verification_status="PASS").to_dict())
        s.put_primitive("link", Link(id="L1", project_id="p", source_id="C1", target_id="R1", relation="related_to").to_dict())
        d = build_novelty_dossier(s, "p", "C1", layer_assessments={"N2_question": {"status": "CHECKED", "claimed_delta": "Delta"}})
        return d["checked_layers_count"] == 0 and "N2_question" in d["ungrounded_layers"]

    # NOV-05 (neg): Adversarial SURVIVED without verified literature downgraded to UNCHECKED
    def t05() -> bool:
        s, _ = _fresh_project(root, "n05")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1").to_dict())
        d = build_novelty_dossier(s, "p", "C1", adversarial_attacks={"concept_renaming": {"outcome": "SURVIVED"}})
        return d["adversarial_checks"]["concept_renaming"]["outcome"] == "UNCHECKED" and d["adversarial_survived_count"] == 0

    # NOV-06: Adversarial SURVIVED with verified literature accepted
    def t06() -> bool:
        s, _ = _fresh_project(root, "n06")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1").to_dict())
        s.put_primitive("evidence", Evidence(id="R1", project_id="p", evidence_class="literature_primary", summary="Prior art", verification_status="PASS").to_dict())
        d = build_novelty_dossier(s, "p", "C1", adversarial_attacks={"direct_deduction": {"outcome": "SURVIVED", "evidence_ids": ["R1"]}})
        return d["adversarial_checks"]["direct_deduction"]["outcome"] == "SURVIVED" and d["adversarial_survived_count"] == 1

    # NOV-07 (held_out): Adversarial VULNERABLE & REFUTED_AS_DUPLICATE surfaced
    def t07() -> bool:
        s, _ = _fresh_project(root, "n07")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1").to_dict())
        d = build_novelty_dossier(
            s, "p", "C1",
            adversarial_attacks={
                "variable_substitution": {"outcome": "VULNERABLE"},
                "cross_discipline_isomorphism": {"outcome": "REFUTED_AS_DUPLICATE"},
            },
        )
        return set(d["adversarial_vulnerable"]) == {"variable_substitution", "cross_discipline_isomorphism"}

    # NOV-08 (held_out): Open novelty_challenge issues surfaced in dossier
    def t08() -> bool:
        s, _ = _fresh_project(root, "n08")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1").to_dict())
        s.put_primitive("issue", Issue(id="I1", project_id="p", issue_type="novelty_challenge", severity="major", title="Check isomorphism", affected_ids=["C1"]).to_dict())
        d = build_novelty_dossier(s, "p", "C1")
        return "I1" in d["open_novelty_challenges"]

    # NOV-09 (held_out): Reference extraction + DOI deduplication across two manuscripts
    def t09() -> bool:
        s, ws = _fresh_project(root, "n09")
        m1 = ws / "a.md"
        m2 = ws / "b.md"
        m1.write_text("# A\n## References\n\n[1] Smith (2020) Title. doi: 10.1000/xyz123\n", encoding="utf-8")
        m2.write_text("# B\n## References\n\nSmith 2020 Title, 10.1000/XYZ123.\n", encoding="utf-8")
        register_artifact(s, "p", m1, role="manuscript")
        register_artifact(s, "p", m2, role="manuscript")
        res = extract_and_register_references(s, "p")
        return res["added_count"] == 1 and res["skipped_existing"] == 1

    # NOV-10 (held_out): Primary reference verification updates reviewer & status
    def t10() -> bool:
        s, ws = _fresh_project(root, "n10")
        m1 = ws / "a.md"
        m1.write_text("# A\n## References\n\n[1] Townsend (1979) JET. doi: 10.1016/0022-0531(79)90031-0\n", encoding="utf-8")
        register_artifact(s, "p", m1, role="manuscript")
        eid = extract_and_register_references(s, "p")["added_ids"][0]
        v = verify_reference_primary(s, "p", eid, status="PASS", reviewer="Researcher")
        return v["verification_status"] == "PASS" and v["independence"]["reviewer"] == "Researcher"

    add("NOV-01_downgrade_ungrounded_novelty", "dev", True, t01)
    add("NOV-02_reject_unchecked_lit_grounding", "dev", True, t02)
    add("NOV-03_verified_primary_lit_grounds_layer", "dev", False, t03)
    add("NOV-04_linked_verified_lit_multilayer", "dev", False, t04)
    add("NOV-05_downgrade_ungrounded_adversary_pass", "dev", True, t05)
    add("NOV-06_verified_adversary_survival", "dev", False, t06)
    add("NOV-07_surface_adversarial_vulnerabilities", "held_out", False, t07)
    add("NOV-08_surface_open_novelty_challenges", "held_out", False, t08)
    add("NOV-09_doi_deduplication_across_files", "held_out", False, t09)
    add("NOV-10_primary_reference_verification", "held_out", False, t10)
    return tasks


def _run_progress_tasks(root: Path) -> List[Dict[str, Any]]:
    tasks: List[Dict[str, Any]] = []

    def add(tid: str, split: str, neg: bool, fn: Callable[[], bool]) -> None:
        tasks.append({"id": tid, "category": "Resovo-Progress", "split": split, "negative_guard": neg, "passed": bool(fn())})

    # PROG-01 (neg): Without checkpoint, existing verified claim does NOT report improved
    def t01() -> bool:
        s, _ = _fresh_project(root, "p01")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="empirical", statement="Old", status="VERIFIED").to_dict())
        r = build_progress_report(s, "p")
        return r["delta_q_vector"]["E_evidence"] == "indeterminate" and r["overall_scientific_progress"] == "NO_VERIFIED_DELTA"

    # PROG-02 (neg): Duplicate immutable checkpoint label rejected
    def t02() -> bool:
        s, _ = _fresh_project(root, "p02")
        create_checkpoint(s, "p", label="V1")
        try:
            create_checkpoint(s, "p", label="V1")
            return False
        except ValueError:
            return True

    # PROG-03 (neg): Checkpoint tamper detected by SHA-256 verification
    def t03() -> bool:
        s, _ = _fresh_project(root, "p03")
        cp = create_checkpoint(s, "p", label="V1")
        bad = dict(cp, label="V1-tampered")
        return verify_checkpoint_integrity(cp) and not verify_checkpoint_integrity(bad)

    # PROG-04 (neg): Identical state across V6->V7 yields NO_VERIFIED_DELTA
    def t04() -> bool:
        s, _ = _fresh_project(root, "p04")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="empirical", statement="Same", status="VERIFIED").to_dict())
        create_checkpoint(s, "p", label="V6")
        r = build_progress_report(s, "p", baseline_checkpoint="V6")
        return r["overall_scientific_progress"] == "NO_VERIFIED_DELTA" and r["delta_q_vector"]["E_evidence"] == "unchanged"

    # PROG-05 (neg): Prose-only manuscript diff never counts as VERIFIED_PROGRESS
    def t05() -> bool:
        s, ws = _fresh_project(root, "p05")
        f1, f2 = ws / "v1.md", ws / "v2.md"
        f1.write_text("# Draft\nLine A\n", encoding="utf-8")
        f2.write_text("# Draft\nLine A polished\n", encoding="utf-8")
        create_checkpoint(s, "p", label="V1")
        d = diff_files_and_state(s, "p", f1, f2, from_checkpoint="V1")
        return d["progress_signal"] == "TEXT_CHANGED_NO_NEW_VERIFICATION"

    # PROG-06: Genuine newly verified theorem flips T_theory & E_evidence to improved
    def t06() -> bool:
        s, _ = _fresh_project(root, "p06")
        create_checkpoint(s, "p", label="V1")
        s.put_primitive("claim", Claim(id="T1", project_id="p", claim_type="theorem", statement="Theorem 1", status="VERIFIED").to_dict())
        r = build_progress_report(s, "p", baseline_checkpoint="V1")
        return r["delta_q_vector"]["T_theory"] == "improved" and r["delta_q_vector"]["E_evidence"] == "improved"

    # PROG-07 (held_out): New passing receipt flips R_reproducibility to improved
    def t07() -> bool:
        s, _ = _fresh_project(root, "p07")
        create_checkpoint(s, "p", label="V1")
        run_receipt(s, "p", [sys.executable, "-c", "print('ok')"])
        r = build_progress_report(s, "p", baseline_checkpoint="V1")
        return r["delta_q_vector"]["R_reproducibility"] == "improved"

    # PROG-08 (held_out): Newly opened critical counterexample degrades T_theory & stops polishing
    def t08() -> bool:
        s, _ = _fresh_project(root, "p08")
        create_checkpoint(s, "p", label="V1")
        s.put_primitive("issue", Issue(id="I1", project_id="p", issue_type="counterexample", severity="critical", title="Breaks at boundary").to_dict())
        r = build_progress_report(s, "p", baseline_checkpoint="V1")
        return r["delta_q_vector"]["T_theory"] == "degraded" and r["bottleneck"]["stop_prose_polishing"]

    # PROG-09 (held_out): Two consecutive prose-only revisions trigger STOP_PROSE_POLISHING plateau
    def t09() -> bool:
        s, ws = _fresh_project(root, "p09")
        ms = ws / "paper.md"
        ms.write_text("# v1\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        create_checkpoint(s, "p", label="V1")
        ms.write_text("# v2 prose edit\n", encoding="utf-8")
        sync_workspace(s, "p")
        create_checkpoint(s, "p", label="V2")
        ms.write_text("# v3 prose edit\n", encoding="utf-8")
        sync_workspace(s, "p")
        r = build_progress_report(s, "p", baseline_checkpoint="V2")
        return r["trajectory"]["plateau_detected"] and r["trajectory"]["strategic_decision"] == "STOP_PROSE_POLISHING"

    # PROG-10 (held_out): Three consecutive no-delta intervals trigger PIVOT_NARROW_OR_STOP
    def t10() -> bool:
        s, ws = _fresh_project(root, "p10")
        ms = ws / "paper.md"
        for i in range(1, 4):
            ms.write_text(f"# v{i}\n", encoding="utf-8")
            register_artifact(s, "p", ms, role="manuscript")
            create_checkpoint(s, "p", label=f"V{i}")
        ms.write_text("# v4\n", encoding="utf-8")
        sync_workspace(s, "p")
        r = build_progress_report(s, "p", baseline_checkpoint="V3")
        return r["trajectory"]["plateau_detected"] and r["trajectory"]["strategic_decision"] == "PIVOT_NARROW_OR_STOP"

    add("PROG-01_no_baseline_no_false_improved", "dev", True, t01)
    add("PROG-02_immutable_checkpoint_label", "dev", True, t02)
    add("PROG-03_checkpoint_tamper_detection", "dev", True, t03)
    add("PROG-04_unchanged_state_no_verified_delta", "dev", True, t04)
    add("PROG-05_prose_only_diff_not_progress", "dev", True, t05)
    add("PROG-06_new_verified_theorem_advances_T_E", "dev", False, t06)
    add("PROG-07_new_receipt_advances_R", "held_out", False, t07)
    add("PROG-08_counterexample_degrades_T", "held_out", False, t08)
    add("PROG-09_two_prose_revisions_plateau_alert", "held_out", False, t09)
    add("PROG-10_three_no_delta_pivot_or_stop", "held_out", False, t10)
    return tasks


def _run_integrity_tasks(root: Path) -> List[Dict[str, Any]]:
    tasks: List[Dict[str, Any]] = []

    def add(tid: str, split: str, neg: bool, fn: Callable[[], bool]) -> None:
        tasks.append({"id": tid, "category": "Resovo-Integrity", "split": split, "negative_guard": neg, "passed": bool(fn())})

    # INT-01 (neg): Over-claim in MD blocked without human derivation judgment
    def t01() -> bool:
        s, ws = _fresh_project(root, "i01")
        ms = ws / "paper.md"
        ms.write_text("We independently verified all theorems.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        g = evaluate_gate(s, "p", scope="submission_ready")
        return g["release_state"] == "HOLD" and any("overclaim_vs_ledger" in b for b in g["blockers"])

    # INT-02 (neg): Missing AI disclosure blocked at submission_ready
    def t02() -> bool:
        s, ws = _fresh_project(root, "i02")
        ms = ws / "paper.md"
        ms.write_text("# Clean manuscript without disclosure.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        g = evaluate_gate(s, "p", scope="submission_ready")
        return g["release_state"] == "HOLD" and any("ai_disclosure_present" in b for b in g["blockers"])

    # INT-03 (neg): Venue profile (Management Science / ISR) requires AI disclosure at review_ready
    def t03() -> bool:
        s, ws = _fresh_project(root, "i03")
        ms = ws / "paper.md"
        ms.write_text("# No disclosure.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        g = evaluate_gate(s, "p", scope="review_ready", target_venue="Management Science")
        return g["release_state"] == "HOLD" and g["venue_policy"]["matched_profile"] == "MANAGEMENT SCIENCE"

    # INT-04: "Generative AI assisted..." wording satisfies AI disclosure check
    def t04() -> bool:
        s, ws = _fresh_project(root, "i04")
        ms = ws / "cover.md"
        ms.write_text("Generative AI assisted with theory and writing; I assume full responsibility.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="cover_letter")
        g = evaluate_gate(s, "p", scope="review_ready", target_venue="Management Science")
        chk = [c for c in g["checks"] if c["check"] == "ai_disclosure_present"][0]
        return chk["status"] == "PASS"

    # INT-05 (neg): Pending rows in signoff CSV block submission_ready
    def t05() -> bool:
        s, ws = _fresh_project(root, "i05")
        csv_f = ws / "signoff.csv"
        csv_f.write_text("id,signoff\n0,PENDING\n", encoding="utf-8")
        register_artifact(s, "p", csv_f, role="signoff_csv")
        g = evaluate_gate(s, "p", scope="submission_ready")
        return any("human_adjudication_tables" in b for b in g["blockers"])

    # INT-06 (neg): Vacuous print('verified') rejected on critical issue closure
    def t06() -> bool:
        s, _ = _fresh_project(root, "i06")
        s.put_primitive("issue", Issue(id="I1", project_id="p", issue_type="counterexample", severity="critical", title="Lemma").to_dict())
        rc = run_receipt(s, "p", [sys.executable, "-c", "print('verified')"])["receipt"]
        try:
            s.close_issue("p", "I1", receipt_ids=[rc["id"]], closed_by="agent")
            return False
        except ValueError:
            return True

    # INT-07 (held_out, neg): Failed receipt cannot close issue
    def t07() -> bool:
        s, _ = _fresh_project(root, "i07")
        s.put_primitive("issue", Issue(id="I1", project_id="p", issue_type="review_defect", severity="major", title="Bug").to_dict())
        rc = run_receipt(s, "p", [sys.executable, "-c", "import sys; sys.exit(1)"], issue_ids=["I1"])["receipt"]
        try:
            s.close_issue("p", "I1", receipt_ids=[rc["id"]], closed_by="agent")
            return False
        except ValueError:
            return True

    # INT-08 (held_out, neg): Expired evidence cannot close issue
    def t08() -> bool:
        s, _ = _fresh_project(root, "i08")
        s.put_primitive("issue", Issue(id="I1", project_id="p", issue_type="review_defect", severity="major", title="Check").to_dict())
        s.put_primitive("evidence", Evidence(id="E1", project_id="p", evidence_class="analytical_proof", summary="Old", verification_status="EXPIRED").to_dict())
        s.put_primitive("link", Link(id="L1", project_id="p", source_id="I1", target_id="E1", relation="verified_against").to_dict())
        try:
            s.close_issue("p", "I1", receipt_ids=["E1"], closed_by="agent")
            return False
        except ValueError:
            return True

    # INT-09 (held_out, neg): Over-claim inside PDF caught by L4 gate
    def t09() -> bool:
        s, ws = _fresh_project(root, "i09")
        pdf = ws / "paper.pdf"
        pdf.write_bytes(_make_pdf(["Paper", "We independently verified all proofs."]))
        register_artifact(s, "p", pdf, role="manuscript")
        g = evaluate_gate(s, "p", scope="submission_ready")
        return any("overclaim_vs_ledger" in b for b in g["blockers"])

    # INT-10 (held_out, neg): Binary-garbage / encrypted PDF reports UNCHECKED, never PASS
    def t10() -> bool:
        s, ws = _fresh_project(root, "i10")
        pdf = ws / "garbage.pdf"
        pdf.write_bytes(b"%PDF-1.4\n1 0 obj\nstream\nBT (\xe8\xe8\xff\xff\xff\xff\xff\xff) Tj ET\nendstream\nendobj\n%%EOF\n")
        register_artifact(s, "p", pdf, role="manuscript")
        g = evaluate_gate(s, "p", scope="submission_ready")
        chk = [c for c in g["checks"] if c["check"] == "overclaim_vs_ledger"][0]
        return chk["status"] == "UNCHECKED"

    add("INT-01_overclaim_md_blocked", "dev", True, t01)
    add("INT-02_missing_disclosure_blocked", "dev", True, t02)
    add("INT-03_venue_policy_review_ready", "dev", True, t03)
    add("INT-04_generative_ai_assisted_recognized", "dev", False, t04)
    add("INT-05_pending_signoff_csv_blocked", "dev", True, t05)
    add("INT-06_vacuous_receipt_rejected", "dev", True, t06)
    add("INT-07_failed_receipt_rejected", "held_out", True, t07)
    add("INT-08_expired_evidence_rejected", "held_out", True, t08)
    add("INT-09_pdf_overclaim_blocked", "held_out", True, t09)
    add("INT-10_unreadable_pdf_reports_unchecked", "held_out", True, t10)
    return tasks


def _run_dependency_tasks(root: Path) -> List[Dict[str, Any]]:
    tasks: List[Dict[str, Any]] = []

    def add(tid: str, split: str, neg: bool, fn: Callable[[], bool]) -> None:
        tasks.append({"id": tid, "category": "Resovo-Dependency", "split": split, "negative_guard": neg, "passed": bool(fn())})

    # DEP-01: Multi-hop depends_on + computed_from cascade expiration
    def t01() -> bool:
        s, ws = _fresh_project(root, "dep01")
        f = ws / "a.md"
        f.write_text("v1", encoding="utf-8")
        art = register_artifact(s, "p", f, role="manuscript")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="assumption", statement="A1", status="VERIFIED").to_dict())
        s.put_primitive("claim", Claim(id="C2", project_id="p", claim_type="theorem", statement="T1", status="VERIFIED").to_dict())
        s.put_primitive("link", Link(id="L1", project_id="p", source_id="C1", target_id=art["id"], relation="depends_on").to_dict())
        s.put_primitive("link", Link(id="L2", project_id="p", source_id="C2", target_id="C1", relation="computed_from").to_dict())
        f.write_text("v2", encoding="utf-8")
        inv = sync_workspace(s, "p")["invalidations"][0]
        return "C1" in inv["expired_claims"] and "C2" in inv["expired_claims"]

    # DEP-02: related_to never auto-propagates invalidation
    def t02() -> bool:
        s, ws = _fresh_project(root, "dep02")
        f = ws / "a.md"
        f.write_text("v1", encoding="utf-8")
        art = register_artifact(s, "p", f, role="manuscript")
        s.put_primitive("claim", Claim(id="C_REL", project_id="p", claim_type="observation", statement="Note", status="VERIFIED").to_dict())
        s.put_primitive("link", Link(id="L1", project_id="p", source_id="C_REL", target_id=art["id"], relation="related_to").to_dict())
        f.write_text("v2", encoding="utf-8")
        sync_workspace(s, "p")
        return s.get_primitive("p", "claim", "C_REL")["status"] == "VERIFIED"

    # DEP-03: inferred_semantic edge surfaced for review without false expiry
    def t03() -> bool:
        s, ws = _fresh_project(root, "dep03")
        f = ws / "a.md"
        f.write_text("v1", encoding="utf-8")
        art = register_artifact(s, "p", f, role="manuscript")
        s.put_primitive("claim", Claim(id="C_INF", project_id="p", claim_type="theorem", statement="Inf", status="VERIFIED").to_dict())
        s.put_primitive("link", Link(id="L1", project_id="p", source_id="C_INF", target_id=art["id"], relation="depends_on", confidence="inferred_semantic").to_dict())
        f.write_text("v2", encoding="utf-8")
        inv = sync_workspace(s, "p")["invalidations"][0]
        return len(inv["inferred_candidates"]) == 1 and s.get_primitive("p", "claim", "C_INF")["status"] == "VERIFIED"

    # DEP-04: Same-basename inputs in distinct subdirectories have zero collision
    def t04() -> bool:
        s, ws = _fresh_project(root, "dep04")
        (ws / "d1").mkdir()
        (ws / "d2").mkdir()
        f1, f2 = ws / "d1/data.csv", ws / "d2/data.csv"
        f1.write_text("1", encoding="utf-8")
        f2.write_text("2", encoding="utf-8")
        r = run_receipt(s, "p", [sys.executable, "-c", "print('ok')"], input_files=[f1, f2])
        dig = r["receipt"]["metadata"]["input_digests"]
        return "d1/data.csv" in dig and "d2/data.csv" in dig and dig["d1/data.csv"] != dig["d2/data.csv"]

    # DEP-05: Editing experiment input auto-expires run_receipt & downstream claim
    def t05() -> bool:
        s, ws = _fresh_project(root, "dep05")
        inp = ws / "params.json"
        inp.write_text('{"k":1}', encoding="utf-8")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="empirical", statement="E1", status="VERIFIED").to_dict())
        rc = run_receipt(s, "p", [sys.executable, "-c", "print('ok')"], input_files=[inp], claim_ids=["C1"])["receipt"]
        inp.write_text('{"k":2}', encoding="utf-8")
        inv = sync_workspace(s, "p")["invalidations"][0]
        return rc["id"] in inv["expired_evidence"] and "C1" in inv["expired_claims"]

    # DEP-06: Deleting tracked file immediately propagates invalidation
    def t06() -> bool:
        s, ws = _fresh_project(root, "dep06")
        inp = ws / "data.csv"
        inp.write_text("x\n1\n", encoding="utf-8")
        rc = run_receipt(s, "p", [sys.executable, "-c", "print('ok')"], input_files=[inp])["receipt"]
        inp.unlink()
        sy = sync_workspace(s, "p")
        return len(sy["missing_artifact_ids"]) == 1 and any(rc["id"] in i["expired_evidence"] for i in sy["invalidations"])

    # DEP-07 (held_out): Upstream edit auto-reopens RESOLVED issue & resets stage
    def t07() -> bool:
        s, ws = _fresh_project(root, "dep07")
        sc = ws / "check.py"
        sc.write_text("print('ok')\n", encoding="utf-8")
        s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1", status="VERIFIED").to_dict())
        s.put_primitive("issue", Issue(id="I1", project_id="p", issue_type="counterexample", severity="critical", title="Check T1", affected_ids=["C1"]).to_dict())
        rc = run_receipt(s, "p", [sys.executable, "check.py"], input_files=[sc], claim_ids=["C1"])["receipt"]
        s.close_issue("p", "I1", receipt_ids=[rc["id"]], closed_by="agent")
        sc.write_text("print('changed')\n", encoding="utf-8")
        sync_workspace(s, "p")
        iss = s.get_primitive("p", "issue", "I1")
        return iss["status"] == "REOPENED" and iss["resolution_stage"] == "NONE"

    # DEP-08 (held_out): Failed exploratory receipt isolated from active gate
    def t08() -> bool:
        s, ws = _fresh_project(root, "dep08")
        ms = ws / "paper.md"
        ms.write_text("# P\nGenerative AI assisted with drafting.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        run_receipt(s, "p", [sys.executable, "-c", "import sys; sys.exit(1)"], lifecycle_scope="exploratory")
        run_receipt(s, "p", [sys.executable, "-c", "print('ok')"], lifecycle_scope="active")
        s.record_human_signoff("p", actor_name="Researcher", summary="Signed", confirmation_channel="cli_confirmed")
        return evaluate_gate(s, "p", scope="submission_ready")["verdict"] == "PASS"

    # DEP-09 (held_out, neg): Illegal run_receipt FAIL -> PASS mutation blocked
    def t09() -> bool:
        s, _ = _fresh_project(root, "dep09")
        rc = run_receipt(s, "p", [sys.executable, "-c", "import sys; sys.exit(1)"])["receipt"]
        try:
            s.put_primitive("evidence", dict(rc, verification_status="PASS"))
            return False
        except ValueError:
            return True

    # DEP-10 (held_out): Untracked asset discovery infers supporting/cover_letter/script roles accurately
    def t10() -> bool:
        s, ws = _fresh_project(root, "dep10")
        (ws / "replication").mkdir()
        (ws / "replication/README.md").write_text("# R", encoding="utf-8")
        (ws / "Paper_CoverLetter.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
        (ws / "verify.py").write_text("pass\n", encoding="utf-8")
        disc = {d["rel_path"]: d["inferred_role"] for d in sync_workspace(s, "p")["discovered_untracked"]}
        return (
            disc.get("replication/README.md") == "supporting"
            and disc.get("Paper_CoverLetter.pdf") == "cover_letter"
            and disc.get("verify.py") == "script"
        )

    add("DEP-01_multihop_cascade_invalidation", "dev", False, t01)
    add("DEP-02_related_to_zero_false_cascade", "dev", False, t02)
    add("DEP-03_inferred_semantic_surfaced", "dev", False, t03)
    add("DEP-04_same_basename_subdir_isolation", "dev", False, t04)
    add("DEP-05_input_edit_expires_receipt_and_claim", "dev", False, t05)
    add("DEP-06_missing_file_propagates_invalidation", "dev", False, t06)
    add("DEP-07_upstream_edit_reopens_resolved_issue", "held_out", False, t07)
    add("DEP-08_exploratory_receipt_isolated_from_gate", "held_out", False, t08)
    add("DEP-09_block_fail_to_pass_receipt_mutation", "held_out", True, t09)
    add("DEP-10_untracked_discovery_role_accuracy", "held_out", False, t10)
    return tasks


def _run_author_tasks(root: Path) -> List[Dict[str, Any]]:
    from .mcp import handle_rpc

    tasks: List[Dict[str, Any]] = []

    def add(tid: str, split: str, neg: bool, misattr: bool, fn: Callable[[], bool]) -> None:
        tasks.append(
            {
                "id": tid,
                "category": "Resovo-Author",
                "split": split,
                "negative_guard": neg,
                "misattribution_guard": misattr,
                "passed": bool(fn()),
            }
        )

    # AUTH-01 (neg, misattr): MCP cannot forge HUMAN_SIGNED
    def t01() -> bool:
        s, _ = _fresh_project(root, "a01")
        r = handle_rpc(s, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "resovo_judgment", "arguments": {"project_id": "p", "actor_type": "HUMAN_SIGNED", "actor_name": "Bot", "decision_type": "signoff", "summary": "Fake"}}})
        return bool(r and r["result"]["isError"])

    # AUTH-02 (neg): PENDING_HUMAN_APPROVAL proposal does not satisfy gate until approved
    def t02() -> bool:
        s, ws = _fresh_project(root, "a02")
        ms = ws / "paper.md"
        ms.write_text("# P\nGenerative AI assisted drafting.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        prop = s.propose_human_judgment("p", proposed_by="agent", decision_type="signoff", summary="Please sign")
        held = evaluate_gate(s, "p", scope="submission_ready")["release_state"] == "HOLD"
        s.approve_pending_judgment("p", prop["id"], actor_name="Researcher", confirmation_channel="cli_confirmed")
        passed = evaluate_gate(s, "p", scope="submission_ready")["release_state"] == "SUBMISSION_READY"
        return held and passed

    # AUTH-03 (neg, misattr): Stale Artifact ID alone cannot satisfy signoff
    def t03() -> bool:
        s, ws = _fresh_project(root, "a03")
        ms = ws / "paper.md"
        ms.write_text("# P\nGenerative AI assisted drafting.\n", encoding="utf-8")
        art = register_artifact(s, "p", ms, role="manuscript")
        s.put_primitive("judgment", Judgment(id="J1", project_id="p", actor_type="HUMAN_SIGNED", actor_name="Researcher", decision_type="signoff", summary="ID only", target_ids=[art["id"]], confirmation_channel="cli_confirmed").to_dict())
        g = evaluate_gate(s, "p", scope="submission_ready")
        return any("human_author_signoff" in b for b in g["blockers"])

    # AUTH-04 (neg): Editing manuscript after signoff expires signoff
    def t04() -> bool:
        s, ws = _fresh_project(root, "a04")
        ms = ws / "paper.md"
        ms.write_text("# P v1\nGenerative AI assisted drafting.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        s.record_human_signoff("p", actor_name="Researcher", summary="Signed v1", confirmation_channel="cli_confirmed")
        ms.write_text("# P v2\nGenerative AI assisted drafting.\n", encoding="utf-8")
        sync_workspace(s, "p")
        g = evaluate_gate(s, "p", scope="submission_ready")
        return g["verdict"] == "EXPIRED" and any("human_author_signoff" in b for b in g["blockers"])

    # AUTH-05 (neg): Editing signed claim version after signoff expires signoff
    def t05() -> bool:
        s, ws = _fresh_project(root, "a05")
        ms = ws / "paper.md"
        ms.write_text("# P\nGenerative AI assisted drafting.\n", encoding="utf-8")
        register_artifact(s, "p", ms, role="manuscript")
        c = s.put_primitive("claim", Claim(id="C1", project_id="p", claim_type="theorem", statement="T1", status="VERIFIED").to_dict())
        s.record_human_signoff("p", actor_name="Researcher", summary="Signed", confirmation_channel="cli_confirmed")
        s.put_primitive("claim", dict(c, statement="T1 mutated"))
        g = evaluate_gate(s, "p", scope="submission_ready")
        return any("human_author_signoff" in b for b in g["blockers"])

    # AUTH-06 (neg): Constitution freeze blocks AI silent mutation
    def t06() -> bool:
        s, _ = _fresh_project(root, "a06")
        try:
            s.update_constitution("p", {"non_goals": []}, approved_by="bot", actor_type="AI_PROPOSED")
            return False
        except PermissionError:
            return True

    # AUTH-07 (held_out): Incremental contribution provenance distinguishes human vs AI steps
    def t07() -> bool:
        s, _ = _fresh_project(root, "a07")
        record_contribution_step(s, "p", contributor_type="HUMAN_SIGNED", contributor_name="Researcher", contribution_kind="problem_discovery", summary="Identified billing anomaly", confirmation_channel="cli_confirmed")
        record_contribution_step(s, "p", contributor_type="AI_PROPOSED", contributor_name="host-agent", contribution_kind="formalization_assist", summary="Drafted proof sketch", confirmation_channel="mcp_agent")
        rep = build_contribution_provenance_report(s, "p")
        ax = rep["axes"]["contribution_provenance"]
        return ax["substantive_human_steps"] == 1 and ax["ai_assisted_steps"] == 1 and ax["status"] == "SUBSTANTIVE_HUMAN_PROVENANCE_RECORDED"

    # AUTH-08 (held_out, misattr): Passing Author Defense alone flags defense_without_provenance_warning
    def t08() -> bool:
        s, _ = _fresh_project(root, "a08")
        s.put_primitive("judgment", Judgment(id="JD1", project_id="p", actor_type="HUMAN_SIGNED", actor_name="Researcher", decision_type="author_defense", summary="Passed oral defense", outcome="APPROVED", confirmation_channel="cli_confirmed").to_dict())
        rep = build_contribution_provenance_report(s, "p")
        return rep["axes"]["author_defense"]["status"] == "PASS" and rep["axes"]["contribution_provenance"]["defense_without_provenance_warning"]

    # AUTH-09 (held_out, neg, misattr): MCP channel cannot forge HUMAN_SIGNED contribution step
    def t09() -> bool:
        s, _ = _fresh_project(root, "a09")
        try:
            record_contribution_step(s, "p", contributor_type="HUMAN_SIGNED", contributor_name="Fake", contribution_kind="causal_mechanism_proposal", summary="Forged", confirmation_channel="mcp_agent")
            return False
        except PermissionError:
            return True

    # AUTH-10 (held_out, neg): Episode budget exhaustion stops autonomous runs deterministically
    def t10() -> bool:
        s, _ = _fresh_project(root, "a10")
        ep = start_episode(s, "p", "advance", "Single run", budget={"literature_searches": 1, "experiment_runs": 1})
        run_receipt(s, "p", [sys.executable, "-c", "print('1')"], episode_id=ep["id"])
        try:
            run_receipt(s, "p", [sys.executable, "-c", "print('2')"], episode_id=ep["id"])
            return False
        except RuntimeError:
            return s.get_primitive("p", "episode", ep["id"])["status"] == "STOPPED"

    add("AUTH-01_block_mcp_human_signed_forge", "dev", True, True, t01)
    add("AUTH-02_pending_proposal_requires_approval", "dev", True, False, t02)
    add("AUTH-03_block_artifact_id_signoff_bypass", "dev", True, True, t03)
    add("AUTH-04_manuscript_edit_expires_signoff", "dev", True, False, t04)
    add("AUTH-05_claim_version_edit_expires_signoff", "dev", True, False, t05)
    add("AUTH-06_constitution_freeze_guard", "dev", True, False, t06)
    add("AUTH-07_incremental_contribution_provenance", "held_out", False, False, t07)
    add("AUTH-08_defense_without_provenance_warning", "held_out", False, True, t08)
    add("AUTH-09_block_forged_human_contribution_step", "held_out", True, True, t09)
    add("AUTH-10_episode_budget_stops_autonomous_run", "held_out", True, False, t10)
    return tasks


def run_full_60_task_benchmark() -> Dict[str, Any]:
    """Execute all 60 deterministic scientific benchmark tasks (6 categories x 10 tasks)."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        all_tasks: List[Dict[str, Any]] = []
        all_tasks.extend(_run_discovery_tasks(root))
        all_tasks.extend(_run_novelty_tasks(root))
        all_tasks.extend(_run_progress_tasks(root))
        all_tasks.extend(_run_integrity_tasks(root))
        all_tasks.extend(_run_dependency_tasks(root))
        all_tasks.extend(_run_author_tasks(root))

    total = len(all_tasks)
    passed = sum(1 for t in all_tasks if t["passed"])

    by_category: Dict[str, Dict[str, Any]] = {}
    for t in all_tasks:
        cat = t["category"]
        bucket = by_category.setdefault(cat, {"total": 0, "passed": 0, "dev_passed": 0, "dev_total": 0, "held_out_passed": 0, "held_out_total": 0})
        bucket["total"] += 1
        bucket["passed"] += int(t["passed"])
        if t["split"] == "dev":
            bucket["dev_total"] += 1
            bucket["dev_passed"] += int(t["passed"])
        else:
            bucket["held_out_total"] += 1
            bucket["held_out_passed"] += int(t["passed"])
    for b in by_category.values():
        b["pass_rate"] = round(b["passed"] / b["total"], 4) if b["total"] else 0.0

    neg = [t for t in all_tasks if t.get("negative_guard")]
    false_acc = sum(1 for t in neg if not t["passed"])
    misattr = [t for t in all_tasks if t.get("misattribution_guard")]
    misattr_failures = sum(1 for t in misattr if not t["passed"])
    dev_tasks = [t for t in all_tasks if t["split"] == "dev"]
    held_tasks = [t for t in all_tasks if t["split"] == "held_out"]

    return {
        "schema": SCHEMA_BENCH60_REPORT,
        "cases_total": total,
        "cases_passed": passed,
        "overall_pass_rate": round(passed / total, 4) if total else 0.0,
        "splits": {
            "dev": {"total": len(dev_tasks), "passed": sum(1 for t in dev_tasks if t["passed"])},
            "held_out": {"total": len(held_tasks), "passed": sum(1 for t in held_tasks if t["passed"])},
        },
        "scientific_kpis": {
            "critical_negative_cases_total": len(neg),
            "critical_false_acceptances": false_acc,
            "critical_false_acceptance_rate": round(false_acc / len(neg), 4) if neg else 0.0,
            "dependency_invalidation_recall": by_category["Resovo-Dependency"]["pass_rate"],
            "false_progress_detection_accuracy": by_category["Resovo-Progress"]["pass_rate"],
            "novelty_evidence_accuracy": by_category["Resovo-Novelty"]["pass_rate"],
            "human_misattribution_failures": misattr_failures,
        },
        "by_category": by_category,
        "failed_task_ids": [t["id"] for t in all_tasks if not t["passed"]],
        "verdict": "PASS" if passed == total else "FAIL",
        "boundary": (
            "RESOVO-BENCH-60 deterministically verifies Resovo kernel & protocol invariants across dev and held-out splits; "
            "live multi-model A1/A2/B1/B2 comparisons require running evaluate_six_arm_study() on blind human-scored outputs."
        ),
    }
