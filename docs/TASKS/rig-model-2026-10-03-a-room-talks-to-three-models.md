---
id: rig-model-2026-10-03-a-room-talks-to-three-models
project: free-llm-studio
source: independent-review
severity: important
depends_on: [rig-model-2026-10-03-lanes-serve-their-weakest-model]
evidence:
  - "LiteLLM spend log, 96 rooms since 2026-09-16, successful calls per room: distinct served models
    median 3, p90 5, max 8; share of calls from a non-primary model median 28%, p90 53% (since 10-01:
    median 17%, p90 45%)."
  - "Live config.yaml: a lane is a weighted group (head weight 20 plus a standby copy of -fb1 at weight
    1, model-plan lane_chain() ~3790), routing_strategy simple-shuffle, num_retries 2, allowed_fails 4,
    cooldown_time 60. So about 1 request in 21 goes to another model with no failure at all, and any 429
    or timeout moves that single request down the chain."
  - "Room 479478ed: 768 calls, 78.9% prompt-cache hit, 77 calls with zero cache read. Three upstream
    response-id styles, and context windows of 262,144 and 1,048,576 served alternately on one
    `reasoning` alias (base_state.json usage_to_metrics)."
  - "Canvas events record only the lane alias, never the served model, so a room's own record cannot
    say which model did its work (events: ActionEvent carries only llm_response_id)."
acceptance: "For 10 consecutive worker rooms after s2 is live, the spend log shows a median of 1 and a
  p90 of 2 or fewer distinct served models per room, with a non-primary share of 10% or less, and every
  change of served model in those rooms is a recorded room event (goal record `model_switches` with
  time, from, to, reason). Proven by the per-room spend-log query and the goal records."
generated_by: independent-review
proposed_on: 2026-10-03
priority: P1
estimate_h: 8
triage: "Partial: model_switches on outage + clean round (rigcore/lanes.py:325), head hold_head (stability.py:258, test_planner_head_hysteresis). Missing: served_models record, <lane>@n pins, STANDBY_WEIGHT is still 1 (settings.py:248, used writer.py:478). Cost now measured: 898 nvidia_nim calls over 20k tokens in 7 days (34.7M tokens) had zero cache right after a room's model switched; see rig-model-2026-10-18-prompt-cache-share-differs-by-model-from-zero-to-93-percent (2026-10-18). 2026-10-19: STANDBY_WEIGHT 0 and served_models are installed; the pin (s2) is built in the gateway as `room_sticky` (core branch feat/room-sticky-routing, rig branch feat/room-sticky-routing), measured baseline below, NOT installed: it needs a core merge, a re-pin and one proxy restart (see the 2026-10-19 section); the bridge pin (`<lane>@n`) is dropped, the per-room event record and the card are open"
---

# A room talks to three models

## Why

A room is one long tool-using conversation. Today every request is routed on its own, so a room typically alternates between three different models. The consequences:
- the prompt cache is lost on each switch;
- tool-call style and plans change mid-task;
- room outcomes cannot be attributed to a model.

Fallback is right for a dead provider. It is wrong as a per-request lottery.

## Stages

- **s1: see it.**
  - The bridge records the served model per call into the goal record as a running count `served_models: {model: calls}`. Read it from the gateway's spend log by `session_id` or by the room's key metadata, whichever LiteLLM already tags.
  - The card shows the dominant model and its share.
  - No routing change.
- **s2: one deployment per room.**
  - The planner also writes, for each agent lane, per-deployment aliases (`<lane>@<n>`, one deployment each, `fallbacks: [<lane>]`).
  - At room creation the bridge pins the room's LLM to the lane's current head alias.
  - LiteLLM then serves the room from that one deployment and falls back to the full lane only on failure.
  - The bridge notices a fallback in the spend log (served model differs from the pinned one for 3 or more consecutive calls). It then either re-pins the room to the model that is answering, recording a `model_switches` entry, or, when the lane head is back, re-pins to the head.
  - Remove the weight-20/standby-copy pattern from agent lanes. A standby is a fallback, not 5% of traffic.
