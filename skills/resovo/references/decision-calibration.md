# Resovo Intent: VOI Decision Calibration (Post-Hoc Feedback Loop)

**Goal:** Prevent Value-of-Information (VOI) prioritization from becoming an unverified priority-ranking exercise by closing the loop: **Decision → Execution → Outcome → Calibration → Next Decision** (`RES-313`).

## When to Run

Invoke after completing or stopping a prioritized research episode (e.g., running a counterexample search, executing an MVR experiment, performing a novelty challenge, or completing a revision cycle).

## Execution Loop

1. **Recover original recommendation & realized state**:
   - Read the original VOI recommendation / Episode goal (`resovo status --project <id>`) and the realized checkpoint delta (`resovo progress --project <id>`).
2. **Answer four calibration questions strictly from recorded evidence**:
   1. Did the executed action actually reduce the targeted scientific uncertainty?
   2. Did a negative/null outcome save downstream drafting or modeling cost (positive VOI even when the hypothesis failed)?
   3. Did a cheaper alternative exist in hindsight that would have resolved the same uncertainty faster?
   4. Which assumptions in our prior VOI estimate were wrong, and how should future VOI rankings adjust?
3. **Persist calibration into Decision Memory**:
   - Record a `Judgment(decision_type="voi_calibration")` (via `record_voi_calibration` or `resovo record judgment --decision-type voi_calibration ...`) linking the relevant Episode/Checkpoint/Evidence IDs so future sessions inherit calibrated judgment rather than repeating low-VOI loops.
