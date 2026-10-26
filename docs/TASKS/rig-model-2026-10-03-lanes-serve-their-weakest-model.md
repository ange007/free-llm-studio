---
id: rig-model-2026-10-03-lanes-serve-their-weakest-model
project: free-llm-studio
source: independent-review
severity: major
depends_on: []
evidence:
  - "LiteLLM spend log on 104, 7 days to 2026-10-03, successful calls grouped by lane (model_group
    without -fbN) and served model. nemotron-3-super-120b (nim + openrouter-free) served code 48%,
    reasoning 61%, review 57% and strong 96% (1,412 of 1,465). gpt-oss-20b served code 28%,
    reasoning 26%, review 12%. Over the code, reasoning, review and strong lanes together that is
    nemotron-3-super 60% and gpt-oss-20b 19% of 20,947 calls."
  - "Live catalogue (/etc/litellm/model-catalog.json): nemotron-3-super agentic 11.2 / coding 40.9;
    nim moonshotai/kimi-k3 agentic 80 / coding 69.2; gemini-3.5-flash-lite agentic 59.7. The agent-lane
    floor is min_quality 60 and strong's is 70 (providers.yaml). nemotron-3-super gets in through
    measured_agentic (capped at 50), the 'proven at our size' bypass and quality_relief
    (model-plan:570, 2040-2056)."
  - "Live config.yaml: code, review and reasoning are all headed by openrouter/openrouter/free (unrated,
    a rotating router) at weight 20, with nemotron-3-super at weight 1. On the strong lane kimi-k3 got
    72 calls in 7 days: 31 ok, 41 failed, ok mean latency 104.6 s."
  - "Room outcomes, survivor sample since 09-16, merged or review-ok: nemotron-3-super 9/38,
    gpt-oss-20b 7/28, flash-lite 4/10, openrouter/free 4/9. The owner's own figures are nemotron ~7%,
    gpt-oss-20b ~0.3%, flash-lite ~30%."
  - "The ladder judges a rung by its lane name (rigcore/lanes.py:363 rotate_worker,
    rigcore/common/ladder.py MODEL_FAIL_LIMIT). The same model sits on own lane, strong and the
    fallbacks, so a room escalated to strong is mostly re-served by the model it failed on.
    plan-paid's only fallback is ollama_chat/qwen3:4b."
acceptance: "Over 7 days after the last stage, (a) a dashboard figure, written by the planner to
  guard.json and shown on the panel, gives each agent lane's served-model share from the spend log;
  (b) on code, reasoning and strong the model that served at least 50% of successful calls has a
  published agentic rating of 55 or more, or the lane is marked degraded on the panel with the reason;
  (c) rotate_worker refuses a rung whose 24 h dominant served model equals the model that failed the
  previous round, proven by a unit test and by one live escalation whose record shows two different
  served models. Proven by the spend-log query in this file and the goal record of that room."
generated_by: independent-review
proposed_on: 2026-10-03
priority: P1
estimate_h: 6
triage: "2026-10-19: s1-s3 re-landed on installed (merge 547099f6 (archive: «Merge branch 'fix/lanes-serve-weakest-v2' into ship/lsw»), fix/lanes-serve-weakest-v2: modelplan.served.demote_non_serving_head, lane_served.py, ladder.pick_lane(served=, current=), rotate_worker records served_from and served_to; tests/test_lane_served.py, test_planner_served_head.py, test_worker_ladder_served_model.py). Open: acceptance (a) the panel rendering of the served share (rig-panel-2026-10-03-the-panel-shows-which-model-serves-each-lane); (b) and (c) are 7-day live proofs (the dominant model of code, reasoning and strong rated 55 or more or the lane marked degraded; one live escalation whose record shows two different served models) - awaiting live proof; s4 (first rung by measured outcome) not started; open risk: a cancelled hang may not appear as a failure in the spend log"
---

# The lanes serve their weakest model, and escalation re-serves it

## Why

The planner orders candidates carefully. But the heads it writes are often unavailable: the `openrouter/free` allowance runs out, and kimi-k3 hangs through the proxy. So the chain falls through to whatever NIM always answers, which is nemotron-3-super.

