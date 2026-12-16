# Resovo Intent: Advance (Continue Research & Guard Alignment)

**Goal:** Resume across sessions/models, identify the single highest-leverage scientific bottleneck, execute authorized research work, and prevent unapproved drift.

## Execution Loop

1. **Sync & recover state**:
   - Run `resovo sync --project <id>` to catch untracked edits and propagate `EXPIRED` invalidations.
   - Run `resovo status --project <id>` and read `constitution.yaml` (`original_motivation`, `scientific_objectives`, `non_goals`).
2. **Check for 7 Drift Modes before doing new work**:
   - *Problem / Objective / Theory / Evidence / Method / Publication / Portfolio Drift*.
   - Distinguish legitimate evidence-backed pivots from unapproved drift. If a pivot is warranted, escalate for a human `constitution-amend` instead of silently changing objectives.
3. **Diagnose the true bottleneck** (do NOT default to prose polishing):
   - Open `critical` theory/proof defects → attempt re-derivation, symbolic/numerical counterexample search via `resovo receipt run`.
   - `EXPIRED` claims or receipts → re-run verification before editing prose.
   - Missing empirical/primary evidence → state what external data or boundary contraction is required.
   - Only when L1–L3 are sound should prose refinement take priority.
4. **Execute within Episode budget**:
   - Start `resovo episode start --project <id> --intent advance --goal "..."`.
   - Take concrete verification/research actions, logging each action and receipt.
   - Stop immediately when `sufficient_evidence`, `human_judgment_required`, or `budget_exhausted` triggers.
5. **Report real scientific progress** (not word count): Report resolved issues (with receipts), newly opened issues, expired receipts, and whether scientific quality genuinely improved, regressed, or stayed unchanged.
