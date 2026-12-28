# Changelog

## 1.4.0 — 2026-12-28

### Added / Changed

- **Unified 9-Group CLI Grammar (`resovo.cli_grammar`)**: Consolidates Market Research (`market`), Scientific Continuity (`science`), Signal/Article/Deck Publishing (`publish`), Evidence Ledger (`ledger`), and Release Gate (`gate`) under concise top-level domain groups (`--help-all` for full flat command list) with 100% backward compatibility.
- **Zero-Login Evidence Readiness Audit & Hamilton Study Quota Sandbox (`resovo audit`, `resovo plan`, `resovo serve`)**: Adds strict-CSP local workbench (`:8797` with `/audit` and `/studies/new`), 5 built-in presets, exact-integer Hamilton 1–30 day pacing with power-floor fold-back, and honest boundary banners.
- **Period Decision Impact & Unversioned Evidence Quarantine (`resovo impact`)**: Quarantines unversioned period evidence and emits `resovo.decision-impact/1` for downstream Adovo recommendation withdrawal; exercises signed authority in built-in bench.

### Verification

- Full offline unit suite, signed-authority bench, and MCP tool schema checks pass; `pyproject.toml`, `resovo.__version__`, and `resovo --version` all report `1.4.0`.

## 1.3.6 — 2026-12-25

### Fixed

- Lightweight `resovo.fast_cli` console entry now resolves `--version` dynamically from installed package metadata (replacing stale hardcoded `1.3.3` string that mismatched `pyproject.toml` / `__version__`), and syncs `pyproject.toml` package version (previously left at `1.3.4`) with `resovo.__version__` `1.3.6`.

### Verification

- Offline test suites pass; `pyproject.toml`, `resovo.__version__` and `resovo --version` all report `1.3.6`.

## 1.3.5 — 2026-12-25

### Fixed

- Make `VerdictsImportBridgeTest` simulate genuinely absent `ovo_acceptance` with an explicit `sys.meta_path` import blocker so it also passes when ovo-lab is installed in the interpreter's site-packages (Family CI environment), without changing runtime import behavior.

### Verification

- Test verified in both clean environments (with `ovo-lab` installed on the `python3` PATH and without); full Resovo unit suite passes.

## 1.3.4 — 2026-12-25

### Added

- Export `resovo.scientific-fact-pack/2` schema URI and `ResearchStore.transition_claim_status` workflow with claim-trust chain checks bound to receipts and trust levels.

### Fixed

- MCP tool argument validation for requests and stricter offline fallback behavior; `verdicts` import fallback without `sys.path` mutation; package test skips 16-cell wheel matrix when `build`/`setuptools` unavailable; CLI and store packaging fixes.

### Verification

- Linux Python 3.9/3.12, Windows and macOS CI suites pass (76 local unit tests, 1 conditional skip).

## 1.3.3 — 2026-12-23

### Fixed

- Paused episodes reject delayed business writes without changing state or spending budget. Explicit CLI/MCP `resume` is required before new actions; repeated pause is idempotent and read-only status/gate queries remain available.
- MCP issue records preserve and validate all seven declared drift types, including `method_drift`.
- Token-bearing cost events without an episode receive stable, replayable run identities separated by model, allowing multi-model usage to import into Verovo without provider conflicts.

### Verification

- 71 unit/adversarial tests pass, including process-reopen pause, repeated pause, delayed write, explicit resume, drift persistence and multi-model usage export.

## 1.3.2 — 2026-12-18

### Added

- **Invalidation coverage (RES-172)**: `propagate_invalidation` lists nodes that name an impacted id without a registered link in `unregistered_dependencies` and reports `coverage.status` (`complete` / `partial`).
- **Four-axis reference verification (RES-173)**: literature evidence carries `metadata.verification_axes` (`existence`, `metadata`, `full_text`, `claim_support`); a registry lookup sets only existence/metadata and `verify_reference_primary(axes=...)` refuses a `PASS` the axes do not support.
- **Execution-usage export (CORE-175)**: `resovo economics --execution-usage FILE` writes `ovo.execution-usage/1` records (quantities only, `financialized: false`, product acceptance `pending`) for Verovo.

