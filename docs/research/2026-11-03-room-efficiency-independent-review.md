# Room cost per merged task: independent review (Opus, 2026-11-03; window 2026-10-27..11-03)

Operator verification: the action-budget constants (common/budgets.py:37-43: p90 + 10 % of merged rooms, floor 100, no-progress cut at
60 % with a 33 % window) match. Correction: `handover.clean_round` does NOT always move a fix round to a fresh room - only on a lane switch
or when the history passed `config.CLEAN_ROUND_EVENTS` (`clean_round_reason`, handover.py:1305).

## Short answer

One merged task costs ~320 calls, 9.7 M input and ~3.0 M uncached tokens (35,920 calls, 1,088 M input over 7 days, 112 merges). The merging
room is only 25 % of task-room calls (median 52 calls); the rest goes to attempts that never merge. Root causes are upstream (unmeasurable
tasks, two definitions of "done", routing to links that do not merge, cold restarts); stopping rooms earlier inside the room gains little.

## 1. Measurements

Task-room calls (339 rooms, 31,059 calls): merging room 24.7 %; other rooms of merged tasks 16.8 %; unmerged tasks still in flight 18.1 %;
ladder-parked 11.6 %; split with no stage merged 9.5 %; split with some stages merged 7.5 %; parked as broken task/check
(check_green_on_base, check_unmeasurable, red_gate_same, empty, unread, split_person) 10.9 % (~3.4 k calls).

How unmerged rooms ended: 41 cut by the action budget (220-260 actions, no green run) = 9,138 calls (29 % of task-room calls; none of the
14 still visible merged later); ~40 ended "done" while the gate was red (~4.1 k calls); ~14 "done" with a "changes" review (~1.5 k).

Inside rooms (199 task rooms): calls median/p90 all 59/198, merged 52/154, unmerged 75/216, ladder 196/274; first edit at action 18 merged
(p90 63), 102 ladder; actions read/search/test/edit 36/18/19/11 %; repeat file-level reads 54 % (range-level: 11.8 % still in context,
28.8 % dropped by a condensation); test runs per room 13; condensations 3.6 (ladder 11.8); model switches 18.6 per 100 calls; steps after
green median 3 (not a cost); review rounds 1.66 per merged room, 41 % needed 2+; heirs spend 55 % of calls before the first edit (first rooms 28 %).

Input per call ~32.2 k tokens: fixed prefix ~12 k (37 %: system prompt 10-16 k chars, 19 tool schemas 27 k chars, dynamic context 16-19.5 k
chars, brief 4.4 k chars); history ~20 k (observations 80 %). Reasoning is not re-sent.

Prompt cache (room keys): same model as the previous call 74 % cached; after a model switch 40.3 % (10.9 switches per 100 calls, 59 % of them
onto a fallback link); two links report no cache at all (0-1.5 %, 4,108 calls, 101 M uncached) and merged 20-27 % of their rooms at
470-559 calls per merged room vs 30-39 % at 173-249 on the main links.

## 2. Rule map

- End a room for spending too much - 7 owners: config.TASK_ITERATIONS 300 per /run (reset on resume, RESUME_ITERATION_LIMIT 3);
  handover.end_over_action_budget (+ its no-progress variant); handover.calls_ceiling_reached / second_ceiling_reached (6x median chain,
  floor 200, SECOND_CEILING_CALLS 600); nudges.nudge_budget rungs 0.5/0.75/0.9; GOAL_REDRIVES 6, NUDGE_LIMIT 3.
- Which model serves the next call - core room_sticky/room_start + gateway fallbacks; stall.stuck_recover; nofinish.next_link; refusal
  switch; ladder lanes per attempt.
- After a failed attempt - ladder.next_step, attempts.decide_attempts, parked.should_park caps, handover._end_burned -> split,
  handover.clean_round, roomplan, split.estimate, scout.work_size.
- Is the work green/done - 6 places (room's tools + submit_task_outcome_v2, bridge test_history, check_history, actionbudget.green_run_in,
  outcome.gate_green, merge/policy.merge_gate, review).
