# Resovo

**Empirical market truth, deterministic scientific continuity, and verifiable deliverables — on one research ledger.**

[![OVO Lab](https://img.shields.io/badge/OVO%20Lab-Research%20Engine-0c0e0d)](https://roy-tong.github.io/ovo/resovo/en.html)
[![X @elliwoodtong](https://img.shields.io/badge/X-@elliwoodtong-black)](https://x.com/elliwoodtong)
[![OVO Discord](https://img.shields.io/badge/Discord-OVO%20Lab-5865F2)](https://discord.gg/UqrM8MCXb)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

<p><a href="README.zh-CN.md">简体中文</a> · <a href="https://roy-tong.github.io/ovo/resovo/en.html">Product Page</a> · <a href="https://roy-tong.github.io/en/academic/">OVO Lab Research Portal</a></p>

> **OVO Lab Product Consolidation (2026-12):** Resovo (`v1.3.6` kernel, advancing to `v2.0` unified Rust runtime) is now OVO Lab's single unified research and knowledge engine — consolidating **[Askovo](https://github.com/roy-tong/Askovo)** (24-source primary market/user research, seven-node buyer-pain reasoning chain, demand validation & IPD portfolio decisions) and **[Folovo](https://github.com/roy-tong/Folovo)** research/publishing workflows (multi-source industry signal sweeps, sourced essays & static HTML decks) onto one deterministic research ledger.

---

## Why Resovo?

Frontier models already summarize markets, derive equations, write simulation scripts, and draft 40-page reports in minutes. What general reasoning alone still **cannot** guarantee across real commercial bets and long-horizon academic papers:

- **Primary Empirical Truth vs. Plausible Guesswork** (*Market Mode, merged from Askovo*): Separating real user behavior and counterexamples from simulated personas or wishlists, and maintaining the canonical buyer-pain graph consumed downstream by **[Adovo](https://github.com/roy-tong/Adovo)**.
- **Worthiness, Progress & Dependency Invalidation** (*Science Mode*): Knowing whether version 7 actually solved the scientific defects of version 6, and automatically flagging affected theorems, ad angles, or closed review issues whenever an upstream assumption changes.
- **Sourced Briefs & Static HTML Decks** (*Publishing Mode, merged from Folovo*): Stopping when primary sources are thin, checking every number against original excerpts, and compiling reviewable decision briefs, platform essays, and static HTML decks.

## Unified Architecture

- **7 Typed Primitives**: `Constitution`, `Artifact`, `Claim`, `Evidence`, `Link`, `Issue`, `Judgment` (+ `ResearchEpisode`, seven-node commercial reasoning chain `Scene → User → Pain → Need → Feature → Product → Business`, and OVO telemetry `ovo.capability-usage/1`).
- **Unified Sources & Continuous Watch**: 24 community & review connectors, AIHOT / AI News Radar / RSS / arXiv / Hacker News signal sweeps, and primary-source literature ingestion.
- **4 Deterministic Kernel Services**: Versioned State & Passive Sync (`resovo sync`), Typed Dependency Invalidation, L2 Execution Receipts (`resovo receipt run`), and L1–L4 Graded Release Gates (`draft / research_accepted / review_ready / submission_ready`).
- **Host-Native CLI & MCP (`resovo-mcp`)**: Local-first CLI + compact stdio JSON-RPC 2.0 MCP server working natively inside `Codex`, `Claude Code`, `Antigravity`, or any MCP host; legacy `askovo` and `folovo` CLI invocations remain supported via native compatibility shims.
- **OVO Lab Three-Core Interop**: Exports hash-pinned buyer-pain graphs (`product-reasoning.json`) and `resovo.scientific-fact-pack/1` to **Adovo**, and execution/proof bundles to **[Verovo](https://github.com/roy-tong/Verovo)**.

## Quickstart

```bash
pip install -e .

# Initialize workspace or import an existing study / paper repo in-place (zero files moved)
export RESOVO_HOME=./resovo-home
resovo import ./my-research-repo --project study-1 --title "Demand & Paper Study" \
  --manuscript manuscript.md --archive-dir archives

# Run a verification or analysis script and capture an L2 Execution Receipt
resovo receipt run --project study-1 -- python3 verify.py

# Passively detect edits on disk & propagate typed invalidation downstream
resovo sync --project study-1

# Replay a versioned Adovo/Verovo period and expire only registered dependencies
resovo impact --project study-1 --input period-recalculation.json --output decision-impact.json

# Evaluate L1–L4 graded release gate
resovo gate --project study-1 --scope submission_ready

# Export Research Integrity Bundle or Scientific Fact Pack
resovo export --project study-1 --format bundle
resovo export --project study-1 --format fact-pack
```

## Run Tests

```bash
python3 -m unittest discover -s tests -v
```

## Evidence Boundaries

- Passing `resovo gate` checks declared L1–L4 consistency within the local capture boundary and does not replace external human peer review or real market adoption.
- Simulated users never count as demand evidence, and convenience samples never support market-size claims.
- `RunReceipt` records command execution, environment, and hashes; uncaptured legacy history stays `UNCAPTURED_LEGACY` until independently verified.
