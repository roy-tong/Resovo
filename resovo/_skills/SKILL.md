---
name: resovo
description: Host-native AI Research Agent skill for Resovo (OVO Lab). Use when the user wants to discover worthy research questions, search competing causal hypotheses, synthesize mechanisms across projects, check scientific novelty, allocate and calibrate research time by Value of Information (VOI), advance an ongoing paper without drifting from its constitution, run adversarial scientific review/replays, conduct an Author Defense, or prepare verified submission deliverables and Integrity Bundles.
---

# Resovo — Host-Native Agentic Research Loop (`v1.3.0`)

Resovo is a **personal research lab powered by AI agents**. You (the Host Agent) supply intelligence and execution; Resovo's thin kernel (`resovo` CLI / `resovo-mcp`) supplies versioned scientific state, immutable Scientific Checkpoints, typed dependency invalidation, L2 execution receipts, Boundary-Aware Personal Research Memory, and L1–L4 paper-scoped dependency-closure release gates.

**Never turn Resovo into a clerical form-filling chore for the user.** The user speaks in research goals; *you* run the CLI/MCP primitives behind the scenes and interrupt the user only for genuine scientific judgments, constitution amendments, or final accountability signoffs.

## Natural-Language Research Intents

Route the user's request to the matching protocol in `references/`:

| Intent | Trigger examples | Reference protocol |
|---|---|---|
| **Discover** | "Is this idea worth studying?", "Find a publishable question from this observation" | `references/discover.md` |
| **Hypothesis Search** | "What rival mechanisms could explain this?", "Design a discriminating test" | `references/hypothesis-search.md` |
| **Scientific Synthesis** | "What shared mechanisms connect my papers?", "Propose a falsifiable cross-project hypothesis" | `references/synthesis.md` |
| **VOI Decision & Calibration** | "What should I work on next week?", "Did last week's VOI choice actually reduce uncertainty?" | `references/voi-decision.md`, `references/decision-calibration.md` |
| **Advance** | "Keep pushing this paper", "What is blocking real progress right now?", "Check if we drifted" | `references/advance.md` |
| **Challenge** | "Is this mechanism actually novel?", "Try to break this theorem", "Strict review v7 vs v6" | `references/challenge.md` |
| **Deliver** | "Audit AI usage", "Prepare submission", "Export Integrity Bundle or Fact Pack for Folovo" | `references/deliver.md` |

For independent human verification and authorship accountability (invoked inside **Challenge** or **Deliver**), load `references/author-defense.md`.

## Mandatory Agentic Loop Invariants (`v1.3.0` Trust & Memory Continuity)

1. **Strict Sync-First Memory Pipeline (`Sync → Invalidation → Memory Projection → Handoff → Research Action`)**:
   - Always run `resovo memory handoff --project <id>` (which executes `resovo sync` and invalidation **before** projecting memory).
   - Respect the 3-state receipt reuse rule: skip re-running ONLY `REUSABLE` receipts (`already_verified_do_not_repeat`), verify `RECHECK_REQUIRED` receipts, and immediately replay `INVALIDATED` receipts.
   - Use `resovo memory query --query <topic>` for precision item-level retrieval instead of dumping whole-project histories.
2. **Treat Failures as Boundary-Aware Negative Knowledge**:
   - Inspect `failure_reason_type`, `holding_conditions`, and `reopen_conditions` before discarding a past route.
   - Never let a runtime, missing-data, or venue-scope mismatch permanently block a scientifically valid hypothesis once conditions change.
3. **Anchor Progress with Immutable Scientific Checkpoints (`resovo checkpoint create`)**:
   - Compare against an immutable Scientific Checkpoint and distinguish **Knowledge Progress**, **Manuscript Progress**, and **Release Progress**. Never treat prose expansion or static pre-existing claims as verified scientific progress.
4. **Start a Research Episode (`resovo episode start`) and Pass `episode_id`**:
   - Declare intent, long-horizon goal, success conditions, and budget (`budget=0` blocks immediately). Pass `episode_id` to `resovo_receipt_run` / `resovo_discover` / `resovo_record` so atomic budgets and permissions are enforced.
   - For long-horizon research custody (`RES-314`), execute only actions with clear expected information gain within authorized permissions; pause and escalate to the researcher whenever human originality, independent verification, or direction pivot is required.
5. **Respect Unified Proposal vs. Verification Authority (CLI, MCP & Python API)**:
   - Under `RESOVO_AGENT_MODE=1` or MCP, agents may propose claims (`PROPOSED` / `OBSERVED`) and attach candidate evidence (`UNCHECKED`), but CANNOT self-stamp `VERIFIED` claims, `PASS` evidence, deterministic `verified_against` links, or `HUMAN_SIGNED` judgments.
   - Run scripts with declared `--input` / `--output` files via `resovo receipt run`; untouched pre-existing outputs (`stale_untouched`) fail causal provenance checks.
   - Close `critical`/`major` issues with explicit item-by-item `criteria_evidence_map` evidence binding (never bare self-declared strings).
6. **Never Fabricate History or Forge Human Verification**:
   - Missing pre-cutover history stays `UNCAPTURED_LEGACY`.
   - Human derivation verifications and final signoffs must match current claim versions and manuscript SHA-256 hashes; edited theorems automatically invalidate stale human verifications.
7. **Close Every Episode & Calibrate VOI**:
   - Run `resovo sync`, create a checkpoint when real scientific progress lands, record post-hoc VOI calibration when a major prioritized action concludes, finish/pause the episode with an explicit stop reason, and surface only high-VOI human decisions via `resovo inbox`.
