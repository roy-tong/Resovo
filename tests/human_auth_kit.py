"""Test-only external signer and trust store for receipt-bound human judgments."""
from __future__ import annotations

import atexit
import json
import tempfile
from contextlib import contextmanager
import functools
from pathlib import Path
from unittest import mock

from resovo.human_auth import (
    issue_human_approval_receipt,
    public_key_from_seed,
)
from resovo.provenance import SUBSTANTIVE_ORIGINAL_KINDS
from resovo import human_auth

_TMP = tempfile.TemporaryDirectory()
atexit.register(_TMP.cleanup)
ROOT = Path(_TMP.name)
TRUST = ROOT / "trust.json"
SEED = bytes(range(1, 33))
PUB = public_key_from_seed(SEED).hex()
TRUST.write_text(json.dumps({"authorities": {PUB: {"label": "external-test-owner"}}}), encoding="utf-8")
_ORIGINAL = human_auth._require_external_trust_store
_PATCH = mock.patch("resovo.human_auth._require_external_trust_store", side_effect=lambda path=None: TRUST)
_PATCH.start()
atexit.register(_PATCH.stop)


def signoff_receipt(
    store,
    project_id: str,
    actor_name: str = "Roy.Tong",
    decision_type: str = "signoff",
    summary: str = "Signed",
    manuscript_ids=None,
    claim_ids=None,
    issue_scope=None,
    human_contribution_level: str = "H4",
):
    artifacts = store.get_latest_map(project_id, "artifact")
    claims = store.get_latest_map(project_id, "claim")
    issues = store.get_latest_map(project_id, "issue")
    if manuscript_ids is None:
        selected = [a for a in artifacts.values() if a.get("role") == "manuscript" and a.get("lifecycle_scope", "active") == "active"]
    else:
        selected = [artifacts[a] for a in manuscript_ids]
    selected.sort(key=lambda a: a["id"])
    hashes = [a["sha256"] for a in selected]
    target_ids = [a["sha256"] for a in selected]
    versions = {a["id"]: {"version": int(a.get("version", 1)), "sha256": a["sha256"], "rel_path": a.get("rel_path", "")} for a in selected}
    cids = list(claim_ids) if claim_ids is not None else sorted(k for k, c in claims.items() if c.get("lifecycle_scope", "active") == "active")
    for cid in cids:
        target_ids.append(cid)
        versions[cid] = int(claims[cid].get("version", 1))
    scope = list(issue_scope) if issue_scope is not None else sorted(i for i, row in issues.items() if row.get("status") in ("OPEN", "REOPENED", "RESOLVED"))
    return issue_human_approval_receipt(
        SEED, actor_name=actor_name, decision_type=decision_type, project_id=project_id,
        target_versions=versions, artifact_hashes=sorted(set(hashes)), issue_scope=sorted(set(scope)),
        human_contribution_level=human_contribution_level,
    )


def signoff(store, project_id: str, **kwargs):
    receipt = signoff_receipt(
        store, project_id,
        actor_name=kwargs.get("actor_name", "Roy.Tong"),
        decision_type=kwargs.get("decision_type", "signoff"),
        summary=kwargs.get("summary", "Signed"),
        manuscript_ids=kwargs.get("manuscript_ids"),
        claim_ids=kwargs.get("claim_ids"),
        issue_scope=kwargs.get("issue_scope"),
        human_contribution_level=kwargs.get("human_contribution_level", "H4"),
    )
    return store.record_human_signoff(project_id, approval_receipt=receipt, **kwargs)


def approve_pending(store, project_id: str, proposal_id: str, **kwargs):
    prop = store.get_primitive(project_id, "judgment", proposal_id)
    claims = store.get_latest_map(project_id, "claim")
    cids = [t for t in prop.get("target_ids", []) if t in claims]
    level = kwargs.get("human_contribution_level", "H3")
    if level == "N/A":
        level = prop.get("human_contribution_level", "H3")
    receipt = signoff_receipt(
        store, project_id, actor_name=kwargs.get("actor_name", "Roy.Tong"),
        decision_type=prop["decision_type"], manuscript_ids=None, claim_ids=cids if cids else None,
        issue_scope=prop.get("issue_scope") or None, human_contribution_level=level,
    )
    return store.approve_pending_judgment(project_id, proposal_id, approval_receipt=receipt, **kwargs)


