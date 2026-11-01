# Where the calls and tokens per merged task go (7 days to 2026-10-31 23:57 UTC)

Read-only measurement. No code, config or live state was changed. Nothing ran locally; every query ran on LXC 104 (Postgres `litellm`, table `LiteLLM_SpendLogs`) or LXC 109 (panel API, canvas events, bridge records). Temp files on the hosts were deleted.

## 1. Headline

| | 7 days | per merge (84 merges) |
|---|---|---|
| model calls (success + failure rows) | 37,973 | **452** |
| input tokens | 1,070.7 M | **12.7 M** |
| output tokens | 30.9 M | 0.37 M |
| cached input | 659 M (61.6 %) | |
| uncached input | 411 M | **4.9 M** |

The daily summary's 503 calls and 15.2 M tokens per merge agree in magnitude. Day by day the ratio is noisy, because merges lag the work: on 2026-10-31 there were 19 merges (`merges.jsonl`, UTC) against 1,971 calls, and on 10-28 there were 21 merges against 9,091 calls.

The merging room itself is **16 % of all calls (5,978 of 37,973; 71 calls per merge, median room 43.5 calls)**. The rest is rooms that never merged, earlier rooms of tasks that did merge, reviewers, and one-shot helpers.

## 2. How the data was joined

- A spend row carries `session_id` = the canvas conversation id (checked on 1,449 rows: the id is the room cid).
- Rooms call under two keys:
  - `room-<cid8>-<task>` (30,042 calls);
  - the shared key `oh-telegram-<n>` (6,046 calls). Its metadata purpose says "telegram bridge transcription", which is misleading. It carries the same rooms' `strong`, `reasoning`, `condense` and `lead` lane calls, plus the 1,311 single-call `lead` one-shots.
- So the panel's per-room `calls` (key alias only) and the real per-room total differ. Over 138 rooms the panel says 11,393 calls and the spend log says 11,738.
- Per-cid outcome comes from `merges.jsonl` (84 merges in the window; 48 `panel`, 36 `auto`), the goal records (`run-snapshots/<cid>.goal.json[.gone]`), `/api/dash/rooms` and `/api/now`. Of 1,919 room-ish sessions, only 196 conversations are still in the canvas. For deleted rooms the termination reason is only what the goal record kept.
- Reviewer rooms: 156 rooms (34 linked through `review_cid`/`review_of`, plus 122 deleted ones recognised by `review`-lane calls >= 80 %).
- The spend log keeps no message bodies (`messages = {}`), so prompt content was measured from canvas events, not from the log.
- Caveats:
  - The window holds in-flight work: 1,967 calls sit in rooms that are alive, queued, `fix_round_pending`, `gate_failing` or `merge_ok` right now.
  - Tasks merged before the window still show up as "merged tasks".
  - 183 deleted rooms (3,437 calls) have no record, so their reason is unknown.

Main query shapes:

```sql
-- class table (alias class x lane x status)
select case when metadata->>'user_api_key_alias' like 'room-%' then 'room-key'
            when metadata->>'user_api_key_alias' like 'oh-tele%' then 'oh-tele' else 'other' end c,
       model_group, status, count(*), sum(prompt_tokens), sum(completion_tokens),
       sum((metadata->'usage_object'->'prompt_tokens_details'->>'cached_tokens')::bigint)
from "LiteLLM_SpendLogs" where "startTime" > now() - interval '7 days' group by 1,2,3;
-- per call index inside a room
row_number() over (partition by session_id order by "startTime")
```

## 3. Calls by caller class (7 days)

All rows with a room key or the shared key (36,098 calls, 1,051.9 M in, 30.8 M out, 62.7 % cached, 392.9 M uncached) were split as below. The other 1,875 calls are covered in the last two rows.

| class | rooms | calls | share | input M | cached % | uncached M |
|---|---|---|---|---|---|---|
| A. the room that merged | 82 | 5,978 | 16.6 % | 188.1 | 70.7 | 55.2 |
| B. other rooms of tasks that merged | 157 | 7,264 | 20.1 % | 201.0 | 52.1 | 96.2 |
| C1. never-merged parent of a merged stage (attempted whole, then re-split) | 51 | 5,415 | 15.0 % | 175.2 | 66.0 | 59.6 |
| C2. rooms of tasks that did not merge in the window | 160 | 13,843 | 38.3 % | 434.3 | 66.5 | 145.3 |
| reviewer rooms | 156 | 2,205 | 6.1 % | 40.0 | 26.0 | 29.6 |
| lead/splitter/scout one-shots (shared key, 1 call each) | 1,311 | 1,369 | 3.8 % | 12.4 (out 3.96) | 44.8 | 6.9 |
| conflict resolvers | 2 | 24 | 0.1 % | 0.9 | 79.7 | 0.2 |

