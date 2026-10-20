---
id: rig-canvas-40-the-condenser-is-tuned-on-a-layer-no-room-reads
project: free-llm
source: measurement
severity: major
depends_on: []
evidence:
  - "the condenser block everyone tunes is not the one rooms run. `GET /api/settings` and
    `/root/.openhands-canvas/settings.json` both report `{enabled: true, max_size: 320, max_tokens:
    70000, keep_first: 6, minimum_progress: 0.3}`, and `bridge.py:canvas_agent_settings()` (line 1235)
    forwards that block verbatim inside the create body. The live room `14d01450` (dispatched
    2026-09-13 13:22:47, state written 14:28:22) persisted `condenser: {max_size: 240, keep_first: 2,
    minimum_progress: 0.1}` with **no `max_tokens` key at all** - every field the SDK's own
    `LLMSummarizingCondenser` default. The room's `meta.json` records `launched_agent_profile:
    {agent_profile_id: 607ced88-…, revision: 79}`: the server builds the condenser from the **agent
    profile**, not from `agent_settings`. Tools, MCP and `agent_context` did come from the request
    (5 tools, 4 MCP servers, 92 skills, a 507-char worktree suffix) - the condenser alone did not."
  - "`/root/.openhands-canvas/agent-profiles/default.json` had drifted back to the stock seed.
    Rev 79 carried `\"max_tokens\": null, \"max_size\": 240, \"keep_first\": 2, \"minimum_progress\":
    0.1`; its own `default.json.bak-toolcost` (rev 19, 2026-09-06) carried 320/70000/6/0.3, and the
    three sibling profiles `backend`/`frontend`/`lite` (rev 74) still do. `default` is the only one
    `active_agent_profile_id` points at. This is verbatim the regression `canvas-agent-profiles`'
    docstring was written about - *\"the stock `default` profile carried none of what we configured in
    settings … condensation by event count (240) instead of tokens\"* - so the tool that exists to
    prevent it has not run since the drift, and nothing re-checks it."
  - "with `max_tokens` unset the trigger is the model's whole context window, and the room rode it
    there. `_effective_max_tokens()` takes `min()` of the condenser's `max_tokens` and
    `agent_llm.effective_max_input_tokens`; with the first unset the second wins, and every deployment
    behind `code`/`reasoning`/`plan`/`review` reports `max_input_tokens: 131072`. The gateway spend log
    for session `14d01450-…` shows the saw-tooth exactly: step 2 = 47 253 input, climbing monotonically
    to step 60 = **127 908** (the window), then step 61 = **7 852 in / 4 703 out** - the condense call -
    then step 62 = 61 782, climbing again to step 97 = 124 100, step 98 = **7 485 in / 3 829 out**, step
    99 = 62 725. It lands at ~62k because the token path targets `max_tokens // 2` = 65 536. Those two
    condense calls are byte-identical to the `usage_to_metrics.condenser.token_usages` persisted in the
    room's `base_state.json`, and `cache_read_tokens`/`cache_write_tokens` are `0` on both. 154 calls,
    88 322 average input, 13.6M input tokens for one room in 66 minutes."
  - "prompt caching is inert, so none of the re-sent history is discounted. `caching_prompt: true` and
    `prompt_cache_retention: \"24h\"` are set on every lane, but the SDK only emits `cache_control` when
    `_supports_explicit_prompt_cache()` holds, which needs an Anthropic-keyed model or a
    `supports_prompt_caching: true` from `/v1/model/info`. Measured on 104: every deployment behind
    `code`, `reasoning`, `reasoning-fb1`, `plan` and `review` reports `supports_prompt_caching: null`
    under providers `openai`, `nvidia_nim`, `openrouter`. In the same 7 days `cache_hit` is **never**
    `True` across 35 873 spend rows (`None` 21 345, `False` 14 528). The raw token counts are the real
    cost; there is no hidden discount making the condenser less valuable than it looks."
  - "but the cost those tokens carry is not money, and that bounds how hard the condenser should work.
    Over the same 7 days (33 555 calls, 727 674 197 input against 2 445 405 output, **297.6:1**) total
    spend is **$0.37** and only 600 calls are billed at all. 78% of the 10 158 failures are
    `RateLimitError` (openrouter 5 456, nvidia_nim 1 134, router-level 1 032, groq 153, openai 104), so
    the binding constraint is **requests per minute** - and a condense is itself an extra request.
    Failure rate does not rise with size: the 30-50k bucket fails 67.9%, the 70-90k bucket 2.6%. And
    the volume is concentrated: **94.3% of all input (649M of 689M) is carried by 23 sessions of 60+
    calls**, averaging 54 510 and peaking at 88 830, while 1 346 sessions under 10 calls average 9 401
    and carry 2.2%."