### Fixed

- **Episode contract required in agent mode (RES-171)**: with `RESOVO_AGENT_MODE=1` (or `RESOVO_REQUIRE_EPISODE=1`) every controlled MCP entry point and the CLI refuse to execute without an active `episode_id` before anything runs.

All notable changes to Resovo are documented in this file.

## 1.3.1 — 2026-12-17 (Auditable Study Bundles, DataCite DOI Fallback & Skill Single-Source Cleanup)

### Added & Fixed (RES-309 / RES-310 + Dogfooding Fixes)
- **Auditable Privacy-Sanitized Study Bundles (`docs/studies/`, RES-309 / RES-310)**: Published reproducible L2 dual-model pilot bundle (`docs/studies/v12-dual-model-pilot-20261217/study-scores.json`, verified via `resovo bench --study` with v1.3 exact-$t$ statistics) and cross-session continuity pilot report (`docs/studies/v13-cross-session-handoff-20261217/README.md`).
- **Automatic DataCite DOI Fallback (`resovo/literature.py`)**: Added `lookup_doi_datacite()` and automatic Crossref-404 → DataCite fallback in `lookup_doi_crossref()` (with URL-encoding), fixing real-world false negatives on LIPIcs (`10.4230/LIPIcs.*`) and arXiv (`10.48550/arXiv.*`) DOIs discovered during 4-paper dogfooding.
- **Single-Source Skill Packaging Cleanup**: Removed duplicate tracked `resovo/_skills/` copies (added to `.gitignore`); wheels continue to bundle `skills/resovo/` cleanly via `pyproject.toml` package mapping.

## 1.3.0 — 2026-12-17 (Memory Validity, Unified Authority, Causal Receipts & Statistical Rigor)

### Hardened & Added (RES-301 – RES-314)
- **Sync-First Research Memory & 3-State Receipt Reusability (`resovo/memory.py`, `skills/resovo/SKILL.md`, RES-301)**: `build_session_handoff()` now runs passive disk sync (`sync_workspace()`) BEFORE projecting memory (`Sync -> Invalidation -> Memory Projection -> Handoff`). Every L2 receipt is classified live into `REUSABLE`, `RECHECK_REQUIRED`, or `INVALIDATED` by verifying declared input/output SHA-256 digests and runtime parity; only `REUSABLE` receipts appear in `already_verified_do_not_repeat`.
- **Boundary-Aware Negative Knowledge & Precision Retrieval (`resovo/memory.py`, `resovo/cli.py`, RES-302, RES-311)**: Failure memory now classifies every failure with `failure_reason_type`, `holding_conditions`, `evidence_sources`, `transferable_scope`, `reopen_conditions`, and `blocks_future_work` so runtime, missing-data, or venue-scope mismatches do not falsely block revisiting promising hypotheses. Added item-level precision retrieval via `query_research_memory()` and `resovo memory query`.
- **Unified Proposal vs. Verification Authority Across CLI, MCP & API (`resovo/store.py`, `resovo/cli.py`, RES-303)**: Consolidated agent write-authority checks inside `store.put_primitive()` (enforced under `RESOVO_AGENT_MODE=1` and agent channels across CLI, MCP, and Python API). Closed the CLI `record judgment` bypass and hardened `_confirm_human_entry()` to block all human confirmation paths under `RESOVO_AGENT_MODE=1`.
- **Evidence-Bound Critical/Major Issue Closure Criteria (`resovo/store.py`, RES-304)**: Critical and major issues with declared `closure_criteria` can no longer be resolved with bare self-declared `satisfied_criteria` strings; every criterion must bind to a validated receipt ID in `criteria_evidence_map`.
- **Six-Arm Statistical Rigor (`resovo/bench.py`, RES-305)**: Replaced piecewise $t$-approximations with exact two-tailed 95% Student-$t$ critical values ($df=1..30$) plus Cornish-Fisher expansion ($df>30$). Separated next-model net gain ($G_B$), Boat-scaling interaction ($G_B - G_A$ tested strictly via `ci_interaction`), and CI-backed capability retirement (`ci95_high <= min_meaningful_gain`, never point estimates). Strictly separated inter-rater spread (same `task_id` + `trial_id`) from repeat-trial std (same `task_id` + `rater_id`).
- **Claim Manifest Coverage & Version-Bound Human Verification (`resovo/gate.py`, RES-306, RES-308)**: Added 4-axis coverage metrics (`claim_manifest_coverage`, `evidence_coverage`, `verification_coverage`, `human_accountability_coverage`) surfacing unregistered formal manuscript claims (`Theorem`/`Proposition`/`Lemma`/`Corollary`). Bound human derivation verifications to exact claim versions so editing a verified theorem (`v1 -> v2`) immediately invalidates stale verification coverage.
- **Causal Output Provenance on Execution Receipts (`resovo/receipt.py`, RES-307)**: Snapshots pre-run output fingerprints and classifies each declared output (`created_fresh`, `rewritten_updated`, `rewritten_deterministic_same_hash`, `stale_untouched`, `missing`), failing receipts when pre-existing files remain untouched.
- **Scientific Synthesis, VOI Calibration & Long-Horizon Custody (`skills/resovo/references/synthesis.md`, `decision-calibration.md`, `resovo/discovery.py`, RES-312 – RES-314)**: Added wheel-bundled cross-project Scientific Synthesis and post-hoc VOI Decision Calibration protocols (`record_voi_calibration`) plus long-horizon goal custody guidance in `SKILL.md`.

