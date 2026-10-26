---
id: rig-canvas-2026-09-22-a-room-cannot-see-how-much-budget-it-has-left
project: free-llm-studio
source: owner-report
severity: major
depends_on: []
evidence:
  - "Room 902c23b8 ran to `max_iterations: 300` and died on `MaxIterationsReached`. Measured from its
    609 events: 263 terminal calls (98 `sed -n` reads, 84 `grep`, 29 `ls`, 23 `cat`), 13 `file_editor`
    calls, and **4 writes, none of them to source** - `docs/TASKS/PLAN-pie-js-15.md` at step 63,
    `/tmp/x` at 133 and 135, and `PLAN-pie-js-15.md` again at 263."
  - "Nothing tells a room where it stands. `hooks.json` registers exactly one `pre_tool_use` hook
    (`hooks-dispatch.py`); a grep for `iteration`, `max_iter`, `step_count` or `steps_left` across
    `devtools-stacks/canvas-workspace/*.py` returns nothing. The `max_iterations: 3` in `hooks.json` is
    the hook's own retry count, unrelated."
  - "So the room learned its budget existed by hitting it. It had no way to know it was at step 200 of
    300 while it was deciding whether to read one more file."
  - "The brief's stall rule is prose, and prose it cannot check itself against. The first version was
    also defeatable by exactly what this room did: it said \"30 steps without an edit\", and writing a
    plan file is an edit, so the counter would have reset at step 63 and again at 263. Corrected in
    `review-server` md5 `11fa27fc` to count only changes to source/test/config, at a third of the
    budget - but it is still something the room has to track in its own head."
acceptance: "a room can state, at any point, how many of its iterations it has used and how many
  remain, without being told by a person - shown by a live room asked the question mid-run; and a room
  approaching its limit changes what it does, shown by a dispatched task whose room lands a source
  change rather than dying at the cap."
generated_by: owner-report
proposed_on: 2026-09-22
priority: P1
estimate_h: 4
triage: "2026-10-19: mechanism on installed (d7151ee7 (archive: «rig: tell a working room where it stands against its step limit and…»), 4abaedb0 (archive: «rig: room budget message - person text in the catalogue, unique…»); feat/room-sees-budget): nudges.nudge_budget tells a working room its step and call share at BUDGET_RUNGS (50, 75, 90 percent); live on CT 109 three conversations carry budget_told 1 to 3 (limit 300). Awaiting live proof: the acceptance asks for a live room answering the question mid-run and a dispatched task whose room lands a source change after the nudge instead of dying at the cap; neither has been read"
---

# A room cannot see how much budget it has left

The owner asked two questions about the stall rule added today: is the threshold justified, and **does
the model even know about it** - so that it can reach for a script or a search when there is more to
look at than it can afford to read one file at a time.

The first is answered and the rule is fixed. The second is the real gap, and it is not about wording.

## A budget you cannot see is not a budget

The rule lives in the dispatch brief as a sentence. The room reads it once, at step 1, and then has to
keep its own count for the next three hundred steps while doing something else. Models are poor at
that, and nothing in the loop corrects them: no observation carries a step number, no hook injects one,
the system prompt does not mention the cap.

Room 902c23b8 is what that produces. It did not thrash - 84 greps, well aimed, several patterns at a
time, often paired with a ranged read in one command. It searched competently, planned carefully, wrote
its plan down twice, and never started. A room that could see "step 200 of 300, nothing changed yet"
had an obvious move available; a room that cannot see it has no reason to hurry.

## What would fix it

The cheapest version is a `pre_tool_use` hook - the mechanism is already there and already used by
`big-read-guard.py` and `dedupe-reads.py`. It can count the calls it sees, and when the room crosses a
line, say so in its response: *"step 150 of 300; nothing under src/ has changed yet."* That is the same
shape as the guards this rig already runs, and it needs no platform change.

Two things to decide while building it, neither obvious:

* **How often to say it.** Every step is noise that costs context on every call. Once at a third, once
  at two thirds, and once near the end is probably right, and it should say it again only if the
  situation changed.
* **Whether it may refuse.** The existing guards do refuse - `big-read-guard` blocks an over-large read.
  A hook that blocks reading once the budget is mostly gone would force the issue, but it can also strand
  a room that genuinely needs one more file. Start by telling, not blocking, and measure whether telling
  is enough before taking the stronger step.

## The related half the owner named

"...so it can use tools and scripts when there are more files than that to search." Worth checking
rather than assuming: this room already did. It used `grep` 84 times, combined several patterns per
call, and paired search with a ranged read in a single command, which is the efficient shape. `rg`
(ripgrep 14.1.1) is installed in the sandbox and the brief never mentions it, but `grep` was not the
bottleneck here - so adding "use rg" to the brief is worth doing and should not be mistaken for the fix.

The bottleneck was that nothing converted good searching into a change to the code. See also
`rig-tools-2026-09-22-nothing-can-answer-where-is-this-class`, which removes some of the searching
entirely, and `room-delegation-01`, which moves it off the room's own budget.

## Audit 2026-10-26 (PARTLY)

Mechanism on installed and live (nudges.nudge_budget at 50/75/90 percent, d7151ee7, 4abaedb0). Remains only the live proof the acceptance names: a room answering the budget question mid-run and a dispatched task landing a source change after the nudge instead of dying at the cap. Nothing in this audit contradicts the 2026-10-19 read.
