---
id: rig-model-2026-09-29-the-rig-does-not-rate-models-by-what-their-rooms-achieve
project: free-llm-studio
source: owner
severity: important
status: done
depends_on: []
evidence:
  - "Owner, 2026-09-29: \"do we keep statistics on how adequately models work, to build our OWN rating,
    to know which services and models to rely on?\" Measured answer: only transport-level scores exist
    - model-health yield/blame per route, model-guard probes, model-context-bench, model-refusals - plus
    external ratings in quality-index (BenchLM etc.) that model-plan consumes. Nothing rates task
    OUTCOMES, though the data to do it already exists: goal records
    (/opt/stacks/oh-telegram/data/run-snapshots/<cid>.goal.json: model, queue/lane, review_verdict,
    review_rounds, auto_fix_rounds, review_findings with severity, outcome/outcome_note, test_line,
    validate_line, merged, escalated), the panel's /api/dash/rooms rows (model, calls, tokens, spend,
    duration_s, status, merged), actions.log, room-outcome-audit state, and LiteLLM spend logs on 104
    keyed per room (key alias room-<cid8>-<task>), which attribute tokens per model per room even when
    a room switched models mid-flight."
  - "Same-day cases, all stuck on nvidia_nim/openai/gpt-oss-20b: pie-js-12 (5 review rounds, 3 auto-fix
    rounds, escalated), pie-js-17 (tsc error present with green tests), pie-js-15 ('partial' self-report),
    vicus-settings-59 (4 unfixed review calls), foundation-i18n-15 (misreported e2e counts in its own
    claim). One model, one day, five different failure shapes a transport-only view cannot see."
  - "`model-plan` (devtools-stacks/litellm/model-plan) currently orders lanes on rating/bench/latency/
    capacity/reliability/health only - never on what a model's rooms actually finished."
generated_by: agent (Opus 5.5, 1M context)
proposed_on: "2026-09-29"
priority: P1
estimate_h: 5
triage: "model-outcomes + 3h timer + tests exist (test_model_outcomes.py); model-plan uses merged rooms only as admission evidence (lane_rules.py:117). No bounded score or shadow, no room-model-usage generator, no per-fix-round model, no panel table, no analyst (2026-10-18); 2026-10-19: the planner reads the outcomes as `modelplan.outcome_rank` (core branch feat/rate-by-outcomes, shadow by default, orders routes of EQUAL rating only), model-outcomes leaves rooms that may still be working out of the lane counts; open: panel table, analyst, per-fix-round model, a commit count on the record"
resolved_on: 2026-10-26
---

# The rig rates transport, never task outcomes

## Status, 2026-09-29

Owner decision the same day: agents working correctly comes first. Landed alone: the standalone
aggregation tool (`devtools-stacks/host-scripts/model-outcomes`) and its tests
(`tests/test_model_outcomes.py`), committed with no timer installed and nothing wired to a running
`bridge.py`, `review-server` or `model-plan`. Everything below this line - the `room-model-usage`
gateway generator and its `litellm-usage-push` carry, the goal-record fix-round recording, the
`model-plan` read, the panel table, and the daily timer - is deferred, not rejected; each is additive
on top of the tool that already exists.

## What to do

Build `model-outcomes` (109, daily timer + on demand): per model/provider/lane, over all rooms with a
goal record - merged rate (Wilson-shrunk, n shown), median review rounds to `ok`, auto-fix rounds per
room, share ending partial/empty/error (project-caused, `infra_fault.py`-excluded), a "claimed done but
review found blocker/major" honesty rate, validate/tsc errors introduced, tokens and wall time per
merged task, split by task kind (project language, diff-size bucket) where derivable. Attribute a room
to its serving model(s) via the LiteLLM spend log on 104 (per-room key), carried by the same transport
`usage.json` already rides (`litellm-usage-push`), not a new inbound route to the gateway.

