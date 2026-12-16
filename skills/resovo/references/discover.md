# Resovo Intent: Discover (Research Opportunity & Novelty)

**Goal:** Prevent wasting months on derivative, unfeasible, or non-novel ideas. Challenge candidate opportunities *before* writing full manuscripts.

## Execution Loop

1. **Read current portfolio & constitution**: Run `resovo status` and inspect existing projects' `constitution.yaml` to avoid portfolio overlap and check `Researcher Advantage`.
2. **Record the raw observation**: Register a `Claim(claim_type="observation", origin_actor="HUMAN_SIGNED" or "AI_PROPOSED")` with source context.
3. **Run 7-Layer Novelty Challenge** (use available web/literature search tools — never fabricate citations or DOIs):
   - **N1 Concept**: Is this merely renaming an existing construct?
   - **N2 Question**: Has the core question already been asked?
   - **N3 Mechanism**: Does an equivalent theoretical or algorithmic mechanism already exist?
   - **N4 Method**: Is the model/estimator mathematically isomorphic to prior work?
   - **N5 Result**: Are the main theorems/findings already known?
   - **N6 Boundary**: What genuinely new boundary condition changes the classical answer?
   - **N7 Evidence**: What independent empirical or constructive evidence is feasible?
4. **Register competing literature**: Store closest prior papers as `Evidence(evidence_class="literature_primary")` and record concrete overlaps as `Issue(issue_type="novelty_challenge")`.
5. **Design a Minimum Viable Research (MVR) test**: Define the smallest falsifiable experiment, counterexample search, or analytical check that could kill the idea cheaply. Run it via `resovo receipt run` if computational.
6. **Escalate Go / No-Go Decision**: Present closest prior art, genuine delta, remaining unknowns, and a concrete recommendation (`Proceed`, `Narrow`, `Merge`, `Pause`, or `Stop`) for the human researcher to record a `Judgment(decision_type="go_no_go")`.
