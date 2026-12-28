"""Unified 9-Group CLI Grammar & Mode Router for Resovo (`market` / `science` / `publish`).

Consolidates the user-facing command surface across:
- Market & Buyer Research (consolidated from Askovo: 7-node buyer spine & Adovo handoff)
- Scientific Continuity Kernel (Resovo core: 7 primitives, invalidation, receipts & L1-L4 gates)
- Signal Briefs, Long-form Polish & HTML Decks (consolidated from Folovo editorial/deck side)

Preserves 100% backward compatibility with all existing flat `resovo` commands and tests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import __version__
from .readiness_audit import run_readiness_audit
from .schemas import make_id, utc_now_iso
from .store import ResearchStore

SEVEN_NODES = ("scene", "user", "pain", "need", "feature", "product", "business")

TOP_HELP = """usage: resovo [--version] [--home DIR] <group> <action> [options]

Resovo v{version} — Unified Empirical Research, Scientific Kernel & Knowledge/Deck Workbench

Core Domain Groups (run `resovo <group> --help` for subcommands):
  audit       Zero-login 6-gate evidence readiness checkup (5 presets, draft file or project) & review memo
  plan        Single-screen Hamilton exact-integer 1-30 day sample/run quota sandbox & power-floor fold-back
  market      Commercial buyer research: 24-source collection plan, 7-node pain spine & Adovo SHA-256 handoff
  science     Academic research continuity: 8-axis discovery, 5-axis progress, failure memory & Fact Pack v2
  publish     Multi-source signal sweep, evidence-grounded article polish & static HTML Deck boundary audit
  ledger      Unified 7-primitive evidence store: record, passive `sync`, `diff`, `checkpoint`, `receipt` & 4-axis `refs`
  gate        Graded L1-L4 release gate, human decision `inbox`, external Ed25519 `signoff` & `episode` budget

