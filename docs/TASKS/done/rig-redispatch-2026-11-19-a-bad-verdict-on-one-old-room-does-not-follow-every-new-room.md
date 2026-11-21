---
id: rig-redispatch-2026-11-19-a-bad-verdict-on-one-old-room-does-not-follow-every-new-room
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "Implemented by the deploy commit 565489a1 (2026-11-19), whose message did not name the task: panel/worktrees.newest_task_attempt decides the base; an approved quote-only done is measured (outcome.attempt_ended_badly measure) instead of judged bad; tests/test_done_is_proven_by_the_rigs_own_run.py. Closed by the 2026-11-21 triage."
source: review
severity: major
evidence:
  - "Rig actions log, command: grep -a 'room base choice' on the rooms of task pie-js-53 stage s2 (acceptance menu spec): rooms f0502fa7 (2026-11-18 13:49), a0047d7d (17:13), c367d50b (20:17) and f38f0835 (2026-11-19 09:44) were each cut from the base for the same stated reason naming the SAME room 2953e9b4: 'done over a bad run (the acceptance quote is in no output of the room's own calls ...)'. The stage had 5 dispatches in 24 h (grep -a for the stage's dispatch lines with 'ok': True in the actions log)."
  - "devtools-stacks/rig-core/rigcore/panel/worktrees.py:532 - redispatch_base judges ONE source room, the one existing_task_branch returns; devtools-stacks/rig-core/rigcore/panel/worktrees.py:360 picks it with pick_recommended_attempt (mergeable, then reviewed, then newest), so a reviewed room outranks every later attempt and its verdict is read again for each new room."
  - "devtools-stacks/rig-core/rigcore/outcome.py:233 - done_claim_problem returns the acceptance-quote problem unless gate_green(row, head) holds, i.e. unless the bridge itself has a green run of exactly this head; devtools-stacks/rig-core/rigcore/outcome.py:200-207 (measured_run_text) adds the bridge's own run lines to the haystack only when such a run exists. A done with a good review but no bridge run of its head is therefore 'ended badly' on the quote alone."
  - "devtools-stacks/rig-core/rigcore/review/claim.py:119-125 - the haystack is fetch_events(..., limit=400) observations plus measured_run_text; devtools-stacks/rig-core/rigcore/outcome.py:210-225 (quote_problem) is a literal substring test. Whether the quote was lost to truncated observations (the obs-cap on large outputs) is a hypothesis, not measured here."
acceptance: "tests/test_redispatch_judges_the_latest_attempt.py (new) passes and fails before the change: (1) with two open records of one task, an older reviewed room whose done has only a quote problem and a newer room with a green gate for its head, redispatch_base does not return a base cut 'because of' the older room; when the newest record is itself bad, the returned line names the newest room; (2) outcome.attempt_ended_badly returns '' for a done whose only problem is the acceptance quote when the review verdict is ok for the same head and no run of the head is red, and still returns a reason when the review is not ok, the review is of another head, or a run is red or unmeasured with a quote that promises a pass."
generated_by: agent
proposed_on: 2026-11-19
files: devtools-stacks/rig-core/rigcore/panel/worktrees.py, devtools-stacks/rig-core/rigcore/outcome.py
new_files: tests/test_redispatch_judges_the_latest_attempt.py
estimate_h: 5
assumptions:
  - "The review fields the rule needs (verdict ok and the head it reviewed) are on the goal record the function already gets -> if the head is not recorded, accept the quote-only case only when review_verdict is ok and the branch tip equals the head of the last review round, and say which field was used in the notes."
  - "Changing how many rooms a task may open per day (ATTEMPTS_PER_DAY = 4, devtools-stacks/rig-core/rigcore/common/budgets.py:14, counted at devtools-stacks/rig-core/rigcore/common/parked.py:978) is NOT part of this task -> it is a hypothesis that the 4-room cap produced the 13 h wait seen on kontrl-e2e-61 stage s3 (14 dispatches in the actions log); measure it before touching it."
---

# A bad verdict on one old room does not follow every new room

## What it is / what it should become

pie-js-53 stage s2 (one test file) took 11 rooms over about 25 hours. According to the room review, room 2953e9b4 said done and its review was ok in one round, yet the rig classed it as ended badly because the acceptance quote was in no output of the room's own calls (not re-read by this task). Every later room was then cut from the base citing that same verdict, because the rig judges only the one room `existing_task_branch` returns, and that room is the reviewed one, not the latest.

Two changes. First, the verdict that decides where a new room starts is the newest attempt's, not the recommended old one's. Second, a done that a reviewer approved on the same head and that has no red run is not "ended badly" only because a literal quote was not found in the captured tool output; the quote rule keeps its job for done claims that nothing backs (the 'would pass' case of room 528d0de5).

## How to check it is done

`python3 -m pytest tests/test_redispatch_judges_the_latest_attempt.py tests/test_redispatch_base.py` passes; the new file fails on the base. The fixtures follow `tests/test_redispatch_base.py` (a real scratch repository and the real `rigcore.outcome`).

## Boundaries

No change to the per-day room cap, to the review prompts or to how rooms write the quote. No change to the rule for a red or unmeasured run: that still makes an attempt "ended badly". Nothing is restarted.
