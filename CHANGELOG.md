# Changelog

All notable changes to Resovo are documented in this file.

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