- Inside those rows, the `condense` lane is 1,370 calls (7.7 M in, 1.7 M out), `lead` 1,107 calls (9.5 M in, 3.7 M out), `reasoning` 2,036, `bulk` 1,497.
- Not in a room, no key alias: 1,868 calls and 3.1 M tokens. These are probes, benches, the planner and the lead lanes (`plan`, `review`, `fast`, `reasoning`, `code`, ...). They are negligible in tokens.
- Other aliases: `rig-overseer` 7 calls, `rung-last-chance` 8, `rig-ide` 2.
- Failure rows: 1,301 gateway-wide, 857 in rooms (2.4 % of room calls). 472 are Timeout/408, 73 APIConnection, 30 RouterRateLimit. They carry about 14 M prompt tokens (`room code` 4.95 M, `room strong` 3.7 M, `oh-tele strong` 3.3 M, `room review` 1.8 M).

By final state, non-merging task rooms (365 rooms, 26,517 calls), with the cause of the end:

| why the room ended | rooms | calls | share of non-merging | avg calls | input M | uncached M | task merged later |
|---|---|---|---|---|---|---|---|
| cut at the action budget: "N actions done; merged rooms needed M; no green run on the head" -> handover (`paused_by.by=handover`) | 35 | 8,608 | 32.5 % | 246 | 283.6 | 90.8 | 5 |
| handover "the room is stopped while the work moves" | 41 | 4,405 | 16.6 % | 107 | 136.3 | 52.9 | 12 |
| abandoned or deleted, no reason kept | 45 | 4,318 | 16.3 % | 96 | 132.1 | 44.1 | 21 |
| gone, no record at all | 183 | 3,437 | 13.0 % | 19 | 90.3 | 35.2 | 96 |
| superseded by another room | 10 | 1,030 | 3.9 % | 103 | 30.4 | 13.7 | 8 |
| canvas room finished/done, waiting | 11 | 977 | 3.7 % | 89 | 30.3 | 10.7 | 5 |
| `MaxIterationsReached` (301 calls, `steps_out`) | 3 | 903 | 3.4 % | 301 | 22.1 | 22.1 | 1 |
| live reason `alive` (still running) | 3 | 664 | 2.5 % | 221 | 21.1 | 11.9 | 0 |
| live `owner_park` (`red_gate_same` x2, `attempts` x2, `attempts_day` x1) | 4 | 585 | 2.2 % | 146 | 19.3 | 4.0 | 0 |
| live `merge_ok`, `gate_failing`, `fix_round_pending`, `queued` | 13 | 1,016 | 3.8 % | 78 | 29.4 | 10.6 | 0 |
| guards (commit guard 1 room / 144 calls, stall guard 2 / 108) | 3 | 252 | 0.9 % | 84 | 6.7 | 1.9 | 1 |
| operator/rig stop `parked split_person` | 9 | 147 | 0.6 % | 16 | 3.6 | 1.1 | 0 |
| `LLMTimeoutError` | 1 | 76 | 0.3 % | 76 | 3.7 | 1.1 | 0 |

Among all room-ish sessions, `released` (the project lock freed after a handover) covers 9 live rooms with 2,069 calls. They also fall under the handover rows above.

## 4. Per merged task (84 merges in the window, 84 unique task ids)

Cost = every room whose task id equals the merged task id: all attempts, the merging room, reviewer rooms and fix rooms.

| metric | calls | input M | uncached M |
|---|---|---|---|
| median | 94 | 2.79 | 0.79 |
| p90 | 381 | 10.33 | 5.93 |
| mean | 172 | 4.88 | 1.97 |
| max | 1,507 | 38.1 | |
| sum | 14,416 | 409 | 165 |