The planner never learns that its head is decorative. The bridge then "escalates" a failing room from `code` to `strong`, and both lanes are served by the same model.

Measured room success on nemotron-3-super is the lowest in the fleet. This is the largest single lever on the share of tasks that finish.

The query used for the evidence:

```sql
select split_part(model_group,'-fb',1) lane, model,
       sum(case when status='success' then 1 else 0 end) ok, count(*) total
from "LiteLLM_SpendLogs" where "startTime" > now() - interval '7 days'
  and split_part(model_group,'-fb',1) in ('code','review','reasoning','strong','plan','review-static','plan-paid')
group by 1,2 order by 1,3 desc;
```

## Stages

Each stage is a finished, working slice on its own.

- **s1: measure and show.**
  - `model-plan` (or a small `lane-served` helper it calls) computes each lane's served share over 24 h and 7 days from the spend log.
  - It writes `served:` per lane into `guard.json`, and the panel's lanes view shows it.
  - Nothing changes in routing.
  - Acceptance: the figure for `strong` on the panel matches the query above to within 2 points.
- **s2: the planner treats a head that does not serve as not a head.**
  - Suppose a lane's planned head served under 50% of the lane's successful calls in the last 24 h, and the lane had at least 50 calls.
  - The planner then re-plans the lane without it, or demotes it below the model that actually served. It writes the reason into the plan log.
  - If the model that is left falls under the lane floor with no relief, the lane is marked `degraded` in `guard.json` and on the panel. It is not silently filled with the floor-bypass model.
  - `plan-paid`/`last-chance` never falls back to a local model.
- **s3: the ladder by served model.**
  - `rotate_worker` and `next_tier_link` read the dominant served model of the candidate lane (s1's data).
  - They skip a rung whose model equals the one that failed the last round, and record `served_model` per round in the goal record.
  - Add a unit test with a fixture spend summary.
- **s4: the first rung.**
  - Make the first rung for worker rooms the lane whose dominant served model has the best measured room-outcome rate. Use `model-outcomes`; while n < 10, fall back to the published agentic rating.
  - This needs the kimi-k3 proxy hang resolved or replaced. That is tracked in `rig-model-2026-09-29-escalation-has-no-model-stronger-than-the-one-that-failed`, which this stage depends on for its strong candidate.

## Out of scope

- Outcome-weighted ranking inside `model-plan`: the existing `rig-model-2026-09-30-nobody-draws-conclusions-from-the-failure-data`.
- Sticky per-room routing: `rig-model-2026-10-03-a-room-talks-to-three-models`.

## Delivered 2026-10-03 (s1, s2, s3 built and tested, not installed; s4 not started; stays here for the 7-day proof)

- **s1.** `lane_served.py` is the one reader of the spend log (family key across providers, successes, attempts,
  dominant model). `model-usage-json` writes it into usage.json as `served.day` / `served.week`; `model-plan` writes
  `served` and `degraded` into guard.json on `--write`. Checked on 104 (a copy of the script writing to /tmp): week
  figures reproduce the evidence - strong nemotron-3-super 96% of 1,466, reasoning 59%, review 56%, code 46%.
  **Not done: the panel's own rendering of these figures** (filed as
  `rig-panel-2026-10-03-the-panel-shows-which-model-serves-each-lane`).
- **s2.** `demote_non_serving_head()`: a head that served under half of a lane's 24 h successful calls (lane at least
  50 calls, head tried at least 5 times) gives way to the model that did serve, when that model may lead and is not
  a router; the line goes into the plan log. `lane_degraded()` marks a lane whose head is unrated or under the floor,
  or whose real server (at least half of the calls) is unrated or under agentic 55; on the dry run code, reasoning
  and review are degraded (nemotron-3-super rated 11.2, floor 60). `plan-paid` no longer has the local
  `ollama_chat/qwen3:4b` fallback (`last-chance` is built from the paid baskets only).
