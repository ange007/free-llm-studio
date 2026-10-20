---
id: rig-model-2026-09-29-escalation-has-no-model-stronger-than-the-one-that-failed
project: free-llm
source: owner
severity: important
depends_on: []
evidence:
  - "Owner-measured failures (2026-09-29): pie-js-12-s1-history-serialize (room 5ea30d19) 'partial' with
    a real TS syntax FAIL after 3 review rounds and 1 escalated fix round; pie-js-15 'done' but with new
    TS errors; kontrl-tariff-34-benefits-not-editable (room aa43442d) still 2 red tests after 3 escalated
    fix rounds; vicus-prod-47-no-checkout (room 479478ed) 3 review rounds still 'changes'."
  - "escalation_lane() (bridge.py:17376-17393) sends a failed room's retry to `reasoning` (fallback
    `plan-paid`). Before this task, `reasoning`'s chain was nvidia_nim/nvidia/nemotron-3-super-120b-a12b
    primary, nvidia_nim/openai/gpt-oss-20b fallback-1 - quality-index coding axis 22.3-30.3 for
    gpt-oss-20b (`imputed`), no agentic/coding score recorded for nemotron at all. Room 5ea30d19's own
    exact failing case (packages/core/src/history.ts, `interface SerializedStep = ... | ...` - invalid
    TypeScript, tsc TS1005/TS1109/TS2322/TS2339) was handed to reasoning-fb4 (gpt-oss-20b, the model the
    room had already failed on) as the exact control: it timed out completely, HTTP 000 after 180s, no
    answer at all."
  - "Catalogue survey (model-catalog, model-context-bench, quality-index.json) of every model the rig's
    enabled providers (nim, openrouter-free, groq, mistral, cohere, google) actually serve today found
    nim's own moonshotai/kimi-k3 as the strongest candidate reachable with an existing key: quality-index
    agentic 82.1 / coding 73.8 / overall 76.0 (benchlm, `supported` evidence), 1,048,576-token context,
    tool-calling. None of the owner's suggested examples (qwen3-coder-480b, deepseek-v3.x/r1 non-flash,
    llama-4-maverick, mistral devstral) are in this rig's live nim/openrouter-free/groq catalogue at all
    - the survey used what the providers actually list, not the suggested names."
  - "Proved live, not read off the catalogue: model-context-bench --tools-only nim:moonshotai/kimi-k3 -
    tool call 3/3, direct 3/3. model-context-bench (full-size, ~29,830-token payload) - 1/1 exact
    (p50 4.0s). The real failing case: asked kimi-k3 (over the live gateway, model `review-static-fb4`,
    an existing deployment - no new key or route) for the corrected packages/core/src/history.ts; it
    changed `interface SerializedStep = ...` to `type SerializedStep = ...` and nothing else (88.5s,
    5,827 total tokens). Validated with `sk-run validate pie-js packages/core/src/history.ts
    --in=kimitest1` in a scratch git worktree cut from room 5ea30d19's own branch on VM 105
    (.worktrees/kimitest1/pie-js, removed after): baseline (original file) reproduced the exact FAIL;
    kimi-k3's answer validated OK, 0 fail, tsc program=387 files."
  - "Two real bugs in `model-plan` were why the fleet's own scoring never surfaced this candidate on its
    own, both fixed and unit-tested (tests/test_model_plan_selection.py, 4 new tests, all green;
    30/32 -> 32/32 total): (1) the pin-resolution loop in `main()` matched a pin by substring against the
    *stringified* deployment it found and stopped at the first hit in catalogue order - opencode-go's
    unrelated, rate-limited `kimi-k3` subscription copy (`model_capacity.kimi-k3: 16`, deny-listed
    everywhere but `plan-paid`) shadowed nim's `moonshotai/kimi-k3` because \"kimi-k3\" is a substring of
    both. Fixed with `resolve_pinned_candidate()` (exact match first, substring fallback second).
    (2) `cap_for()`'s `model_capacity` lookup was the same bare-substring match with no provider scope,
    so opencode-go's 16/day figure attached to nim's ~57600/day `moonshotai/kimi-k3` and made it read
    '16 requests a day ... spent'; a stale auto-deny with that exact reason text had already been written
    to providers.yaml by the same bug before the fix landed. Fixed with `capacity_for()`, which accepts
    a `{value, providers}` scoped form (deny already had this shape; model_capacity did not) - the lifted
    stale deny and the rescoped `model_capacity.kimi-k3` entry are in the same providers.yaml diff."
  - "The promotion itself did not ship live: once both bugs were fixed and a fresh, clean run put
    kimi-k3 at review-static's primary and reasoning/code/review's fallback-1 by unforced ranking (no
    pin needed - it already out-scores gpt-oss-20b), six separate live calls through the litellm proxy
    over ~25 minutes (aliases reasoning-fb1, review-static, review-static-fb4's old name) all hung to a
    full `aiohttp.client_exceptions.SocketTimeoutError` (litellm log: 'chain_deadline: ... time
    taken=241.52 seconds'), while `model-context-bench --tools-only`'s *direct* call to the same
    deployment (bypassing the proxy) answered 3/3 in the same window. This is a fresh, live symptom, not
    a catalogue fact - the same deployment answered correctly three times earlier the same day (the
    tool-call probe, the full-size probe, and the real 88.5s history.ts fix) before it carried any of
    these positions. `model-repair --force` does not cover `review-static` (not an agent lane it
    watches), so nothing self-heals this one automatically the way it did moments later for `review`
    (which model-repair found BAD and re-pinned to `gemini-3.5-flash-lite` on its own, unprompted, mid-
    session - unrelated to kimi-k3, nemotron itself was intermittently failing live verification under
    the same heavy request volume this investigation put on the shared nim account today)."
  - "Reverted to the pre-task deployment for safety: a new, dated `deny.nvidia_nim/moonshotai/kimi-k3`
    entry (`recheck_after: 2026-10-02`) records the proxy-hang finding precisely (what was measured, when,
    that direct calls worked) and keeps model-plan from re-promoting it until it is re-verified. Live
    config.yaml is back to nemotron primary / gpt-oss-20b fallback-1 for reasoning (and the equivalent
    pre-task heads for code/review/review-static), functionally identical to session start; providers.yaml
    and model-plan carry the two tested bug fixes and the accurate new deny. md5 parity confirmed both
    ways: live gateway files == this commit's copies (model-plan bcce97b5..., providers.yaml
    48c635ec..., config.yaml 9b22d197...)."
  - "Paid-reserve estimate (LiteLLM_SpendLogs, reasoning-family rows by session_id, 2026-09-29): a typical
    escalated fix round is far larger than one completion - the condenser resends the accumulating
    context every agent step, and a room's fix round ran 115-650 such steps. Measured per room:
    5ea30d19 (1 round) ~16.73M tokens; aa43442d (3 rounds) ~33.35M tokens total, ~11.12M/round;
    479478ed (3 rounds) ~61.47M tokens total, ~20.49M/round. Average ~16.06M prompt + ~55.9k completion
    tokens per round. At current OpenRouter list prices (no caching applied - this is the ceiling, not
    the caching-optimized figure): deepseek/deepseek-v3.2-exp ~$4.36/round (~$87/mo at 20 escalations);
    qwen/qwen3-coder-plus ~$10.62/round (~$212/mo); anthropic/claude-sonnet-4.5 ~$49.00/round (~$980/mo)."
acceptance: "a free model measurably stronger than the escalation lane's prior head is live on
  `reasoning` and proven with model-guard/model-context-bench and a real failing case, OR (if a live
  reliability blocker is found) the finding, the fix for whatever blocked it, and a dated recheck are
  filed and the config is left in its prior, proven-safe state - not proven by re-reading the plan, by a
  live probe and a real fix-request/validate round-trip."
generated_by: measurement
proposed_on: 2026-09-29
---

# The escalation lane has no model stronger than the one that failed

`escalation_lane()` sends a room's second attempt to `reasoning`. Before today, `reasoning`'s chain was
exactly as weak as `code`'s: nemotron-3-super-120b-a12b primary, gpt-oss-20b fallback - the same
gpt-oss-20b family every free room already writes with. An escalation is supposed to be a stronger
attempt; measured against 5ea30d19, aa43442d and 479478ed, it plainly was not.

## What the survey found

Of every coding-capable model the rig's enabled providers (nim, openrouter-free, groq, mistral, cohere,
google) actually list today - not the owner's suggested names, none of which this account's catalogue
carries - nim's own `moonshotai/kimi-k3` is the strongest: quality-index agentic 82.1, coding 73.8,
overall 76.0, a million-token context, tool-calling, and no new key or route (it is already deployed as
`review-static-fb4`). Proved directly, three times, before anything else touched it: a tool-call probe
(3/3), a full-size context probe (1/1 exact), and the real failing case from room 5ea30d19 - it changed
one invalid line (`interface SerializedStep = ...` to `type SerializedStep = ...`) and nothing else, and
`sk-run validate` confirmed the fix in a scratch worktree while the control (gpt-oss-20b, the model the
room already failed on) could not answer the same request at all inside 180 seconds.