## 1.2.0 — 2026-12-17 (Research Memory, Discovery/VOI Skills & Paired Six-Arm Study Runner)

### Added & Fixed (RES-214 – RES-220)
- **Personal Research Memory & Failure-Route Reuse (`resovo/memory.py`, RES-219 / RES-220)**: Added 7-bucket personal research memory projection (`resovo.research-memory/1`: problem, theory, failure, experiment, literature, author, decision) and deterministic cross-session/cross-model handoff briefs (`resovo.session-handoff/1`) via `resovo memory summary|failures|handoff`. New sessions and sibling projects automatically surface already-verified L2 receipts (`already_verified_do_not_repeat`) and historical refuted/stopped dead ends (`cross_project_failure_summary`).
- **MCP Memory & Handoff Access (Zero Tool Bloat)**: Extended `resovo_status` (`include_handoff`, `include_memory`) and `resovo_portfolio_economics` (`include_cross_project_failures`, `failure_query`) while keeping the MCP surface strictly at 11 tools.
- **CLI Paired Six-Arm Study Runner (`resovo bench --study <scores.json>`, RES-214 / RES-215)**: Exposed `evaluate_six_arm_study()` directly via CLI so blind multi-model paired task scores can be evaluated reproducibly with paired 95% CIs, difficulty strata, repeat-run variance, and capability retention/retirement verdicts.
- **Host-Native Scientific Search & VOI Decision Skills (RES-217 / RES-218)**: Added wheel-bundled `skills/resovo/references/hypothesis-search.md` (competing causal mechanism search + minimum discriminating experiments grounded in failure memory) and `skills/resovo/references/voi-decision.md` (portfolio Value-of-Information task allocation with explicit stop rules), verified by `resovo skill verify`.
- **Elsevier Parenthesized DOI Extraction Fix (`resovo/literature.py`)**: Fixed `DOI_RE` discovered during live 4-paper dogfooding so DOIs containing balanced parentheses (e.g., `10.1016/0022-0531(79)90031-0`) are extracted intact instead of truncated, while still terminating cleanly on Markdown link delimiters.

## 1.1.1 — 2026-12-16 (Scientific Trust Hardening)

