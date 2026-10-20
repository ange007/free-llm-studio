---
id: rig-merge-2026-10-14-a-parent-merged-whole-leaves-its-stages-open
project: free-llm
source: operator-audit
severity: major
depends_on: []
evidence:
  - "libs/@foundation, 2026-10-14: room 65c6e7df merged the WHOLE task foundation-test-13 (commit 177d72f, then 52c6a37 'file: foundation-test-13-app-kernel-startup-crash merged, task moved to done/'). Its stage file foundation-test-13-...-s1-fix-app-kernel-vitest.md stayed open in docs/TASKS/."
  - "The dispatcher then opened room f7144cd6 on that orphan stage (27 actions). The room reported done, left the file untouched and got an audit_hold, so it shows on the owner's 'needs you' list as 'not working'. The operator closed the stage by hand (3b518f1)."
acceptance: "(1) When a task file moves to done/, every open task whose `parent:` names it moves to done/ too, in the same commit, with a one-line note saying the parent merged whole. The same applies when a stage-0 carry closes a parent. Use one function, called from the task-close path (close_task_on_verdict and the carried-close thread). (2) The dispatcher refuses a stage whose parent is in done/ (file hold), so a missed close never gets a room. (3) Tests for both."
generated_by: operator-audit
---

A parent task that is merged as a whole makes its stages pointless. Right now they stay open and the rig runs rooms on
them.
