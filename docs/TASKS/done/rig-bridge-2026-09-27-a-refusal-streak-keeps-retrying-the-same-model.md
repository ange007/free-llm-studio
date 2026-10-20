---
id: rig-bridge-2026-09-27-a-refusal-streak-keeps-retrying-the-same-model
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "Measured 2026-09-27 from the panel API (`GET /api/dash/rooms`, field `refusals`, gateway-tracked -
    per `review-server`'s own source comment, `/user/daily/activity` answers 'spend, tokens, successes
    and refusals together'). Two of 15 live-telemetry rooms carry a large refusal count on the same
    model/queue combination that five sibling rooms carry zero on: `1e162f29` (@foundation-test-11)
    **113 refusals across 570 calls (19.8%)**; `decbf9ea` (vicus-prod-47) **64 refusals across 228 calls
    (28.1%)**. Both ran `gemini/gemini-3.5-flash-lite` on the `review` queue - the same
    model+queue pair as `15b65f2a`, `27f165cf`, `726380ef`, `3fb8ede1` and `ea78bf37`, all at 0
    refusals."
  - "The refusal count is not visible as a `ConversationErrorEvent` inside the room's own event stream -
    `decbf9ea`'s stream (595 events, pulled via `/conversations/<cid>/events/search` paginated through
    `next_page_id`) carries only 7 explicit LLM protocol errors (3 `LLMBadRequestError`, 4
    `LLMRateLimitError`), nowhere near 64. The other 57+ refusals are gateway-tracked content refusals
    that the room's own loop absorbs silently - the model declines, the room does not see an error, it
    just continues, and the call is spent regardless."
  - "The two outlier rooms share a subject-matter domain rather than any dispatch parameter: `1e162f29`'s
    most-touched files are `LoginFunnelTest.php`, `PasswordResetFunnelTest.php`,
    `RegisterFunnelTest.php`, `LogoutFunnelTest.php`, `LoginController.php` (authentication);
    `decbf9ea`'s are `TariffOrdersController.php`, `TariffCheckoutContractTest.php`,
    `resources/js/src/views/panel/tariff-orders/Index.vue` (checkout/payment) - both domains a
    safety-tuned small model plausibly treats differently, while every other room on the identical
    model+queue touched neither and saw no refusals."
  - "There is no failover measured anywhere in this path: both rooms kept running on the same
    `gemini/gemini-3.5-flash-lite` deployment through their full call count (570 and 228 respectively)
    rather than switching to a different deployment after the refusal pattern became apparent - the
    calls lost to refusals (up to 113 in one room) are calls that produced no forward progress and had
    to be repeated on the same model that had just declined."
acceptance: "for a room whose gateway-tracked refusal count crosses a stated threshold within some
  trailing window of calls (a specific number is an implementation choice; the two measured cases show
  problems visible well before 20 refusals), subsequent calls in that room are routed to a different
  model/deployment rather than retried on the one that has been refusing. Verified by: a room
  reproducing the same domain (auth or payment-adjacent code) on the same model+queue afterward showing
  a deployment switch recorded in its own dispatch/goal record, and its refusal count for the remainder
  of the room staying near zero rather than climbing into the double digits the way `1e162f29` and
  `decbf9ea` did."
generated_by: measurement
proposed_on: 2026-09-27
---

# A refusal streak keeps retrying the same model

## What it is

Two rooms out of 15 measured lost a large share of their calls to a model refusing to answer -
`1e162f29` 113 of 570 calls (19.8%), `decbf9ea` 64 of 228 (28.1%) - while five other rooms on the exact
same model (`gemini/gemini-3.5-flash-lite`) and queue (`review`) saw zero refusals across the same 14
days. The two affected rooms both touch a plausibly sensitive code domain (authentication in one,
checkout/payment in the other); the five clean rooms touch neither. Nothing in the measured path
detects a refusal streak and reacts to it - both rooms ran their entire call count on the same
deployment that kept declining, meaning every refused call was pure waste: no forward progress, no
error surfaced to the room itself (the refusal count is gateway-tracked, not visible as a
`ConversationErrorEvent` in the room's own stream - `decbf9ea` shows only 7 explicit LLM errors against
64 gateway-tracked refusals), and no change in what got tried next.

