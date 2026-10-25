---
id: rig-bridge-2026-10-21-a-cut-stage-is-briefed-with-findings-against-its-old-scope
project: free-llm
source: operator
severity: minor
status: done
resolved_on: 2026-10-25
outcome: "carried_findings reads only the rooms made since the brief last changed (brief_since, the editsig owner edit); the room brief, the planner failure text and the splitter account pass it; test with a cut stage"
priority: P2
estimate_h: 2
depends_on: []
evidence:
  - "2026-10-21 20:05 UTC: pie-js-30-s3 was cut by an operator commit (pie-js 94f17c0) to the `sharedProps` helper alone; the panel and the commit became s4 and s5, and s3's steps say 'Do not edit tool-panel.ts or object-panel.ts'."
  - "The room opened on it at 20:08 (7d6fae9d) was briefed with an earlier finding (actions.log 'room brief carries earlier findings 7d6fae9d -> 1 from 433bdfc1'). That finding reads: 'The several-object panel fails to show the tool's own fields above the Layer group ... (requirements 2 and 3)' - the scope that is now s4/s5, the opposite of the new brief."
acceptance: "(1) Findings carried into a new room's brief are dropped when the task file's brief changed since the room that made them (the brief hash, `editsig`), or are shown as 'from the previous version of this task' with that version's acceptance named. (2) A test with a cut stage: no finding of the old version reaches the new brief as an instruction."
generated_by: operator
proposed_on: 2026-10-21
---

# A cut stage is briefed with findings against its old scope

When the operator narrows a stage, the next room still gets the review findings of the rooms that worked the old, wider brief. They
ask for the very work the new brief moves to later stages, so the room is told two opposite things.
