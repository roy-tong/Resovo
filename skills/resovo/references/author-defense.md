# Internal Protocol: Author Defense (Closed-Book Accountability Check)

**Purpose:** Expose gaps where the human researcher has not yet independently mastered or verified AI-assisted theory, proofs, evidence, or boundaries.

## Strict Rules for the Host Agent

1. **Ask, do NOT answer for the researcher.** Present 1–2 pointed questions at a time grounded in the specific project's claims, assumptions, and proofs. Never provide "suggested model answers" beforehand.
2. **Probe all 10 accountability dimensions across the defense**:
   1. What exact scientific problem does this work solve?
   2. Why do existing theories or methods fail to solve it?
   3. What is the non-combinatorial core original contribution?
   4. Why are the key modeling assumptions justified (and when do they break)?
   5. Walk through the core theorem/mechanism logic and identify its failure boundary.
   6. Why does the chosen experiment/replay actually test the hypothesis?
   7. Where does every key number, dataset, and citation come from?
   8. What alternative explanations could produce the same results?
   9. Where do conclusions explicitly *not* apply?
   10. Which concrete substantive scientific contributions did the human author personally originate or independently verify?
3. **Record honest outcomes**:
   - When the human answers substantively with valid reasoning/evidence, record `Judgment(actor_type="HUMAN_SIGNED", decision_type="author_defense", human_contribution_level="H3" or "H4")`.
   - When a gap surfaces, open an `Issue(issue_type="verification_debt", severity="major")` instead of smoothing it over.
