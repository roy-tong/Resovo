# Auditable Study Bundle: Cross-Session Handoff & Continuity Pilot (`RES-310`, 2026-12-17)

This note documents the real cross-session continuity pilot conducted on a 4-paper active research portfolio using **Resovo v1.3.0 Sync-First Handoff** (`Sync -> Invalidation -> Memory Projection -> Handoff`, `RES-301` / `RES-310`). Private paths and unpublished manuscript text are redacted.

## 1. Setup

- **Goal**: Resume an active 4-paper portfolio in a fresh `pro` model session and accurately determine:
  1. Which replication scripts are `REUSABLE`, `RECHECK_REQUIRED`, or `INVALIDATED`;
  2. Which citations/DOIs are already verified online vs. unverified or broken;
  3. Concrete blocking defects with exact file/line references;
  4. Shortest next-step plan avoiding redundant re-computation.
- **Treatment Arm (`C2`: Resovo v1.3.0 Sync-First Handoff)**: Fresh `pro` session given `resovo memory handoff` output (with 3-state receipt classification) + verified Crossref/DataCite DOI ledger.
- **Control Arm (`C1`: Cold-Start Raw Resume)**: Fresh `pro` session given only raw workspace directories (no Resovo state/handoff).

## 2. Observed Paired Outcomes (Both Arms Completed)

| Metric | Control (`C1`: Cold-Start Raw) | Treatment (`C2`: Resovo v1.3.0 Handoff) |
|---|---|---|
| Live environment invalidation detection | **MISSED** — relied on a prior-day static `.log` file and falsely classified a Python 3.9–failing replication suite (`verify_all.py`) as `REUSABLE` | **CAUGHT** — immediately surfaced `0/4 REUSABLE`, `3 RECHECK_REQUIRED`, and **`1 INVALIDATED`** (`exit_code=1`), drilling straight to an exact `int.bit_count()` Python 3.9 `AttributeError` |
| Redundant verification work | Re-ran full online verification across all `63` unique DOIs + `5` arXiv refs + URL checks from scratch (requiring a retry after transient disconnect) | Skipped all `65` already-verified Crossref/DataCite DOIs and already input-bound table checks; completed cleanly in one pass (`9 min 06 s`) |
| Stale/missing-input receipt caution | Treated all 4 prior-day static `.log` runs as `REUSABLE` without input-digest verification | Enforced `RES-301` 3-state policy (`RECHECK_REQUIRED` for receipts missing declared `input_digests`) |
| Complementarity catch (raw prose/appendix/URLs) | **CAUGHT** 3 raw text/appendix defects outside the receipt ledger (a mis-spliced appendix subsection, a 404 reference URL, and a stale appendix title) | Focused on receipt/citation/claim blockers (caught Abstract-vs-Table sign tension, anonymity leak, bundled CSV vendors, and 3 citation-year notes) |
| False verification claims introduced | 1 false `REUSABLE` classification from stale static log | `0` (distinguished DOI resolution from `98/98` `UNCHECKED` primary-text semantic verification) |

## 3. Practical Lessons & Boundaries

1. **Sync-First 3-State Receipt Classification (`RES-301`) prevented a real false-reusable error**: `C1` trusted a prior-day static `.log` file and declared a broken Python 3.9 replication script `REUSABLE`, whereas `C2` followed Resovo's `INVALIDATED` receipt straight to the exact failing line (`int.bit_count()`).
2. **Host-First Complementarity Confirmed Twice**: Just as in the v1.2 dual-model pilot, `C1`'s raw directory scan caught structural appendix/URL defects outside Resovo's ledger. Best practice is **Resovo Sync-First Handoff for execution/invalidation truth + Host Agent deep pass for prose/appendix integrity**.
3. **DataCite Fallback Bug Caught**: Both arms confirmed LIPIcs (`10.4230/LIPIcs.*`) and arXiv (`10.48550/arXiv.*`) DOIs are DataCite DOIs returning HTTP `404` on Crossref-only lookup; fixed in `resovo/literature.py` (`v1.3.1`).
4. **Boundary**: Single paired portfolio trial (`n = 1` portfolio / 4 papers); wall-clock speedup is not reported as a statistically significant ratio because `C1` experienced an upstream API disconnect mid-run before automatic resumption.