acceptance: "the condenser that a newly dispatched room actually builds carries the configured window,
  verified by reading `agent.condenser` out of that room's own `base_state.json` rather than out of
  `/api/settings`; and one real dispatched room runs to completion under it without losing its task,
  with its spend-log trajectory showing the saw-tooth bounded near 70 000 instead of 131 072.
  Verified by: `rig/condenser-lives-on-the-agent-profile.py` reporting all four profiles already at
  target on a second run, and the per-step `prompt_tokens` query in this file re-run over the new
  room's `session_id`."
generated_by: measurement
---

# The condenser was tuned for a month on a layer no room reads

The question this was opened on was whether the condenser's 70 000-token trigger sits too high for
traffic that averages 40-49k. The measured answer is that **the 70 000 was never in force**. It is
written in `settings.json`, returned by `GET /api/settings`, forwarded by the bridge in every create
body - and discarded, because the agent-server builds the condenser from the *agent profile* named in
`launched_agent_profile`, and that profile had drifted back to the SDK's stock defaults with
`"max_tokens": null`.

So the condenser was not "configured above where our traffic lives". It was configured **at the
context window**, 131 072, because an unset `max_tokens` falls through to
`agent_llm.effective_max_input_tokens`. The one room running while this was measured demonstrates it
end to end: it climbed from 47k to 127 908 in twelve minutes, condensed once, climbed again to
124 100, condensed again. Two condenses in 154 steps, each one arriving only after the room had
already spent ~60 steps carrying more than 70 000 tokens of history per step.

## What was changed

`rig/condenser-lives-on-the-agent-profile.py` puts the configured block back on the profile rooms
launch from. It is idempotent - a profile already at target is skipped and its revision is not bumped -
and it changes **only** the `condenser` key:

```
[ok] default   max_tokens=None/max_size=240 -> max_tokens=70000 max_size=320 keep_first=6 min_progress=0.3 (rev 79 -> 80)
[ok] backend   already 320/70000/keep6 (rev 74) - skipped
[ok] frontend  already 320/70000/keep6 (rev 74) - skipped
[ok] lite      already 320/70000/keep6 (rev 74) - skipped
```

Durable the same way the system suffix is: the profile store is `/root/.openhands-canvas/agent-profiles/`,
a host bind mount (`/root/.openhands-canvas` → `/home/openhands/.openhands`), so the change survives a
container recreate. Mode `0600` preserved; `default.json.bak-condprofile` sits beside it.

A probe conversation created from the profile and deleted again confirmed the wiring reaches a room:

```
condenser on a NEW room: {"max_size": 320, "max_tokens": 70000, "keep_first": 6,
                          "minimum_progress": 0.3, "kind": "LLMSummarizingCondenser"}
```

## Why 70 000 and not lower

This is the part worth being plain about: **a lower trigger would not have saved money, because the
input side costs almost nothing.** 725M input tokens for $0.37 a week. The condenser's value on this
rig is not spend - it is keeping the 23 long rooms that carry 94.3% of all input from riding the
context window, and not paying for that with extra requests on lanes whose failures are 78%
`RateLimitError`.

70 000 sits above the working size of ordinary traffic (`code` p75 = 70 402, p90 = 79 115; `reasoning`
p75 = 53 620, p90 = 59 161) and below the peaks of the long rooms (88 830 average peak). The 1 346
short sessions averaging 9 401 tokens will never trigger it. Going to, say, 45 000 would fire on
roughly half of all work calls to save a resource that is free, and would roughly triple the number of
condense calls on lanes that are already rate-limited.

| tier | calls | avg in | p50 | p75 | p90 | p95 | max | >70k |
|---|---|---|---|---|---|---|---|---|
| reasoning-fb1 | 6 555 | 44 797 | 37 803 | 58 507 | 64 297 | 72 613 | 81 414 | 414 |
| reasoning | 3 715 | 40 645 | 43 977 | 53 620 | 59 161 | 67 566 | 127 908 | 132 |
| code | 2 193 | 48 461 | 52 677 | 70 402 | 79 115 | 82 608 | 167 350 | 557 |
| plan | 2 022 | 48 930 | 48 370 | 57 436 | 85 340 | 107 394 | 127 439 | 288 |
| review | 930 | 41 868 | 38 885 | 65 525 | 83 962 | 91 690 | 128 108 | 201 |

