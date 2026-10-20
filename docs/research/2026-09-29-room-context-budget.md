# Where a room's per-step prompt tokens go, and what an A/B on compression would look like

> **Correction, 2026-10-04** (`rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window`). Two
> statements below are wrong.
> 1. The condenser has its own LLM. Live `base_state.json` keeps a separate `condenser` usage (room
>    `819c0fc8`: 3 calls, the first 6,457 prompt tokens), and the 2026-10-03 review read its LLM as
>    `litellm_proxy/plan`.
> 2. The fixed part of a request is not only the system prompt and the tool schemas. `dynamic_context`
>    (always-on skills, the skill list, memory, the suffix, secrets) and the keyword-triggered skills
>    attached to the first message (`extended_content`) ride on every request too. Counted with
>    o200k_base by `rig/prefix-measure.py`, room `3c1bfa24` carried 41,331 tokens before its first step:
>    system prompt 3,568, 56 tool schemas 13,493, `dynamic_context` 12,212, brief 2,835, keyword skills
>    9,223.

Measurement only, against `origin/main` (worktree already matched — `git fetch` was a no-op on the
files this pass reads). Written for `docs/TASKS/proposed/rig-canvas-2026-09-29-a-room-resends-sixteen-
million-tokens-per-fix-round.md`. Live reads only: `curl` against the canvas API on 109, `psql` against
LiteLLM's own Postgres on 104 (credential read from `/etc/litellm/.env`, never printed — see the note in
that task file about one command in this pass that printed it by mistake, and what was done about it),
and the raw event JSON files under `/root/.openhands-canvas/agent-canvas/conversations/<cid>/events/` on
109. No live setting or hook was changed in this pass; the one model call made (Phase 3) was a read-only
comparison against a free lane, using data already on disk, and cost 3,064 prompt / 161 completion tokens
on `snippet` (`codestral-latest`, `input_cost_per_token: 0`).

## Phase 1a — the condenser actually in use

`GET /api/settings` on the canvas (109, `:8000`) reports:

```
condenser: {enabled: true, max_size: 320, condenser_kind: "llm_summarizing", max_tokens: 70000,
            keep_first: 6, minimum_progress: 0.3, hard_context_reset_max_retries: 5,
            hard_context_reset_context_scaling: 0.8}
```

This is `OpenHands`' `LLMSummarizingCondenser`. Two facts about it that the rest of this doc leans on:

- **It has no separate LLM.** Nothing in `/api/settings`, `/api/agent-profiles/<name>`, or
  `rig/condenser-lives-on-the-agent-profile.py` (the patch that put this exact block onto all four
  profiles on 2026-09-13, after a regression let `default` drift to the SDK's stock 240-event/no-token
  trigger) carries a condenser-specific `llm` field. When it fires, it calls **the room's own agent LLM**
  — whichever lane the room's agent profile points at (`litellm_proxy/code` or `litellm_proxy/reasoning`
  in the three rooms below, both served by `nvidia_nim`, `input_cost_per_token: 0`). So the condenser is
  not on a paid lane today, but it is also not on a *cheap or fast* lane by design — it inherits whatever
  the main loop uses, dollar for dollar, request for request. Any design that wants the condenser
  specifically on `snippet`/`fast`/`bulk` cannot do it by reconfiguring this condenser; the schema has no
  knob for it (see Phase 2/4).
- **The condenser lives on the *agent profile*, not on `agent_settings`.** `/api/agent-profiles` lists
  four profiles (`default`, `backend`, `frontend`, `lite`), each with its own `condenser` block (proven by
  `condenser-lives-on-the-agent-profile.py`'s own 2026-09-13 measurement: profile `default` had drifted to
  `max_size 240, keep_first 2, minimum_progress 0.1, max_tokens null` while `agent_settings`/`settings.json`
  still reported the intended 320/70000/6/0.3 — the server built the room from the *profile*, and the
  profile had silently regressed). `review-server`'s `dispatch_agent_profile(project)` (see
  `rig/a-task-chooses-its-own-agent-profile.py`) already routes every `components/*` and `libs/*` project,
  pie-js included, to the **`frontend`** profile, and `kontrl`/`vicus` to **`default`** — by project, at
  create time, with no `bridge.py`/`review-server` change needed to *read* that routing (it is already
  live). This matters directly for Phase 4.