- **s3.** `rigcore.common.ladder.pick_lane(served=, current=)` skips a rung whose dominant served model is the one that
  served the lane the room is on; `rotate_worker` records `served_from` / `served_to` per switch and
  `skipped_same_model` in the ladder record. The bridge reads the figure from usage.json
  (`rigcore.gateway.lane_served`, ignored when missing or older than 6 h). Tests:
  `tests/test_worker_ladder_served_model.py`, `tests/test_lane_served.py`, `tests/test_model_plan_room_lanes.py`.
- **s4** (the first rung by measured outcome) is not started: it depends on `model-outcomes` and on a strong
  candidate that does not hang.

## Install status (operator, 2026-10-03)

Step 1 (chain_deadline max_retries=0, Mistral empty-turn repair) is installed on 104 (commit 4d4508c (archive: «fix: chain_deadline counts the SDK retries; Mistral gets no empty…»)). The planner and ladder half of branch worktree-agent-a761307a1165b08cc commit f115e7e (archive: «fix: gateway chains stop at their budget, room lanes are not led by a…») is NOT installed: its dry run headed code/reasoning/review with nemotron-3-super (agentic 11.2) after banning the auto-router, while rooms on the router merged 4 of 9 vs 9 of 38. Re-measure kimi-k3 and glm-5.3 without the hidden SDK retries first (rig-model-2026-10-03-kimi-k3s-hang-denial-may-have-been-the-sdk-retry), then install the planner half so a rated model actually leads.

## Merged from rig-model-2026-09-29-escalation-has-no-model-stronger-than-the-one-that-failed.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-model-2026-09-29-escalation-has-no-model-stronger-than-the-one-that-failed.md` (full text preserved there).

Carry-over: the source asks that escalation lands on a model STRONGER than the one that failed. The ladder is in rig-core/rigcore/lanes.py:355; this task covers escalation that re-serves the same model, so its acceptance must also require that the escalated lane serves a different, higher-rated model than the one that failed (proven on a started room).

### Acceptance carried from the source

> a free model measurably stronger than the escalation lane's prior head is live on `reasoning` and proven with model-guard/model-context-bench and a real failing case, OR (if a live reliability blocker is found) the finding, the fix for whatever blocked it, and a dated recheck are filed and the config is left in its prior, proven-safe state - not proven by re-reading the plan, by a live probe and a real fix-request/validate round-trip.

## Re-landed 2026-10-18 on the installed line (s1, s2, s3 by intent; committed on `fix/lanes-serve-weakest-reland`, not installed)

The branch f115e7eb (archive: «fix: gateway chains stop at their budget, room lanes are not led by a…») could not be cherry-picked (the planner is now the `modelplan` package, the ladder is `next_step`), so the same behaviour was
written again against today's code. Left out on purpose: the "an auto-router never leads" rule and `strong_distinct` (the 2026-10-03 install note
measured rooms on the router merging 4 of 9 against 9 of 38), the paid-lane local-fallback cut (the lane has no local link now), the room-pin aliases
(that is `a-room-talks-to-three-models`), and the gateway chain and Mistral repairs of the same commit (already on the line).

- **s1.** `lane_served.py` is the one reader of the spend log for the served share (core-bound; the family of a model is `rating_match.canon`, so the
  planner, the ratings and the reader agree). `model-usage-json` writes `served.day` / `served.week` into usage.json; `model-plan --write` writes
  `served` and `degraded` into guard.json (`modelplan.served.write_guard`, one locked update, model-guard's keys untouched). An unreadable log is
  `None` and a section with the reason, never an all-clear. The panel's own rendering is still
  `rig-panel-2026-10-03-the-panel-shows-which-model-serves-each-lane`.
- **s2.** `modelplan.served.demote_non_serving_head` (a plan pass `_serve`, after the hold so a held head cannot undo it): a head that served under half of a
  lane's 24 h successful calls (lane at least 50 calls, head tried at least 5 times) gives way to the model that did serve when it is in the chain and
  may lead. **One refinement over the branch:** not when the head answered at least half of its own attempts (`SERVED_MIN_ANSWERED`). Live on 104,
  2026-10-18: the head of `code` served 21% of 1,882 calls with 398 attempts, 398 ok - its volume is limited (an allowance), it does not fail, and
  moving it behind the model that serves the rest would leave its allowance unspent and change nobody's answers. A head that fails (the case this task
  was written for: 31 ok of 72) still gives way. `lane_degraded` marks a room lane whose head is unrated or under the floor, or whose real server
  (at least half of the calls) is unrated or under agentic 55.
