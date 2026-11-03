---
id: rig-model-2026-10-03-gateway-chains-overrun-and-strong-repeats-the-room-model
project: free-llm-studio
source: measurement
severity: important
evidence:
  - "Read-only analysis 2026-10-03 (spend log + litellm journal on 104): chain_deadline lines 'N s of this request's
    240 s spent' at 362 s (729), 361 s (222), 363 s (125) - the deadline overruns its own budget by ~120 s, about
    1000 times since 10-01; 766 chain_deadline lines on 10-01, 1081 on 10-02."
  - "`strong` was served by nemotron-3-super (646 calls NIM + 495 openrouter on 10-01, 264 on 10-02) - the same model
    as `reasoning`/`code` - so the s3 ladder moves a room from nemotron to nemotron. kimi-k3 on `strong`: 72 calls,
    41 failed (Timeout/RateLimit), avg 44.8 s, p95 186.7 s."
  - "On 10-03 the heads of reasoning/code/review were `openrouter/openrouter/free`, an auto-router with no quality-index
    row - an unrated head despite the quality-first rule (e17bff5 (archive: «fix: room lanes are headed by rated models, a 429 no longer drops a…»))."
  - "Room d5b300de (pf-03) died after 29 calls on Mistral 400 'Assistant message must have either content or
    tool_calls' - an empty assistant turn sent to Mistral in a tool-use conversation."
acceptance: "(1) chain_deadline enforces its wall clock: no request runs past budget + one attempt's timeout; the
  per-attempt timeout is clamped to the time left; a test with a slow fake deployment; (2) model-plan refuses a
  `strong` head (and its first fallback) that is the same model as the head of the lane a room escalates from;
  `strong` must be a different, stronger model or the ladder skips it; (3) an auto-router (`openrouter/free` and
  the like) is never a room-lane head - it has no rating; (4) an empty assistant message (no content, no tool_calls)
  is repaired before it reaches the provider (content ' ' or dropped) or Mistral is kept off tool-use lanes; a
  test with a recorded message list; (5) one live check per item after install."
generated_by: measurement
proposed_on: 2026-10-03
priority: P1
estimate_h: 2
triage: "Items 1 and 4 done: chain_deadline max_retries=0 (4d4508c0 (archive: «fix: chain_deadline counts the SDK retries; Mistral gets no empty…»), chain_deadline.py:317, test_chain_deadline_overrun) and Mistral empty-turn repair (test_strip_thinking_mistral_empty_turn). Items 2-3 (strong distinct, router head ban) not on line; live checks open (2026-10-18). 2026-11-03 (core a848229): items 1, 2, 4 done (chain_deadline and the stream cut at the chain budget 8e41a11; `strong` kept apart from `code` by `lane_roles.apart_from`, commits per the 11-02 triage 2f1e7a9, cf3e38a, not re-read; Mistral repair); item 3 NOT done - no auto-router head ban in core (`is_auto_router`/`no_router_head` do not exist, `openrouter/free` is still a head candidate in modelplan/chain.py); item 5 live checks open"
---

# Gateway chains overrun, and `strong` repeats the room's model

The deadline that should cut a chain at 240 s lets it run to 360 s, the escalation lane serves the same model the
room already failed with, and one empty assistant message kills a whole room on Mistral.

## Delivered 2026-10-03 (built and tested, not yet installed; stays here until the post-install checks pass)

Items 1 and 4 are gateway files, items 2 and 3 are the planner. Install scripts:
`rig/.gateway-chains-overrun-and-strong-repeats-the-room-model.py` (chain_deadline.py, strip_thinking.py) and
`rig/.lanes-serve-their-weakest-model.py` (model-plan and its helpers).

- **1. The overrun.** Cause measured, not guessed: the chain budget was never the problem, the SDK was. litellm
  1.99.0 routes `nvidia_nim/` through its OpenAI handler and drops `max_retries` there (a call's and a row's
  `max_retries: 0` both left the client at 2), so a timed-out attempt is three connections inside one
  `Router.make_call`, which `chain_deadline` neither counted nor clamped: 3 x 120 s = 362 s. Reproduced on LXC 104
  with the installed litellm against a server that never answers (5 s timeout): `nvidia_nim/` opened three
  connections per attempt, `openrouter/` and `mistral/` one. Fix: `OpenAIChatCompletion._get_openai_client` is
  wrapped to build the client with `max_retries=0` (the Router has `num_retries` and the fallbacks). After, with
  the patched module: 9 connections for 3 links x 3 router attempts, 27 before. Tests:
  `tests/test_chain_deadline_overrun.py` (a slow fake deployment stays within budget + one attempt; each attempt is
  clamped to the time left; the SDK builder gets 0 however it is called).
- **2. `strong` repeats the room's model.** `model-plan` `strong_distinct()` moves links of the same model family as
  the head of code/reasoning/review/plan behind every link that is not, and marks `strong` degraded when nothing
  different can lead or the head is not rated above the heads it escalates from. The ladder half is s3 of
  `rig-model-2026-10-03-lanes-serve-their-weakest-model`.
- **3. An auto-router never heads a room lane.** `is_auto_router()` (`openrouter/free`, `openrouter/auto`, `*-router`)
  is in `head_blocked`, a final `no_router_head()` pass and the pin refusal. Dry run on a copy of the live config:
  code, reasoning and review were headed by `openrouter/openrouter/free`; now by `nvidia_nim/.../nemotron-3-super`
  (rated 11.2) and flagged `[degraded]`. Judgement left to the owner: the router served 73-93% of those lanes' last
  24 h and rooms on it merged 4 of 9 against 9 of 38 on nemotron-3-super, so moving it from head to second place
  is the rule asked for, not a measured improvement.
- **4. Mistral 400.** Reproduced against api.mistral.ai from 104: content "", null and "" with `tool_calls: []` all
  answer 400, " " answers 200. `strip_thinking.py` repairs the history for Mistral deployments only; checked
  through the real litellm router that the repaired body is what reaches the wire. Tests:
  `tests/test_strip_thinking_mistral_empty_turn.py`.
- **5. Live checks still to run after install** (see the install steps in the delivery note): chain_deadline stops
  read at most budget + one attempt; one strong-lane request shows two different served models; one Mistral
  request with an empty assistant turn answers 200.

## Audit 2026-10-26 (PARTLY)

Items 1 and 4 done (chain_deadline max_retries=0, test_chain_deadline_overrun; Mistral empty-turn repair). Items 2-3 (strong distinct from the room's model; router never a head) not on the line: `model-plan --verify` 2026-10-26 reports "strong: providers with a head that passes: none". chain_deadline fired 2,196 times in 24 h.
