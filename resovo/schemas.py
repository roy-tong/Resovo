"""Typed 7-primitive domain contracts for Resovo.

All primitives carry explicit schema versions, UTC timestamps, provenance
capture status, and strict type/lifecycle validation so Resovo preserves
scientific semantics without collapsing distinct objects into untyped JSON.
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
SCHEMA_FACT_PACK = "resovo.scientific-fact-pack/1"
SCHEMA_GATE_REPORT = "resovo.gate-report/1"

CAPTURE_STATUSES = ("CAPTURED", "UNCAPTURED_LEGACY", "RECONSTRUCTED")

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

ISSUE_SEVERITIES = ("critical", "major", "minor")
ISSUE_STATUSES = ("OPEN", "REOPENED", "RESOLVED", "WONT_FIX")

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
)

CONTRIBUTION_LEVELS = ("H1", "H2", "H3", "H4", "N/A")

EPISODE_INTENTS = ("discover", "advance", "challenge", "deliver")
EPISODE_STATUSES = ("ACTIVE", "PAUSED", "COMPLETED", "STOPPED", "FAILED")

GATE_SCOPES = ("draft", "research_accepted", "review_ready", "submission_ready")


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
    occurred_at: str = field(default_factory=utc_now_iso)
    recorded_at: str = field(default_factory=utc_now_iso)
    metadata: Dict[str, Any] = field(default_factory=dict)
    schema: str = SCHEMA_ARTIFACT

    def validate(self) -> None:
        if self.capture_status not in CAPTURE_STATUSES:
            raise ValueError(f"Invalid capture_status: {self.capture_status}")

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
    objective_ref: str = ""
    origin_actor: str = "AI_PROPOSED"
    capture_status: str = "CAPTURED"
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
        if self.capture_status not in CAPTURE_STATUSES:
            raise ValueError(f"Invalid capture_status: {self.capture_status}")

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
    closure_receipt_ids: List[str] = field(default_factory=list)
    status: str = "OPEN"
    raised_by: str = "AI_PROPOSED"
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    schema: str = SCHEMA_ISSUE

    def validate(self) -> None:
        if self.issue_type not in ISSUE_TYPES:
            raise ValueError(f"Invalid issue_type: {self.issue_type}")
        if self.severity not in ISSUE_SEVERITIES:
            raise ValueError(f"Invalid severity: {self.severity}")
        if self.status not in ISSUE_STATUSES:
            raise ValueError(f"Invalid issue status: {self.status}")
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
    outcome: str = "RECORDED"
    human_contribution_level: str = "N/A"
    capture_status: str = "CAPTURED"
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
        if self.actor_type in ("HUMAN_SIGNED", "EXTERNAL_REVIEWED") and not self.actor_name.strip():
            raise ValueError("HUMAN_SIGNED / EXTERNAL_REVIEWED requires non-empty actor_name")

    def to_dict(self) -> Dict[str, Any]:
        self.validate()
        return asdict(self)


@dataclass
class ResearchEpisode:
    id: str
    project_id: str
    intent: str
    goal: str
    success_conditions: List[str] = field(default_factory=list)
    budget: Dict[str, int] = field(
        default_factory=lambda: {"literature_searches": 20, "experiment_runs": 10}
    )
    usage: Dict[str, int] = field(
        default_factory=lambda: {"literature_searches": 0, "experiment_runs": 0}
    )
    permissions: Dict[str, bool] = field(
        default_factory=lambda: {
            "read_research_workspace": True,
            "create_artifacts": True,
            "modify_manuscript": False,
            "modify_constitution": False,
            "approve_human_decision": False,
            "publish": False,
        }
    )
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
