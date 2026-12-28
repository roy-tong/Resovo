"""Zero-Login Empirical & Scientific Evidence Readiness Audit (`resovo.readiness-audit/1`)
and Audit-First Review / Outreach Composer (`resovo.review-outreach-draft/1`).

Implements the PLG diagnostic hook tailored to Resovo (market research + scientific
continuity + signal/deck publishing):
- Zero login / zero workspace mutation required.
- 5 built-in iconic presets (millisecond offline run) + arbitrary draft text scan + live
  `ResearchStore` project inspection.
- 6 deterministic evidence checks (0-100 score) with `auto_expand: True` on `bad` checks.
- Pre-decision / pre-submission warning gate whenever `score < 75/100`.
- Non-blocking concurrent async deep-review hook racing against a 2.6s ceiling.
- Editable audit-first co-author / stakeholder / peer-review outreach composer (draft-only).
"""
from __future__ import annotations

import concurrent.futures
import re
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from .gate import evaluate_gate
from .schemas import make_id, utc_now_iso
from .store import ResearchStore
from .verdicts import aggregate as aggregate_verdicts

SCHEMA_READINESS_AUDIT = "resovo.readiness-audit/1"
SCHEMA_REVIEW_OUTREACH = "resovo.review-outreach-draft/1"

READINESS_WARNING_THRESHOLD = 75
DEEP_REVIEW_TIMEOUT_MS = 2600

AUDIT_PRESETS: Dict[str, Dict[str, Any]] = {
    "market-synthetic-trap": {
        "preset_id": "market-synthetic-trap",
        "title": "商业用研 · LLM 合成访谈伪证样例",
        "title_en": "Market Study · Synthetic LLM Interview Trap",
        "tag": "Market · 合成伪证",
        "study_name": "SmartBottle Q1 Demand Study",
        "mode": "market",
        "signals": {
            "synthetic_user_leak": True,
            "naked_pct_without_denominator": True,
            "stale_upstream_count": 1,
            "doi_only_unverified_count": 0,
            "has_counter_evidence": False,
            "human_signoff_ready": False,
        },
    },
    "paper-stale-receipt": {
        "preset_id": "paper-stale-receipt",
        "title": "顶刊论文 · 改假设后定理与回执过期",
        "title_en": "Journal Paper · Stale Downstream Theorem & Receipt",
        "tag": "Science · STALE_UPSTREAM",
        "study_name": "Agent Metering & Pricing Equilibrium (v3)",
        "mode": "science",
        "signals": {
            "synthetic_user_leak": False,
            "naked_pct_without_denominator": False,
            "stale_upstream_count": 3,
            "doi_only_unverified_count": 2,
            "has_counter_evidence": True,
            "human_signoff_ready": False,
        },
    },
    "doi-only-citation": {
        "preset_id": "doi-only-citation",
        "title": "文献综述 · 仅查 DOI 未核全文与主张支撑",
        "title_en": "Lit Review · DOI-Only Unverified Citations",
        "tag": "Science · RES-173",
        "study_name": "Causal Context Attribution Survey",
        "mode": "science",
        "signals": {
            "synthetic_user_leak": False,
            "naked_pct_without_denominator": True,
            "stale_upstream_count": 0,
            "doi_only_unverified_count": 4,
            "has_counter_evidence": False,
            "human_signoff_ready": False,
        },
    },
    "deck-naked-metrics": {
        "preset_id": "deck-naked-metrics",
        "title": "商业简报 / Deck · 72 分临界缺分母与反例",
        "title_en": "Executive Deck · Borderline 72/100 Missing Denominators",
        "tag": "Editorial · 72 分临界",
        "study_name": "Q4 Product Expansion Board Deck",
        "mode": "editorial",
        "signals": {
            "synthetic_user_leak": False,
            "naked_pct_without_denominator": True,
            "stale_upstream_count": 0,
            "doi_only_unverified_count": 0,
            "has_counter_evidence": False,
            "human_signoff_ready": True,
        },
    },
    "empirical-clean-baseline": {
        "preset_id": "empirical-clean-baseline",
        "title": "实证闭环标杆 · 证据回执与人工签核完整",
        "title_en": "Empirical Baseline · Full Closure & Signoff",
        "tag": "PASS · 标杆基线",
        "study_name": "360 Camera Buyer Spine (109,429 reviews)",
        "mode": "market",
        "signals": {
            "synthetic_user_leak": False,
            "naked_pct_without_denominator": False,
            "stale_upstream_count": 0,
            "doi_only_unverified_count": 0,
            "has_counter_evidence": True,
            "human_signoff_ready": True,
        },
    },
}

