"""Graded 4-Tier Scientific Release Gate (L1–L4 Verification Boundaries).

Implements V3.0 §6.5 and §15:
- Scopes: ``draft``, ``research_accepted``, ``review_ready``, ``submission_ready``
- Layers:
  - L1 Artifact Integrity (versioned files match disk SHA-256)
  - L2 Execution Integrity (run receipts PASS and not EXPIRED)
  - L3 Scientific Support (critical issues, expired claims, human signoff rows)
  - L4 Release Integrity (over-claiming vs ledger mismatch, AI disclosure
    presence, human author signoff bound to current manuscript SHA-256)
- Uses OVO Family canonical verdict vocabulary via ``resovo.verdicts``.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .schemas import GATE_SCOPES, SCHEMA_GATE_REPORT
from .store import ResearchStore, sha256_file
from .verdicts import aggregate, to_canonical

OVERCLAIM_DERIVATION_PATTERNS = [
    re.compile(r"independently\s+(checked|verified)\s+all\s+(derivations|proofs|theorems)", re.I),
    re.compile(r"all\s+(derivations|proofs|theorems)\s+(were|have\s+been)\s+independently\s+(checked|verified)", re.I),
]

AI_DISCLOSURE_PATTERNS = [
    re.compile(r"AI[-\s]Assistance\s+Disclosure", re.I),
    re.compile(r"Artificial\s+Intelligence\s+(Usage\s+)?Disclosure", re.I),
    re.compile(r"generative\s+AI\s+(tools?|assistance)", re.I),
    re.compile(r"(OpenAI\s+Codex|Google\s+Antigravity|Claude|ChatGPT|LLM).{0,120}(assist|draft|revis|disclos)", re.I | re.S),
]


def _check_signoff_csv_pending(ws: Path, rel_path: str) -> int:
    path = ws / rel_path
    if not path.is_file():
        return -1
    pending = 0
    try:
        with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                val = (row.get("signoff") or row.get("status") or "").strip().upper()
                if val in ("PENDING", "UNVERIFIED", ""):
                    pending += 1
    except Exception:
        return -1
    return pending


def evaluate_gate(
    store: ResearchStore,
    project_id: str,
    *,
    scope: str = "submission_ready",
    target_venue: str = "",
) -> Dict[str, Any]:
    """Evaluate L1–L4 readiness for a project under the requested delivery scope."""
    if scope not in GATE_SCOPES:
        raise ValueError(f"Unsupported gate scope '{scope}'. Choose from {GATE_SCOPES}.")

    meta = store.get_project(project_id)
    ws = Path(meta["workspace_root"]).resolve()
    constitution = store.get_constitution(project_id)
    artifacts = store.list_primitives(project_id, "artifact")
    claims = store.list_primitives(project_id, "claim")
    evidence = store.list_primitives(project_id, "evidence")
    issues = store.list_primitives(project_id, "issue")
    judgments = store.list_primitives(project_id, "judgment")

    checks: List[Dict[str, Any]] = []
    blockers: List[str] = []
    gaps: List[str] = []

    def add_check(layer: str, name: str, status: str, detail: str, blocking: bool = False) -> None:
        checks.append(
            {
                "layer": layer,
                "check": name,
                "status": status,
                "canonical": to_canonical(status),
                "detail": detail,
                "blocking": blocking,
            }
        )
        if blocking and status in ("FAIL", "EXPIRED", "UNCHECKED", "INDETERMINATE"):
            blockers.append(f"[{layer}:{name}] {detail}")
        elif status in ("UNCHECKED", "INDETERMINATE", "EXPIRED"):
            gaps.append(f"[{layer}:{name}] {detail}")

    # --- L1: Artifact Integrity ---
    drifted: List[str] = []
    missing_files: List[str] = []
    manuscript_arts: List[Dict[str, Any]] = []
    signoff_csv_arts: List[Dict[str, Any]] = []

    for art in artifacts:
        if art.get("role") == "manuscript":
            manuscript_arts.append(art)
        if art.get("role") == "signoff_csv":
            signoff_csv_arts.append(art)
        if art.get("source_kind") != "workspace_file":
            continue
        fp = ws / art["rel_path"]
        if not fp.is_file():
            missing_files.append(art["rel_path"])
        else:
            digest, _ = sha256_file(fp)
            if digest != art["sha256"]:
                drifted.append(art["rel_path"])

    if missing_files or drifted:
        add_check(
            "L1",
            "artifact_hash_match",
            "EXPIRED" if drifted and not missing_files else "FAIL",
            f"drifted={drifted}, missing={missing_files}; run `resovo sync` first.",
            blocking=(scope != "draft"),
        )
    elif not artifacts:
        add_check(
            "L1",
            "artifact_hash_match",
            "UNCHECKED",
            "No artifacts registered yet.",
            blocking=(scope in ("review_ready", "submission_ready")),
        )
    else:
        add_check(
            "L1",
            "artifact_hash_match",
            "PASS",
            f"All {len(artifacts)} registered artifacts match on-disk SHA-256.",
        )

    # --- L2: Execution Integrity ---
    receipts = [e for e in evidence if e.get("evidence_class") == "run_receipt"]
    failed_rcpts = [r["id"] for r in receipts if r.get("verification_status") == "FAIL"]
    expired_rcpts = [r["id"] for r in receipts if r.get("verification_status") == "EXPIRED"]

    if failed_rcpts:
        add_check(
            "L2",
            "execution_receipts",
            "FAIL",
            f"Failed run receipts: {failed_rcpts}",
            blocking=(scope != "draft"),
        )
    elif expired_rcpts:
        add_check(
            "L2",
            "execution_receipts",
            "EXPIRED",
            f"Expired run receipts require replay: {expired_rcpts}",
            blocking=(scope in ("research_accepted", "review_ready", "submission_ready")),
        )
    elif not receipts:
        add_check(
            "L2",
            "execution_receipts",
            "UNCHECKED",
            "No L2 execution receipts recorded.",
            blocking=False,
        )
    else:
        add_check(
            "L2",
            "execution_receipts",
            "PASS",
            f"{len(receipts)} execution receipt(s) PASS and current.",
        )

    # --- L3: Scientific Support ---
    open_critical = [
        i["id"]
        for i in issues
        if i.get("status") in ("OPEN", "REOPENED") and i.get("severity") == "critical"
    ]
    open_major = [
        i["id"]
        for i in issues
        if i.get("status") in ("OPEN", "REOPENED") and i.get("severity") == "major"
    ]
    expired_claims = [c["id"] for c in claims if c.get("status") == "EXPIRED"]
    refuted_claims = [c["id"] for c in claims if c.get("status") == "REFUTED"]

    if open_critical or refuted_claims:
        add_check(
            "L3",
            "critical_issues_and_refutations",
            "FAIL",
            f"open_critical={open_critical}, refuted_claims={refuted_claims}",
            blocking=(scope != "draft"),
        )
    elif open_major or expired_claims:
        add_check(
            "L3",
            "critical_issues_and_refutations",
            "EXPIRED" if expired_claims else "UNCHECKED",
            f"open_major={open_major}, expired_claims={expired_claims}",
            blocking=(scope in ("review_ready", "submission_ready")),
        )
    else:
        add_check(
            "L3",
            "critical_issues_and_refutations",
            "PASS",
            f"0 critical/major open issues; {len(claims)} claims tracked (honest UNKNOWN allowed).",
        )

    # Check human signoff CSVs (e.g., manual adjudication tables)
    pending_csv_details: List[str] = []
    for sa in signoff_csv_arts:
        cnt = _check_signoff_csv_pending(ws, sa["rel_path"])
        if cnt > 0:
            pending_csv_details.append(f"{sa['rel_path']}: {cnt} PENDING rows")
        elif cnt < 0:
            pending_csv_details.append(f"{sa['rel_path']}: unreadable")
    if pending_csv_details:
        add_check(
            "L3",
            "human_adjudication_tables",
            "UNCHECKED",
            "; ".join(pending_csv_details),
            blocking=(scope == "submission_ready"),
        )
    elif signoff_csv_arts:
        add_check(
            "L3",
            "human_adjudication_tables",
            "PASS",
            f"All {len(signoff_csv_arts)} adjudication CSV(s) fully signed.",
        )

    # --- L4: Release Integrity (Over-claiming, AI Disclosure, Author Signoff) ---
    human_deriv_judgments = [
        j
        for j in judgments
        if j.get("actor_type") in ("HUMAN_SIGNED", "EXTERNAL_REVIEWED")
        and j.get("decision_type") in ("claim_verification", "author_defense")
    ]
    overclaim_hits: List[str] = []
    has_ai_disclosure = False

    # Scan manuscript & disclosure/cover-letter artifacts
    text_scan_arts = [
        a
        for a in artifacts
        if a.get("role") in ("manuscript", "disclosure", "title_page", "cover_letter")
        and a.get("rel_path", "").endswith((".md", ".tex", ".txt"))
    ]
    for art in text_scan_arts:
        fp = ws / art["rel_path"]
        if not fp.is_file():
            continue
        text = fp.read_text(encoding="utf-8", errors="replace")
        for pat in OVERCLAIM_DERIVATION_PATTERNS:
            m = pat.search(text)
            if m and not human_deriv_judgments:
                overclaim_hits.append(f"{art['rel_path']}: '{m.group(0)}'")
        for pat in AI_DISCLOSURE_PATTERNS:
            if pat.search(text):
                has_ai_disclosure = True

    if overclaim_hits:
        add_check(
            "L4",
            "overclaim_vs_ledger",
            "FAIL",
            "Manuscript claims independent derivation verification without HUMAN_SIGNED/EXTERNAL_REVIEWED judgment: "
            + "; ".join(overclaim_hits),
            blocking=(scope in ("review_ready", "submission_ready")),
        )
    else:
        add_check(
            "L4",
            "overclaim_vs_ledger",
            "PASS",
            "No unsupported independent-verification over-claims detected in scanned texts.",
        )

    ai_used = any(c.get("origin_actor") == "AI_PROPOSED" for c in claims) or any(
        j.get("actor_type") == "AI_PROPOSED" for j in judgments
    ) or bool(text_scan_arts)
    if scope == "submission_ready" and ai_used and not has_ai_disclosure:
        add_check(
            "L4",
            "ai_disclosure_present",
            "FAIL",
            "No AI usage disclosure detected in manuscript/title_page/cover_letter artifacts.",
            blocking=True,
        )
    elif has_ai_disclosure:
        add_check(
            "L4",
            "ai_disclosure_present",
            "PASS",
            "AI usage disclosure text detected in manuscript/submission artifacts.",
        )
    else:
        add_check(
            "L4",
            "ai_disclosure_present",
            "UNCHECKED",
            "AI disclosure not yet checked/required at current scope.",
            blocking=False,
        )

    # Author final signoff bound to current manuscript SHA-256
    signoff_judgments = [
        j
        for j in judgments
        if j.get("actor_type") == "HUMAN_SIGNED" and j.get("decision_type") == "signoff"
    ]
    current_ms_hashes = {a["sha256"] for a in manuscript_arts}
    signed_hashes = set()
    for sj in signoff_judgments:
        for tid in sj.get("target_ids", []):
            signed_hashes.add(tid)
    signoff_valid = bool(signoff_judgments) and (
        not current_ms_hashes or bool(current_ms_hashes & signed_hashes) or any(
            a["id"] in signed_hashes for a in manuscript_arts
        )
    )
    if scope == "submission_ready" and not signoff_valid:
        add_check(
            "L4",
            "human_author_signoff",
            "UNCHECKED",
            "No HUMAN_SIGNED final author signoff matching current manuscript version.",
            blocking=True,
        )
    elif signoff_valid:
        add_check(
            "L4",
            "human_author_signoff",
            "PASS",
            f"Author signoff present ({signoff_judgments[-1].get('actor_name')}).",
        )
    else:
        add_check(
            "L4",
            "human_author_signoff",
            "UNCHECKED",
            "Author signoff deferred until submission_ready scope.",
            blocking=False,
        )

    # Aggregate verdict using OVO Family canonical rules
    n_err = sum(1 for c in checks if c["status"] == "FAIL")
    n_exp = sum(1 for c in checks if c["status"] == "EXPIRED")
    n_unc = sum(1 for c in checks if c["status"] in ("UNCHECKED", "INDETERMINATE"))

    if blockers:
        if n_err > 0:
            verdict = "FAIL"
        elif n_exp > 0:
            verdict = "EXPIRED"
        else:
            verdict = "BLOCKED"
        release_state = "HOLD"
    else:
        raw = aggregate(errors=n_err, unchecked=n_unc, warnings=len(gaps))
        verdict = to_canonical(raw) if raw != "PASS_WITH_GAP" else "PASS_WITH_GAP"
        if n_exp > 0 and verdict == "PASS":
            verdict = "EXPIRED"
        release_state = scope.upper()

    report = {
        "schema": SCHEMA_GATE_REPORT,
        "at": utc_now_iso(),
        "project_id": project_id,
        "scope": scope,
        "target_venue": target_venue or constitution.get("target_venue", ""),
        "release_state": release_state,
        "verdict": verdict,
        "blocker_count": len(blockers),
        "blockers": blockers,
        "gaps": gaps,
        "checks": checks,
        "boundary": "L1/L2 are automated within declared capture boundary; L3/L4 require independent scientific & human accountability.",
    }
    log_capability(
        store.home,
        "resovo_gate",
        "ok",
        detail=f"{project_id}:{scope} -> {release_state} ({verdict})",
    )
    return report
