"""Graded 4-Tier Scientific Release Gate (L1–L4 Verification Boundaries).

Implements V3.0 §6.5, §15 and V1.1 RES-106 / RES-108 / RES-112 / RES-114:
- Scopes: ``draft``, ``research_accepted``, ``review_ready``, ``submission_ready``
- Dependency-closure evaluation: isolates active manuscript claims & supporting
  closure from exploratory runs, superseded receipts, and rejected hypotheses
  (e.g., stopped opportunities).
- Strict human signoff binding: requires current manuscript SHA-256 AND matching
  claim versions (never allows stale Artifact ID bypass or MCP-forged signoff).
- Supports Markdown, LaTeX, Text, and PDF research assets for L4 text checks.
- Applies target-venue policy adjustments (e.g., ISR, IEEE Software, JEMS, ACM).
- Uses OVO Family canonical verdict vocabulary via ``resovo.verdicts``.
"""
from __future__ import annotations

import csv
import re
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .capability_log import log_capability, utc_now_iso
from .pdf_text import SUPPORTED_DOCUMENT_EXTENSIONS, extract_text_from_file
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
    re.compile(r"generative\s+AI\s+(tools?|assistance|assisted|was\s+used|were\s+used|models?)", re.I),
    re.compile(r"\b(AI|LLMs?|large\s+language\s+models?)\s+(assisted|was\s+used|were\s+used)\s+(with|in|for)", re.I),
    re.compile(r"(OpenAI\s+Codex|Google\s+Antigravity|Claude|ChatGPT|LLM).{0,120}(assist|draft|revis|disclos)", re.I | re.S),
]

# Lightweight venue-specific release rules (explicitly inspectable & overridable)
VENUE_POLICIES: Dict[str, Dict[str, Any]] = {
    "ISR": {
        "ai_disclosure_min_scope": "review_ready",
        "require_execution_receipt_at_submission": False,
        "require_human_adjudication_complete": True,
        "notes": "Information Systems Research: AI usage disclosure required by review_ready; transparent replication & boundary disclosure expected.",
    },
    "IEEE SOFTWARE": {
        "ai_disclosure_min_scope": "review_ready",
        "require_execution_receipt_at_submission": False,
        "require_human_adjudication_complete": True,
        "notes": "IEEE Software: explicit generative AI disclosure required by review_ready; engineering claims must cite bounded evidence.",
    },
    "JEMS": {
        "ai_disclosure_min_scope": "submission_ready",
        "require_execution_receipt_at_submission": False,
        "require_human_adjudication_complete": True,
        "notes": "Journal of Economics & Management Strategy: formal assumptions and derivations require clear verification boundaries.",
    },
    "MANAGEMENT SCIENCE": {
        "ai_disclosure_min_scope": "review_ready",
        "require_execution_receipt_at_submission": False,
        "require_human_adjudication_complete": True,
        "notes": "Management Science: AI usage disclosure and Data & Code replication transparency required by review_ready.",
    },
    "ACM": {
        "ai_disclosure_min_scope": "review_ready",
        "require_execution_receipt_at_submission": False,
        "require_human_adjudication_complete": True,
        "notes": "ACM Policy on Authorship: generative AI disclosure mandatory; authors bear full verification responsibility.",
    },
}

_SCOPE_RANK = {
    "draft": 0,
    "research_accepted": 1,
    "review_ready": 2,
    "submission_ready": 3,
}


def _resolve_venue_policy(venue: str) -> Dict[str, Any]:
    key = venue.strip().upper()
    for name, pol in VENUE_POLICIES.items():
        if key == name or (name in key and key):
            return {"venue": venue, "matched_profile": name, **pol}
    return {
        "venue": venue or "DEFAULT",
        "matched_profile": "DEFAULT",
        "ai_disclosure_min_scope": "submission_ready",
        "require_execution_receipt_at_submission": False,
        "require_human_adjudication_complete": True,
        "notes": "Default Resovo L1–L4 scientific release policy.",
    }


