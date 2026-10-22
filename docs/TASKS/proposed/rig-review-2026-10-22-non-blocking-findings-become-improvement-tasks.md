---
id: rig-review-2026-10-22-non-blocking-findings-become-improvement-tasks
project: free-llm
source: owner-request
severity: major
priority: P1
estimate_h: 6
depends_on: []
evidence:
  - "Owner, 2026-10-22: «а ти знаєш як працює codeRabbit і подібні рецензенти? Можливо й тут треба подібні перевірки? Типу як мінімум у вигляді додаткових задач на \"виправлення\"/\"покращення\" якщо це не критично?»"
  - "Today the reviewer may report only blocker/major (`rigcore/review/brief.py:25`); `review/anchors.py` drops minor/nit/style/readability findings and caps the rest (`dropped_minor`, `dropped_style`, `dropped_over_cap`) - useful observations are thrown away."
  - "CodeRabbit-like reviewers: a per-file/hunk pass with context, static analysis (linters, type checks) fed to the model, severities with only critical blocking, committable suggestions, learnings from dismissed findings."
acceptance: "(1) The reviewer returns two lists: blocking findings (blocker/major, as today, gate the merge) and improvements (minor, refactor, missing tests, style), which never block. (2) Improvements are collected per task into ONE follow-up task file in the project's docs/TASKS/proposed/ ('Покращення після <task>'), deduplicated against existing proposed tasks and earlier dismissals, linked to the parent task, with the file:line and a suggested change each. (3) The review packet carries the project's own lint/type-check output on the changed files (the commands the project already has; none invented). (4) An optional cheap per-file single-shot pass on a review-capable lane finds improvements, so the agentic reviewer spends its steps on blocking questions. (5) Improvement tasks are not dispatched automatically by default (a project setting may allow it when the queue is empty). (6) Tests; a 14-day read of how many dropped findings would have become improvement tasks."
generated_by: operator
proposed_on: 2026-10-22
---

# Non-blocking review findings become improvement tasks

The reviewer's minor findings are dropped today. Keep them: blocking findings gate the merge as now, the rest become one
improvement task per reviewed task, for the owner to promote.
