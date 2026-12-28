# Resovo

**把商业实证用研、长周期科研论证与深度报告 Deck，锁在同一套防漂移证据账本上。**

[![OVO Lab](https://img.shields.io/badge/OVO%20Lab-Research%20Engine-0c0e0d)](https://roy-tong.github.io/ovo/resovo/)
[![X @elliwoodtong](https://img.shields.io/badge/X-@elliwoodtong-black)](https://x.com/elliwoodtong)
[![OVO Discord](https://img.shields.io/badge/Discord-OVO%20Lab-5865F2)](https://discord.gg/UqrM8MCXb)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

<p><a href="README.md">English</a> · <a href="https://roy-tong.github.io/ovo/resovo/">Resovo 产品页</a> · <a href="https://roy-tong.github.io/academic/">OVO Lab 学术研究门户</a></p>

> **OVO Lab 产品线整合说明（2026-12）：** Resovo（现行内核 `v1.4.0`，正推进 `v2.0` 原生单二进制统一架构）现已成为 OVO Lab 唯一的实证研究与知识工作台——整体并入原 **[Askovo](https://github.com/roy-tong/Askovo)**（24 源一手评论采集、七节点商业痛点主链、需求验证实验与 IPD 产品组合分析）及原 **[Folovo](https://github.com/roy-tong/Folovo)** 研究交付线（多源行业信号追踪、证据简报、长文润色与静态 HTML Deck 编译）。

---

## 为什么做 Resovo？

基础大模型已经能在几分钟内总结市场、推导公式、写实验脚本、生成四十页报告。但单靠通用推理，仍然无法为有真金白银代价的产品决策与长周期学术论文保证三件事：

- **一手真实需求与反例保留（商业用研模式 · 合并自 Askovo）**：分清「用户嘴上许愿」和「真实付费与流失行为」，拒绝拿合成用户充当需求证据，并向 **[Adovo](https://github.com/roy-tong/Adovo)** 输出哈希锁定的唯一买手痛点正本；
- **科研价值、真实进步与级联失效（学术科研模式 · Resovo Core）**：判断新版本到底解决了实质科学缺陷还是只改了措辞；当上游假设或数据脚本发生改动时，自动将受影响的下游定理、未投广告卖点或文稿章节标记为过期重审；
- **有来源的报告与静态 HTML Deck（编译交付模式 · 合并自 Folovo 研究侧）**：外部证据不足时自动停在补证阶段，逐项核对原文数字与平台规范后再输出商业决策简报、深度长文或静态 HTML 演示稿。

## 核心架构

- **7 类确定性原语 + 七节点商业主链**：`Constitution`、`Artifact`、`Claim`、`Evidence`、`Link`、`Issue`、`Judgment` 原语，兼容 `场景 → 用户 → 痛点 → 需求 → 功能 → 产品 → 商业` 七节点主链。
- **统一多源采集与持续监控**：整合 24 个社区/评论采集源、AIHOT / AI News Radar / 中英文 RSS / arXiv / Hacker News 信号流与学术文献解析。
- **4 项确定性内核服务**：版本状态与被动扫盘（`resovo sync`）、类型化依赖失效传播、L2 实跑回执（`resovo receipt run`）、L1–L4 分级交付门禁（`draft / research_accepted / review_ready / submission_ready`）。
- **宿主原生 CLI 与 MCP 服务（`resovo-mcp`）**：配合 Codex、Claude Code、Antigravity 等宿主开箱运行；原生兼容层继续支持 `askovo` 与 `folovo` 历史命令行别名。
- **三核协同接口**：向上游/下游导出唯一买手痛点正本与 `resovo.scientific-fact-pack/1` 供 **Adovo** 消费，导出执行与核验证据包交 **[Verovo](https://github.com/roy-tong/Verovo)** 独立复核。

## 快速上手

```bash
pip install -e .

# 原地接管已有研究或论文目录（不移动、不篡改原文件）
export RESOVO_HOME=./resovo-home
resovo import ./my-research-repo --project study-1 --title "Demand & Paper Study" \
  --manuscript manuscript.md --archive-dir archives

# 包装执行真实脚本并记录 L2 运行回执
resovo receipt run --project study-1 -- python3 verify.py

# 被动检测磁盘变更并沿依赖边传播失效标记
resovo sync --project study-1

# 运行 L1–L4 分级交付门禁
resovo gate --project study-1 --scope submission_ready

# 导出 10 项科研诚信证据包或科学事实包
resovo export --project study-1 --format bundle
resovo export --project study-1 --format fact-pack
```

## 运行测试

```bash
python3 -m unittest discover -s tests -v
```

## 证据边界

- `resovo gate` 只校验本地采集边界内已登记账本的一致性，不替代外部人类专家拍板或同行评审。
- 模拟受访者绝不充当需求证据，便利样本不外推为市场规模。
- `RunReceipt` 仅证明声明边界内命令实际执行过；接入前缺失的历史记录保持 `UNCAPTURED_LEGACY`。