## Expected before/after, and what still has to be watched

The trajectory above makes the prediction arithmetic rather than a guess. The token path condenses to
`max_tokens // 2`, so the saw-tooth moves from **62k↔128k (mean 88 322)** to **35k↔70k (mean ≈52k)** -
about **41% less input per step in long rooms**, which is where 94.3% of all input is. The cost is
roughly twice as many condenses (the band it must re-climb halves from 66k to 35k): in that 154-step
room, ~4-5 condense calls instead of 2, each ~7.7k in / ~4.3k out and one extra request - under 2% more
requests.

Two things to watch on the first room that runs under it:

* `minimum_progress` moves 0.1 → 0.3. On the token path, dropping 70 000 to 35 000 forgets about half
  the tokens and should clear 30% of events comfortably - but a view dominated by one huge tool
  observation could forget few enough events to raise `NoCondensationAvailableException`. It would show
  in the room's log as a refused condensation, not as a crash.
* `keep_first` moves 2 → 6, which protects the task brief that a condensing room is most likely to
  forget. That is the direction we want, and it is why 320/70000/6/0.3 was restored wholesale rather
  than only `max_tokens` being set.

## Measured after, on real traffic

No room existed after the fix, so one was dispatched: **`2151c8b0`**, `kontrl-ts-16e-vue-components-lang-ts`,
through `review-server.dispatch_task()` — the same function, the same `source: panel-dispatch`, the same
`worktree: True` that produced the "before" room. Agent profile rev **80**, so of the seven ways `default`
had drifted, the condenser is the **only** one that differs between the two rooms. A second, `93547f2e`
(`vicus-e2e-60`), followed at 15:29 under rev 81.

Its own `base_state.json`, which is what the acceptance line asks for rather than `/api/settings`:

```
condenser: {"max_size": 320, "max_tokens": 70000, "keep_first": 6, "minimum_progress": 0.3,
            "hard_context_reset_max_retries": 5, "hard_context_reset_context_scaling": 0.8,
            "kind": "LLMSummarizingCondenser"}
launched_agent_profile: {"agent_profile_id": "607ced88-…", "revision": 80}
```

The saw-tooth, from the same per-step `prompt_tokens` query (work calls only, the condense call and the
one-token title call excluded from the averages):

| room | profile rev | calls | condenses | mean in | min in | **peak in** |
|---|---|---|---|---|---|---|
| `14d01450` *before* | 79 | 237 | 3 | **85 401** | 32 592 | **127 908** |
| `2151c8b0` *after* | 80 | 104 | 3 | **55 814** | 31 431 | **79 973** |
| `93547f2e` *after* | 81 | 30 | 1 | **55 568** | 33 125 | **75 404** |

**−34.6% input per step, and the peak comes off the context window.** The prediction was −41% to a mean
of ~52k; the measurement is −34.6% to 55.8k, and the gap has a cause worth writing down (below). The
three condense calls in `2151c8b0`, each the small-in/large-out row the "before" trajectory showed:

```
48 | 78055 |  119        47 | 79309 |  143        99 | 79973 |  785
49 |  9175 | 2106  <--   78 |  9051 | 2833  <--  100 |  5167 | 1375  <--
50 | 53740 |  492        79 | 54272 |  994       101 | 53430 |  659
```

and byte-identical in the room's own `usage_to_metrics.condenser.token_usages`, the same cross-check the
"before" evidence used:

```
condenser calls: 3
   in 9175 out 2106 cache_read 0
   in 9051 out 2833 cache_read 0
   in 5167 out 1375 cache_read 448
```

### Why the band is 53k↔80k and not 35k↔70k

The prediction treated `prompt_tokens` at the gateway and the condenser's own token count as the same
number. They are not, and the SDK says so itself:

```
llm_summarizing_condenser.py:144  Condenser token limit exceeded: total_tokens=70112 max_tokens=70000 events=92
llm_summarizing_condenser.py:144  Condenser token limit exceeded: total_tokens=70768 max_tokens=70000 events=109
llm_summarizing_condenser.py:144  Condenser token limit exceeded: total_tokens=70118 max_tokens=70000 events=69
```

