"""Typed 7-primitive domain contracts & unified validation for Resovo.

All primitives carry explicit schema versions, monotonic integer versions,
UTC timestamps, provenance capture status, lifecycle isolation scopes, and
strict type/state-transition validation so Resovo preserves scientific
semantics without collapsing distinct objects into untyped JSON.
"""
from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .verdicts import CHECK_LEVEL

SCHEMA_CONSTITUTION = "resovo.constitution/1"
SCHEMA_ARTIFACT = "resovo.artifact/1"
SCHEMA_CLAIM = "resovo.claim/1"
SCHEMA_EVIDENCE = "resovo.evidence/1"
SCHEMA_LINK = "resovo.link/1"
SCHEMA_ISSUE = "resovo.issue/1"
SCHEMA_JUDGMENT = "resovo.judgment/1"
SCHEMA_EPISODE = "resovo.episode/1"
SCHEMA_CHECKPOINT = "resovo.checkpoint/1"
SCHEMA_FACT_PACK = "resovo.scientific-fact-pack/1"
SCHEMA_FACT_PACK_V2 = "resovo.scientific-fact-pack/2"
SCHEMA_GATE_REPORT = "resovo.gate-report/1"
SCHEMA_RESEARCH_MEMORY = "resovo.research-memory/1"
SCHEMA_SESSION_HANDOFF = "resovo.session-handoff/1"

CAPTURE_STATUSES = ("CAPTURED", "UNCAPTURED_LEGACY", "RECONSTRUCTED")

LIFECYCLE_SCOPES = (
    "active",
    "exploratory",
    "rejected_history",
    "superseded",
)

CLAIM_TYPES = (
    "observation",
    "question",
    "opportunity",
    "hypothesis",
    "assumption",
    "theorem",
    "empirical",
    "engineering",
    "boundary",
    "disclosure_claim",
)

CLAIM_STATUSES = (
    "PROPOSED",
    "OBSERVED",
    "SUPPORTED",
    "VERIFIED",
    "CONTESTED",
    "REFUTED",
    "UNKNOWN",
    "EXPIRED",
)

EVIDENCE_CLASSES = (
    "primary_empirical",
    "public_archive",
    "controlled_simulation",
    "analytical_proof",
    "literature_primary",
    "run_receipt",
    "human_signoff",
    "external_review",
    "constructed_case",
)

LINK_RELATIONS = (
    "depends_on",
    "computed_from",
    "verified_against",
    "supported_by",
    "contradicted_by",
    "aligned_with",
    "contributed_by",
    "related_to",
)

INVALIDATING_RELATIONS = ("depends_on", "computed_from", "verified_against")

LINK_CONFIDENCES = (
    "registered_deterministic",
    "inferred_semantic",
    "unknown_scope",
)

ISSUE_TYPES = (
    "review_defect",
    "novelty_challenge",
    "drift_alert",
    "verification_debt",
    "disclosure_mismatch",
    "reference_gap",
    "counterexample",
)

DRIFT_TYPES = (
    "problem_drift",
    "objective_drift",
    "theory_drift",
    "evidence_drift",
    "method_drift",
    "publication_drift",
    "portfolio_drift",
)

ISSUE_SEVERITIES = ("critical", "major", "minor")
ISSUE_STATUSES = ("OPEN", "REOPENED", "RESOLVED", "WONT_FIX")
ISSUE_RESOLUTION_STAGES = (
    "NONE",
    "EXECUTION_COMPLETED",
    "EVIDENCE_ACCEPTED",
    "SCIENTIFIC_ISSUE_RESOLVED",
)

VERIFICATION_AUTHORITIES = (
    "",
    "PROPOSED",
    "EVIDENCE_ATTACHED",
    "MACHINE_CHECKED",
    "INDEPENDENTLY_CHECKED",
    "HUMAN_ACCEPTED",
    "EXTERNAL_REVIEWED",
)

ACTOR_TYPES = (
    "AI_PROPOSED",
    "MACHINE_VERIFIED",
    "HUMAN_SIGNED",
    "EXTERNAL_REVIEWED",
)

