---
id: rig-model-02-agents-on-plan-lane
project: free-llm
source: measurement
severity: minor
evidence:
  - "measured 2026-09-07 at agent request size (25k tokens, tools offered, 3 attempts): plan 3/3 answered, 3/3 tool calls, 4.5s 2.4s 2.4s; reasoning 3/3, 3/3, 62.8s 22.3s 58.4s; code 3/3, 3/3, 37.5s 71.4s 38.1s; smart-reserve 3/3 answered but 2/3 tool calls, 84-95s; agent 1/3 answered (two timeouts at 180s); bulk 3/3 answered, 0/3 tool calls"
  - "with the opencode purse at 92% (ceiling 85%) the subscription lane is off until 2026-09-11, so code/review/reasoning all resolve to nvidia_nim nemotron-3-nano-omni - agentic 55.4, below those tiers' own floor of 70"
  - "the policy's own comment on that model: it wrote three test files against invented namespaces, 10 failures out of 22, on 2026-09-04"
  - "cost of the slow lane, measured: the pie-js phase-1 run spent 679 steps and hit MaxIterationsReached"
acceptance: "when the purse resets, the agent profiles are back on a lane whose head clears the tiers' quality floor without relief, and the choice is confirmed by the same 25k-token three-attempt measurement rather than by the calendar"
generated_by: measurement
---

# The agents run on `plan` while the subscription is off

## What was changed and why

All four canvas agent profiles (`default`, `backend`, `frontend`, `lite`) now use the `plan` LLM profile
(`litellm_proxy/plan`, currently minimax-m3:free) instead of `reasoning`. The measurement above is the whole
argument: at the size an agent actually sends, `plan` answers in 2-4 s with a tool call every time, while the
lanes named for agent work answer in 22-71 s with a model that is below their own quality floor and has a
recorded history of inventing APIs.

Speed is not a comfort here. A step costs a full context, and a room has an iteration limit: 60 s per step is
how a run reaches its limit before it reaches its acceptance.

## What has to happen next

1. **When the purse resets (2026-09-11)** the subscription lane returns and `code`/`review`/`reasoning` get
   heads that clear `min_quality: 70` on their own. Re-run the measurement (`rig/.lanebench.py`, three
   attempts at 25k tokens with tools) and move the profiles back if the numbers say so.
2. **If the free band tightens again** while this is in force, `plan` is on the same OpenRouter free band
   that `gemma-4-26b` was denied for - it answered 3/3 today at 25k, but `model-refusals` is what will catch
   it if that changes, and the fallback is `smart-reserve` (slow, and one answer in three was prose).
3. **The floor question stays open** and belongs to the owner: keep 70 and accept a thin pool, lower it while
   the subscription is off, or put credit on OpenRouter. This task does not answer it - it routes around it.

## How to revert

`POST /api/agent-profiles/default` with `llm_profile_ref: "reasoning"`, then run `canvas-agent-profiles`,
which regenerates the other three from `default` as a template. Both directions are one field.

---

## Closed 2026-09-13

The reset date named above has passed. Re-measured rather than trusted on the calendar, on both ends of the
seam: the gateway (LXC 104) and the canvas (LXC 109).

### The purse, checked directly rather than assumed

`pct exec 104 -- /usr/local/bin/opencode-usage --report`, 2026-09-13 07:47 EEST:

```
rolling    4.0% resets 2026-09-13T07:18
weekly    38.0% resets 2026-09-14T00:00
monthly    1.0% resets 2026-10-11T22:24
paid right now: enabled | worst window: 38.0%
```

Well under the 85% ceiling on every window; `opencode-go: true` in `/etc/litellm/providers.yaml`. The purse
reset cleanly - this is not the same 92%-and-climbing state from 2026-09-07.

### The measurement the acceptance criterion names, re-run unmodified

`rig/.lanebench.py`, copied to and run on LXC 104 against the live proxy, same shape as the original (25k
tokens, tools offered, 3 attempts):

```
lane           answered  tool call latencies
plan           3/3       3/3       2.5s 2.3s 1.6s
reasoning      3/3       3/3       3.6s 6.3s 3.5s
code           3/3       3/3       2.7s 1.8s 3.1s
review         3/3       3/3       2.3s 2.2s 2.4s
minimax        2/3       0/3       180.1s 14.2s 28.6s  prose:
smart-reserve  1/3       1/3       180.1s 8.0s 180.1s  timed out
```