## Phase 1b — three long rooms, gateway-side (ground truth for prompt tokens)

Rooms, from `LiteLLM_SpendLogs.metadata->>'user_api_key_alias'` (the per-room key alias
`room-<cid8>-<task-slug>`), joined to the full conversation id via
`metadata->'spend_logs_metadata'->>'room'`:

| room (cid8) | task | calls | sum prompt tok | sum completion tok | p50 prompt | p90 prompt | p99 prompt | max (one call) | first call | last call |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| `aa43442d` | kontrl-tariff-34-benefits-not-editable | 423 | 33,252,252 | 107,256 | 63,506 | 156,682 | 230,479 | 253,261 | 2026-09-28 21:34 | 2026-09-29 10:50 |
| `5ea30d19` | pie-js-12-s1-history-serialize | 304 | 18,863,906 | 82,594 | 63,716 | 76,595 | 80,180 | 229,344 | 2026-09-28 23:36 | 2026-09-29 01:35 |
| `479478ed` | vicus-prod-47-no-checkout | 911 | 62,367,717 | 143,574 | 63,809 | 76,188 | 239,676 | 569,603 | 2026-09-28 00:11 | 2026-09-29 02:08 |
| **total** | | **1,638** | **114,483,875** | **333,424** | | | | | | |

The task brief's "~16M prompt tokens" for "an escalated fix round" undercounts the total by roughly 7x —
that figure was evidently an early estimate; the full gateway ledger for these three rooms' entire
lifetime (not one round) is 114.5M prompt tokens. **`aa43442d` is itself the concrete "escalated fix
round"**: its goal record (`/opt/stacks/oh-telegram/data/run-snapshots/aa43442d-....goal.json`) shows the
agent self-reported green (`agent_test_green: true`) while the gate's own re-run found
`2 failed, 432 passed`, a merge was asked and declined (`merge_asked_key: "...:no"`), and the room's own
`objective` field (Ukrainian) reads "Review looked at this branch and is asking for corrections. This is
not a new task — the same one, plus: ...". That one re-work round alone cost 33.25M prompt tokens across
423 calls — worse than the original ~16M estimate for what looks like the same failure shape.

**Distribution matters more than the mean.** p50 (~63-64k) sits right at the condenser's own 70k trigger
in all three rooms — i.e. the *typical* call is already near the threshold the condenser is supposed to
keep things under. p90/p99/max blow far past it: `aa43442d` sent 52 of 423 calls (12%) over 150k tokens,
one call at 253,261; `479478ed` sent one call at **569,603** tokens — more than the 131,072
`max_input_tokens` any single `nvidia_nim` deployment behind these lanes actually advertises for a single
model, i.e. that call was already destined to fail or fall over to a bigger-context fallback before the
condenser got anywhere near it. This is the same failure shape `docs/research/2026-09-27-why-rooms-do-
not-finish.md` measured on different rooms (single observations spiking one call 4x past the condenser's
own trigger, before the condenser gets a turn).

## Phase 1b — event composition, canvas-side (what's actually accumulating)

Read directly from each room's event JSON files on 109 (`.../conversations/<cid-no-dashes>/events/`,
1,263 / 886 / 3,390 files respectively) — not the canvas API, which would need one HTTP round trip per
event at this volume. A small script (kept in `.scratch/`, not committed — this pass produced no live
change) classified every event by SDK `kind` and summed characters (÷4 as a rough token proxy; the
gateway numbers above are the real per-call prompt-token ground truth, this section is about
*composition*, not billing, and includes the caveat that `ConversationStateUpdateEvent` (execution
status, last-message pointers, and — once per room — the full initial agent-config dump including the
tools schema) is UI/session bookkeeping, not necessarily reserialized into every LLM prompt the way an
`ActionEvent`/`ObservationEvent`/`SystemPromptEvent` is):

