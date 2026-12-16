# Contributing to Resovo

Resovo is part of OVO Lab and enforces strict engineering guardrails:

1. **Zero private paths** anywhere in source, docs, or tests.
2. **Zero external runtime dependencies** for the core kernel (`resovo/`).
3. **Zero cross-product direct imports** from sibling OVO repositories.
4. **File & MCP discipline**: Keep every Python file under 1,500 lines and keep `MCP_TOOLS` at or below 15 tools.
5. **Canonical OVO verdicts only** (`PASS / PASS_WITH_GAP / FAIL / BLOCKED / UNPROVEN / EXPIRED / NOT_APPLICABLE` and check-level `PASS / FAIL / UNCHECKED / INDETERMINATE / EXPIRED`).

## Local Verification

```bash
python3 -m py_compile resovo/*.py
python3 -m unittest discover -s tests -v
python3 -m resovo.cli bench
```
