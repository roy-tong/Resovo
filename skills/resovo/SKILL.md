---
name: resovo
description: Host-native AI Research Agent skill for Resovo (OVO Lab). Use when the user wants to discover worthy research questions, search competing causal hypotheses, synthesize mechanisms across projects, check scientific novelty, allocate and calibrate research time by Value of Information (VOI), advance an ongoing paper without drifting from its constitution, run adversarial scientific review/replays, conduct an Author Defense, or prepare verified submission deliverables and Integrity Bundles.
---

# Resovo — Empirical Research, 7-Node Commercial Spine & Knowledge Publication Workbench (Pure-Rust Core)

Resovo is OVO Lab's unified empirical research & knowledge mainline (**3+1 Architecture**: uniting the 7-primitive deterministic **Research Kernel**, former **`Askovo`** 24-source buyer research & canonical `04-findings/product-reasoning.json` 7-node commercial pain spine, and former **`Folovo`** evidence-backed editorial state machine + native HTML / PDF / DOCX / PPTX / `ovo.deck-review/1` Deck compiler), running natively on `ovo resovo` / `resovo` (and compat aliases `askovo`, `folovo`) and `resovo-mcp` (zero Python runtime).

## Primary AI-Native Strategy & Research DAG Loop (`resovo-mcp` / `ovo resovo`)

1. **Situational Strategy Retrieval:** Reformulate the research/buyer/editorial goal, active assumptions, and methodological exclusions into `structured_intent` or 3–6 `expanded_queries` (**`ovo_strategy_search`** with `product: "resovo"` / `ovo_session_open` / `ovo_experience_catalog`).
2. **Bind Real Tools & Execute Typed DAG (`ovo_session_check` → `ovo_session_commit` → `ovo_session_execute`):** Query `ovo_experience_manage(op="list_executable_tools", product="resovo")` to bind every executable `ActionNode` to an exact registered `tool` ID (`resovo.decompose`, `resovo.pricing_validation`, `resovo.seven_node_chain`, `resovo.compile_pack`, `resovo.check_urls`, `resovo.review_deck`, `resovo.export_html`, `resovo.export_deck`, `resovo.export_pdf`, `resovo.export_docx`, `resovo.export_pptx`, `resovo.release_gate`, `resovo.deliver_pack`, `resovo.economics`) plus `expected_outputs` so disk artifacts are SHA-256 verified before any node returns `PASS`. Classify scientific judgments or author signoffs explicitly as `execution_kind: "human_step"` or `"host_step"`. Also persist workspaces via `ovo_resovo_workspace_op`.
3. **Dynamic Re-planning & Lesson Ingestion (`ovo_session_observe` / `ovo_experience_manage`):** Whenever an upstream theorem fails or a strategy is retracted, execution blocks fail-closed before running and `ovo_session_observe` invalidates only affected nodes. Ingest research lessons in natural language via `ovo_experience_manage(op="ingest")`.

**Never turn Resovo into a clerical form-filling chore for the user.** The user speaks in research goals; *you* run the CLI/MCP primitives behind the scenes and interrupt the user only for genuine scientific judgments, constitution amendments, or final accountability signoffs.

## Unified 9-Group CLI Quick Reference (`ovo resovo` / `resovo`)

- **Checkup & Pacing Sandbox**: `resovo audit [--preset ID | --project ID | --file PATH]` · `resovo plan --total-quota 120 --days 14 --shape ramp` · `resovo serve` (`:8797`)
- **Three Modes**: `resovo market <collect|watch|chain|validate|portfolio|handoff>` · `resovo science <discover|progress|memory|provenance|handoff|fact-pack>` · `resovo publish <signal|polish|article|deck>`
- **Evidence Kernel & Release Gate**: `resovo ledger <record|sync|diff|checkpoint|receipt|refs>` · `resovo gate <check|inbox|signoff|approve|episode>` (`--help-all` lists all flat commands)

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
   - For an Adovo/Verovo period revision, call `resovo_sync_diff(document=...)` (or `resovo impact`) with the JSON document and active `episode_id`; expire only registered dependencies and pass the resulting `resovo.decision-impact/1` back to Adovo for recommendation withdrawal.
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


## AI-Native Strategy & Execution Loop (v4 Rust Core)

When coordinating multi-session research plans via `ovo` CLI or MCP (`resovo-mcp` / `ovo mcp`):

1. **Host Semantic Reformulation:** Translate the research problem, assumptions, and explicit prohibitions into `facts`, `expanded_queries` (3–6 symptom/method queries), and authoritative `exclusions` before calling `ovo_session_open` (or inspecting `ovo_experience_catalog`).
2. **Bound Plans & Dependency Provenance:** Validate proposals via `ovo_session_check` → `ovo_session_commit`, attaching `strategy_ids` and `depends_on` on every node so assumption or constraint revisions propagate deterministically alongside `ovo_resovo_propagate` (`STALE_UPSTREAM` + stale signoff clearing).
3. **Observe & Selective Re-plan:** On assumption change, failure boundary discovery, or signoff revocation, invoke `ovo_session_observe` and re-plan only the invalidated nodes while keeping verified independent claims intact.
