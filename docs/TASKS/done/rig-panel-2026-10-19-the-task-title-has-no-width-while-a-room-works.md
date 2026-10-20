---
id: rig-panel-2026-10-19-the-task-title-has-no-width-while-a-room-works
project: free-llm
source: tier3
severity: minor
priority: P2
estimate_h: 0.3
depends_on: []
evidence:
  - "2026-10-19, tier 3 on CT 109 (test_the_clear_mark_button_is_on_the_task_page_while_a_room_runs_but_waits_for_the_room): playwright 'locator resolved to hidden <h1>demo-held</h1>' for 24 tries; the h1 measured x=31 width=0 height=324 on a 1440 px desk, the hero box 677 px tall."
acceptance: "On /task for a task a room works, the title has the width of its column."
generated_by: operator
proposed_on: 2026-10-19
---

# The title of a task page collapses to 0 px wide while a room works the task

`.hero` is a grid `minmax(0,1fr) auto`. While a room works the task the actions column carries the note `off_working` (`.woff{flex-basis:100%}`), whose
max-content is one long line: the `auto` column took the row and the title column got 0 px (324 px tall, one letter a line). Seen only when a room works
the task, which is when an owner opens the page to see what is going on.

## Outcome (2026-10-19, branch feat/slot-test-tier3)

`pages/task.html`: `.hero .acts{max-width:26em}`. The note wraps in its column and the title keeps the rest. Proven by the tier 3 case above.
