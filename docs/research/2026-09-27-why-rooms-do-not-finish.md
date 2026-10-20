# Why rooms do not reach a finished, merged state

Measured 2026-09-27, read-only, over devtools LXC 109 (`192.168.1.232`): the panel API
(`GET /api/dash/rooms`), the bridge's own source (`/opt/stacks/oh-telegram/bridge.py`, 18 394 lines,
read via `docker exec oh-telegram`), `goal-watch.py` (`/data/tools/goal-watch.py`, run from inside the
same container so its own `oh_get`/`oh_post` helpers could be reused against the real canvas API),
the run-snapshot files (`/opt/stacks/oh-telegram/data/run-snapshots/{*.goal.json,cards/*.json,
archive/*}`), the review verdict directory (`data/reviews/*.decision.result`), the bridge's
`state.json` (`bindings`, `rooms`, `stage_by_conv`, `commit_guard`, …), and each live room's own
`base_state.json` under `/root/.openhands-canvas/agent-canvas/conversations/<flat-cid>/` and its
current `agent-profiles/*.json`.

## What "every room in 14 days" actually means here

`GET /api/dash/rooms` returns **only conversations canvas still holds** - 15 on the day measured
("the canvas holds 15 conversation(s): 1 loose, 14 work"). It is not a history endpoint. The
`run-snapshots` directory keeps one durable record per room that ever got a real goal
(`<cid>.goal.json`) plus a verdict card (`cards/<cid>.json`) once a review happened; both survive after
canvas forgets the conversation. Combining the two gives **25 distinct rooms** with usable evidence,
of which **15 still have live telemetry** (calls, tokens, model, queue) from the dash; the other 10 exist
only as a card with no calls/tokens/model recorded - canvas had already dropped them by the time this was
measured. `archive/*.goal.json` (14 files) is **not** a 14-day window: every file in it is older than
2026-09-13, so nothing aged into the archive during the period asked about. **This is the first gap**:
there is no durable log of rooms that ran and were fully cleaned up before this measurement without
leaving a card: the true population over 14 days is *at least* 25, and the true count of "error"/"silently
abandoned" rooms below the 25 is undercounted by however many left neither a goal file nor a card.

## 1. Outcome distribution (the 15 rooms with live telemetry)

| outcome | rooms | calls (sum) | prompt tokens (sum) | notes |
|---|---:|---:|---:|---|
| merged | 4 | 695 | 34 225 080 | 3 of 4 are the CRLF-drift tasks (`27f165cf`, `726380ef`, `b93d37ef`); only `0b043ca4` (pie-js-19) is a real feature merge |
| finished, not merged - review gate never closed | 8 | 2 159 | 96 239 602 | every one: green tests, a review that asked for changes or returned no verdict, and no further round |
| paused mid-fix | 1 | 229 | 14 058 995 | `dd27b3bd` vicus-web-50 |
| still running | 1 | 385 | 21 104 765 | `af4b7d15` pie-js-12, 65.6 h old |
| reviewer, never started | 1 | 0 | 0 | `654d1087`, reviewer of `3fb8ede1` |
| **error (terminal `fail_code`)** | **0** | - | - | none of the 15 live rooms carries a `fail_code` right now |

`fail_code` being empty everywhere does **not** mean rooms run clean. Reading each room's own event
stream (below) turns up frequent *transient* provider errors that get silently retried mid-room and
never surface as a dashboard `fail_code`: `MaxIterationsReached` ×1, `LLMRateLimitError`,
`LLMBadRequestError`, `LLMServiceUnavailableError`, `NoCondensationAvailableException`. The panel's own
"error" column undercounts the true error rate because it only shows the *last* unrecovered one.