| room | total events | ActionEvent | ObservationEvent | HookExecutionEvent | ConversationStateUpdateEvent | Condensation |
|---|---:|---:|---:|---:|---:|---:|
| aa43442d | 1,263 | 327 | 297 | 310 | 244 | 11 |
| 5ea30d19 | 886 | 260 | 240 | 257 | 85 | 8 |
| 479478ed | 3,390 | 813 | 752 | 809 | 801 | 27 |

System prompt + tools schema, one instance per room (re-sent whole on *every* call by construction of an
agentic loop, since it is the head of every prompt): 8.4k / 4.2k / 16.8k approx tokens for system prompt
alone, plus 28.6k / 14.5k / 55.9k for the tools schema JSON — `479478ed`'s tools schema is unusually large
because that room ran longer with `run_tests`/`serverkit` tooling attached across a bigger surface. **The
tools schema is 2-3x the size of the system prompt itself, and it is present in full on every single call
whether or not that step touches any of those tools** — this is dead weight identical in shape to the
"~350 tokens/step for an unused tool" finding in `docs/research/2026-09-27-small-models-in-rooms.md`'s
Option 1, just an order of magnitude bigger.

Observation size by tool (avg tokens per observation, this room's own units):

| tool | aa43442d avg | 5ea30d19 avg | 479478ed avg |
|---|---:|---:|---:|
| file_editor | 734 | 1,013 | 939 |
| terminal | 253 | 699 | 493 |
| run_tests / run_e2e | 1,741 / 91 | — | 1,982 |

The single largest observations in every room cluster at **exactly 30,000 characters (~7,500 tokens)** —
this is the SDK's own `max_message_chars: 30000` hard truncation (visible in `agent_settings.llm` from
`/api/settings`) firing, not a room choosing to run something huge. It truncates from the **head**: in
`479478ed`'s largest observations, the kept 30,000 chars of a PHPUnit run are the repeated
`WARN Metadata found in doc-comment for method ...` deprecation-notice spam, not the tail where the actual
`FAIL`/assertion lines would be — the existing cap keeps the least useful part of the output and drops the
part a fix decision needs. This is the exact failure `obs-cap-guard.py`'s own docstring already
anticipates ("pipe it through the trim filter instead... keeps the head, the tail and every failure
line") — it is written, but **pilot-gated and firing for zero rooms today** (see Phase 1a and 4).

**Re-reads.** Top re-viewed file per room: `TariffsController.php` 32x (aa43442d), `history.ts`/its own
test file 23-24x (5ea30d19), `TariffOrdersController.php` **83x** and `Index.vue` 52x (479478ed) — against
13 / 14 / 5 actual edits in those same rooms. `dedupe-reads.py` (the read-cache hook, Option 4 in the
small-models research doc) is **already live for every room, unconditionally, since 2026-09-21** — it
blocked 11 of 120 (9%), 10 of 116 (9%) and 56 of 298 (19%) `file_editor` hook calls in the three rooms
respectively. It is working, partially: it is not zero, but the bulk of repeat `view`s are still getting
through, either as legitimate range reads (which the hook always allows, by design) or because the file's
content genuinely changed between reads (interleaved edits elsewhere in a long room touching the same
controller repeatedly as the task evolves). 479478ed's 83-times-viewed file against only a handful of
edits in the *whole room* argues most of those 83 were not edit-interleaved — worth a closer per-file pass
if this is revisited, but out of scope here.

**Condensation, real production output.** 11 / 8 / 27 `Condensation` events fired (at `max_size`≈320-event
boundaries, forgetting 22-163 events each, producing 0-3,897-char structured summaries — three of the 46
condensations produced an **empty** summary, `0` chars, i.e. the condenser ran, spent the request, and
kept nothing). A real summary, room `aa43442d`, event `event-00556` (forgetting 47 events / ~12.3k chars
of raw window):

```
USER_CONTEXT: Fix benefits field editability in admin form – validation rules reject multilang object
  structure sent by browser...
TASK_TRACKING: {task/...: Completed - validation rules adjusted to accept array input for benefits.text,
  tests passing}
COMPLETED: Adjusted validation rules in TariffsController.php (benefits: array|nullable,
  benefits.*.text: array|nullable); TariffBenefitsTest passes; full test suite passes
PENDING: None
CURRENT_STATE: Branch task/...; modified file: app/Http/Controllers/Api/Admin/TariffsController.php
  (unstaged)
TESTS: TariffBenefitsTest::test_benefits_field_is_saved_and_retrieved_via_admin_api passed; ... passed;
  full kontrl test suite passed
CHANGES: Updated validation rules in TariffsController.php lines 85-86 to ...
VERSION_CONTROL_STATUS: Branch: ...; unstaged changes: ...; no commits pending
```

This is a good summary by the checklist that matters (acceptance state, files changed, last test result,
current branch) — the production condenser, on the room's own lane, does keep what Phase 3 asks it to
keep. The problem this task was filed over is not condenser *quality*, it is condenser *frequency and
trigger point* relative to how fast uncondensed context grows between firings (Phase 1b's p90/p99/spike
numbers above), plus the dead weight (tools schema, untrimmed observations) that piles up in between.

## Phase 2 — variant design

| | what it changes | mechanism found on this rig | expected saving (from Phase 1 numbers) | risk |
|---|---|---|---|---|
| **A. Observation trimming + read-cache** | hard cap + tail-preserving trim on `terminal`/`run_tests`/`file_editor` observations before they enter context; read-cache already partially live | `obs-cap-guard.py` (built, **0% rollout** — pilot-gated, off for every room today) denies a verbose bare command and tells the room to pipe through `obs-cap.py`; `dedupe-reads.py` (**already live for 100% of rooms** since 2026-09-21) blocks unchanged re-reads past the 2nd. Toggled per-conversation by `pilot-room-flag.py <cid> on/off --trim --cache`, reading/writing `hooks-state/pilot-<cid>.json` — **no `bridge.py`/`review-server` change**, because the hooks read the marker fresh on every call. | Zero model calls in the common case. The 30,000-char head-truncated PHPUnit spam alone is ~7.5k wasted tokens *per occurrence* (8 such spikes across the three rooms) that a tail-aware cap removes for free; the 83x/52x/32x re-read hotspots are the largest remaining share of `dedupe-reads.py`'s 9-19% block rate not yet closed. | Low. `obs-cap-guard.py` already ships a relief valve (1-in-4) against a false-positive deadlock; `dedupe-reads.py`'s has run in production over a month with the deadlock valve never exercised. |
| **B. Model-based condensing on a fast lane** | escalate to a cheap-model summary only when a hard truncation would lose the one thing that matters (a failing assertion, an error line) | **Does not exist as a knob on the built-in condenser** — Phase 1a's finding that the condenser has no separate `llm` field means "point the condenser at `snippet`" is not achievable by reconfiguring `LLMSummarizingCondenser`. The only way to get a *different, cheaper* model into the compression path on this rig today is a **hook** making its own HTTP call to `snippet`/`fast`/`bulk` (same shape as `obs-cap-guard.py`, escalating instead of just capping) — independent of the room's own agent LLM, and toggleable the same way as A. | Live-tested this pass (see Phase 3): mixed. `snippet` (`codestral-latest`) answers in ~4s at zero cost, but a **naive** condenser-style prompt on a **truncated** replay window lost the specific detail Phase 1b's real example kept (see Phase 3) — this is not yet a safe default. | **Medium**, specifically the failure mode this whole task exists to avoid: a summary that drops the one line a later step needs, discovered only when the room repeats work or the gate fails. Needs a fuller replay (full window, not my 400-char-per-event truncation) before trusting it. |
| **C. A+B together** | both of the above | same mechanisms, both gated by the same per-conversation marker | superset of A's saving plus whatever of B survives a fuller pilot | A's risk (low) plus B's (medium) — do not ship C until B is re-tested clean |

Every variant defaults to **no model call in the common case** (A is deterministic; B only escalates past
a hard-cap miss), the same discipline `docs/research/2026-09-27-small-models-in-rooms.md` already argued
for given this rig's measured refusal/quota-blindness risk on small providers.

## Phase 3 — replay

**Variant A (no model call needed):** the numbers above already *are* the replay — every figure in the
"Phase 1b — event composition" section (30,000-char head-truncated spam, 83x/52x/32x re-read counts, the
9-19% existing block rate) is what variant A acts on directly. A hard tail-aware cap at, say, 4,000 chars
on `terminal`/`run_tests` alone would have cut every one of the eight 30,000-char spikes measured to
~1/7th their size without losing the failure line (they currently lose it — the head-only truncation keeps
warning spam instead). No further live replay was needed to make this bound concrete; it falls directly
out of already-collected event data.

**Variant B (one real comparison run, `snippet` lane, `codestral-latest`, free):** took the real forgotten-
event window for `aa43442d`'s `event-00556` condensation (47 events, 12,296 chars, reconstructed from the
same raw event files, each action/observation truncated to 200-400 chars per event to keep the request
small) and asked `snippet` for the same six-section summary shape production keeps. Result, compared to
the real production summary quoted in Phase 1b:

