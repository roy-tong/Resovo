# Protocol: Research Decision — Value of Information (VOI) Allocation (`RES-218`)

Use this protocol when the researcher manages multiple active papers, competing experiments, or limited weekly research hours and asks: *"What should I work on next?"* or *"Should we keep iterating on this paper?"*

## Core Principle
Do NOT collapse research prioritization into a rigid weighted formula in Python. Instead, combine Resovo's deterministic state (`portfolio`, `memory handoff`, `gate`, `progress`) with structured **Value-of-Information (VOI)** reasoning by the Host Agent + Human.

## Step 1: Pull Deterministic Portfolio & Continuity State
```bash
resovo portfolio
resovo memory handoff --project <id>
resovo progress --project <id>
resovo gate --project <id> --scope submission_ready
```
Inspect across every active paper:
- **Plateau signals**: Is any project stuck in `NO_VERIFIED_DELTA` / `STOP_PROSE_POLISHING` / `PIVOT_NARROW_OR_STOP`?
- **L2 vs L3/L4 bottleneck type**: Which papers already have passing L2 receipts and are blocked only by a small human adjudication/signoff step, versus papers facing an existential novelty or empirical validity question?
- **Already-verified assets**: Never schedule re-running L2 scripts whose inputs have not changed (`already_verified_do_not_repeat`).

## Step 2: Evaluate Each Candidate Task Along 5 VOI Criteria
For each candidate next action across the portfolio, explicitly evaluate:
1. **Critical Uncertainty Resolved**: Which existential blocker or falsifiable scientific uncertainty does this task resolve (e.g., desk-reject novelty risk, broken DOI, unverified theorem, missing human adjudication)?
2. **Negative-Result Savings**: If this task returns a negative result, how many weeks of wasted downstream drafting, polishing, or dead-end experiments does it save? (Fast-kill tests carry high VOI.)
3. **Cross-Paper Leverage**: Does completing this verification, dataset, or proof unlock claims across more than one paper in the portfolio?
4. **Cost & Time-to-Signal**: Estimated researcher minutes/hours and compute/API cost to obtain a decisive signal.
5. **Cheaper Equivalent Probe**: Is there a lower-cost test with nearly identical information gain?

## Step 3: Produce a Ranked Top-3 Action Plan with Explicit Stop Rules
Always deliver a concrete Top-3 ranked table (not an exhaustive backlog) where every recommended task states:
- **Target project & blocker/claim ID**
- **Exact uncertainty resolved & expected VOI**
- **Why it strictly outranks further prose polishing**
- **Concrete acceptance & stop condition** (what outcome advances the paper vs. triggers `PIVOT_NARROW_OR_STOP`)

## Anti-Patterns to Reject
- Recommending prose/formatting edits on a paper whose `progress` report already shows `plateau_detected: true` (`STOP_PROSE_POLISHING`).
- Scheduling tasks that only touch L1 formatting while an L3 existential novelty/counterexample issue remains `OPEN`.
- Splitting researcher attention across 4+ simultaneous open fronts without a decisive stop condition on any one of them.
