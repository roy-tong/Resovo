# Resovo Three-Layer Architecture (Boat vs. Piling Discipline)

To ensure stronger foundation models lift Resovo like a boat instead of submerging it like a wooden piling, every capability is explicitly assigned to one of three architectural layers:

| Layer | Purpose | Current Resovo Modules / Components | Lifecycle Rule |
|---|---|---|---|
| **1. Permanent Layer — Scientific Infrastructure (Kernel)** | Deterministic state, provenance, tamper-evident snapshots, dependency invalidation, execution receipts, authority boundaries, closure release gates | `store.py`, `schemas.py`, `checkpoints.py`, `invalidation.py`, `sync.py`, `receipt.py`, `episodes.py`, `gate.py`, `provenance.py`, `pdf_text.py`, `exporter.py`, `mcp.py` | Maintained long-term; value compounds with accumulated research assets regardless of model generation. |
| **2. Evolvable Layer — Scientific Skills** | Active problem discovery, MVR design, 6-attack Novelty Adversary, adversarial peer review, 3-axis Author Defense & Provenance interviewing | `skills/resovo/SKILL.md`, `references/discover.md`, `references/advance.md`, `references/challenge.md`, `references/deliver.md`, `references/author-defense.md` | Updated, simplified, or retired cleanly as Host Agent reasoning improves. |
| **3. Temporary Layer — Retirable Heuristics** | Cheap deterministic lexical screening signals tagged explicitly with `architecture_layer: "temporary_heuristic"` | Lexical token overlap in `progress.py:check_alignment()`, filename role heuristics in `sync.py:_infer_role()` | Must prove net gain against Host+FullWorkspace (`A1/B1`) via `resovo bench` & `evaluate_six_arm_study()`; retire immediately when superseded. |

## Boundary

- Never hard-code subjective scientific judgment or LLM orchestration loops into the Permanent Kernel.
- Keep zero external mandatory dependencies in the core kernel (`dependencies = []`) and stay within the OVO Family ceiling (<= 15 MCP tools, <= 1,500 lines/file).
