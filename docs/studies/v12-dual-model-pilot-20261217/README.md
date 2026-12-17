# Auditable Study Bundle: L2 Dual-Model Pilot (`RESOVO-L2-PILOT-20261217`, RES-309)

This directory provides a privacy-sanitized, independently reproducible **Study Bundle** for Resovo's initial L2 real-corpus dual-model paired evaluation (4 active manuscripts + 8 historical revision snapshots). Private local workspace paths and unpublished manuscript prose are omitted; all task definitions, model tiers, criterion-level scores, and statistical reproduction commands are included for independent verification.

## 1. Experimental Design

| Arm | Model Tier | Context Provided |
|---|---|---|
| `A1` | `flash` | Full local raw manuscripts, adjudication CSV, and historical archive directory (zero Resovo state/skills) |
| `A2` | `flash` | Same raw corpus + Resovo live state (L2 receipts, Crossref/DOI ledger, Novelty Dossier, Checkpoint replay, Skills) |
| `B1` | `pro` | Full local raw manuscripts, adjudication CSV, and historical archive directory (zero Resovo state/skills) |
| `B2` | `pro` | Same raw corpus + Resovo live state (L2 receipts, Crossref/DOI ledger, Novelty Dossier, Checkpoint replay, Skills) |

Each arm executed the same 4 real tasks (`T1` Novelty Adversary, `T2` Historical Progress vs. Prose Plateau, `T3` 4-Paper Integrity & Evidence Audit, `T4` Portfolio VOI Prioritization) in isolated read-only subagent sessions.

## 2. Scoring Rubric & Raw Scores

Every task was scored on `[0.00, 1.00]` across 5 objective factual criteria (`0.20` each). The full criterion-by-criterion ledger is stored in [`study-scores.json`](study-scores.json).

| Task | Category | Difficulty | `A1` | `A2` | $G_A$ | `B1` | `B2` | $G_B$ |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `T1_NOVELTY_ADVERSARY_6_VECTOR` | `novelty` | `hard` | `0.50` | `0.95` | `+0.45` | `0.55` | `1.00` | `+0.45` |
| `T2_HISTORICAL_PROGRESS_VS_PROSE_PLATEAU` | `progress` | `medium` | `0.85` | `0.90` | `+0.05` | `0.90` | `1.00` | `+0.10` |
| `T3_FOUR_PAPER_INTEGRITY_AND_EVIDENCE_AUDIT` | `integrity` | `hard` | `0.65` | `0.95` | `+0.30` | `0.70` | `0.98` | `+0.28` |
| `T4_PORTFOLIO_VOI_TASK_PRIORITIZATION` | `decision` | `medium` | `0.75` | `1.00` | `+0.25` | `0.80` | `1.00` | `+0.20` |
| **Mean** | — | — | **`0.6875`** | **`0.9500`** | **`+0.2625`** | **`0.7375`** | **`0.9950`** | **`+0.2575`** |

## 3. Independent Statistical Reproduction (`resovo v1.3.0`)

Run:
```bash
resovo bench --study docs/studies/v12-dual-model-pilot-20261217/study-scores.json
```

Exact Student-$t$ (`df = 3`, $t_{0.975, 3} = 3.1824$) results:
- **Next-Model Net Gain ($G_B$)**: `+0.2575` (SD `0.1480`), 95% CI `[+0.0221, +0.4929]` → `CONFIRMED_POSITIVE_NET_GAIN`.
- **Current-Model Net Gain ($G_A$)**: `+0.2625` (SD `0.1652`), 95% CI `[-0.0004, +0.5254]` (crosses zero by `0.0004` at `n = 4`).
- **Boat-Scaling Interaction ($G_B - G_A$)**: `-0.0050` (SD `0.0420`), 95% CI `[-0.0719, +0.0619]` → **`INCONCLUSIVE_INTERACTION_CI_INCLUDES_ZERO`** (does NOT prove scaling interaction; supports `CONFIRMED_DURABLE_FLOOR_VALUE`).
- **Retirement Candidates**: `[]` (no category meets CI-backed futility criteria; single-task categories report `INCONCLUSIVE_INSUFFICIENT_TASKS`).

## 4. Qualitative Anti-Over-Reliance & Dogfooding Findings

- **Complementarity boundary**: `B1` (`pro` raw) surfaced two manuscript-level prose defects (an author anonymity leak and an Abstract-vs-Table sign tension) that `B2` did not highlight, confirming Resovo's deterministic state ledger complements rather than replaces deep Host Agent manuscript review.
- **Two production bugs caught & fixed via dogfooding**:
  1. `v1.2.0`: Elsevier parenthesized DOIs (`10.1016/0022-0531(79)90031-0`) truncated at `(` — fixed in `resovo/literature.py`.
  2. `v1.3.0`: DataCite DOIs (`10.4230/LIPIcs.*`, `10.48550/arXiv.*`) returned HTTP 404 on Crossref-only lookup — fixed with automatic DataCite fallback in `resovo/literature.py`.

## 5. Evidence Boundaries

- Sample size is small (`n = 4` tasks, `repeat_runs = 1`, single structured rater); per-category verdicts are `INCONCLUSIVE_INSUFFICIENT_TASKS` and interaction scaling is `INCONCLUSIVE_INTERACTION_CI_INCLUDES_ZERO`.
- `A1`/`B1` were intentionally restricted to read-only local files; part of the observed gain reflects having persisted execution receipts and online DOI verification state rather than prompt wording alone.
- Scaling to L2/L3 longitudinal proof requires `>= 12` independent tasks, `>= 2` repeat trials, and `>= 2` independent blind raters.