The single largest bucket by far is **finished, not merged because the review gate never closed**: 8 of
15 rooms (53%), 2.16M calls of… no - 2 159 calls, 96.2M prompt tokens. Per-room: `merge_why` is always
one of "рев'ю просило правки (кіл: N) і схвалення не давало" (review asked for changes, round N, and
never approved) or "рев'ю завершилось без вердикту (кіл: N)" (review ended with no verdict at all).
Round counts: `0c6429f5`=4, `decbf9ea`=3, `1e162f29`=review never passed at all, `16e641ba`=2 (no
verdict), `ea78bf37`=4, `15b65f2a`=1 (blocker+major), `3fb8ede1`=1 (major), and - a genuine outlier -
`964ba9db` (jqfsm-01, a CRLF-drift task) at **review_rounds = 333**, `merge_why`: "review ended with no
verdict (round: 333) - this is not a refusal, just an empty response." Three hundred and thirty-three
review attempts that each came back empty is a defect in the review machinery itself, not in the task
room; **this and the whole review→fix→re-review path are explicitly out of scope for new tasks here**
(already being worked by others) - it is reported because it is by volume the single biggest reason
rooms do not reach "merged," and any reader of this file should know the 53% figure above is mostly this
one mechanism, not the four causes below.

## 2. Context and the condenser

The condenser fix from `rig-canvas-40` (`docs/TASKS/done/rig-canvas-40-...md`, closed 2026-09-13) is
**still holding two weeks later**. All four agent profiles on disk right now
(`/root/.openhands-canvas/agent-profiles/{default,backend,frontend,lite}.json`) carry
`{max_size: 320, max_tokens: 70000, keep_first: 6, minimum_progress: 0.3, condenser_kind:
llm_summarizing}`, and the live room `af4b7d15`'s own `base_state.json` shows its *actual* running
condenser matches exactly. No new drift task is warranted.

