# Resovo Product Charter V3.0 (Frozen Implementation Spec)

**Product:** `resovo.` — A personal research lab powered by AI agents  
**Track:** OVO Lab Founder Self-Use Track (Host-First · Local-First)  
**Version:** V3.0 Charter / V1.1 Implementation (`1.1.0`)

## 1. Core Positioning

Resovo is **not** a general AI Scientist or a heavy research ERP. It is a thin deterministic research kernel paired with host-native Agentic Research Skills so stronger foundation models lift Resovo like a boat instead of submerging it like a wooden piling.

- **Human Researcher owns:** Worthiness judgment, domain intuition, constitution approval, scientific accountability.
- **Host Agent owns:** Literature synthesis, formal derivations, coding, counterexample search, drafting, multi-step execution inside Research Episodes.
- **Resovo Kernel owns:** Versioned state (7 typed primitives), passive disk sync & typed dependency invalidation, L2 execution receipts, and L1–L4 graded release gates.

## 2. Seven Typed Primitives

| Primitive | Schema | Key Invariant |
|---|---|---|
| `Constitution` | `resovo.constitution/1` | Frozen by default; amendments require `HUMAN_SIGNED` approval |
| `Artifact` | `resovo.artifact/1` | Relative path + SHA-256 + monotonic version; drift triggers sync invalidation |
| `Claim` | `resovo.claim/1` | Typed lifecycle (`observation/question/opportunity/hypothesis/assumption/theorem/empirical/engineering/boundary/disclosure_claim`) |
| `Evidence` | `resovo.evidence/1` | Multi-axis `evidence_class`, `verification_status` (OVO check-level), `independence`, `limitations` |
| `Link` | `resovo.link/1` | Typed propagation: only `depends_on/computed_from/verified_against` auto-expire; `related_to` never cascades |
| `Issue` | `resovo.issue/1` | Critical/major issues cannot close without registered Evidence/Judgment receipt IDs |
| `Judgment` | `resovo.judgment/1` | Strict separation across `AI_PROPOSED`, `MACHINE_VERIFIED`, `HUMAN_SIGNED`, `EXTERNAL_REVIEWED` |

## 3. Four Kernel Services

1. **Versioned State & Passive Sync (`resovo sync`)**: Never trust agents to remember every file edit; scan disk hashes and propagate invalidation automatically.
2. **Typed Dependency Invalidation**: Propagate `EXPIRED` across deterministic invalidating links, surface `inferred_semantic` candidates for verification, and automatically reopen affected `RESOLVED` issues.
3. **Execution Receipts (`resovo receipt run`)**: Record real command, exit code, runtime, stdout/stderr digests, and input/output file hashes within explicit L2 trust boundaries.
4. **Graded Release Gate (`resovo gate`)**: Evaluate L1–L4 across four scopes (`draft`, `research_accepted`, `review_ready`, `submission_ready`), allowing honest `UNKNOWN` while blocking unsupported over-claiming and missing AI disclosures.

## 4. OVO Family Interop

- Shares OVO Lab canonical verdict vocabulary (`ovo_acceptance.verdicts` bridge with zero-dep fallback) and `ovo.capability-usage/1` telemetry.
- Exports `resovo.scientific-fact-pack/1` with mandatory `scope`, `conditions`, `evidence_classes`, and `limitations` for downstream content tools (e.g., Folovo).
- Maintains zero direct Python imports across sibling OVO product repositories.

## Evidence Boundaries

- This charter defines product architecture and V1.1 contracts; capability claims remain gated by automated negative integrity tests and real research trials.
- Cross-product handoff contracts reduce misrepresentation risk but do not replace downstream editorial checks.
- Future model upgrades may retire Skill heuristics while preserving the underlying Research Workspace assets.