- Is the task measurable - onbase.dispatch_verdict (dispatcher eligibility, panel dispatching).
- Context size - condenser (45 k + FULL_PREFIX_EXTRA_TOKENS, keep_first 6), obs_trim.MAX_CHARS 4000, obs-cap-guard, big-read-guard,
  dedupe-reads, nudges.rereading, skill-on-tool, worker-tool-profiles.json, need_tools_v1, panel/brief.worker_brief.

## 3. Root causes (ranked by cost)

1. Attempts fail for reasons set before or outside the room and run to the tail of what successes need (budget cuts 9.1 k, ladder 3.6 k);
   in-room stop signals separate failing from merging rooms only weakly (simulated stricter stops save 10-20 % and cut 3-10 merged rooms).
2. Tasks with a broken check/definition are found by burning rooms (~3.4 k calls; e.g. pie-js-object-panel-coalesce-s2: 7 rooms, 804 calls,
   then check_green_on_base); dispatch_verdict exists but these got rooms first (cause not traced).
3. Several definitions of "done": ~40 rooms (~4.1 k calls) finished done while the gate was red, invisible to the room.
4. The start route decides merge odds and cache: the no-cache links hold 36 % of uncached tokens on ~14 % of calls and need 2-3x calls per
   merge; switches add ~32 M uncached tokens a week.
5. Every new attempt starts cold: 40 % of merged tasks' calls are outside the merging room; heirs spend 55 % before the first edit.
6. The fixed prefix is 37 % of every call; ~13 k chars of tool schemas a library room cannot or barely uses (~2.7 k tokens/call, ~18 M uncached/week).
7. Re-reads after condensation ~10 % of actions; the lever is smaller observations, not more context.

## 4. Target design

One meter for "does this attempt go on" (actionbudget: first edit by merged p90 = 63 actions, longest stretch without progress by merged
p95 = 68) replacing the budget nudges and the call ceiling as room-enders (300 steps / 600 calls stay as hard backstops); one door before any
room (tasks and splitter stages through the same readiness/measurability check); one gate tool exposed to rooms, `finish` accepted only when
it is green on the head; rooms start where merges are cheapest (core room_start weights by measured successful calls per merge - catches
no-cache and low-merge links without naming any); continuity (a fix round/resume continues the same conversation while it fits; a fresh room
gets the edited files/ranges, red line and WHERE block via handover_note); the prompt prefix from usage data (a tool unused by a profile for
14 days leaves it; need_tools_v1 serves the exception).

## 5. Steps

| # | change | metric | rollback |
|---|---|---|---|
| 1 | splitter stages and re-dispatches go through onbase.dispatch_verdict; first trace why the 12 parked tasks got rooms | calls on tasks later parked for check/empty/unread 3.4 k/week -> < 0.5 k | revert the call site |
| 2 | one gate tool for rooms; finish refused until green | done-but-gate-red 40 rooms / 4.1 k calls -> < 10 rooms | setting off |
| 3 | core room_start weights by measured calls per merge | calls per merged room by link; uncached per call; switches 10.9 -> < 5 per 100 | room_start off |
| 4 | fix rounds continue in the same room while the context fits (clean_round off by default) | heir calls before first edit 55 % -> <= 30 %; calls outside the merging room 40 % -> < 25 % | setting |
| 5 | merge the stop rules into the one meter; delete the budget rungs and the call ceiling as a room-ender | unmerged calls -10-20 %; merged rooms cut <= 2/week | ACTION_BUDGET_* settings |
| 6 | trim tools per profile (simulate uncached tokens first) | first call 12 k -> ~9 k tokens; uncached -6 % | revert worker-tool-profiles.json |

Rough total (overlapping): ~30-35 % fewer task-room calls, 25-30 % fewer uncached tokens; steps 1-3 carry most of it.

## Unsure

Green/phase detection is by regex over events; deleted rooms are missing; the stop simulation does not count the next attempt; for free
links uncached tokens cost capacity and latency, not money (step 3 rests on merge outcome, not cache); why dispatch_verdict missed the parked
tasks is not traced; rooms-per-merged-task definitions differ (1.6 vs 1.14); spend covers 8 days vs merges since 10-27.