- **s3.** `ladder.pick_lane(served=, current=)` and `next_step(..., served=, current=)` skip a rung whose dominant served model is the one that served
  the lane the room is on; such a rung is spent, not waited for (the task goes on to the next rung, or to split/park, and says so). `rotate_worker`
  reads `rigcore.gateway.lane_served` (usage.json, ignored when missing or older than 6 h) and records `served_from` / `served_to` per switch and
  `skipped_same_model` in `model_ladder`.
- Tests: `tests/test_lane_served.py`, `tests/test_planner_served_head.py`, `tests/test_worker_ladder_served_model.py`.
- Live `--check` from a temp copy on 104 (read-only, 2026-10-18, 24 h): the head served strong 69% of 1,140 calls, reasoning 69% of 97, review 54% of 977, plan 54% of 69; `code` 21% of 1,882 (kept by the refinement, see above), and `code`
  is marked degraded (58% of calls served by a model rated 44.6 against 55). Without the refinement `code` would have been led by that model.

## Review fixes 2026-10-18 (branch `fix/lanes-serve-weakest-v2`, on `installed`, not installed)

An independent review asked for these before install; all are in the branch with tests.

- **Thin evidence.** A lane counts as served by its dominant model only with `lane_served.MIN_OK` successes and `MIN_SHARE` of them (`lane_served.serves`,
  the one definition: the planner reads it there, and the usage.json snapshot carries it as `serves` per lane). `rigcore.gateway.lane_served` returns only
  those lanes. When the room's own `served_models` exists, the model the room failed on is the one that answered most of ITS calls
  (`gateway.room_served_family`, named with the snapshot's `families`); the lane view stands in only for a room with no record. A task is never split,
  parked or sent to last-chance on a skip based on fewer calls than the threshold: the next rung's figure always passes the lane threshold.
- **Staleness** is the snapshot's own `written`, not the file's mtime (`litellm-usage-push` re-copies the file every 15 minutes); over 6 h or missing is no evidence.
- **Partial runs** (`--lanes X`) replace only those lanes' entries of `served` and `degraded` in guard.json; a whole run still replaces both.
- **model-guard** no longer reverts the planner's keys: its final write re-reads guard.json under the store's lock and keeps `served` and `degraded` as they are on disk.
- **Rating floor.** A replacement head must clear the lane's floor (`quality_class` 0, as every head); if the model that serves is unrated or under it, the
  failing head stays and the lane is marked degraded with the reason (also when nothing in the chain served).
- **Hysteresis.** A live head gives way below `SERVED_MIN_ANSWERED` (0.5); a model that is not the live head needs `SERVED_MIN_ANSWERED + SERVED_RESTORE_MARGIN` (0.15).
- The room lanes the spend-log query reads come from the lane roles (`steps: true`), not a list in `lane_served.py`; `review-static` and `arbiter` (one-call lanes) are no longer read,
  `last-chance` is.
- `skipped_same_model` is recorded only when the skip changed the ladder's pick.
- **Open risk, not fixed (review finding 7):** a cancelled hang may not appear as a failure in the spend log, so a head that hangs through the proxy can show a high
  answered ratio (`SERVED_MIN_ANSWERED`) and be kept as "its volume is limited". Needs a measurement of how cancelled calls are logged before the ratio can be trusted for a hanging head.

## Audit 2026-10-26 (PARTLY)

s1-s3 on installed (547099f6, lane_served.py, tests test_lane_served, test_planner_served_head). Remains: panel rendering of the served share, the two 7-day live proofs, s4 (first rung by measured outcome).
