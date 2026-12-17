---
name: resovo
description: Host-native AI Research Agent skill for Resovo (OVO Lab). Use when the user wants to discover worthy research questions, search competing causal hypotheses, check scientific novelty, allocate research time by Value of Information (VOI), advance an ongoing paper without drifting from its constitution, run adversarial scientific review/replays, conduct an Author Defense, or prepare verified submission deliverables and Integrity Bundles.
---

# Resovo — Host-Native Agentic Research Loop (`v1.2.0`)

Resovo is a **personal research lab powered by AI agents**. You (the Host Agent) supply intelligence and execution; Resovo's thin kernel (`resovo` CLI / `resovo-mcp`) supplies versioned scientific state, immutable Scientific Checkpoints, typed dependency invalidation, L2 execution receipts, Personal Research Memory, and L1–L4 paper-scoped dependency-closure release gates.

**Never turn Resovo into a clerical form-filling chore for the user.** The user speaks in research goals; *you* run the CLI/MCP primitives behind the scenes and interrupt the user only for genuine scientific judgments, constitution amendments, or final accountability signoffs.

## Natural-Language Research Intents

Route the user's request to the matching protocol in `references/`:

| Intent | Trigger examples | Reference protocol |
|---|---|---|
| **Discover** | "Is this idea worth studying?", "Find a publishable question from this observation" | `references/discover.md` |
| **Hypothesis Search** | "What rival mechanisms could explain this?", "Design a discriminating test" | `references/hypothesis-search.md` |
| **VOI Decision** | "What should I work on next week across my papers?", "Should I stop iterating?" | `references/voi-decision.md` |
| **Advance** | "Keep pushing this paper", "What is blocking real progress right now?", "Check if we drifted" | `references/advance.md` |
| **Challenge** | "Is this mechanism actually novel?", "Try to break this theorem", "Strict review v7 vs v6" | `references/challenge.md` |
| **Deliver** | "Audit AI usage", "Prepare submission", "Export Integrity Bundle or Fact Pack for Folovo" | `references/deliver.md` |

For independent human verification and authorship accountability (invoked inside **Challenge** or **Deliver**), load `references/author-defense.md`.

## Mandatory Agentic Loop Invariants (V1.2 Scientific Trust & Continuity)

1. **Always resume with memory + sync first (`resovo memory handoff` & `resovo sync`)**: Before judging status, editing, or re-running scripts, load the cross-session handoff (`resovo memory handoff --project <id>`) and sync on-disk files (`resovo sync --project <id>`). Never repeat already-passing L2 receipts whose inputs are unchanged, and never re-propose dead-end mechanisms already flagged in `failure_avoidance_warnings`.
2. **Anchor progress with Scientific Checkpoints (`resovo checkpoint create`)**: Compare against an immutable Scientific Checkpoint and distinguish **Knowledge Progress**, **Manuscript Progress**, and **Release Progress**. Never treat prose expansion or unchanged pre-existing evidence as verified scientific progress.
3. **Start a Research Episode (`resovo episode start`) and pass `episode_id`**: Declare intent, goal, success conditions, and budget (`budget=0` blocks immediately). Pass `episode_id` to `resovo_receipt_run` / `resovo_discover` / `resovo_record` so atomic budgets and permissions are enforced deterministically.
4. **Respect Proposal vs. Verification Authority**:
   - MCP agents may propose claims (`PROPOSED` / `OBSERVED`) and attach candidate evidence (`UNCHECKED`), but CANNOT self-stamp `VERIFIED` claims, `PASS` evidence, or deterministic `verified_against` links.
   - Run scripts with declared `--input` / `--output` files via `resovo receipt run` so input artifacts and `computed_from` invalidation links are registered automatically.
   - Respect 3-tier issue resolution (`EXECUTION_COMPLETED` → `EVIDENCE_ACCEPTED` → `SCIENTIFIC_ISSUE_RESOLVED`) and item-by-item `closure_criteria`.
5. **Isolate exploratory & rejected history and respect paper scope**: Tag exploratory hypotheses/runs with `lifecycle_scope="exploratory"` and refuted directions with `rejected_history`. Bind claims/evidence to `manuscript_id` when a project holds multiple papers so Paper A's gate is never polluted by Paper B.
6. **Never fabricate history or forge `HUMAN_SIGNED`**:
   - Missing pre-cutover history stays `UNCAPTURED_LEGACY`.
   - MCP tool `resovo_judgment` CANNOT commit `HUMAN_SIGNED`. Submit `propose_human_approval=true` (`PENDING_HUMAN_APPROVAL`) and ask the researcher to confirm independently via `resovo signoff` or `resovo approve` (generating a verifiable `approval_receipt_sha256` bound to current manuscript SHA-256 and every active claim version).
7. **Close every episode cleanly**: Run `resovo sync`, create a checkpoint when a real milestone lands, finish or pause the episode with a clear stop reason, and surface only high-VOI human decisions from `resovo inbox`.