### Hardened & Fixed (RES-201 – RES-215)
- **Claim Proposal vs. Verification Authority Separation (RES-201)**: MCP `resovo_record` now blocks agents from self-assigning `Claim(status=VERIFIED|SUPPORTED)`, `Evidence(verification_status=PASS)`, or `Link(relation=verified_against, confidence=registered_deterministic)`. Added explicit `verification_authority` tracking (`PROPOSED`, `EVIDENCE_ATTACHED`, `MACHINE_CHECKED`, `INDEPENDENTLY_CHECKED`, `HUMAN_ACCEPTED`, `EXTERNAL_REVIEWED`).
- **Issue Closure Hardening (RES-202)**: Excluded `related_to` and `inferred_semantic` links from issue relevance checks, blocked self-asserted MCP evidence from closing critical issues, and enforced item-by-item `closure_criteria` satisfaction (`satisfied_criteria` / `criteria_evidence_map`).
- **Signoff Coverage, Whole-Manuscript Verification & Collaborative Trust Boundary (RES-203 – RES-205)**: Added deterministic `approval_receipt_sha256` on human signoffs, blocked `--confirm-human` when `RESOVO_AGENT_MODE=1`, required provenance (`source_ref` or `rationale`) on `EXTERNAL_REVIEWED`, enforced full active-claim coverage on signoff (new unsigned claims immediately block), and required whole-manuscript derivation over-claims to cover all active theorem/assumption claims (or current manuscript SHA-256).
- **Paper-Level Claim Manifest & Strict Closure (RES-206)**: Added `manuscript_id` on `Claim`/`Evidence`; `evaluate_gate(..., manuscript_ids=[...])` now seeds strictly from target manuscripts and their bound claims/dependencies, preventing cross-paper pollution within multi-paper projects.
- **Episode Zero-Budget Bug Fix, Atomic Lock & I/O Contract (RES-207, RES-211)**: Fixed `limit > 0` bug so `budget=0` blocks immediately instead of permitting unlimited runs; serialized budget checks/updates under `.resovo-episode.lock`; added `require_episode` / `RESOVO_REQUIRE_EPISODE=1` mode and `execution_scope` tagging; `run_receipt` now fails (`FAIL`) when declared inputs or outputs are missing.
- **Pure Historical Diff Isolation & 3-Way Progress (RES-208, RES-209)**: Historical `baseline_checkpoint -> target_checkpoint` reports now compute 100% of metrics and bottlenecks from frozen snapshots (immune to subsequent edits). Added 3-way `progress_dimensions` separating `knowledge_progress`, `manuscript_progress`, and `release_progress`.
- **Per-Layer Novelty Evidence & Provenance Source Binding (RES-210, RES-212)**: Removed generic linked-literature fallback in `build_novelty_dossier()`; every layer and adversarial check requires its own verified `literature_primary` `evidence_ids`. Added validated `source_evidence_ids` & `artifact_refs` binding to `record_contribution_step()`.
- **Paired 95% CI Six-Arm Statistics & L1 Benchmark Recalibration (RES-215)**: Upgraded `evaluate_six_arm_study()` with paired 95% CIs, repeat-trial std, difficulty stratification, and inter-rater spread. Explicitly classified `RESOVO-BENCH-60` as an **L1 Kernel Contract Suite** (separate from L2 real-task agent trials and L3 scientific value evaluation).

## 1.1.0 — 2026-12-16 (Scientific Trust Foundation)