- **s3: switch at a boundary.** When a switch is forced, use the clean-round path (`rigcore/handover.py` `clean_round`) so the new model starts from the handover note, not from a transcript written by another model.

## Out of scope

- Which model heads a lane: `rig-model-2026-10-03-lanes-serve-their-weakest-model`.
- Panel-level per-task lane choice: `rig-panel-2026-09-22-a-per-task-lane-cannot-be-expressed-while-one-follower-owns-all-four-profiles`.

## Delivered 2026-10-03 (the gateway and planner half of s2; the bridge half is open)

- The standby copy of a lane's `-fb1` had weight 1 against the head's 20: one request in 21 went to another model
  with no failure at all. It is now weight 0 (`STANDBY_WEIGHT`). Measured on LXC 104 with litellm 1.99.0, 300 calls
  each: 20/1 gave HEAD 278, STANDBY 22; 20/0 gave HEAD 300; with the head failing, 20/0 gave STANDBY 298 after 2
  errors - so the group is still never empty, which is what the standby exists for.
- `add_room_pins()` writes `<lane>@1 .. @4` (one deployment each, no weight, `fallbacks: [<lane>]`), only when
  providers.yaml carries `room_pins: true` (off: nothing is added). Dry run with it on: 20 aliases, fallbacks
  `{code@1: [code]}`. Off by default because the bridge does not pin to `<lane>@1` yet and every alias is a name
  the health probes will walk.
- Open, and not the gateway's: s1 (served models per room into the goal record), the bridge pinning and re-pinning
  with `model_switches`, s3 (the clean-round switch).

## Delivered 2026-10-04 (bridge half, s3 only; committed, not installed)

- A forced switch is recorded and starts a clean round. `rigcore.lanes.switch_for_outage(cid, lane, why)` switches
  and reads back, appends `{at, kind: "outage", from, to, why, model_after}` to `model_switches` (the ladder's
  own list), then asks `request_clean_round` for a fresh room; the caller resumes the old room only when no heir
  took over. Used by the refusal-streak recovery (rigcore) and the quota branch of `recover_conversation`
  (bridge.py, `rig/.an-outage-switch-is-recorded-and-starts-a-clean-round.py`). The ladder switch already did both
  (`rotate_worker` plus `auto_fix_round`).
- Still open: s1 (served models per room into the goal record, the card), and the room pin to `<lane>@1` with a
  re-pin on a 3-call fallback. The reviewer choice (`rig-bridge-2026-10-03-the-reviewer-is-the-authors-model`)
  already reads served models from spend rows.

## Delivered 2026-10-06 (planner stability; committed, not installed)

- A lane head no longer moves on a swing. `model-plan` `hold_head` keeps the live head unless the challenger is better by a
  margin (a better quality class, 5 rating points, or a lighter `lead_penalty`), the head failed (spent, unusable, resting,
  a failure share over 40%), or the same challenger beat it in 6 planning passes in a row. All three are policy data
  (`head_hold: {margin, failure_share, beaten_passes}`); the counter is `head-hold.json` beside plan-membership.json and a
  `--check` never counts. `settle_ties` is untouched and runs first. Proven by tests/test_planner_head_hysteresis.py
  (alternating swings keep the head for 20 passes; a failure or a clear improvement replaces it at once).
- Still open: the bridge pinning (`<lane>@1`) and the served-model record, as above.

## First slice 2026-10-18 (s1 record and the STANDBY_WEIGHT decision; committed on `fix/lanes-serve-weakest-reland`, not installed)