## Why the fleet's own scoring never found this on its own

Two bugs in `model-plan`, both narrow, both now unit-tested:

1. **Pin resolution matched the wrong candidate by substring.** A pin naming `moonshotai/kimi-k3` also
   matched opencode-go's unrelated, rate-limited, deny-listed `kimi-k3` subscription copy, because the
   old loop tested `candidate.id in str(pin) or str(pin) in candidate.id` against a stringified
   deployment dict and stopped at the first hit. `resolve_pinned_candidate()` tries an exact match
   (the pin's model string, its provider prefix stripped) first.
2. **`model_capacity` had no provider scope, unlike `deny`.** `cap_for()`'s substring match let
   opencode-go's `kimi-k3: 16` (requests/day) attach to nim's entirely different `moonshotai/kimi-k3`
   (~57,600/day), making it read "16, spent" - which a live pass then wrote back as a permanent
   `deny` entry using that exact, wrong number. `capacity_for()` accepts the same `{value, providers}`
   scoped shape `deny` already used; `model_capacity.kimi-k3` moved to it in the same providers.yaml
   diff, and the stale deny it had produced was lifted.

Both are `tests/test_model_plan_selection.py` additions: written red against the pre-fix code (an
`AttributeError` for the new functions, then the actual wrong-candidate/wrong-capacity result once the
functions existed), green after. 32/32 pass in the full file, including every pre-existing test.

## Why the promotion is not live yet

Once both bugs were fixed, kimi-k3 won `review-static` (primary) and `reasoning`/`code`/`review`
(fallback-1) by the planner's own unforced ranking - no pin needed at all, and none was kept (a pin
turned out to resolve inconsistently between a `--tier`-scoped run and a full one, for reasons unrelated
to the two bugs above; not worth carrying forward once ranking alone got there). But once deployed, six
separate live calls through the proxy over about 25 minutes all hung to a full socket timeout
(`chain_deadline` exhausted at ~241s), while a *direct* call to the same nim deployment, bypassing the
proxy, answered fine in the same window. The same deployment had answered three separate live probes
correctly earlier the same day, before it carried any of these positions. This reads as a fresh,
current problem - proxy-to-this-deployment specifically, not the model or the provider account broadly
(nemotron itself also degraded to falling through to gpt-oss-20b under the same session's heavy
request volume, and recovered) - not a permanent property to route around.

