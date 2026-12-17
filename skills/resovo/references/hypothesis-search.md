# Protocol: Scientific Search — Competing Hypothesis Space Exploration (`RES-217`)

Use this protocol before committing to a single theory or paper draft. True research starts from an unexplained phenomenon and a **set of competing causal explanations**, not from defending the first plausible story.

## Step 0: Load Prior Failure Memory First
Before generating new mechanisms, query historical dead ends across the lab:
```bash
resovo memory failures --query "<domain keywords>"
resovo memory handoff --project <id>
```
Any mechanism already recorded as `REFUTED`, `rejected_history`, or `STOP` in failure memory MUST NOT be silently recycled unless a concrete boundary condition or empirical regime has changed.

## Step 1: Anchor the Real Anomaly
State the concrete empirical or formal anomaly that existing theory fails to explain:
1. What observation, breakdown, or paradox actually occurs?
2. Which established baseline theory makes the wrong prediction (cite primary sources)?
3. What minimal empirical or formal witness proves the anomaly is real rather than measurement noise?

Record the anomaly as an `observation` or `question` claim (`PROPOSED` / `OBSERVED`).

## Step 2: Generate >= 3 Mutually Competing Mechanisms
Do NOT converge on a single hypothesis immediately. Construct at least **3 genuinely rival causal mechanisms** (e.g., endogenous selection vs. measurement-induced behavioral distortion vs. incomplete contracting vs. information asymmetry vs. multi-stage attribution):
- Register each rival hypothesis with `lifecycle_scope="exploratory"` so refuting losing hypotheses enriches **Knowledge Progress** without polluting active paper delivery gates.
- For each candidate, state explicitly:
  - **Core mechanism**: what drives the phenomenon.
  - **Closest existing theory**: why a hostile reviewer might claim it is already known.
  - **Divergent testable prediction**: a specific observable or formal outcome where Mechanism A predicts $+$, while Mechanism B predicts $0$ or $-$.

## Step 3: Design the Minimum Discriminating Experiment (MDE / MVR)
Instead of writing a full paper around Mechanism A, design the **lowest-cost test that can separate or falsify the rivals**:
- Prefer a crisp analytical counterexample, a targeted empirical contrast, or a bounded simulation/trace probe with explicit pass/fail stop rules.
- Execute the test inside a bounded episode (`resovo episode start --intent discover`) via `resovo receipt run --lifecycle-scope exploratory --input <script> -- <cmd>`.

## Step 4: Prune, Preserve Failure Memory, and Promote
- **Refuted rivals**: Record the negative result (`REFUTED` / `rejected_history`) and link the receipt. This is positive **Knowledge Progress** and becomes reusable failure memory for future projects.
- **Surviving mechanism(s)**: Only promote a surviving mechanism to `lifecycle_scope="active"` and open a manuscript claim after it passes both the discriminating test and a preliminary 6-attack Novelty Adversary check (`references/challenge.md`).
- **If all rivals collapse or no distinguishing test is feasible**: Recommend `STOP_OR_NARROW` to the human researcher rather than rationalizing weak results into prose.
