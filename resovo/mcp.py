"""Resovo MCP Server (Stdio JSON-RPC 2.0, zero external dependencies).

Strictly respects the OVO Family MCP tool ceiling (<= 15 tools):
exposes 11 focused domain tools so Host Agents (Codex, Claude Code,
Antigravity, etc.) drive Resovo cleanly without tool bloat.

V1.1 Security & Trust Enforcement:
- RES-105: MCP agents CANNOT self-commit ``HUMAN_SIGNED`` judgments. They may
  submit ``PENDING_HUMAN_APPROVAL`` proposals for the human to confirm via
  ``resovo signoff`` or ``resovo approve``.
- RES-110/RES-171: Episode permissions and budgets apply whenever ``episode_id`` is
  supplied, and are REQUIRED (fail-closed) in agent mode (``RESOVO_AGENT_MODE=1``)
  or when ``RESOVO_REQUIRE_EPISODE=1``; omitting ``episode_id`` is not a bypass.
- Original note: when ``episode_id`` is supplied, Episode permissions and budgets
  (``experiment_runs``, ``literature_searches``) are strictly enforced.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__
from .checkpoints import create_checkpoint, list_checkpoints
from .cli import _inbox_payload, _status_payload
from .discovery import build_novelty_dossier, record_mvr_result, register_opportunity
from .decision_impact import ingest_period_change
from .economics import build_economics_report
from .episodes import enforce_episode_guard, finish_episode, record_episode_action, resume_episode, start_episode
from .exporter import export_integrity_bundle, export_scientific_fact_pack
from .mcp_validation import episode_schema_allof, error_payload as _mcp_error_payload, validate_tool_call as _validate_mcp_args
from .gate import evaluate_gate
from .literature import extract_and_register_references
from .memory import build_research_memory, build_session_handoff, query_cross_project_failures
from .portfolio import portfolio_overview
from .progress import build_progress_report, check_alignment
from .provenance import build_contribution_provenance_report
from .receipt import run_receipt
from .schemas import Claim, Evidence, Issue, Judgment, Link, make_id
from .store import ResearchStore
from .sync import diff_files_and_state, sync_workspace

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "resovo_status",
        "description": "Read Resovo workspace or project status, claim counts, open issues, active episodes, human decision inbox, and cross-session research memory/handoff.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "include_inbox": {"type": "boolean", "default": False},
                "include_handoff": {"type": "boolean", "default": False},
                "include_memory": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "resovo_sync_diff",
        "description": "Sync workspace files, diff two versions, or apply a versioned Adovo/Verovo period document to registered dependencies.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id"],
            "properties": {
                "project_id": {"type": "string"},
                "file_a": {"type": "string"},
                "file_b": {"type": "string"},
                "from_checkpoint": {"type": "string"},
                "to_checkpoint": {"type": "string"},
                "document": {"type": "object"},
                "register_discovered": {"type": "boolean", "default": False},
                "episode_id": {"type": "string"},
            },
        },
    },
    {
        "name": "resovo_record",
        "description": "Record a typed scientific primitive (claim, evidence, link, issue, issue_stage, or issue_close) into the Research Graph.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "kind", "payload"],
            "properties": {
                "project_id": {"type": "string"},
                "kind": {
                    "type": "string",
                    "enum": ["claim", "evidence", "link", "issue", "issue_stage", "issue_close"],
                },
                "payload": {"type": "object"},
                "episode_id": {"type": "string"},
            },
        },
    },
    {
        "name": "resovo_receipt_run",
        "description": "Execute a real command/script and record an L2 RunReceipt Evidence node with relative-path input/output hashes, auto-linked inputs, and episode budget enforcement.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "command"],
            "properties": {
                "project_id": {"type": "string"},
                "command": {"type": "array", "items": {"type": "string"}},
                "cwd": {"type": "string"},
                "input_files": {"type": "array", "items": {"type": "string"}},
                "output_files": {"type": "array", "items": {"type": "string"}},
                "claim_ids": {"type": "array", "items": {"type": "string"}},
                "issue_ids": {"type": "array", "items": {"type": "string"}},
                "summary": {"type": "string"},
                "episode_id": {"type": "string"},
                "lifecycle_scope": {"type": "string", "default": "active"},
            },
        },
    },
    {
        "name": "resovo_episode",
        "description": "Start, record an action on, explicitly resume, or finish a goal-driven Research Episode with budget & permission guardrails.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "op"],
            "properties": {
                "project_id": {"type": "string"},
                "op": {"type": "string", "enum": ["start", "action", "resume", "finish"]},
                "episode_id": {"type": "string"},
                "intent": {"type": "string"},
                "goal": {"type": "string"},
                "action": {"type": "string"},
                "budget_key": {"type": "string"},
                "budget": {"type": "object"},
                "permissions": {"type": "object"},
                "status": {"type": "string"},
                "stop_reason": {"type": "string"},
            },
            "allOf": episode_schema_allof(),
        },
    },
    {
        "name": "resovo_judgment",
        "description": "Record an AI_PROPOSED / MACHINE_VERIFIED / EXTERNAL_REVIEWED judgment or submit a PENDING_HUMAN_APPROVAL proposal. Cannot directly commit HUMAN_SIGNED.",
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
                "issue_scope": {"type": "array", "items": {"type": "string"}},
                "human_contribution_level": {"type": "string", "default": "N/A"},
                "propose_human_approval": {"type": "boolean", "default": False},
                "episode_id": {"type": "string"},
            },
        },
    },
    {
        "name": "resovo_gate",
        "description": "Run the L1–L4 graded scientific release gate over the active manuscript dependency closure.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id"],
            "properties": {
                "project_id": {"type": "string"},
                "scope": {"type": "string", "default": "submission_ready"},
                "target_venue": {"type": "string", "default": ""},
                "manuscript_ids": {"type": "array", "items": {"type": "string"}},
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
                "episode_id": {"type": "string"},
            },
        },
    },
    {
        "name": "resovo_discover",
        "description": "Register an active research opportunity, bind MVR results, build an evidence-grounded 7-layer Novelty Dossier + 6-attack Adversary audit, extract references (MD/TEX/TXT/PDF), or inspect 3-axis Human Contribution Provenance.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id", "op"],
            "properties": {
                "project_id": {"type": "string"},
                "op": {
                    "type": "string",
                    "enum": ["opportunity", "mvr", "novelty", "extract_references", "provenance_report"],
                },
                "statement": {"type": "string"},
                "observed_anomaly": {"type": "string"},
                "competing_theories": {"type": "array", "items": {"type": "string"}},
                "explanatory_gap": {"type": "string"},
                "opportunity_id": {"type": "string"},
                "evidence_id": {"type": "string"},
                "supports_opportunity": {"type": "boolean"},
                "note": {"type": "string"},
                "claim_id": {"type": "string"},
                "dimensions": {"type": "object"},
                "layer_assessments": {"type": "object"},
                "adversarial_attacks": {"type": "object"},
                "mvr_plan": {"type": "array", "items": {"type": "string"}},
                "episode_id": {"type": "string"},
            },
        },
    },
    {
        "name": "resovo_progress",
        "description": "Compute checkpoint-based 5-axis Delta Q Scientific Progress Report, Constitution Alignment check, or manage Scientific Checkpoints.",
        "inputSchema": {
            "type": "object",
            "required": ["project_id"],
            "properties": {
                "project_id": {"type": "string"},
                "op": {
                    "type": "string",
                    "enum": ["report", "checkpoint_create", "checkpoint_list"],
                    "default": "report",
                },
                "label": {"type": "string"},
                "note": {"type": "string"},
                "baseline_checkpoint": {"type": "string"},
                "target_checkpoint": {"type": "string"},
                "include_alignment": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "resovo_portfolio_economics",
        "description": "Summarize cross-paper portfolio health, artifact/claim overlap, cross-project failure memory, and Research Economics cost/value metrics.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "include_cross_project_failures": {"type": "boolean", "default": False},
                "failure_query": {"type": "string", "default": ""},
            },
        },
    },
]


def dispatch_tool(store: ResearchStore, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    _validate_mcp_args(name, args, MCP_TOOLS)
    if name == "resovo_status":
        pid = args.get("project_id")
        res = _status_payload(store, pid)
        if pid and args.get("include_inbox"):
            res["inbox"] = _inbox_payload(store, pid)
        if pid and args.get("include_handoff"):
            res["handoff"] = build_session_handoff(store, pid)
        if pid and args.get("include_memory"):
            res["memory"] = build_research_memory(store, pid)
        return res

    if name == "resovo_sync_diff":
        pid = args["project_id"]
        if isinstance(args.get("document"), dict):
            return ingest_period_change(
                store,
                pid,
                args["document"],
                episode_id=args.get("episode_id"),
                required_permission="create_artifacts",
            )
        # RES-171: the guard itself decides whether a missing episode_id is
        # allowed; agent mode requires an Episode contract for every controlled call.
        enforce_episode_guard(
            store,
            pid,
            args.get("episode_id"),
            action="resovo_sync_diff",
            required_permission="read_research_workspace",
        )
        if args.get("file_a") and args.get("file_b"):
            return diff_files_and_state(
                store,
                pid,
                Path(args["file_a"]),
                Path(args["file_b"]),
                from_checkpoint=args.get("from_checkpoint"),
                to_checkpoint=args.get("to_checkpoint"),
            )
        return sync_workspace(
            store,
            pid,
            register_discovered=bool(args.get("register_discovered", False)),
        )

    if name == "resovo_record":
        pid = args["project_id"]
        kind = args["kind"]
        enforce_episode_guard(
            store,
            pid,
            args.get("episode_id"),
            action=f"resovo_record:{kind}",
            required_permission="create_artifacts",
        )
        p = dict(args["payload"])
        if kind == "claim":
            requested_status = str(p.get("status", "PROPOSED"))
            # RES-201: MCP agents hold proposal authority, NOT self-verification authority!
            if requested_status in ("VERIFIED", "SUPPORTED"):
                raise PermissionError(
                    f"MCP tool `resovo_record` cannot self-assign claim status='{requested_status}'. "
                    "Record claim as PROPOSED/OBSERVED and attach verified execution receipts or human/independent verification."
                )
            c = Claim(
                id=p.get("id") or make_id("CLM"),
                project_id=pid,
                claim_type=p["claim_type"],
                statement=p["statement"],
                status=requested_status,
                scope=p.get("scope", ""),
                conditions=p.get("conditions", []),
                limitations=p.get("limitations", []),
                manuscript_anchor=p.get("manuscript_anchor", ""),
                manuscript_id=p.get("manuscript_id", ""),
                origin_actor=p.get("origin_actor", "AI_PROPOSED"),
                verification_authority="PROPOSED",
                lifecycle_scope=p.get("lifecycle_scope", "active"),
            )
            return store.put_primitive("claim", c.to_dict())
        if kind == "evidence":
            requested_vs = str(p.get("verification_status", "UNCHECKED"))
            # RES-201: MCP agents cannot self-stamp verification_status='PASS'
            if requested_vs == "PASS":
                raise PermissionError(
                    "MCP tool `resovo_record` cannot self-assign evidence verification_status='PASS'. "
                    "Use `resovo_receipt_run` for MACHINE_CHECKED execution receipts or primary/human verification entrypoints."
                )
            e = Evidence(
                id=p.get("id") or make_id("EVID"),
                project_id=pid,
                evidence_class=p["evidence_class"],
                summary=p["summary"],
                verification_method=p.get("verification_method", "mcp_self_asserted"),
                verification_status=requested_vs,
                verification_authority="EVIDENCE_ATTACHED",
                manuscript_id=p.get("manuscript_id", ""),
                source_citation=p.get("source_citation", ""),
                limitations=p.get("limitations", []),
                lifecycle_scope=p.get("lifecycle_scope", "active"),
            )
            return store.put_primitive("evidence", e.to_dict())
        if kind == "link":
            rel = p["relation"]
            conf = p.get("confidence", "inferred_semantic")
            # RES-201: MCP cannot forge deterministic verification edges via raw link write
            if rel == "verified_against" and conf == "registered_deterministic":
                raise PermissionError(
                    "MCP tool `resovo_record` cannot forge registered_deterministic 'verified_against' links. "
                    "Deterministic verification links are created automatically by `resovo_receipt_run` or human verification."
                )
            lk = Link(
                id=p.get("id") or make_id("LNK"),
                project_id=pid,
                source_id=p["source_id"],
                target_id=p["target_id"],
                relation=rel,
                confidence=conf,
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
                drift_type=p.get("drift_type", ""),
            )
            return store.put_primitive("issue", iss.to_dict())
        if kind == "issue_stage":
            return store.advance_issue_stage(
                pid,
                p["issue_id"],
                stage=p["stage"],
                receipt_ids=p.get("receipt_ids", []),
                actor=p.get("actor", "agent"),
                actor_type=p.get("actor_type", "MACHINE_VERIFIED"),
                note=p.get("note", ""),
            )
        if kind == "issue_close":
            return store.close_issue(
                pid,
                p["issue_id"],
                receipt_ids=p.get("receipt_ids", []),
                closed_by=p.get("closed_by", "agent"),
                actor_type=p.get("actor_type", "MACHINE_VERIFIED"),
                note=p.get("note", ""),
                satisfied_criteria=p.get("satisfied_criteria"),
                criteria_evidence_map=p.get("criteria_evidence_map"),
            )
        raise ValueError(f"Unsupported kind: {kind}")

    if name == "resovo_receipt_run":
        return run_receipt(
            store,
            args["project_id"],
            args["command"],
            cwd=Path(args["cwd"]) if args.get("cwd") else None,
            input_files=[Path(x) for x in args.get("input_files", [])] or None,
            output_files=[Path(x) for x in args.get("output_files", [])] or None,
            claim_ids=args.get("claim_ids"),
            issue_ids=args.get("issue_ids"),
            summary=args.get("summary", ""),
            episode_id=args.get("episode_id", ""),
            lifecycle_scope=args.get("lifecycle_scope", "active"),
        )

    if name == "resovo_episode":
        pid = args["project_id"]
        op = args["op"]
        if op == "start":
            return start_episode(
                store,
                pid,
                args["intent"],
                args["goal"],
                budget=args.get("budget"),
                permissions=args.get("permissions"),
            )
        if op == "action":
            return record_episode_action(
                store, pid, args["episode_id"], args["action"], budget_key=args.get("budget_key")
            )
        if op == "resume":
            return resume_episode(store, pid, args["episode_id"])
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
        pid = args["project_id"]
        actor_type = args["actor_type"]
        req_perm = "approve_human_decision" if actor_type == "HUMAN_SIGNED" else "create_artifacts"
        enforce_episode_guard(
            store,
            pid,
            args.get("episode_id"),
            action=f"resovo_judgment:{args['decision_type']}",
            required_permission=req_perm,
        )
        if args.get("propose_human_approval"):
            return store.propose_human_judgment(
                pid,
                proposed_by=args["actor_name"],
                decision_type=args["decision_type"],
                summary=args["summary"],
                rationale=args.get("rationale", ""),
                target_ids=args.get("target_ids", []),
                issue_scope=args.get("issue_scope", []),
                human_contribution_level=args.get("human_contribution_level", "N/A"),
                confirmation_channel="mcp_agent",
            )
        # RES-105: MCP agents CANNOT self-commit HUMAN_SIGNED
        if actor_type == "HUMAN_SIGNED":
            raise PermissionError(
                "MCP tool `resovo_judgment` cannot commit actor_type='HUMAN_SIGNED' directly. "
                "Set propose_human_approval=true to queue a PENDING_HUMAN_APPROVAL request, "
                "then confirm independently via `resovo signoff` or `resovo approve`."
            )
        j = Judgment(
            id=make_id("JDG"),
            project_id=pid,
            actor_type=actor_type,
            actor_name=args["actor_name"],
            decision_type=args["decision_type"],
            summary=args["summary"],
            rationale=args.get("rationale", ""),
            source_ref=args.get("source_ref", ""),
            target_ids=args.get("target_ids", []),
            issue_scope=args.get("issue_scope", []),
            human_contribution_level=args.get("human_contribution_level", "N/A"),
            confirmation_channel="mcp_agent",
        )
        return store.put_primitive("judgment", j.to_dict())

    if name == "resovo_gate":
        return evaluate_gate(
            store,
            args["project_id"],
            scope=args.get("scope", "submission_ready"),
            target_venue=args.get("target_venue", ""),
            manuscript_ids=args.get("manuscript_ids"),
        )

    if name == "resovo_export":
        pid = args["project_id"]
        enforce_episode_guard(
            store,
            pid,
            args.get("episode_id"),
            action=f"resovo_export:{args['format']}",
            required_permission="create_artifacts",
        )
        if args["format"] == "bundle":
            return export_integrity_bundle(store, pid, scope=args.get("scope", "submission_ready"))
        return export_scientific_fact_pack(store, pid)

    if name == "resovo_discover":
        pid = args["project_id"]
        op = args["op"]
        bkey = "literature_searches" if op in ("novelty", "extract_references") else None
        enforce_episode_guard(
            store,
            pid,
            args.get("episode_id"),
            action=f"resovo_discover:{op}",
            required_permission="create_artifacts",
            budget_key=bkey,
        )
        if op == "opportunity":
            return register_opportunity(
                store,
                pid,
                args["statement"],
                dimensions=args.get("dimensions"),
                mvr_plan=args.get("mvr_plan"),
                observed_anomaly=args.get("observed_anomaly", ""),
                competing_theories=args.get("competing_theories"),
                explanatory_gap=args.get("explanatory_gap", ""),
            )
        if op == "mvr":
            return record_mvr_result(
                store,
                pid,
                args["opportunity_id"],
                evidence_id=args["evidence_id"],
                supports_opportunity=bool(args.get("supports_opportunity", False)),
                note=args.get("note", ""),
            )
        if op == "novelty":
            return build_novelty_dossier(
                store,
                pid,
                args["claim_id"],
                layer_assessments=args.get("layer_assessments"),
                adversarial_attacks=args.get("adversarial_attacks"),
            )
        if op == "extract_references":
            return extract_and_register_references(store, pid)
        if op == "provenance_report":
            return build_contribution_provenance_report(store, pid)
        raise ValueError(f"Unsupported discover op: {op}")

    if name == "resovo_progress":
        pid = args["project_id"]
        op = args.get("op", "report")
        if op == "checkpoint_create":
            return create_checkpoint(
                store, pid, label=args.get("label", ""), note=args.get("note", "")
            )
        if op == "checkpoint_list":
            return {"project_id": pid, "checkpoints": list_checkpoints(store, pid)}
        res = build_progress_report(
            store,
            pid,
            baseline_checkpoint=args.get("baseline_checkpoint"),
            target_checkpoint=args.get("target_checkpoint"),
        )
        if args.get("include_alignment", True):
            res["alignment"] = check_alignment(store, pid)
        return res

    if name == "resovo_portfolio_economics":
        pid = args.get("project_id")
        out: Dict[str, Any] = {
            "portfolio": portfolio_overview(store),
            "economics": build_economics_report(store, pid),
        }
        if args.get("include_cross_project_failures"):
            out["cross_project_failures"] = query_cross_project_failures(
                store, query=args.get("failure_query", "")
            )
        return out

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
        from .mcp_validation import ResovoParamError
        try:
            if not isinstance(params, dict) or "name" not in params:
                raise ResovoParamError("params.name is required", field="params.name")
            out = dispatch_tool(store, str(params["name"]), params.get("arguments", {}))
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}],
                    "isError": False,
                },
            }
        except ResovoParamError as exc:
            return {"jsonrpc": "2.0", "id": req_id, "error": {
                "code": -32602, "message": str(exc), "data": exc.to_payload(),
            }}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(_mcp_error_payload(exc), ensure_ascii=False)}],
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