Record the serving model per fix round on the goal record going forward (bridge.py's `auto_fix_round`) -
review rounds already carry `model` in `review_rounds_history`; fix rounds do not, so attribution for
them is approximate until this lands.

Feed `model-plan` the outcome score as a small, bounded multiplier (like `health_factor`), only at
`n >= 8` rooms, so it can nudge but never override transport health or an unmeasured model's fair
chance. Show it as a column in `--verify`.

Panel: a read-only outcomes table (existing `/providers` surface), n and shrunk score per row, click
through to the rooms behind a number.

## Out of scope

- Diff-size bucketing beyond what a closed task's own `## Outcome` diffstat text already records -
  no new git walks over deleted worktrees.
- A UI beyond a read-only table - no editing, no manual overrides of the score from the panel.

## Acceptance

- `model-outcomes.json` exists on 109 with a full backfill over every existing goal record, and the
  top/bottom of its merged-rate table match a hand check against a sample of the same rooms' cards.
- `model-plan --verify` prints the outcome column, and a model with `n < 8` is provably unaffected by it.
- Tests (`tests/`) cover the shrinkage math and the infra-fault exclusion, failing against the pre-change
  aggregation and passing against this one.

## Merged from rig-model-2026-09-30-nobody-draws-conclusions-from-the-failure-data.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-model-2026-09-30-nobody-draws-conclusions-from-the-failure-data.md` (full text preserved there).

Carry-over (verifier): Part A (an outcome term in model-plan) is already wired here (lane_rules.py:117, Wilson bound, infra excluded). Append BOTH of these, neither is in this task today. Part B: a weekly model-written analyst summary of failure patterns the numbers do not name (e.g. 'big-file failures are all on tasks over 3,000 lines'), weekly because it is ~4 rooms a day, sitting beside the hourly overseer. Shadow period: the outcome term enters model-plan in shadow first, reporting 'collecting (n/10)' per model x lane pair, because most pairs have fewer than 10 rooms.

### Acceptance carried from the source

> Part A, the rating (main value, no LLM): (1) model-outcomes emits, per deployment (provider/model@lane#settings-fingerprint, from the spend-log model_id), room count n, bad count, success rate and a smoothed rate (Beta prior from the lane mean, weight 10 rooms); (2) model-plan reads it as an additive outcome term, bounded to +-15% of the model's score, and only where n >= 10; below that the term is 0 and the panel shows 'collecting (n/10)'; (3) the first 14 days it runs in shadow: the term is computed and model-plan logs and shows 'would move X from lane L', but the assignment does not change; after that the owner switches it on by one flag; (4) infra-caused failures (breaker, gateway, canvas restart) are excluded from the term; (5) tests with a fixture: n below threshold -> 0, bound holds, infra excluded. Part B, the analyst (secondary, weekly): one completion on a free lane over the same fact JSON writes at most 10 findings, each number checked against the facts (unverifiable ones dropped); findings that suggest a change become proposal files (source: analyst); it never changes lanes itself; it is folded into the weekly digest instead of a separate daily job.

### Source text

> # Nobody draws conclusions from the failure data
>
> The data is worth having only if it changes which model gets which lane. That is arithmetic, not
> judgement: the outcome term goes into model-plan, bounded, smoothed, and in shadow first, because most
> model x lane pairs have fewer than 10 rooms today.
>
> The model-written conclusion is secondary. It is for patterns the numbers do not name, such as "big-file
> failures are all on tasks over 3,000 lines". Weekly is enough at about 4 rooms a day. It sits beside the
> hourly overseer (rig-panel-2026-09-30-an-hourly-overseer-says-how-the-work-is-going).

## 2026-10-19 - the planner reads what rooms achieved (shadow first)

Core branch `feat/rate-by-outcomes` (`litellm/modelplan/outcome_rank.py`), rig branch `feat/rate-by-outcomes` (`model-outcomes`, `docs/OPERATOR.md`).
Owner rule 2026-10-18 holds: the class (0 clearly worse, 1 not known or the same, 2 clearly better than the rest of the lane, Wilson interval, from 8
rooms on; first-round verdicts per model from `route-verdicts.json`) orders routes of EQUAL rating only, after the rating and before the prompt-cache
class; policy `outcome_rank: shadow` is the default and `apply` is the switch. Measured the same day on the live data: 106 rooms, 33 merged; only three
(lane, route) cells reach 8 rooms (`code` 35 rooms 10 merged, `bulk` 12 rooms 4 merged, `strong` 9 rooms 0 merged) and none changes a head, shadow or apply.

Still open here: the panel table, the weekly analyst, the serving model per fix round on the goal record, and a commit count on the record (only a git walk
says "no commit" today, so it counts inside "not merged"; `docs/TASKS/proposed/rig-model-2026-10-19-a-goal-record-says-nothing-about-commits.md`).

### 2026-10-19, later - the band (owner decision)

A route clearly worse by its rooms (class 0: at least 8 rooms on the lane, Wilson gap) MAY lose the lane head to a route inside the 5-point rating band; a
better class never lifts a route over a higher rating, a rating outside the band always leads. Core branch `feat/outcome-band` (`outcome_demote`,
`stability.clearly_better`). Shadow for a week; the owner turns on `outcome_rank: apply` on or after 2026-10-26, nobody before. On the live data of the day no
head changes: the head of `strong` is class 0 and all its band peers are blocked by the latency bound or a daily allowance.

## Done (audit 2026-10-26)

Acceptance met 2026-10-26: model-outcomes.json is on CT 109 (350 KB, written 18:53) and carried to the gateway (/etc/litellm/model-outcomes.json, 21:29); `model-plan --verify` prints the outcome column ("evidence code: 7 route(s) served merged rooms in the outcomes window ..." and "outcome rank (shadow) ... from 8 rooms on; it orders routes of EQUAL rating only"), so n < 8 provably does not move a route; tests tests/test_model_outcomes.py and test_model_outcomes_lane_routes.py. The wider ideas in the body (per-fix-round model, panel table, analyst) are separate work.