def contribution_receipt(store, project_id: str, **kwargs):
    contributor_name = kwargs.get("contributor_name", "Roy.Tong")
    kind = kwargs.get("contribution_kind", "problem_discovery")
    level = kwargs.get("human_contribution_level", "N/A")
    if level == "N/A":
        level = "H3" if kind in SUBSTANTIVE_ORIGINAL_KINDS else "H2"
    ev_map = store.get_latest_map(project_id, "evidence")
    art_map = store.get_latest_map(project_id, "artifact")
    claim_map = store.get_latest_map(project_id, "claim")
    bound_ev = list(kwargs.get("source_evidence_ids") or [])
    bound_art = list(kwargs.get("artifact_refs") or [])
    hashes = [art_map[a]["sha256"] for a in bound_art]
    versions = {"contribution_kind": kind, "source_evidence_ids": bound_ev, "artifact_refs": bound_art}
    for tid in kwargs.get("target_ids") or []:
        if tid in claim_map:
            versions[tid] = int(claim_map[tid].get("version", 1))
        elif tid in art_map:
            versions[tid] = {"version": int(art_map[tid].get("version", 1)), "sha256": art_map[tid]["sha256"]}
            hashes.append(art_map[tid]["sha256"])
    return issue_human_approval_receipt(
        SEED, actor_name=contributor_name, decision_type="contribution_attestation", project_id=project_id,
        target_versions=versions, artifact_hashes=sorted(set(hashes)), issue_scope=[], human_contribution_level=level,
    )


@contextmanager
def auto_human_signer():
    """Only for legacy positive-path tests; negative security tests must call the API directly."""
    from resovo.store import ResearchStore
    from resovo import provenance, store_governance

    original_put = ResearchStore.put_primitive
    original_sign = ResearchStore.record_human_signoff
    original_approve = ResearchStore.approve_pending_judgment
    original_contrib = provenance.record_contribution_step

    def auto_put(self, kind, record, **kwargs):
        record = dict(record)
        if (
            kind == "judgment" and record.get("actor_type") == "HUMAN_SIGNED"
            and record.get("outcome") != "PENDING_HUMAN_APPROVAL"
            and record.get("decision_type") != "constitution_amendment"
            and "approval_receipt" not in record
        ):
            receipt = issue_human_approval_receipt(
                SEED, actor_name=record.get("actor_name") or "Researcher",
                decision_type=record.get("decision_type") or "signoff", project_id=record["project_id"],
                target_versions=record.get("target_versions") or {}, artifact_hashes=record.get("artifact_hashes") or [],
                issue_scope=record.get("issue_scope") or [], human_contribution_level=record.get("human_contribution_level") or "H3",
            )
            record["approval_receipt"] = receipt
        return original_put(self, kind, record, **kwargs)

    def auto_sign(self, project_id, **kwargs):
        import os
        if not kwargs.get("approval_receipt") and not os.environ.get("RESOVO_AGENT_MODE"):
            kwargs["approval_receipt"] = signoff_receipt(
                self, project_id,
                actor_name=kwargs.get("actor_name", "Roy.Tong"),
                decision_type=kwargs.get("decision_type", "signoff"),
                manuscript_ids=kwargs.get("manuscript_ids"), claim_ids=kwargs.get("claim_ids"),
                issue_scope=kwargs.get("issue_scope"), human_contribution_level=kwargs.get("human_contribution_level", "H4"),
            )
        return original_sign(self, project_id, **kwargs)

    def auto_approve(self, project_id, proposal_id, **kwargs):
        if not kwargs.get("approval_receipt"):
            prop = self.get_primitive(project_id, "judgment", proposal_id)
            claims = self.get_latest_map(project_id, "claim")
            cids = [t for t in prop.get("target_ids", []) if t in claims]
            level = kwargs.get("human_contribution_level", "H3")
            receipt = signoff_receipt(
                self, project_id, actor_name=kwargs.get("actor_name", "Roy.Tong"),
                decision_type=prop["decision_type"], claim_ids=cids if cids else None,
                issue_scope=prop.get("issue_scope") or None,
                human_contribution_level=level if level != "N/A" else prop.get("human_contribution_level", "H3"),
            )
            kwargs["approval_receipt"] = receipt
        return original_approve(self, project_id, proposal_id, **kwargs)

    def auto_contrib(store, project_id, **kwargs):
        if kwargs.get("contributor_type") == "HUMAN_SIGNED" and not kwargs.get("approval_receipt"):
            kwargs["approval_receipt"] = contribution_receipt(store, project_id, **kwargs)
        return original_contrib(store, project_id, **kwargs)

    import sys
    refs = []
    for module in list(sys.modules.values()):
        if module is None or not getattr(module, "__file__", None):
            continue
        if not (getattr(module, "__name__", "").startswith("resovo") or getattr(module, "__name__", "").startswith("test_")):
            continue
        for name in ("record_contribution_step",):
            if getattr(module, name, None) is original_contrib:
                refs.append((module, name))
                setattr(module, name, auto_contrib)
    try:
        with mock.patch.object(ResearchStore, "put_primitive", auto_put), \
                mock.patch.object(ResearchStore, "record_human_signoff", auto_sign), \
                mock.patch.object(ResearchStore, "approve_pending_judgment", auto_approve), \
                mock.patch.object(provenance, "record_contribution_step", auto_contrib):
            yield
    finally:
        for module, name in refs:
            setattr(module, name, original_contrib)


def with_auto_signer(func):
    @functools.wraps(func)
    def wrapped(*args, **kwargs):
        with auto_human_signer():
            return func(*args, **kwargs)
    return wrapped