The 70 000 is enforced exactly, on the **event view**. What the gateway bills is that view plus the fixed
per-step block this rig has already measured at 18.9k (4.2k of system prompt, 14.7k of tool schemas), and
the trigger is evaluated after a step whose observation has already landed — so the billed peak sits
~8-10k above the setting and the billed floor sits ~18.4k above `max_tokens // 2`. Both ends move
together, which is why the *comparison* holds even though the absolute prediction was low: 128k → 80k at
the peak, 62k → 53k at the floor.

### The two things to watch, watched

* **`minimum_progress` 0.3 did not refuse a condensation.** `NoCondensationAvailableException` appears
  **0** times in 90 minutes of `agent-canvas` logs across both rooms and four condense events; the
  smallest view it condensed had 46 events, the largest 109.
* **`keep_first` 6 kept the brief.** After three condensations `2151c8b0` is still working its own task —
  the first user message (`Take \`kontrl-ts-16e-vue-components-lang-ts\` in \`kontrl\`…`) is inside the
  kept prefix, and the room's actions after each drop continue the same work rather than re-deriving it.
  `93547f2e` settles it: it condensed once and then **ran to `finished`** on the task it was sent, ending
  with `submit_task_outcome_v1 {state: "done", acceptance_quote: "e2e vicus → 61 passed | 18 skipped
  (4.6m), exit 0 …"}`. A room that had forgotten its brief could not have quoted that task's acceptance.

### The cost, as predicted

2 condenses per 154 calls became 3 per 104 — **1 per 35 steps instead of 1 per 77**, i.e. 2.2× as often,
against a prediction of "roughly twice". As a share of requests on rate-limited lanes: 2.9% of this
room's calls were condenses against 1.3% before, **+1.6 percentage points** — inside the "under 2% more
requests" the change was accepted on.

## Two findings left standing, deliberately not acted on

1. **`default` is drifted in six more ways than the condenser.** Against `settings.json` it also has
   `tools: []`, `mcp_server_refs: null` (i.e. *all* MCP servers exposed), `disabled_skills: []` against
   a long deny-list, `system_message_suffix: ""` against the 2 341-byte `/etc/openhands/system-suffix.md`,
   `enable_sub_agents: false` against `true`, and `enable_switch_llm_tool: true` against `false`. Rooms
   the **bridge** dispatches are unaffected - they send their own tools, MCP and `agent_context` - but a
   conversation started from the **canvas GUI** gets the bare seed, including no language directive.
   `canvas-agent-profiles` restores all of it from `settings.json` in one run; it was not run here
   because it changes what GUI conversations may reach, which is well outside "change the condenser and
   measure it".
   **Closed by `rig-canvas-48`** on the owner's decision. Two corrections came out of doing it: the
   exposed path is not only the GUI — `review-server.dispatch_task()` also sends `agent_profile_id` and
   no `agent_settings`, so every `panel-dispatch` room was taking the bare seed too (`14d01450` and
   `2151c8b0` both persisted a 507/496-byte suffix that is only the worktree note); and
   `canvas-agent-profiles` would have written `{{DEFAULT_LANG_CLAUSE}}` verbatim, because the disk file
   it reads became a template earlier the same day under `rig-i18n-28`. It needed no change to keep the
   condenser — it copies that block from `/api/settings`, which was never the drifted layer — but it did
   need one for the suffix.
2. **Nothing re-checks the profile.** `canvas-agent-profiles` writes the right values and
   `canvas-lane-follow` preserves them through its GET→POST round-trip, so neither is the wiper; the
   revision went 19 → 79 with no record of what reset it (a GUI save, or a room using the
   `self-infrastructure` skill, are both plausible - that skill's own notes name
   `/root/.openhands-canvas/settings.json` as the place to change settings, which is the layer that
   does not win). Until something asserts it, this can drift back silently and nothing will say so -
   the whole reason it went unnoticed for a month is that `/api/settings` kept reporting the value the
   owner intended. **Still open.** Re-running `rig/condenser-lives-on-the-agent-profile.py` after the
   `rig-canvas-48` run reports all four already at target (rev 82/76 — `canvas-lane-follow` had moved
   `llm_profile_ref` from `reasoning` to `review` in between and preserved everything else), which is the
   second half of this task's acceptance; it is still a thing somebody has to run rather than something
   that shouts.
