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
- ``resovo episode`` (start / action / finish)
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
from .discovery import (
    build_novelty_dossier,
    record_go_no_go,
    record_mvr_result,
    record_voi_calibration,
    register_opportunity,
)
from .economics import build_economics_report
from .episodes import finish_episode, record_episode_action, start_episode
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
from .receipt import run_receipt
from .schemas import Claim, Evidence, Issue, Judgment, Link, make_id
from .skill_assets import install_skill, locate_skill_root, verify_skill_bundle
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
    r_art.add_argument("--lifecycle-scope", default="active")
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
    r_clm.add_argument("--lifecycle-scope", default="active")
    r_clm.add_argument("--limitation", action="append", default=[])
    r_clm.add_argument("--condition", action="append", default=[])

    r_ev = rec_sub.add_parser("evidence")
    r_ev.add_argument("--project", required=True)
    r_ev.add_argument("--id", default=None)
    r_ev.add_argument("--class", required=True, dest="evidence_class")
    r_ev.add_argument("--summary", required=True)
    r_ev.add_argument("--status", default="UNCHECKED")
    r_ev.add_argument("--citation", default="")
    r_ev.add_argument("--lifecycle-scope", default="active")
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

    r_stg = rec_sub.add_parser("issue-stage")
    r_stg.add_argument("--project", required=True)
    r_stg.add_argument("--issue-id", required=True)
    r_stg.add_argument("--stage", required=True)
    r_stg.add_argument("--receipt", action="append", default=[])
    r_stg.add_argument("--by", required=True)
    r_stg.add_argument("--actor-type", default="MACHINE_VERIFIED")
    r_stg.add_argument("--note", default="")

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

    # Independent human signoff & proposal approval (RES-105 / RES-106)
    p_sign = sub.add_parser("signoff", help="Independent human signoff bound to current manuscript SHA-256 & claim versions.")
    p_sign.add_argument("--project", required=True)
    p_sign.add_argument("--by", required=True)
    p_sign.add_argument("--summary", required=True)
    p_sign.add_argument("--decision-type", default="signoff")
    p_sign.add_argument("--rationale", default="")
    p_sign.add_argument("--manuscript", action="append", default=None)
    p_sign.add_argument("--claim", action="append", default=None)
    p_sign.add_argument("--level", default="H4")
    p_sign.add_argument("--confirm-human", action="store_true", help="Explicitly confirm human invocation in non-TTY scripts.")

    p_app = sub.add_parser("approve", help="Approve a PENDING_HUMAN_APPROVAL proposal as a version-bound HUMAN_SIGNED judgment.")
    p_app.add_argument("--project", required=True)
    p_app.add_argument("--proposal-id", required=True)
    p_app.add_argument("--by", required=True)
    p_app.add_argument("--rationale", default="")
    p_app.add_argument("--level", default="H3")
    p_app.add_argument("--confirm-human", action="store_true")

    # Scientific Checkpoints (RES-101)
    p_cp = sub.add_parser("checkpoint", help="Create or list immutable Scientific Checkpoints.")
    cp_sub = p_cp.add_subparsers(dest="cp_cmd", required=True)
    cp_c = cp_sub.add_parser("create")
    cp_c.add_argument("--project", required=True)
    cp_c.add_argument("--label", default="")
    cp_c.add_argument("--note", default="")
    cp_l = cp_sub.add_parser("list")
    cp_l.add_argument("--project", required=True)

    # receipt
    p_rcp = sub.add_parser("receipt", help="Execute a command and record L2 execution receipt.")
    rcp_sub = p_rcp.add_subparsers(dest="receipt_cmd", required=True)
    rcp_run = rcp_sub.add_parser("run")
    rcp_run.add_argument("--project", required=True)
    rcp_run.add_argument("--cwd", default=None)
    rcp_run.add_argument("--timeout", type=int, default=300)
    rcp_run.add_argument("--input", action="append", default=[], dest="inputs")
    rcp_run.add_argument("--output", action="append", default=[], dest="outputs")
    rcp_run.add_argument("--claim", action="append", default=[])
    rcp_run.add_argument("--issue", action="append", default=[])
    rcp_run.add_argument("--episode", default="")
    rcp_run.add_argument("--lifecycle-scope", default="active")
    rcp_run.add_argument("--summary", default="")
    rcp_run.add_argument("cmd", nargs=argparse.REMAINDER, help="Command after --")

    # sync & diff
    p_sync = sub.add_parser("sync", help="Passively detect disk edits/deletions, propagate invalidation, and surface new assets.")
    p_sync.add_argument("--project", required=True)
    p_sync.add_argument("--seal", action="store_true")
    p_sync.add_argument("--discover-register", action="store_true", help="Automatically register newly discovered untracked workspace assets.")

    p_diff = sub.add_parser("diff", help="Compare two files with checkpoint-backed scientific delta.")
    p_diff.add_argument("--project", required=True)
    p_diff.add_argument("file_a")
    p_diff.add_argument("file_b")
    p_diff.add_argument("--from-checkpoint", default=None)
    p_diff.add_argument("--to-checkpoint", default=None)

    # gate & export
    p_gate = sub.add_parser("gate", help="Evaluate L1–L4 graded release gate over active paper closure.")
    p_gate.add_argument("--project", required=True)
    p_gate.add_argument("--scope", default="submission_ready")
    p_gate.add_argument("--target", default="")
    p_gate.add_argument("--manuscript", action="append", default=None)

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

    # discover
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
    d_mvr = disc_sub.add_parser("mvr")
    d_mvr.add_argument("--project", required=True)
    d_mvr.add_argument("--opportunity-id", required=True)
    d_mvr.add_argument("--evidence-id", required=True)
    d_mvr.add_argument("--supports", action="store_true", help="MVR evidence supports opportunity (default: contradicts).")
    d_mvr.add_argument("--note", default="")

    # provenance (V1.2 Human Contribution Provenance Ledger)
    p_prov = sub.add_parser("provenance", help="Record or inspect 3-axis Human Contribution Provenance Ledger.")
    prov_sub = p_prov.add_subparsers(dest="prov_cmd", required=True)
    pr_rec = prov_sub.add_parser("record")
    pr_rec.add_argument("--project", required=True)
    pr_rec.add_argument("--actor-type", default="HUMAN_SIGNED")
    pr_rec.add_argument("--by", required=True)
    pr_rec.add_argument("--kind", required=True)
    pr_rec.add_argument("--summary", required=True)
    pr_rec.add_argument("--target", action="append", default=[])
    pr_rec.add_argument("--rationale", default="")
    pr_rec.add_argument("--level", default="N/A")
    pr_rec.add_argument("--confirm-human", action="store_true")
    pr_rep = prov_sub.add_parser("report")
    pr_rep.add_argument("--project", required=True)

    # progress & alignment
    p_prog = sub.add_parser("progress", help="Compute checkpoint-based 5-axis non-compensatory Scientific Progress Report.")
    p_prog.add_argument("--project", required=True)
    p_prog.add_argument("--from-checkpoint", default=None)
    p_prog.add_argument("--to-checkpoint", default=None)

    p_align = sub.add_parser("align", help="Check Research Alignment against frozen Constitution.")
    p_align.add_argument("--project", required=True)

    # references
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

    # portfolio & economics
    sub.add_parser("portfolio", help="Portfolio overview and cross-paper overlap check.")

    p_econ = sub.add_parser("economics", help="Research Economics cost & value ledger report.")
    p_econ.add_argument("--execution-usage", default="", help="Also write ovo.execution-usage/1 records for Verovo to this JSON file.")
    p_econ.add_argument("--project", default=None)

    # skill bundle management (RES-115)
    p_skill = sub.add_parser("skill", help="Locate, verify, or install bundled Host-Agent research skills.")
    sk_sub = p_skill.add_subparsers(dest="skill_cmd", required=True)
    sk_sub.add_parser("path")
    sk_sub.add_parser("verify")
    sk_inst = sk_sub.add_parser("install")
    sk_inst.add_argument("--target", required=True, help="Target Host-Agent skills directory.")
    sk_inst.add_argument("--overwrite", action="store_true")

    # memory & cross-session continuity (RES-219 / RES-220)
    p_mem = sub.add_parser("memory", help="Personal research memory, failure-route reuse, and cross-session handoff.")
    mem_sub = p_mem.add_subparsers(dest="mem_cmd", required=True)
    mem_sum = mem_sub.add_parser("summary", help="Build the 7-bucket personal research memory projection.")
    mem_sum.add_argument("--project", required=True)
    mem_fail = mem_sub.add_parser("failures", help="Inspect failure memories (project-scoped or cross-project).")
    mem_fail.add_argument("--project", default=None)
    mem_fail.add_argument("--query", default="")
    mem_fail.add_argument("--reason-type", default="")
    mem_q = mem_sub.add_parser("query", help="Precision item-level research memory retrieval (RES-311).")
    mem_q.add_argument("--query", required=True)
    mem_q.add_argument("--project", default=None)
    mem_q.add_argument("--bucket", action="append", default=None)
    mem_q.add_argument("--limit", type=int, default=20)
    mem_ho = mem_sub.add_parser("handoff", help="Generate a sync-verified cross-session continuity handoff brief.")
    mem_ho.add_argument("--project", required=True)
    mem_ho.add_argument("--no-cross-project", action="store_true")
    mem_ho.add_argument("--no-sync", action="store_true")

    # bench
    p_bench = sub.add_parser("bench", help="Run built-in L1 contract suites or analyze a real paired Six-Arm study.")
    p_bench.add_argument("--suite", choices=("smoke", "full"), default="smoke")
    p_bench.add_argument(
        "--study",
        default=None,
        help="Path to a blind-scored Six-Arm JSON file to evaluate with paired 95%% CIs (RES-215).",
    )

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
                    channel = _confirm_human_entry(
                        False,
                        f"Recording HUMAN_SIGNED judgment in '{args.project}' as '{args.actor_name}': {args.summary}",
                    )
                else:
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
            channel = _confirm_human_entry(
                args.confirm_human,
                f"Signing off project '{args.project}' as '{args.by}': {args.summary}",
            )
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
                    confirmation_channel=channel,
                )
            )
            return 0

        if args.command == "approve":
            channel = _confirm_human_entry(
                args.confirm_human,
                f"Approving proposal '{args.proposal_id}' in project '{args.project}' as '{args.by}'",
            )
            _print(
                store.approve_pending_judgment(
                    args.project,
                    args.proposal_id,
                    actor_name=args.by,
                    rationale=args.rationale,
                    human_contribution_level=args.level,
                    confirmation_channel=channel,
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

    except Exception as exc:
        _print({"error": type(exc).__name__, "message": str(exc)})
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
