# Resovo Feature Status (`v1.1.0`)

| Capability | Status | Evidence / Verification | Boundary |
|---|---|---|---|
| 7 Typed Primitives + Unified Schema/Transition Validation + Monotonic Versioning | Shipped | `tests/test_primitives_and_store.py`, `tests/test_v11_scientific_trust.py` | Local single-machine advisory lock |
| Immutable Scientific Checkpoints (`resovo.checkpoint/1`) & True Inter-Version Delta Q | Shipped | `tests/test_v11_scientific_trust.py`, `resovo bench` | Requires a recorded baseline checkpoint to claim advancement |
| 3-Tier Issue Resolution (`EXECUTION_COMPLETED` / `EVIDENCE_ACCEPTED` / `SCIENTIFIC_ISSUE_RESOLVED`) | Shipped | `tests/test_receipt_and_issues.py`, `tests/test_v11_scientific_trust.py` | Enforces deterministic validity, relevance, and non-vacuity; semantic proof quality requires Host Agent + Human review |
| Independent Human Signoff (`resovo signoff` / `resovo approve`) & SHA-256 + Claim Version Binding | Shipped | `tests/test_v11_scientific_trust.py` | Local confirmation boundary (MCP cannot self-issue `HUMAN_SIGNED`); not cryptographic PKI |
| Passive Sync (`resovo sync`), Missing-File Invalidation & Untracked Asset Discovery | Shipped | `tests/test_invalidation_and_diff.py`, `tests/test_v11_scientific_trust.py` | Only registered deterministic edges auto-expire |
| L2 Execution Receipt Runner (`resovo receipt run`) with Relative-Path Inputs & Auto-Linking | Shipped | `tests/test_receipt_and_issues.py`, `tests/test_v11_scientific_trust.py` | L2 capture boundary only; not external real-world proof |
| Graded L1–L4 Dependency-Closure Gate (`resovo gate`), Exploratory Isolation, PDF Scanning & Venue Profiles | Shipped | `tests/test_gate_and_export.py`, `tests/test_v11_scientific_trust.py` | Does not replace external human peer review; unreadable/encrypted PDFs report `UNCHECKED` |
| Episode Permission & Budget Enforcement Across Execution Entry Points | Shipped | `tests/test_episodes_and_mcp.py`, `tests/test_v11_scientific_trust.py` | Enforced when callers pass `episode_id` |
| 10-Item Research Integrity Bundle & Folovo Fact Pack | Shipped | `tests/test_gate_and_export.py` | Excludes non-active/unverified claims; downstream consumer must still run editorial checks |
| Research Discovery, MVR Falsification, Evidence-Grounded 7-Layer Novelty & 6-Attack Adversary | Shipped | `tests/test_discovery_and_progress.py`, `resovo bench --suite full` | Ungrounded novelty assertions automatically downgrade to `UNCHECKED` |
| 3-Axis Human Accountability & Contribution Provenance Ledger (`resovo provenance`) | Shipped | `tests/test_v11_scientific_trust.py`, `resovo bench --suite full` | Separates Author Defense, Independent Verification, and Original Contribution Provenance |
| Primary-Source Reference Extraction (MD/TEX/TXT/PDF w/ macOS PDFKit & DOI Dedup) | Shipped | `tests/test_literature_and_lock.py`, `tests/test_v11_scientific_trust.py` | Crossref lookup is optional and offline-safe |
| Portfolio Overview, Cross-Paper Overlap & Research Economics | Shipped | `tests/test_portfolio_economics_bench.py` | Covers registered artifacts and logged cost events |
| 11-Tool Stdio MCP Server (`resovo-mcp`) & Wheel-Bundled Host Skills (`resovo skill`) | Shipped | `tests/test_episodes_and_mcp.py`, `resovo skill verify` | Host Agent supplies semantic reasoning |
| 60-Task Scientific Benchmark (`RESOVO-BENCH-60`) & Six-Arm Study Pipeline | Harness & 60-Task Suite Shipped / Live Multi-Model Data Uncollected | `resovo bench --suite full` (60/60 PASS; 0.0 scientific critical FAR; 0 human misattribution) | Live multi-model A1/A2/B1/B2 blind human-scored trials remain uncollected |