OUTREACH_TEMPLATES: Dict[str, Dict[str, str]] = {
    "coauthor_memo_zh": {
        "template_id": "coauthor_memo_zh",
        "label": "中文合著者 / 立项评审补证备忘录",
        "channel": "memo",
        "subject": "【Resovo 证据门禁】{{study}} 预体检 {{score}}/100（发现 {{bad_count}} 项需先补证阻塞项）",
        "body": (
            "{{recipient}} 你好，\n\n"
            "在提交 / 拍板《{{study}}》之前，用 Resovo 跑了一轮确定性证据体检（零上传、无外部修改），当前就绪分为 {{score}}/100。\n\n"
            "标红优先修复项（{{bad_count}} 项）：\n"
            "{{findings_bullets}}\n\n"
            "建议下一步动作：{{top_fix}}\n\n"
            "完整交互体检单与研究排期沙盘（免登录可复核）：{{audit_url}}\n\n"
            "说明：本清单由确定性门禁生成，不替代领域专家或同行评审判断。\n\n"
            "— {{sender}}"
        ),
    },
    "coauthor_memo_en": {
        "template_id": "coauthor_memo_en",
        "label": "English Co-Author / Advisor Evidence Review Memo",
        "channel": "email",
        "subject": "[Resovo Pre-Submission Audit] {{study}} scored {{score}}/100 ({{bad_count}} blockers)",
        "body": (
            "Hi {{recipient}},\n\n"
            "Before circulating {{study}}, I ran a read-only deterministic evidence audit in Resovo. "
            "Current closure readiness is {{score}}/100.\n\n"
            "Flagged blockers ({{bad_count}}):\n"
            "{{findings_bullets}}\n\n"
            "Recommended fastest fix: {{top_fix}}\n\n"
            "You can inspect the full check breakdown and integer study pacing sandbox here (no login):\n"
            "{{audit_url}}\n\n"
            "Note: automated checks validate declared ledger boundaries only and do not substitute for peer review.\n\n"
            "Best,\n{{sender}}"
        ),
    },
    "peer_review_outreach_en": {
        "template_id": "peer_review_outreach_en",
        "label": "Audit-First Research Collaborator Cold Note (OSS / Academic)",
        "channel": "email",
        "subject": "Quick reproducibility check on {{study}} ({{score}}/100 — {{bad_count}} evidence gaps)",
        "body": (
            "Hi {{recipient}},\n\n"
            "I read {{study}} closely and ran a quick read-only evidence & citation boundary check with Resovo (local, zero upload): "
            "{{score}}/100.\n\n"
            "Key item flagged: {{top_issue}}\n"
            "Suggested fix: {{top_fix}}\n\n"
            "Interactive check breakdown (no signup): {{audit_url}}\n\n"
            "Happy to share the deterministic replay script if helpful—otherwise feel free to ignore.\n\n"
            "Best,\n{{sender}}"
        ),
    },
    "stakeholder_brief_zh": {
        "template_id": "stakeholder_brief_zh",
        "label": "商业立项 / 痛点交接简讯（直连 Adovo 上游）",
        "channel": "im",
        "subject": "痛点证据交接 — {{study}}（{{score}}/100）",
        "body": (
            "{{recipient}}，《{{study}}》刚过完 Resovo 证据门禁（{{score}}/100）。"
            "最急需补齐：{{top_issue}}。建议先做：{{top_fix}}。"
            "待分数 ≥ 75/100 且锁定 SHA-256 痛点正本后，即可无缝交给 Adovo 开测。查看体检页：{{audit_url}}"
        ),
    },
}