Condensation fired for every big room sampled: `af4b7d15` 13 times in 396 actions, `0c6429f5` 41 times
in 535, `1e162f29` 8 times in 460, `0b043ca4` 17 times in 613, `ea78bf37` 5 times in 264, `16e641ba` 9
times in 269. Peak prompt size per call, read straight out of each room's `stats.usage_to_metrics`
(the real per-turn token count, not the dashboard's cumulative sum):

| room | peak prompt (tokens) | at call # of | context window | condenser max_tokens |
|---|---:|---:|---:|---:|
| `af4b7d15` | 57 338 | 37 / 89 | 1 048 576 | 70 000 |
| `0c6429f5` | 58 574 | 29 / 78 | 262 144 | 70 000 |
| `1e162f29` | 83 266 | 396 / 461 | 131 072 | 70 000 |
| `dd27b3bd` | 58 299 | 69 / 200 | 200 000 | 70 000 |
| `0b043ca4` | **284 249** | 205 / 471 | **262 144** | 70 000 |

For four of five rooms the saw-tooth from `rig-canvas-40` reproduces cleanly: climb to ~55-58k,
condense, drop to ~30k, repeat. `0b043ca4` breaks the pattern **twice**: at call 175 the recorded
prompt is 253 058 tokens and at call 205 it is 284 249 - both single-call spikes roughly 4x the
condenser's own 70 000-token trigger and **8.4% past the model's 262 144-token context window itself**
- immediately followed by a normal ~30-36k value the next call. This is not the condenser failing to
fire (it fires on schedule every ~15-20 calls throughout the rest of the run); it is one tool
observation landing in context large enough, by itself, to blow past the ceiling in a single step,
before the condenser gets a chance to act on it. The room survived it (the provider evidently accepted
or truncated the request), but nothing here guarantees that on every model. See task 3 below.

No room in the sample shows a hard, unrecovered context-limit failure - the two `0b043ca4` spikes are the
closest thing to "hit the limit," and both were survived.

## 3. Steps: MaxIterationsReached and what the big rooms spend calls on

`max_iterations` read from each room's own `base_state.json` is **300** for every room checked
(`af4b7d15`, `0c6429f5`, `1e162f29`, `0b043ca4`, `dd27b3bd`) - not the bridge's `GOAL_ITERATIONS=200`
default, which only applies to goals the bridge itself pushes; panel-dispatched rooms get 300 from the
server side. `af4b7d15` (pie-js-12) has already made **385** main-agent calls - past its own 300-step
ceiling - and its event stream carries exactly one `MaxIterationsReached` `ConversationErrorEvent`
partway through. The panel already has a human-facing path for this (`review-server`'s "a room that
runs out of steps can be given more": a card with requeue/abandon buttons) - so this is not an
unhandled dead end. But nothing re-checks the room afterward: `af4b7d15` is still `running` **65.6
hours** after it was dispatched, has made 385 calls across 1 409 events (its own `HANDOVER_EVENTS`
threshold is 1 200, already exceeded), burned **21.1M prompt tokens**, and the bridge's hand-over logic
(`maybe_auto_handover()`) only ever triggers when `execution_status` is `finished` or `error` - never
while it is `running`. A room that got "given more" after `MaxIterationsReached` and kept going has no
second ceiling at all. See task 2.

Tool-call classification for the six rooms named in the task (event streams pulled directly via the
canvas API, paginated correctly through `next_page_id` - an `offset`-based first attempt silently
returned the same page repeatedly and had to be discarded):

| room | project | actions | `view` (read, no edit) | `view` share of all actions | most-touched single file |
|---|---|---:|---:|---:|---|
| `0c6429f5` | pie-js-15 | 535 | 278 | 52.0% | `overlays.ts` touched 125× |
| `af4b7d15` | pie-js-12 | 396 | 179 | 45.2% | `editor.ts`/`document.ts` 22× each |
| `ea78bf37` | pie-js-18 | 264 | 88 | 33.3% | `pie-editor.ts` 38× |
| `0b043ca4` | pie-js-19 | 613 | 180 | 29.4% | `styles.ts` 154× |
| `16e641ba` | kontrl-tariff-34 | 269 | 40 | 14.9% | `en.json` locale 7× |
| `1e162f29` | @foundation-test-11 | 460 | 62 | 13.5% | `LoginFunnelTest.php` 10× |

In every one of the six, **80-98% of all `FileEditorAction` calls are plain `view`** (re-reads with no
edit) rather than `create`/`str_replace`; only `0b043ca4` does substantial real editing (231
file-editor calls, 53 of them `str_replace`). The rest of the steps are `TerminalAction` runs, and
those repeat too: `0c6429f5` ran `git status --porcelain` 4+13=17 times and the same `npx vitest run
packages/core...` 9 times; `af4b7d15` ran the same `npm test` invocation 9 times and `npx vitest run
packages/core` 9 times; `0b043ca4` ran `df -h /workspace` **10 times** and `npm install` 12 times in
the same tree. The `df -h` repetition matches a real cause found in `0c6429f5`'s card: its preview build
failed with `write ... no space left on device` on the demo host (`192.168.1.247`) - the room (in a
sibling pie-js task) was independently discovering and re-checking the same disk exhaustion by hand,
call after call, because nothing told it the number once. See task 1 (re-reads) and note on disk space
below (not filed - it is a demo-host capacity problem, not a rig-code defect, and outside this
measurement's remit to fix).

## 4. The review loop, and the `fix` action path

Traced end to end in `bridge.py` for the four named rooms (`dd27b3bd`, `decbf9ea`, `0c6429f5`,
`ea78bf37`) plus `964ba9db`:

- Pressing "give defects to the task" (`rvfix:` / action `"fix"`) calls `deliver_review(cid, branch,
  note)` (line 13468), which writes `data/reviews/<cid>.json` - it does **not** touch the conversation
  directly.
- A separate poll, `take_reviews()` (line 8796), picks that file up, appends the findings to the room's
  stored `objective`, and calls `set_goal(cid, fresh, iterations=30)` (line ~8850) - a **real** new goal
  with a **30**-iteration budget (a sixth of the room's normal 300), specifically smaller "so the fixes
  land before the next thing is asked of it" per the code's own comment history.
- For `dd27b3bd` this worked exactly as designed: the card action fired at `13:42:32Z`
  (2026-09-24), `state.json`'s `rooms` record shows it `adopted` at `13:42:49Z` and last active at
  `14:51:04Z` (`why: "running"`) - roughly 68 minutes of real work against 5 findings (1 blocker, 3
  major, 1 minor: `ApplicationController` never extended by a route, no SSR e2e test, a missing
  attribute, no route grouping, no compose service).
- After that the record goes quiet. `state.json`'s `stuck_nudges`, `escalations` and `finish_pushes`
  dicts have **no entry** for `dd27b3bd` three days later. `goal-watch.py` explains why by its own
  comment at line 356: *"Без «paused»: пауза означає, що ніхто не працює, а не що робота йде"* (without
  paused: pause means nobody is working, not that work is happening) - the watcher's status branch
  explicitly skips `paused` rooms for anything except branch bookkeeping (review/merge questions); it
  never calls anything that would resume execution. `dd27b3bd` is a `room` bound in `state.json`
  ("adopted", has a title, has `last_ts`) but its dashboard `status` is now `paused` and nothing in the
  bridge's watch loop treats "a paused room that was mid-fix" as different from "a paused room a person
  is looking at." It has sat there for **3 days** since the fix was delivered.
- `0c6429f5` shows the same shape from the other side: after round 2 (`minors` action, "handed 5 items
  to sort out"), the merge attempt at `13:41` refused for an unrelated reason first - **the main
  checkout had uncommitted changes** (`M docs/TASKS/pie-js-15-...`, `?? packages/element/src/pie-
  editor.ts.ba`) - and the card told the room to clean it up itself; round 4 then closed with "review
  asked for changes and approval was never given," and the record ends there, refused, at `19:09:29Z`
  on 2026-09-24 with the note "there won't be a verdict on its own - either give the branch a commit, or
  override the verdict."

**This entire path - the fix delivery, the reduced-iteration re-run, what happens (or doesn't) after it,
and the review-round mechanics - is the "automatic review-to-fix loop" that is already being handled
elsewhere. No task is filed against it here**, per the brief. It is reported in this much detail only
because it is measurably the largest single blocker to "merged" (Section 1), and because the specific
gap found - `goal-watch.py` never resumes a `paused` room regardless of *why* it paused - sits right at
the boundary of that excluded area; whoever owns the fix loop should know a room that pauses mid-fix
gets no second look from anything.

## 5. Model and lane

Every dash row's `queue` (the LiteLLM alias, not a code-review designation - `code`/`reasoning`/
`plan`/`review` are just deployment groups) and `model`:

| room | model | queue | refusals | calls |
|---|---|---|---:|---:|
| `1e162f29` | `gemini/gemini-3.5-flash-lite` | review | **113** | 570 |
| `decbf9ea` | `gemini/gemini-3.5-flash-lite` | review | **64** | 228 |
| `964ba9db` | `gemini/gemini-3.5-flash-lite` | review | 5 | 253 |
| `15b65f2a`/`27f165cf`/`726380ef`/`3fb8ede1`/`ea78bf37` | `gemini/gemini-3.5-flash-lite` | review | 0 | (small-to-medium) |
| `af4b7d15` | `openrouter/openrouter/free` | reasoning | 4 | 385 |
| `0c6429f5` | `openrouter/openrouter/free` | reasoning | 1 | 532 |
| `b93d37ef` | `openrouter/openrouter/free` | reasoning | 0 | 29 |
| `16e641ba` | `openrouter/openrouter/free` | reasoning | 1 | 272 |
| `dd27b3bd` | `openrouter/openrouter/free` | plan | 0 | 229 |
| `0b043ca4` | (blank in dash) | code | 1 | 621 |

`refusals` is a gateway-tracked count (`review-server`'s daily-activity pull, "spend, tokens, successes
and refusals together" per its own source comment) - it is **not** the same as the
`ConversationErrorEvent` codes read from the room's own event stream: `decbf9ea`'s event stream shows
only 7 explicit LLM errors (3 `LLMBadRequestError`, 4 `LLMRateLimitError`) despite 64 gateway-tracked
refusals, meaning most of those 64 never surface inside the room as a visible error at all - the model
answers with a refusal message and the loop just continues. It is not the model in general: five other
rooms on the exact same `gemini/gemini-3.5-flash-lite` + `review` queue combination show **zero**
refusals. The two outliers share a domain, not a model: `1e162f29`'s most-touched files are
`LoginFunnelTest.php`, `PasswordResetFunnelTest.php`, `RegisterFunnelTest.php`, `LogoutFunnelTest.php`,
`LoginController.php` (auth); `decbf9ea`'s are `TariffOrdersController.php`,
`TariffCheckoutContractTest.php`, `tariff-orders/Index.vue` (checkout/payment). Both domains plausibly
read as sensitive to a safety-tuned small model. See task 4.

One improvement since `rig-canvas-40` (measured 2026-09-13): that task found `cache_read_tokens` at
**zero** across 35 873 spend rows ("prompt caching is inert"). It no longer is - every room in the
table above with meaningful call counts now shows real `cache_read` tokens (`af4b7d15`: 9 010 448;
`0b043ca4`: 7 736 832; `ea78bf37`: 8 970 624). Not re-measured against the gateway's own
`supports_prompt_caching` flags in this pass, so the mechanism is not fully re-verified, but the
symptom it caused is gone.

## Ranked causes, by rooms affected in this sample

1. **The review gate never closing** (8/15 finished rooms, 53%) - excluded from task-filing (owned
   elsewhere); described above.
2. **Repeated, non-mutating `view` re-reads of files already read** - 13.5-52% of all actions in every
   one of 6 rooms sampled, up to 96.5% of a room's `FileEditorAction` calls specifically. Task 1.
3. **A `running` room has no ceiling once it is given more steps past `MaxIterationsReached`** -
   demonstrated on 1 room (`af4b7d15`, the largest one measured) but the mechanism (hand-over only
   checks `finished`/`error`) applies to every room by construction. Task 2.
4. **A single tool observation can push one call's prompt past the model's own context window** -
   demonstrated twice in 1 room (`0b043ca4`), survived both times, but nothing bounds it. Task 3.
5. **A refusal streak on one deployment is retried on the same deployment rather than failed over** -
   demonstrated in 2/15 rooms (13.3%), each losing 64-113 calls to it. Task 4.
6. **A paused room is never revisited by the watchdog, mid-fix or otherwise** (`dd27b3bd`, 3 days
   idle) - sits at the boundary of the excluded review-loop area; mentioned, not filed.
7. **CRLF drift and its cascading merge refusals** - out of scope per the brief; visible in this sample
   only as the three CRLF-drift rooms in the "merged" bucket and the 333-round outlier `964ba9db`.

## Gaps in this measurement

- No durable log exists for rooms that ran to completion (or died) and left neither a `.goal.json` nor
  a review card before this measurement; the 25-room population is a lower bound, not a census.
- `fail_code` is empty for all 15 live rooms; whatever "error" outcomes exist in the true 14-day window
  are not visible through the dashboard's own field and had to be reconstructed from each room's raw
  event stream, which was only done for the 6 rooms named in the task plus `decbf9ea`. The other ~9
  cards-only rooms were not event-classified (no live conversation left to query).
  - No gateway-side log (LiteLLM at 192.168.1.162) was reached, per the brief; the 78%-`RateLimitError`
  figure from `rig-canvas-40` was not re-measured this pass and is not repeated as current.