DECISION_TYPES = (
    "go_no_go",
    "constitution_amendment",
    "author_defense",
    "claim_verification",
    "signoff",
    "issue_adjudication",
    "pivot_approval",
    "contribution_attestation",
    "human_review_note",
    "voi_calibration",
)

CONFIRMATION_CHANNELS = (
    "kernel_api",
    "mcp_agent",
    "cli_interactive",
    "cli_confirmed",
    "human_signoff_entry",
    "external_import",
    "verified_human_receipt",
)

CONTRIBUTION_LEVELS = ("H1", "H2", "H3", "H4", "N/A")

EPISODE_INTENTS = ("discover", "advance", "challenge", "deliver")
EPISODE_STATUSES = ("ACTIVE", "PAUSED", "COMPLETED", "STOPPED", "FAILED")

GATE_SCOPES = ("draft", "research_accepted", "review_ready", "submission_ready")

# Legal state-transition maps enforced by store.put_primitive() (RES-109)
CLAIM_ALLOWED_TRANSITIONS: Dict[str, tuple[str, ...]] = {
    "PROPOSED": CLAIM_STATUSES,
    "OBSERVED": ("OBSERVED", "SUPPORTED", "VERIFIED", "CONTESTED", "REFUTED", "EXPIRED", "UNKNOWN"),
    "SUPPORTED": ("SUPPORTED", "VERIFIED", "CONTESTED", "REFUTED", "EXPIRED", "UNKNOWN"),
    "VERIFIED": ("VERIFIED", "CONTESTED", "REFUTED", "EXPIRED"),
    "CONTESTED": ("CONTESTED", "SUPPORTED", "VERIFIED", "REFUTED", "EXPIRED", "UNKNOWN"),
    "REFUTED": ("REFUTED", "CONTESTED", "PROPOSED"),
    "UNKNOWN": CLAIM_STATUSES,
    "EXPIRED": CLAIM_STATUSES,
}

ISSUE_ALLOWED_TRANSITIONS: Dict[str, tuple[str, ...]] = {
    "OPEN": ("OPEN", "RESOLVED", "WONT_FIX"),
    "REOPENED": ("REOPENED", "RESOLVED", "WONT_FIX"),
    "RESOLVED": ("RESOLVED", "REOPENED"),
    "WONT_FIX": ("WONT_FIX", "REOPENED"),
}