- Rooms per merged task: 1 room: 11 tasks; 2: 24; 3: 16; 4: 11; 5: 7; 6: 5; 7+: 8 tasks (up to 23 rooms).
- Only 5,978 of those 14,416 calls (41 %) are in the room that merged. The other 8,438 are earlier or parallel rooms (8,156) and reviewers (282).
- 29 of the 84 tasks are split stages with parent attempts that cost a further 5,415 calls (class C1). These are not in the table above, so the true per-merge cost is higher.

Top 10 merged tasks by calls:

| calls | input M | rooms | task |
|---|---|---|---|
| 1,507 | 38.1 | 13 | efi-validation-required-multilang-empty |
| 926 | 27.7 | 23 | pie-js-panel-open-keeps-zoom-s1-desktop-panel-keep-zoom |
| 702 | 18.2 | 11 | vbb-ux-delete-confirm-to-undo-toast |
| 582 | 18.8 | 10 | vbb-tests-schema-roundtrip-fixtures |
| 511 | 17.4 | 7 | vbb-editor-save-depends-on-host-showtoast-s1-add-required-settings-prop-and-save-noti... |
| 488 | 13.2 | 6 | efi-ux-lang-switch-remounts-fields |
| 487 | 13.4 | 5 | pie-js-dark-theme-token-set-s1-dark-theme-tokens |
| 384 | 10.3 | 4 | pie-js-multi-page-documents-s6-core-export-all-pages-zip |
| 381 | 9.4 | 5 | efi-a11y-aria-on-wrapper-div-s4-checkbox-group-bootstrap-vue-aria |
| 362 | 12.3 | 3 | efi-api-options-shadowed-and-untyped-s2-dedupe-options |

## 5. Causes, ranked by calls and tokens

The shares overlap (a long room can also be a handover and a pre-split parent), so they do not add up to 100 %. Baseline: 36,098 room calls, 1,052 M input, 393 M uncached.

