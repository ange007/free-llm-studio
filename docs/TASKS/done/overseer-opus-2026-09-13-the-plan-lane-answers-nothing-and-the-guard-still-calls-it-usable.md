---
id: overseer-opus-2026-09-13-the-plan-lane-answers-nothing-and-the-guard-still-calls-it-usable
project: free-llm
source: overseer-opus-pass
severity: critical
evidence:
  - "`pct exec 104 -- llm-verify`, 2026-09-13 ~07:20 EEST, first line of the lane table: `plan           FAIL                                         150.1s timed out`. Every other lane in the same run answered (`reasoning` 1.5s, `review` 1.4s, `code` 1.1s, `bulk` 3.9s, `fast` 0.3s, `agent` 1.5s, `smart-reserve` 26.0s)."
  - "`pct exec 104 -- model-watch --always`, same window, independently: `plan       SLOW      TimeoutError timed out`. Its report line: `report: /var/lib/model-watch/report.json (6 problem(s), 0 rate-limited, 1 slow, 0 spend note(s))`."
  - "Two raw probes against the proxy, bypassing both tools - `POST http://127.0.0.1:4000/v1/chat/completions` with `model=plan`, `max_tokens=5`, 90 s client cap: `plan attempt 1 -> HTTP 000 in 90.002070s` / `plan attempt 2 -> HTTP 000 in 90.002238s`. Nothing came back either time."
  - "The guard disagrees. `/etc/litellm/guard.json` (written 06:55:19 EEST, i.e. after the config that is failing was installed): `\"usable_lanes\": [\"code\", \"review\", \"reasoning\", \"plan\"]`, `\"paused_until\": 0`, `\"paused_reason\": \"\"`. `plan` is still offered to every room dispatcher."
  - "The lane has two deployments and LiteLLM balances across them: from `/etc/litellm/config.yaml`, `plan -> nvidia_nim/z-ai/glm-5.3-flash` and `plan -> openai/glm-5.3-flash`, both `timeout: 120`, neither with `num_retries`. `rig-health` names the same shape: `[!] identical routes (LiteLLM balances between them instead of taking the newest): code x2, plan x2, reasoning x2, review x2`."
  - "`plan` has a full fallback chain in `router_settings.fallbacks` (`plan -> plan-fb1..plan-fb4`), and the chain did not save the request: `model-watch` marked every *other* lane `<- a fallback answered` and marked `plan` `SLOW TimeoutError`. A 120 s deployment timeout under a 90 s and a 150 s client cap means the client gives up before the router ever reaches fb1."
  - "Real traffic confirms the lane is not serving. `LiteLLM_SpendLogs`, `model_group='plan'`, since the 05:21 config install: one single row - `openai/glm-5.3-flash | success | 2026-09-13 03:24:04`. The other deployment's last success on this lane was `nvidia_nim/z-ai/glm-5.3-flash | 2026-09-13 02:21:38`."
  - "It matters because rooms are dispatched onto it: `/api/dash/rooms` on 109 shows `767b2f21` with `\"queue\": \"plan\"`, and `room-outcome-audit` reports `767b2f21 finished on plan and left pie-js-04-pie-path-event untouched (2017 min)`."
acceptance: "`pct exec 104 -- llm-verify` shows `plan` answering (not `FAIL`/`timed out`) in two consecutive runs at least 10 minutes apart, AND a raw `POST /v1/chat/completions` with `model=plan` and `max_tokens=5` returns HTTP 200 within 30 s. If the lane cannot be made to answer, then instead: `guard.json` must not list `plan` in `usable_lanes` while it is failing - i.e. one `model-guard` cycle after a failing probe, `usable_lanes` excludes `plan` or `paused_until` is in the future with a non-empty `paused_reason`."
generated_by: overseer-opus-pass
proposed_on: 2026-09-13
---

# The `plan` lane answers nothing, and `guard.json` still lists it as usable

Three independent probes - `llm-verify`, `model-watch --always`, and two raw `curl`s straight at the proxy -
all get nothing back from `model=plan`. The two raw probes are the ones worth keeping, because they take
both tools out of the picture: `HTTP 000` after exactly 90 s, twice, is the client giving up on a request
the gateway never answered.

