---
id: rig-model-2026-09-21-a-probe-asks-a-model-that-just-answered-a-real-request
project: free-llm-studio
source: owner-report
severity: major
evidence:
  - "Measured on the gateway 2026-09-21, over the five days the rig dispatched nothing (09-17..09-21):
    **2,230 calls and 9,611,934 tokens carrying no key alias** - background tooling, not rooms. Rooms in
    the same window: zero until today. `rig-overseer` made 4 calls, `oh-telegram` 5."
  - "The shape of that traffic, from the same spend logs: **1,949 calls at 513 prompt tokens or fewer**
    (the cheap probes) and **252 calls between 20,259 and 37,578 prompt tokens**, each answered with
    30-80 completion tokens. The 252 are most of the 9.6M."
  - "Those 252 are `model-context-bench`: `TARGET_CHARS = 120000` (\"~30k tokens: the size we actually
    work at\"), real project files concatenated, three attempts per route, run nightly by
    `model-bench-refresh.timer`. They use `litellm_proxy_master_key`, which is why no room alias appears
    on them."
  - "`llm-verify` takes over 180 seconds for one pass of 13 lanes and makes a call per lane; measured
    2026-09-21, it reported `plan` 1.4s, `reasoning` 2.3s, `review` 1.1s, `code` 39.8s - and `plan-paid`
    as the only failure."
  - "None of it is demand-driven. The timers fire on a clock: `model-bench-refresh` nightly,
    `model-repair` every 2h, `model-refusals` every 10min, `model-daily-cap` every 30min, `model-guard`
    every 45min, `openrouter-watch` every 15min (`systemctl list-timers` on 104)."
  - "The gap is specific, not general. `model-health` already measures **passively**, reading
    `LiteLLM_SpendLogs` and making no calls at all, and it already excludes LiteLLM's own health-check
    traffic with the comment: \"The monitoring is not work: 3,938 of today's 12,627 requests came from
    LiteLLM's own health check, and for six Gemini models it was 100% of the traffic the daily cap then
    denied them for.\" `model-context-bench` does have a freshness clock (a route benched within 7 days
    is skipped) - but it is keyed on *when it was last benched*, never on *whether the model has just
    served a real request successfully*."
acceptance: "A model that has served a real request successfully since the last probe is not probed again
  on the next pass; probing concentrates on routes that erred, were denied, or have never been seen
  working. Proven by running a pass after a day of live traffic and showing the probe count falls to the
  routes with failures, and that a route which errs is still picked up on the following pass."
generated_by: owner-report
proposed_on: 2026-09-21
priority: P2
estimate_h: 2
triage: "model-guard `live_traffic` (639) covers lane level; model-context-bench/model-widen lack per-route \"served ok\" skip. Residual only (2026-10-13)"
---

# Ask the ones that failed, not the ones that just worked

The owner's rule, in their words: if a model is in use right now, or has answered normally since the last
check, it does not need a separate check. Probe the ones that erred - the point of a probe is to find out
whether a broken thing recovered, not to re-confirm a working one.

The measurement backs it exactly. Over five days in which the rig produced nothing, the gateway served
2,230 keyless calls and 9.6M tokens, and 252 of those calls carried 20-37k-token payloads apiece. That is
`model-context-bench` sending real files at working size, three times per route, on a nightly clock, to
answer a question no task was waiting on.

Three rules follow, and the third makes the first two cheap:

1. **No active room, no sweep.** A nightly pass keeps the catalogue honest; the hourly re-confirmation has
   no consumer when nothing is running.
2. **Budget the sweep before running it.** Count the calls it will cost against what is left of that
   provider's daily allowance, and skip it when it does not fit. A probe that eats the quota a real task
   needs is worse than no probe - and Gemini's ~500/day is the binding constraint here, with probes
   already taking ~29% of it on an idle day.
3. **Prefer the live call.** The natural place to discover a model is broken is the request that needed
   it: it fails, the chain falls through, the task continues. That costs nothing extra, because the call
   was going to happen anyway, and the fallback latency is acceptable here.

What should *not* change: `model-health`'s passive reading of the spend logs is already the right shape
and costs nothing, and the nightly bench should keep existing - it is the hourly and the
regardless-of-demand parts that are the waste. Related: [[rig-model-2026-09-21-health-probes-burn-a-third-of-the-daily-quota-on-an-idle-rig]].
