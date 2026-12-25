"""Exporters for Resovo:
1. 10-file Research Integrity Bundle (anti-fabrication: missing history is
   explicitly marked UNCAPTURED_LEGACY / PENDING, never invented).
2. Scientific Fact Pack (``resovo.scientific-fact-pack/1``) for OVO Family
   downstream consumption (e.g., Folovo), carrying mandatory scope,
   evidence_class, conditions, and limitations so downstream writers cannot
   silently over-generalize findings.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .capability_log import log_capability, utc_now_iso
from .gate import evaluate_gate
from .provenance import build_contribution_provenance_report
from .schemas import SCHEMA_FACT_PACK, SCHEMA_FACT_PACK_V2
from .store import ResearchStore


def export_integrity_bundle(
    store: ResearchStore,
    project_id: str,
    out_dir: Optional[Path] = None,
    *,
    scope: str = "submission_ready",
) -> Dict[str, Any]:
    """Generate the 10-item Research Integrity Bundle from real recorded state."""
    pdir = store.project_dir(project_id)
    target = (out_dir or (pdir / "releases" / "integrity-bundle")).resolve()
    target.mkdir(parents=True, exist_ok=True)
    for sub in ("06_Theorem_Verification", "07_Replication_Package", "08_Independent_Review"):
        (target / sub).mkdir(exist_ok=True)

    const = store.get_constitution(project_id)
    artifacts = store.list_primitives(project_id, "artifact")
    claims = store.list_primitives(project_id, "claim")
    evidence = store.list_primitives(project_id, "evidence")
    issues = store.list_primitives(project_id, "issue")
    judgments = store.list_primitives(project_id, "judgment")
    gate = evaluate_gate(store, project_id, scope=scope)

    # 01_Human_Contribution.md (3-axis Defense vs Verification vs Contribution Provenance)
    prov = build_contribution_provenance_report(store, project_id)
    axes = prov["axes"]
    human_j = [
        j
        for j in judgments
        if j.get("actor_type") == "HUMAN_SIGNED"
        and j.get("outcome") not in ("PENDING_HUMAN_APPROVAL", "REJECTED")
        and j.get("confirmation_channel") != "mcp_agent"
    ]
    lines_01 = [
        f"# 01 Human Contribution & Provenance Ledger — {project_id}",
        "",
        f"- **Research Program:** {const.get('research_program') or const.get('title')}",
        f"- **Constitution Version:** v{const.get('version', 1)} (Approved by: `{const.get('approved_by', 'HUMAN_PENDING')}`)",
        f"- **Author Defense (Comprehension):** `{axes['author_defense']['status']}` ({axes['author_defense']['count']} record(s))",
        f"- **Independent Verification:** `{axes['independent_verification']['status']}` ({axes['independent_verification']['judgment_count']} judgment(s), {axes['independent_verification']['independent_evidence_count']} independent evidence)",
        f"- **Contribution Provenance (Originality):** `{axes['contribution_provenance']['status']}` ({axes['contribution_provenance']['substantive_human_steps']} substantive human step(s), {axes['contribution_provenance']['ai_assisted_steps']} AI step(s))",
        "- **Rule:** Never invent historical authorship. Passing Author Defense does not by itself prove original contribution. Missing pre-cutover history is labeled `UNCAPTURED_LEGACY`.",
        "",
        "## Original Motivation (Constitution)",
    ]
    for m in const.get("original_motivation", []) or ["UNCAPTURED_LEGACY — pending human entry"]:
        lines_01.append(f"- {m}")
    lines_01.append("")
    lines_01.append("## Chronological Contribution Provenance Lineage")
    if not prov["lineage"]:
        lines_01.append("- `UNCAPTURED_LEGACY / PENDING` — No incremental contribution provenance steps recorded yet.")
    else:
        for step in prov["lineage"]:
            lines_01.append(
                f"- `{step['id']}` ({step['at']}) `{step['actor_type']}` [{step['contribution_kind']}] "
                f"by `{step['actor_name']}`: {step['summary']}"
            )
    lines_01.append("")
    lines_01.append("## Recorded Human Scientific Judgments")
    if not human_j:
        lines_01.append("- `PENDING` — No `HUMAN_SIGNED` judgments recorded yet.")
    else:
        for j in human_j:
            lines_01.append(
                f"- `{j['id']}` ({j['occurred_at']}) [{j['human_contribution_level']}] "
                f"**{j['decision_type']}** by `{j['actor_name']}`: {j['summary']}"
            )
    (target / "01_Human_Contribution.md").write_text("\n".join(lines_01) + "\n", encoding="utf-8")

    # 02_AI_Usage_Log.jsonl
    cap_src = store.home / "capabilities.jsonl"
    if cap_src.is_file():
        (target / "02_AI_Usage_Log.jsonl").write_text(
            cap_src.read_text(encoding="utf-8"), encoding="utf-8"
        )
    else:
        (target / "02_AI_Usage_Log.jsonl").write_text("", encoding="utf-8")

    # 03_Research_Decision_Log.md
    dec_lines = [
        f"# 03 Research Decision Log — {project_id}",
        "",
        "Only recorded scientific decisions and constitution amendments appear below.",
        "",
    ]
    if not judgments:
        dec_lines.append("- `UNCAPTURED_LEGACY / PENDING` — No recorded decisions yet.")
    else:
        for j in judgments:
            dec_lines.append(
                f"- `{j['id']}` | `{j['actor_type']}` | `{j['decision_type']}` | "
                f"{j['summary']} (rationale: {j.get('rationale', 'N/A')})"
            )
    (target / "03_Research_Decision_Log.md").write_text("\n".join(dec_lines) + "\n", encoding="utf-8")

    # 04_Claim_Evidence_Ledger.csv
    ev_map = {e["id"]: e for e in evidence}
    links = store.list_primitives(project_id, "link")
    claim_ev: Dict[str, List[str]] = {}
    for lk in links:
        if lk["target_id"] in ev_map:
            claim_ev.setdefault(lk["source_id"], []).append(lk["target_id"])
    with (target / "04_Claim_Evidence_Ledger.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "claim_id",
                "claim_type",
                "status",
                "origin_actor",
                "capture_status",
                "statement",
                "scope",
                "linked_evidence_ids",
                "limitations",
            ]
        )
        for c in claims:
            w.writerow(
                [
                    c["id"],
                    c["claim_type"],
                    c["status"],
                    c["origin_actor"],
                    c["capture_status"],
                    c["statement"],
                    c.get("scope", ""),
                    ";".join(claim_ev.get(c["id"], [])),
                    "; ".join(c.get("limitations", [])),
                ]
            )

    # 05_Reference_Verification.csv
    ref_ev = [e for e in evidence if e.get("evidence_class") == "literature_primary"]
    with (target / "05_Reference_Verification.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "evidence_id",
                "citation",
                "verification_status",
                "reviewer",
                "capture_status",
                "summary",
            ]
        )
        for r in ref_ev:
            w.writerow(
                [
                    r["id"],
                    r.get("source_citation", ""),
                    r.get("verification_status", "UNCHECKED"),
                    r.get("independence", {}).get("reviewer", "none"),
                    r.get("capture_status", "CAPTURED"),
                    r.get("summary", ""),
                ]
            )

    # 06_Theorem_Verification/README.md
    theorems = [c for c in claims if c.get("claim_type") in ("theorem", "assumption")]
    t_lines = [f"# 06 Theorem & Assumption Verification — {project_id}", ""]
    if not theorems:
        t_lines.append("No theorem/assumption claims registered.")
    else:
        for t in theorems:
            t_lines.append(f"- `{t['id']}` [{t['claim_type']}] ({t['status']}): {t['statement']}")
    (target / "06_Theorem_Verification" / "README.md").write_text(
        "\n".join(t_lines) + "\n", encoding="utf-8"
    )

    # 07_Replication_Package/RECEIPTS.json
    receipts = [e for e in evidence if e.get("evidence_class") == "run_receipt"]
    (target / "07_Replication_Package" / "RECEIPTS.json").write_text(
        json.dumps(receipts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # 08_Independent_Review/REVIEWS.md
    ext_reviews = [
        j for j in judgments if j.get("actor_type") == "EXTERNAL_REVIEWED"
    ]
    r_lines = [f"# 08 Independent Human Review — {project_id}", ""]
    if not ext_reviews:
        r_lines.append("- `PENDING` — No external independent human review recorded yet.")
    else:
        for r in ext_reviews:
            r_lines.append(f"- `{r['id']}` by `{r['actor_name']}` ({r['occurred_at']}): {r['summary']}")
    r_lines.append("")
    r_lines.append(f"## Tracked Scientific Issues ({len(issues)})")
    for iss in issues:
        r_lines.append(
            f"- `{iss['id']}` [{iss['severity']}] ({iss['status']}) {iss['title']} "
            f"| receipts={iss.get('closure_receipt_ids', [])}"
        )
    (target / "08_Independent_Review" / "REVIEWS.md").write_text(
        "\n".join(r_lines) + "\n", encoding="utf-8"
    )

    # 09_AI_Disclosure.md (strictly reflects ACTUAL verified state, never over-claims!)
    disc_lines = [
        f"# 09 AI Usage Disclosure Draft — {project_id}",
        "",
        f"- **Target Venue:** {const.get('target_venue') or 'UNSPECIFIED'}",
        f"- **Current Gate State ({scope}):** `{gate['release_state']}` (verdict: `{gate['verdict']}`)",
        "",
        "> **Anti-Overclaim Notice:** Do NOT claim independent verification of derivations, "
        "references, or experiments unless the corresponding `HUMAN_SIGNED` / `EXTERNAL_REVIEWED` "
        "records exist in `01_Human_Contribution.md`, `05_Reference_Verification.csv`, and `08_Independent_Review/`.",
        "",
        "## Gate Blockers to Resolve Before Final Disclosure",
    ]
    if gate["blockers"]:
        for b in gate["blockers"]:
            disc_lines.append(f"- {b}")
    else:
        disc_lines.append("- None for the evaluated scope.")
    (target / "09_AI_Disclosure.md").write_text("\n".join(disc_lines) + "\n", encoding="utf-8")

    # 10_Author_Signoff.md
    signoffs = [
        j
        for j in judgments
        if j.get("actor_type") == "HUMAN_SIGNED"
        and j.get("decision_type") == "signoff"
        and j.get("outcome") not in ("PENDING_HUMAN_APPROVAL", "REJECTED")
        and j.get("confirmation_channel") != "mcp_agent"
    ]
    s_lines = [
        f"# 10 Author Final Signoff — {project_id}",
        "",
        f"- **Generated At:** {utc_now_iso()}",
        f"- **Gate Verdict:** `{gate['verdict']}` (`{gate['release_state']}`)",
        f"- **Tracked Artifacts:** {len(artifacts)}",
        "",
    ]
    if not signoffs:
        s_lines.append("**Status: `PENDING` — Author has not signed off on this release.**")
    else:
        last = signoffs[-1]
        s_lines.append(f"**Signed By:** `{last['actor_name']}` at `{last['occurred_at']}`")
        s_lines.append(f"**Judgment ID:** `{last['id']}`")
        s_lines.append(f"**Targets:** `{last.get('target_ids', [])}`")
    (target / "10_Author_Signoff.md").write_text("\n".join(s_lines) + "\n", encoding="utf-8")

    manifest = {
        "project_id": project_id,
        "generated_at": utc_now_iso(),
        "scope": scope,
        "gate": gate,
        "files": [
            "01_Human_Contribution.md",
            "02_AI_Usage_Log.jsonl",
            "03_Research_Decision_Log.md",
            "04_Claim_Evidence_Ledger.csv",
            "05_Reference_Verification.csv",
            "06_Theorem_Verification/README.md",
            "07_Replication_Package/RECEIPTS.json",
            "08_Independent_Review/REVIEWS.md",
            "09_AI_Disclosure.md",
            "10_Author_Signoff.md",
        ],
    }
    (target / "bundle_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    log_capability(store.home, "resovo_export_bundle", "ok", detail=f"{project_id}:{gate['verdict']}")
    return {"output_dir": str(target), "manifest": manifest}


def export_scientific_fact_pack(
    store: ResearchStore,
    project_id: str,
    out_file: Optional[Path] = None,
    *,
    release_policy: str = "internal_review",
    schema_version: str = "2",
) -> Dict[str, Any]:
    """Export Scientific Fact Pack with verifiable provenance, receipts and withdrawals.

    Default schema is ``resovo.scientific-fact-pack/2``: only claims passing the
    shared claim-trust evaluator are exported, with real scope, conditions,
    limitations, evidence records and verification receipts. Withdrawals are
    separate from omitted/unverified claims and require an authorizing judgment.
    """
    from .claim_trust import (
        canonical_sha256,
        claim_statement_digest,
        evaluate_store_claim,
        find_authorized_withdrawal,
        is_independent_judgment_for_claim,
        is_placeholder_text,
        with_record_digest,
    )

    if str(schema_version) not in ("1", "2"):
        raise ValueError("schema_version must be '1' or '2'")

    claims = store.list_primitives(project_id, "claim")
    judgments = store.list_primitives(project_id, "judgment")
    artifacts = store.list_primitives(project_id, "artifact")
    ms_version = max((int(a.get("version", 1)) for a in artifacts if a.get("role") == "manuscript"), default=1)

    facts: List[Dict[str, Any]] = []
    excluded_ids: List[str] = []
    exclusion_reasons: Dict[str, str] = {}
    withdrawals: List[Dict[str, Any]] = []

    for c in sorted(claims, key=lambda row: row["id"]):
        cid = c["id"]
        withdrawal_judgment = find_authorized_withdrawal(c, judgments)
        if withdrawal_judgment is not None:
            withdrawals.append(
                {
                    "claim_id": cid,
                    "reason": f"Claim status={c.get('status')} lifecycle={c.get('lifecycle_scope', 'active')}",
                    "authorization": withdrawal_judgment,
                }
            )
            continue

        evaluation = evaluate_store_claim(store, project_id, c)
        eligible_status = c.get("status") in ("SUPPORTED", "VERIFIED")
        if (
            c.get("lifecycle_scope", "active") != "active"
            or not eligible_status
            or is_placeholder_text(c.get("scope"))
        ):
            excluded_ids.append(cid)
            exclusion_reasons[cid] = (
                "claim lifecycle/status not formal (status=%s)" % c.get("status")
                if not eligible_status or c.get("lifecycle_scope", "active") != "active"
                else "claim scope is missing or placeholder"
            )
            continue

        want_status = "verified" if c["status"] == "VERIFIED" else "supported"
        if want_status == "verified" and not evaluation["can_verified"]:
            excluded_ids.append(cid)
            exclusion_reasons[cid] = "verification receipt missing or no longer bound to current claim version"
            continue
        if want_status == "supported" and not evaluation["can_supported"]:
            excluded_ids.append(cid)
            exclusion_reasons[cid] = "; ".join(evaluation["reasons"])
            continue

        linked_ev = evaluation["supporting_evidence"]
        all_limits = list(dict.fromkeys([str(x) for x in c.get("limitations", []) if str(x).strip()] + [
            str(lim) for e in linked_ev for lim in e.get("limitations", []) if str(lim).strip()
        ]))
        ev_classes = sorted({e["evidence_class"] for e in linked_ev})
        if schema_version == "1":
            facts.append(
                {
                    "claim_id": cid,
                    "claim_type": c["claim_type"],
                    "claim": c["statement"],
                    "status": want_status,
                    "scope": c.get("scope"),
                    "conditions": list(c.get("conditions", [])),
                    "evidence_classes": ev_classes,
                    "evidence_ids": [e["id"] for e in linked_ev],
                    "limitations": all_limits,
                    "artifact_version": f"v{ms_version}",
                    "release_policy": release_policy,
                }
            )
            continue

        receipts_out = []
        for r in evaluation["verification_receipts"]:
            item = with_record_digest(r)
            if not is_independent_judgment_for_claim(r, cid):
                item["claim_id_bound"] = cid
            receipts_out.append(item)

        conditions_list = list(c.get("conditions", []))
        fact_digest = claim_statement_digest(c["statement"], c.get("scope"), conditions_list, all_limits)
        links_out = []
        for lk in evaluation["support_links"]:
            lk_copy = dict(lk)
            lk_copy["claim_digest"] = fact_digest
            links_out.append(with_record_digest(lk_copy))
        facts.append(
            {
                "claim_id": cid,
                "claim_version": int(c.get("version", 1)),
                "claim_type": c["claim_type"],
                "claim": c["statement"],
                "status": want_status,
                "scope": c.get("scope"),
                "conditions": conditions_list,
                "evidence_classes": ev_classes,
                "evidence_ids": [e["id"] for e in linked_ev],
                "limitations": all_limits,
                "statement_digest": fact_digest,
                "verification_authority": c.get("verification_authority"),
                "verification_source": {
                    "origin_actor": c.get("origin_actor"),
                    "authority": c.get("verification_authority"),
                    "link_ids": [lk["id"] for lk in evaluation["support_links"]],
                    "receipt_ids": [r["id"] for r in evaluation["verification_receipts"]],
                },
                "evidence_records": [with_record_digest(e) for e in linked_ev],
                "support_links": links_out,
                "verification_receipts": receipts_out,
                "artifact_version": f"v{ms_version}",
                "release_policy": release_policy,
            }
        )

    generated_at = utc_now_iso()
    pack: Dict[str, Any] = {
        "schema": SCHEMA_FACT_PACK if schema_version == "1" else SCHEMA_FACT_PACK_V2,
        "generated_at": generated_at,
        "project_id": project_id,
        "fact_count": len(facts),
        "excluded_unverified_claim_ids": excluded_ids,
        "exclusion_reasons": exclusion_reasons,
        "facts": facts,
        "withdrawals": withdrawals if schema_version == "2" else [],
        "compatibility": {
            "legacy_schema": SCHEMA_FACT_PACK,
            "legacy_policy": "candidate_only: legacy /1 packs and unproven statuses never enter formal evidence without /2 receipts",
            "omission_policy": "excluded_unverified_claim_ids never retracts active items; only verified withdrawals do",
        },
        "boundary": "Downstream writers (e.g., Folovo) must verify embedded record hashes and receipts, preserve scope, conditions and limitations, and run their own delivery checks.",
    }
    if schema_version == "2":
        pack["pack_digest"] = canonical_sha256(
            {
                "project_id": project_id,
                "generated_at": generated_at,
                "facts": facts,
                "withdrawals": withdrawals,
                "excluded_unverified_claim_ids": excluded_ids,
            }
        )
    dest = (out_file or (store.project_dir(project_id) / "releases" / "scientific-fact-pack.json")).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(pack, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log_capability(store.home, "resovo_export_fact_pack", "ok", detail=f"{project_id}: facts={len(facts)}")
    return {"output_file": str(dest), "pack": pack}
