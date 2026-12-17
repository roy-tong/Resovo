# resovo.

**由 AI 智能体驱动的个人科研实验室。**

[![X @elliwoodtong](https://img.shields.io/badge/X-@elliwoodtong-black)](https://x.com/elliwoodtong)
[![OVO Discord](https://img.shields.io/badge/Discord-OVO%20Lab-5865F2)](https://discord.gg/UqrM8MCXb)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **当前状态：** `v1.3.2`（OVO Lab 创始人自用主力工具 · 记忆有效性校验、统一权限边界、因果输出回执与严谨六臂统计）。当前可在公开仓库独立复核的验证为：Linux (Python 3.9/3.12)、macOS、Windows 全平台 CI（57 项单元与负向对抗测试 PASS）、L1 60 项内核契约集（`60/60 PASS`，关键错误放行率 `0.0`），以及脱敏可复算的 L2 试点 Study Bundle（[`docs/studies/`](docs/studies/v12-dual-model-pilot-20261217/README.md)，可直接运行 `resovo bench --study docs/studies/v12-dual-model-pilot-20261217/study-scores.json` 复算）；更大样本的多盲评者 L2/L3 长期实证仍在推进。Resovo 闸门通过不替代同行评审。

---

## 为什么做 Resovo？

基础模型已经能读论文、推公式、写实验代码、生成初稿。但单靠更强的推理能力，仍无法为长期开展研究的独立研究者保证四件事：

- **研究价值与原创性（Worthiness & Originality）**：这个想法到底值不值得投入半年，还是仅仅给已有理论换了名字；
- **真实科研进步（Progress）**：第 7 版论文到底是解决了第 6 版的实质科学缺陷，还是只改了措辞；
- **依赖级联失效（Dependency Invalidation）**：改了一个上游假设或数据脚本后，下游哪些定理、复算回执和已关审稿问题已经过期；
- **科研诚信与责任（Integrity）**：正文里的主张与 AI 披露声明，是否和真实运行回执、人类科学判断逐项一致。

Resovo 采用 **极薄确定性内核（Python 3.9+ 零外部依赖，本地 JSONL/YAML + 可重建 SQLite） + 宿主原生 Agentic Skills**，让你继续使用 Codex、Claude Code、Antigravity 或任何未来更强的宿主 Agent，同时把科研状态、实跑回执与验证规则长期沉淀在自己手里。

## 核心架构

- **7 个类型化原子原语**：`Constitution`、`Artifact`、`Claim`、`Evidence`、`Link`、`Issue`、`Judgment`（另配 `ResearchEpisode` 及 OVO 族级 `ovo.capability-usage/1`、`resovo.cost-event/1`）。
- **4 项确定性内核服务**：版本状态与被动扫盘（`resovo sync`）、类型化依赖失效传播、L2 实跑回执（`resovo receipt run`）、L1–L4 分级交付闸门（`draft / research_accepted / review_ready / submission_ready`）。
- **4 种自然语言研究意图**（`skills/resovo/`）：`Discover`、`Advance`、`Challenge`、`Deliver`，内置闭卷 `author-defense` 协议。
- **发现、进步、组合与科研经济学**：8 维科研机会筛选、7 层原创性证据档案、宪章偏移检测与 5 维非补偿科学进步报告、参考文献自动抽取与原文核验账本、跨论文重复/数据泄漏检测、科研成本与价值双账本，以及内置回归评测（`resovo bench`）。
- **11 工具 MCP 服务**：`resovo-mcp`（stdio JSON-RPC 2.0，零外部依赖）。
- **OVO 家族协同**：导出 10 项 `Research Integrity Bundle` 与带成立条件和边界约束的 `resovo.scientific-fact-pack/1` 供 Folovo 消费。

## 快速上手

```bash
pip install -e .

# 原地接管已有科研目录（不移动、不改动原文件）
export RESOVO_HOME=./resovo-home
resovo import ./my-paper-repo --project paper-1 --title "My Paper" \
  --manuscript manuscript.md --archive-dir archives

# 包装执行真实脚本并记录 L2 运行回执
resovo receipt run --project paper-1 -- python3 verify.py

# 被动检测磁盘变更并触发依赖失效传播
resovo sync --project paper-1

# 运行 L1–L4 分级交付闸门
resovo gate --project paper-1 --scope submission_ready

# 导出 10 项科研诚信证据包或 Folovo 科学事实包
resovo export --project paper-1 --format bundle
resovo export --project paper-1 --format fact-pack
```

## 运行测试

```bash
python3 -m unittest discover -s tests -v
```

## 证据边界

- `resovo gate` 只验证已登记本地账本在 L1–L4 维度上的一致性，不替代外部人类同行评审。
- `RunReceipt` 只证明在声明采集边界内命令实际执行过，不单独证明现实世界外部有效性。
- 接入前缺失的历史记录一律标为 `UNCAPTURED_LEGACY`，未完成独立核验前阻止宣称完整溯源。
