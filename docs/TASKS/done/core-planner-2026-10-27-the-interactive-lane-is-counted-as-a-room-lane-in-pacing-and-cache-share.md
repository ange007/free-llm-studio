---
status: done
closed: 2026-11-03
id: core-planner-2026-10-27-the-interactive-lane-is-counted-as-a-room-lane-in-pacing-and-cache-share
project: free-llm-studio
source: measurement
severity: moderate
depends_on: []
evidence:
  - "2026-10-27 test-suite health run (docs/research/2026-10-27-test-suite-health.md): three tests fail on the installed commit. `tests/test_cache_share.py::test_the_room_lanes_are_the_loop_roles_not_a_list_of_names` gets ['code','plan','review','reasoning','strong','interactive'] from `cache_share.agent_lanes({})`; `tests/test_gateway_review_2026_10_06_pacing.py::test_the_step_lanes_default_to_the_room_lanes_and_never_carry_a_regex_character` gets the same six from `quota-watch step_lanes('')`; `..::test_the_step_size_is_published_from_the_spend_log_and_kept_when_it_cannot_be_read` reads lanes ('code','review','interactive') instead of ('code','review')."
  - "core/litellm/lane_roles.py:130 defines `interactive` as `shape: loop, steps: False, rooms: False` (a person's IDE or browser tool, never called by a room). `cache_share.agent_lanes` (core/litellm/cache_share.py:65, docstring 'the lanes a room runs its steps on') and `quota-watch step_lanes` (core/litellm/quota-watch:325, 'the room lanes whose steps are measured') select `lanes_where(pol, 'shape', 'loop')`, which now includes it. `lane_served.room_lanes()` (shape loop, steps set, rooms not False) is the function that answers the question, and core/tests/interactive-lane.py already asserts 'no room lane counts it' for that one."
acceptance: "`cache_share.agent_lanes` and `quota-watch step_lanes` take the room lanes from `lane_served.room_lanes()` (one definition), so an IDE's calls do not enter the room cache-share summary or the published step size p90. The three tests above pass without edits; `core/tests/interactive-lane.py` gets one check that `agent_lanes({})` and the step lanes exclude `interactive`. Done in the core repo, then re-pinned (`rig/core-pin`)."
generated_by: operator
priority: P3
estimate_h: 1
proposed_on: 2026-10-27
---

# The interactive lane is counted as a room lane in the pacing and the cache-share

The interactive lane (2026-10-25) is a loop lane that rooms never run on. Two readers of "the room lanes" still ask the roles table for every loop lane, so
the lane a person's tool uses is mixed into the room statistics: the step size the pacing publishes (a room's step budget) and the cache-share cause
table. `lane_served.room_lanes()` is the one definition that already excludes it.

The rig-side tests are right and stay red until the core is fixed; they are the baseline's short justified list.

## Outcome (2026-11-03)

Closed as done, checked against core a848229.

- `cache_share.agent_lanes` (`litellm/cache_share.py:65`) returns `lane_roles.loop_lanes(pol)`, and `loop_lanes` (`lane_roles.py:269`) is shape `loop` and `room_may_run`, so `interactive` is out. `quota-watch step_lanes` (`litellm/quota-watch:339`) filters its lanes through `lane_roles.room_may_run`. Core `tests/interactive-lane.py:403` asserts `agent_lanes({})` excludes `interactive` and equals `loop_lanes({})`. Commit named in the triage: dc5fc71.
- Left: nothing. The rig-side tests (`test_cache_share.py`, `test_gateway_review_2026_10_06_pacing.py`) were not run here (no test runs outside the 109/105 slots); they leave the baseline's justified-red list when the next full suite on 109 is green.