`reasoning`, `code` and `review` all answer 3/3 with a real tool call every time, in 1.8-6.3 s - the same
shape `plan` had on 2026-09-07, not the 22-71 s nemotron produced then. Cross-checked against
`/etc/litellm/model-catalog.json` for the heads actually serving those tiers right now: `reasoning` ->
`opencode-go/glm-5.3` (agentic 78.6), `review` -> `opencode-go/deepseek-v4.1-flash` (agentic 84.4), `code`
-> `openrouter-free/ling-3.0-flash-fin:free` head with `openai/glm-5.3` behind it. All three clear
`min_quality: 60`, the floor the policy carries today (see "found on the way" below); `reasoning` and
`review`'s heads clear the original 70 as well.

`plan` itself, ironically, is the lane in trouble now - `/etc/litellm/guard.json` at the same hour called it
`dead` (`75.0s timed out`, served by `nvidia_nim/z-ai/glm-5.3-flash`), and a same-day overseer pass
(`docs/TASKS/proposed/overseer-opus-2026-09-13-the-plan-lane-answers-nothing-and-the-guard-still-calls-it-usable.md`)
measured it failing outright with two raw HTTP 000s at 90 s. My own three attempts above answered - the lane
is flapping, not the fix for it. Either way, the picture is the same: `plan` is no longer the lane to trust an
agent step to.

### The profiles were already moved - by a mechanism this task predates

Querying the canvas directly (`pct exec 109 -- curl http://localhost:8000/api/agent-profiles/default`):
`llm_profile_ref: "review"`, revision 76. All four profiles (`default`, `backend`, `frontend`, `lite`) read
the same. None of them are on `plan`.

This did not happen through the "How to revert" steps above. `canvas-lane-follow` (installed 2026-09-08/09,
after this task was written) reads `/etc/litellm/guard.json`'s `recommended_lane` every 10 minutes and moves
all four profiles to whichever of `code`/`review`/`reasoning` is currently measured to answer - a general
form of exactly the check this task asked for, run continuously instead of once. `journalctl -u
canvas-lane-follow` shows it moving the profiles `plan -> review` repeatedly since 2026-09-09 as `plan`
flapped, most recently 2026-09-13 03:20:09 UTC, and holding at `review` since (unchanged through this
session's own re-check).

`guard.json`'s `recommended_lane` today is `review`, not `reasoning` - the fastest of the three healthy
lanes (2.2-2.4 s here, against reasoning's 3.5-6.3 s) and the one with the highest-scoring served head
(84.4 agentic). Pinning the profiles to `reasoning` by hand, as the task's original revert mechanism says,
would be a **downgrade** from what is live, and `canvas-lane-follow` would undo it on its next pass anyway
(it re-reads the guard every 10 minutes). So nothing was written here: the acceptance is met by the state
already in place, confirmed by the measurement the criterion names rather than assumed from the calendar or
from the older, since-superseded revert instructions.

### Acceptance

- purse reset confirmed live, not by date: **yes** (worst window 38%, ceiling 85%)
- agent profiles off `plan`, on a lane whose head clears the tiers' quality floor: **yes** (`review`, all
  four profiles, agentic 84.4 against a floor of 60)
- confirmed by the named 25k-token three-attempt measurement: **yes**, reproduced above, run today

### Found on the way, not fixed here

- The quality floor for `code`/`review`/`reasoning` is `min_quality: 60` today, not the `70` this task and
  its evidence were written against. `rig/.floor-60.py` (2026-09-07) and `rig/.floors-back-60.py` lowered it
  as a stopgap tied to the same purse-reset condition as this task, and the second script's own comment
  names a follow-up - "raise this only with a measurement of a room that finishes - see rig-model-03" - that
  was never written. Filed as `docs/TASKS/rig-model-03-quality-floor-was-never-restored.md`; not decided
  here, since the owner's policy question ("keep 70 and accept a thin pool, lower it, or fund OpenRouter")
  is exactly the one this task's own text says is not mine to answer, and today's numbers do not force the
  question either way (the live heads clear 70 anyway, most of the time).
- `plan`'s own health is now the live concern (see the overseer draft cited above) - out of scope here,
  since this task is about where the *canvas* points, not about repairing `plan` itself.
