---
id: rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-serving
project: free-llm
source: measurement
severity: major
evidence:
  - "104 21:27:08 EEST: `model-repair` asked `litellm-reload` for a restart; \"5 request(s) in flight - deferring the restart 30s, at most 150s\" (correct: the drain held)."
  - "104 21:27:28ish EEST, ~20s later: \"not deferring: the running proxy serves no plan - restarting now to apply the repair\" - `plan` is a lane named in `config.yaml` that nothing has ever dispatched a room onto, so nothing was actually waiting on that repair; the 5 in-flight requests were cut anyway."
  - "104 21:29:59 EEST: `systemctl stop litellm` hit `TimeoutStopSec=150` and was SIGKILLed - consistent with `90-timeout-stop.conf`'s own documented tradeoff (sized to the measured p99 of 141.6s, so ~1.4% of stops are expected to still hit the wall); not a new regression in the stop path itself."
  - "rig-unit-failed: \"#24 since 2026-09-23\" for litellm.service, the same day."
  - "109 18:35:26 UTC: room 40b95573 (vicus-web-50) ended `error` with `ConversationErrorEvent LLMServiceUnavailableError` - \"Litellm_proxyException - Connection error\"."
  - "109 17:18:03 UTC: room 0f9df87c (poster-gen-01) ended `error` with `LLMServiceUnavailableError` (a Gemini 503, \"high demand\") after 3.7h and 859 events."
  - "Both rooms then held their whole project in rig-autodispatch (\"room X there ended in error and nothing has resolved it yet\") until resumed by hand via `/api/dash/room` `action: run` - nothing on the canvas side auto-resumed either, because `canvas-lane-follow`'s only resume path (`resume_held_rooms()`) fires solely when a systemic lane-pause file is lifted, which never happened for either room."
  - "rig-autodispatch's failure breaker tripped 17:59 UTC on [pie-js-13 finished 0 commits; poster-gen 0f9df87c status error (infra 503); pie-js-20 6e1e5425 status error, which later resumed and ran] - 2 of the 3 were infra-classified, not project failures, and the breaker still latched on a 1-of-3 real rate; it stayed tripped after pie-js-20 resumed because nothing ever re-read the streak."
acceptance: "litellm-reload's `lane_needed()` unit and its main()-level regression test both pass on Linux (109), proving a missing lane with no recent traffic no longer bypasses the in-flight drain while a lane with real traffic still does; canvas-lane-follow's `resume_infra_error_rooms()` auto-resumes an infra-classified `error` room (capped at 3/24h, gated on the guard) through the same `/api/dash/room` path a person's click takes, proven by a passing regression test and a live dry-run listing what it would resume right now; rig-autodispatch's `room_ended_badly()` no longer counts an infra-classified error against the scheduler, and a tripped breaker re-evaluates every run and auto-clears (with one notice) once the streak that tripped it is no longer all-bad, both proven by regression tests; all three fixes share one `infra_fault` classifier module, not three copies; installed live-file md5s equal the repo copies; Tier 1 tests green on Linux."
generated_by: measurement
proposed_on: 2026-09-28
---

# A gateway restart kills the rooms it was serving, and the breaker cannot tell why a room died

Three related failures, one root shape: something asked "did this go wrong" a question too coarse to
answer honestly, and the honest answer would have been "not for a reason that matters here."

## A. `litellm-reload` treated an unneeded lane the same as a needed one

`lanes_missing_from_router()` answers "does the config name a lane the running router does not serve."
That is a fact about the config and the router; it says nothing about whether any room, or any in-flight
request, depends on the missing lane. On 2026-09-28, `model-repair` repaired `plan` - a lane that has
never carried a single dispatched room - and `litellm-reload` read `plan`'s absence from the router as
license to cut a 5-request drain it had *correctly* started deferring twenty seconds earlier.