Given a tier whose *only* answer hangs the full chain deadline (review-static's own fallbacks never
even got a turn), shipping this while it was reproducibly failing was not defensible. The config was
reverted to its pre-task state (confirmed by md5 both ways) and a dated, precise deny
(`recheck_after: 2026-10-02`) was written so `model-plan`'s normal machinery leaves it alone until it is
re-verified, rather than silently re-promoting a route nobody has re-checked.

## What shipped today, and what did not

**Shipped:** `resolve_pinned_candidate()`, `capacity_for()`, the lifted stale deny, the rescoped
`model_capacity.kimi-k3` entry, four new regression tests. These are correct independent of kimi-k3's
current reachability and matter for the next model this happens to (the bare-name-collision pattern is
generic, not specific to this one model).

**Not shipped:** kimi-k3 anywhere in the live chain. The next step, once `recheck_after` passes or a
manual re-check clears it sooner: re-run the same model-context-bench probes and the real-failing-case
round-trip used here; if it answers cleanly, drop the deny (or let it expire) and run
`model-plan --apply --write` - the planner will put it back at review-static/fallback-1 on its own, the
same way it did today.

## Paid-reserve estimate (out of scope to spend, in scope to measure)

A typical escalated fix round is not one completion - the condenser resends the accumulating context
every agent step, and the three measured rooms ran 115-650 such steps per round. Average across
5ea30d19, aa43442d, 479478ed: ~16.06M prompt + ~55.9k completion tokens per round (LiteLLM_SpendLogs,
reasoning-family rows, grouped by `session_id`). At current OpenRouter list prices, uncached (a ceiling,
not what caching would bring it to):

| model | $/round | $/month at ~20 escalations |
|---|---|---|
| deepseek/deepseek-v3.2-exp | ~$4.36 | ~$87 |
| qwen/qwen3-coder-plus | ~$10.62 | ~$212 |
| anthropic/claude-sonnet-4.5 | ~$49.00 | ~$980 |

The paid limit was not changed. This is a measurement for the owner's own decision, not a request to
raise it.

## Out of scope

- `plan`/`review-static`'s dependence on openrouter-free (paused today, daily allowance spent) and
  mistral (HTTP 402, payment required) - both pre-existing, unrelated to this task, and neither blocks
  `reasoning` specifically.
- The same bare-name-collision pattern exists independently in `model-usage-json`'s own `allowances()`
  (tests/test_model_usage_allowances.py already documents "substring match, first match in the file's
  own order wins" as the accepted behaviour there) - worth a look, not touched here.
- `model-repair`'s coverage does not include `review-static`; whether it should is a separate question.

## 2026-09-30 note from s3 of the worsening-rounds task

Not closed: its acceptance wants a stronger free model proven live on a real failing case. s3 adds the lane
where that model now belongs: `strong` (fix rounds rotate onto it after 2 failed rounds). When the kimi-k3
`recheck_after` (2026-10-02) passes and the probes clear, the planner seats it on `strong` by itself; close
this task then, with the round-trip proof.

## Closed 2026-10-13 (triage): merged into rig-model-2026-10-03-lanes-serve-their-weakest-model

Every requirement and acceptance item was carried to the target under `## Merged from rig-model-2026-09-29-escalation-has-no-model-stronger-than-the-one-that-failed.md (2026-10-13)`.
