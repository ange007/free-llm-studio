---
id: rig-model-2026-10-04-gateway-p2-an-exhausted-lane-waits-for-its-earliest-return
project: free-llm
source: operator
severity: major
status: done
depends_on: [rig-model-2026-10-04-gateway-p4-the-no-stall-invariant-is-a-test-and-three-live-numbers]
evidence:
  - "Access log 2026-10-03 11:00 .. 10-04 11:00 EEST: 3,125 of 7,950 POST /chat/completions (39.3%) answered 429 in the
    flood night (peak 676 an hour against 161 successes); since widen_lane (10:06) 22 of 968 (2.3%). The router's own
    'No deployments available' line (router.py:6538) is one line per FALLBACK LEVEL, not per request (11,095 lines for
    3,125 failed requests): the review's correction of the design's count."
  - "'Try again in 60 seconds' is the configured cooldown_time, not the time remaining (CooldownCache.get_min_cooldown
    returns the shortest configured duration); the router never waits."
  - "rpm_gate (the existing wait) did NOT 'never wait': 21 'waited N ms and got budget' lines (6.8-24.9 s) and 6 'stayed
    saturated' in the same 24 h; its conclusion still holds - 27 engagements in thousands of completions, and '500
    eligible, 0 waited' since 10:06 - because it decides once, before the call, and never sees a chain that goes bad
    during the walk."
  - "A room's SDK retries a 429 with tenacity exponential backoff (8-64 s) and reads no header: Retry-After would change
    nothing for it (review row 8), so the 'until T' sits in the error text, for a human."
  - "Review: docs/research/2026-10-04-gateway-no-stall-design-review.md (it wins over the design where they differ)."
acceptance: "(1) lane_wait wraps Router.acompletion (the proxy calls it once per chat request; the fallback recursion never
  goes through it) - tier 1b, real litellm 1.99.0: a three-link lane with every link cooled, the earliest return seconds
  away: the room request sleeps exactly once (counted), inner levels do not sleep, and it is answered; (2) with the
  earliest return past the bound it gets one 429 whose text says 'out of quota until <ISO T>' and does not sleep; (3) the
  bound is min(deadline, start + CHAIN_SECONDS) - MIN_LINK_SECONDS: an oh-telegram-* request to lead (900 s budget) never
  waits more than 220 s; (4) streams, non-room callers and the master key never wait, and a client hang-up cancels the
  sleep (CancelledError propagates, the lane's queue is not left held); (4b) after one cooldown end with 20 waiters on one
  lane, at most one waiter re-walks per stagger tick; (5) rpm_gate.py is DELETED in the same change, with its five scripts
  - lane_wait replaces it, never both: the callbacks stay at nine, model-plan lists lane_wait in the place of rpm_gate and
  never both; (6) metric: during the next all-cooling episode every caller 429 on a room key is preceded by a
  'lane_wait: gave up ... out of quota until T' line (llm-stats --stall); (7) owner decision on rpm: a model at its limit is
  filtered by the router and lane_wait does the waiting - tier 1b: with every link at its rpm the request waits for the
  window and is answered."
generated_by: claude
proposed_on: 2026-10-04
built_on: 2026-10-04
---

# An exhausted lane waits for its earliest return instead of failing at once

## What was built (as the review changed it)

`devtools-stacks/litellm/lane_wait.py` (312 lines, replaces `rpm_gate.py`, 498 lines, deleted in the same change):

- ONE class-level wrap, `Router.acompletion`, installed once (`_rig_lane_wait`). Not `async_function_with_fallbacks`: litellm
  re-enters that on every fallback hop, so the design's seam would have slept mid-chain (tier 1b proves one wait, not one
  per level).
- After a failed walk it computes the earliest return from what the router and the gateway already know - a cooling
  deployment's `timestamp + cooldown_time` (router.cooldown_cache) and a spent provider's return (`quota_gate.spent_now`);
  when some link is neither cooling nor spent (an rpm ceiling, a 429 not yet cooled) there is no known return and
  a 2/4/8/15/30 s backoff stands in. It does NOT classify by exception class: litellm re-raises the HEAD's own error at the
  end of a failed chain, so a head Timeout hides that every link is cooling.
- Bound `min(rig_chain deadline, start + CHAIN_SECONDS) - MIN_LINK_SECONDS` (220 s): never derived from the 900 s `lead`
  budget; `CHAIN_SECONDS` stays 240 (270 is a separate, measured change).