| # | cause | calls (share) | input / uncached M | evidence | proposed fix |
|---|---|---|---|---|---|
| 1 | **Long rooms that never converge.** 66 non-merging rooms with > 150 calls (median 3.2 h) | 16,915 (46.9 %) | 534 (50.8 %) / 207 (52.8 %) | Of these: 30 cut at the action budget with no green head, 7,459 calls; 12 whose task merged later via another room, 3,319; 6 handover, 1,964; 7 abandoned with no reason, 1,518; 2 MaxIterations, 602. Merging rooms: median 43.5 calls, p75 101, p90 171, max 301. A cap of 150 calls on a no-progress room would have saved 7,015 calls (19 %) and touched 14 of 82 merging rooms (650 calls). A cap of 100 would save 11,098 but touch 21 merging rooms (1,446 calls). Examples: `5c3003c4` 940 calls, `dad32c47` 794, `298a753b` 684 (3 handovers), `9dd48d20` 362. | Stop on lack of progress, not on a fixed 300: no edit and no green run by about call 100-150, or three or more repeats of the same read. Hand over a short "what I read and what I learned" note so the successor does not start cold. |
| 2 | **Action-budget cut comes too late.** The rig ends a room "after N actions, merged rooms needed M, head not green" only after it has spent ~246 calls. | 8,608 in 35 rooms (23.8 %) | 284 / 91 | Median 262 actions done against a median budget of 240 (range 221-396 against 220-269). Only 5 of the 35 tasks merged later. `paused_by.why = "зроблено N дій; злитим кімнатам вистачало M, а на голові кімнати немає зеленого запуску"`. | Enforce the budget as a hard step, not a "told once" rung. Decide at 60-70 % of M with no green run, not at 100 %+. |
| 3 | **Retry rooms of tasks that did merge.** | 7,264 in 157 rooms (20.1 %; 8,438 calls counting reviewers) | 201 / 96 | Class B above. 46 % of calls on a merged task are outside the merging room. Cold start cost: call 1 = 10 k prompt tokens (system prompt 10 k chars, 19 tools = 27 k chars, brief 6 k chars), call 3 = 19 k, call 20 about 30 k. Uncached share is 48 % here against 29 % in merging rooms. Example `efi-validation-required-multilang-empty`: 13 rooms, 1,507 calls. | Carry a progress note and the file-read list into the successor's brief. Give the successor the predecessor's test result. Prefer continuing the same conversation over a fresh room while its context is below the window. |
| 4 | **Parent attempted whole, then re-split into stages.** | 5,415 in 51 rooms (15.0 %) | 175 / 60 | Class C1: 20 parent tasks that never merged, 66 rooms in the loose count (5,706 calls). Example `pie-js-text-on-phone-sheet-preview-tile`: 10 rooms, 1,170 calls, then stage tasks `-s1..-sN` merged. Complexity `medium` tasks go to a room first. | Run the scout/splitter before the first room for `medium` and larger tasks. A room on a parent that is later split should be capped at about 100 calls. |
| 5 | **Weak or looping main model.** | `step-5-preview` as main model: 107 rooms, 7,149 calls (19.8 %), only 3 merged | 195 / 129 | Calls per merged room by main model (rooms / merged / calls / calls per merged): Qwen3.8-27B 240/45/14,858/330; nemotron-3.5-super-vl-120b 72/21/3,753/179; gemini-3.5-flash-lite 29/7/1,723/246; cohere north-mini-code:free 23/4/3,294/824; nemotron-3.5-super-vl:free 28/2/1,886/943; **step-5-preview 107/3/7,149/2,383**; nemotron-3-ultra (paid + free) 61/0/1,168. Caveat: `strong` lane tasks are harder, so part of this is selection. Merging room main model: Qwen3.8-27B 45, nemotron-120b 21, flash-lite 7, cohere 4, step-5 3, nemotron:free 2. 3 or more models per room in 75 % of rooms >= 30 calls (174 of 231). | Route the first rung of `strong` by measured merge rate and calls per merge, not by rating alone. Demote a lane after N rooms without a merge. |
| 6 | **Reading, then re-reading.** Rooms that spend their steps on reads, not edits. | in 134 canvas rooms: 14.2 k actions; 63-71 % reads | n/a (action level) | Merged rooms: 63.1 % read, 13.7 % edit, 15.7 % test; 34.8 % of reads are repeat views (1,370). Not merged: 70.8 % read, 10.3 % edit, 14.1 % test; 41.4 % repeats (2,329). 11 "explorer" rooms (>= 100 actions, edits <= 5 %): 2,152 calls, 3 merged. Examples: `5066e954` 277 reads / 5 edits / 142 repeats; `14c1f796` 294 reads / 5 edits; `5c91621b` 340 reads of 399 actions, 191 repeats. After the last edit: 9.6 % of actions in merged rooms, 16.0 % in non-merged (finishing overhead). Rejected tool calls: 192 (merged), 313 (not merged). | A read ledger answered from the brief (the code index exists, `WHERE` lines): a second view of the same unchanged file returns "already read, lines X-Y" without a model call. Force a plan or an edit after N reads. |
| 7 | **Per-call prompt size and the uncached tail.** | all | 411 M uncached of 1,071 M | Prompt per call: 24 k average in calls 1-20, 34-35 k plateau from call 21 to 300 (p50 30.7 k, p90 46.3 k, p99 52.1 k); the cached share is 59 %-67.5 % at all depths. Calls beyond 100 = 10,950 calls (30 %); beyond 200 = 3,574 calls. Reviewers are cached 26 % (29.6 M uncached over 2,205 calls: 13.4 k uncached per call against 10.9 k for rooms). | Cut the tool list per task type (19 tools, 27 k chars, about 7 k tokens at call 1). Keep reviewers' prefix stable and on a sticky link. |
| 8 | **Churn: rooms started and stopped within minutes.** | 202 non-merging rooms with <= 30 calls: 2,365 (6.5 %) | 53 / n/a | Example (task 3 below): `pie-js-custom-field-renderer-in-plugin-api-s1-...` has 15 rooms and 681 calls in all, none merged. 4 rooms on 10-31 with 10-14 calls each were stopped by `parked split_person`. On 10-26 six nemotron-ultra rooms of 10-39 calls ran in 23 minutes. | See section 6. Pause dispatch for a task whose last two rooms ended in under 15 calls. |
| 9 | **Reviewers.** | 2,205 in 156 rooms (6.1 %) | 40 / 29.6 | Class above. 97 of 156 belong to merged tasks (1,206 calls). | Reuse the prefix of the author's last call, or send a packet to a cheaper cached lane. Low priority in calls, higher in uncached tokens. |
| 10 | **Lead/splitter/scout one-shots and condenser.** | 1,369 + 1,370 (7.6 %) | 12.4 + 7.7 / 6.9 + 0 | The one-shots are output-heavy: 3.96 M out, 12.9 % of all output tokens, 1,311 sessions of one call each. The condenser is 1,370 calls, 1.7 M out. | Low priority. Keep as is, or cache identical splitter inputs per task-file version. |
| 11 | **Failed calls.** | 857 (2.4 %) | about 14 M in | Timeouts (472 on rooms, error 408), `strong` and `code` lanes. | Already bounded by the gateway chain deadline. |