EPISODE_ALLOWED_TRANSITIONS: Dict[str, tuple[str, ...]] = {
    "ACTIVE": ("ACTIVE", "PAUSED", "COMPLETED", "STOPPED", "FAILED"),
    "PAUSED": ("ACTIVE", "PAUSED", "COMPLETED", "STOPPED", "FAILED"),
    "COMPLETED": ("COMPLETED",),
    "STOPPED": ("STOPPED",),
    "FAILED": ("FAILED",),
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


@dataclass
class Constitution:
    project_id: str
    title: str
    research_program: str = ""
    version: int = 1
    original_motivation: List[str] = field(default_factory=list)
    scientific_objectives: List[str] = field(default_factory=list)
    non_goals: List[str] = field(default_factory=list)
    deliverables: List[str] = field(default_factory=list)
    target_venue: str = ""
    policy_refs: List[str] = field(default_factory=list)
    constraints: Dict[str, Any] = field(default_factory=dict)
    frozen: bool = True
    approved_by: str = "HUMAN_PENDING"
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    schema: str = SCHEMA_CONSTITUTION

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Artifact:
    id: str
    project_id: str
    rel_path: str
    role: str
    sha256: str
    size_bytes: int
    version: int = 1
    source_kind: str = "workspace_file"
    capture_status: str = "CAPTURED"
    lifecycle_scope: str = "active"
    occurred_at: str = field(default_factory=utc_now_iso)
    recorded_at: str = field(default_factory=utc_now_iso)
    metadata: Dict[str, Any] = field(default_factory=dict)
    schema: str = SCHEMA_ARTIFACT

    def validate(self) -> None:
        if self.capture_status not in CAPTURE_STATUSES:
            raise ValueError(f"Invalid capture_status: {self.capture_status}")
        if self.lifecycle_scope not in LIFECYCLE_SCOPES:
            raise ValueError(f"Invalid lifecycle_scope: {self.lifecycle_scope}")

    def to_dict(self) -> Dict[str, Any]:
        self.validate()
        return asdict(self)


@dataclass
class Claim:
    id: str
    project_id: str
    claim_type: str
    statement: str
    status: str = "PROPOSED"
    conditions: List[str] = field(default_factory=list)
    scope: str = ""
    limitations: List[str] = field(default_factory=list)
    manuscript_anchor: str = ""
    manuscript_id: str = ""
    objective_ref: str = ""
    origin_actor: str = "AI_PROPOSED"
    verification_authority: str = "PROPOSED"
    capture_status: str = "CAPTURED"
    lifecycle_scope: str = "active"
    version: int = 1
    occurred_at: str = field(default_factory=utc_now_iso)
    recorded_at: str = field(default_factory=utc_now_iso)
    schema: str = SCHEMA_CLAIM

    def validate(self) -> None:
        if self.claim_type not in CLAIM_TYPES:
            raise ValueError(f"Invalid claim_type: {self.claim_type}")
        if self.status not in CLAIM_STATUSES:
            raise ValueError(f"Invalid claim status: {self.status}")
        if self.origin_actor not in ACTOR_TYPES:
            raise ValueError(f"Invalid origin_actor: {self.origin_actor}")
        if self.verification_authority not in VERIFICATION_AUTHORITIES:
            raise ValueError(f"Invalid verification_authority: {self.verification_authority}")
        if self.capture_status not in CAPTURE_STATUSES:
            raise ValueError(f"Invalid capture_status: {self.capture_status}")
        if self.lifecycle_scope not in LIFECYCLE_SCOPES:
            raise ValueError(f"Invalid lifecycle_scope: {self.lifecycle_scope}")

    def to_dict(self) -> Dict[str, Any]:
        self.validate()
        return asdict(self)


@dataclass
class Evidence:
    id: str
    project_id: str
    evidence_class: str
    summary: str
    artifact_refs: List[str] = field(default_factory=list)
    verification_method: str = ""
    verification_status: str = "UNCHECKED"
    verification_scope: str = ""
    verification_authority: str = "EVIDENCE_ATTACHED"
    manuscript_id: str = ""
    independence: Dict[str, str] = field(
        default_factory=lambda: {
            "implementation": "unknown",
            "data_source": "unknown",
            "reviewer": "none",
        }
    )
    limitations: List[str] = field(default_factory=list)
    source_citation: str = ""
    capture_status: str = "CAPTURED"
    lifecycle_scope: str = "active"
    version: int = 1
    occurred_at: str = field(default_factory=utc_now_iso)
    recorded_at: str = field(default_factory=utc_now_iso)
    metadata: Dict[str, Any] = field(default_factory=dict)
    schema: str = SCHEMA_EVIDENCE

    def validate(self) -> None:
        if self.evidence_class not in EVIDENCE_CLASSES:
            raise ValueError(f"Invalid evidence_class: {self.evidence_class}")
        if self.verification_status not in CHECK_LEVEL:
            raise ValueError(
                f"Invalid verification_status (must be in {CHECK_LEVEL}): "
                f"{self.verification_status}"
            )
        if self.capture_status not in CAPTURE_STATUSES:
            raise ValueError(f"Invalid capture_status: {self.capture_status}")
        if self.lifecycle_scope not in LIFECYCLE_SCOPES:
            raise ValueError(f"Invalid lifecycle_scope: {self.lifecycle_scope}")

    def to_dict(self) -> Dict[str, Any]:
        self.validate()
        return asdict(self)


@dataclass
class Link:
    id: str
    project_id: str
    source_id: str
    target_id: str
    relation: str
    confidence: str = "registered_deterministic"
    version: int = 1
    note: str = ""
    recorded_at: str = field(default_factory=utc_now_iso)
    schema: str = SCHEMA_LINK

    def validate(self) -> None:
        if self.relation not in LINK_RELATIONS:
            raise ValueError(f"Invalid link relation: {self.relation}")
        if self.confidence not in LINK_CONFIDENCES:
            raise ValueError(f"Invalid link confidence: {self.confidence}")

    def to_dict(self) -> Dict[str, Any]:
        self.validate()
        return asdict(self)


@dataclass
class Issue:
    id: str
    project_id: str
    issue_type: str
    severity: str
    title: str
    description: str = ""
    affected_ids: List[str] = field(default_factory=list)
    closure_criteria: List[str] = field(default_factory=list)
    drift_type: str = ""
    satisfied_criteria: List[str] = field(default_factory=list)
    criteria_evidence_map: Dict[str, str] = field(default_factory=dict)
    closure_receipt_ids: List[str] = field(default_factory=list)
    status: str = "OPEN"
    resolution_stage: str = "NONE"
    raised_by: str = "AI_PROPOSED"
    version: int = 1
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    schema: str = SCHEMA_ISSUE

    def validate(self) -> None:
        if self.issue_type not in ISSUE_TYPES:
            raise ValueError(f"Invalid issue_type: {self.issue_type}")
        if self.severity not in ISSUE_SEVERITIES:
            raise ValueError(f"Invalid severity: {self.severity}")
        if self.drift_type and self.drift_type not in DRIFT_TYPES:
            raise ValueError(f"Invalid drift_type: {self.drift_type}")
        if self.status not in ISSUE_STATUSES:
            raise ValueError(f"Invalid issue status: {self.status}")
        if self.resolution_stage not in ISSUE_RESOLUTION_STAGES:
            raise ValueError(f"Invalid resolution_stage: {self.resolution_stage}")
        if self.raised_by not in ACTOR_TYPES:
            raise ValueError(f"Invalid raised_by: {self.raised_by}")

    def to_dict(self) -> Dict[str, Any]:
        self.validate()
        return asdict(self)


@dataclass
class Judgment:
    id: str
    project_id: str
    actor_type: str
    actor_name: str
    decision_type: str
    summary: str
    rationale: str = ""
    target_ids: List[str] = field(default_factory=list)
    target_versions: Dict[str, Any] = field(default_factory=dict)
    artifact_hashes: List[str] = field(default_factory=list)
    issue_scope: List[str] = field(default_factory=list)
    source_ref: str = ""
    approval_receipt_sha256: str = ""
    outcome: str = "RECORDED"
    human_contribution_level: str = "N/A"
    confirmation_channel: str = "kernel_api"
    capture_status: str = "CAPTURED"
    version: int = 1
    occurred_at: str = field(default_factory=utc_now_iso)
    recorded_at: str = field(default_factory=utc_now_iso)
    schema: str = SCHEMA_JUDGMENT

    def validate(self) -> None:
        if self.actor_type not in ACTOR_TYPES:
            raise ValueError(f"Invalid actor_type: {self.actor_type}")
        if self.decision_type not in DECISION_TYPES:
            raise ValueError(f"Invalid decision_type: {self.decision_type}")
        if self.human_contribution_level not in CONTRIBUTION_LEVELS:
            raise ValueError(
                f"Invalid human_contribution_level: {self.human_contribution_level}"
            )
        if self.capture_status not in CAPTURE_STATUSES:
            raise ValueError(f"Invalid capture_status: {self.capture_status}")
        if self.confirmation_channel not in CONFIRMATION_CHANNELS:
            raise ValueError(f"Invalid confirmation_channel: {self.confirmation_channel}")
        if self.actor_type in ("HUMAN_SIGNED", "EXTERNAL_REVIEWED") and not self.actor_name.strip():
            raise ValueError("HUMAN_SIGNED / EXTERNAL_REVIEWED requires non-empty actor_name")
        if self.actor_type == "HUMAN_SIGNED" and self.confirmation_channel == "mcp_agent":
            raise PermissionError(
                "MCP agents cannot commit HUMAN_SIGNED judgments directly; "
                "submit a proposal (outcome='PENDING_HUMAN_APPROVAL') and use `resovo signoff` / `resovo approve`."
            )

    def to_dict(self) -> Dict[str, Any]:
        self.validate()
        return asdict(self)


DEFAULT_EPISODE_BUDGET: Dict[str, int] = {
    "literature_searches": 20,
    "experiment_runs": 10,
}

DEFAULT_EPISODE_PERMISSIONS: Dict[str, bool] = {
    "read_research_workspace": True,
    "create_artifacts": True,
    "modify_manuscript": False,
    "modify_constitution": False,
    "approve_human_decision": False,
    "publish": False,
}


@dataclass
class ResearchEpisode:
    id: str
    project_id: str
    intent: str
    goal: str
    success_conditions: List[str] = field(default_factory=list)
    budget: Dict[str, int] = field(default_factory=lambda: dict(DEFAULT_EPISODE_BUDGET))
    usage: Dict[str, int] = field(
        default_factory=lambda: {"literature_searches": 0, "experiment_runs": 0}
    )
    permissions: Dict[str, bool] = field(default_factory=lambda: dict(DEFAULT_EPISODE_PERMISSIONS))
    stop_conditions: List[str] = field(
        default_factory=lambda: [
            "sufficient_evidence",
            "prior_art_found",
            "human_judgment_required",
            "budget_exhausted",
            "capability_unavailable",
        ]
    )
    status: str = "ACTIVE"
    stop_reason: str = ""
    actions: List[Dict[str, Any]] = field(default_factory=list)
    version: int = 1
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    schema: str = SCHEMA_EPISODE

    def validate(self) -> None:
        if self.intent not in EPISODE_INTENTS:
            raise ValueError(f"Invalid episode intent: {self.intent}")
        if self.status not in EPISODE_STATUSES:
            raise ValueError(f"Invalid episode status: {self.status}")

    def to_dict(self) -> Dict[str, Any]:
        self.validate()
        return asdict(self)


EXPECTED_SCHEMA_BY_KIND: Dict[str, str] = {
    "artifact": SCHEMA_ARTIFACT,
    "claim": SCHEMA_CLAIM,
    "evidence": SCHEMA_EVIDENCE,
    "link": SCHEMA_LINK,
    "issue": SCHEMA_ISSUE,
    "judgment": SCHEMA_JUDGMENT,
    "episode": SCHEMA_EPISODE,
}


def validate_primitive_record(
    kind: str,
    record: Dict[str, Any],
    prev: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Validate schema fields, enums, version monotonicity, and state transitions (RES-109).

    Returns a normalized shallow copy ready for persistence.
    """
    if kind not in EXPECTED_SCHEMA_BY_KIND:
        raise ValueError(f"Unknown primitive kind: {kind}")
    if not isinstance(record, dict):
        raise ValueError(f"Primitive record must be a dict, got {type(record).__name__}")

    rec = dict(record)
    for req in ("id", "project_id"):
        if not str(rec.get(req, "")).strip():
            raise ValueError(f"Primitive '{kind}' missing required field '{req}'.")

    expected_schema = EXPECTED_SCHEMA_BY_KIND[kind]
    if rec.get("schema") and rec["schema"] != expected_schema:
        raise ValueError(
            f"Schema mismatch for '{kind}': expected '{expected_schema}', got '{rec['schema']}'."
        )
    rec.setdefault("schema", expected_schema)

    # Normalize & validate version monotonicity
    if prev is not None:
        prev_ver = int(prev.get("version", 1))
        raw_ver = rec.get("version")
        if raw_ver is None:
            rec["version"] = prev_ver + 1
        else:
            ver_int = int(raw_ver)
            if ver_int < prev_ver:
                raise ValueError(
                    f"Version regression on {kind} '{rec['id']}': {ver_int} < previous {prev_ver}."
                )
            rec["version"] = ver_int if ver_int > prev_ver else prev_ver + 1
    else:
        rec["version"] = int(rec.get("version", 1))
        if rec["version"] < 1:
            raise ValueError(f"Version must be >= 1, got {rec['version']}.")

    # Kind-specific schema & state-transition checks
    if kind == "artifact":
        for req in ("rel_path", "role", "sha256"):
            if not str(rec.get(req, "")).strip():
                raise ValueError(f"Artifact missing required field '{req}'.")
        rec.setdefault("capture_status", "CAPTURED")
        rec.setdefault("lifecycle_scope", "active")
        if rec["capture_status"] not in CAPTURE_STATUSES:
            raise ValueError(f"Invalid capture_status: {rec['capture_status']}")
        if rec["lifecycle_scope"] not in LIFECYCLE_SCOPES:
            raise ValueError(f"Invalid lifecycle_scope: {rec['lifecycle_scope']}")

    elif kind == "claim":
        if not str(rec.get("statement", "")).strip():
            raise ValueError("Claim missing non-empty 'statement'.")
        if rec.get("claim_type") not in CLAIM_TYPES:
            raise ValueError(f"Invalid claim_type: {rec.get('claim_type')}")
        if rec.get("status") not in CLAIM_STATUSES:
            raise ValueError(f"Invalid claim status: {rec.get('status')}")
        rec.setdefault("origin_actor", "AI_PROPOSED")
        rec.setdefault("verification_authority", "PROPOSED")
        rec.setdefault("manuscript_id", "")
        rec.setdefault("capture_status", "CAPTURED")
        rec.setdefault("lifecycle_scope", "active")
        if rec["origin_actor"] not in ACTOR_TYPES:
            raise ValueError(f"Invalid origin_actor: {rec['origin_actor']}")
        if rec["verification_authority"] not in VERIFICATION_AUTHORITIES:
            raise ValueError(f"Invalid verification_authority: {rec['verification_authority']}")
        if rec["capture_status"] not in CAPTURE_STATUSES:
            raise ValueError(f"Invalid capture_status: {rec['capture_status']}")
        if rec["lifecycle_scope"] not in LIFECYCLE_SCOPES:
            raise ValueError(f"Invalid lifecycle_scope: {rec['lifecycle_scope']}")
        if prev is not None:
            prev_st = prev.get("status", "PROPOSED")
            new_st = rec["status"]
            allowed = CLAIM_ALLOWED_TRANSITIONS.get(prev_st, CLAIM_STATUSES)
            if new_st not in allowed:
                raise ValueError(
                    f"Illegal claim state transition on {rec['id']}: {prev_st} -> {new_st} "
                    f"(allowed: {allowed})."
                )

    elif kind == "evidence":
        if not str(rec.get("summary", "")).strip():
            raise ValueError("Evidence missing non-empty 'summary'.")
        if rec.get("evidence_class") not in EVIDENCE_CLASSES:
            raise ValueError(f"Invalid evidence_class: {rec.get('evidence_class')}")
        if rec.get("verification_status") not in CHECK_LEVEL:
            raise ValueError(f"Invalid verification_status: {rec.get('verification_status')}")
        rec.setdefault("capture_status", "CAPTURED")
        rec.setdefault("lifecycle_scope", "active")
        rec.setdefault("verification_authority", "EVIDENCE_ATTACHED")
        rec.setdefault("manuscript_id", "")
        if rec["verification_authority"] not in VERIFICATION_AUTHORITIES:
            raise ValueError(f"Invalid verification_authority: {rec['verification_authority']}")
        if rec["capture_status"] not in CAPTURE_STATUSES:
            raise ValueError(f"Invalid capture_status: {rec['capture_status']}")
        if rec["lifecycle_scope"] not in LIFECYCLE_SCOPES:
            raise ValueError(f"Invalid lifecycle_scope: {rec['lifecycle_scope']}")
        if prev is not None and rec["evidence_class"] == "run_receipt":
            prev_vs = prev.get("verification_status", "UNCHECKED")
            new_vs = rec["verification_status"]
            if prev_vs in ("FAIL", "EXPIRED") and new_vs == "PASS":
                raise ValueError(
                    f"Illegal run_receipt transition on {rec['id']}: {prev_vs} -> PASS. "
                    "Execute a new run receipt and mark the old receipt superseded instead."
                )

    elif kind == "link":
        for req in ("source_id", "target_id"):
            if not str(rec.get(req, "")).strip():
                raise ValueError(f"Link missing required field '{req}'.")
        if rec.get("relation") not in LINK_RELATIONS:
            raise ValueError(f"Invalid link relation: {rec.get('relation')}")
        rec.setdefault("confidence", "registered_deterministic")
        if rec["confidence"] not in LINK_CONFIDENCES:
            raise ValueError(f"Invalid link confidence: {rec['confidence']}")

    elif kind == "issue":
        if not str(rec.get("title", "")).strip():
            raise ValueError("Issue missing non-empty 'title'.")
        if rec.get("issue_type") not in ISSUE_TYPES:
            raise ValueError(f"Invalid issue_type: {rec.get('issue_type')}")
        if rec.get("severity") not in ISSUE_SEVERITIES:
            raise ValueError(f"Invalid severity: {rec.get('severity')}")
        if rec.get("status") not in ISSUE_STATUSES:
            raise ValueError(f"Invalid issue status: {rec.get('status')}")
        rec.setdefault("resolution_stage", "NONE")
        if rec["resolution_stage"] not in ISSUE_RESOLUTION_STAGES:
            raise ValueError(f"Invalid resolution_stage: {rec['resolution_stage']}")
        rec.setdefault("raised_by", "AI_PROPOSED")
        if rec["raised_by"] not in ACTOR_TYPES:
            raise ValueError(f"Invalid raised_by: {rec['raised_by']}")
        if prev is not None:
            prev_st = prev.get("status", "OPEN")
            new_st = rec["status"]
            allowed = ISSUE_ALLOWED_TRANSITIONS.get(prev_st, ISSUE_STATUSES)
            if new_st not in allowed:
                raise ValueError(
                    f"Illegal issue state transition on {rec['id']}: {prev_st} -> {new_st} "
                    f"(allowed: {allowed})."
                )

    elif kind == "judgment":
        if not str(rec.get("summary", "")).strip():
            raise ValueError("Judgment missing non-empty 'summary'.")
        if rec.get("actor_type") not in ACTOR_TYPES:
            raise ValueError(f"Invalid actor_type: {rec.get('actor_type')}")
        if rec.get("decision_type") not in DECISION_TYPES:
            raise ValueError(f"Invalid decision_type: {rec.get('decision_type')}")
        rec.setdefault("human_contribution_level", "N/A")
        if rec["human_contribution_level"] not in CONTRIBUTION_LEVELS:
            raise ValueError(f"Invalid human_contribution_level: {rec['human_contribution_level']}")
        rec.setdefault("capture_status", "CAPTURED")
        if rec["capture_status"] not in CAPTURE_STATUSES:
            raise ValueError(f"Invalid capture_status: {rec['capture_status']}")
        rec.setdefault("confirmation_channel", "kernel_api")
        if rec["confirmation_channel"] not in CONFIRMATION_CHANNELS:
            raise ValueError(f"Invalid confirmation_channel: {rec['confirmation_channel']}")
        rec.setdefault("target_versions", {})
        rec.setdefault("artifact_hashes", [])
        rec.setdefault("issue_scope", [])
        rec.setdefault("source_ref", "")
        rec.setdefault("approval_receipt_sha256", "")
        if rec["actor_type"] in ("HUMAN_SIGNED", "EXTERNAL_REVIEWED") and not str(rec.get("actor_name", "")).strip():
            raise ValueError("HUMAN_SIGNED / EXTERNAL_REVIEWED requires non-empty actor_name")
        if rec["actor_type"] == "EXTERNAL_REVIEWED" and not (
            str(rec.get("source_ref", "")).strip() or str(rec.get("rationale", "")).strip()
        ):
            raise ValueError(
                "EXTERNAL_REVIEWED requires an explicit source_ref or non-empty provenance rationale."
            )
        if rec["actor_type"] == "HUMAN_SIGNED" and rec["confirmation_channel"] == "mcp_agent":
            raise PermissionError(
                "MCP agents cannot commit HUMAN_SIGNED judgments directly; "
                "submit a proposal (outcome='PENDING_HUMAN_APPROVAL') and use `resovo signoff` / `resovo approve`."
            )

    elif kind == "episode":
        if rec.get("intent") not in EPISODE_INTENTS:
            raise ValueError(f"Invalid episode intent: {rec.get('intent')}")
        if rec.get("status") not in EPISODE_STATUSES:
            raise ValueError(f"Invalid episode status: {rec.get('status')}")
        if not str(rec.get("goal", "")).strip():
            raise ValueError("Episode missing non-empty 'goal'.")
        if prev is not None:
            prev_st = prev.get("status", "ACTIVE")
            new_st = rec["status"]
            allowed = EPISODE_ALLOWED_TRANSITIONS.get(prev_st, EPISODE_STATUSES)
            if new_st not in allowed:
                raise ValueError(
                    f"Illegal episode state transition on {rec['id']}: {prev_st} -> {new_st} "
                    f"(allowed: {allowed})."
                )

    return rec
