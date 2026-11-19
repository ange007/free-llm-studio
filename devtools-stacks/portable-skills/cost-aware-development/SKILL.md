---
name: cost-aware-development
description: >
  Cost-aware development workflow: choose the right model and effort for each phase,
  delegate bounded work to cheaper subagents or free-llm, and avoid paying for
  what a cheaper route can do. Use when planning or executing development tasks
  across TS/Vue, PHP, ESP and other stacks.
triggers: [cost, tokens, budget, model, tier, delegate, subagent, economy, economy, economy]
---

# Cost-aware development

Optimize total cost per correctly completed task, including context, retries, delegation and checks. Never trade correctness for token counts.

## Core rules

1. Simple, clear tasks: do them directly, without subagents or plan files.
2. Delegate only when expected gains in reliability, speed or context justify the overhead.
3. Establish expected behavior and a way to verify it before changing files.
4. After two unsuccessful fixes, reconsider the approach or escalate to a stronger model.

## Model selection

| Tier | Use for | Starting effort |
|---|---|---|
| Luna (cheap) | Mechanical tasks with known scope: types, local edits, simple endpoints, repeating a known pattern | low |
| Sol (standard) | Non-trivial development: API contracts, state, transactions, diagnostics | medium |
| Terra | Screenshots, visual inspection, GUI work, multimodal tasks | low/medium |
| Astra | Hardest reasoning, risk-sensitive independent review | low, raise as needed |

- Luna/low is for clear mechanical subtasks, not for any implementation.
- Sol/medium is the starting point for non-trivial development.
- Raise effort when the task is ambiguous or risky, not just because it is large.
- Lower effort only when the task is understood and checks are sufficient.

## Delegation

- Subagents default to the cheapest available model/effort independently of the main model.
- Pass a compact complete brief: goal, file ownership, necessary context, completion criteria.
- Use fork_turns none when possible; full-history forks may inherit the parent model.
- One file editor by default; parallel edits require disjoint file ownership.
- scout: targeted search only, no edits.
- coder: bounded implementation with acceptance criteria.

## Free-llm helper

For bounded non-sensitive tasks (summaries, extraction, tolerant bulk work, small code drafts), use free-llm via fast/bulk/code routes. It is a single-shot helper, not a provider switch.

- Send only minimal sanitized context.
- Inspect the result; perform real local checks.
- On failure, stop offloading rather than retrying across routes.

## When NOT to delegate or offload

- One tiny step where context handoff outweighs savings.
- Tasks needing architectural decisions, security review, transactions, or hardware control.
- Material containing secrets or confidential data.

## Verification

- Use project verification commands proportional to risk.
- Never report an unrun check as passed.
- Report changed files, actual verification, and remaining gaps.
