# Resovo Skill Protocol: Challenge (Adversarial Review & Novelty Adversary)

Load this protocol when the user asks to stress-test a theorem, challenge originality, run a strict version comparison, or simulate harsh peer review.

## Part 1 — Novelty Adversary (Attempt to DISPROVE Originality)

Your job is **not** to flatter the paper with novelty bullet points; your job is to **try to prove the claim is NOT novel**. Only contributions surviving explicit adversarial attack and grounded in verified (`PASS`) primary literature may stand.

Run all **6 Adversarial Novelty Attacks** and record results via `resovo_discover(op="novelty", layer_assessments=..., adversarial_attacks=...)`:

| Attack Key | Target AI "Novelty" Claim | How to Attack |
|---|---|---|
| `concept_renaming` | New concept/term | Search different terminology for the exact same construct across disciplines. |
| `direct_deduction` | New theorem/theory | Attempt to derive it directly as a corollary of an established model. |
| `variable_substitution` | New mathematical model | Check whether it reduces to a change of variables or special case of prior art. |
| `cross_discipline_isomorphism` | New causal mechanism | Search economics, CS, OR, and statistics for isomorphic mechanisms under other names. |
| `existing_empirical_result` | New empirical finding | Check primary papers for equivalent findings on similar settings. |
| `no_new_testable_prediction` | Theory extension | Check whether added assumptions generate any new falsifiable prediction. |

**Hard Kernel Rule**: Any novelty layer (`N1`–`N7`) or adversarial `SURVIVED` claim without verified (`PASS`) `literature_primary` evidence is automatically downgraded to `UNCHECKED`.

## Part 2 — Strict Version Diff & Issue Enforcement

1. Run `resovo sync` and compare against the baseline Scientific Checkpoint (`resovo progress --from-checkpoint <label>`).
2. Flag prose-only edits explicitly (`TEXT_CHANGED_NO_NEW_VERIFICATION`) and check `trajectory.plateau_detected` for diminishing returns (`STOP_PROSE_POLISHING` / `PIVOT_NARROW_OR_STOP`).
3. Log every discovered flaw as a typed `Issue` (`counterexample`, `novelty_challenge`, `review_defect`, `disclosure_mismatch`) linked to `affected_ids`.
4. Never close a critical/major issue with an unlinked or vacuous receipt (`EXECUTION_COMPLETED` ≠ `SCIENTIFIC_ISSUE_RESOLVED`).