### Added & Fixed (RES-101 – RES-118)
- **Immutable Scientific Checkpoints & True Delta Q (RES-101, RES-102)**: Added `resovo/checkpoints.py` (`resovo.checkpoint/1`, `resovo checkpoint create|list`, MCP `resovo_progress` checkpoint ops) with canonical SHA-256 tamper verification. Upgraded `build_progress_report()` and `diff_files_and_state()` to measure real inter-version deltas across claims, boundaries, evidence, issues, human judgments, and gate blockers instead of mistaking static pre-existing claims for new progress.
- **3-Tier Issue Resolution & Evidence Validation (RES-103, RES-104)**: Separated `EXECUTION_COMPLETED`, `EVIDENCE_ACCEPTED`, and `SCIENTIFIC_ISSUE_RESOLVED` (`store.advance_issue_stage()`, `resovo record issue-stage`). `close_issue()` now strictly enforces `verification_status == PASS`, active lifecycle scope, deterministic link/reference relevance to `affected_ids` or `issue_id`, and rejects ungrounded same-codebase inline receipts (e.g., `print('verified')`) on critical issues.
- **Independent Human Signoff Entry & Strict Hash/Version Binding (RES-105, RES-106)**: Blocked MCP `resovo_judgment` from self-committing `HUMAN_SIGNED` (agents submit `PENDING_HUMAN_APPROVAL` proposals that surface in `resovo inbox`). Added dedicated `resovo signoff` and `resovo approve` CLI confirmation commands binding exact manuscript SHA-256 digests, claim versions, and issue scope. Removed the stale Artifact ID bypass in `gate.py`.
- **Automatic Experiment Input Linking & Missing-File Invalidation (RES-107)**: Keyed receipt input/output digests by workspace-relative POSIX path (eliminating cross-directory basename collisions), auto-registered input files as `Artifact` nodes with `RCPT --computed_from--> ART` links, and propagated invalidation immediately when `sync_workspace()` detects missing files.
- **Exploratory Isolation & Dependency-Closure Gate (RES-108, RES-112)**: Added `lifecycle_scope` (`active`, `exploratory`, `rejected_history`, `superseded`), isolated stopped opportunities (`STOP` → `rejected_history`) and exploratory runs from active manuscript delivery, scoped `evaluate_gate()` to the active paper's dependency closure, and added target-venue release policy profiles (`ISR`, `IEEE Software`, `JEMS`, `ACM`).
- **Unified Schema/State-Transition Validation & Episode Enforcement (RES-109, RES-110)**: Enforced schema fields, legal state transitions (blocking `REFUTED -> VERIFIED`, `run_receipt FAIL/EXPIRED -> PASS`, and terminal Episode revival), and monotonic version increments inside `store.put_primitive()`. Wired `enforce_episode_guard()` into `run_receipt()` and MCP tool dispatch to enforce permissions and budgets (`experiment_runs`, `literature_searches`).
- **Untracked Asset Discovery & Out-of-the-Box PDF Support (RES-113, RES-114)**: `sync_workspace()` now surfaces `discovered_untracked` workspace files with accurate role inference (`supporting`, `cover_letter`, `title_page`, `disclosure`, `script`, `dataset`, `signoff_csv`) and `--discover-register` auto-onboarding. Added zero-dep-safe `resovo/pdf_text.py` (`pypdf`/`PyMuPDF` → `pdftotext` → macOS native `PDFKit` → validated stdlib PDF stream fallback with binary-garbage rejection) wired into L4 gate checks and DOI-deduplicated reference extraction.
- **Scientific Intelligence & Research Benchmark (Review §5–§7)**:
  - Active discovery with anomaly/competing-theory/explanatory-gap fields + MVR result binding (`resovo discover mvr`);
  - Evidence-grounded 7-layer Novelty Dossier + 6-attack Novelty Adversary checklist (ungrounded claims automatically downgraded to `UNCHECKED`);
  - Multi-checkpoint diminishing-returns plateau detection (`STOP_PROSE_POLISHING` / `PIVOT_NARROW_OR_STOP`);
  - 3-axis Human Contribution Provenance Ledger (`resovo/provenance.py`, `resovo provenance record|report`) separating Author Defense, Independent Verification, and incremental Contribution Provenance;
  - 60-task deterministic scientific benchmark suite (`resovo bench --suite full`, 6 categories × 10 tasks with `dev`/`held_out` split) + Six-Arm statistical comparison pipeline (`evaluate_six_arm_study()`), plus three-layer architecture boundary spec (`docs/ARCHITECTURE_LAYERS.md`).
