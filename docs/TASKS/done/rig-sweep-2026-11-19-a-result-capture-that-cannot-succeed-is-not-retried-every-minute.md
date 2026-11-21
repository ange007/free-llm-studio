---
id: rig-sweep-2026-11-19-a-result-capture-that-cannot-succeed-is-not-retried-every-minute
project: free-llm-studio
source: review
severity: minor
evidence:
  - "Rig actions log, command: grep -a 'result capture failed': first line 2026-11-15 20:17:55 for room 0c5b534f ('fatal: not a git repository (or any parent up to the mount point) ...'), later 'no result tree available'; three rooms (0c5b534f 3230 lines, 8bee0491 3026, 93743cbf 2968) produced about 9,200 lines, per day 3975 on 2026-11-17 and 1101 on 2026-11-18, none on 2026-11-19 (last line 2026-11-18 06:28:12). The rooms were never given up on by the code: the lines stopped for a reason this task did not establish."
  - "devtools-stacks/rig-core/rigcore/panel/agentwork.py:168-173 - _sweep_agentwork tries snapshot(cid) for every tracked room whose status is finished, stopped or error on every pass and, on any exception, writes 'room result capture failed' and tries again next pass; there is no count and no stored failure."
  - "devtools-stacks/rig-core/rigcore/panel/agentwork.py:71-83 - snapshot raises when the room has no readable tree and no saved result is present, which cannot change by retrying."
acceptance: "tests/test_result_capture_gives_up_after_n_failures.py (new) passes and fails before the change: _sweep_agentwork with a snapshot that always raises 'no result tree available' for one room calls snapshot at most N times (N is a registered setting, default 5) over repeated passes, writes the note 'room result capture failed' for each of those and then one note 'room result capture given up' naming the room, and never calls snapshot for that room again until its status or updated time changes; a snapshot that succeeds on a later try clears the count."
status: done
resolved_on: 2026-11-21
outcome: "the agent-work sweep gives up on a room whose result capture failed rooms.result_capture_tries (5) times, with one note, until its status or updated time changes"
generated_by: agent
proposed_on: 2026-11-19
files: devtools-stacks/rig-core/rigcore/panel/agentwork.py, devtools-stacks/rig-core/rigcore/common/settings.py
new_files: tests/test_result_capture_gives_up_after_n_failures.py
estimate_h: 2
assumptions:
  - "The counts live in the agent-work store next to rooms.json (the module already keeps that store) -> keyed by room id with the row's updated value, so a room that changes is tried again."
  - "The failure may have stopped by itself on 2026-11-18 (no line today) -> the change is still needed: nothing in the code prevents the same loop for the next room that has no tree."
---

# A result capture that cannot succeed is not retried every minute

## What it is / what it should become

The agent-work sweep captures the result of every finished room before its project is cleaned up. For three rooms the capture failed on every pass for about three days (roughly 9,200 log lines) because there was no result tree to read. The sweep keeps no count of failures, so a room with nothing to capture is retried each minute for as long as it is tracked. After a registered number of failures the sweep should note once that it gave up, and retry only when the room's status or updated time changes.

## How to check it is done

`python3 -m pytest tests/test_result_capture_gives_up_after_n_failures.py` passes; the new file fails on the base.

## Boundaries

No change to what a capture saves, to the retention of saved results or to the cleanup that waits on the capture. A room that is given up on must not block the project's cleanup forever: state in the notes how the cleanup treats such a room, and keep today's behaviour if unsure.

## Done

- `rigcore/panel/agentwork.py`: `_capture_tracked` counts the failed captures of a tracked, ended room in `capture-failures.json` (agent-work store, next to `rooms.json`; keyed by room id with the row status and updated time). After `rooms.result_capture_tries` failures it writes `room result capture given up` once and does not call `snapshot` for that room again until its status or updated time changes. A success, or a room that is no longer tracked, drops the entry.
- The limit is `budgets.RESULT_CAPTURE_TRIES` (5, in `TABLE`), registered as the setting `rooms.result_capture_tries` (1..100, operator) in `common/settings.py`.
- Cleanup is unchanged: `work.sweep_projects` still asks for its own forced capture, so a given-up room blocks its project cleanup exactly as before (a failed capture there still keeps the project, as today: that path is not given up).
- Tests (CT 109, `rig/slot-test sweep-giveup`): the new file fails on the base (5 failed, 2 passed) and passes after (7 passed); see the commit for the other files run. 2026-11-21.