## 6. The example task: why 4 rooms with 10-14 calls, all paused

Task `pie-js-custom-field-renderer-in-plugin-api-s1-custom-type-renders-in-panel`.

| room | created | calls | state |
|---|---|---|---|
| `8a6fd80a` | 10-31 21:16 | 10 | paused, `operator_stopped: parked split_person` |
| `085b7711` | 10-31 21:24 | 13 | same |
| `e1a809af` | 10-31 21:58 | 10 | same |
| `53139aa3` | 10-31 22:04 | 14 | same, plus `owner_park` `attempts_day` ("4 rooms were opened for this task in the last day") |

Chain of events, from the `rig-autodispatch` journal, the goal records and room `085b7711` events (99 events: 22 actions, 1 `InterruptEvent` at 21:35:51):

1. `task-parks.json` holds `kind=split_person, why="one stage is not a split", at 2026-10-28 04:50, sig=3a30...` for this stage. The 21:11:20 dispatcher pass lists it: "the split of the task ended with a person ... not asked again until the task file changes".
2. At 21:19:22 the journal records "triggered by: task edited". The park is tied to the file's `task_sig`, so the changed file lifts it for the dispatcher. The 21:23:59 pass picks it as `[p10] major/analysis`, asks the scout first, and dispatches room `085b7711` at 21:24. The same happens at 21:58.
3. The room works about 10 minutes (reads, `git show c62f765`, `sed -n` of `tool-panel.ts`; nothing edited). Then the stale `split_person` park record stops it (`operator_stopped.why = "parked split_person"`, `park_paused.at = the old park`) and the project lock is released, so the next pass dispatches again.
4. The loop ends only at the fourth room, when `attempts_day` parks it for the owner.

Likely cause: two paths disagree. The dispatcher honours the new `task_sig`; the room-stop path still applies the old park record. This was not traced to the line that writes the stop. The cost of the 4 rooms is small (47 calls), but this task has 15 rooms and 681 calls with no merge. They are two 200+ call rooms handed over at 256-283 actions, `50ed5678` (206) and `d8e346f5` (246), six 10-39 call nemotron-ultra rooms on 10-26, and three on 10-27.

## 7. Inside rooms (134 canvas rooms with >= 5 calls; 79 merged, 55 not)

Method: canvas events in mtime order. Actions are `ActionEvent`; `terminal` commands classified by regex as read, edit, test or other; `file_editor view` counted as read; the tools `run_unit_spec`, `run_npm_script`, `validate_code` and `run_e2e` as test. Repeat = a further view of the same file path.

| group | rooms | calls | actions | read | edit | test | repeat of reads | after last edit | resumed (> 1 run) |
|---|---|---|---|---|---|---|---|---|---|
| merged | 79 | 5,560 | 6,237 | 63.1 % | 13.7 % | 15.7 % | 34.8 % | 9.6 % | 30 |
| not merged | 55 | 6,454 | 7,937 | 70.8 % | 10.3 % | 14.1 % | 41.4 % | 16.0 % | 35 |
| merged, >= 100 actions | 22 | 3,378 | 3,969 | 69.3 % | 11.1 % | 14.6 % | 41.1 % | 8.3 % | 11 |
| not merged, >= 100 actions | 28 | 5,351 | 6,738 | 72.4 % | 10.0 % | 13.9 % | 43.9 % | 15.2 % | 20 |

- One model call yields 1-2 actions (parallel tool calls) and about 5 canvas events.
- Sample of 10 merged rooms (16-256 calls) and 10 not merged (16-362 calls), as measured:
  - Merged rooms look normal: `52af3422` 33 calls, 14 edits, 4 tests, finished 2 actions after the last edit; `143b7ace` 256 calls, 133 reads of which 85 repeats.
  - Not merged: `5c91621b` 157 calls, 399 actions, 340 reads (191 repeats), 9 edits; `5066e954` 206 calls, 277 reads, 5 edits, 156 actions after the last edit; `9dd48d20` 362 calls, 255 reads, 81 edits, 87 tests, 132 repeats.
