# Resovo Intent: Challenge (Adversarial Review, Counterexamples & Progress)

**Goal:** Break the AI-reviewing-AI common-mode failure loop by pairing adversarial critique with executable verification, primary-source checks, and structured issue closure.

## Execution Loop

1. **Sync & compare versions**: Run `resovo sync` and (if comparing revisions) `resovo diff --project <id> <old_file> <new_file>`.
2. **Separate prose edits from scientific deltas**:
   - Check whether core claims, assumptions, theorems, or evidence actually improved.
   - Explicitly flag when a new revision changed text without adding evidence or closing open critical issues.
3. **Actively try to break the work**:
   - For analytical/math models: write and run a boundary/counterexample search script via `resovo receipt run`.
   - For empirical/engineering claims: verify real vs. synthetic/simulated boundaries; check whether claims over-generalize beyond the fixture.
   - For citations: verify exact existence, authors, venue, and whether the cited paper actually supports the claim.
4. **Register structured Issues**: Record each substantive defect via `resovo record issue` with concrete `closure_criteria` and `affected_ids`.
5. **Enforce strict closure**: Never mark a `critical` or `major` issue `RESOLVED` based on prose assertions alone — require a linked `RunReceipt` or `Judgment` ID (`resovo record issue-close --receipt <ID>`).
6. **Invoke Author Defense** (`references/author-defense.md`) whenever core theoretical originality or human ownership is unverified.
