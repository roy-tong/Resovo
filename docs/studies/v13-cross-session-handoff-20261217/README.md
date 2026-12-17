# Auditable Study Bundle: Cross-Session Handoff & Continuity Pilot (`RES-310`, 2026-12-17)

This note documents the real cross-session continuity pilot conducted on a 4-paper active research portfolio using **Resovo v1.3.0 Sync-First Handoff** (`Sync -> Invalidation -> Memory Projection -> Handoff`, `RES-301` / `RES-310`). Private paths and unpublished manuscript text are redacted.

## 1. Setup

- **Goal**: Resume an active 4-paper portfolio in a fresh `pro` model session and accurately determine:
  1. Which replication scripts are `REUSABLE`, `RECHECK_REQUIRED`, or `INVALIDATED`;
  2. Which citations/DOIs are already verified online vs. unverified or mismatched;
  3. Concrete blocking defects with exact file/line references;
  4. Shortest next-step plan avoiding redundant re-computation.
- **Treatment Arm (`C2`: Resovo v1.3.0 Sync-First Handoff)**: Fresh `pro` session given `resovo memory handoff` output (with 3-state receipt classification) + verified Crossref/DataCite DOI ledger.
- **Control Arm (`C1`: Cold-Start Raw Resume)**: Fresh `pro` session given only raw workspace directories (no Resovo state/handoff).

## 2. Observed Outcomes

| Metric | Control (`C1`: Cold-Start Raw) | Treatment (`C2`: Resovo v1.3.0 Handoff) |
|---|---|---|
| Session completion | Exceeded `14 min` attempting to re-verify DOIs/scripts from scratch in read-only sandbox before terminating on a transient upstream API disconnect (no fabricated score assigned) | Completed cleanly in `9 min 06 s` (including deep line-level code drill-down) |
| Stale/invalid receipt detection | Unable to distinguish prior receipt status | Immediately surfaced `0/4 REUSABLE`, `3 RECHECK_REQUIRED`, and **`1 INVALIDATED`** (`exit_code=1`) |
| Root-cause defect surfaced via invalidation | Not reached | Followed `INVALIDATED` receipt directly to an exact Python 3.9 compatibility crash (`int.bit_count()` `AttributeError`) in a replication module |
| Avoided redundant recomputation | Attempted to re-check all DOIs and scripts | Skipped all `65` already-verified DOIs (`65/65` Crossref + DataCite) and already input-bound passing table check |
| False verification claims introduced | N/A (incomplete) | `0` (explicitly kept all `98/98` references `UNCHECKED` for primary-text semantic verification while distinguishing DOI resolution from semantic reading) |

## 3. Practical Lessons & Boundaries

1. **Sync-First 3-State Receipt Classification (`RES-301`) prevented false reuse**: Earlier receipts missing declared `input_digests` were automatically downgraded to `RECHECK_REQUIRED`, while a failing receipt (`exit_code=1`) was surfaced as `INVALIDATED`, steering the fresh session directly to a real Python 3.9 bug.
2. **DataCite Fallback Bug Caught**: Live DOI verification revealed that LIPIcs (`10.4230/LIPIcs.*`) and arXiv (`10.48550/arXiv.*`) DOIs are registered in DataCite and returned HTTP `404` on Crossref-only queries; fixed in `resovo/literature.py` (`v1.3.1`).
3. **Boundary**: Because `C1` terminated on a transient upstream network error, this pilot does **not** report a paired latency ratio or statistical significance claim; a completed repeated `C1` vs. `C2` timing benchmark remains part of the broader L2 evaluation roadmap.