def _check_signoff_csv_pending(ws: Path, rel_path: str) -> int:
    path = Path(rel_path) if Path(rel_path).is_absolute() else (ws / rel_path)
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


def _compute_active_closure(
    artifacts: List[Dict[str, Any]],
    claims: List[Dict[str, Any]],
    evidence: List[Dict[str, Any]],
    links: List[Dict[str, Any]],
    manuscript_ids: Optional[List[str]] = None,
) -> Tuple[Set[str], Set[str], Set[str]]:
    """Compute dependency closure of target manuscripts and active claims (RES-108 / RES-112 / RES-206).

    When ``manuscript_ids`` is explicitly supplied, builds a STRICT paper-level
    closure: only the requested manuscripts, claims explicitly bound to them
    (via ``manuscript_id``, ``manuscript_anchor``, or direct Link), and their
    transitive dependency closure are included — preventing cross-paper
    pollution from unrelated active claims/evidence in the same project.
    """
    art_map = {a["id"]: a for a in artifacts}
    claim_map = {c["id"]: c for c in claims}
    ev_map = {e["id"]: e for e in evidence}

    # Dependency edges from dependent -> dependency
    outgoing: Dict[str, List[str]] = {}
    undirected_manuscript_links: Dict[str, Set[str]] = {}
    for lk in links:
        if lk["relation"] in ("depends_on", "computed_from", "verified_against", "supported_by"):
            outgoing.setdefault(lk["source_id"], []).append(lk["target_id"])
            undirected_manuscript_links.setdefault(lk["source_id"], set()).add(lk["target_id"])
            undirected_manuscript_links.setdefault(lk["target_id"], set()).add(lk["source_id"])

    if manuscript_ids:
        seed_artifacts: Set[str] = {mid for mid in manuscript_ids if mid in art_map}
        target_rel_paths = {art_map[mid].get("rel_path", "") for mid in seed_artifacts}
        target_dirs = {Path(rp).parent.as_posix() for rp in target_rel_paths if rp}

        # Include directly linked companion artifacts (disclosure/cover_letter/title_page/signoff_csv)
        for mid in list(seed_artifacts):
            for nbr in undirected_manuscript_links.get(mid, set()):
                if nbr in art_map and art_map[nbr].get("lifecycle_scope", "active") == "active":
                    seed_artifacts.add(nbr)
        # Include co-located companion artifacts in the same paper folder (only if non-manuscript)
        for aid, art in art_map.items():
            if art.get("lifecycle_scope", "active") != "active":
                continue
            if art.get("role") in ("disclosure", "cover_letter", "title_page", "signoff_csv"):
                art_dir = Path(art.get("rel_path", "")).parent.as_posix()
                if art_dir in target_dirs and art_dir != ".":
                    seed_artifacts.add(aid)

        # Paper-level Claim Manifest: ONLY claims bound to the target manuscript(s)
        seed_claims: Set[str] = set()
        for cid, c in claim_map.items():
            if c.get("lifecycle_scope", "active") != "active":
                continue
            bound_mid = c.get("manuscript_id", "")
            anchor = c.get("manuscript_anchor", "")
            direct_ms_link = bool(undirected_manuscript_links.get(cid, set()) & seed_artifacts)
            if (bound_mid and bound_mid in seed_artifacts) or (anchor and anchor in target_rel_paths) or direct_ms_link:
                seed_claims.add(cid)

        # Evidence directly bound to the target manuscript(s)
        seed_evidence: Set[str] = {
            eid
            for eid, e in ev_map.items()
            if e.get("lifecycle_scope", "active") == "active"
            and (
                (e.get("manuscript_id", "") in seed_artifacts)
                or bool(undirected_manuscript_links.get(eid, set()) & seed_artifacts)
            )
        }
    else:
        seed_artifacts = {
            a["id"] for a in artifacts if a.get("lifecycle_scope", "active") == "active"
        }
        seed_claims = {
            c["id"] for c in claims if c.get("lifecycle_scope", "active") == "active"
        }
        seed_evidence = {
            e["id"] for e in evidence if e.get("lifecycle_scope", "active") == "active"
        }

    visited: Set[str] = set(seed_artifacts) | set(seed_claims) | set(seed_evidence)
    queue: deque[str] = deque(visited)
    while queue:
        cur = queue.popleft()
        for nxt in outgoing.get(cur, []):
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)

    closure_arts = {nid for nid in visited if nid in art_map}
    closure_claims = {nid for nid in visited if nid in claim_map}
    closure_ev = {nid for nid in visited if nid in ev_map}
    return closure_arts, closure_claims, closure_ev


