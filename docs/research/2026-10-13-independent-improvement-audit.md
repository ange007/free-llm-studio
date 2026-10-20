# Independent improvement audit (2026-10-13)

Read-only audit of the installed rig (repo at `c315256f` (archive: «fix: a link's timeout follows its own p90, so a fast link that hangs…»), the `installed` line plus the hang-timeout commit). Nothing on any host
was changed. Window: mostly 2026-10-05 to 2026-10-12 22:30 UTC. All numbers come from the sources below. Each figure names its
query.

**Sources**
- devtools (CT 109):
  - canvas events `/root/.openhands-canvas/agent-canvas/conversations/<cid>/events/*.json` (42 rooms created since 10-05, 5,816 ActionEvents, plus `subagents/`);
  - goal records `/opt/stacks/oh-telegram/data/run-snapshots/*.goal.json*` (82 live and 504 `.gone`);
  - `journalctl -u rig-autodispatch` (929 ticks since 10-10 22:00) and `journalctl -u room-outcome-audit`;
  - the panel `/api/dash/rooms` and `/api/dash/notices`.
- gateway (LXC 104): `LiteLLM_SpendLogs` (psql), `llm-stats 48`, the journal of `model-health` and `model-refusals`.
- apphost (VM 105): the kontrl git history.

## Top 10, ranked by (gain × confidence) / effort

| # | proposal | headline number | gain | conf. | effort |
|---|---|---|---|---|---|
| 1 | Only a room that is working holds its project | 59 % of project locks held during idle ticks belong to rooms that are not running. One 0-call heir held vicus for **30.5 h** | high | high | S |
| 2 | Stop hook false positives | 454 refusals = **7.8 %** of all actions. **71 of 95** obs-cap refusals are false positives | med | high | XS |
| 3 | A room that hit a transient LLM error gets its lane back before a new room opens | **196** resume refusals in 48 h ("lanes are full"). After an LLM timeout, the next action comes p50 **59 min** later | high | med-high | S |
| 4 | model-health picks its window per route | deepseek-v4.1-flash: **~10 h at 0 successes** (≈230 timeouts), "too little to decide on" 26 times | med | high | XS |
| 5 | A per-attempt call budget derived from merged rooms | rooms over 100 calls: 26 rooms, **1 merge**, 83 % of all calls. Calls past 140 are **42 %** of all calls since 10-05 | high | med | S |
| 6 | Split before the first dispatch, by default | since 10-01: whole tasks **1 of 21** merged (75 rooms); staged tasks **9 of 24** (70 rooms) | high | med | S |
| 7 | No LLM review while the task check is red | **16 of 135** review rounds (12 %) ran on a red check. 1e1a45d4 had **10 rounds in 6 h** | med | high | S |
| 8 | Rate author routes by first-round review verdicts, not only by merges | 135 verdicts against 8 merges. ok rate by author route ranges from 10 % to 48 % | med | low-med | M |
| 9 | Shrink the fixed prompt prefix | 14–18 k of the p50 31–34 k prompt tokens of every turn are fixed text | low-med | low | M |
| 10 | Rooms' subagents bill to their room, under their room's rules | 823 subagent actions in 24 h on the bridge's key (967 calls/24 h); 162 hook refusals inside subagents | low (now) | high | XS |

---

### 1. Only a room that is working holds its project

**Problem.**
- During the 362 dispatcher ticks with a free lane and 0 eligible tasks (≈18 h of 48 h), the project limit held on average **12.8 tasks per tick**. That is the largest hold reason; the others average 7.4 for blocked parents, 4.1 for stage order, 1.5 for overlap and 1.0 for cool-off.
- In those ticks, **649 of 1,102 project locks (59 %)** were held by a room that was not in "lanes in use", which means it was not running.

Top holders (ticks):

| room | project | ticks | state |
|---|---|---|---|
| 357e08fd | pie-js | 115 | paused |
| 94209042 | vicus | 112 | paused, 0 LLM calls |
| 66c898ba | kontrl | 56 | not running |
| e32cb818 | php-foundation | 51 | 1-call heir |
| ac432687 | vicus | 51 | 1-call heir |

94209042 is a clean-round heir of 774a11bc:
- It was created paused at 10-11 15:57. It made one call, which the hook refused, at 16:01, and no event at all until 10-12 17:05.
- The dispatcher printed `projects locked or limited: 94209042 on vicus` and `vicus 3–4 task(s) skipped: room(s) 94209042 working there (limit 1)` without a break from **10-11 16:03 to 10-12 22:31 (30.5 h)**.
- `places.HEIR_HOLD_H = 1.0` should have released it after 1 h.
- Two signals refresh the "silence" clock without any work. The panel's `updated` is the canvas `updated_at`, and the rig's own tag writes bump it: 12 `ConversationStateUpdateEvent key=tags` on 10-12 between 17:05 and 21:55. The lock also held through 10-11 16:01 → 10-12 17:05, when nothing was written at all. So a second path keeps it too: `places.admit` counts "a task's attempts (a paused room and its heir) as one place".
- The hold rule lives in three copies: `rig-autodispatch` `paused_is_stale`/`project_locks`, `rigcore.admission`, and review-server.

Queries:
- `journalctl -u rig-autodispatch -o cat`: parse `lanes in use`, `projects locked or limited` and `pool: … N eligible`.
- `events/*.json` of 94209042.

**Change.**
- In `rigcore.common.places`, a room holds its project only while one of these is true:
  - (a) its last **ActionEvent** (an agent step, not `updated_at`) is younger than `HOLD_SILENT_MIN`;
  - (b) a rig step on its branch is in flight: a review, measurement or merge with a start stamp in the goal record.
- A paused or errored room past that limit holds nothing. Its task stays continuable through the branch, as `released_pauses` already says.
- Delete `paused_is_stale` and `project_locks`' own copy in `rig-autodispatch`. Call the `places` function.

**Effect / verify.**
- Live: the dispatcher log never shows a non-running holder past `HOLD_SILENT_MIN`.
- Idle ticks with project-limit holds by non-running rooms should drop from 649 toward 0. Count them with the same parse.
- Expected: more dispatches per day in projects that have queued tasks (kontrl 13, vicus 3, @foundation 5 held tonight).

**Risk.**
- A heir that is about to start loses its place, and another task's room may then edit the same files.
- Mitigation: the existing overlap check still runs, and the heir's branch survives. Quality is not touched.

### 2. Stop hook false positives (`canvas-workspace/obs-cap-guard.py`, `deny-generated-reads.py`)

**Problem.** Since 10-05: 454 `UserRejectObservation` across 5,816 actions (7.8 %). Every refusal costs a full LLM turn, at the p50 prompt of about 32 k tokens.

| guard | refusals | measured false positives |
|---|---|---|
| obs-cap-guard ("output is usually large") | 95 | **71**: no runner in the command. `VERBOSE_RE` `\bvitest\b` matches `vitest.config.ts` (`cat base-state/vitest.config.ts`, `ls -F vitest.config.ts`, `cp …vitest.config.ts`) and `npm list vitest`. Only 24 of the next actions used obs-cap |
| recursive grep | 60 | ≥ **25** already limit the files with `--include=*.ts`, and others target `src/`, `scripts/` or single files (`grep -r … vite.config.ts`). The rule demands all of `vendor`, `node_modules`, `exclude-dir` and `_ide_helper` in the args |
| skill-on-tool ("repeat the call") | 46 | by design one wasted turn each, plus ≈1.9 k chars of skill text |
| others (dedupe 48, SHARED tree 33, NFS runner 30, install 29, shared checkout 25, …) | 223 | not judged; they mostly redirect correctly |

Real test runners never reach obs-cap: `deny-test-runner` sits earlier in `hooks-dispatch.ORDER` and refuses `vitest`/`npm test` on NFS. So what obs-cap can still catch is almost only false positives.

Rooms hit hardest:

| room | obs-cap refusals |
|---|---|
| 7bdf6009 | 16 |
| 65c6e7df | 14 |
| 230daebb | 13 |
| 0c453112 | 8 |

These are all @foundation config tasks, which name `vitest.config.ts` constantly.

**Change.**
- obs-cap-guard:
  - Match a runner only as a command word (first token of a pipeline segment, after `npx`/`npm run`).
  - Drop the verbs `deny-test-runner`/`deny-npm-install` already refuse.
  - If nothing reachable remains, delete the guard and its `ORDER` entry.
- deny-generated-reads: refuse a recursive grep only when the target directory (resolved against `working_dir`) contains `vendor/` or `node_modules/`, and neither `--include` nor `--exclude-dir` is given.

**Effect / verify.** Rerun the refusal classifier (the script in the method notes below) after a day of rooms.
- Target: obs-cap false positives 0, recursive-grep refusals at most 1/3 of today's.
- About 100 turns saved per ~6 k actions (1.7 %), more on @foundation.

**Risk.** A real large output slips through un-trimmed. Mitigation: sk-run already trims test output on the app host (`[obs-cap:tests]` appears in the bridge's own lines).

### 3. A room that hit a transient LLM error gets its lane back first

**Problem.**
- An errored room leaves `LANE_STATES`. `rig-autodispatch`, every 3 min, can fill the lane with a new room before `room-outcome-audit`, every 15 min, resumes the errored one.
- `room-outcome-audit` logged **196** `not resumed: … the rig's lanes are full` in 48 h, across 25 distinct rooms. For 8 of them, a new room had been dispatched in the hour before their first refusal.
- Canvas events since 10-05: after the error, the room waits this long until its next ActionEvent:

| error | events | gap to next action | total gap |
|---|---|---|---|
| `LLMTimeoutError` | 28 | p50 **59 min**, p90 144 min | 38.9 h |
| `LLMServiceUnavailableError` | 87 | p50 1.4 min, p90 **92 min** | 48.2 h |

- That is time with the room's context and work half done.

**Change.**
- In `rig-autodispatch` (lane count before `places.admit`), a room whose last error is canvas-`retryable: true` and younger than one audit period counts as holding its lane.
- `resume_transient` also runs at the start of each dispatcher tick: one resume per tick, before any new dispatch.
- No new state: the error classification is already read by `error_classification(cid)`.

**Effect / verify.**
- Resume refusals with "lanes are full" fall to about 0/day.
- The p50 gap after `LLMTimeoutError` should fall from 59 min to the backoff of the next tick, under 10 min. Use the same gap script.

**Risk.**
- A lane reserved for a room that errors again. It is bounded by the existing `RESUME_LIMIT`, and after that the room stops holding the lane.

### 4. model-health judges each route over its own window (`litellm/model-health`)

**Problem.** `nvidia_nim/deepseek-ai/deepseek-v4.1-flash` on the reasoning lane:
- **0 successes for ~10 h on 10-12**, from 05 to 15 UTC. Hourly failures were 3, 7, 18, 19, 20, 21, 20, 29, 33, 38, 22, all `408 Timeout`. On 10-11 it also failed 272 times.
- The journal says `kept: nim|deepseek-v4.1-flash: 2 broke of 5 in 30 min - too little to decide on` 26 times, while its 24 h tally read `broken 87 … 214`. The first `resting` came at 16:03 (+03).
- Cause: the fast window widens (`FAST_STEPS = 30, 120, 360`) only until the **busiest route of all** has `MIN_ATTEMPTS = 12`. nemotron-super always does in 30 min, so a slow-failing route, whose timeouts each take minutes, can never collect 12 attempts in its window.
- A room on such a link waits p50 **28.7 min** (p90 70 min) before canvas raises `LLMTimeoutError`. That is 25.6 h of room time since 10-05.

**Change.** In `model-health`, choose the window per route: the smallest of `FAST_STEPS` in which *that* route has `MIN_ATTEMPTS`. If even 360 min is short, use the 24 h tally when its answer yield is 0 with ≥ `MIN_ATTEMPTS` attempts. This is a short change in the loop at lines 516–523.

**Effect / verify.**
- Replay 10-12: deepseek would be rested at about 05:00 UTC instead of 13:03.
- Live: no route with yield 0 over ≥ 12 attempts stays un-rested for more than 1 h. Check the `health.json` routes against the spend log hourly.
- This complements the hang-timeout task (which bounds each wait). This removes the link.

**Risk.** A slow but working route is rested on the 24 h tally. Mitigation: the rule needs yield 0, not a high failure share.

### 5. A per-attempt call budget derived from merged rooms

**Problem.**
- Joined canvas ActionEvents per room with `merged` from goal records: 65 rooms with both, since 09-24.

| calls | rooms | merged | calls spent |
|---|---|---|---|
| 0–50 | 26 | 5 | 666 |
| 50–100 | 13 | 2 | 935 |
| 100–150 | 4 | 0 | 499 |
| 150–250 | 7 | 0 | 1,445 |
| 250+ | 15 | 1 (0b043ca4, 613 calls, 09-24) | 6,112 |

- Merged rooms took 13, 28, 34, 40, 47, 65 and 70 calls (plus the one outlier).
- Since 10-05, calls past 140 in a room make up **42 %** of all room calls (2,424 of 5,791). Examples:

| room | calls | outcome |
|---|---|---|
| 0c453112 | 885 | `MaxIterationsReached` |
| f87a8e05 | 507 | |
| 7bdf6009 | 468 | |
| 230daebb | 378 | |

- The ladder only moves on a counted review rejection, and a room that never says `done` is never reviewed. `max_iterations=300` is per run, and resumes reset it.

**Change.**
- In `rigcore.common.ladder` and dispatch, add `attempt_call_budget = 2 × p90(calls of merged rooms, last 30 days)`. That is ≈140 today; with fewer than 5 merges, fall back to `max_iterations / 2`.
- It is counted cumulatively over resumes and heirs of one attempt (the goal record carries the count).
- At the budget, the room gets one message: "submit your outcome now". The attempt then counts as a failed rung, so `ladder.next_step` moves it to strong or split.
- The budget is data, not a constant, so a fresh install configures itself.

**Effect / verify.**
- Up to ~40 % fewer LLM calls for the same merges, and lanes freed hours earlier.
- Verify: merges per week do not fall, and the share of calls past the budget is about 0.
- Watch whether any merged room exceeded the budget. That is the false-cut rate.

**Risk.**
- This cuts the rare long success (0b043ca4). Mitigation: 2 × p90, one extension when the branch head moved in the last 20 calls, and the split stage keeps the branch.

### 6. Split before the first dispatch, by default

**Problem.** Goal records grouped by task (created ≥ 10-01):

| kind | tasks | tasks merged | rooms | rooms merged |
|---|---|---|---|---|
| whole | 21 | **1 (5 %)** | 75 | 1 |
| stage 0 ("make the check") | 8 | 3 | 21 | 3 |
| later stages | 16 | 6 | 49 | 7 |

- Whole tasks take 75 rooms per merge; staged tasks take ≈7.
- The same work merges once split: pie-js-12 whole has 2 rooms and 0 merges, while its s1 and s5 merged; vicus-prod-47 whole has 8 rooms and 0, while s1 and s2 merged.
- Whole tasks are still dispatched today: pf-04 on 10-12 03:47 (2 rooms), foundation-test-15 on 10-12 14:49 (230daebb, 378 calls).
- The splitter fires before dispatch only when the scout judges "large" (`no runnable check`) or the size rules match (named files, 800+ lines).

**Change.**
- `ladder.first_rung`: split is the default first step. A task goes whole only when the scout finds (a) an existing runnable check and (b) a change confined to one named file.
- The ladder's later rungs are unchanged.

**Effect / verify.**
- Per-task merge rate, and rooms per merge, for tasks first dispatched after the change.
- Expect whole-task waste (75 rooms per merge) to move toward the staged rate.

**Risk.**
- Selection bias: staged tasks are often the second try at the same work. More stages also mean more review rounds and more stage-order waits (4.1 tasks per idle tick already wait on stage order).
- A wrong s0 check poisons every later stage. vicus-e2e-60 s0 merged a test that expects 404 where the SPA catch-all returns 200, and s1 spent 10 review rounds on it. Pair this with a scout check that the s0 test fails for the reason the task states.

### 7. No LLM review while the task's own check is red

**Problem.**
- 135 review rounds since 10-05, each matched to the last `check_history` entry before it: **16 ran with the task check red**, not counting s0 stages, where red is expected. They ended 10 `changes`, 4 `diagnosis` and 2 `ok`.
- The 2 `ok` are misleading: the gate stays shut.
- 1e1a45d4 (vicus-e2e-60 s1, branch …774a11bc) ran **10 rounds in 6 h**, all by gemini-3.5-flash-lite: R6 changes, R7 changes, R8 ok, R9 changes, R10 ok. Meanwhile the check `php artisan test …VicusE2e60…Test.php` stayed red at every one of ≥ 8 heads, and the bridge auto-committed leftover work 5 times.

**Change.**
- In goal-watch, before `start_reviewer`: if `check_green is False` at the head and the stage is not s0, send the check's failure excerpt to the author as the round's finding. This is a rig finding, with no LLM and no counted review round.
- Review only once the check is green or no check exists.
- Also count `changes` with an empty findings list as void, like an empty `diagnosis` (1 case, 357e08fd).

**Effect / verify.**
- About 12 % fewer review calls. No `ok` verdict on a red-check head (query `review_rounds_history` against `check_history`).
- Fewer flip-flop loops: 6 ok→changes flips since 10-05, 4 of them by the same reviewer model.

**Risk.**
- A check that is wrong, not the code, gets no reviewer's eye on it.
- Mitigation: after 2 red-check rounds at different heads, review anyway with the brief "is the check itself right?".

### 8. Rate author routes by first-round review verdicts

**Problem.**
- `model-outcomes` feeds `model-plan` only merged rooms, and only as evidence that admits a route below the floor (`modelplan/lane_rules.outcomes_evidence`). There are 8 merges in the record set, so the signal is nearly empty.
- Review verdicts are about 17× denser. ok share of ok/changes rounds since 09-28, by `author_model`:

| author route | rounds | ok |
|---|---|---|
| kimi-k3 | 21 | 48 % |
| glm-5.3 | 55 | 40 % |
| nemotron-3-super | 31 | 29 % |
| gemini-3.5-flash-lite | 15 | 13 % |
| Qwen3.8-27B | 10 | 10 % |

- The code lane head is nemotron-super: `lane_roles` ranks speed first within 5 rating points.

**Change.**
- `model-outcomes` also writes, per route, the Wilson lower bound of the first-round review ok rate. Attribution is by the served route's share of the room's calls, which is already its rule.
- `lane_roles` uses it as the quality term once a route has ≥ 10 rounds, in place of the external rating.

**Effect / verify.**
- Per-route first-round ok rate and merges per week, before and after.

**Risk.**
- Attribution is fuzzy because rooms change routes mid-run. 36 % of rounds (49/135) are labelled "lower-rated reviewer". Reviewer bias then becomes model bias.
- Keep it a bounded term. Confidence is low until the measurement gaps below are closed.

### 9. Shrink the fixed prompt prefix

**Problem.**
- Agent-lane prompts are p50 29.6–34.1 k tokens and p90 45–52 k (spend log, 72 h). Output is p50 ~115 tokens.
- Fixed text per turn, from the `SystemPromptEvent`s of 5 rooms on 10-12:

| part | size |
|---|---|
| system prompt | 16.4 k chars |
| tools | 21.6–25.6 k chars (14–19 tools) |
| `<REPO_CONTEXT>` | 12.0–24.7 k chars |
| task message | 3–4.5 k chars |

- That is ≈14–18 k tokens, about half of every turn.
- Rooms sent 135 M prompt tokens in 24 h.

**Change.** Replace the full `REPO_CONTEXT` with an index (paths and one line each) that the room opens on demand. Drop tools the profile never uses: 5 extra tools on worker-app, which rooms could not be shown to call.

**Effect / verify.**
- −15 to −30 % prompt tokens per turn.
- Speed gain is small: nemotron-super p50 latency is flat from 0 to 100 k tokens (1.8–3.2 s).
- The real gain is capacity on token-capped providers (groq 8 k TPM is excluded today; google daily tokens).

**Risk.** Rooms lose project rules they read only through the prefix. A/B on one profile first and compare first-round ok rates.

### 10. Subagents bill to their room, under their room's rules

**Problem.**
- Rooms spawn `task` subagents (bash-runner): 62 in 24 h, 823 actions, of which 230daebb ran 23 and 1e1a45d4 ran 21.
- Their LLM calls go out under the bridge's key alias `oh-telegram-17`: 967 calls and 22.9 M prompt tokens in 24 h, 767 of them on `bulk`. No per-room tally sees them.
- Inside subagents, 162 hook refusals and 82 runner or install commands (for example `npm install` and `npm run test` in 95f97f28's tree).

**Change.** Pass the parent room's key, profile and lane to the subagent spec in dispatch (`rigcore.dispatch` / canvas profile).

**Effect / verify.**
- Room call counts include subagents. `oh-telegram-*` calls fall to the bridge's own work (scouts, condense, lead).

**Risk.** None to quality. Room budgets (#5) then see the true cost.

---

## Measurement gaps and cheap instrumentation

| gap | effect | instrument |
|---|---|---|
| Events of deleted rooms are gone | 695 of 1,527 lane-holding slot-ticks belong to rooms with no event directory left, so idle versus working cannot be judged for them | before deleting a conversation, write one line to `room-summaries.jsonl`: actions, first and last ActionEvent, errors by code, refusals by guard, subagents |
| The dispatcher does not log a lane holder's last-action age | #1 and #3 had to be rebuilt by joining two sources | add `last_action_age_min` to each item of `lanes in use` and `projects locked` |
| Failed spend-log rows have `request_duration_ms = 0` | the time lost per timeout cannot be counted from the gateway | record the elapsed time on failure rows (callback) |
| Subagent calls are unattributed | per-room cost is understated by ~20 % | #10 |
| No ground truth for review verdicts | reviewer quality and "lower-rated reviewer" impact cannot be scored | the owner labels 10 verdicts a week on the panel (right / wrong / partly), stored in the goal record |
| Task features are not frozen at dispatch | task size/vagueness cannot be correlated with outcome: files move to done/, splits rename | store at dispatch: word count, acceptance clauses, named files, has-check, scout size, task-file hash |
| 192.168.1.232 (`code.home.local`) | 426 `401 KeyNotFoundError` in 48 h (~9/h), not rooms | find and fix the client |

## Rejected or already covered

| idea | why not |
|---|---|
| Raise `rooms.max_running` above 3 | Only 159 of 929 ticks (17 %) had full lanes *and* an eligible task. 362 ticks had a free lane and nothing eligible, so eligibility (#1, #6) binds, not lanes. serv1 memory is already overcommitted. |
| Shrink prompts for speed | nemotron-super latency is flat in prompt size (p50 1.8–3.2 s from 0 to 100 k tokens). Kept only as #9, for capacity. |
| Reviewer findings on files outside the diff | 70 of 346 blocker/major findings name a file outside `merge-base..branch`. Sampled: mostly real (artifacts committed then removed, base tests the stage must turn green). `diff_range` is already three-dot. No defect found. |
| Condense lane failing | 84 % failures on 10-10 and 10-11 (glm-5.3 408/429). There have been 0 failures since 10-11 17:00 UTC. |
| A gate for PHP syntax | kontrl's base carried a syntax error in `tests/Unit/Tariff/BenefitsFieldTest.php` from merge d587cfa (agent, 09-29) until b8900ff (10-12 17:20). It cost 4 kontrl-e2e-61 s0 rooms (≈583 actions). `gate/validate.py` now runs `php -l` on changed files, and the base-broken hold was just installed. Covered; verify on the next kontrl room. |
| Zero-finding `diagnosis` dead ends, GC removing review trees | Fixed after 2026-10-11 (`empty_diagnosis` void, tree handling). Only 1 empty `changes` since then (folded into #7). |
| Heir created paused that never runs (prior doc, cause D) | Still seen (94209042, ac432687: ≤ 1 call). Its *cost* is the project hold, so it is addressed by #1 rather than a separate watchdog. |

## Method notes (repeatable)

- Room metrics: one Python pass over `events/*.json` per conversation since 10-05. It counts ActionEvent, UserRejectObservation (classified by reason prefix), observations with `is_error`, Condensation, repeated `view` of an unchanged path, and ConversationErrorEvent codes with the time before and after each error.
- Lane occupancy: `journalctl -u rig-autodispatch -o short-iso | grep "lanes in use"`, joined with each holder's ActionEvent timestamps.
- Goal-record joins: `review_rounds_history[].at`, matched against `check_history[].at`. Author models come from `review_rounds_history[].author_model`.
- Gateway: `LiteLLM_SpendLogs` grouped by `model_group`, `model`, `status`, `metadata->'error_information'->>'error_code'`, and the hour, plus `metadata->>'user_api_key_alias'` for attribution.

## Follow-up measurements (2026-10-13)

Read-only measurement of the two low-confidence proposals (#6, #8). Nothing live was changed; scratch files were under `/tmp` on the gateway and are deleted.

### Data problems found first (they change both answers)

| # | Finding | Effect |
|---|---|---|
| 1 | The goal-record `merged` flag misses merges made outside the rig's own merge step. Git on the project trees (`file: <task> merged, task moved to done/`) shows whole tasks merged that the records show as unmerged: pie-js-13, kontrl-tariff-34, pie-js-18. | The audit's "1 of 21 whole tasks merged" is a record artefact. Counted from git, whole tasks merge 5 of 9. |
| 2 | Inherited records copy the parent's `review_rounds_history`. The record store holds 91 timestamped round rows but only **73 unique** rounds (62 ok/changes). Three to four rooms carry the same row (same `at`). I could not reproduce 135. | Per-model n in the audit's #8 table is inflated by double counting. |
| 3 | `review_rounds_history[].author_model` is the bridge's label ("lane head"), not who wrote the turns. Against the gateway spend log it equals the dominant model of the turns in only **7 of 27** rounds. | The audit's #8 table (kimi 48 %, glm 40 %, nemotron-super 29 %) is mostly a table of labels. |
| 4 | Gateway `spend_logs_metadata` carries `room`, `task`, `caller` for every call, so per-turn model attribution is available (62 258 room calls since 09-28). | Used below for #8. |
| 5 | Calls under the task label "продовження задачі" (19 rooms, 8 481 calls) have lost their task name. | Cannot be assigned to a task; excluded from #6 call counts. |

### #6: split before the first dispatch

**Method.**
- Unit = base task (stage suffix `-sN-` stripped). Cohort = tasks the rig worked since 09-28 (gateway `task` label, rooms with at least 20 calls), minus tasks closed by hand (vicus-web-50), pie-js-23 (closed without outcome), poster-gen-01 (no task file found), and the operator-staged pie-js-24-sNN roadmap.
- Merge truth = git on `/opt/data/cloud/mega/Domains/<project>` (merge and `split:` commits and their timestamps), not the record flag. A split task counts as merged only when every stage merged.
- "Split after failing whole" = whole rooms ran and a `split:` commit (rig-autodispatch or operator) came later. "Split up front" = split commit within minutes of filing, or no real whole room before it.
- Rooms, calls, wall-clock (first call to merge commit) from the gateway spend log. Review rounds = unique rounds in the records. Size = task-file lines / list items.

**Per task.**

| task | group | size (lines/items) | merged | rooms | calls | wall h | review rounds |
|---|---|---|---|---|---|---|---|
| pie-js-18 | whole | 51/11 | yes | 1 | 215 | 15 | n/a |
| pie-js-13 | whole | 95/26 | yes | 4 | 1773 | 231 | 2 |
| vicus-settings-59 | whole | 243/38 | yes | 5 | 681 | 150 | 2 |
| pf-04 | whole | 36/13 | yes | 4 | 306 | 25 | 3 |
| kontrl-tariff-34 | whole | 243/25 | yes | 1 (label overwritten) | n/a | n/a | 5 |
| pf-03 | whole | 106/27 | no (rescued by hand) | 6 | 2154 | 238 | 6 |
| foundation-i18n-15 | whole | 286/25 | no | 5 | 2154 | 248 | 9 |
| foundation-test-12 | whole | 39/3 | no | 1 | 384 | 5 | 2 |
| foundation-test-15 | whole (still running) | 38/3 | no | 5 | 3386 | 98 | 2 |
| vicus-prod-47 | split after failing whole | 70/16 | yes, 3 of 3 stages | 10 whole + 12 stage | 4614 incl. 1059 stage | 307 | 9 |
| pie-js-25 | split after failing whole | 29/8, 9 stages | yes, 9 of 9 (s0 by rig, rest with operator) | 4 whole + 8 stage | 1227 + 1641 | 266 | 9 |
| vicus-e2e-60 | split after failing whole | 147/25 | no, 1 of 2 (s1 stuck, 17 review rounds) | 8 whole + 6 stage | 1866 + 633 | n/a | 9 |
| pie-js-24-s15 | split after failing whole (operator) | 36/4 | no, 1 of 5 by rig | 4 + 2 | 4961 + 168 | n/a | 0 |
| kontrl-ts-16e | split after failing whole | 70/32 | no, 0 of 5 (split 10-12) | 1 + 2 | 577 + 831 | n/a | 1 |
| foundation-test-13 | split after failing whole | 39/3 | no, 0 of 2 (split 10-11) | 2 + 1 | 249 + 34 | n/a | 8 |
| foundation-test-14 | split after failing whole | 38/3 | no, 0 of 2 (split 10-11) | 2 + 1 | 1679 + 19 | n/a | 4 |
| pie-js-29 | split up front | 16/2 | yes, 2 of 2 | 2 | 91 | 3.1 | 2 |
| pie-js-30 | split up front (split 5 min after filing) | 16/2 | no, 0 of 3 (s0 has 5 ok verdicts, still unmerged) | 6 | 751 | n/a | 6 |
| kontrl-e2e-61 | split up front (one 18-call whole try) | 154/10 | no, 1 of 5 (s0 merged after 21 h) | 6 | 804 | 21 | 3 |

Rows marked "n/a" lack a reliable value (no record rounds, or the task is still open). Calls are rooms of at least 20 calls from the gateway spend log.

**Summary.**

| group | tasks | fully merged | Wilson 95 % | any stage merged |
|---|---|---|---|---|
| whole, first attempt, never split | 9 | 5 | 27-81 % | 5 |
| split after failing whole | 7 | 2 | 8-64 % | 4 |
| split up front | 3 | 1 | 6-79 % | 2 |
| all split | 10 | 3 | 11-60 % | 6 |

- Record-flag count for whole tasks is 2 of 9 (6-55 %). This is the audit's undercount.
- Whole 5/9 against split 3/10: Fisher p = 0.37. Against the audit's own numbers (1/21 against 9/24, p = 0.012), the effect is gone once merges are counted from git.
- Within the 7 tasks split after failing whole: whole merged 0 of 7, then 2 completed and 2 more merged at least one stage. This is the only like-with-like comparison, and it favours splitting after a failure. Three (kontrl-ts-16e, foundation-test-13 and -14) were split only 1-2 days ago, so they are censored.
- Unmerged whole tasks (pf-03, foundation-i18n-15, foundation-test-12, foundation-test-15) spent 8 078 calls for 0 merges. All four have no runnable check or a check that runs only beside another app. Two of the three split tasks that stayed stuck (foundation-test-13 and -14) are the same family: the `s0 make the check` room finished ("done", ok verdict) but nothing merged. Splitting did not cure a check that cannot run.
- Merged whole tasks cost about 215-1773 calls each. Merged stages cost about 413 calls each (3 713 calls over 9 merged stages, 30 rooms), but a stage is a fraction of a task.
- Size does not explain it: small whole tasks fail (foundation-test-12, 39 lines) and large ones merge (vicus-settings-59, 243 lines).
- Second-attempt control: only pie-js-29 is a clean up-front split, and it is the smallest, easiest task in the table (16 lines, 3 hours, 91 calls). It would probably have merged whole. The other two up-front splits (pie-js-30, kontrl-e2e-61) are slow: 16-21 h for stage 0 alone.

**Verdict: drop "split by default"; build a narrower rule. Confidence: medium that the default should not be built, low on the narrower rule.**
- Evidence against the default: whole tasks with an existing, runnable check merged 5 of 5. The 4 whole failures are tasks with no runnable check. There is no evidence that splitting small, checkable tasks helps (n = 3 up front, 1 clean case).
- Evidence for splitting after a failure: 0 of 7 whole, then 2 complete and 4 with some stage merged.
- Build instead: keep first dispatch whole when a check runs. Split when the scout finds no runnable check, and require the s0 check to run before any other stage is released. Also split after the first room that spends more than about 600 calls without a merge candidate (the operator did exactly this on vicus-prod-47 and pie-js-24-s15). Measure per task, git-derived.
- Prerequisite: make the merge truth come from git (or fix the `merged` flag) before any before/after measure, otherwise the metric reproduces the audit's artefact.

### #8: rate author routes by first-round review verdicts

**Method.**
- Rounds: `review_rounds_history` from `rigcore.common.parked.load_rows`, deduplicated by `at` (91 rows to 73 rounds). Only ok and changes are scored ("ok rate"). `diagnosis` and `no_verdict` are excluded; counting them as not-ok gives the same picture.
- Fair attribution: for each round, the successful gateway calls (callers `room`, `bridge-tier`, `bridge-room`, `subagent`, `bridge`; not `lead-review`) of that room between the previous review `at` and this `at`, grouped by served model. A round is attributed only when one model made at least 80 % of those calls. Rounds with no new author calls (re-reviews of an unchanged head) are dropped.
- Wilson 95 % intervals; Fisher exact for pairs; permutation test for heterogeneity.

**Coverage.**

| step | rounds |
|---|---|
| unique rounds | 73 |
| with author calls in the window | 53 |
| one model >= 60 % of calls | 42 |
| one model >= 80 % of calls | 27 (23 ok/changes) |
| one model >= 90 % of calls | 18 |

21 of the 53 windowed rounds (40 %) are mixed (< 80 % one model), and those are also the more often approved (15 of 21 ok).

**Per author model (>= 80 % attribution, ok vs changes).**

| author model (gateway) | n | ok | ok rate | Wilson 95 % |
|---|---|---|---|---|
| nemotron-3-super-120b (nim) | 14 | 1 | 7 % | 1-31 % |
| all other models together | 9 | 7 | 78 % | 45-94 % |
| of which: gemini-3.1-flash-lite | 2 | 2 | 100 % | 34-100 % |
| nemotron-3-nano-omni, nemotron-3-ultra | 2 each | 1 each | 50 % | 9-91 % |
| gemini-3.5-flash-lite, gpt-oss-20b, nemotron-ultra :free | 1 each | 1 | 100 % | 21-100 % |
| nemotron-super :free | 1 | 0 | 0 % | 0-79 % |

By reviewer independence (windowed rounds, any attribution): independent 10 of 24 ok (42 %, 24-61 %); lower-rated reviewer 9 of 13 (69 %, 42-87 %); no lane answered 3 of 5. For nemotron-super alone: independent 1/8, no-lane 0/2, lower-rated 0/2, same-model 0/1. Reviewer approval rates differ by model (kimi-k3 46 %, gemini-3.5-flash-lite 64 %, glm-5.3 20 %), but the heterogeneity is not significant (permutation p = 0.72, n = 62).

**Is the difference significant?**
- One contrast is: nemotron-super 1/14 against everyone else 7/9, Fisher p = 0.001. But those 14 rounds come from about 11 rooms, repeated rounds in one room are not independent, and the tasks are the hard no-check foundation and pf-03 tasks the code lane gets first. Route and task difficulty are confounded.
- No other pair is distinguishable: every other model has n <= 2 (intervals 9-91 % and wider). The audit's 10-48 % range comes from labels (7 of 27 matched), double-counted rows, and n of 10-55.
- Reviews are 91 verdict rows against 10 merges; an ok verdict is only weakly tied to a merge (pie-js-30 s0 has 5 ok verdicts and no merge).

**Would ranking by this beat the current lane order?** Not on this data. It could only demote one route (nemotron-super, upper bound 31 %). It cannot rank the rest. Replacing the external rating as the quality term would be ranking on n of 1-2 per model.

**Verdict: build differently; do not rank. Confidence: medium that the rank-by-verdict term should not be built now, low on the demotion rule.**
1. First fix attribution: record, in `review_rounds_history`, the served-model share of the turns since the last review (from gateway metadata `room`/`task`), instead of the lane-head label. Today's `author_model` is wrong in 20 of 27 clean rounds.
2. Then add a guard, not a rank: demote a route from a lane head when its first-round ok rate has Wilson upper bound < 35 % over at least 10 rounds in at least 6 distinct rooms, stratified by whether the task has a runnable check. Nemotron-super meets the first two conditions now; the stratification must be checked before acting.
3. Revisit ranking only when a model has >= 30 attributed rounds; at the current volume (about 60 scored rounds in two weeks) that is months away for most models.

### Caveats common to both

- Cohort is small (19 tasks, 62 scored rounds); both answers are directional.
- Several merges were made by the operator through integration branches, so "merged" is rig plus operator work. The `file: ... merged` commit text does not say which.
- Review rounds per task come from records, which exist only for some rooms.
- Wall-clock for split tasks that are still open is not shown.