- TESTS: correct — same test names, same pass verdict.
- USER_CONTEXT: present but genericized ("Implement and test tariff benefits field functionality" vs. the
  real bug framing).
- **COMPLETED: wrong shape** — described the window as exploration ("Viewed controller and test files, ran
  git status...") rather than naming the actual fix (the validation-rule change), which *is* in the
  window.
- **CURRENT_STATE and CHANGES: literal unfilled template placeholders** — `[branch name]`, `[file paths]`
  — the two fields a resumed room would need most.

This is a real, measured quality gap on this one case, but it is **not a clean verdict on the fast lane
itself** — my replay harness truncated each event to 200-400 characters before handing it to the model,
almost certainly cutting the exact `str_replace` diff that shows the validation-rule change, which the
production condenser (working from the SDK's own, presumably fuller, internal representation) had intact.
The honest conclusion: **this one test does not clear variant B for a canary**, and does not indict the
fast lane either — it indicts my truncated harness. A fair retest needs the full untruncated window (or
the SDK's own condenser prompt format) before B can be judged. Both `snippet`, `fast` and `bulk` lanes
answered live during this pass (`OK` in ~0.2-4s, all `input_cost_per_token: 0`), so infrastructure is not
the blocker.

## Phase 4 — canary

**What the canvas actually supports, found this pass:** the condenser is a per-**agent-profile** setting
(`rig/condenser-lives-on-the-agent-profile.py`), and `review-server`'s existing, already-live
`dispatch_agent_profile(project)` already routes every `components/pie-js` room to the **`frontend`**
profile (also shared by `libs/@foundation`, `libs/php-foundation`, `JQueryFormStyler-Modern` — i.e.
editing `frontend`'s condenser block would not be pie-js-*only*). Making it pie-js-only through the
profile mechanism would need a fifth profile plus a `review-server` change to route pie-js there
specifically — **out of bounds this pass** (`review-server` is owned by the refactor agent). Per the
brief: stopping here on that specific path rather than editing it.

**What does not need `bridge.py`/`review-server` at all, and already exists:** `pilot-room-flag.py` writes
`hooks-state/pilot-<cid>.json`, which `obs-cap-guard.py` (trim) and `dedupe-reads.py` (cache, wording only)
read fresh on every hook call, per-conversation, with zero restart and zero effect on a conversation with
no marker. This is a real, already-built, already-tested canary lever for **variant A only** — it cannot
reach the condenser's own LLM choice (Phase 1a), so it cannot canary variant B.

**Recommendation, given Phase 3's result:** canary **variant A alone**, not C. One-line enable for the
next new pie-js room (cid known only once the room exists — this pass made no live change, so no cid was
available to flag):

```
python3 rig/pilot-room-flag.py <new-pie-js-cid> on --trim --cache
```

Rollback, same shape, one line:

```
python3 rig/pilot-room-flag.py <new-pie-js-cid> off
```

`--list` shows every conversation with a flag set, for an operator to audit what is pilot-enabled at any
time. Applying this requires knowing a pie-js room's cid at creation time; either an operator runs the
one-liner right after dispatching the next 2-3 pie-js tasks, or a small standalone watcher (a new file,
not an edit to `bridge.py`/`review-server`) polls `/api/dash/rooms` for newly-tagged
`project: components/pie-js` rooms and applies the same flag automatically — not built this pass, since
Phase 4's own gate ("only if phases 1-3 show a clear win and no checklist loss") was met for A but not
for B, and a one-room-at-a-time manual toggle is enough to gather the next 2-3 comparison points asked
for without adding a new always-on watcher process for a single-variant pilot.

**Variant B is not canaried.** It needs a hook-based hard-cap-with-escalation rewrite of the trim idea
(not a condenser reconfiguration — Phase 1a/2 already ruled that path out) and a clean replay on the full
window before it clears the same bar A did.

## Phase 5 — implemented, 2026-09-29 (variant A, this task's own follow-up pass)

**Why `obs-cap-guard.py` fired 0%, checked, not guessed.** All three candidates the task named:

- *Registration in `hooks-dispatch.py`'s `ORDER`:* already correct - present, and
  `tests/test_hooks_dispatch_order_is_provisioned.py` (added the same day as Phase 1-4, before this
  pass) already pins it against `oh-provision`'s install list. Not the cause.
- *A matching condition:* `main()` compared `tool_name` to the literal string `"terminal"`. Checked
  live across every `HookExecutionEvent` for a verbose command (`vitest`/`phpunit`/`npm`/`composer`/
  `pytest`) in all three baseline rooms plus the room this pass's own canary flagged (`5ef39913`):
  `tool_name` is `"terminal"`, 100% of the time, 0 of any other value. **The exact match was already
  correct** - widened to a word-list anyway
  (`devtools-stacks/canvas-workspace/obs-cap-guard.py:main()`, matching every sibling guard in that
  directory), but that is a consistency hardening, not a fix for anything this pass could show was
  broken. `tests/test_obs_cap_guard_hook.py::test_pre_fix_and_post_fix_agree_on_the_real_tool_name`
  replays the file exactly as committed before this pass and proves it denies the real event
  identically - the regression a first pass at this task drafted (claiming the mismatch *was* the
  cause) was itself wrong, caught by replaying real events before writing it down as fact.
- *The pilot flag:* this is the entire, sole, measured cause. `pilot_enabled()` returned `False` for
  every room because no room had ever been opted in - the "built, never turned on" state Phase 4 above
  already named. Nothing else needed fixing.

**What changed, file:function:**
- `devtools-stacks/canvas-workspace/obs-cap.py:cap()` (plus new `_collapse_warnings()`,
  `_keep_indices()`, `_group_runs()`) - replaced the char-budget head/tail split with a line-based
  selection: a `$ <command>` line, a `HEAD_LINES=40` head, a `TAIL_LINES=60` tail, every failure-shaped
  line (`FAILURE_RE` - `FAIL`/`Failed`/`Error`/`Traceback`/`AssertionError`/`error TSnnnn`/an
  expected-vs-received mismatch/a `file:line` reference, **and** Pest/PHPUnit's real `⨯` (U+2A2F) glyph,
  which the brief's own `✗`/`×` list does not cover and which is what this rig's own captures actually
  print) with 2 lines of context, every summary line (`SUMMARY_RE` - `Test Files`, `Tests:`,
  `Failures:`, `OK (...)`, `FAILURES!`, a bare `<n> passed/failed` count), and exact-duplicate warning
  lines collapsed to one with a `(N more like this)` count. `obs-cap-guard.py`'s own deny message now
  passes the command through as `obs-cap.py`'s new optional third argument (`shlex.quote`d), so the
  capped observation shows what ran.
- `devtools-stacks/canvas-workspace/obs-cap-guard.py:main()` - tool-name match widened (see above; not
  the 0% cause, kept for consistency).
- `devtools-stacks/host-scripts/rig-autodispatch:maybe_enable_pilot_canary()` (new), called from
  `run()` right after `cid = str(answer.get("cid") or "")`. `PILOT_CANARY_PROJECTS` (env, default
  `{"components/pie-js"}`) scopes it; best-effort, never raises (a broken flag binary must not turn a
  successful dispatch into a failed run). No `bridge.py`/`review-server` change - this scheduler already
  learns a fresh room's cid the moment its own `dispatch()` succeeds, on the same host `pilot-room-flag`
  is installed on.

**Proven against two real captures**, not an invented shape:
`tests/fixtures/phpunit-479478ed-event-00229.txt` (room `479478ed`'s own 30,000-char PHPUnit run, the
exact capture Phase 1b's "kept the deprecation spam, not the tail" finding was about) - every one of
its 167 `⨯ <test name>` lines and the `Tests: 297 failed, 8 passed` line survive capping (26,903/30,000
chars; this run is 297-of-305 failing, so most of it is legitimately "must keep" - the fix is that the
old version lost the failure lines to head-of-file spam, not that this is a high-compression case); and
`tests/fixtures/vitest-15b65f2a-event-00634.txt`, a real vitest run (`kontrl`'s `npm run test` invoking
`components/vue-block-builder`) - none of the three baseline rooms' own captured observations in this
measurement pass ever hit the SDK's 30,000-char native cap on a vitest run, so this is a real capture
from a different room, not one of `aa43442d`/`5ea30d19`/`479478ed`, named honestly rather than
substituted silently. Keeps `Test Files 1 failed | 72 passed (73)`, `Tests 668 passed (668)`, and the
one real failure's `HTTP 404 Not Found` line plus its first stack frame.

**`dedupe-reads.py`: investigated, not changed.** Room `479478ed`'s `TariffOrdersController.php` - the
"83x" the task named - measured directly off its own event files: 83 `view` calls, split 59 ranged
(carrying `view_range`, always allowed by this hook's own design, 0 of the 59 ever denied) and 24
whole-file (17 of 24, 71%, correctly denied - `HookExecutionEvent.blocked: true`, "you have read it N
times" - each denial immediately followed by ranged reads recovering the same content, the intended
recovery path). This is the hook working exactly as designed, not a cache-key bug - pinned as a
regression suite, `tests/test_dedupe_reads_ranged_reads_always_pass.py`, including a replay of this
exact room's 83/59/24/17 split.

**Live install, md5 parity (repo == `/root/.openhands-canvas/hooks/` on 109, `/usr/local/bin/` on 109):**
`obs-cap.py` `7e492919e8360c956cf9408205c36e89`, `obs-cap-guard.py` `fe5fc3a4baa5a40261f96bf4e969f84d`,
`rig-autodispatch` `c8de0b290d10f66d64b5a22f8f7de42a` - all three confirmed equal, live side, repo side,
this pass.

**Canary execution, what actually happened.** `rig-autodispatch.conf` was `on`, its timer active
(3-minute tick), and `components/pie-js` is `parallel_safe` (`parallel_rooms: 2`, one room already
running) - so neither the mode switch nor the one-room-per-project lock stood in the way. What did:
`review-server`'s own overlap guard refused every dispatch attempt this pass tried by hand (five
candidate tasks, including `pie-js-12-s5-loader-double-decode`, the one the brief named first) with
`"room 5ef39913's changed files could not be read - an unknown overlap counts as one"` - the one
already-running `components/pie-js` room (`5ef39913`, dispatched 2026-09-28, before this pass's fix
existed) has a worktree state `review-server` cannot read to prove no overlap, so it conservatively
refuses everything else in the same project rather than risk a real collision. That is a real,
separate, out-of-scope problem (the same shape as `pie-js-04`'s own "Stale file handle" note in a
different task) - fixing it would mean touching `review-server`, owned by another agent. **No fresh
`components/pie-js` room could be dispatched this session.**

Fallback used instead: `pilot-room-flag 5ef39913-4a7b-4da1-94c1-3e115205ee31 on --trim --cache`, applied
by hand to the one `components/pie-js` room that *is* running - it predates this pass's fix, so it never
got the automatic flag. Gateway prompt tokens split at the enable timestamp (2026-09-29T16:41:00Z,
`LiteLLM_SpendLogs` by key alias `room-5ef39913-pie-js-17-line-and-curve-record-every-drag-sample`):

| | calls | p50 prompt | p90 prompt | max prompt |
|---|---:|---:|---:|---:|
| before (room's own lifetime up to enable) | 77 | 47,005 | 61,765.6 | 66,953 |
| after (enable to end of this pass, ~13 min) | 28 | 47,061.5 | 55,212.9 | 63,360 |

**This is not a savings claim.** Directly checked (`HookExecutionEvent` records for `5ef39913` after
the enable timestamp): 0 `obs-cap-guard.py` trim denials and 0 `dedupe-reads.py` pilot-worded cache
denials fired in this window - the room's own activity in those ~13 minutes was `git`/filesystem
exploration and small ranged `view`s (confirmed per-call above), never a bare verbose test/npm/composer
command or a third unchanged whole-file read, so neither pilot hook had anything to act on yet. The
p90/max drop above is not attributable to this fix - it is normal variance in what a room happens to do
in one 13-minute slice, and reporting it as a saving would be exactly the mistake this whole task exists
to avoid making about context budgets. Confirmed over a longer, ~20-minute window before this pass ended
(40 `HookExecutionEvent` rows total, still 0 pilot-worded denials; the room's cumulative p50/p90/max by
then were 46,995.5/62,367.3/70,494 - the max went *up*, past the original 66,953, because a later call
in the room's own ordinary work happened to be larger, nothing to do with the pilot). What this data
point *does* show: the mechanism is live, correctly wired (`tool_name` matches, the flag file is read,
the command passthrough is in place), and inert until a qualifying event occurs - which is the designed
behaviour, proven, not asserted.

**Acceptance not met.** The task's own acceptance line asks for "the next 2-3 rooms dispatched on
`components/pie-js` with the pilot flags on" compared against the untreated baseline table - a mid-flight
enable on one already-running room, with the pilot never once triggered in the window measured, is not
that. Left in `docs/TASKS/proposed/`, not moved to `done/`. **Rollback**, one command, no redeploy:
`python3 rig/pilot-room-flag.py 5ef39913-4a7b-4da1-94c1-3e115205ee31 off` (this one room); for the
automatic attach itself, `mv /usr/local/bin/rig-autodispatch.bak-pie-js-pilot-canary
/usr/local/bin/rig-autodispatch` on 109 (full revert, restores the pre-canary file byte for byte), or
the lighter-weight `PILOT_CANARY_PROJECTS=` (empty) in that service's environment (stops flagging any
project, next tick, no file touch).

## What is live now, and what changed (Phase 1-4, unchanged from the original pass)

**Nothing.** This entire *original* pass was read-only against the canvas API, the gateway's Postgres,
and the raw event files, plus one bounded model comparison call on the free `snippet` lane (3,064
prompt / 161 completion tokens, $0). No hook, setting, or profile was edited; no pilot flag was set for
any real room. Phase 5 above is what this task's own follow-up pass changed.

## Sources read this pass

`/api/settings`, `/api/agent-profiles` (canvas, 109); `LiteLLM_SpendLogs`, `LiteLLM_VerificationToken`
(gateway Postgres, 104); `/root/.openhands-canvas/agent-canvas/conversations/{aa43442d78ce4c02a8a3a1b696
73582b,5ea30d19647945f4b6f2b2e44c077e50,479478ed98694c00b3064108c3e54ebe}/events/*.json` (109);
`/opt/stacks/oh-telegram/data/run-snapshots/aa43442d-78ce-4c02-a8a3-a1b69673582b.goal.json` (109);
`devtools-stacks/canvas-workspace/{obs-cap-guard.py,dedupe-reads.py}`; `rig/{pilot-room-flag.py,condenser-
lives-on-the-agent-profile.py,a-task-chooses-its-own-agent-profile.py}`; `devtools-stacks/litellm/
{providers.yaml,config.yaml on 104}`; `docs/research/2026-09-27-{small-models-in-rooms,why-rooms-do-not-
finish}.md`; `docs/TASKS/proposed/rig-canvas-2026-09-24-the-implementer-fills-its-context-in-five-calls.md`.