- Room keys (`room-<cid8>-`) and `oh-telegram-*` only, `stream=False` only (so a started stream is never re-run - test
  scenario (e) is gone by construction). Master key, interactive keys, client errors (4xx but 408/429) and
  `chain_deadline` stops never wait.
- Stagger: one `asyncio.Lock` per lane (FIFO); each woken waiter re-reads the earliest return, is released one per
  `LANE_WAIT_STAGGER` (1 s), and a waiter whose link was cooled again by the one before it goes back to sleep without
  walking.
- `LaneOutOfQuota` is a `litellm.RateLimitError` (429). Journal: `lane_wait: waited: <lane>, <key> was answered after N s and
  M walk(s)` and `lane_wait: gave up: ... out of quota until <ISO T>`.
- `chain_deadline.py` gained `chain_clock()` (the clock exists before the first link); `model-plan` ensures `lane_wait.handler`
  in the place of `rpm_gate.handler` (never both); `model-bootstrap`, `hosts.toml`, TROUBLESHOOTING, `litellm-memory-watch`
  and two docstrings no longer name rpm_gate.

## Outcome

Built and tested on 109 (slot `gw-nostall`), NOT installed. Install script
`rig/.gateway-no-stall-lane-wait-and-latency-plan.py` (see the P3/P4 outcomes for the other files it carries).

- Callbacks in `litellm_settings.callbacks`: 9 before (lead_gate, last_chance_gate, strip_thinking, rpm_gate, cooldown_bound,
  local_window, stream_deadline, chain_deadline, quota_gate), 9 after (lane_wait takes rpm_gate's place). Router wraps added:
  one (`Router.acompletion`); the design's version added four.
- Deleted: `rpm_gate.py`, `.rpm-gate-test.py`, `.rpm-gate-cost.py`, `.rpm-gate-live.py`, `.rig-model-91-race-check.py`,
  `.rig-model-91-concurrency-flash3.py`, the `RPM_WAIT_*` text in chain_deadline's docstring and the rpm_gate paragraph of
  TROUBLESHOOTING. Left (history only, they name rpm_gate in comments): `.rig-model-63-*`, `.rig-model-2026-09-15-router-chain-race-check.py`.
- Tests: tier 1b `tests/test_gateway_no_stall_router.py` (12, real litellm 1.99.0, a local HTTP stub behind the real openai
  handler): one wait per request, no extra failure counts, 429 with the time, the 220 s bound for lead, no wait for a
  stream / non-room / master key, hang-up cancels, 20 waiters released one per tick, a link at its rpm is not offered and an
  all-at-rpm lane waits for the window, plus the P4 slow scenarios. Tier 1 `tests/test_lane_wait.py` (19).
- Live metrics to watch after install: `journalctl -u litellm | grep "lane_wait:"` (waited / gave up); `llm-stats --stall`
  (caller-visible 429 per hour from the access log, baseline 2.3% since widen_lane; "no lines" is said, never 0%);
  every room-key 429 preceded by a `gave up` line; no `Traceback` with `lane_wait` in it.
- Not exercised live (nothing is installed): the proxy's own `Router.acompletion` call with a real room key, and the
  `metadata.user_api_key_alias` the wrap reads (read from litellm_pre_call_utils.py:1335, `data["metadata"].update(...)`).

## Pre-install review fixes (docs/research/2026-10-04-gateway-no-stall-preinstall-review.md, GO-with-fixes)

- A waiter re-checks its bound after it gets the lane lock: past `bound` it raises the "out of quota until T" 429 (or the
  original error when no return time is known), so a long queue never carries a waiter past 220 s (tier 1, 30 waiters).
- `review-static` and `arbiter` (direct bridge calls on the shared key, 150 s client timeout) never wait: `NO_WAIT_LANES`
  (chosen over a caller header because it is the simplest and those two lanes are the known cases).
- The docstring no longer claims a client hang-up cancels the sleep: a non-streaming client that left keeps its waiter until the bound.
- The install script holds `/run/model-plan.lock`, changes the callbacks line last, leaves rpm_gate.py on disk and deletes it
  only with `--remove-rpm-gate --apply` after the restart is verified; rollback mirrors that and ends with `model-plan --apply --write`.
