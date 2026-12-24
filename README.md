# resovo.

**A personal research lab powered by AI agents.**

[![OVO Lab](https://img.shields.io/badge/OVO%20Lab-Research%20Kernel-0c0e0d)](https://roy-tong.github.io/ovo/en.html)
[![X @elliwoodtong](https://img.shields.io/badge/X-@elliwoodtong-black)](https://x.com/elliwoodtong)
[![OVO Discord](https://img.shields.io/badge/Discord-OVO%20Lab-5865F2)](https://discord.gg/UqrM8MCXb)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **Status:** `v1.3.3` (OVO Lab Founder Self-Use Track — Scientific Trust, Boundary-Aware Research Memory & Statistical Rigor). Verified in CI: 71 unit/adversarial tests across Linux (Python 3.9/3.12), macOS, and Windows, plus the L1 60-task kernel contract suite (`60/60 PASS`, 0.0 critical false acceptance). Sanitized, CLI-reproducible L2 pilot Study Bundles are published in [`docs/studies/`](docs/studies/v12-dual-model-pilot-20261217/README.md) (`resovo bench --study docs/studies/v12-dual-model-pilot-20261217/study-scores.json`); broader multi-rater L2/L3 longitudinal validation remains ongoing. Resovo gate passes never substitute for human peer review.

---

## Why Resovo?

Frontier models already read papers, derive equations, write simulation code, and draft manuscripts. What stronger reasoning alone does **not** guarantee for a long-horizon researcher:

- Whether an idea is genuinely novel or renames existing theory (**Worthiness & Originality**);
- Whether version 7 actually solved the open scientific defects of version 6 instead of polishing prose (**Progress**);
- Whether editing an assumption silently invalidated downstream theorems, receipts, or closed review issues (**Dependency Invalidation**);
- Whether manuscript claims and AI disclosures match real execution receipts and human scientific judgments (**Integrity**).

Resovo pairs a **thin deterministic Research Kernel** (Python 3.9+ stdlib, local-first JSONL/YAML + rebuildable SQLite) with **Host-Native Agentic Research Skills** (`Codex`, `Claude Code`, `Antigravity`, or any future MCP/CLI agent).

## Architecture

- **7 Typed Primitives**: `Constitution`, `Artifact`, `Claim`, `Evidence`, `Link`, `Issue`, `Judgment` (+ `ResearchEpisode` and OVO Family `ovo.capability-usage/1` & `resovo.cost-event/1`).
- **4 Kernel Services**: Versioned State & Passive Sync (`resovo sync`), Typed Dependency Invalidation, L2 Execution Receipts (`resovo receipt run`), and L1–L4 Graded Release Gate (`draft / research_accepted / review_ready / submission_ready`).
- **4 Top-Level Natural-Language Intents** (`skills/resovo/`): `Discover`, `Advance`, `Challenge`, `Deliver` + internal closed-book `author-defense` protocol.
- **Discovery, Progress, Portfolio & Economics**: 8-dimension opportunity screening, 7-layer Novelty Dossier, Constitution alignment & 5-axis Scientific Progress Report, primary-source reference extraction, cross-paper overlap detection, Research Economics ledger, and built-in regression bench (`resovo bench`).
- **11-Tool MCP Server**: `resovo-mcp` (stdio JSON-RPC 2.0, zero external dependencies).
- **OVO Family Interop**: Exports 10-item `Research Integrity Bundle` and `resovo.scientific-fact-pack/1` (with mandatory `scope`, `conditions`, `evidence_classes`, and `limitations`) for downstream communication tools such as Folovo.

## Quickstart

```bash
pip install -e .

# Initialize workspace or import an existing research repo in-place (zero files moved)
export RESOVO_HOME=./resovo-home
resovo import ./my-paper-repo --project paper-1 --title "My Paper" \
  --manuscript manuscript.md --archive-dir archives

# Run a real script and capture an L2 Execution Receipt
resovo receipt run --project paper-1 -- python3 verify.py

# Passively detect edits on disk & propagate typed invalidation
resovo sync --project paper-1

# Evaluate L1–L4 graded release gate
resovo gate --project paper-1 --scope submission_ready

# Export 10-item Research Integrity Bundle or OVO Scientific Fact Pack
resovo export --project paper-1 --format bundle
resovo export --project paper-1 --format fact-pack
```

## Run Tests

```bash
python3 -m unittest discover -s tests -v
```

## Evidence Boundaries

- Passing `resovo gate` checks declared L1–L4 consistency within the local capture boundary and does not replace external peer review.
- `RunReceipt` records command execution, environment, and hashes; it does not prove external real-world validity or uncaptured pre-run assumptions.
- Uncaptured legacy history is preserved as `UNCAPTURED_LEGACY` and stops automated claims of complete provenance until independently verified.