Fix: `lane_needed(lane)` asks the one question that actually matters - a real, successful call on the
lane in the last 40 minutes (`LANE_LIVE_MINUTES`), the same window and idea `model-repair`'s own
`live_traffic()` already uses to call a lane "live" ("a lane carrying a room's steps is answering by
definition, so it is not asked"). Only a missing lane that is *needed* may now bypass the drain; a
missing lane with no traffic waits like any other change. Smallest correct rule: it changes one
condition (`broken`) from "is this lane missing" to "is this lane missing **and needed**," and reuses
machinery (the SQL window, the "unknown counts as not needed" direction) already established elsewhere
in this codebase rather than inventing a new signal.

The `TimeoutStopSec=150`/SIGKILL at 21:29:59 is not a new bug: `90-timeout-stop.conf` already measured
and accepted this exact tradeoff on 2026-09-22 (sized to the p99 drain length, ~1.4% of stops expected to
still hit the wall). No cheap, safe way to bound it further was found - uvicorn's own graceful-shutdown
timeout is unbounded and unexposed by LiteLLM's CLI, so `TimeoutStopSec` remains the only lever, and it is
already sized on real measurement rather than guesswork. Recorded here rather than re-tuned again.

## B. A room that fell over on an infra fault sat there until a person noticed

`canvas-lane-follow`'s only resume mechanism, `resume_held_rooms()`, fires from exactly one trigger: a
systemic `lane-pause.json` file being lifted. Neither measured room's failure ever set that file - each
was a private, per-room `LLMServiceUnavailableError` while the gateway as a whole kept answering - so
neither was ever a candidate for resumption until a person read the dashboard and clicked "run."

Fix: `resume_infra_error_rooms()`, gated on the guard saying a lane actually answers (no usable lane, an
unfit recommendation, or an active pause all mean "do not touch this room" - the same conditions the
pause-lifted branch already checks), resumes an `error` room whose last `ConversationErrorEvent` is
infra-classified, through the same `/api/dash/room` `{"action": "run"}` path a person's own click takes.
Capped at 3 resumes per room per rolling 24h (recorded in state, mirroring `room-outcome-audit`'s own
`RESUME_WINDOW`/`RESUME_LIMIT` shape for `resume_transient()`), logged on every resume and on every
refusal to keep retrying. A project-caused error is untouched - still `room-outcome-audit`'s job.

## C. The failure breaker cannot tell a gateway fault from a room's own failure, and never asks twice

`room_ended_badly()` read `status == "error"` as "this scheduler dispatched a room that failed," with no
question asked about *why*. On 2026-09-28 that counted two infra-faulted rooms as scheduler failures
alongside one genuine one, tripping the breaker on a 1-of-3 real rate - and the breaker, once tripped,
never asked again: it stayed latched for the rest of the measured period even after one of the two
false positives (`pie-js-20`) resumed and ran to completion.

Fix, two parts, sharing one classifier: `room_ended_badly()` now asks `infra_fault.infra_fault(cid)`
before calling an `error` room "bad" - the identical module `canvas-lane-follow` uses, imported the same
way `review-server` already imports `room_keys`/`rig_origin` (`/usr/local/lib/free-llm`, optional, never
fatal). And the tripped branch of `run()` now re-fetches rooms and re-judges the same 3-room streak
(`scheduler_failure_streak()` + the extracted `streak_all_bad()`, used at both the trip site and the
re-check site so they can never disagree) on every tick, clearing the breaker with one notice the first
time the streak is no longer all-bad. A manual reset (dropping `"breaker"` from the state file, or the
conf file off-then-on) still works exactly as before - this only adds a second, automatic way to lift it.

## Out of scope

- Re-tuning `TimeoutStopSec` further, or replacing `su - postgres -c psql` with a real DB connection in
  `litellm-reload`/`infra_fault` - both are existing, working patterns this task reuses rather than
  redesigns.
- `room-outcome-audit`'s own `resume_transient()` (which trusts canvas's own `classification.retryable`)
  is untouched; `infra_fault`'s classifier is deliberately independent of it, per the operator's own list
  of infra symptoms (code/detail text), not canvas's self-classification.
- Porting to `free-llm-core`: `litellm-reload`'s change ports (it is already allow-listed for the
  `rig-notify`/`FREE_LLM_NOTIFY` difference only); `canvas-lane-follow`, `rig-autodispatch` and the new
  `infra_fault` module live under `devtools-stacks/host-scripts/`, which is not part of the gateway-file
  parity check (`tests/test_core_parity.py` only compares `devtools-stacks/litellm/`) - not ported.

## Outcome

All three fixes shipped, sharing one `infra_fault` module (`devtools-stacks/host-scripts/infra_fault.py`).