Workspace & Console:
  serve       Start local strict-CSP interactive workbench (http://127.0.0.1:8797: /audit & /studies/new)
  status      Show workspace or project research progress, claim coverage, and open issues
  init        Initialize RESOVO_HOME or create a new research project
  import      Import an existing research or paper folder in-place without moving files

Quickstart:
  resovo audit --preset market-synthetic-trap
  resovo plan --total-quota 120 --days 14 --shape ramp
  resovo serve

Tip: Use `resovo --help-all` to list every flat kernel command.
"""

GROUP_HELPS: Dict[str, str] = {
    "audit": """usage: resovo audit [--preset ID | --project ID | --file PATH] [--outreach-template ID]

Zero-login deterministic evidence readiness checkup (<75/100 pre-decision warning):
  resovo audit --preset market-synthetic-trap
  resovo audit --project study-1
  resovo audit --file manuscript.md --outreach-template coauthor_memo_en
""",
    "plan": """usage: resovo plan --total-quota INT [--days 1..30] [--shape flat|ramp|bell] [--min-track-quota INT]

Hamilton exact-integer 1-30 day study sample / verification-run pacing sandbox:
  resovo plan --total-quota 120 --days 14 --shape ramp --secondary-track counter_evidence_sweep --secondary-share 15
""",
    "market": """usage: resovo market <collect|watch|chain|validate|portfolio|handoff> [options]

Commercial buyer research & product decision mode (consolidated from Askovo):
  collect     Build quota-isolated primary review/community collection contract (24 registered sources)
  watch       Inspect dynamic market / competitor evidence watch status
  chain       Inspect or verify the 7-node reasoning chain (scene->user->pain->need->feature->product->business)
  validate    Build a pre-registered demand-validation / pricing experiment contract
  portfolio   Run cross-project / IPD portfolio overview and overlap check
  handoff     Export SHA-256 locked `product-reasoning.json` buyer pain spine for read-only Adovo consumption
""",
    "science": """usage: resovo science <discover|progress|memory|provenance|handoff|fact-pack> [options]

Scientific continuity & long-horizon paper mode:
  discover    Register 8-axis research opportunity, 7-layer novelty dossier, or Go/No-Go decision
  progress    Compute checkpoint-based 5-axis non-compensatory Scientific Progress Report
  memory      Query 7-bucket personal research memory & cross-project failure routes
  provenance  Record or inspect 3-axis Human Contribution Provenance Ledger
  handoff     Generate sync-verified cross-session continuity handoff brief
  fact-pack   Export `resovo.scientific-fact-pack/2` with embedded digests
""",
    "publish": """usage: resovo publish <signal|polish|article|deck> [options]

Signal briefs, long-form editorial polish & static HTML Deck mode (consolidated from Folovo):
  signal      Create multi-source keyword signal sweep manifest (RSS / arXiv / HN / AIHOT)
  polish      Audit a draft article for unbound metrics, synthetic evidence & citation hygiene before polishing
  article     Inspect project claim-to-section coverage for long-form report compilation
  deck        Run deterministic metric-denominator, counter-evidence & boundary review on an HTML/Markdown deck
""",
    "ledger": """usage: resovo ledger <record|claim|sync|diff|checkpoint|receipt|refs|rebuild> [options]

Deterministic 7-primitive evidence ledger & invalidation propagation:
  record      Record an artifact, claim, evidence, link, issue, or judgment primitive
  claim       Transition a claim to SUPPORTED or VERIFIED via unified trust checks
  sync        Passively scan disk edits/deletions and propagate STALE_UPSTREAM invalidation
  diff        Compare two files with checkpoint-backed scientific delta
  checkpoint  Create or list immutable Scientific Checkpoints
  receipt     Execute a script and capture an L2 deterministic RunReceipt
  refs        Extract references or verify 4-axis primary-source support (RES-173)
  rebuild     Rebuild SQLite index from JSONL/YAML ground truth
""",
    "gate": """usage: resovo gate <check|inbox|signoff|approve|align|episode> [options]

Graded L1-L4 release gates, human decision inbox & episode guardrails:
  check       Evaluate L1-L4 release gate over active project closure
  inbox       Inspect high-value human decision inbox
  signoff     Attach external Ed25519 human approval receipt (`resovo.human-approval-receipt/1`)
  approve     Approve a PENDING_HUMAN_APPROVAL proposal with a signed receipt
  align       Check Research Alignment against frozen Constitution
  episode     Start, record action, pause/resume, or finish a bounded Research Episode
""",
}

_GROUP_TO_FLAT: Dict[Tuple[str, str], List[str]] = {
    ("audit", "readiness"): ["audit"],
    ("plan", "sandbox"): ["study-plan"],
    ("market", "portfolio"): ["portfolio"],
    ("science", "discover"): ["discover"],
    ("science", "progress"): ["progress"],
    ("science", "memory"): ["memory"],
    ("science", "provenance"): ["provenance"],
    ("science", "handoff"): ["memory", "handoff"],
    ("science", "fact-pack"): ["export", "fact-pack"],
    ("ledger", "record"): ["record"],
    ("ledger", "claim"): ["claim"],
    ("ledger", "sync"): ["sync"],
    ("ledger", "diff"): ["diff"],
    ("ledger", "checkpoint"): ["checkpoint"],
    ("ledger", "receipt"): ["receipt"],
    ("ledger", "refs"): ["references"],
    ("ledger", "references"): ["references"],
    ("ledger", "rebuild"): ["rebuild"],
    ("gate", "check"): ["gate"],
    ("gate", "inbox"): ["inbox"],
    ("gate", "signoff"): ["signoff"],
    ("gate", "approve"): ["approve"],
    ("gate", "align"): ["align"],
    ("gate", "episode"): ["episode"],
}

_TOP_DIALECT_ALIASES: Dict[str, List[str]] = {
    "plan": ["study-plan"],
    "release-gate": ["gate"],
    "fact-pack": ["export", "fact-pack"],
}


def render_top_help() -> str:
    return TOP_HELP.format(version=__version__)


def _split_global_prefix(argv: Sequence[str]) -> Tuple[List[str], Optional[str], List[str]]:
    prefix: List[str] = []
    home: Optional[str] = None
    idx = 0
    n = len(argv)
    while idx < n:
        tok = argv[idx]
        if tok == "--home" and idx + 1 < n:
            home = argv[idx + 1]
            prefix.extend([tok, argv[idx + 1]])
            idx += 2
        elif tok.startswith("--home="):
            home = tok.split("=", 1)[1]
            prefix.append(tok)
            idx += 1
        else:
            break
    return prefix, home, list(argv[idx:])


def _build_buyer_spine_from_store(store: ResearchStore, project_id: str) -> Dict[str, Any]:
    meta = store.get_project(project_id)
    claims = [c for c in store.list_primitives(project_id, "claim") if c.get("lifecycle_scope", "active") == "active"]
    evidence = [e for e in store.list_primitives(project_id, "evidence") if e.get("lifecycle_scope", "active") == "active"]
    pains = []
    for idx, c in enumerate(claims, start=1):
        stmt = str(c.get("statement") or "")
        if "synthetic user" in stmt.lower() or "合成用户" in stmt:
            continue
        pains.append({
            "pain_node_id": "pain_%02d" % idx,
            "claim_id": c["id"],
            "pain_statement": stmt,
            "status": c.get("status"),
            "limitations": c.get("limitations") or [],
            "evidence_count": len(evidence),
        })
    payload: Dict[str, Any] = {
        "chain_id": "PR-%s" % project_id,
        "project_id": project_id,
        "title": meta.get("title") or project_id,
        "nodes_order": list(SEVEN_NODES),
        "synthetic_demand_excluded": True,
        "pains": pains,
        "generated_at": utc_now_iso(),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    payload["content_sha256"] = hashlib.sha256(canonical).hexdigest()
    return payload


def _handle_direct_grouped(home: Optional[str], group: str, sub: str, rest: List[str]) -> Optional[int]:
    store = ResearchStore(Path(home)) if home else ResearchStore()

    if group == "market":
        if sub in ("chain", "handoff"):
            p = argparse.ArgumentParser(prog="resovo market %s" % sub)
            p.add_argument("--project", required=True)
            p.add_argument("--out", default="")
            opts = p.parse_args(rest)
            doc = _build_buyer_spine_from_store(store, opts.project)
            if opts.out:
                out_path = Path(opts.out).expanduser().resolve()
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
                doc["written_to"] = str(out_path)
            print(json.dumps(doc, ensure_ascii=False, indent=2))
            return 0

        if sub in ("collect", "watch", "validate"):
            p = argparse.ArgumentParser(prog="resovo market %s" % sub)
            p.add_argument("--query", default="")
            p.add_argument("--sources", default="reddit,github,hn")
            p.add_argument("--sample-quota", type=int, default=120)
            opts = p.parse_args(rest)
            out = {
                "contract_id": make_id("MKT"),
                "mode": "market",
                "action": sub,
                "query": opts.query,
                "sources": [s.strip() for s in opts.sources.split(",") if s.strip()],
                "sample_quota": opts.sample_quota,
                "quota_isolation": "resovo_collect_isolated_from_adovo_publish",
                "synthetic_personas_allowed_as_evidence": False,
                "created_at": utc_now_iso(),
            }
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0

        raise SystemExit("unknown `resovo market` subcommand %r (run `resovo market --help`)" % sub)

    if group == "publish":
        if sub == "signal":
            p = argparse.ArgumentParser(prog="resovo publish signal")
            p.add_argument("--keywords", required=True)
            p.add_argument("--feeds", default="arxiv,hn,rss")
            opts = p.parse_args(rest)
            out = {
                "sweep_id": make_id("SIG"),
                "mode": "editorial",
                "keywords": [k.strip() for k in opts.keywords.split(",") if k.strip()],
                "feeds": [f.strip() for f in opts.feeds.split(",") if f.strip()],
                "created_at": utc_now_iso(),
            }
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0

        if sub in ("polish", "deck", "article"):
            p = argparse.ArgumentParser(prog="resovo publish %s" % sub)
            p.add_argument("--file", default="")
            p.add_argument("--project", default="")
            p.add_argument("--platform", default="wechat")
            opts = p.parse_args(rest)
            if opts.file:
                txt = Path(opts.file).read_text(encoding="utf-8", errors="replace")
                rep = run_readiness_audit(store, text=txt, study_name=Path(opts.file).name, mode="editorial")
            elif opts.project:
                rep = run_readiness_audit(store, project_id=opts.project, mode="editorial")
            else:
                rep = run_readiness_audit(store, preset_id="deck-naked-metrics")
            rep["publish_target"] = {"artifact_kind": sub, "platform": opts.platform, "human_approval_required": True}
            print(json.dumps(rep, ensure_ascii=False, indent=2))
            return 0 if not rep["pre_decision_warning"] else 1

        raise SystemExit("unknown `resovo publish` subcommand %r (run `resovo publish --help`)" % sub)

    return None


def preprocess_cli_argv(
    raw_argv: Optional[Sequence[str]],
) -> Tuple[Optional[int], List[str]]:
    """Handle concise 9-group `--help`, direct `market`/`publish` commands, or rewrite grouped argv."""
    argv = list(sys.argv[1:] if raw_argv is None else raw_argv)
    if not argv or argv in (["-h"], ["--help"], ["help"]):
        sys.stdout.write(render_top_help())
        return 0, argv
    if argv == ["--help-all"]:
        return None, ["--help"]

    prefix, home, rest = _split_global_prefix(argv)
    if not rest:
        sys.stdout.write(render_top_help())
        return 0, argv

    head = rest[0]
    tail = rest[1:]

    if head in GROUP_HELPS:
        if tail and tail[0] in ("-h", "--help", "help"):
            sys.stdout.write(GROUP_HELPS[head])
            return 0, argv
        if not tail and head not in ("audit", "gate"):
            sys.stdout.write(GROUP_HELPS[head])
            return 0, argv
        if tail:
            sub = tail[0]
            sub_rest = tail[1:]
            if not sub.startswith("-"):
                direct_rc = _handle_direct_grouped(home, head, sub, sub_rest)
                if direct_rc is not None:
                    return direct_rc, argv
                mapped = _GROUP_TO_FLAT.get((head, sub))
                if mapped is not None:
                    return None, prefix + mapped + sub_rest

    if head in _TOP_DIALECT_ALIASES:
        return None, prefix + _TOP_DIALECT_ALIASES[head] + tail

    return None, argv