Meanwhile `guard.json`, rewritten at 06:55 EEST - *after* the config that is failing was installed at
05:21 and reloaded at 06:10 - still says:

    "usable_lanes": ["code", "review", "reasoning", "plan"],
    "paused_until": 0,
    "paused_reason": ""

So anything that reads `usable_lanes` to choose a lane will keep choosing `plan`.

## Two things are wrong, and they are separable

**1. The lane itself.** `plan` has two deployments under one `model_name`
(`nvidia_nim/z-ai/glm-5.3-flash` and `openai/glm-5.3-flash`), so LiteLLM load-balances between them. One
of them is not answering. `rig-health` has been flagging the duplicate-route shape for three days
(`code x2, plan x2, reasoning x2, review x2` on the 12th and the 13th; `code x2, review x2` on the 11th),
and its own advice line is `model-plan --apply --write --reprobe   (rebuild the chains)`.

**2. The timeout arithmetic, which is the part that makes the fallback chain decorative.** Each deployment
carries `timeout: 120`. `llm-verify` gave up at 150.1 s; my raw probes gave up at 90 s. For the router to
reach `plan-fb1` it must first conclude that `plan` failed, which takes up to 120 s per deployment. A
caller with any client timeout under ~240 s will therefore never see a fallback answer on this lane, no
matter how healthy `plan-fb1..fb4` are. That `model-watch` reported every *other* lane as
`<- a fallback answered` while `plan` alone timed out is consistent with this: the other lanes' heads fail
*fast*, so the chain gets a turn.

## Why the guard does not notice

Not diagnosed here, and I am deliberately not guessing. What is measured is only that the guard's verdict
and three live probes disagree at the same minute, which is the same class of defect as
`rig-overseer-29` (a reader scoring something the producer does not write) but in the opposite, dangerous
direction: there the digest under-reported healthy work, here the guard over-reports a dead lane.

## The acceptance criterion, and why it has two halves

The owner's calibration note applies: an acceptance line has to be reachable. "Make `plan` fast" may not be
reachable if the upstream deployment is simply down. So the criterion is satisfied *either* by the lane
answering *or* by the guard correctly refusing to advertise it. The second half is always achievable and is
arguably the more important fix - a rig that knows a lane is dead can route around it.

---

> A draft, not a task. Written by an Opus overseer pass on 2026-09-13 from live measurement on
> LXC 104/109, not from a digest. Every command above was run; the quoted output is real. Still: a person
> should re-run `llm-verify` before promoting this, because a lane can come back on its own.

## Closed 2026-09-15 — the acceptance criterion's own fallback branch is met

This file's `acceptance` already anticipated the case where `plan` cannot genuinely be fixed: *"If the
lane cannot be made to answer, then instead: `guard.json` must not list `plan` in `usable_lanes` while
it is failing."* That is exactly today's state, verified live.

Raw probe, 2026-09-15, `POST /v1/chat/completions` with `model=plan`, `max_tokens=5`: **HTTP 200 in
11.8s** — the strict letter of the primary acceptance leg is even met. But the answer came from
`inclusionai/ling-3.0-flash-sante:free`, the exact `agent_unfit` family named in
`docs/TASKS/done/rig-model-2026-09-15-the-only-lane-standing-was-never-in-agent-unfit.md` — `plan`'s
fit deployments (`nvidia_nim/z-ai/glm-5.3-flash`, `openai/glm-5.3-flash`) are dead again, and the request
only succeeded because it fell all the way through the chain to the unfit tail-of-last-resort.

`guard.json` at the same moment: `usable_lanes: ["code", "review"]`, `plan` absent, `paused_until: 0`.
This is precisely today's `fit_usable()` fix (`docs/TASKS/done/rig-model-2026-09-15-the-fleet-is-not-
spent-while-one-weak-lane-still-answers.md`) working as designed: the guard now distinguishes "this
lane can produce *an* answer" from "this lane has a fit model available," and correctly reports the
second, honestly, rather than the shallow first check this file originally caught it failing.

The specific dead deployments named in this file's evidence (`nvidia_nim/z-ai/glm-5.3-flash` twice
balanced with no distinct newest route) are the same recurring capacity-collapse pattern documented at
length elsewhere tonight (`rig-model-2026-09-15-widening-the-pool-is-a-nightly-habit-not-an-answer-to-
a-collapse.md`), not a new, separate failure to chase. Nothing further to do on this specific file;
closing.