- **A** (`litellm-reload`): `lane_needed()` added; `main()`'s bypass narrowed to a missing lane that also
  carries recent traffic. Regression tests (`tests/test_litellm_reload_unneeded_lane_repair_cuts_the_
  drain.py`) prove the exact 2026-09-28 shape now defers instead of cutting the drain, that a lane with
  real traffic still bypasses it, and that the pre-fix file (commit `b606103` (archive: «file: project-dir-perms-guard's own test miscounted an intermediate…»)) reproduces the bug.
  `TimeoutStopSec` left as-is (see body) - recorded, not changed.
- **B** (`canvas-lane-follow`): `resume_infra_error_rooms()` added, gated on the guard, capped at 3/24h.
  Regression tests prove it resumes an infra-classified room, leaves a project-caused error alone, is
  gated on no-usable-lane/active-pause, respects the resume cap, and that the pre-fix file has no such
  mechanism at all.
  A **live dry-run** on 109 (2026-09-28, `_run_room`/`save`/`tell` stubbed to no-ops, everything else
  real) found `guard.usable_lanes=['code', 'review', 'reasoning']`, no pause/unfit, and **nothing to
  resume right now** - both measured rooms (40b95573, 0f9df87c) had already been resumed by hand before
  this fix landed, so the auto-resume path itself was not exercised on a real error room live; only the
  regression tests and this "nothing qualifies" dry-run were.
- **C** (`rig-autodispatch`): `room_ended_badly()` infra-aware; `streak_all_bad()` extracted and reused
  at both the trip site and the new re-check site in the tripped branch of `run()`. Regression tests
  prove an infra-classified error is not counted, a project-caused error still is, the module's absence
  degrades safely, a streak with 2 infra-classified rooms does not read as all-bad, the re-check clears
  once a room in the streak is no longer bad, and the pre-fix file counts every `error` regardless of
  cause.
  `systemctl start rig-autodispatch.service` was run once live (2026-09-28 19:36-19:37 UTC, post-patch):
  it completed cleanly twice in a row, printed the `pool: 26 open task(s) ...` line each time, and
  refused for an unrelated reason (`every lane this may use is taken (4 of 2)`) - the breaker was not
  tripped at the time, so **the trip-then-auto-clear path was not exercised live**, only by the
  regression tests (`test_streak_is_not_all_bad_when_two_of_three_are_infra_faults`,
  `test_breaker_reeval_clears_once_a_room_in_the_streak_is_no_longer_bad`).

**Proof.**
- Tests: 1165 passed, 4 skipped, 0 failed - Tier 1 suite (`--ignore=tests/tier2 --ignore=tests/tier3`),
  run on real Linux (LXC 109, via `uv run --with pytest --with pyyaml --with requests`), not Windows.
- md5 parity (installed == repo, both re-checked after the commit landed on `origin/main`):
  - `litellm-reload` (LXC 104, `/usr/local/bin/litellm-reload`, install only - litellm not restarted):
    `95c6dbb6ac5ab511b929b1b48203b8b6`
  - `canvas-lane-follow` (109, `/usr/local/bin/canvas-lane-follow`): `e4e2ef0827f4314cf6e441e262505131`
  - `rig-autodispatch` (109, `/usr/local/bin/rig-autodispatch`): `d82b51801efde930e6f75d597e295465`
  - `infra_fault.py` (109, `/usr/local/lib/free-llm/infra_fault.py`): `c33df4dbb69b5651ffcc38150f115ca2`
- Commits: rig `a7ef925` (archive) (`origin/main` on `/srv/git/free-rig.git`); core (litellm-reload port)
  `831b6ec` (`main` on `/srv/git/free-llm.git`).
- Every `rig/.<slug>.py` patch script was proven against a fresh `origin/main`-content copy of its
  target: byte-identical to the hand-edited repo file (after normalizing a Windows `git show` CRLF
  artifact, confirmed as such - the live/Linux targets are LF-only and unaffected), and idempotent
  (a second run prints "already installed" and changes nothing). The `litellm-reload` patch was also
  proven against the actual core-repo pre-port file before pushing.

**Not exercised live:** the auto-resume of a real infra-classified `error` room (dry-run only, since none
qualified at run time); the breaker actually tripping and then auto-clearing on a later re-check (unit
tests only, since it was not tripped during the live window); `policy-drift`'s post-restart check inside
`litellm-reload` (not reached - the file was installed, not triggered, by design: "do not restart litellm
to test").