def evaluate_gate(
    store: ResearchStore,
    project_id: str,
    *,
    scope: str = "submission_ready",
    target_venue: str = "",
    manuscript_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Evaluate L1–L4 readiness over the active paper's dependency closure."""
    if scope not in GATE_SCOPES:
        raise ValueError(f"Unsupported gate scope '{scope}'. Choose from {GATE_SCOPES}.")

    meta = store.get_project(project_id)
    ws = Path(meta["workspace_root"]).resolve()
    constitution = store.get_constitution(project_id)
    effective_venue = target_venue or constitution.get("target_venue", "")
    venue_policy = _resolve_venue_policy(effective_venue)

    all_artifacts = store.list_primitives(project_id, "artifact")
    all_claims = store.list_primitives(project_id, "claim")
    all_evidence = store.list_primitives(project_id, "evidence")
    all_links = store.list_primitives(project_id, "link")
    all_issues = store.list_primitives(project_id, "issue")
    all_judgments = store.list_primitives(project_id, "judgment")

    closure_art_ids, closure_claim_ids, closure_ev_ids = _compute_active_closure(
        all_artifacts, all_claims, all_evidence, all_links, manuscript_ids=manuscript_ids
    )
    closure_node_ids = closure_art_ids | closure_claim_ids | closure_ev_ids

    artifacts = [a for a in all_artifacts if a["id"] in closure_art_ids]
    claims = [c for c in all_claims if c["id"] in closure_claim_ids]
    evidence = [e for e in all_evidence if e["id"] in closure_ev_ids]

    excluded_history = {
        "claims_non_active": len(all_claims) - len(claims),
        "evidence_non_active": len(all_evidence) - len(evidence),
        "artifacts_non_active": len(all_artifacts) - len(artifacts),
    }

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

    # --- L1: Artifact Integrity (closure artifacts) ---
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
        fp = Path(art["rel_path"]) if Path(art["rel_path"]).is_absolute() else (ws / art["rel_path"])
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
            "No active artifacts registered in target closure yet.",
            blocking=(scope in ("review_ready", "submission_ready")),
        )
    else:
        add_check(
            "L1",
            "artifact_hash_match",
            "PASS",
            f"All {len(artifacts)} active/closure artifacts match on-disk SHA-256.",
        )

    # --- L2: Execution Integrity (active/closure run receipts only; exploratory & superseded isolated) ---
    receipts = [e for e in evidence if e.get("evidence_class") == "run_receipt"]
    failed_rcpts = [r["id"] for r in receipts if r.get("verification_status") == "FAIL"]
    expired_rcpts = [r["id"] for r in receipts if r.get("verification_status") == "EXPIRED"]

    if failed_rcpts:
        add_check(
            "L2",
            "execution_receipts",
            "FAIL",
            f"Failed active/closure run receipts: {failed_rcpts}",
            blocking=(scope != "draft"),
        )
    elif expired_rcpts:
        add_check(
            "L2",
            "execution_receipts",
            "EXPIRED",
            f"Expired active/closure run receipts require replay: {expired_rcpts}",
            blocking=(scope in ("research_accepted", "review_ready", "submission_ready")),
        )
    elif not receipts:
        add_check(
            "L2",
            "execution_receipts",
            "UNCHECKED",
            "No active L2 execution receipts recorded.",
            blocking=bool(
                scope == "submission_ready" and venue_policy.get("require_execution_receipt_at_submission")
            ),
        )
    else:
        add_check(
            "L2",
            "execution_receipts",
            "PASS",
            f"{len(receipts)} active/closure execution receipt(s) PASS and current.",
        )

    # --- L3: Scientific Support (closure issues & active/closure claims only) ---
    # Issues affecting ONLY non-active history/exploratory items do not block current paper delivery
    active_issues: List[Dict[str, Any]] = []
    for iss in all_issues:
        aff = set(iss.get("affected_ids", []))
        if not aff or (aff & closure_node_ids):
            active_issues.append(iss)

    open_critical = [
        i["id"]
        for i in active_issues
        if i.get("status") in ("OPEN", "REOPENED") and i.get("severity") == "critical"
    ]
    open_major = [
        i["id"]
        for i in active_issues
        if i.get("status") in ("OPEN", "REOPENED") and i.get("severity") == "major"
    ]
    expired_claims = [c["id"] for c in claims if c.get("status") == "EXPIRED"]
    refuted_claims = [c["id"] for c in claims if c.get("status") == "REFUTED"]

    if open_critical or refuted_claims:
        add_check(
            "L3",
            "critical_issues_and_refutations",
            "FAIL",
            f"open_critical={open_critical}, active_refuted_claims={refuted_claims}",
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
            f"0 critical/major open closure issues; {len(claims)} active/closure claims tracked (non-active history isolated).",
        )

    # Check human signoff CSVs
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
            blocking=(scope == "submission_ready" and venue_policy.get("require_human_adjudication_complete", True)),
        )
    elif signoff_csv_arts:
        add_check(
            "L3",
            "human_adjudication_tables",
            "PASS",
            f"All {len(signoff_csv_arts)} adjudication CSV(s) fully signed.",
        )

    # --- L4: Release Integrity (Over-claiming, AI Disclosure, Strict SHA-256 + Full Claim Coverage Signoff) ---
    human_deriv_judgments = [
        j
        for j in all_judgments
        if (
            (
                j.get("actor_type") == "HUMAN_SIGNED"
                and j.get("confirmation_channel") != "mcp_agent"
            )
            or (
                j.get("actor_type") == "EXTERNAL_REVIEWED"
                and bool(str(j.get("source_ref", "")).strip() or str(j.get("rationale", "")).strip())
            )
        )
        and j.get("outcome") not in ("PENDING_HUMAN_APPROVAL", "REJECTED")
        and j.get("decision_type") in ("claim_verification", "author_defense")
    ]
    # RES-205 & RES-308: Whole-manuscript derivation over-claims require covering ALL active theorem/assumption claims
    # AT THEIR CURRENT VERSION (never allowing stale v1 verification to cover a modified v2 theorem!).
    theorem_like_versions = {
        c["id"]: int(c.get("version", 1))
        for c in claims
        if c.get("claim_type") in ("theorem", "assumption")
    }
    theorem_like_ids = set(theorem_like_versions.keys())
    covered_deriv_hashes: Set[str] = set()
    covered_deriv_claim_ids: Set[str] = set()
    stale_verified_claims: List[str] = []

    for j in human_deriv_judgments:
        covered_deriv_hashes.update(j.get("artifact_hashes", []))
        covered_deriv_hashes.update(
            tid for tid in j.get("target_ids", []) if isinstance(tid, str) and len(tid) == 64
        )
        j_versions = j.get("target_versions", {}) or {}
        for tid in j.get("target_ids", []):
            if tid not in theorem_like_versions:
                continue
            cur_v = theorem_like_versions[tid]
            if tid in j_versions and isinstance(j_versions[tid], int):
                if j_versions[tid] == cur_v:
                    covered_deriv_claim_ids.add(tid)
                else:
                    stale_verified_claims.append(f"{tid} (verified v{j_versions[tid]} != current v{cur_v})")
            elif cur_v == 1:
                # Backward-compat for legacy v1 judgments without target_versions; fails immediately once claim edits to v2+
                covered_deriv_claim_ids.add(tid)
            else:
                stale_verified_claims.append(f"{tid} (unversioned judgment cannot cover modified v{cur_v})")

    def _derivation_overclaim_covered(art_sha: str) -> bool:
        if not human_deriv_judgments:
            return False
        if theorem_like_ids:
            # RES-308: Every active theorem/assumption claim must be verified at its CURRENT version!
            return theorem_like_ids.issubset(covered_deriv_claim_ids)
        if art_sha and art_sha in covered_deriv_hashes:
            return True
        return True

    overclaim_hits: List[str] = []
    unreadable_docs: List[str] = []
    has_ai_disclosure = False
    detected_manuscript_theorems: List[str] = []
    _formal_claim_re = re.compile(r"(?m)(?:^|\*\*)(Theorem|Proposition|Lemma|Corollary)\s+(\d+(?:\.\d+)?)\b")

    text_scan_arts = [
        a
        for a in artifacts
        if a.get("role") in ("manuscript", "disclosure", "title_page", "cover_letter")
        and Path(a.get("rel_path", "")).suffix.lower() in SUPPORTED_DOCUMENT_EXTENSIONS
    ]
    for art in text_scan_arts:
        fp = Path(art["rel_path"]) if Path(art["rel_path"]).is_absolute() else (ws / art["rel_path"])
        if not fp.is_file():
            continue
        text, extractor = extract_text_from_file(fp)
        if extractor.startswith("UNCHECKED_"):
            unreadable_docs.append(f"{art['rel_path']} ({extractor})")
            continue
        if art.get("role") == "manuscript":
            for m_th in _formal_claim_re.finditer(text):
                label = f"{m_th.group(1)} {m_th.group(2)}"
                if label not in detected_manuscript_theorems:
                    detected_manuscript_theorems.append(label)
        for pat in OVERCLAIM_DERIVATION_PATTERNS:
            m = pat.search(text)
            if m and not _derivation_overclaim_covered(art.get("sha256", "")):
                uncovered = sorted(theorem_like_ids - covered_deriv_claim_ids)
                details: List[str] = []
                if uncovered:
                    details.append(f"uncovered={uncovered}")
                if stale_verified_claims:
                    details.append(f"stale_versions={sorted(set(stale_verified_claims))}")
                extra = f" ({'; '.join(details)})" if details else ""
                overclaim_hits.append(f"{art['rel_path']}: '{m.group(0)}'{extra}")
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
    elif unreadable_docs:
        add_check(
            "L4",
            "overclaim_vs_ledger",
            "UNCHECKED",
            "Could not extract text for over-claim inspection from: " + "; ".join(unreadable_docs),
            blocking=(scope == "submission_ready"),
        )
    else:
        add_check(
            "L4",
            "overclaim_vs_ledger",
            "PASS",
            "No unsupported independent-verification over-claims detected in scanned texts (including PDFs).",
        )

    ai_used = (
        any(c.get("origin_actor") == "AI_PROPOSED" for c in claims)
        or any(j.get("actor_type") == "AI_PROPOSED" for j in all_judgments)
        or bool(text_scan_arts)
    )
    disclosure_required = (
        _SCOPE_RANK[scope] >= _SCOPE_RANK[venue_policy["ai_disclosure_min_scope"]]
    )
    if disclosure_required and ai_used and not has_ai_disclosure:
        add_check(
            "L4",
            "ai_disclosure_present",
            "UNCHECKED" if (unreadable_docs or not text_scan_arts) else "FAIL",
            (
                f"AI disclosure could not be verified (unreadable docs: {unreadable_docs})."
                if unreadable_docs
                else (
                    "No manuscript/disclosure artifacts registered to verify AI disclosure."
                    if not text_scan_arts
                    else f"No AI usage disclosure detected in manuscript/title_page/cover_letter (required at '{venue_policy['ai_disclosure_min_scope']}' for venue '{venue_policy['matched_profile']}')."
                )
            ),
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
            "AI disclosure not yet required at current scope.",
            blocking=False,
        )

    # RES-106: Strict Author Final Signoff bound to EVERY current manuscript SHA-256 & claim versions
    signoff_judgments = [
        j
        for j in all_judgments
        if j.get("actor_type") == "HUMAN_SIGNED"
        and j.get("decision_type") == "signoff"
        and j.get("outcome") not in ("PENDING_HUMAN_APPROVAL", "REJECTED")
        and j.get("confirmation_channel") != "mcp_agent"
    ]
    current_ms_hashes = {a["sha256"] for a in manuscript_arts}
    active_claim_versions = {c["id"]: int(c.get("version", 1)) for c in claims}

    matching_signoff: Optional[Dict[str, Any]] = None
    stale_signoff_reason = ""

    for sj in reversed(signoff_judgments):
        signed_hashes = set(sj.get("artifact_hashes", [])) | {
            tid for tid in sj.get("target_ids", []) if isinstance(tid, str) and len(tid) == 64
        }
        # Artifact IDs alone NEVER satisfy SHA-256 binding!
        if current_ms_hashes and not current_ms_hashes.issubset(signed_hashes):
            stale_signoff_reason = (
                f"Signoff {sj['id']} hashes do not cover current manuscript SHA-256(s): "
                f"missing={sorted(h[:12] for h in (current_ms_hashes - signed_hashes))}."
            )
            continue

        # RES-204: Verify EVERY active/closure claim is covered AND matches its signed version!
        signed_versions = sj.get("target_versions", {}) or {}
        version_mismatch: List[str] = []
        unsigned_claims: List[str] = []
        for cid, cur_v in active_claim_versions.items():
            if cid not in signed_versions:
                unsigned_claims.append(cid)
            elif isinstance(signed_versions[cid], int) and signed_versions[cid] != cur_v:
                version_mismatch.append(f"{cid} (signed v{signed_versions[cid]} != current v{cur_v})")
        if unsigned_claims:
            stale_signoff_reason = (
                f"Signoff {sj['id']} does not cover all active closure claims: missing={sorted(unsigned_claims)}."
            )
            continue
        if version_mismatch:
            stale_signoff_reason = (
                f"Signoff {sj['id']} expired because signed claim version(s) changed: {', '.join(version_mismatch)}."
            )
            continue

        matching_signoff = sj
        break

    if matching_signoff is not None:
        add_check(
            "L4",
            "human_author_signoff",
            "PASS",
            f"Author signoff {matching_signoff['id']} bound to current manuscript SHA-256 & claim versions ({matching_signoff.get('actor_name')}).",
        )
    elif signoff_judgments and stale_signoff_reason:
        add_check(
            "L4",
            "human_author_signoff",
            "EXPIRED",
            stale_signoff_reason,
            blocking=(scope == "submission_ready"),
        )
    elif scope == "submission_ready":
        add_check(
            "L4",
            "human_author_signoff",
            "UNCHECKED",
            "No HUMAN_SIGNED final author signoff matching current manuscript SHA-256(s).",
            blocking=True,
        )
    else:
        add_check(
            "L4",
            "human_author_signoff",
            "UNCHECKED",
            "Author signoff deferred until submission_ready scope.",
            blocking=False,
        )

    # RES-306: Claim Manifest Completeness & 4-Axis Coverage Metrics
    registered_claim_blob = " ".join(
        f"{c.get('id', '')} {c.get('manuscript_anchor', '')} {c.get('statement', '')}" for c in claims
    ).lower()
    unregistered_manuscript_claims = [
        lbl for lbl in detected_manuscript_theorems if lbl.lower() not in registered_claim_blob
    ]
    ev_by_claim: Dict[str, List[Dict[str, Any]]] = {}
    ev_map = {e["id"]: e for e in evidence}
    for lk in all_links:
        if lk["source_id"] in active_claim_versions and lk["target_id"] in ev_map:
            ev_by_claim.setdefault(lk["source_id"], []).append(ev_map[lk["target_id"]])
        elif lk["target_id"] in active_claim_versions and lk["source_id"] in ev_map:
            ev_by_claim.setdefault(lk["target_id"], []).append(ev_map[lk["source_id"]])

    n_claims = len(claims)
    n_ev_covered = sum(1 for c in claims if ev_by_claim.get(c["id"]))
    n_ver_covered = sum(
        1
        for c in claims
        if any(e.get("verification_status") == "PASS" for e in ev_by_claim.get(c["id"], []))
        or c["id"] in covered_deriv_claim_ids
    )
    n_human_covered = sum(
        1
        for c in claims
        if c["id"] in covered_deriv_claim_ids
        or (matching_signoff is not None and c["id"] in (matching_signoff.get("target_versions") or {}))
    )
    detected_total = len(detected_manuscript_theorems)
    claim_manifest_ratio = (
        round((detected_total - len(unregistered_manuscript_claims)) / detected_total, 4)
        if detected_total > 0
        else None
    )
    coverage_metrics = {
        "claim_manifest_coverage": claim_manifest_ratio if claim_manifest_ratio is not None else "UNKNOWN",
        "detected_manuscript_formal_claims": detected_manuscript_theorems,
        "unregistered_manuscript_claims": unregistered_manuscript_claims,
        "evidence_coverage": round(n_ev_covered / n_claims, 4) if n_claims else "UNKNOWN",
        "verification_coverage": round(n_ver_covered / n_claims, 4) if n_claims else "UNKNOWN",
        "human_accountability_coverage": round(n_human_covered / n_claims, 4) if n_claims else "UNKNOWN",
    }
    if unregistered_manuscript_claims:
        add_check(
            "L3",
            "claim_manifest_coverage",
            "UNCHECKED",
            f"Detected {len(unregistered_manuscript_claims)} formal manuscript claim(s) not registered in Claim Manifest: {unregistered_manuscript_claims[:8]}",
            blocking=False,
        )
    elif detected_manuscript_theorems:
        add_check(
            "L3",
            "claim_manifest_coverage",
            "PASS",
            f"All {detected_total} detected formal manuscript claim(s) are represented in Claim Manifest.",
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
        "target_venue": effective_venue,
        "venue_policy": venue_policy,
        "release_state": release_state,
        "verdict": verdict,
        "blocker_count": len(blockers),
        "blockers": blockers,
        "gaps": gaps,
        "checks": checks,
        "closure_counts": {
            "artifacts": len(artifacts),
            "claims": len(claims),
            "evidence": len(evidence),
            "issues_evaluated": len(active_issues),
        },
        "excluded_history_counts": excluded_history,
        "coverage_metrics": coverage_metrics,
        "signoff_trust_boundary": (
            f"channel={matching_signoff.get('confirmation_channel')} "
            f"(collaborative local boundary; approval_receipt={matching_signoff.get('approval_receipt_sha256', '')[:16] or 'legacy'})"
            if matching_signoff is not None
            else "no_active_matching_signoff"
        ),
        "boundary": "L1/L2 are automated within declared capture boundary over active paper closure; L3/L4 require independent scientific & human accountability.",
    }
    log_capability(
        store.home,
        "resovo_gate",
        "ok",
        detail=f"{project_id}:{scope} -> {release_state} ({verdict})",
    )
    return report
