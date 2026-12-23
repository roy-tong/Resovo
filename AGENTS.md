# Resovo — Agent Instructions

Resovo is OVO Lab's Host-First, Local-First AI-native personal research lab (`resovo` CLI + `resovo-mcp` server + `skills/resovo/`).

## Architectural Redlines (OVO Family Alignment)

1. **Zero private paths** in source code, docs, or tests (never embed local user paths or personal folder names).
2. **Zero cross-product direct imports** (never import `folovo`, `verovo`, `askovo`, `growovo`, or `vidovo`). Cross-product handoffs use JSON schemas only (`resovo.scientific-fact-pack/1`, `ovo.capability-usage/1`).
3. **File & MCP discipline**: Keep every Python file under 1,500 lines and keep `MCP_TOOLS` at or below 15 tools (currently 11).
4. **Canonical verdicts only**: Aggregate verdicts use `PASS / PASS_WITH_GAP / FAIL / BLOCKED / UNPROVEN / EXPIRED / NOT_APPLICABLE`; check-level verdicts use `PASS / FAIL / UNCHECKED / INDETERMINATE / EXPIRED`. Never invent `PASS_WITH_WARNING(S)`.
5. **Anti-fabrication**: Never fabricate historical research decisions, primary-source literature checks, or `HUMAN_SIGNED` judgments. Uncaptured legacy history stays `UNCAPTURED_LEGACY`.
6. **Episode contract is not optional for agents (RES-171)**: `enforce_episode_guard` requires an active `episode_id` for every controlled call (receipt run, record, judgment, export, discover, sync) when `RESOVO_AGENT_MODE=1` or `RESOVO_REQUIRE_EPISODE=1`; omitting `episode_id` raises `PermissionError` before anything executes. Every MCP entry point calls the guard unconditionally and lets it decide. `PAUSED` rejects new business writes without changing state or spending budget; only the explicit `resovo episode resume` / `resovo_episode(op="resume")` transition admits new actions, while repeated pause remains idempotent and read-only status/gate queries stay available. Budget `0` denies immediately, a exhausted budget stops the episode, and `approve_human_decision` / `modify_constitution` / `publish` can never be granted to autonomous execution.
7. **Invalidation reports its own coverage (RES-172)**: `propagate_invalidation` follows registered deterministic links only; nodes that name an impacted id in `artifact_refs` / `affected_ids` / `closure_receipt_ids` / `target_ids` / `metadata.claim_ids|issue_ids|artifact_ids` without a registered link are listed in `unregistered_dependencies` and `coverage.status` becomes `partial`.
8. **A resolved DOI is not a verified reference (RES-173)**: literature evidence carries `metadata.verification_axes` (`existence`, `metadata`, `full_text`, `claim_support`); `record_doi_lookup` only sets existence/metadata, `verify_reference_primary(axes=...)` records each axis explicitly and refuses a `PASS` that the axes do not support.
9. **Usage leaves as quantities (CORE-175)**: `resovo economics --execution-usage FILE` writes `ovo.execution-usage/1` records from receipts and token-bearing cost events (`financialized: false`, product acceptance `pending`) for Verovo; nothing is priced.

## Quick Verification Commands

```bash
python3 -m unittest discover -s tests -v
python3 -m resovo.cli --version
```
