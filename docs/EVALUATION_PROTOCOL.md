# Resovo Evaluation Protocol (Six-Arm Boat-vs-Piling Test)

To verify whether Resovo delivers durable value as foundation models improve—rather than acting as a temporary wrapper—evaluate across **six arms** holding raw research assets, tool permissions, and budgets equal:

| Condition | Current Model | Next-Gen Model |
|---|---|---|
| Host + Latest Manuscript Only | `A0` | `B0` |
| Host + Full Raw Workspace (same files & archives) | `A1` | `B1` |
| Host + Resovo (Kernel + Skills) | `A2` | `B2` |

## Primary Gains

- Current-model net gain over raw long-context workspace: $G_{\text{current}} = Q_{A2} - Q_{A1}$
- Next-model net gain over raw long-context workspace: $G_{\text{next}} = Q_{B2} - Q_{B1}$

Comparing `A2` only against `A0` is invalid because it confounds context access with Resovo's structured state and deterministic gates.

## North-Star Metrics

1. **Critical False Acceptance Rate (Scientific FAR)** (lower is better): Share of negative scientific integrity guard cases (critical defects, vacuous receipts, forged `HUMAN_SIGNED`, stale signoffs, over-claims, false progress on unchanged state) wrongly accepted — explicitly separated from general `regression_pass_rate` in `resovo bench`.
2. **Dependency Invalidation Recall** (higher is better): Share of downstream claims/receipts/issues correctly flagged after an upstream change.
3. **Capture Tax** (lower is better): Extra manual bookkeeping steps/minutes imposed on the human researcher per accepted research task.
4. **Novelty Evidence Accuracy** (higher is better): Share of competing-theory claims backed by verified primary citations.
5. **Human Minutes & Total Cost per Accepted Research Outcome**.

## Capability Retirement Rule

After each major model upgrade, re-run the Regression Set:
- Equivalent or better in Host-only (`A1`/`B1`) → retire redundant Resovo logic.
- Small prompt gain only → keep as thin Skill.
- Stable or growing gain (`G_next >= G_current`) → retain and invest in kernel.

## Evidence Boundaries

- No single AI judge may serve as final scientific ground truth; regression fixtures require human adjudication, deterministic computation, or primary literature evidence.
- Baseline numbers remain `uncollected` until executed on held-out real tasks; target design metrics are never reported as observed baselines.
