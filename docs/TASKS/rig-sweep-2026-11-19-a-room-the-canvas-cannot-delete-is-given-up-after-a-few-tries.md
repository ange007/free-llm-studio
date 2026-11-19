---
id: rig-sweep-2026-11-19-a-room-the-canvas-cannot-delete-is-given-up-after-a-few-tries
project: free-llm-studio
source: review
severity: minor
evidence:
  - "Rig actions log, command: grep -a -c 'room delete 42180d83' prints 300; the first line is 2026-11-12 19:03:28 'room delete 42180d83-7027-4380-89f1-4f87a09ea244 -> HTTP Error 500: Internal Server Error ... ua=\"free-llm/room-superseded-close\"', the last 2026-11-19 11:00:32; the same room also gets a 'tree-removal: ... paused ... stopped first, then removed' line before each attempt (2026-11-19 10:00, 10:59, 11:00)."
  - "devtools-stacks/host-scripts/room-superseded-close:268-272 - end_room calls panel_room('delete', cid); a refusal (any non-empty answer, an HTTP 500 included) raises Kept('the panel refused the delete: ...') and the room is only reported as kept; nothing remembers the failure, so devtools-stacks/rig-core/rigcore/superseded.py:224-269 (stale_candidates) offers the same room again on the next pass."
  - "devtools-stacks/host-scripts/review-server:2968-2990 - the panel logs 'room delete' with the HTTP status or error and does not distinguish a refusal the owner can fix from one that never will succeed."
  - "Hypothesis, not verified here: the 500 is the canvas failing on a corrupt conversation (a KeyError reading its event index, as the room review reports); the canvas log was not read."
acceptance: "tests/test_stale_sweep_gives_up_on_an_undeletable_room.py (new) passes and fails before the change: run_stale with an abandon callable that always raises Kept('the panel refused the delete: HTTP Error 500') offers the room for deletion at most N times (N is a registered setting, default 3), then lists it once as 'cannot be deleted' and stops offering it until its record changes; one notice is sent on giving up; a room whose delete later succeeds, or whose failures were a different reason (working, unsaved tree), is still retried."
generated_by: agent
proposed_on: 2026-11-19
files: devtools-stacks/rig-core/rigcore/superseded.py, devtools-stacks/host-scripts/room-superseded-close, devtools-stacks/rig-core/rigcore/common/settings.py
new_files: tests/test_stale_sweep_gives_up_on_an_undeletable_room.py
estimate_h: 3
assumptions:
  - "Where the failure count is kept -> a small json file next to the sweep's other state (the way unknown-reported.json is kept for dirt), keyed by the short room id; a room that is no longer on the canvas drops out of it."
---

# A room the canvas cannot delete is given up after a few tries

## What it is / what it should become

The hourly stale-room sweep (`room-superseded-close`) has tried to delete room 42180d83 twice an hour since 2026-11-12: 300 attempts, each answered with HTTP 500. The sweep keeps no memory of a refusal, so a room that can never be deleted is retried for ever and fills the log. After a registered number of refusals with the same cause the sweep should list the room once as undeletable, tell the owner once, and stop offering it until something about it changes.

## How to check it is done

`python3 -m pytest tests/test_stale_sweep_gives_up_on_an_undeletable_room.py` passes; the new file fails on the base.

## Boundaries

No attempt to repair the canvas conversation and no deletion by another route. Do not change the other reasons for keeping a room (`Kept` for unsaved work or a room that works). Nothing is restarted.
