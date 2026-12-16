# Resovo Feature Status (`v1.0.0`)

| Capability | Status | Evidence / Verification | Boundary |
|---|---|---|---|
| 7 Typed Primitives + JSONL/YAML/SQLite Store | Shipped | `tests/test_primitives_and_store.py` | Local single-machine advisory lock |
| Passive Sync (`resovo sync`) & Typed Dependency Invalidation | Shipped | `tests/test_invalidation_and_diff.py` | Only registered deterministic edges auto-expire |
| L2 Execution Receipt Runner (`resovo receipt run`) | Shipped | `tests/test_receipt_and_issues.py` | L2 capture boundary only; not external real-world proof |
| Graded L1–L4 Release Gate (`resovo gate`) | Shipped | `tests/test_gate_and_export.py` | Does not replace external human peer review |
| 10-Item Research Integrity Bundle & Folovo Fact Pack | Shipped | `tests/test_gate_and_export.py` | Downstream consumer must still run editorial checks |
| Research Discovery, 7-Layer Novelty Dossier & Go/No-Go | Shipped | `tests/test_discovery_and_progress.py` | Cannot prove absolute global originality |
| Constitution Alignment & 5-Axis Scientific Progress Report | Shipped | `tests/test_discovery_and_progress.py` | Lexical drift signal requires human pivot review |
| Primary-Source Reference Extraction & Verification Ledger | Shipped | `tests/test_literature_and_lock.py` | Crossref lookup is optional and offline-safe |
| Portfolio Overview, Cross-Paper Overlap & Research Economics | Shipped | `tests/test_portfolio_economics_bench.py` | Covers registered artifacts and logged cost events |
| 11-Tool Stdio MCP Server (`resovo-mcp`) & Host Skills | Shipped | `tests/test_episodes_and_mcp.py` | Host Agent supplies semantic reasoning |
| Six-Arm Boat-vs-Piling Multi-Model Field Study | Harness Shipped / Field Data Uncollected | `resovo bench` (4/4 deterministic invariants) | Live multi-model A1/A2/B1/B2 scores not yet collected |