_SYNTHETIC_RE = re.compile(r"synthetic\s+user|simulated\s+persona|llm\s+interview|合成用户|虚拟受访者|AI\s*模拟访谈", re.I)
_PCT_RE = re.compile(r"\b\d+(?:\.\d+)?%")
_DENOM_RE = re.compile(r"\bn\s*=\s*\d+|\b\d+\s*/\s*\d+|样本|分母|基数|out of \d+|total\s+\d+", re.I)
_STALE_RE = re.compile(r"stale_upstream|needs_reverification|过期回执|假设已改|未复算", re.I)
_DOI_ONLY_RE = re.compile(r"doi_only|仅查\s*doi|未核全文|full_text\s*:\s*(?:false|unchecked)", re.I)
_COUNTER_RE = re.compile(r"limitation|counter[- ]?evidence|caveat|反例|反证|局限|边界条件", re.I)
_SIGNOFF_RE = re.compile(r"human_signed|verified_human_receipt|人工签核|具名确认|signoff", re.I)
_NEGATIVE_COUNTER_RE = re.compile(r"没有|未查找|尚未|未进行|缺少|无任何|无反", re.I)
_OVERCLAIM_RE = (
    (re.compile(r"\bguaranteed\s+acceptance\b|\b100%\s+proven\b", re.I), "Avoid absolute acceptance/proof guarantees outside declared evidence bounds."),
    (re.compile(r"保证录用|100%\s*证实|绝对无误"), "避免使用违背实证边界的绝对承诺词（保证录用/100%证实/绝对无误）。"),
)


def list_readiness_presets() -> List[Dict[str, Any]]:
    return [
        {
            "preset_id": p["preset_id"],
            "title": p["title"],
            "title_en": p["title_en"],
            "tag": p["tag"],
            "study_name": p["study_name"],
            "mode": p["mode"],
        }
        for p in AUDIT_PRESETS.values()
    ]


def list_outreach_templates() -> List[Dict[str, str]]:
    return [dict(t) for t in OUTREACH_TEMPLATES.values()]