- **Wheel Skill Bundling, macOS CI, Metric Fix & Unified Docs (RES-115 – RES-118)**: Packaged `skills/resovo/` inside wheels (`resovo skill path|verify|install`), added `macos-latest` test & clean-install CI jobs, separated `regression_pass_rate` from true scientific `critical_false_acceptance_rate` in `resovo bench`, expanded built-in integrity checks to 7 smoke + 60 full tasks, and aligned docs/charter/version to `1.1.0`.

## 1.0.0 — 2026-12-16

### Added
- **Core Research Kernel (`v0.1` → `v1.0`)**: 7 typed scientific primitives (`Constitution`, `Artifact`, `Claim`, `Evidence`, `Link`, `Issue`, `Judgment`) plus `ResearchEpisode`, backed by local-first JSONL/YAML ground truth, rebuildable SQLite index, SHA-256 artifact sealing, and cross-platform advisory file locking (`resovo/file_lock.py`).
- **Four Kernel Services**:
  - Passive disk sync (`resovo sync`) & multi-axis version diff (`resovo diff`);
  - Typed dependency invalidation (`depends_on`, `computed_from`, `verified_against` auto-expire and reopen resolved issues; `related_to` never cascades);
  - L2 Execution Receipt Runner (`resovo receipt run`) capturing command, exit code, runtime, stdout/stderr digests, and input/output hashes;
  - L1–L4 Graded Release Gate (`draft`, `research_accepted`, `review_ready`, `submission_ready`) catching over-claiming, missing AI disclosures, pending human adjudication CSV rows, and missing author signoffs while preserving honest `UNKNOWN` hypotheses.
- **Discovery, Alignment, Progress & Literature (`v0.2`)**:
  - Non-compensatory 8-dimension opportunity screening, 7-layer Novelty Dossier (`N1`–`N7`), MVR plan, and Go/No-Go decisions (`resovo/discovery.py`);
  - Constitution Alignment & 5-axis non-compensatory Scientific Progress Report $\Delta Q = (\Delta N, \Delta T, \Delta E, \Delta R, \Delta I)$ with bottleneck diagnosis (`resovo/progress.py`);
  - Primary-source reference extraction (`## References`, DOI, arXiv) and verification ledger (`resovo/literature.py`).
- **Personal Research Lab Portfolio & Economics (`v0.3`)**:
  - Cross-paper portfolio overview & shared-fixture / similar-claim overlap detection (`resovo/portfolio.py`);
  - Non-double-counted Research Economics cost/value ledger and diminishing-returns rework detector (`resovo/economics.py`).
- **Portable Infrastructure, MCP, Skills & Eval (`v1.0`)**:
  - 11-tool zero-dependency stdio JSON-RPC 2.0 MCP server (`resovo-mcp`, <= 15 OVO Family tool ceiling);
  - Host-native Agentic Research Skills (`skills/resovo/SKILL.md` + `discover`, `advance`, `challenge`, `deliver`, and closed-book `author-defense`);
  - 10-item `Research Integrity Bundle` exporter and OVO Family `resovo.scientific-fact-pack/1` exporter (for Folovo handoff);
  - Six-Arm Boat-vs-Piling evaluation harness & deterministic offline regression suite (`resovo bench`);
  - OVO Family canonical verdict bridge (`ovo_acceptance.verdicts`) and `ovo.capability-usage/1` telemetry.

### Verification
- `python3 -m py_compile resovo/*.py`
- `python3 -m unittest discover -s tests -v` (full unit + architecture guard suite)
- `python3 -m resovo.cli bench` (4/4 deterministic regression invariants, 0.0 critical false acceptance rate)
- `printf '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n' | python3 -m resovo.mcp` (11 tools verified)
- Clean wheel build and fresh virtualenv CLI/MCP smoke verified.

### Boundaries
- Local L1–L4 gates verify declared ledger consistency and capture-boundary receipts; they do not substitute for external human peer review.
- Six-arm multi-model field benchmarks remain `uncollected` until executed on held-out real tasks across model generations.
