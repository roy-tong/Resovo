"""Resovo MCP Server (Stdio JSON-RPC 2.0, zero external dependencies).

Strictly respects the OVO Family MCP tool ceiling (<= 15 tools):
exposes 11 focused domain tools so Host Agents (Codex, Claude Code,
Antigravity, etc.) drive Resovo cleanly without tool bloat.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__
from .cli import _inbox_payload, _status_payload
from .discovery import build_novelty_dossier, register_opportunity
from .economics import build_economics_report
from .episodes import finish_episode, record_episode_action, start_episode
from .exporter import export_integrity_bundle, export_scientific_fact_pack
from .gate import evaluate_gate
from .literature import extract_and_register_references
from .portfolio import portfolio_overview
from .progress import build_progress_report, check_alignment
from .receipt import run_receipt
from .schemas import Claim, Evidence, Issue, Judgment, Link, make_id
from .store import ResearchStore
from .sync import diff_files_and_state, sync_workspace

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "resovo_status",
        "description": "Read Resovo workspace or project status, claim counts, open issues, active episodes, and human decision inbox.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "include_inbox": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "resovo_sync_diff",
        "description": "Passively sync tracked workspace files on disk (triggering typed dependency invalidation) or diff two file versions.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id"],
            "properties": {
                "project_id": {"type": "string"},
                "file_a": {"type": "string"},
                "file_b": {"type": "string"},
            },
        },
    },
    {
        "name": "resovo_record",
        "description": "Record a typed scientific primitive (claim, evidence, link, issue, or issue_close) into the Research Graph.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "kind", "payload"],
            "properties": {
                "project_id": {"type": "string"},
                "kind": {"type": "string", "enum": ["claim", "evidence", "link", "issue", "issue_close"]},
                "payload": {"type": "object"},
            },
        },
    },
    {
        "name": "resovo_receipt_run",
        "description": "Execute a real command/script and record an L2 RunReceipt Evidence node with hashes and exit code.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "command"],
            "properties": {
                "project_id": {"type": "string"},
                "command": {"type": "array", "items": {"type": "string"}},
                "cwd": {"type": "string"},
                "claim_ids": {"type": "array", "items": {"type": "string"}},
                "summary": {"type": "string"},
            },
        },
    },
    {
        "name": "resovo_episode",
        "description": "Start, record an action on, or finish a goal-driven Research Episode with budget & permission guardrails.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "op"],
            "properties": {
                "project_id": {"type": "string"},
                "op": {"type": "string", "enum": ["start", "action", "finish"]},
                "episode_id": {"type": "string"},
                "intent": {"type": "string"},
                "goal": {"type": "string"},
                "action": {"type": "string"},
                "budget_key": {"type": "string"},
                "status": {"type": "string"},
                "stop_reason": {"type": "string"},
            },
        },
    },
    {
        "name": "resovo_judgment",
        "description": "Record an explicit Judgment (AI_PROPOSED, MACHINE_VERIFIED, HUMAN_SIGNED, EXTERNAL_REVIEWED). Never forge HUMAN_SIGNED without human input.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "actor_type", "actor_name", "decision_type", "summary"],
            "properties": {
                "project_id": {"type": "string"},
                "actor_type": {"type": "string"},
                "actor_name": {"type": "string"},
                "decision_type": {"type": "string"},
                "summary": {"type": "string"},
                "rationale": {"type": "string"},
                "target_ids": {"type": "array", "items": {"type": "string"}},
                "human_contribution_level": {"type": "string", "default": "N/A"},
            },
        },
    },
    {
        "name": "resovo_gate",
        "description": "Run the L1–L4 graded scientific release gate (draft / research_accepted / review_ready / submission_ready).",
        "inputSchema": {
            "type": "object",
            "required": ["project_id"],
            "properties": {
                "project_id": {"type": "string"},
                "scope": {"type": "string", "default": "submission_ready"},
                "target_venue": {"type": "string", "default": ""},
            },
        },
    },
    {
        "name": "resovo_export",
        "description": "Export a 10-item Research Integrity Bundle or an OVO Family Scientific Fact Pack for Folovo.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "format"],
            "properties": {
                "project_id": {"type": "string"},
                "format": {"type": "string", "enum": ["bundle", "fact-pack"]},
                "scope": {"type": "string", "default": "submission_ready"},
            },
        },
    },
    {
        "name": "resovo_discover",
        "description": "Register a candidate research opportunity, build a 7-layer Novelty Dossier, or extract manuscript references.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "op"],
            "properties": {
                "project_id": {"type": "string"},
                "op": {"type": "string", "enum": ["opportunity", "novelty", "extract_references"]},
                "statement": {"type": "string"},
                "claim_id": {"type": "string"},
                "dimensions": {"type": "object"},
                "mvr_plan": {"type": "array", "items": {"type": "string"}},
            },
        },
    },
    {
        "name": "resovo_progress",
        "description": "Compute 5-axis non-compensatory Scientific Progress Report and Constitution Alignment check.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id"],
            "properties": {
                "project_id": {"type": "string"},
                "include_alignment": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "resovo_portfolio_economics",
        "description": "Summarize cross-paper portfolio health, artifact/claim overlap, and Research Economics cost/value metrics.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
            },
        },
    },
]


def dispatch_tool(store: ResearchStore, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "resovo_status":
        pid = args.get("project_id")
        res = _status_payload(store, pid)
        if pid and args.get("include_inbox"):
            res["inbox"] = _inbox_payload(store, pid)
        return res

    if name == "resovo_sync_diff":
        pid = args["project_id"]
        if args.get("file_a") and args.get("file_b"):
            return diff_files_and_state(store, pid, Path(args["file_a"]), Path(args["file_b"]))
        return sync_workspace(store, pid)

    if name == "resovo_record":
        pid = args["project_id"]
        kind = args["kind"]
        p = dict(args["payload"])
        if kind == "claim":
            c = Claim(
                id=p.get("id") or make_id("CLM"),
                project_id=pid,
                claim_type=p["claim_type"],
                statement=p["statement"],
                status=p.get("status", "PROPOSED"),
                scope=p.get("scope", ""),
                conditions=p.get("conditions", []),
                limitations=p.get("limitations", []),
                origin_actor=p.get("origin_actor", "AI_PROPOSED"),
            )
            return store.put_primitive("claim", c.to_dict())
        if kind == "evidence":
            e = Evidence(
                id=p.get("id") or make_id("EVID"),
                project_id=pid,
                evidence_class=p["evidence_class"],
                summary=p["summary"],
                verification_status=p.get("verification_status", "UNCHECKED"),
                source_citation=p.get("source_citation", ""),
                limitations=p.get("limitations", []),
            )
            return store.put_primitive("evidence", e.to_dict())
        if kind == "link":
            lk = Link(
                id=p.get("id") or make_id("LNK"),
                project_id=pid,
                source_id=p["source_id"],
                target_id=p["target_id"],
                relation=p["relation"],
                confidence=p.get("confidence", "registered_deterministic"),
                note=p.get("note", ""),
            )
            return store.put_primitive("link", lk.to_dict())
        if kind == "issue":
            iss = Issue(
                id=p.get("id") or make_id("ISS"),
                project_id=pid,
                issue_type=p["issue_type"],
                severity=p.get("severity", "major"),
                title=p["title"],
                description=p.get("description", ""),
                affected_ids=p.get("affected_ids", []),
                closure_criteria=p.get("closure_criteria", []),
            )
            return store.put_primitive("issue", iss.to_dict())
        if kind == "issue_close":
            return store.close_issue(
                pid,
                p["issue_id"],
                receipt_ids=p.get("receipt_ids", []),
                closed_by=p.get("closed_by", "agent"),
                actor_type=p.get("actor_type", "MACHINE_VERIFIED"),
                note=p.get("note", ""),
            )
        raise ValueError(f"Unsupported kind: {kind}")

    if name == "resovo_receipt_run":
        return run_receipt(
            store,
            args["project_id"],
            args["command"],
            cwd=Path(args["cwd"]) if args.get("cwd") else None,
            claim_ids=args.get("claim_ids"),
            summary=args.get("summary", ""),
        )

    if name == "resovo_episode":
        pid = args["project_id"]
        op = args["op"]
        if op == "start":
            return start_episode(store, pid, args["intent"], args["goal"])
        if op == "action":
            return record_episode_action(
                store, pid, args["episode_id"], args["action"], budget_key=args.get("budget_key")
            )
        if op == "finish":
            return finish_episode(
                store,
                pid,
                args["episode_id"],
                status=args.get("status", "COMPLETED"),
                stop_reason=args.get("stop_reason", "sufficient_evidence"),
            )
        raise ValueError(f"Unsupported episode op: {op}")

    if name == "resovo_judgment":
        j = Judgment(
            id=make_id("JDG"),
            project_id=args["project_id"],
            actor_type=args["actor_type"],
            actor_name=args["actor_name"],
            decision_type=args["decision_type"],
            summary=args["summary"],
            rationale=args.get("rationale", ""),
            target_ids=args.get("target_ids", []),
            human_contribution_level=args.get("human_contribution_level", "N/A"),
        )
        return store.put_primitive("judgment", j.to_dict())

    if name == "resovo_gate":
        return evaluate_gate(
            store,
            args["project_id"],
            scope=args.get("scope", "submission_ready"),
            target_venue=args.get("target_venue", ""),
        )

    if name == "resovo_export":
        if args["format"] == "bundle":
            return export_integrity_bundle(store, args["project_id"], scope=args.get("scope", "submission_ready"))
        return export_scientific_fact_pack(store, args["project_id"])

    if name == "resovo_discover":
        pid = args["project_id"]
        op = args["op"]
        if op == "opportunity":
            return register_opportunity(
                store,
                pid,
                args["statement"],
                dimensions=args.get("dimensions"),
                mvr_plan=args.get("mvr_plan"),
            )
        if op == "novelty":
            return build_novelty_dossier(store, pid, args["claim_id"])
        if op == "extract_references":
            return extract_and_register_references(store, pid)
        raise ValueError(f"Unsupported discover op: {op}")

    if name == "resovo_progress":
        pid = args["project_id"]
        res = build_progress_report(store, pid)
        if args.get("include_alignment", True):
            res["alignment"] = check_alignment(store, pid)
        return res

    if name == "resovo_portfolio_economics":
        pid = args.get("project_id")
        return {
            "portfolio": portfolio_overview(store),
            "economics": build_economics_report(store, pid),
        }

    raise KeyError(f"Unknown MCP tool: {name}")


def handle_rpc(store: ResearchStore, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "resovo-mcp", "version": __version__},
                "capabilities": {"tools": {}},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}
    if method == "tools/call":
        try:
            out = dispatch_tool(store, params["name"], params.get("arguments") or {})
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": type(exc).__name__, "message": str(exc)})}],
                    "isError": True,
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    store = ResearchStore()
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            continue
        resp = handle_rpc(store, req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
