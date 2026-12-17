# Resovo Skill Protocol: Author Defense, Independent Verification & Contribution Provenance

Load this protocol during **Challenge** or **Deliver** to uphold genuine human scientific accountability.

## Three Distinct Accountability Questions (Never Conflate)

| Question | Capability / Ledger | What Passing It Proves |
|---|---|---|
| **1. Does the author understand the paper?** | **Author Defense** (`decision_type="author_defense"`) | Comprehension of claims, assumptions, proofs, and boundaries. Does **not** by itself prove original contribution. |
| **2. Were derivations & experiments independently verified?** | **Independent Verification** (`claim_verification` / `EXTERNAL_REVIEWED` / independent `run_receipt`) | Technical soundness beyond same-codebase self-checks. |
| **3. What original scientific contributions came from the human during research?** | **Contribution Provenance Ledger** (`resovo provenance record` / `report`) | Incremental chronological record of human vs. AI steps (problem discovery, rejecting AI theories, proposing causal mechanisms, counterexamples, boundary revisions). |

## Closed-Book 10-Dimension Author Defense Interview

Before final `submission_ready` signoff, test the human researcher concisely across:
1. Core research question & real-world anomaly
2. Primary theoretical delta over closest prior art
3. Load-bearing assumptions & where they break
4. Proof logic of the main theorem/proposition
5. Identification / experimental design & threats to validity
6. Key competing literature (primary sources checked)
7. Strongest alternative explanation & how the paper bounds it
8. Explicit scope & external-validity limits
9. Substantive human scientific contributions (cross-checked against `resovo provenance report`)
10. AI assistance scope & verification boundary (zero over-claiming)

## Recording Rules

- Record incremental human/AI steps throughout the research lifecycle (`resovo provenance record --kind <kind> ...`).
- MCP agents MUST NOT commit `HUMAN_SIGNED` judgments or human provenance steps directly. Submit a proposal (`propose_human_approval=true`) and let the researcher confirm independently via `resovo signoff` or `resovo approve` (binding exact manuscript SHA-256 and claim versions).
