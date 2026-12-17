# Resovo Intent: Deliver (Graded Gate, Integrity Bundle & OVO Handoff)

**Goal:** Ensure delivered manuscripts, disclosures, and downstream communications match the verified ledger with zero over-claiming.

## Execution Loop

1. **Sync workspace**: Run `resovo sync --project <id>` so every tracked artifact hash matches disk.
2. **Run Graded Gate**:
   - Use `resovo gate --project <id> --scope review_ready` before sharing with human collaborators/reviewers.
   - Use `resovo gate --project <id> --scope submission_ready` before journal/conference submission.
3. **Inspect L1–L4 blockers strictly**:
   - **L1**: Re-sync drifted artifacts.
   - **L2**: Replay failed or expired `RunReceipt`s via `resovo receipt run`.
   - **L3**: Resolve open critical/major issues and complete pending human adjudication tables.
   - **L4**: Fix any over-claiming statements (e.g., claiming independent derivation checks without `HUMAN_SIGNED` / `EXTERNAL_REVIEWED` receipts), ensure target-venue-accurate AI disclosure is present, and obtain human author signoff (`resovo record judgment --actor-type HUMAN_SIGNED --decision-type signoff ...`).
4. **Export deliverables**:
   - **Research Integrity Bundle (10 items)**: `resovo export --project <id> --format bundle --scope <scope>`.
   - **Scientific Fact Pack (for Folovo / outreach)**: `resovo export --project <id> --format fact-pack`. Only `OBSERVED / SUPPORTED / VERIFIED` claims are exported, always bundled with `scope`, `evidence_classes`, `conditions`, and `limitations`.
5. **Boundary reminder**: Passing a Resovo gate verifies internal ledger consistency and declared checks; it does not substitute for external peer review or guarantee publication acceptance.
