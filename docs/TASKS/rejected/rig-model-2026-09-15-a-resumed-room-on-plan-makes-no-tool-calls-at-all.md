---
id: rig-model-2026-09-15-a-resumed-room-on-plan-makes-no-tool-calls-at-all
project: free-llm
source: investigation
severity: major
evidence:
  - "Room `a82e6190-fe66-479f-9b1b-3f92dcdc1af4` (task `pie-js-16-one-class-with-270-members`) was
    re-laned onto `litellm_proxy/plan` at 2026-09-15T17:35:19.068046 by a `switch_llm` state update. In
    the 91 minutes from then to 19:06:17 its event stream
    (`GET /api/conversations/a82e6190-.../events/search?limit=100&sort_order=TIMESTAMP_DESC`) contains
    exactly nine events and **not one `ActionEvent`** - zero tool calls, zero `file_editor` calls."
  - "The one model turn it did produce, 17:40:40.786765, is an assistant message whose `content` is
    `[{\"type\": \"text\", \"text\": \"\"}]` with `reasoning_content: \"Let me continue reading the file.
    I'm at line 500.\"` - reasoning, and an empty response. Canvas answered it at 17:40:40.794571 with
    `Your last response did not include a function call or a message. Please use a tool to proceed with
    the task.` That is the same shape as the failure recorded in
    `docs/TASKS/done/rig-model-2026-09-15-the-only-lane-standing-was-never-in-agent-unfit.md` (25 of 51
    `file_editor` calls with a completely empty `action: {}`), on a different model."
  - "Every model call after that one has timed out. `LLMTimeoutError` (`litellm.Timeout: APITimeoutError -
    Request timed out.`, `{kind: transient, retryable: true, user_action: retry}`) at 18:07:44.801585 and
    again at 19:06:17.590111 - roughly 27 and 51 minutes of wall-clock per call with nothing to show."
  - "It is not the model the earlier task blamed. `/etc/litellm/config.yaml` on LXC 104 now resolves
    `plan -> nvidia_nim/z-ai/glm-5.3-flash`, with the chain `plan-fb1 openai/glm-5.3-flash`,
    `plan-fb2 openai/glm-5.1`, `plan-fb3 openai/mimo-v2-omni`,
    `plan-fb4 openrouter/inclusionai/ling-3.0-flash-sante:free`,
    `plan-fb5 openrouter/inclusionai/ling-3.0-flash-vl:free` - the model that burned the room's
    300-iteration budget is now fifth of six, below four fit ones, exactly as the planner fix intended."
  - "`guard.json` at 2026-09-15 19:0x UTC rates `plan` `verdict: slow, seconds: 70.6, served:
    nvidia_nim/z-ai/glm-5.3-flash, detail: tool call` - the probe gets a tool call out of it in 70 s while
    the room gets nothing out of it in 51 minutes. So `plan` reads healthy to the guard and is not
    carrying an agent loop in practice, which is the exact gap `recommended_unfit` was built to close and
    the exact reason the earlier task exists."
  - "`resume_transient()` resumed it at 19:08:11 UTC (`attempt 2 of 3`), correctly by its own rules: the
    classification really is `retryable: true`. `RESUME_LIMIT = 3` per `RESUME_WINDOW = 3600`
    (room-outcome-audit:338-339) bounds it, so this cannot loop forever - but each attempt is up to 51
    minutes of a lane's wall-clock spent on a room that makes no tool calls."
acceptance: "either `plan`'s current head is shown to carry an agent loop on this room (at least one
  successful `file_editor` write in a resumed run, measured from the room's own event stream), or it is
  measured unfit and the planner moves it below a fit model the way `ling-3.0-flash-sante` was moved -
  with the measurement written down. Separately: a room that is resumed and then produces zero
  `ActionEvent`s before falling over again should be visible as such, rather than reading in the log
  exactly like a room that resumed and worked."
generated_by: investigation
proposed_on: 2026-09-15
---

# The lane answers the probe and the room still gets nothing

`rig-model-2026-09-15-the-only-lane-standing-was-never-in-agent-unfit` fixed the ordering: an unfit model
now sits strictly below fit ones in every chain, and `ling-3.0-flash-sante:free` really has moved to
`plan-fb4`. The room that task was written about, `a82e6190`, is now served by `plan`'s new head instead
— and in 91 minutes on it, it has made zero tool calls.

Two shapes, and they may be the same shape:

* one turn that came back with reasoning text and an empty response, which canvas had to answer with
  "please use a tool to proceed" — a model producing tokens but not a call;
* every turn after it timing out at 27 and 51 minutes, on a lane the guard's own probe clears with a tool
  call in 70.6 s.

The guard cannot see either from where it stands. Its probe is one short call; the room's failure needs a
long context and a loop. That is the same blind spot `recommended_unfit` was added for, on a different
model, which is why this is filed rather than left as an anecdote in the room-resume task.

Nothing here is a criticism of the resume: `room-outcome-audit` resumed the room because canvas classified
the timeout `retryable: true`, which is correct, and `RESUME_LIMIT` bounds it at three an hour. The
question is whether `plan` should be carrying an agent room at all right now.

## What to measure first

The room's own event stream is the instrument, not the spend log: count `ActionEvent`s and successful
`file_editor` `str_replace`/`create`/`insert` calls per resumed run, on the lane the room is actually on.
A run that produces none of either is the fact; the spend log will happily show the tokens either way.

---

# Update 2026-09-15 ~21:07 UTC — the room never recovered, the lane got worse, and it is now visibly held

## The room's own event stream, re-read end to end

`GET /api/conversations/a82e6190-.../events/search?limit=100&sort_order=TIMESTAMP_DESC` against canvas's
own API (127.0.0.1:8000 on the devtools host, LXC 109 - reachable by ssh, not from outside it), filtered to
the resume window (`2026-09-15T17:35:19` onward, when the room landed on `plan`'s new head): still zero
`ActionEvent`s, same as when this file was written. What is new is what happened after the file's last
measurement (the 19:06:17 timeout, "attempt 2 of 3"):

    19:08:11.961656  execution_status -> running        (resume attempt 2 of 3, as this file already had)
    19:40:27.901974  execution_status -> error
    19:40:27.910189  ConversationErrorEvent
                       code: LLMServiceUnavailableError
                       detail: "litellm.InternalServerError: InternalServerError: Litellm_proxyException
                                - Connection error."
                       classification: {kind: transient, retryable: true, user_action: retry}

A third failure, 32 minutes into the resumed run, and a *different* error shape than the two timeouts this
file already measured - not a slow model this time, a connection error. Still zero tool calls in between.
No further resume has been attempted since (current time ~21:07 UTC, 87 minutes after this failure).

## The lane itself has since been measured dead, not just slow

`guard.json` on the gateway (104), read fresh: `plan` now reads `{"verdict": "dead", "seconds": 75.1,
"served": "nvidia_nim/z-ai/glm-5.3-flash", "detail": "timed out"}` - a step down from this file's own
`verdict: slow, seconds: 70.6, detail: tool call` a couple of hours earlier. The lane that "read healthy to
the guard" when this file was written no longer does; `usable_lanes` right now is `['code', 'review']` -
`plan` is excluded. `config.yaml`'s static chain is unchanged (read, not edited, per this session's
boundary on the fallback-chain work another agent owns tonight): `plan` still resolves to
`nvidia_nim/z-ai/glm-5.3-flash` as of this check, with the same five fallbacks this file already named.

## The observability half of the acceptance is now met - by a different, already-shipped fix

This file asked that "a room that is resumed and then produces zero `ActionEvent`s... should be visible as
such, rather than reading in the log exactly like a room that resumed and worked." That gap is closed, not
by anything done here, but by `hold_stranded_lane()`
(`docs/TASKS/done/rig-canvas-2026-09-15-a-room-that-outlives-its-lane-has-no-hold-only-an-error.md`),
apparently deployed to the live devtools host since that task's own closing note (which said "not
deployed"). Live in `journalctl -u room-outcome-audit` on 109 right now, every ~15 minutes since 19:53:24:

    a82e6190 held: its own lane (plan) does not answer - resumes by itself once it does
    `a82e6190` (pie-js-16...) stopped on `plan`, which `guard.json` currently calls unusable.

`/var/lib/review-server/room-audit.json`'s `held` block confirms it: `a82e6190` has been held since
`1789502004` (2026-09-15 19:53:24 UTC) with `attempts: 0` - it has not been thrown back at the dead lane
even once, and is not silently indistinguishable from a working resume in the log any more. `resume_transient()`
is not touching it (`hold_stranded_lane()` runs first and claims it), so the "attempt 2 of 3" ceiling this
file measured is not what stopped it - the hold mechanism is.

## What is not met, and is not this session's to fix

Nothing has moved `nvidia_nim/z-ai/glm-5.3-flash` off `plan`'s head in `config.yaml`, the way
`ling-3.0-flash-sante` was moved off `plan-fb4`'s old position - that is the fallback-chain/config.yaml
work another agent owns tonight, out of this session's boundary to touch. The room is correctly *held*
rather than burning further attempts against a lane the guard now calls dead, but it is still not doing
any work, and will resume unchanged into the same head model the moment `guard.json` calls `plan` usable
again - which, on the numbers above (`verdict: dead`, not the borderline `slow` this file first measured),
does not look imminent. This file's core question - should `plan` be carrying an agent room at all right
now - is answered "no" by the live data more strongly than when it was written, and is still unresolved in
the one place that would fix it.

Left in `proposed/`. Whoever owns the fallback-chain work should treat `plan`'s current head as a second,
independently-confirmed instance of the same "guard blind spot" pattern `ling-3.0-flash-sante` was moved
for - the room-level evidence here (three failed resume attempts, three different transient error shapes,
zero tool calls, over five and a half hours end to end) is at least as strong as that case's.

## Closed 2026-10-13 (triage): obsolete

Reason: Single-room incident; observability covered by `hold_stranded_lane` room-outcome-audit:979; tool-failing models excluded modelplan/eligibility.py:329