- Prompt growth: see cause 7.
- 65 of 134 rooms were resumed (> 1 `running` state). One room had 38 runs and another 37.

## 8. Per main model (task rooms, 7 days)

| main model (most calls in the room) | rooms | merged | calls | calls per room | calls per merged room | input M | uncached M | median calls, merged rooms |
|---|---|---|---|---|---|---|---|---|
| Qwen3.8-27B | 240 | 45 | 14,858 | 62 | 330 | 472 | 100 | 55 |
| stepfun-ai/step-5-preview | 107 | 3 | 7,149 | 67 | 2,383 | 195 | 129 | 150 |
| nvidia/nemotron-3.5-super-vl-120b-a12b | 72 | 21 | 3,753 | 52 | 179 | 126 | 28 | 30 |
| cohere/north-mini-code:free | 23 | 4 | 3,294 | 143 | 824 | 81 | 74 | 150 |
| nvidia/nemotron-3.5-super-vl:free | 28 | 2 | 1,886 | 67 | 943 | 67 | 16 | 98.5 |
| gemini-3.5-flash-lite | 29 | 7 | 1,723 | 59 | 246 | 53 | 14 | 32 |
| nvidia/nemotron-3-ultra-550b-a55b (+ :free) | 61 | 0 | 1,168 | 19 | - | 31 | 12.5 | - |

Rooms mix models (1 model: 13 rooms; 2: 44; 3: 70; 4: 53; 5: 31 rooms with >= 30 calls). Cache share does not drop visibly with more models (54.6-74 %).

## 9. Did a room exceed its 300-call budget? (note, not fixed)

- Yes, 8 task sessions made more than 301 calls in the window: `5c3003c4` 940, `dad32c47` 794, `298a753b` 684, `9dd48d20` 362, `e953d752` 324, `2d5c59d3` 310, `3d026c6b` 308, `5459f537` 303.
  - 4 rooms stopped at exactly 301 (`steps_out`): `11b860a9`, `3122c417`, `51898de3`, `d9c92fe5`. They ran 300 calls in 15-45 minutes, about 2-3 s per call on the `code` lane.
- Mechanism: `max_iterations` is OpenHands' per-`/run` limit, not a lifetime counter.
  - Per the comment in `rigcore/audit/hold.py`, every resume (`POST /conversations/{id}/run`) starts a fresh 300.
  - Calls beyond the cap came from resumes. `9dd48d20` has 2 `running` runs and 362 calls (337 on its key). 65 of 134 canvas rooms have more than one run.
  - The three largest (940, 794, 684 calls; 1-3 handovers; 10-18 h spans) were deleted from the canvas, so their run counts could not be read.
  - The bridge's own ceiling, `SECOND_CEILING_CALLS` = 600, did not hold for them: 940, 794 and 684 are above it.
- `/api/now` `steps` is the canvas event count, not calls. The median is 5.1 events per gateway call. 24 of 39 rooms in `/api/now` show `steps` above `budget`, while only 1 has `calls` above 300 (`9dd48d20`: 1,853 steps, 337 calls). The `budget` bar compares unlike things.

## 10. What would cut most (ordered)

1. Stop no-progress rooms early (causes 1 and 2).
   - Evidence: 66 rooms above 150 calls cost 46.9 % of calls and 50.8 % of tokens; a no-progress cap at about 150 calls saves up to 7,015 calls (19 %) for a cost of 650 calls in 14 merging rooms.
   - Add a handover note (cause 3) so the cut does not become a cold restart.
2. Split before the first room for `medium`+ tasks (cause 4): up to 5,415 calls (15 %).
3. Route by measured merge rate (cause 5): step-5-preview alone is 7,149 calls for 3 merges.
4. A read ledger and a smaller fixed prompt (causes 6 and 7): about a quarter of all actions are repeat reads in the 134 canvas rooms, and the prompt sits at 33-35 k tokens for 280 of 300 calls.
5. Fix the dispatch/park disagreement (cause 8, section 6).

The savings overlap, so they do not add up.
