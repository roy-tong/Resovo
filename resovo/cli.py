"""Resovo CLI — Thin atomic toolset for researchers and Host Agents.

Core command families:
- ``resovo init`` / ``resovo import``
- ``resovo status`` / ``resovo inbox`` / ``resovo rebuild``
- ``resovo record`` (artifact / claim / evidence / link / issue / issue-stage / issue-close / judgment / constitution-amend)
- ``resovo signoff`` / ``resovo approve`` (independent human confirmation entry; RES-105/106)
- ``resovo checkpoint`` (create / list; RES-101)
- ``resovo receipt run``
- ``resovo sync`` / ``resovo diff``
- ``resovo gate`` / ``resovo export`` (bundle / fact-pack)
- ``resovo episode`` (start / action / resume / finish)
- ``resovo skill`` (path / verify / install; RES-115)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__
from .bench import evaluate_six_arm_study, run_builtin_regression_bench
from .benchmark_suite import run_full_60_task_benchmark
from .checkpoints import create_checkpoint, list_checkpoints
from .decision_impact import ingest_period_change
from .discovery import (
    build_novelty_dossier,
    record_go_no_go,
    record_mvr_result,
    record_voi_calibration,
    register_opportunity,
)
from .economics import build_economics_report
from .episodes import enforce_episode_guard, finish_episode, record_episode_action, resume_episode, start_episode
from .exporter import export_integrity_bundle, export_scientific_fact_pack
from .gate import evaluate_gate
from .importer import import_workspace
from .literature import extract_and_register_references, verify_reference_primary
from .memory import (
    build_research_memory,
    build_session_handoff,
    extract_failure_memory,
    query_cross_project_failures,
    query_research_memory,
)
from .portfolio import portfolio_overview
from .progress import build_progress_report, check_alignment
from .provenance import build_contribution_provenance_report, record_contribution_step
from .readiness_audit import compose_research_outreach, run_readiness_audit
from .receipt import run_receipt
from .schemas import Claim, Evidence, Issue, Judgment, Link, make_id
from .skill_assets import install_skill, locate_skill_root, verify_skill_bundle
from .store import ResearchStore
from .study_pacing import build_study_pacing_plan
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
    checkpoints = list_checkpoints(store, project_id)

    claim_counts: Dict[str, int] = {}
    for c in claims:
        claim_counts[c["status"]] = claim_counts.get(c["status"], 0) + 1

    open_issues = [i for i in issues if i.get("status") in ("OPEN", "REOPENED")]
    human_judgments = [
        j
        for j in judgments
        if j.get("actor_type") == "HUMAN_SIGNED"
        and j.get("outcome") not in ("PENDING_HUMAN_APPROVAL", "REJECTED")
    ]
    pending_proposals = [j for j in judgments if j.get("outcome") == "PENDING_HUMAN_APPROVAL"]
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
            "judgments_pending_approval": len(pending_proposals),
            "judgments_total": len(judgments),
            "episodes_active": len(active_episodes),
            "checkpoints": len(checkpoints),
        },
        "claim_statuses": claim_counts,
        "open_issues": [
            {
                "id": i["id"],
                "severity": i["severity"],
                "type": i["issue_type"],
                "stage": i.get("resolution_stage", "NONE"),
                "title": i["title"],
            }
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
    judgments = store.list_primitives(project_id, "judgment")

    items: List[Dict[str, Any]] = []
    if const.get("approved_by") == "HUMAN_PENDING":
        items.append(
            {
                "kind": "constitution_approval",
                "priority": "P0",
                "prompt": "Review and approve draft Research Constitution (motivation, objectives, non_goals).",
            }
        )
    for j in judgments:
        if j.get("outcome") == "PENDING_HUMAN_APPROVAL":
            items.append(
                {
                    "kind": "pending_human_approval",
                    "priority": "P0",
                    "id": j["id"],
                    "decision_type": j["decision_type"],
                    "prompt": f"Approve or reject proposal {j['id']} ({j['decision_type']}): {j['summary']}",
                }
            )
    for iss in issues:
        if iss.get("status") in ("OPEN", "REOPENED") and iss.get("severity") in ("critical", "major"):
            items.append(
                {
                    "kind": "scientific_issue",
                    "priority": "P0" if iss["severity"] == "critical" else "P1",
                    "id": iss["id"],
                    "resolution_stage": iss.get("resolution_stage", "NONE"),
                    "prompt": f"[{iss['issue_type']}] {iss['title']}",
                }
            )
    for c in claims:
        if c.get("lifecycle_scope", "active") == "active" and c.get("status") in ("EXPIRED", "CONTESTED"):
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


def _confirm_human_entry(confirm_flag: bool, prompt_text: str) -> str:
    """Verify independent human confirmation via interactive TTY or explicit flag (RES-203 / RES-303).

    Blocks ANY confirmation path when ``RESOVO_AGENT_MODE=1`` is set in the environment.
    """
    if os.environ.get("RESOVO_AGENT_MODE", "").strip().lower() in ("1", "true", "yes"):
        raise PermissionError(
            "Autonomous agent environment (RESOVO_AGENT_MODE=1) cannot commit human confirmation. "
            "Queue a PENDING_HUMAN_APPROVAL proposal and let the human confirm in an independent terminal."
        )
    if confirm_flag:
        return "cli_confirmed"
    if sys.stdin is not None and sys.stdin.isatty():
        answer = input(f"{prompt_text}\nType 'SIGN' to confirm human accountability: ").strip()
        if answer != "SIGN":
            raise PermissionError("Human signoff aborted: confirmation string 'SIGN' not entered.")
        return "cli_interactive"
    raise PermissionError(
        "Independent human confirmation required: run interactively in a terminal or pass --confirm-human."
    )


from .cli_parser import build_parser


def main(argv: Optional[List[str]] = None) -> int:
    from .cli_grammar import preprocess_cli_argv

    early_rc, normalized_argv = preprocess_cli_argv(argv)
    if early_rc is not None:
        return early_rc
    parser = build_parser()
    args = parser.parse_args(normalized_argv)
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

        if args.command == "deliver-pack":
            from .deliver_pack import deliver_pack as _deliver_pack
            payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
            claims = payload if isinstance(payload, list) else payload.get("claims", [])
            out_dir = Path(args.out_dir) if args.out_dir else None
            _print(_deliver_pack(
                pack_id=args.pack_id,
                title=args.title,
                claims=claims,
                schema_version=args.schema_version,
                out_dir=out_dir,
            ))
            return 0

        if args.command == "impact":
            document = json.loads(Path(args.input).read_text(encoding="utf-8"))
            result = ingest_period_change(store, args.project, document, episode_id=args.episode or None)
            if args.output:
                Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _print(result)
            return 0

        if args.command == "record":
            if args.kind == "artifact":
                _print(
                    register_artifact(
                        store,
                        args.project,
                        Path(args.path),
                        role=args.role,
                        seal=args.seal,
                        lifecycle_scope=args.lifecycle_scope,
                    )
                )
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
                    lifecycle_scope=args.lifecycle_scope,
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
                    lifecycle_scope=args.lifecycle_scope,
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
            elif args.kind == "issue-stage":
                _print(
                    store.advance_issue_stage(
                        args.project,
                        args.issue_id,
                        stage=args.stage,
                        receipt_ids=args.receipt,
                        actor=args.by,
                        actor_type=args.actor_type,
                        note=args.note,
                    )
                )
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
                if args.actor_type == "HUMAN_SIGNED":
                    raise PermissionError("Use `resovo signoff --approval-receipt FILE` with an external human approval receipt")
                channel = "kernel_api"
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
                    confirmation_channel=channel,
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

        if args.command == "signoff":
            receipt = json.loads(Path(args.approval_receipt).read_text(encoding="utf-8")) if args.approval_receipt else None
            _print(
                store.record_human_signoff(
                    args.project,
                    actor_name=args.by,
                    summary=args.summary,
                    decision_type=args.decision_type,
                    rationale=args.rationale,
                    manuscript_ids=args.manuscript,
                    claim_ids=args.claim,
                    human_contribution_level=args.level,
                    approval_receipt=receipt,
                )
            )
            return 0

        if args.command == "approve":
            receipt = json.loads(Path(args.approval_receipt).read_text(encoding="utf-8")) if args.approval_receipt else None
            _print(
                store.approve_pending_judgment(
                    args.project,
                    args.proposal_id,
                    actor_name=args.by,
                    rationale=args.rationale,
                    human_contribution_level=args.level,
                    approval_receipt=receipt,
                )
            )
            return 0

        if args.command == "checkpoint":
            if args.cp_cmd == "create":
                _print(create_checkpoint(store, args.project, label=args.label, note=args.note))
            elif args.cp_cmd == "list":
                _print({"project_id": args.project, "checkpoints": list_checkpoints(store, args.project)})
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
                input_files=[Path(x) for x in args.inputs] or None,
                output_files=[Path(x) for x in args.outputs] or None,
                claim_ids=args.claim,
                issue_ids=args.issue,
                episode_id=args.episode,
                lifecycle_scope=args.lifecycle_scope,
                summary=args.summary,
            )
            _print(res)
            return 0 if res["exit_code"] == 0 else 1

        if args.command == "sync":
            _print(
                sync_workspace(
                    store,
                    args.project,
                    seal=args.seal,
                    register_discovered=args.discover_register,
                )
            )
            return 0

        if args.command == "diff":
            _print(
                diff_files_and_state(
                    store,
                    args.project,
                    Path(args.file_a),
                    Path(args.file_b),
                    from_checkpoint=args.from_checkpoint,
                    to_checkpoint=args.to_checkpoint,
                )
            )
            return 0

        if args.command == "gate":
            report = evaluate_gate(
                store,
                args.project,
                scope=args.scope,
                target_venue=args.target,
                manuscript_ids=args.manuscript,
            )
            _print(report)
            return 0 if report["release_state"] != "HOLD" else 2

        if args.command == "export":
            out = Path(args.out) if args.out else None
            if args.format == "bundle":
                _print(export_integrity_bundle(store, args.project, out, scope=args.scope))
            else:
                _print(export_scientific_fact_pack(store, args.project, out, schema_version=args.schema_version))
            return 0

        if args.command == "claim":
            if args.claim_cmd == "transition":
                enforce_episode_guard(
                    store,
                    args.project,
                    getattr(args, "episode_id", None),
                    action=f"claim_transition:{args.status}",
                    required_permission="create_artifacts",
                )
                _print(store.transition_claim_status(args.project, args.claim_id, args.status, note=args.note))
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
            elif args.ep_cmd == "resume":
                _print(resume_episode(store, args.project, args.episode_id))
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
            elif args.disc_cmd == "mvr":
                _print(
                    record_mvr_result(
                        store,
                        args.project,
                        args.opportunity_id,
                        evidence_id=args.evidence_id,
                        supports_opportunity=args.supports,
                        note=args.note,
                    )
                )
            elif args.disc_cmd == "voi":
                _print(
                    record_voi_calibration(
                        store,
                        args.project,
                        recommended_action=args.action,
                        predicted_voi=args.predicted_voi,
                        realized_outcome=args.realized_outcome,
                        uncertainty_reduced=args.uncertainty_reduced,
                        cost_saved_or_spent=args.cost,
                        lesson_for_next_decision=args.lesson,
                        actor_name=args.by,
                    )
                )
            return 0

        if args.command == "provenance":
            if args.prov_cmd == "record":
                channel = (
                    _confirm_human_entry(
                        args.confirm_human,
                        f"Recording human contribution [{args.kind}] in '{args.project}' as '{args.by}': {args.summary}",
                    )
                    if args.actor_type == "HUMAN_SIGNED"
                    else "cli_confirmed"
                )
                _print(
                    record_contribution_step(
                        store,
                        args.project,
                        contributor_type=args.actor_type,
                        contributor_name=args.by,
                        contribution_kind=args.kind,
                        summary=args.summary,
                        target_ids=args.target,
                        rationale=args.rationale,
                        human_contribution_level=args.level,
                        confirmation_channel=channel,
                        approval_receipt=(
                            json.loads(Path(args.approval_receipt).read_text(encoding="utf-8"))
                            if args.actor_type == "HUMAN_SIGNED" and args.approval_receipt
                            else None
                        ),
                    )
                )
            elif args.prov_cmd == "report":
                _print(build_contribution_provenance_report(store, args.project))
            return 0

        if args.command == "progress":
            _print(
                build_progress_report(
                    store,
                    args.project,
                    baseline_checkpoint=args.from_checkpoint,
                    target_checkpoint=args.to_checkpoint,
                )
            )
            return 0

        if args.command == "align":
            _print(check_alignment(store, args.project))
            return 0

        if args.command == "references":
            if args.ref_cmd == "extract":
                mp = Path(args.manuscript) if args.manuscript else None
                _print(extract_and_register_references(store, args.project, mp))
            elif args.ref_cmd == "verify":
                axes_val = json.loads(args.axes) if getattr(args, "axes", "") else None
                _print(
                    verify_reference_primary(
                        store,
                        args.project,
                        args.evidence_id,
                        status=args.status,
                        reviewer=args.reviewer,
                        note=args.note,
                        axes=axes_val,
                    )
                )
            return 0

        if args.command == "portfolio":
            _print(portfolio_overview(store))
            return 0

        if args.command == "economics":
            _print(build_economics_report(store, args.project))
            if getattr(args, "execution_usage", ""):
                from .economics import export_execution_usage_records

                records = export_execution_usage_records(store, args.project)
                Path(args.execution_usage).write_text(
                    json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                )
            return 0

        if args.command == "skill":
            if args.skill_cmd == "path":
                _print({"skill_root": str(locate_skill_root())})
            elif args.skill_cmd == "verify":
                res = verify_skill_bundle()
                _print(res)
                return 0 if res["valid"] else 1
            elif args.skill_cmd == "install":
                _print(install_skill(Path(args.target), overwrite=args.overwrite))
            return 0

        if args.command == "memory":
            if args.mem_cmd == "summary":
                _print(build_research_memory(store, args.project))
            elif args.mem_cmd == "failures":
                if args.project:
                    _print(extract_failure_memory(store, args.project))
                else:
                    _print(
                        query_cross_project_failures(
                            store, query=args.query, reason_type=args.reason_type
                        )
                    )
            elif args.mem_cmd == "query":
                _print(
                    query_research_memory(
                        store,
                        query=args.query,
                        project_id=args.project,
                        buckets=args.bucket,
                        limit=args.limit,
                    )
                )
            elif args.mem_cmd == "handoff":
                _print(
                    build_session_handoff(
                        store,
                        args.project,
                        include_cross_project_failures=not args.no_cross_project,
                        auto_sync=not args.no_sync,
                    )
                )
            return 0

        if args.command == "bench":
            if args.study:
                raw = json.loads(Path(args.study).read_text(encoding="utf-8"))
                records = raw if isinstance(raw, list) else (raw.get("task_arm_scores") or raw.get("tasks") or [])
                _print(evaluate_six_arm_study(records))
                return 0
            res = run_full_60_task_benchmark() if args.suite == "full" else run_builtin_regression_bench()
            _print(res)
            return 0 if res["verdict"] == "PASS" else 1

        if args.command == "audit":
            raw_text = Path(args.file).read_text(encoding="utf-8", errors="replace") if args.file else None
            preset = args.preset or (None if (args.project or raw_text is not None) else "market-synthetic-trap")
            report = run_readiness_audit(
                store,
                preset_id=preset,
                project_id=args.project,
                text=raw_text,
                study_name=Path(args.file).name if args.file else None,
            )
            if args.outreach_template:
                report["outreach_draft"] = compose_research_outreach(report, template_id=args.outreach_template)
            _print(report)
            return 0 if not report["pre_decision_warning"] else 1

        if args.command == "study-plan":
            secondaries = (
                [{"track": args.secondary_track, "share_pct": args.secondary_share}]
                if args.secondary_track and args.secondary_share > 0
                else []
            )
            plan = build_study_pacing_plan(
                total_quota=args.total_quota,
                days=args.days,
                shape=args.shape,
                unit_kind=args.unit_kind,
                secondary_tracks=secondaries,
                min_track_quota=args.min_track_quota,
                readiness_score=args.readiness_score,
            )
            _print(plan)
            return 0 if plan["verdict"] != "BLOCKED" else 1

        if args.command == "serve":
            from .web_console import create_server

            server, _app = create_server(host=args.host, port=args.port, home=args.home)
            print("Resovo strict-CSP workbench running at http://%s:%d/audit (and /studies/new)" % (args.host, args.port))
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.server_close()
            return 0

    except Exception as exc:
        _print({"error": type(exc).__name__, "message": str(exc)})
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