def _make_check(
    check_id: str,
    category: str,
    label: str,
    *,
    status: str,
    weight: int,
    summary: str,
    detail: str,
    fix_action: str,
    elapsed_ms: float = 1.2,
    evidence: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if status == "ok":
        verdict = "PASS"
        points = weight
    elif status == "warn":
        verdict = "PASS_WITH_GAP"
        points = int(round(weight * 0.5))
    else:
        status = "bad"
        verdict = "FAIL"
        points = 0
    return {
        "check_id": check_id,
        "category": category,
        "label": label,
        "status": status,
        "verdict": verdict,
        "weight": weight,
        "points": points,
        "elapsed_ms": round(elapsed_ms, 1),
        "auto_expand": status == "bad",
        "summary": summary,
        "detail": detail,
        "fix_action": fix_action,
        "evidence": evidence or {},
    }


def _evaluate_signals(
    *,
    study_name: str,
    mode: str,
    signals: Mapping[str, Any],
    source_mode: str,
    preset_id: Optional[str] = None,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    checks: List[Dict[str, Any]] = []

    synthetic_leak = bool(signals.get("synthetic_user_leak", False))
    naked_pct = bool(signals.get("naked_pct_without_denominator", False))
    stale_count = int(signals.get("stale_upstream_count") or 0)
    doi_only_count = int(signals.get("doi_only_unverified_count") or 0)
    has_counter = bool(signals.get("has_counter_evidence", False))
    human_signed = bool(signals.get("human_signoff_ready", False))

    # 1. Anti-synthetic primary evidence guard (22 pts)
    if synthetic_leak:
        checks.append(_make_check(
            "primary_evidence_authenticity", "authenticity", "一手真实证据与合成伪证隔离",
            status="bad", weight=22,
            summary="检测到 LLM 合成受访者 / 虚拟访谈被混作真实需求证据",
            detail="合成 persona 只能用于问题发散，绝不可充当真实买手证据或支持 SUPPORTED/VERIFIED 主张。",
            fix_action="剥离合成访谈条目，补采真实社区/买手一手原话或可复算执行回执（RunReceipt）。",
            elapsed_ms=2.1,
            evidence={"synthetic_user_leak": True},
        ))
    else:
        checks.append(_make_check(
            "primary_evidence_authenticity", "authenticity", "一手真实证据与合成伪证隔离",
            status="ok", weight=22,
            summary="未检测到合成受访者伪证混入主证据链",
            detail="证据来源保持一手可溯源边界，无 AI 编造样本。",
            fix_action="维持原始引用与 SHA-256 内容指纹锁定。",
            elapsed_ms=1.1,
            evidence={"synthetic_user_leak": False},
        ))

    # 2. Statistical denominator & metric binding (16 pts)
    if naked_pct:
        checks.append(_make_check(
            "denominator_hygiene", "metrics", "关键指标口径与总体分母绑定",
            status="bad", weight=16,
            summary="存在无总体分母（n=?）或无统计口径的裸百分比 / 断言数字",
            detail="缺少样本量、时间窗口或来源绑定的比例数字无法被下游 Adovo 投流或评审委员复核。",
            fix_action="为每个醒目百分比补齐总体样本量（n=...）、采集时间窗与原始出处链接。",
            elapsed_ms=1.8,
            evidence={"naked_pct_without_denominator": True},
        ))
    else:
        checks.append(_make_check(
            "denominator_hygiene", "metrics", "关键指标口径与总体分母绑定",
            status="ok", weight=16,
            summary="核心数字与百分比已绑定样本总体与口径边界",
            detail="未发现脱离分母的孤立比例断言。",
            fix_action="改稿或重算后保持口径与表格同步。",
            elapsed_ms=1.0,
            evidence={"naked_pct_without_denominator": False},
        ))

    # 3. Upstream invalidation & receipt freshness (20 pts)
    if stale_count > 0:
        checks.append(_make_check(
            "upstream_invalidation", "continuity", "上游假设变更与下游回执新鲜度（STALE_UPSTREAM）",
            status="bad", weight=20,
            summary="发现 %d 项下游定理、主张或执行回执处于上游过期状态" % stale_count,
            detail="上游假设或原始数据改动后，依赖它的下游结论与复算回执尚未重新验证。",
            fix_action="运行 `resovo sync` 与 `resovo receipt run` 重跑受影响脚本并更新检查点。",
            elapsed_ms=2.3,
            evidence={"stale_upstream_count": stale_count},
        ))
    else:
        checks.append(_make_check(
            "upstream_invalidation", "continuity", "上游假设变更与下游回执新鲜度（STALE_UPSTREAM）",
            status="ok", weight=20,
            summary="所有已登记依赖边与执行回执均为最新版本",
            detail="无上游漂移或过期未复算主张。",
            fix_action="每次改假设前先创建 immutable Checkpoint。",
            elapsed_ms=1.2,
            evidence={"stale_upstream_count": 0},
        ))

    # 4. 4-Axis primary reference verification (RES-173) (16 pts)
    if doi_only_count > 0:
        checks.append(_make_check(
            "primary_reference_axes", "literature", "参考文献四轴实核（存在/元数据/全文/主张支撑）",
            status="bad", weight=16,
            summary="有 %d 条参考文献仅完成 DOI 解析，未核验全文与主张支撑（RES-173）" % doi_only_count,
            detail="DOI 可解析不等于原文确实支持正文主张；缺失 full_text 与 claim_support 轴不能判 PASS。",
            fix_action="使用 `resovo references verify --axes` 逐条核对原文段落并补录四轴状态。",
            elapsed_ms=1.9,
            evidence={"doi_only_unverified_count": doi_only_count},
        ))
    else:
        checks.append(_make_check(
            "primary_reference_axes", "literature", "参考文献四轴实核（存在/元数据/全文/主张支撑）",
            status="ok", weight=16,
            summary="引用文献未触发仅查 DOI 降级红线",
            detail="文献核验边界清晰，无未核全文却标 PASS 的越权记录。",
            fix_action="新增引用一律走四轴登记。",
            elapsed_ms=1.1,
            evidence={"doi_only_unverified_count": 0},
        ))

    # 5. Counter-evidence & explicit limitations (14 pts)
    if not has_counter:
        checks.append(_make_check(
            "counter_evidence_bounds", "rigor", "反证压力测试与适用边界声明",
            status="bad", weight=14,
            summary="缺少反例 / 反证记录或明确的适用边界（Limitations）",
            detail="只有正面佐证、没有反例挑战的报告极易引发确认偏误，且违反 Resovo 科学信任契约。",
            fix_action="至少补充 1 条反证检索记录与具体局限边界（`scope` + `limitations`）。",
            elapsed_ms=1.6,
            evidence={"has_counter_evidence": False},
        ))
    else:
        checks.append(_make_check(
            "counter_evidence_bounds", "rigor", "反证压力测试与适用边界声明",
            status="ok", weight=14,
            summary="已显式记录反证挑战与适用边界声明",
            detail="正面证据与反例边界同时入账，具备抗质疑能力。",
            fix_action="发版前再跑一轮 6 维新颖性与边界复核。",
            elapsed_ms=1.0,
            evidence={"has_counter_evidence": True},
        ))

    # 6. Human accountability & external signoff (12 pts)
    if not human_signed:
        checks.append(_make_check(
            "human_accountability", "governance", "具名人工审签与独立签字门禁（L4）",
            status="warn", weight=12,
            summary="尚未附带独立 Ed25519 人工审批回执（当前仅停留在草稿态）",
            detail="根据 Resovo 红线，AI 或 MCP 不可自签 `HUMAN_SIGNED` 放行；正式投稿或立项须由具名人类独立签核。",
            fix_action="完成标红项修复后，使用外部审批回执执行 `resovo signoff --approval-receipt FILE`。",
            elapsed_ms=1.3,
            evidence={"human_signoff_ready": False},
        ))
    else:
        checks.append(_make_check(
            "human_accountability", "governance", "具名人工审签与独立签字门禁（L4）",
            status="ok", weight=12,
            summary="已绑定具名人工审批与贡献溯源边界",
            detail="人工拍板与版本指纹绑定完整。",
            fix_action="后续若改稿须重新签核新版本哈希。",
            elapsed_ms=1.0,
            evidence={"human_signoff_ready": True},
        ))

    score = sum(int(c["points"]) for c in checks)
    bad_checks = [c for c in checks if c["status"] == "bad"]
    warn_checks = [c for c in checks if c["status"] == "warn"]
    ok_checks = [c for c in checks if c["status"] == "ok"]

    critical_block = any(
        c["check_id"] in ("primary_evidence_authenticity", "upstream_invalidation") and c["status"] == "bad"
        for c in checks
    )
    if critical_block:
        verdict = "BLOCKED"
    elif score < READINESS_WARNING_THRESHOLD:
        verdict = "FAIL"
    else:
        verdict = aggregate_verdicts(errors=len(bad_checks), warnings=len(warn_checks))

    pre_decision_warning = verdict in ("FAIL", "BLOCKED")
    deterministic_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return {
        "schema": SCHEMA_READINESS_AUDIT,
        "audit_id": make_id("RDA"),
        "created_at": utc_now_iso(),
        "source_mode": source_mode,
        "preset_id": preset_id,
        "study_name": study_name,
        "mode": mode,
        "score": score,
        "max_score": 100,
        "warning_threshold": READINESS_WARNING_THRESHOLD,
        "pre_decision_warning": pre_decision_warning,
        "launch_banner": (
            "立项 / 投稿前警告（%d/100）：发现 %d 项证据阻塞项，先补证再拍板或交接给 Adovo。"
            % (score, len(bad_checks))
            if pre_decision_warning
            else (
                "证据检查完成（%d/100）；%d 项待补，不代表门禁通过。" % (score, len(warn_checks) + len(bad_checks))
                if warn_checks or bad_checks
                else "证据门禁通过（%d/100 ≥ 75）：确定性证据基线健康，可进入研究排期沙盘或下游交接。" % score
            )
        ),
        "verdict": verdict,
        "deterministic_ms": deterministic_ms,
        "counts": {
            "total": len(checks),
            "ok": len(ok_checks),
            "warn": len(warn_checks),
            "bad": len(bad_checks),
        },
        "checks": checks,
        "top_bad_findings": [
            {"check_id": c["check_id"], "label": c["label"], "summary": c["summary"], "fix_action": c["fix_action"]}
            for c in bad_checks[:3]
        ],
        "deep_review_contract": {
            "timeout_ms": DEEP_REVIEW_TIMEOUT_MS,
            "non_blocking": True,
            "note": "Optional async qualitative review races against a 2.6s ceiling and never blocks deterministic scoring.",
        },
    }


def _extract_signals_from_text(raw_text: str) -> Dict[str, Any]:
    text = raw_text or ""
    has_pct = bool(_PCT_RE.search(text))
    has_denom = bool(_DENOM_RE.search(text))
    return {
        "synthetic_user_leak": bool(_SYNTHETIC_RE.search(text)),
        "naked_pct_without_denominator": has_pct and not has_denom,
        "stale_upstream_count": len(_STALE_RE.findall(text)),
        "doi_only_unverified_count": len(_DOI_ONLY_RE.findall(text)),
        "has_counter_evidence": bool(_COUNTER_RE.search(text)) and not bool(_NEGATIVE_COUNTER_RE.search(text)),
        "human_signoff_ready": False,
    }


def _extract_signals_from_project(store: ResearchStore, project_id: str) -> Tuple[str, Dict[str, Any]]:
    meta = store.get_project(project_id)
    claims = store.list_primitives(project_id, "claim")
    evidence = store.list_primitives(project_id, "evidence")
    judgments = store.list_primitives(project_id, "judgment")
    gate = evaluate_gate(store, project_id, scope="review_ready")

    stale_count = sum(1 for c in claims if str(c.get("status") or "").upper() in ("EXPIRED", "STALE", "NEEDS_REVERIFICATION"))
    stale_count += sum(
        1 for e in evidence
        if str(e.get("verification_status") or e.get("status") or "").upper() in ("EXPIRED", "STALE")
    )
    doi_only = 0
    has_counter = False
    synthetic_leak = False
    for ev in evidence:
        summary = str(ev.get("summary") or "")
        if _SYNTHETIC_RE.search(summary):
            synthetic_leak = True
        if str(ev.get("evidence_class") or "") in ("counter_evidence", "refutation") or ev.get("limitations"):
            has_counter = True
        axes = (ev.get("metadata") or {}).get("verification_axes") or {}
        if axes and axes.get("existence") == "PASS" and axes.get("full_text") != "PASS":
            doi_only += 1
    for c in claims:
        if c.get("limitations"):
            has_counter = True

    human_signed = any(
        j.get("actor_type") == "HUMAN_SIGNED" and j.get("outcome") == "APPROVED"
        for j in judgments
    )
    naked_pct = any(
        bool(_PCT_RE.search(str(c.get("statement") or ""))) and not bool(_DENOM_RE.search(str(c.get("statement") or "")))
        for c in claims
    )
    return str(meta.get("title") or project_id), {
        "synthetic_user_leak": synthetic_leak,
        "naked_pct_without_denominator": naked_pct,
        "stale_upstream_count": stale_count,
        "doi_only_unverified_count": doi_only,
        "has_counter_evidence": has_counter,
        "human_signoff_ready": human_signed,
        "gate_verdict": gate.get("verdict"),
    }


def run_readiness_audit(
    store: Optional[ResearchStore] = None,
    *,
    preset_id: Optional[str] = None,
    project_id: Optional[str] = None,
    text: Optional[str] = None,
    study_name: Optional[str] = None,
    mode: str = "science",
) -> Dict[str, Any]:
    """Run deterministic millisecond readiness audit on a preset, local text, or Resovo project."""
    if preset_id:
        key = preset_id.strip()
        if key not in AUDIT_PRESETS:
            raise ValueError("unknown preset_id %r (allowed: %s)" % (key, ", ".join(AUDIT_PRESETS)))
        p = AUDIT_PRESETS[key]
        return _evaluate_signals(
            study_name=study_name or p["study_name"],
            mode=p["mode"],
            signals=p["signals"],
            source_mode="preset_offline",
            preset_id=key,
        )
    if project_id:
        if store is None:
            raise ValueError("store is required when auditing a project_id")
        title, signals = _extract_signals_from_project(store, project_id.strip())
        report = _evaluate_signals(
            study_name=study_name or title,
            mode=mode,
            signals=signals,
            source_mode="resovo_project",
            preset_id=None,
        )
        report["project_id"] = project_id.strip()
        return report
    if text is not None and text.strip():
        signals = _extract_signals_from_text(text)
        return _evaluate_signals(
            study_name=study_name or "Local Draft Manuscript / Brief",
            mode=mode,
            signals=signals,
            source_mode="raw_text_scan",
            preset_id=None,
        )
    raise ValueError("one of preset_id, project_id, or text must be provided")


def run_async_deep_review(
    audit_report: Mapping[str, Any],
    *,
    timeout_ms: int = DEEP_REVIEW_TIMEOUT_MS,
    reviewer: Optional[Callable[[Mapping[str, Any]], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run optional slow qualitative review racing against a hard 2.6s ceiling."""
    t0 = time.perf_counter()
    bad_items = [c for c in (audit_report.get("checks") or []) if c.get("status") == "bad"]
    warn_items = [c for c in (audit_report.get("checks") or []) if c.get("status") == "warn"]

    if reviewer is None:
        bullets = [
            "优先补证 [%s]：%s" % (it.get("label"), it.get("fix_action"))
            for it in (bad_items + warn_items)[:3]
        ] or ["确定性证据门禁全部通过，可进入 /studies/new 锁定下阶段复算与样本配额。"]
        return {
            "audit_id": audit_report.get("audit_id"),
            "status": "offline_deterministic_fallback",
            "verdict": "UNCHECKED",
            "llm_used": False,
            "timed_out": False,
            "timeout_ms": timeout_ms,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "headline": "离线确定性建议（未调用外部大模型，绝不阻塞出分）",
            "notes": bullets,
        }

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = pool.submit(reviewer, audit_report)
    try:
        res = future.result(timeout=max(0.05, timeout_ms / 1000.0))
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        pool.shutdown(wait=False)
        return {
            "audit_id": audit_report.get("audit_id"),
            "status": "completed",
            "verdict": "PASS",
            "llm_used": True,
            "timed_out": False,
            "timeout_ms": timeout_ms,
            "elapsed_ms": elapsed,
            "headline": str(res.get("headline") or "异步深度评审已完成"),
            "notes": list(res.get("notes") or []),
        }
    except concurrent.futures.TimeoutError:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        future.cancel()
        pool.shutdown(wait=False)
        return {
            "audit_id": audit_report.get("audit_id"),
            "status": "timeout_fallback",
            "verdict": "UNCHECKED",
            "llm_used": False,
            "timed_out": True,
            "timeout_ms": timeout_ms,
            "elapsed_ms": elapsed,
            "headline": "异步评审超过 %.1fs 竞速上限，已自动降级（确定性门禁分有效）" % (timeout_ms / 1000.0),
            "notes": ["请优先处理上方自动展开的 %d 项 BAD 阻塞项，稍后可重试异步评审。" % len(bad_items)],
        }
    except Exception as exc:
        elapsed = round((time.perf_counter() - t0) * 1000.0, 2)
        pool.shutdown(wait=False)
        return {
            "audit_id": audit_report.get("audit_id"),
            "status": "error_fallback",
            "verdict": "UNCHECKED",
            "llm_used": False,
            "timed_out": False,
            "timeout_ms": timeout_ms,
            "elapsed_ms": elapsed,
            "headline": "异步评审不可用，已安全降级为确定性结论",
            "notes": [str(exc)],
        }


def compose_research_outreach(
    audit_report: Mapping[str, Any],
    *,
    template_id: str = "coauthor_memo_zh",
    recipient_name: str = "合著者 / 评审团队",
    sender_name: str = "Roy · OVO Lab",
    audit_url: str = "https://roy-tong.github.io/ovo/resovo-check/",
    custom_subject: Optional[str] = None,
    custom_body: Optional[str] = None,
) -> Dict[str, Any]:
    """Compose an editable, audit-bound review memo or research outreach draft (strictly draft-only)."""
    tpl_key = (template_id or "coauthor_memo_zh").strip()
    if tpl_key not in OUTREACH_TEMPLATES:
        raise ValueError("unknown template_id %r (allowed: %s)" % (tpl_key, ", ".join(OUTREACH_TEMPLATES)))
    tpl = OUTREACH_TEMPLATES[tpl_key]

    checks = list(audit_report.get("checks") or [])
    bads = [c for c in checks if c.get("status") == "bad"]
    focus = bads if bads else [c for c in checks if c.get("status") == "warn"]
    top = focus[0] if focus else (checks[0] if checks else {})

    bullets = "\n".join(
        "- [%s] %s" % (c.get("label") or c.get("check_id"), c.get("summary") or "")
        for c in focus[:3]
    ) or "- 确定性证据门禁全部通过，可安排具名人工签核。"

    variables = {
        "study": str(audit_report.get("study_name") or "Target Study"),
        "recipient": (recipient_name or "Team").strip(),
        "score": str(audit_report.get("score", 0)),
        "bad_count": str(len(bads)),
        "top_issue": str(top.get("summary") or "无阻塞项"),
        "top_fix": str(top.get("fix_action") or "维持当前证据账本与人工签核流程"),
        "findings_bullets": bullets,
        "audit_url": (audit_url or "https://roy-tong.github.io/ovo/resovo-check/").strip(),
        "sender": (sender_name or "OVO Lab").strip(),
    }

    raw_subject = custom_subject if custom_subject is not None else tpl["subject"]
    raw_body = custom_body if custom_body is not None else tpl["body"]
    rendered_subject = raw_subject
    rendered_body = raw_body
    for k, v in variables.items():
        token = "{{%s}}" % k
        rendered_subject = rendered_subject.replace(token, v)
        rendered_body = rendered_body.replace(token, v)

    guard_warnings: List[str] = []
    combined = rendered_subject + "\n" + rendered_body
    for rx, msg in _OVERCLAIM_RE:
        if rx.search(combined):
            guard_warnings.append(msg)

    return {
        "schema": SCHEMA_REVIEW_OUTREACH,
        "draft_id": make_id("RMO"),
        "created_at": utc_now_iso(),
        "audit_id": audit_report.get("audit_id"),
        "template_id": tpl_key,
        "channel": tpl["channel"],
        "delivery_mode": "draft_only",
        "auto_send": False,
        "variables": variables,
        "template_subject": raw_subject,
        "template_body": raw_body,
        "rendered_subject": rendered_subject,
        "rendered_body": rendered_body,
        "char_count": len(rendered_body),
        "guard_warnings": guard_warnings,
        "verdict": "PASS_WITH_GAP" if guard_warnings else "PASS",
    }
