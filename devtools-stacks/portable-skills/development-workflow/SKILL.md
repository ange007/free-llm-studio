---
name: development-workflow
description: >
  Practical development workflow with model routing, delegation, and verification.
  Use when starting or resuming a development task across any stack (TS/Vue, PHP, ESP).
triggers: [workflow, develop, task, start, resume, verify, delegation, model, phase]
---

# Development workflow

## 1. Start

- Read the task and estimate complexity.
- Recommend main-chat model: Luna for simple, Sol for non-trivial, Terra for visual, Astra for hardest.
- User switches via client controls; do not claim to switch yourself.

## 2. Simple tasks

- Do directly on the current model. No subagents, no plan files.

## 3. Non-trivial development

- Sol leads: defines contract, architecture, risks.
- coder (Luna/low) implements bounded parts with acceptance criteria.
- scout (Luna/low) searches only, no edits.

## 4. Visual work

- Use Terra for screenshots, UI inspection, GUI flows.

## 5. Free-llm offload

- Use for bounded verifiable subtasks: summaries, extraction, small drafts.
- Verify results locally. Stop on failure.

## 6. Review

- Use caveman-review for concise review.
- Use Astra for risk-sensitive independent review.

## 7. Phase boundaries

- After diagnosis → recommend Luna for clear implementation.
- After two failed fixes → reconsider or escalate.
- Do not switch for one tiny step.

## 8. Verification

- Run project checks proportional to risk.
- Report changed files, actual verification, remaining gaps.
- Never report an unrun check as passed.
