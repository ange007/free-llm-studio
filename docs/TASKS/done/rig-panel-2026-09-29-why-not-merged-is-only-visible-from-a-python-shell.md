---
id: rig-panel-2026-09-29-why-not-merged-is-only-visible-from-a-python-shell
project: free-llm
source: measurement
severity: major
evidence:
  - "2026-09-29: to learn why kontrl-tariff-34 (merge_ok, review ok) was not auto-merged, the operator loaded bridge.py inside the oh-telegram container and called automerge_conditions(). The answer was 'validate: 0 ok, 10 FAIL' (a false positive, since fixed) and 'diff too large: 15 files, 772 lines (limit 20/400)'. None of this was on the panel."
  - "The card shows hygiene, validate, lint and autofix lines (4332c83 (archive: «feat: the gate checks changed files before review, and lints them…»)), but not the auto-merge checklist or its countdown."
acceptance: "every live task's card and task page show the auto-merge checklist from automerge_conditions() (each condition pass/fail with its detail), whether auto-merge is on for the project, and, when scheduled, the countdown with its stop button; the data comes from the bridge's own evaluation written to the goal record on each tick (no new evaluation path); proven by a tier-3 render test and by the live card of a blocked task naming the failing condition."
generated_by: measurement
proposed_on: 2026-09-29
---

# Why not merged is only visible from a python shell

Part of docs/research/2026-09-29-panel-information-architecture.md.

Do not add a second evaluator in review-server. The bridge writes its last evaluation, and the panel reads it.


## Closed 2026-10-13 (triage): done

Evidence: taskpage.merge_line_of/checklist; merge_why shown in rooms rows