## What it should become

A room that accumulates refusals from one deployment within some trailing window switches to a
different deployment for subsequent calls, rather than continuing to retry the one that has been
declining. The exact threshold and the exact failover target are implementation choices; the two
measured cases (113 and 64 refusals, both climbing well past single digits before the room otherwise
finished) show there is ample room to catch this long before it costs double-digit calls.

## How to check it is done

Reproduce a room touching the same domain (auth or payment/checkout code) on the same model+queue that
produced refusals here, and confirm from its dispatch or goal record that a deployment switch happened
after the refusal pattern appeared, with its refusal count for the rest of the room staying near zero -
contrasted with the 113 and 64 measured in this pass.

## Boundaries

This is about reacting to a refusal streak once it appears, not about predicting which domains a given
model will refuse - no such prediction is proposed or measured here, only the reactive failover.

## Note, 2026-09-27 (agent pass) - not yet moved to done

Implemented in `bridge.py` (not yet deployed - no ssh/Proxmox access from this session, see below):

- `looks_like_refusal(text)` + `refusal_streak(cid)` classify the room's own trailing `MessageEvent`s
  (empty or refusal-shaped, English-marker heuristic) since the gateway's own refusal count needs an
  admin-scoped key this bridge does not hold (`/user/daily/activity` is the same shape as `/spend/logs`,
  already measured 401 for this key - see the comment above `budget_state()`).
- `refusal_streak_recover()` triggers at `REFUSAL_STREAK_NEED = 4` consecutive (env-overridable),
  reuses `next_tier_link` + a new `switch_and_verify` (see the sibling canvas task below) to move the
  room to a different lane, capped at `REFUSAL_SWITCH_LIMIT = 2` switches before it hands the room to a
  person instead of trying a third time. Called from `events_loop` for every `running` room with fresh
  events, alongside `commit_progress_recover`.
- Threshold choice: 4 was picked to catch the pattern "well before 20" as the acceptance asks, in the
  same magnitude as this file's other bounded retries (`RECOVERY_LIMIT=4`, `STALL_REVIVE_TRIES=2`) -
  not re-derived from a distribution of refusal-run lengths, because the gateway-side per-call refusal
  log was not reachable this pass either (same 401 wall).

**Proof done:** a local replay (`.scratch/replay_fixes.py` at the time of this note, not committed -
see the final report) imported the real `bridge.py` the same way `goal-watch.py` does
(`SourceFileLoader`), fed it a synthetic event stream shaped after `decbf9ea` (two clean answers, then
four refusal-shaped ones), and confirmed: `refusal_streak` reports 4 and ignores the clean answers
before it; `refusal_streak_recover` switches lanes and reports what it did; past
`REFUSAL_SWITCH_LIMIT` it stops switching and hands off to a person instead. All local, all synthetic.

**Proof NOT done:** no real room, no replay inside the container - this session had no working ssh key
for devtools LXC 109 and the sandbox refused every `wsl` invocation needed to reach one that does, and
the Proxmox MCP available in this session answered 401 (not configured for this session). Deployment
(bind-mount write + `docker restart oh-telegram`) and the acceptance's own live check (a room
reproducing the auth/payment domain on the same model+queue, showing a switch and a refusal count that
stays low) were not performed. Left in `proposed/`, not `done/`, until someone with host access installs
this, restarts `oh-telegram`, and watches a real or replayed-in-container case.

## Closed 2026-10-11

Fixed by 92ffa709 (archive) ('a refusal streak now switches lanes, and the switch is verified before it is trusted') with cb0f6af4 (archive: «fix: fetch_events filters by kind itself, or 92ffa70's refusal streak…»); tests/test_refusal_streak.py (switch backoff in b6c6c592 (archive: «fix: a failed refusal switch waits out a backoff; a new attempt…»)).
