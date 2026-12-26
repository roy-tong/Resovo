"""Issue-closure receipt verification and human signoff governance methods for ResearchStore."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .capability_log import log_capability, utc_now_iso
from .file_lock import file_lock
from .schemas import Judgment, make_id


class ResearchStoreGovernanceMixin:
    def _validate_issue_receipts(
        self,
        project_id: str,
        issue: Dict[str, Any],
        receipt_ids: List[str],
        *,
        require_scientific_resolution: bool = True,
    ) -> Tuple[List[str], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Validate evidence/judgment validity, relevance, and independence (RES-103/104)."""
        existing_evidence = self.get_latest_map(project_id, "evidence")
        existing_judgments = self.get_latest_map(project_id, "judgment")
        links = self.list_primitives(project_id, "link")

        matched_ev: List[Dict[str, Any]] = []
        matched_jdg: List[Dict[str, Any]] = []
        valid_ids: List[str] = []

        for rid in receipt_ids:
            if rid in existing_evidence:
                ev = existing_evidence[rid]
                if ev.get("verification_status") != "PASS":
                    raise ValueError(
                        f"Evidence {rid} has verification_status='{ev.get('verification_status')}' "
                        "and cannot satisfy issue resolution (must be PASS)."
                    )
                if ev.get("lifecycle_scope", "active") in ("rejected_history", "superseded"):
                    raise ValueError(
                        f"Evidence {rid} has lifecycle_scope='{ev.get('lifecycle_scope')}' "
                        "and cannot satisfy issue resolution."
                    )
                matched_ev.append(ev)
                valid_ids.append(rid)
            elif rid in existing_judgments:
                jdg = existing_judgments[rid]
                if jdg.get("outcome") in ("PENDING_HUMAN_APPROVAL", "REJECTED"):
                    raise ValueError(
                        f"Judgment {rid} has outcome='{jdg.get('outcome')}' and cannot resolve an issue."
                    )
                if jdg.get("actor_type") == "HUMAN_SIGNED" and jdg.get("confirmation_channel") == "mcp_agent":
                    raise PermissionError(f"Judgment {rid} has invalid mcp_agent HUMAN_SIGNED channel.")
                matched_jdg.append(jdg)
                valid_ids.append(rid)
            else:
                raise ValueError(f"Unknown receipt/judgment ID: {rid}")

        severity = issue["severity"]
        if severity in ("critical", "major") and not valid_ids:
            raise ValueError(
                f"Cannot resolve {severity} issue {issue['id']} without at least one "
                "valid PASS Evidence or approved Judgment receipt ID."
            )

        if not require_scientific_resolution or severity not in ("critical", "major"):
            return valid_ids, matched_ev, matched_jdg

        # Relevance check: receipt/judgment must deterministically relate to affected_ids or issue_id
        issue_id = issue["id"]
        affected = set(issue.get("affected_ids", []))
        target_anchor_ids = affected | {issue_id}

        # Build undirected link map ONLY for substantive deterministic relations (RES-202: exclude related_to & inferred_semantic!)
        substantive_rels = {"depends_on", "computed_from", "verified_against", "supported_by", "contradicted_by"}
        linked_neighbors: Dict[str, set[str]] = {}
        for lk in links:
            if lk.get("relation") not in substantive_rels:
                continue
            if lk.get("confidence", "registered_deterministic") != "registered_deterministic":
                continue
            s, t = lk["source_id"], lk["target_id"]
            linked_neighbors.setdefault(s, set()).add(t)
            linked_neighbors.setdefault(t, set()).add(s)

        relevant_found = False
        for ev in matched_ev:
            eid = ev["id"]
            ev_meta = ev.get("metadata", {}) or {}
            ev_refs = (
                set(ev.get("artifact_refs", []))
                | set(ev_meta.get("issue_ids", []))
                | set(ev_meta.get("claim_ids", []))
                | linked_neighbors.get(eid, set())
            )
            if ev_refs & target_anchor_ids:
                relevant_found = True
                break
        if not relevant_found:
            for jdg in matched_jdg:
                j_refs = (
                    set(jdg.get("target_ids", []))
                    | set(jdg.get("issue_scope", []))
                    | linked_neighbors.get(jdg["id"], set())
                )
                if j_refs & target_anchor_ids:
                    relevant_found = True
                    break

        if not relevant_found:
            raise ValueError(
                f"Unrelated evidence/judgment {valid_ids} for {severity} issue {issue_id}: "
                f"none of the supplied receipts are linked to affected_ids={sorted(affected)} or '{issue_id}'. "
                "Link evidence to the target claim/issue first, or record EXECUTION_COMPLETED stage."
            )

        # Independence, verification authority & non-vacuity check for critical issues (RES-201 / RES-202)
        if severity == "critical":
            has_human_or_ext = any(
                j.get("actor_type") in ("HUMAN_SIGNED", "EXTERNAL_REVIEWED") for j in matched_jdg
            )
            has_verified_non_receipt_ev = False
            for ev in matched_ev:
                if ev.get("evidence_class") == "run_receipt":
                    continue
                auth = ev.get("verification_authority", "")
                reviewer = (ev.get("independence") or {}).get("reviewer", "none")
                # RES-201: Self-asserted MCP/proposed evidence without verification authority cannot close critical issues
                if auth in ("MACHINE_CHECKED", "INDEPENDENTLY_CHECKED", "HUMAN_ACCEPTED", "EXTERNAL_REVIEWED") or (
                    auth == "" and reviewer not in ("none", "unknown", "")
                ) or (
                    ev.get("evidence_class") in ("analytical_proof", "human_signoff", "external_review")
                    and auth not in ("PROPOSED",)
                    and ev.get("verification_method", "") != "mcp_self_asserted"
                ):
                    has_verified_non_receipt_ev = True
                    break

            has_grounded_or_independent_receipt = False
            for ev in matched_ev:
                if ev.get("evidence_class") != "run_receipt":
                    continue
                ind = ev.get("independence", {}) or {}
                meta = ev.get("metadata", {}) or {}
                has_inputs = bool(meta.get("input_digests")) or bool(meta.get("input_artifact_ids"))
                has_missing = bool(meta.get("missing_inputs")) or bool(meta.get("missing_outputs"))
                is_independent = (
                    ind.get("implementation") not in ("same_codebase", "unknown", "")
                    or ind.get("reviewer") not in ("machine_runner", "none", "")
                )
                if (has_inputs or is_independent) and not has_missing:
                    has_grounded_or_independent_receipt = True
                    break

            if not (has_human_or_ext or has_verified_non_receipt_ev or has_grounded_or_independent_receipt):
                raise ValueError(
                    f"Critical issue {issue_id} cannot be marked SCIENTIFIC_ISSUE_RESOLVED solely by "
                    "self-asserted or ungrounded same-codebase evidence without verified authority, "
                    "declared input artifacts, or independent/human verification. Record stage='EXECUTION_COMPLETED' "
                    "instead, or supply grounded inputs / independent verification / HUMAN_SIGNED judgment."
                )

        return valid_ids, matched_ev, matched_jdg

    def advance_issue_stage(
        self,
        project_id: str,
        issue_id: str,
        *,
        stage: str,
        receipt_ids: List[str],
        actor: str,
        actor_type: str = "MACHINE_VERIFIED",
        note: str = "",
    ) -> Dict[str, Any]:
        """Advance an Issue through 3-tier resolution stages without premature closure (RES-103).

        Stages:
        - ``EXECUTION_COMPLETED``: command executed (PASS receipt exists), issue stays OPEN/REOPENED.
        - ``EVIDENCE_ACCEPTED``: valid PASS evidence is linked to target claim/issue, issue stays OPEN/REOPENED.
        - ``SCIENTIFIC_ISSUE_RESOLVED``: delegates to ``close_issue()`` and sets status=RESOLVED.
        """
        if stage == "SCIENTIFIC_ISSUE_RESOLVED":
            return self.close_issue(
                project_id,
                issue_id,
                receipt_ids=receipt_ids,
                closed_by=actor,
                actor_type=actor_type,
                note=note,
            )
        if stage not in ("EXECUTION_COMPLETED", "EVIDENCE_ACCEPTED"):
            raise ValueError(
                f"Invalid intermediate stage '{stage}'. Use EXECUTION_COMPLETED, EVIDENCE_ACCEPTED, or SCIENTIFIC_ISSUE_RESOLVED."
            )
        issue = self.get_primitive(project_id, "issue", issue_id)
        if issue is None:
            raise KeyError(f"Unknown issue: {issue_id}")
        valid_receipts, _, _ = self._validate_issue_receipts(
            project_id,
            issue,
            receipt_ids,
            require_scientific_resolution=(stage == "EVIDENCE_ACCEPTED"),
        )
        updated = dict(issue)
        updated["closure_receipt_ids"] = list(
            dict.fromkeys(list(issue.get("closure_receipt_ids", [])) + valid_receipts)
        )
        updated["resolution_stage"] = stage
        updated["updated_at"] = utc_now_iso()
        if note:
            updated["description"] = (updated.get("description", "") + f"\n[{stage}] {note}").strip()
        saved = self.put_primitive("issue", updated)
        self._append_event(
            project_id,
            "issue_stage_advanced",
            {"issue_id": issue_id, "stage": stage, "receipt_ids": valid_receipts, "actor": actor},
        )
        return saved

    def close_issue(
        self,
        project_id: str,
        issue_id: str,
        *,
        receipt_ids: List[str],
        closed_by: str,
        actor_type: str = "MACHINE_VERIFIED",
        note: str = "",
        satisfied_criteria: Optional[List[str]] = None,
        criteria_evidence_map: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Resolve an Issue (SCIENTIFIC_ISSUE_RESOLVED) with strict validity, relevance, criteria & independence checks."""
        issue = self.get_primitive(project_id, "issue", issue_id)
        if issue is None:
            raise KeyError(f"Unknown issue: {issue_id}")
        valid_receipts, _, _ = self._validate_issue_receipts(
            project_id,
            issue,
            receipt_ids,
            require_scientific_resolution=True,
        )

        # RES-202 & RES-304: Item-by-item closure_criteria evidence binding (no bare self-declared strings on critical/major)
        declared_criteria = [c for c in issue.get("closure_criteria", []) if str(c).strip()]
        cem = dict(criteria_evidence_map or {})
        sat = list(satisfied_criteria or [])
        severity = issue.get("severity", "major")
        if declared_criteria:
            for crit, ev_id in cem.items():
                if ev_id not in valid_receipts:
                    raise ValueError(
                        f"criteria_evidence_map maps '{crit}' to '{ev_id}' which is not in validated receipt_ids={valid_receipts}."
                    )
                if crit not in sat:
                    sat.append(crit)
            if severity in ("critical", "major"):
                unbound_criteria = [c for c in declared_criteria if c not in cem]
                if unbound_criteria:
                    raise ValueError(
                        f"Cannot resolve {severity} issue {issue_id}: closure_criteria={unbound_criteria} "
                        "lack explicit evidence binding in criteria_evidence_map (RES-304). "
                        "Self-declared satisfied_criteria strings alone cannot close critical/major issues."
                    )
            missing_criteria = [c for c in declared_criteria if c not in sat]
            if missing_criteria:
                raise ValueError(
                    f"Cannot resolve issue {issue_id}: unmet closure_criteria={missing_criteria}. "
                    "Account for every criterion via criteria_evidence_map."
                )

        updated = dict(issue)
        updated["closure_receipt_ids"] = list(
            dict.fromkeys(list(issue.get("closure_receipt_ids", [])) + valid_receipts)
        )
        updated["satisfied_criteria"] = list(dict.fromkeys(list(issue.get("satisfied_criteria", [])) + sat))
        merged_cem = dict(issue.get("criteria_evidence_map", {}))
        merged_cem.update(cem)
        updated["criteria_evidence_map"] = merged_cem
        updated["status"] = "RESOLVED"
        updated["resolution_stage"] = "SCIENTIFIC_ISSUE_RESOLVED"
        updated["updated_at"] = utc_now_iso()
        if note:
            updated["description"] = (updated.get("description", "") + f"\n[Resolution] {note}").strip()
        saved = self.put_primitive("issue", updated)
        self._append_event(
            project_id,
            "issue_resolved",
            {
                "issue_id": issue_id,
                "receipt_ids": valid_receipts,
                "satisfied_criteria": updated["satisfied_criteria"],
                "closed_by": closed_by,
                "actor_type": actor_type,
                "resolution_stage": "SCIENTIFIC_ISSUE_RESOLVED",
            },
        )
        return saved

    def propose_human_judgment(
        self,
        project_id: str,
        *,
        proposed_by: str,
        decision_type: str,
        summary: str,
        rationale: str = "",
        target_ids: Optional[List[str]] = None,
        issue_scope: Optional[List[str]] = None,
        human_contribution_level: str = "N/A",
        confirmation_channel: str = "mcp_agent",
    ) -> Dict[str, Any]:
        """Create a PENDING_HUMAN_APPROVAL proposal (safe for Agent/MCP submission; RES-105)."""
        j = Judgment(
            id=make_id("JDG"),
            project_id=project_id,
            actor_type="AI_PROPOSED",
            actor_name=proposed_by,
            decision_type=decision_type,
            summary=summary,
            rationale=rationale,
            target_ids=list(target_ids or []),
            issue_scope=list(issue_scope or []),
            outcome="PENDING_HUMAN_APPROVAL",
            human_contribution_level=human_contribution_level,
            confirmation_channel=confirmation_channel,
        )
        saved = self.put_primitive("judgment", j.to_dict(), caller_channel="trusted_kernel")
        self._append_event(
            project_id,
            "human_judgment_proposed",
            {"judgment_id": saved["id"], "decision_type": decision_type, "proposed_by": proposed_by},
        )
        return saved

    def record_human_signoff(
        self,
        project_id: str,
        *,
        actor_name: str,
        summary: str,
        decision_type: str = "signoff",
        rationale: str = "",
        manuscript_ids: Optional[List[str]] = None,
        claim_ids: Optional[List[str]] = None,
        issue_scope: Optional[List[str]] = None,
        human_contribution_level: str = "H4",
        confirmation_channel: str = "human_signoff_entry",
        approval_receipt: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Independent human signoff bound to exact manuscript SHA-256 & claim versions (RES-105/106)."""
        if not isinstance(approval_receipt, dict):
            raise PermissionError(
                "Human signoff requires an external signed approval receipt; TTY, --confirm-human and environment variables are not authority."
            )
        if not actor_name.strip():
            raise ValueError("Human signoff requires a non-empty actor_name.")

        artifacts = self.get_latest_map(project_id, "artifact")
        claims = self.get_latest_map(project_id, "claim")
        issues = self.get_latest_map(project_id, "issue")

        if manuscript_ids is not None:
            selected_ms = []
            for aid in manuscript_ids:
                if aid not in artifacts:
                    raise KeyError(f"Unknown artifact ID for signoff: {aid}")
                selected_ms.append(artifacts[aid])
        else:
            selected_ms = [
                a
                for a in artifacts.values()
                if a.get("role") == "manuscript" and a.get("lifecycle_scope", "active") == "active"
            ]

        artifact_hashes: List[str] = []
        target_versions: Dict[str, Any] = {}
        target_ids: List[str] = []

        for art in sorted(selected_ms, key=lambda x: x["id"]):
            artifact_hashes.append(art["sha256"])
            target_ids.append(art["sha256"])
            target_versions[art["id"]] = {
                "version": int(art.get("version", 1)),
                "sha256": art["sha256"],
                "rel_path": art.get("rel_path", ""),
            }

        selected_claim_ids = (
            list(claim_ids)
            if claim_ids is not None
            else sorted(
                cid
                for cid, c in claims.items()
                if c.get("lifecycle_scope", "active") == "active"
            )
        )
        for cid in selected_claim_ids:
            if cid not in claims:
                raise KeyError(f"Unknown claim ID for signoff: {cid}")
            target_ids.append(cid)
            target_versions[cid] = int(claims[cid].get("version", 1))

        resolved_issue_scope = (
            list(issue_scope)
            if issue_scope is not None
            else sorted(iid for iid, iss in issues.items() if iss.get("status") in ("OPEN", "REOPENED", "RESOLVED"))
        )

        from .human_auth import verify_human_approval_receipt

        verify_human_approval_receipt(
            approval_receipt,
            project_id=project_id,
            target_versions=target_versions,
            artifact_hashes=artifact_hashes,
            issue_scope=resolved_issue_scope,
            decision_type=decision_type,
            actor_name=actor_name,
            human_contribution_level=human_contribution_level,
        )
        approval_receipt_sha256 = hashlib.sha256(
            json.dumps({k: v for k, v in approval_receipt.items() if k != "signature_hex"}, sort_keys=True).encode("utf-8")
        ).hexdigest()

        j = Judgment(
            id=make_id("JDG"),
            project_id=project_id,
            actor_type="HUMAN_SIGNED",
            actor_name=actor_name.strip(),
            decision_type=decision_type,
            summary=summary,
            rationale=rationale,
            target_ids=list(dict.fromkeys(target_ids)),
            target_versions=target_versions,
            artifact_hashes=list(dict.fromkeys(artifact_hashes)),
            issue_scope=resolved_issue_scope,
            approval_receipt_sha256=approval_receipt_sha256,
            outcome="APPROVED",
            human_contribution_level=human_contribution_level,
            confirmation_channel="verified_human_receipt",
        )
        payload = j.to_dict()
        payload["approval_receipt"] = dict(approval_receipt)
        saved = self.put_primitive("judgment", payload, caller_channel="verified_human_receipt")
        from .claim_trust import ClaimTransitionError

        for cid in selected_claim_ids:
            try:
                current_claim = self.get_primitive(project_id, "claim", cid)
                if current_claim is not None and current_claim.get("status") in ("PROPOSED", "OBSERVED", "SUPPORTED", "CONTESTED"):
                    self.transition_claim_status(project_id, cid, "VERIFIED", note=f"Approved by {saved['id']}")
            except ClaimTransitionError:
                pass
        self._append_event(
            project_id,
            "human_signoff_recorded",
            {
                "judgment_id": saved["id"],
                "actor_name": saved["actor_name"],
                "confirmation_channel": confirmation_channel,
                "artifact_hashes": saved["artifact_hashes"],
            },
        )
        return saved

    def approve_pending_judgment(
        self,
        project_id: str,
        proposal_id: str,
        *,
        actor_name: str,
        rationale: str = "",
        human_contribution_level: str = "H3",
        confirmation_channel: str = "cli_confirmed",
        approval_receipt: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Convert a PENDING_HUMAN_APPROVAL proposal into a version-bound HUMAN_SIGNED judgment."""
        prop = self.get_primitive(project_id, "judgment", proposal_id)
        if prop is None:
            raise KeyError(f"Unknown judgment proposal: {proposal_id}")
        if prop.get("outcome") != "PENDING_HUMAN_APPROVAL":
            raise ValueError(
                f"Judgment {proposal_id} is '{prop.get('outcome')}', not PENDING_HUMAN_APPROVAL."
            )
        claims = self.get_latest_map(project_id, "claim")
        claim_targets = [tid for tid in prop.get("target_ids", []) if tid in claims]
        return self.record_human_signoff(
            project_id,
            actor_name=actor_name,
            summary=prop["summary"],
            decision_type=prop["decision_type"],
            rationale=rationale or prop.get("rationale", ""),
            claim_ids=claim_targets if claim_targets else None,
            issue_scope=prop.get("issue_scope") or None,
            human_contribution_level=(
                human_contribution_level
                if human_contribution_level != "N/A"
                else prop.get("human_contribution_level", "H3")
            ),
            confirmation_channel=confirmation_channel,
            approval_receipt=approval_receipt,
        )
