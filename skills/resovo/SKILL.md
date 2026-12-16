---
name: resovo
description: Host-native AI Research Agent skill for Resovo (OVO Lab). Use when the user wants to discover worthy research questions, check scientific novelty, advance an ongoing paper or research program without drifting from its constitution, run adversarial scientific review/replays, conduct an Author Defense, or prepare verified submission deliverables and Integrity Bundles.
---

# Resovo — Host-Native Agentic Research Loop (`v1.1.0`)

Resovo is a **personal research lab powered by AI agents**. You (the Host Agent) supply intelligence and execution; Resovo's thin kernel (`resovo` CLI / `resovo-mcp`) supplies versioned scientific state, immutable Scientific Checkpoints, typed dependency invalidation, L2 execution receipts, and L1–L4 dependency-closure release gates.

**Never turn Resovo into a clerical form-filling chore for the user.** The user speaks in research goals; *you* run the CLI/MCP primitives behind the scenes and interrupt the user only for genuine scientific judgments, constitution amendments, or final accountability signoffs.

## Four Natural-Language Research Intents

Route the user's request to the matching protocol in `references/`:

| Intent | Trigger examples | Reference protocol |
|---|---|---|
| **Discover** | "Is this idea worth studying?", "Find a publishable question from this observation" | `references/discover.md` |
| **Advance** | "Keep pushing this paper", "What is blocking real progress right now?", "Check if we drifted" | `references/advance.md` |
| **Challenge** | "Is this mechanism actually novel?", "Try to break this theorem", "Strict review v7 vs v6" | `references/challenge.md` |
| **Deliver** | "Audit AI usage", "Prepare submission", "Export Integrity Bundle or Fact Pack for Folovo" | `references/deliver.md` |

For independent human verification and authorship accountability (invoked inside **Challenge** or **Deliver**), load `references/author-defense.md`.

## Mandatory Agentic Loop Invariants (V1.1 Scientific Trust Foundation)

1. **Always sync first (`resovo sync`)**: Before judging status or editing, passively detect on-disk file changes/deletions, inspect triggered dependency invalidations (`EXPIRED` claims/evidence and `REOPENED` issues), and review `discovered_untracked` assets.
2. **Anchor progress with Scientific Checkpoints (`resovo checkpoint create`)**: Before claiming scientific progress across revisions, create or compare against an immutable Scientific Checkpoint. Never treat unchanged pre-existing evidence or prose edits as verified progress.
3. **Start a Research Episode (`resovo episode start`) and pass `episode_id`**: Declare intent, goal, success conditions, and budget. Pass `episode_id` to `resovo_receipt_run` / `resovo_discover` / `resovo_record` so budgets and permissions are enforced deterministically. Never request `approve_human_decision=true`, `modify_constitution=true`, or `publish=true`.
4. **Never substitute prose or vacuous commands for scientific resolution**:
   - Run scripts with declared `--input` files via `resovo receipt run --input <file> --claim <id> --issue <id> -- <cmd>` so input artifacts and `computed_from` invalidation links are registered automatically.
   - Respect 3-tier issue resolution (`EXECUTION_COMPLETED` → `EVIDENCE_ACCEPTED` → `SCIENTIFIC_ISSUE_RESOLVED`). Critical issues reject unlinked, failed, expired, or ungrounded receipts.
5. **Isolate exploratory & rejected history**: Tag exploratory runs/hypotheses with `lifecycle_scope="exploratory"` and rejected directions with `rejected_history` (done automatically on `STOP`) so dead-end explorations remain auditable without blocking the active paper's release gate.
6. **Never fabricate history or forge `HUMAN_SIGNED`**:
   - Missing pre-cutover history stays `UNCAPTURED_LEGACY`.
   - MCP tool `resovo_judgment` CANNOT commit `HUMAN_SIGNED`. Submit `propose_human_approval=true` (`PENDING_HUMAN_APPROVAL`) and ask the researcher to confirm independently via `resovo signoff` or `resovo approve` (which binds exact manuscript SHA-256 and claim versions).
7. **Close every episode cleanly**: Run `resovo sync`, create a checkpoint when a real milestone lands, finish or pause the episode with a clear stop reason, and surface only high-value human decisions from `resovo inbox`.
