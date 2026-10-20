# The ladder of a rejected task (2026-10-12)

Owner decision, binding: (1) the first attempt runs on the code lane (fast); (2) after the review rejects the work (a counted `changes`
verdict) the next attempt - the fix round or its heir - runs on the `strong` lane, slow or not, with a longer timeout; (3) if the strong
attempt is rejected too, the task is split into stages (s0 "make the check" + steps, the existing splitter) and the work goes on on the
stages; (4) only then is it parked for the owner. Plus: the splitter must catch large tasks before the first dispatch. Universal: lanes by
role, no provider or model names. Code read at `installed` (`f4ac6b4f` (archive: «file: VM 105 reset - the host's own memory headroom at the time») line); live records read on 109, read-only.

## 1. Where the lane of an attempt is decided today

| attempt | decided in | rule before this change |
|---|---|---|
| first room of a task | `review-server` `attempt_lane` -> `ladder.first_rung/first_lane` | the scout's `lane:`, else `strong` for a task "evidently large" (declared size, 4+ files, 800+ lines), else the AGENT PROFILE's own lane (`plan` for pf-04 - not `code`) |
| fix round / heir of a rejected room | `reviewer.auto_fix_round` -> `lanes.rotate_worker` -> `ladder.pick_lane` | the lane changes every `FAILED_ROUNDS_PER_SWITCH = 2` failed rounds: own -> `strong` -> `last-chance`; a lane is dropped after `MODEL_FAIL_LIMIT = 2` failures |
| heir | `dispatch.room_spec` -> `ladder.heir_lane`; `handover._hand_over` switches to `rotate_worker`'s lane | the predecessor's lane |
| a new room of a rejected task | `review-server` `attempt_lane` -> `ladder.reached_lane/start_lane` | the rung the earlier room reached, never below it |
| client timeout | `dispatch.sdk_llm_patience` | one constant, `SDK_LLM_TIMEOUT = 270` s, for every lane |

## 2. What happened to pf-04 and foundation-i18n-15 (live goal records)

**pf-04** (rooms ef4b95e9 and its heir 6fa7fc88; `model_failures {plan: 2}`, `model_switches plan -> strong` at 08:50):
- R1 (reviewer on `strong`; author lane `plan`, model ling-3.1-flash) rejected with 1 blocker + 3 majors. Fix round 1 stayed on `plan`:
  `failed = 1`, `1 // 2 = 0`, rung 0. Author of round 2's work: gemini-3.5-flash-lite, again on `plan`.
- R2 rejected again (2 blockers). Only now `failed = 2` -> rung 1: `rotate_worker` switched to `strong` and a clean-round heir 6fa7fc88 ran
  the fix on `strong` (round 2, 49 calls, new head f18db42f, finished 09:19).
- That strong round was never judged, and the fix budget was NOT the cause (`start_reviewer` is not gated by it). At 09:20 goal-watch
  tried to start the reviewer and the journal says `межа: кімната не стартує: лейни зайняті: 3 з 3`, then `рев'ювера не створив, питаю без
  нього`; it asked the merge question and settled head f18db42f. Nothing reviews a settled head. So "no move to the strong lane" is half
  true: the move came a full round late, and its result was never read - a reviewer that cannot start because the lanes are full was
  treated as a reviewer that was refused (fixed: `dispatch.NO_PLACE`, `review_no_place`, goal-watch retries; `review-unsettle` repairs pf-04).
- The size rules never fired: 3 acceptance clauses, 2 areas (`StripeGateway`, `TariffsController`), no backticked source file, no `check:`.
  The scout planned it small/medium, so it was dispatched whole.

**foundation-i18n-15** (rooms 1b878ff1 on `code`, 0c453112 and 7bdf6009 on `strong`; strong failed once, `MODEL_FAIL_LIMIT` 2 allowed a
second strong attempt):
- It was dispatched on `strong` BECAUSE it looked large (`first_rung`), and then nothing above `strong` existed but `last-chance`.
- 0c453112: 4 review rounds, 890 calls, `MaxIterationsReached`; 7bdf6009: 7 review rounds, 479 calls. Four numbered steps in the body, two
  apps, a two-part acceptance: the splitter's `estimate` counts only named source files that exist, a size marker and earlier failures.

## 3. The state machine (per task; the state is the goal record, carried to heirs)

```
        counted rejection                counted rejection              no stages yet            the stage's own ladder
 code ------------------> strong ------------------------> split ---------------------> stages ---------------------> park
 (first attempt)   (next attempt, longer timeout)   (ladder.next_step -> the splitter)   (s0, s1.. each climbs code -> strong)   (owner)
 a STAGE:  code --> strong --> last-chance (ONE attempt, only if money allows today) --> park;   no money / refused / rejected: park at once
```
- **Rejection that counts:** a landed review round with verdict `changes` and findings (`land_review_round` -> `auto_fix_round`). Not counted:
  a void round (`VERDICT_NONE`, empty `diagnosis`), a round whose branch head did not move (`settle_fix_round` refunds it), hygiene, regression
  or validate notes (`fixbudget` side counters). A finding an earlier round already raised adds one more failed round (`repeat_escalations`).
- **Credit:** each failed round is credited to the lane the room is on (`ladder.credit_failures`); a lane that failed the task once is never
  given it again (`MODEL_FAIL_LIMIT = 1`); `FAILED_ROUNDS_PER_SWITCH = 1`. `ladder.next_step(ladder, failures, failed, usable, task)` is the
  ONE place that answers `{rung, lane, why}`; `rotate_worker` only switches, records `ladder_state` and says `stay/switched/switch_failed/wait/split/park`.
- **code -> strong:** the first counted rejection. The ladder of a whole task is `[own, strong]`; it never has a pay-as-you-go lane.
- **strong -> last-chance (a STAGE only; owner, 2026-10-12):** a stage's ladder is `[own, strong, last-chance]` (`build_ladder(..., stage=True)`).
  After code and strong both rejected it, the next attempt is its one money attempt, within the existing money rules: `lanes.last_chance_money`
  (the lane is listed and working, and its deployments' daily USD ceiling - `budget_state` - is not spent), and at call time the gateway's own gates
  (the rung key's `usd_day` cap, the paid purse's daily ration and pacing in `quota_gate`). If today's money is gone, `next_step` parks the stage at
  once and says why; if the gateway refuses the switch, `rotate_worker` parks it instead of re-sending on the lane that failed. A lane that failed
  a task once never gets it again, so a stage has at most one money attempt ever, and a rejected one parks. The attempt's spend rows carry the
  rungs walked (`ladder.rung_label`). A whole task never goes to `last-chance`: after `strong` it is split.
- **strong -> split:** a counted rejection while every lane has failed. `lanes.end_ladder` writes `ladder_state.rung = split` and tells the card;
  no round is sent. A task that STARTED on `strong` goes to `split` on its first counted rejection.
- **split:** `rig-autodispatch` reads `parked.ladder_end` (newest own-reviewed room of the task), sends the task to the scout with
  `force_large` (route `large`, stage 0 "make the check" when the task has no check) and the splitter with the rejected findings as `extra`.
  The parent gets `blocked_on: split into ...`; no new room opens on it, and `rejected_hold` does not park it first.
- **park:** `is_stage(task)` (an id `...-sN-...`) never splits again: `end_ladder` writes the park (`kind ladder`, `task_parked`), the dispatcher
  holds it until the owner dates `cleared_on`. A split the rules or the model could not trust ends as `wants a split by a person`: also the owner.
- **The strong lane is down** (not listed, cooling off): not a failure of the task, and not a reason to split. `next_step` returns the rung with
  `lane ""`; `rotate_worker` answers `wait` when the room's own lane already failed (it always has, at the first rejection): NOTHING is sent
  on the failed lane and no budget round is spent. `sweeps.stale_changes_candidates` asks again hourly (a waiting row is a candidate;
  a `split`/`park` row never is).
- **The ladder is decided on every counted rejection, also when the fix budget is spent**: `auto_fix_round` records `next_step` without
  switching (`rotate_worker(record_only=True)`) and calls `end_ladder`, so a strong attempt that was the last budgeted round still reaches
  `split`. `ladder.reached_lane` answers `split` when every lane on the record failed, and a new room then starts on the highest rung on
  record, never back on `code`. `ladder_state.told` survives a re-decision of the same end, so the card is told once.

## 4. Timeout of the strong rung

`gateway.lane_timeout(lane)` -> `ladder.rung_timeout(rows, lane, base)`: `1.5 x max(the slowest measured head, the longest link timeout)` of the
lane, rounded up to 30 s (so the SDK registry id is stable). A call may land on any link of the chain, so the link limits count. The head's
latency is `p90` - `model-plan --adapt` writes only `p90` into `model_info.adapt` (a `p95` is used if one ever appears) - and the link limit is
`litellm_params.timeout`. Never below `SDK_LLM_TIMEOUT` (270 s), never above 900 s. On the live data of 2026-10-12 (slowest strong head p90 142.8 s,
longest link 240 s) the answer is 360 s; the earlier rule (1.5 x head p90) gave 214 s, clamped to 270 - the same as today. It is computed once
per switch and applied in `switch_profile` (every switch onto `strong`, including an heir's) and to a room created on it
(`sdk_llm_patience(lane)`); the SDK keeps the first LLM per `usage_id`, so the id carries the timeout.

## 5. Sizing before the first dispatch

`split.size_signals(text, files)`, all from the task file: acceptance clauses (`(1)..(n)`, else `;`-parts) or numbered steps, whichever is more;
areas (top two directory levels of the named source files + code identifiers like `StripeGateway::`); estimated diff = 80 lines per clause +
40 per area beyond the first. Clauses are the acceptance clauses, or the TOP-LEVEL numbered lines under a steps-like heading ("Steps", "The
shape ...", "Plan"), never an evidence list, a log of what landed, or a sub-step. At 250 or more (`LARGE_DIFF_LINES`) the task would be large.
**Shipped in log-only mode** (`SIZE_SPLIT`, default `log`): `split.estimate` returns `size_log` and `scout.run_scout` records `size`
(`would_split`), the dispatcher keeps them in `state["size_log"]` / `state["scout"][task]["size"]`, and nothing is split by size. The
threshold is to be set from about 20 dispatched tasks that have both an estimate and a measured branch diff (pf-04: 280 estimated, 261 written
- one point is not a calibration); then `SIZE_SPLIT=on` in the dispatcher's environment makes `estimate`/`scout.route` act on it. A stage is
never sized. `first_rung` no longer starts a large task on `strong`, and it overrides the agent profile's own lane (pf-04's profile was
`plan`) for every task room: the first attempt is on `code`, which is the owner's intent.

## 6. A task already mid-ladder

No script. `ladder.state_of(row)` reads a record under the new rules: `ladder_state` when present, else `model_ladder` (pay-as-you-go lanes
dropped) + `model_failures` + review rounds through `next_step`. `rotate_worker` re-derives the ladder from the room's own lane every time,
so the next rejection of an old record lands on the new rungs. An approved room has no state (`review_ok`), and only `changes` rounds count.
Under the new rules: pf-04 (6fa7fc88: `plan` failed 2, `strong` not yet) reads `strong`; its strong head f18db42f was settled unreviewed,
so at install run `review-unsettle 6fa7fc88 --apply` once (idempotent, dry run by default): goal-watch then starts the review, and a
rejection reads `split`. foundation-i18n-15: its newest reviewed room 7bdf6009 was APPROVED (`review_ok`), so `parked.ladder_end` reads
nothing for it; only the panel's per-room view of the rejected rooms says `split`. Not done: anchoring `is_stage` to the splitter's file
naming (an id like `x-s3-upload` would be read as a stage and parked instead of split).