- **`served_models` per room.** `room_keys.activity` now returns the gateway's per-model count for the room's key (`breakdown.models`, successful
  requests, over the key's 14 days); the panel's rooms rows carry it as `served_models`; the pass that already stamps `ok_calls` from those rows stamps
  `served_models: {model: calls}` on the goal record (`rigcore.room.stamp_served_models`, a stamp only grows). The card does not show it yet.
  Tests: `tests/test_room_served_models.py`.
- **STANDBY_WEIGHT is 0** (was 1). Evidence, read-only on 104, 2026-10-18:
  - spend log, 7 days, rooms only (247 rooms, 20,113 calls): 3,500 of 19,194 consecutive successful calls of a room changed the served model with no
    failure row between them (18.2%); only 81 changed after a failure. 1,644 of those switches were into or out of the lane's weight-1 standby copy.
    Distinct served models per room: median 2, p90 4, max 8.
  - prompt cache read share of the call that follows a switch with no failure, against the call that follows a call on the same model: code 69% vs 80%,
    strong 35% vs 48%, review 20% vs 55%, plan 50% vs 87%, reasoning 34% vs 44%; 16.4 M of 132.9 M prompt tokens on those calls were re-read uncached,
    6.9 M of them on switches that involve the standby copy (an upper bound for the lottery: a cooled-down head hands over to the copy legitimately).
  - the gateway's own router, litellm 1.99.0 (mock deployments, 300 calls each): weights 20/1 gave 287 head and 13 standby with the head healthy;
    20/0 gave 300 and 0; with the head refusing, both gave 298 standby and 2 on the first link. So weight 0 removes the one-in-twenty-one lottery and
    loses nothing the standby is for.
  - the planner treats the copy as a mirror (`lane_chain`: sorted by weight, `weight or 0`), so a 0 changes no ordering code.
  Taking effect needs the next `model-plan --write` (the config changes in ten places, so the proxy restarts once).
- Still open: pins (`<lane>@n`), the re-pin, the clean-round switch, the card.

## Delivered 2026-10-19 (s2 built in the gateway; committed on branches, NOT installed)

**Baseline** (read-only, spend log on 104, 7 days to 2026-10-19 12:30 UTC, the five room lanes `code plan review reasoning strong`, rooms = key
alias, a call counts when the room's previous successful call was within 10 minutes; the committed reader `room_switches.py`, same query before and
after). A switch is a call answered by another model than the room's previous call on the same lane.

| lane | calls after a call | switches | share | cache read after a switch | after the same model |
|---|---|---|---|---|---|
| code | 11,757 | 1,733 | 14.7% | 73% | 81% |
| plan | 172 | 8 | 4.7% | - | - |
| reasoning | 978 | 95 | 9.7% | 44% | 78% |
| review | 1,239 | 302 | 24.4% | 51% | 70% |
| strong | 7,749 | 1,832 | 23.6% | 44% | 53% |
| all | 21,895 | 3,970 | 18.1% | | |

- By what lies between the two calls: 72 had a failed request of the room between them, 1,448 were answered by a `-fb` link with no failure logged
  (the lane's group failed that request), 2,450 by the lane's own group (mostly the return from a link to the head); 391 more
  were escalations to another lane (not counted above). Rooms: 186 with 10+ calls, distinct served models median 2, p90 4, 38.6% of their calls
  answered by a room's non-dominant model (the acceptance asks median 1, p90 2, 10%).
- 2,990 of the 3,970 switches (75%) are a bounce: A to B and back to A within three calls. After `STANDBY_WEIGHT 0` went live (2026-10-18 21:00
  UTC on, 1,635 calls, 12 rooms) the share is `code` 1.4%, `strong` 16.7% (125 of 748): the strong head (`slow`, a 136 s hang) falls to a link every
  other request. That is the part a pin addresses.
- If every switch that is the 3rd or later among 6 answers of a room-lane were absorbed (the pin's trigger with 3 falls), the share falls from 18.5%
  to at most 10.5%; with 2 falls, to 4.4% (same query shape, rooms x lane; an upper bound: it assumes the pinned link keeps answering). A transient
  single failure still costs its two switches (the fall, and the return to the warm head), by design: the head's prefix is still warm.

**Mechanism and why.** LiteLLM 1.99.0 (read from the installed source on 104): `router_utils/pre_call_checks/deployment_affinity_check.py` pins a
key (or `session_id`) to a deployment, and `prompt_caching_deployment_check.py` pins a cached prefix to a deployment, both ONLY among the healthy
deployments of one model group (`async_filter_deployments`, keyed by group). A lane here is a chain of groups (`code`, `code-fb1`, ...), so neither
can keep a room on `code-fb2`; they would also need the planner's whole shape (one group per link, ordered fallbacks) to become one group of
ordered deployments. The earlier design of this task (`<lane>@n` aliases and the bridge re-pinning the room's LLM) was dropped: it needs a canvas
LLM switch for every re-pin (a call into the agent server per room, from the bridge) and extra aliases the health probes walk. The
mechanism is one wrap of `Router.acompletion` in the gateway (`room_sticky`, the seam `lane_wait` already wraps), keyed by the room's key alias
(`room-<id>-<task>`, which the canvas already mints): the first answer pins, the next request starts at the pinned link with the rest of the chain
as its per-request `fallbacks` (verified in `async_function_with_fallbacks`), 3 falls among 6 answers move the pin, a pin on a link goes back to the
head after 900 s, 600 s idle drops it. Nothing names a provider or a model; no rig-side code is needed (`served_models` already counts per room).

**Independent review** (Opus, no context, litellm source read, 2026-10-19), verified before applying: (1) a pinned request that failed altogether
left the pin (applied: it is released); (2) `context_window_fallbacks` is set live for other groups, so a pinned link with a smaller window raised
`ContextWindowExceededError` and the room's SDK would have condensed its history (reproduced in tier 1b, applied: per-request context-window and
content-policy lists too); (3) the default `*` pinned shared keys and lanes whose links are other lanes (applied: default `room-*`, only chains of a
lane's own `-fbN` links); also applied: a first answer from a link no longer pins the link (the head stays pinned with one fall), the pin moves to
the fallen answer closest to the head, a pin returning to the head carries the falls it needs to go back at once. Not applied: capping the first
attempt of a pinned link (a pinned fallback that starts to hang burns one request, up to its 240 s row timeout, before its pin is released; a head
hang costs 60 s) and teaching `lane_degraded` / the room ladder about pinned answers (a pinned link answers more of a lane's calls while the head
fails; `demote_non_serving_head` needs 3+ head attempts, so fewer attempts means less evidence, not more demotion; watch `guard.json` degraded).

**Changes.**
- core `free-llm-core`, branch `feat/room-sticky-routing` (commit c2f4d645 on main 9c2c532, rebased after the capacity and capability-deny merges): `litellm/room_sticky.py` (new), `litellm/lane_chain.py`
  (new: `chain_of` moved out of `lane_wait`), `litellm/room_switches.py` (new: the measurement; usage.json `room_switches`),
  `lane_wait.py` (imports `room_sticky` first so the pin is the inner wrap; a ported file, edited here and said so), the planner lists
  `room_sticky.handler` (`callback_rows`), `model-bootstrap` wires it, manifest rows, `hooks.env.example`, README/AGENTS/SETUP-CORE/CHANGELOG,
  `tests/room-sticky.py`.
- rig, branch `feat/room-sticky-routing`: `devtools-stacks/litellm/hooks.env` (`ROOM_STICKY_CALLERS` = the 8-hex room keys), `docs/OPERATOR.md`
  (the rule), `docs/contract.md` (`room_switches`), tests `test_room_sticky.py`, `test_room_sticky_router.py` (tier 1b, real `litellm.Router`),
  `test_room_switches.py`, `test_callbacks_ensure.py` (eight callbacks). The branch does not pin: the new core files are not in `core/` and not in
  `rig/core-bound.txt` yet, so `test_core_copy_parity` and the callbacks test need the re-pin commit to be green.

**Tests.** Core on CT 109 from `git archive`: every `tests/*.py` incl. `room-sticky.py`, `private-refs.sh` (no new reference), `smoke-install.sh`
(manifest rows, callbacks resolve) pass. Rig in a 109 slot: 83 narrow tests pass (pure pin rules, room_switches, callbacks, lane_wait, cache_share);
tier 1b with litellm 1.99.0 via `uv run`: 15 new tests + the 20 of the no-stall and thought-signature router files pass (the new ones include the
nested live fallbacks, a context-window refusal by the pinned link, lane_wait active, concurrent requests of one key, a lane whose links are
another lane). One no-stall test (`test_every_link_cooling_one_wait_then_the_room_is_answered`) failed 2 of 4 runs on a half-second margin that
was there before; filed as `rig-tests-2026-10-19-a-no-stall-router-test-fails-on-a-half-second-margin`.

**Expected effect.** The share of a room's calls that follow another model falls from 18% to between 4% and 10% (the bound above, for 2 to 3
falls; the default is 3, `ROOM_STICKY_FALLS=2` in hooks.env moves it with no code change); the cache read of the calls after a switch is what it
was, but there are fewer of them; and a head that hangs half the time costs one failed attempt per pin instead of one per request. It will not
reach the acceptance figure by itself (median 1, p90 2 distinct models, 10% non-dominant): single transient falls stay by design.

**Operator steps** (not done here). 1. Merge core `feat/room-sticky-routing` to core `main` (after the capacity and capability-deny branches),
`rig/core-pin --rehearse --allow-unmerged <sha>`, then `rig/core-pin <merged sha>`; in the re-pin commit add `lane_chain.py`, `room_sticky.py`, `room_switches.py` to `rig/core-bound.txt` (as `core/litellm/...`), to rig-ship's
TARGET_LISTS (`litellm` / `104`, the module list) and a `[[deploy_parity]]` row for `room_sticky.py` in `rig/mcp/hosts.toml`: rig-ship REFUSES the
three new files without the table rows, and the parity and ship tests fail with the rows but before the pin. Rehearsed 2026-10-19 with the rows
added (`rig/core-pin --rehearse --allow-unmerged --no-fetch c2f4d645`): create `lane_chain.py`, `room_sticky.py`, `room_switches.py`, write `callers.py`,
`lane_wait.py`, `model-usage-json` and `CORE_PIN` on 104, then `modelplan-install --ref`; nothing for 109/105/serv1. 2. Merge the rig branch; ship `hooks.env` BEFORE the code (`rig-ship`). 3. The proxy
restarts once: `room_sticky.py` and the changed `lane_wait.py` are imported at start, and the next `model-plan --write` lists
`room_sticky.handler` in `litellm_settings.callbacks` (`lane_wait` imports it itself, so a restart activates it even before that). Use the
rig's restart procedure (`litellm-reload`): a restart cuts the requests in flight. 4. Check the journal for `room_sticky: loaded:` and, as rooms
run, `room_sticky: ... moved from ... to ...` lines; after 24 h run `room_switches.fetch` (or read usage.json `room_switches`) from the install time
on and compare with the table. 5. Off at once, no restart: an empty `ROOM_STICKY_CALLERS` in `/etc/litellm/hooks.env`.

- Still open: the per-room event record (`rig-model-2026-10-19-every-change-of-a-rooms-served-model-is-a-room-event`), the card, s3 (the
  clean-round switch for a forced move), the `<lane>@n` aliases (dropped, see above), streams (not pinned; the room's SDK does not stream).

## Audit 2026-10-26 (PARTLY)

Partial: model_switches on outage plus clean round (rigcore/lanes.py:325), head hold (stability.py, test_planner_head_hysteresis). Missing: served_models record per room in the goal record (the rooms API now returns a served_models field per room), <lane>@n pins, STANDBY_WEIGHT is still 1. Acceptance (10 consecutive rooms, median 1 and p90 2 or fewer served models) is not measured.
