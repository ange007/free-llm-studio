---
id: rig-model-2026-11-05-model-outcomes-counts-rooms-by-their-start-deleted-ones-too
project: free-llm-studio
status: done
resolved_on: 2026-11-21
outcome: "model-outcomes writes since.lane_starts (and all_time.lane_starts): per lane and route, rooms and merged_rooms, each settled room counted for the route of its FIRST answered call on the lane (usage_entry_from_spend first_routes, calls in time order), deleted rooms (<cid>.goal.json.gone, gone_records) included, with the won rule of lane_routes (merged and not rotated off the lane) and the same settling rule; a gone room gets no infra check. lane_routes and the other tables keep their meaning. The rig_room_start.home_model stamp is not read (the spend log first call is the start). Note: the policy room_start mode is equal since 2026-11-20 (Thompson removed), so today only outcome_rank reads lane_starts. Tests: 2 new in tests/test_model_outcomes_lane_routes.py (red on the base); every model-outcomes test 160 passed on CT 109."
source: measurement
severity: major
priority: P2
estimate_h: 3
depends_on: []
evidence:
  - "2026-11-05, 14 days (10-22..11-04), 607 settled (room, lane) starts joined from the spend log (`spend_window`) and the goal records on CT 109: `model-outcomes` reads only `*.goal.json` (`rigcore.records.iter_goals`), so a deleted room (`<cid>.goal.json.gone`, 895 of 1,251 records) is never counted. Deleted rooms were 126 of 284 code rooms (12 merged) and 83 of 175 strong rooms (2 merged): the store says code merged 96/158 = 61 %, its rooms merged 108/284 = 38 %."
  - "`since.lane_routes` credits a room to the route that served most of the lane's calls, so a room that fell back is credited to the link it fell to. With both effects, code's nemotron-3.5-super-vl reads 20/22 = 91 % merged in the store where the rooms that STARTED on it merged 20/48 = 42 %; gemini-3.5-flash-lite 10/13 = 77 % vs 8/25 = 32 %."
  - "Core S6 (branch feat/s6-outcome-weights, 892d018) reads `since.lane_starts[lane][route] = {rooms, merged_rooms}` when the store carries the lane, else `lane_routes`. Replayed out of sample, Thompson on the store as written today: code -1.8, strong -3.0, bulk -4.3 merges per 100 rooms against the starts of the fortnight (90 % bands all span 0); on rooms by start with deleted rooms: strong +3.6 [-5.6, +8.4] against today and +7.9 [+0.9, +12.8] against `equal`. Replay scripts: the S6 report (core docs/policy.md, 'Why it is shadow')."
acceptance: "`/var/lib/review-server/model-outcomes.json` carries `since.lane_starts`: per lane and route (the served route of the room's FIRST call on that lane, `room-failures.spend_row` `served`, or the stamp's `rig_room_start.home_model` when present), `rooms` and `merged_rooms` over every settled room of the window, deleted rooms (`.goal.json.gone`) included, with the same `won` rule as `lane_routes` (merged and not rotated off the lane, `lanes_left`) and the same settling and infra exclusions. `lane_routes` keeps its meaning. A test in tests/test_model_outcomes_lane_routes.py builds both from fixture records including one `.gone` room that started on one route and was served mostly by another. After install, the planner's `room start (thompson, ...)` line shows posteriors whose means match the start shares above within the window's change."
generated_by: core S6 agent (feat/s6-outcome-weights)
proposed_on: 2026-11-05
---

# model-outcomes counts a lane's rooms by the route they started on, deleted rooms too

S6 (core `room_start` mode `thompson`) starts each new room on the fit link whose draw from its merge posterior is highest. It ships in shadow
because the evidence it can read today does not support it: the outcomes store drops deleted rooms (nearly all unmerged) and credits each room to
the link that served most of it, so the links whose rooms were deleted most and fell back most look best. Replayed on that evidence, Thompson
moved rooms toward them and lost merges.

The fix is in `devtools-stacks/host-scripts/model-outcomes` (rig, CT 109): read `.goal.json.gone` records beside `*.goal.json` for the lane
counts, and write a second table, `since.lane_starts`, keyed by the route of each room's first call on the lane. The core already reads it
(`modelplan.outcome_rank.outcome_counts`) and falls back to `lane_routes` while it is absent. `outcome_rank`'s own clearly-better/worse
classes read `lane_routes` and are biased the same way; whether they move to `lane_starts` is a separate decision.

Once this is live and two weeks of rooms have run on a fit set of two or more links (today every stamped code/strong start has `fit: 0`: see the
S6 report), run the replay again and an A/B (`room_start: {ab: [equal, thompson], thompson: apply}`) before `thompson: apply` becomes the default.
