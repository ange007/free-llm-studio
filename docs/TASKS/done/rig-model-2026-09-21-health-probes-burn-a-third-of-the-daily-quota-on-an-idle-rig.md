---
id: rig-model-2026-09-21-health-probes-burn-a-third-of-the-daily-quota-on-an-idle-rig
project: free-llm
source: owner-report
severity: major
evidence:
  - "Measured on the gateway 2026-09-21 (`llm-stats 24`), on a day the rig did **no work at all** - zero
    rooms, zero dispatches, zero tasks, the whole week since 2026-09-16 19:53 idle: gemini 146 calls /
    1,758,764 tokens, nvidia_nim 51 / 493,652, openai 46 / 47,578, openrouter 42 / 179,971, groq 16,
    mistral 14, ollama 17. Roughly 339 calls and 2.5M tokens spent on nobody."
  - "`llm-stats`'s own reference caps put that in proportion: Google Gemini is ~500 req/day, so **~29% of
    the scarcest daily quota was spent verifying models that no task was going to use that day**.
    OpenRouter 42/1000 is comfortable; Gemini is not."
  - "The shape is a catalogue sweep, not real work - `flash-lite 4, auto 4, vision 4, codestral 4,
    gemma26 4, ministral 4, ministral8 4, ox-alpha 4, oss-groq 4, cloud-fast 4, flash-3 4, flash-25 4`,
    every alias probed the same small number of times."
  - "The probes are not cheap pings: on the same idle day `reasoning` spent 582,470 input tokens over 34
    calls, `review` 473,410 over 30, `code` 400,598 over 25, `plan` 254,682 over 14."
  - "Some probes block for minutes on slow fallbacks: `plan-fb3` (nvidia_nim/z-ai/glm-5.3-flash) avg
    153.8s / max 351.2s, `plan-paid-fb3` avg 178.0s / max 358.9s, on the same idle day."
  - "Timers doing this run on a fixed clock regardless of demand: `model-watch-notify.timer` hourly,
    `mcp-health.timer` hourly, `canvas-watch.timer` + `room-outcome-audit.timer` every 15 min,
    `canvas-lane-follow.timer` every 10 min (`systemctl list-timers` on 109, 2026-09-21)."
acceptance: "On a day with no active room, gateway calls attributable to health/verification drop to at
  most a single nightly sweep, and the Gemini daily quota consumed by probes on such a day is under 5%
  (measured the same way, `llm-stats 24`). A day *with* active rooms still gets its models verified -
  proven by dispatching a room after an idle stretch and showing the model it needs was checked (lazily,
  at first use, or by the nightly sweep) and that a failure still falls through the chain normally."
generated_by: owner-report
proposed_on: 2026-09-21
---

# Verifying models for nobody

The health and verification machinery runs on a clock, not on demand. When the rig is working that is
invisible - a few percent on top of real traffic. When the rig is idle, it is the *only* traffic, and it
spends about a third of the day's scarcest free quota confirming that models nobody is about to call
still answer.

The week of 2026-09-16 → 2026-09-21 is the clean experiment: the rig dispatched nothing for five days
(see the idle-outage findings of 2026-09-21), and still burned ~450 gateway calls a day. Nothing was
learned from those calls, because nothing consumed the answer.

## What the owner asked for

Three rules, in the owner's own framing:

1. **No work, no checks.** If there is no active room, a health sweep has no consumer. A nightly pass is
   enough to keep the catalogue honest.
2. **Budget the sweep before running it.** Count how many calls the sweep will cost and compare it
   against what is left of the day's quota for that provider. If the sweep does not fit, or does not make
   sense against what is left, skip it - a probe that eats the quota a real task will need is worse than
   no probe.
3. **Prefer verifying at the moment of use.** The natural place to find out a model is broken is the live
   call that needs it: it fails, the chain falls through to the next link, and the task continues. The
   latency of that fallback is not critical here, and it costs *zero* extra calls, because the call was
   going to happen anyway.

Rule 3 is the important one: it makes rules 1 and 2 cheap to hold. Most of what the sweep proves is
already proven, for free, by the fallback chain doing its job.

## What this does not mean

Not a proposal to stop measuring. `model-watch`, `model-health` and the reliability/score files exist
because model quality drifts silently and the rig needs to notice. The nightly pass keeps that. What goes
away is the hourly re-confirmation on a rig with nothing to confirm it for, and the multi-minute blocking
probes of slow fallback links that only matter if the primary is already down.

## Closed 2026-10-13 (triage): done

Evidence: model-guard `rig_is_idle` :672-735 (ed6316d1 (archive: «fix: model-guard drops to an idle cadence when nothing is running»)); budget_gate.py used by model-guard:77, model-context-bench:49
