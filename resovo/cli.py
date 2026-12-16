"""Resovo CLI — Thin atomic toolset primarily designed for Host Agents and researchers.

Six core command families (V3.0 §18) plus episode & inbox helpers:
- ``resovo init`` / ``resovo import``
- ``resovo status`` / ``resovo inbox`` / ``resovo rebuild``
- ``resovo record`` (claim / evidence / link / issue / judgment / constitution-amend)
- ``resovo receipt run``
- ``resovo sync`` / ``resovo diff``
- ``resovo gate`` / ``resovo export`` (bundle / fact-pack)
- ``resovo episode`` (start / action / finish)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__
from .bench import run_builtin_regression_bench
from .discovery import build_novelty_dossier, record_go_no_go, register_opportunity
from .economics import build_economics_report
from .episodes import finish_episode, record_episode_action, start_episode
from .exporter import export_integrity_bundle, export_scientific_fact_pack
from .gate import evaluate_gate
from .importer import import_workspace
from .literature import extract_and_register_references, verify_reference_primary
from .portfolio import portfolio_overview
from .progress import build_progress_report, check_alignment
from .receipt import run_receipt
from .schemas import Claim, Evidence, Issue, Judgment, Link, make_id
from .store import ResearchStore
from .sync import diff_files_and_state, register_artifact, sync_workspace


def _print(data: Any, as_json: bool = True) -> None:
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(data)


def _status_payload(store: ResearchStore, project_id: Optional[str]) -> Dict[str, Any]:
    if not project_id:
        return {
            "home": str(store.home),
            "version": __version__,
            "projects": store.list_projects(),
        }
    meta = store.get_project(project_id)
    const = store.get_constitution(project_id)
    artifacts = store.list_primitives(project_id, "artifact")
    claims = store.list_primitives(project_id, "claim")
    evidence = store.list_primitives(project_id, "evidence")
    links = store.list_primitives(project_id, "link")
    issues = store.list_primitives(project_id, "issue")
    judgments = store.list_primitives(project_id, "judgment")
    episodes = store.list_primitives(project_id, "episode")

    claim_counts: Dict[str, int] = {}
    for c in claims:
        claim_counts[c["status"]] = claim_counts.get(c["status"], 0) + 1

    open_issues = [i for i in issues if i.get("status") in ("OPEN", "REOPENED")]
    human_judgments = [j for j in judgments if j.get("actor_type") == "HUMAN_SIGNED"]
    active_episodes = [e for e in episodes if e.get("status") in ("ACTIVE", "PAUSED")]

    return {
        "project_id": project_id,
        "title": meta["title"],
        "target_venue": const.get("target_venue", ""),
        "constitution_version": const.get("version", 1),
        "constitution_approved_by": const.get("approved_by", "HUMAN_PENDING"),
        "counts": {
            "artifacts": len(artifacts),
            "claims": len(claims),
            "evidence": len(evidence),
            "links": len(links),
            "issues_open": len(open_issues),
            "issues_total": len(issues),
            "judgments_human": len(human_judgments),
            "judgments_total": len(judgments),
            "episodes_active": len(active_episodes),
        },
        "claim_statuses": claim_counts,
        "open_issues": [
            {"id": i["id"], "severity": i["severity"], "type": i["issue_type"], "title": i["title"]}
            for i in open_issues
        ],
        "active_episodes": [
            {"id": e["id"], "intent": e["intent"], "status": e["status"], "goal": e["goal"]}
            for e in active_episodes
        ],
    }


def _inbox_payload(store: ResearchStore, project_id: str) -> Dict[str, Any]:
    """Surface only high-value scientific items requiring human judgment."""
    const = store.get_constitution(project_id)
    gate = evaluate_gate(store, project_id, scope="submission_ready")
    issues = store.list_primitives(project_id, "issue")
    claims = store.list_primitives(project_id, "claim")

    items: List[Dict[str, Any]] = []
    if const.get("approved_by") == "HUMAN_PENDING":
        items.append(
            {
                "kind": "constitution_approval",
                "priority": "P0",
                "prompt": "Review and approve draft Research Constitution (motivation, objectives, non_goals).",
            }
        )
    for iss in issues:
        if iss.get("status") in ("OPEN", "REOPENED") and iss.get("severity") in ("critical", "major"):
            items.append(
                {
                    "kind": "scientific_issue",
                    "priority": "P0" if iss["severity"] == "critical" else "P1",
                    "id": iss["id"],
                    "prompt": f"[{iss['issue_type']}] {iss['title']}",
                }
            )
    for c in claims:
        if c.get("status") in ("EXPIRED", "CONTESTED"):
            items.append(
                {
                    "kind": "claim_attention",
                    "priority": "P1",
                    "id": c["id"],
                    "prompt": f"Claim {c['id']} is {c['status']}: {c['statement']}",
                }
            )
    for b in gate.get("blockers", []):
        items.append({"kind": "gate_blocker", "priority": "P0", "prompt": b})

    return {
        "project_id": project_id,
        "pending_human_items": len(items),
        "items": items,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resovo",
        description="Resovo: AI-native personal research lab kernel (CLI).",
    )
    parser.add_argument("--home", default=None, help="Override RESOVO_HOME directory.")
    parser.add_argument("--version", action="version", version=f"resovo {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", help="Initialize RESOVO_HOME or a new project.")
    p_init.add_argument("--project", default=None, help="Optional project ID to create.")
    p_init.add_argument("--title", default="", help="Project title.")
    p_init.add_argument("--workspace", default=None, help="Workspace directory path.")

    # import
    p_imp = sub.add_parser("import", help="Import an existing research directory in-place.")
    p_imp.add_argument("workspace", help="Path to existing research workspace.")
    p_imp.add_argument("--project", required=True, help="Project ID.")
    p_imp.add_argument("--title", default="", help="Project title.")
    p_imp.add_argument("--venue", default="", help="Target journal/conference.")
    p_imp.add_argument("--manuscript", action="append", default=[], help="Relative path to manuscript file.")
    p_imp.add_argument("--signoff-csv", action="append", default=[], help="Relative path to human signoff CSV.")
    p_imp.add_argument("--disclosure", action="append", default=[], help="Relative path to cover letter / title page / disclosure.")
    p_imp.add_argument("--archive-dir", default=None, help="Relative path to historical archives.")

    # status / inbox / rebuild
    p_st = sub.add_parser("status", help="Show workspace or project research status.")
    p_st.add_argument("--project", default=None)
    p_st.add_argument("--json", action="store_true", default=True)

    p_in = sub.add_parser("inbox", help="Show high-value human scientific decision inbox.")
    p_in.add_argument("--project", required=True)

    sub.add_parser("rebuild", help="Rebuild SQLite index from JSONL/YAML ground truth.")

    # record
    p_rec = sub.add_parser("record", help="Record a typed research primitive.")
    rec_sub = p_rec.add_subparsers(dest="kind", required=True)

    r_art = rec_sub.add_parser("artifact")
    r_art.add_argument("--project", required=True)
    r_art.add_argument("--path", required=True)
    r_art.add_argument("--role", default="manuscript")
    r_art.add_argument("--seal", action="store_true")

    r_clm = rec_sub.add_parser("claim")
    r_clm.add_argument("--project", required=True)
    r_clm.add_argument("--id", default=None)
    r_clm.add_argument("--type", required=True, dest="claim_type")
    r_clm.add_argument("--statement", required=True)
    r_clm.add_argument("--status", default="PROPOSED")
    r_clm.add_argument("--scope", default="")
    r_clm.add_argument("--anchor", default="")
    r_clm.add_argument("--actor", default="AI_PROPOSED")
    r_clm.add_argument("--limitation", action="append", default=[])
    r_clm.add_argument("--condition", action="append", default=[])

    r_ev = rec_sub.add_parser("evidence")
    r_ev.add_argument("--project", required=True)
    r_ev.add_argument("--id", default=None)
    r_ev.add_argument("--class", required=True, dest="evidence_class")
    r_ev.add_argument("--summary", required=True)
    r_ev.add_argument("--status", default="UNCHECKED")
    r_ev.add_argument("--citation", default="")
    r_ev.add_argument("--limitation", action="append", default=[])

    r_lnk = rec_sub.add_parser("link")
    r_lnk.add_argument("--project", required=True)
    r_lnk.add_argument("--source", required=True)
    r_lnk.add_argument("--target", required=True)
    r_lnk.add_argument("--relation", required=True)
    r_lnk.add_argument("--confidence", default="registered_deterministic")
    r_lnk.add_argument("--note", default="")

    r_iss = rec_sub.add_parser("issue")
    r_iss.add_argument("--project", required=True)
    r_iss.add_argument("--type", required=True, dest="issue_type")
    r_iss.add_argument("--severity", default="major")
    r_iss.add_argument("--title", required=True)
    r_iss.add_argument("--description", default="")
    r_iss.add_argument("--affected", action="append", default=[])
    r_iss.add_argument("--criteria", action="append", default=[])

    r_cls = rec_sub.add_parser("issue-close")
    r_cls.add_argument("--project", required=True)
    r_cls.add_argument("--issue-id", required=True)
    r_cls.add_argument("--receipt", action="append", default=[])
    r_cls.add_argument("--by", required=True)
    r_cls.add_argument("--actor-type", default="MACHINE_VERIFIED")
    r_cls.add_argument("--note", default="")

    r_jdg = rec_sub.add_parser("judgment")
    r_jdg.add_argument("--project", required=True)
    r_jdg.add_argument("--actor-type", required=True)
    r_jdg.add_argument("--actor-name", required=True)
    r_jdg.add_argument("--decision-type", required=True)
    r_jdg.add_argument("--summary", required=True)
    r_jdg.add_argument("--rationale", default="")
    r_jdg.add_argument("--target", action="append", default=[])
    r_jdg.add_argument("--level", default="N/A")

    r_con = rec_sub.add_parser("constitution-amend")
    r_con.add_argument("--project", required=True)
    r_con.add_argument("--approved-by", required=True)
    r_con.add_argument("--rationale", default="")
    r_con.add_argument("--venue", default=None)
    r_con.add_argument("--objective", action="append", default=None)
    r_con.add_argument("--non-goal", action="append", default=None)

    # receipt
    p_rcp = sub.add_parser("receipt", help="Execute a command and record L2 execution receipt.")
    rcp_sub = p_rcp.add_subparsers(dest="receipt_cmd", required=True)
    rcp_run = rcp_sub.add_parser("run")
    rcp_run.add_argument("--project", required=True)
    rcp_run.add_argument("--cwd", default=None)
    rcp_run.add_argument("--timeout", type=int, default=300)
    rcp_run.add_argument("--claim", action="append", default=[])
    rcp_run.add_argument("--summary", default="")
    rcp_run.add_argument("cmd", nargs=argparse.REMAINDER, help="Command after --")

    # sync & diff
    p_sync = sub.add_parser("sync", help="Passively detect disk edits and propagate invalidation.")
    p_sync.add_argument("--project", required=True)
    p_sync.add_argument("--seal", action="store_true")

    p_diff = sub.add_parser("diff", help="Compare two files with project claim/issue state.")
    p_diff.add_argument("--project", required=True)
    p_diff.add_argument("file_a")
    p_diff.add_argument("file_b")

    # gate & export
    p_gate = sub.add_parser("gate", help="Evaluate L1–L4 graded release gate.")
    p_gate.add_argument("--project", required=True)
    p_gate.add_argument("--scope", default="submission_ready")
    p_gate.add_argument("--target", default="")

    p_exp = sub.add_parser("export", help="Export Integrity Bundle or Scientific Fact Pack.")
    p_exp.add_argument("--project", required=True)
    p_exp.add_argument("--format", choices=("bundle", "fact-pack"), default="bundle")
    p_exp.add_argument("--out", default=None)
    p_exp.add_argument("--scope", default="submission_ready")

    # episode
    p_ep = sub.add_parser("episode", help="Manage goal-driven Research Episodes.")
    ep_sub = p_ep.add_subparsers(dest="ep_cmd", required=True)
    ep_start = ep_sub.add_parser("start")
    ep_start.add_argument("--project", required=True)
    ep_start.add_argument("--intent", required=True)
    ep_start.add_argument("--goal", required=True)
    ep_start.add_argument("--success", action="append", default=[])
    ep_act = ep_sub.add_parser("action")
    ep_act.add_argument("--project", required=True)
    ep_act.add_argument("--episode-id", required=True)
    ep_act.add_argument("--action", required=True)
    ep_act.add_argument("--budget-key", default=None)
    ep_fin = ep_sub.add_parser("finish")
    ep_fin.add_argument("--project", required=True)
    ep_fin.add_argument("--episode-id", required=True)
    ep_fin.add_argument("--status", default="COMPLETED")
    ep_fin.add_argument("--reason", default="sufficient_evidence")

    # discover (V0.2)
    p_disc = sub.add_parser("discover", help="Register research opportunity, novelty dossier, or Go/No-Go decision.")
    disc_sub = p_disc.add_subparsers(dest="disc_cmd", required=True)
    d_opp = disc_sub.add_parser("opportunity")
    d_opp.add_argument("--project", required=True)
    d_opp.add_argument("--statement", required=True)
    d_opp.add_argument("--mvr", action="append", default=[])
    d_nov = disc_sub.add_parser("novelty")
    d_nov.add_argument("--project", required=True)
    d_nov.add_argument("--claim-id", required=True)
    d_nov.add_argument("--out", default=None)
    d_go = disc_sub.add_parser("decide")
    d_go.add_argument("--project", required=True)
    d_go.add_argument("--opportunity-id", required=True)
    d_go.add_argument("--decision", required=True)
    d_go.add_argument("--by", required=True)
    d_go.add_argument("--rationale", required=True)

    # progress & alignment (V0.2)
    p_prog = sub.add_parser("progress", help="Compute 5-axis non-compensatory Scientific Progress Report.")
    p_prog.add_argument("--project", required=True)

    p_align = sub.add_parser("align", help="Check Research Alignment against frozen Constitution.")
    p_align.add_argument("--project", required=True)

    # references (V0.2)
    p_ref = sub.add_parser("references", help="Extract or verify primary-source references.")
    ref_sub = p_ref.add_subparsers(dest="ref_cmd", required=True)
    ref_ext = ref_sub.add_parser("extract")
    ref_ext.add_argument("--project", required=True)
    ref_ext.add_argument("--manuscript", default=None)
    ref_ver = ref_sub.add_parser("verify")
    ref_ver.add_argument("--project", required=True)
    ref_ver.add_argument("--evidence-id", required=True)
    ref_ver.add_argument("--status", required=True)
    ref_ver.add_argument("--reviewer", required=True)
    ref_ver.add_argument("--note", default="")

    # portfolio & economics (V0.3)
    sub.add_parser("portfolio", help="Portfolio overview and cross-paper overlap check.")

    p_econ = sub.add_parser("economics", help="Research Economics cost & value ledger report.")
    p_econ.add_argument("--project", default=None)

    # bench (V1.0)
    sub.add_parser("bench", help="Run built-in deterministic Resovo regression suite.")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    store = ResearchStore(args.home)

    try:
        if args.command == "init":
            home = store.init_home()
            if args.project:
                ws = Path(args.workspace).resolve() if args.workspace else None
                meta = store.create_project(args.project, args.title or args.project, workspace_root=ws)
                _print({"home": str(home), "project": meta})
            else:
                _print({"home": str(home), "status": "initialized"})
            return 0

        if args.command == "import":
            extras = [{"path": p, "role": "signoff_csv"} for p in args.signoff_csv]
            extras += [{"path": p, "role": "disclosure"} for p in args.disclosure]
            res = import_workspace(
                store,
                args.project,
                Path(args.workspace),
                title=args.title,
                target_venue=args.venue,
                manuscript_paths=args.manuscript,
                extra_artifacts=extras,
                archive_dir=args.archive_dir,
            )
            _print(res)
            return 0

        if args.command == "status":
            _print(_status_payload(store, args.project))
            return 0

        if args.command == "inbox":
            _print(_inbox_payload(store, args.project))
            return 0

        if args.command == "rebuild":
            _print(store.rebuild_index())
            return 0

        if args.command == "record":
            if args.kind == "artifact":
                _print(register_artifact(store, args.project, Path(args.path), role=args.role, seal=args.seal))
            elif args.kind == "claim":
                c = Claim(
                    id=args.id or make_id("CLM"),
                    project_id=args.project,
                    claim_type=args.claim_type,
                    statement=args.statement,
                    status=args.status,
                    scope=args.scope,
                    manuscript_anchor=args.anchor,
                    origin_actor=args.actor,
                    limitations=args.limitation,
                    conditions=args.condition,
                )
                _print(store.put_primitive("claim", c.to_dict()))
            elif args.kind == "evidence":
                e = Evidence(
                    id=args.id or make_id("EVID"),
                    project_id=args.project,
                    evidence_class=args.evidence_class,
                    summary=args.summary,
                    verification_status=args.status,
                    source_citation=args.citation,
                    limitations=args.limitation,
                )
                _print(store.put_primitive("evidence", e.to_dict()))
            elif args.kind == "link":
                lk = Link(
                    id=make_id("LNK"),
                    project_id=args.project,
                    source_id=args.source,
                    target_id=args.target,
                    relation=args.relation,
                    confidence=args.confidence,
                    note=args.note,
                )
                _print(store.put_primitive("link", lk.to_dict()))
            elif args.kind == "issue":
                iss = Issue(
                    id=make_id("ISS"),
                    project_id=args.project,
                    issue_type=args.issue_type,
                    severity=args.severity,
                    title=args.title,
                    description=args.description,
                    affected_ids=args.affected,
                    closure_criteria=args.criteria,
                )
                _print(store.put_primitive("issue", iss.to_dict()))
            elif args.kind == "issue-close":
                _print(
                    store.close_issue(
                        args.project,
                        args.issue_id,
                        receipt_ids=args.receipt,
                        closed_by=args.by,
                        actor_type=args.actor_type,
                        note=args.note,
                    )
                )
            elif args.kind == "judgment":
                j = Judgment(
                    id=make_id("JDG"),
                    project_id=args.project,
                    actor_type=args.actor_type,
                    actor_name=args.actor_name,
                    decision_type=args.decision_type,
                    summary=args.summary,
                    rationale=args.rationale,
                    target_ids=args.target,
                    human_contribution_level=args.level,
                )
                _print(store.put_primitive("judgment", j.to_dict()))
            elif args.kind == "constitution-amend":
                updates: Dict[str, Any] = {}
                if args.venue is not None:
                    updates["target_venue"] = args.venue
                if args.objective is not None:
                    updates["scientific_objectives"] = args.objective
                if args.non_goal is not None:
                    updates["non_goals"] = args.non_goal
                _print(
                    store.update_constitution(
                        args.project,
                        updates,
                        approved_by=args.approved_by,
                        rationale=args.rationale,
                    )
                )
            return 0

        if args.command == "receipt":
            cmd = list(args.cmd)
            if cmd and cmd[0] == "--":
                cmd = cmd[1:]
            if not cmd:
                parser.error("Provide a command after --")
            res = run_receipt(
                store,
                args.project,
                cmd,
                cwd=Path(args.cwd) if args.cwd else None,
                timeout_sec=args.timeout,
                claim_ids=args.claim,
                summary=args.summary,
            )
            _print(res)
            return 0 if res["exit_code"] == 0 else 1

        if args.command == "sync":
            _print(sync_workspace(store, args.project, seal=args.seal))
            return 0

        if args.command == "diff":
            _print(diff_files_and_state(store, args.project, Path(args.file_a), Path(args.file_b)))
            return 0

        if args.command == "gate":
            report = evaluate_gate(store, args.project, scope=args.scope, target_venue=args.target)
            _print(report)
            return 0 if report["release_state"] != "HOLD" else 2

        if args.command == "export":
            out = Path(args.out) if args.out else None
            if args.format == "bundle":
                _print(export_integrity_bundle(store, args.project, out, scope=args.scope))
            else:
                _print(export_scientific_fact_pack(store, args.project, out))
            return 0

        if args.command == "episode":
            if args.ep_cmd == "start":
                _print(start_episode(store, args.project, args.intent, args.goal, success_conditions=args.success))
            elif args.ep_cmd == "action":
                _print(
                    record_episode_action(
                        store, args.project, args.episode_id, args.action, budget_key=args.budget_key
                    )
                )
            elif args.ep_cmd == "finish":
                _print(
                    finish_episode(
                        store, args.project, args.episode_id, status=args.status, stop_reason=args.reason
                    )
                )
            return 0

        if args.command == "discover":
            if args.disc_cmd == "opportunity":
                _print(register_opportunity(store, args.project, args.statement, mvr_plan=args.mvr or None))
            elif args.disc_cmd == "novelty":
                out = Path(args.out) if args.out else None
                _print(build_novelty_dossier(store, args.project, args.claim_id, out_file=out))
            elif args.disc_cmd == "decide":
                _print(
                    record_go_no_go(
                        store, args.project, args.opportunity_id, args.decision, actor_name=args.by, rationale=args.rationale
                    )
                )
            return 0

        if args.command == "progress":
            _print(build_progress_report(store, args.project))
            return 0

        if args.command == "align":
            _print(check_alignment(store, args.project))
            return 0

        if args.command == "references":
            if args.ref_cmd == "extract":
                mp = Path(args.manuscript) if args.manuscript else None
                _print(extract_and_register_references(store, args.project, mp))
            elif args.ref_cmd == "verify":
                _print(
                    verify_reference_primary(
                        store, args.project, args.evidence_id, status=args.status, reviewer=args.reviewer, note=args.note
                    )
                )
            return 0

        if args.command == "portfolio":
            _print(portfolio_overview(store))
            return 0

        if args.command == "economics":
            _print(build_economics_report(store, args.project))
            return 0

        if args.command == "bench":
            res = run_builtin_regression_bench()
            _print(res)
            return 0 if res["verdict"] == "PASS" else 1

    except Exception as exc:
        _print({"error": type(exc).__name__, "message": str(exc)})
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
