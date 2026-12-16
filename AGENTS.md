# Resovo — Agent Instructions

Resovo is OVO Lab's Host-First, Local-First AI-native personal research lab (`resovo` CLI + `resovo-mcp` server + `skills/resovo/`).

## Architectural Redlines (OVO Family Alignment)

1. **Zero private paths** in source code, docs, or tests (never embed local user paths or personal folder names).
2. **Zero cross-product direct imports** (never import `folovo`, `verovo`, `askovo`, `growovo`, or `vidovo`). Cross-product handoffs use JSON schemas only (`resovo.scientific-fact-pack/1`, `ovo.capability-usage/1`).
3. **File & MCP discipline**: Keep every Python file under 1,500 lines and keep `MCP_TOOLS` at or below 15 tools (currently 11).
4. **Canonical verdicts only**: Aggregate verdicts use `PASS / PASS_WITH_GAP / FAIL / BLOCKED / UNPROVEN / EXPIRED / NOT_APPLICABLE`; check-level verdicts use `PASS / FAIL / UNCHECKED / INDETERMINATE / EXPIRED`. Never invent `PASS_WITH_WARNING(S)`.
5. **Anti-fabrication**: Never fabricate historical research decisions, primary-source literature checks, or `HUMAN_SIGNED` judgments. Uncaptured legacy history stays `UNCAPTURED_LEGACY`.

## Quick Verification Commands

```bash
python3 -m unittest discover -s tests -v
python3 -m resovo.cli --version
```
