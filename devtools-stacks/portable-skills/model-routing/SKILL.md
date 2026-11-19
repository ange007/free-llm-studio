---
name: model-routing
description: >
  Model selection guide for development tasks: which model for which phase,
  when to delegate, when to offload to free-llm, and how to avoid paying for
  what a cheaper route can do. Use when starting or transitioning between task phases.
triggers: [model, routing, tier, phase, delegate, Luna, Sol, Terra, Astra, switch]
---

# Model routing

## Available models

| Model | Best for | Starting effort |
|---|---|---|
| Luna | Mechanical tasks: types, local edits, simple endpoints, known patterns | low |
| Sol | Non-trivial development: contracts, state, transactions, diagnostics | medium |
| Terra | Screenshots, visual inspection, GUI, multimodal | low/medium |
| Astra | Hardest reasoning, risk-sensitive independent review | low, raise as needed |
| GPT-6 Sol / Terra / Luna | Compatibility or demonstrated advantage | per task |
| GPT-5.6 variants | Legacy comparison only | per measurement |

## Selection rules

1. Assess at task start and at meaningful phase boundaries.
2. Luna/low for clear mechanical subtasks only.
3. Sol/medium for non-trivial development.
4. Terra for visual/GUI work, not for logic.
5. Astra for the hardest decisions, used sparingly.
6. Raise effort for ambiguity or risk; lower only when understood and checked.

## Delegation flow

1. Simple task → do directly on current model.
2. Non-trivial → Sol leads, Luna implements bounded parts.
3. Visual → Terra for inspection.
4. Review → caveman-review or Astra for risk-sensitive.

## Free-llm offload

Use for bounded, verifiable subtasks. Not a provider switch. Verify results locally.

## Main chat switching

- Recommend a specific model/effort with a reason.
- User switches through client controls.
- Do not claim to switch the current turn yourself.
- Do not repeatedly recommend the same unchanged switch.

## Avoid

- Switching for one tiny step when handoff costs exceed savings.
- Delegating routine work that is faster done directly.
- Using Astra or Terra when Luna or Sol suffices.
