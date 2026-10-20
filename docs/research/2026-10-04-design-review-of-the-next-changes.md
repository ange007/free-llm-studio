# Design review of the next changes, 2026-10-04

I am an independent reviewer and changed nothing live. I read the code at `origin/main` `85c0302` (archive: «file: a scout plans the task before anyone writes code (owner…»). I read live state on 104 (Postgres `LiteLLM_SpendLogs`, `/etc/litellm/config.yaml`) and on 109 (`oh-telegram` env, `run-snapshots/*.goal.json`). The spend window ends at `max("startTime")` = 2026-10-03 21:48 UTC. Paths are relative to `devtools-stacks/`.

## What the data says before any design

| fact | source |
|---|---|
| 99.6% of all tokens are prompt tokens: on 09-29, 222.4M prompt against 0.785M completion | spend log, per day and provider |
| The median room uses 7.7M tokens over 126 calls (p90 33M), with only 27k completion tokens; the cache-read share is 50% | spend log, 93 `room-%` key aliases, 7 days |
| The gateway carries about 110-290M tokens a day | same |
| The `strong` lane was served by nemotron-3-super for 1,406 of 1,505 calls; kimi-k3 got 99 calls, 51 ok, mean 58 s | spend log, 72 h |
| `openrouter/free` succeeds on 75% of code calls, 46% of reasoning and 53% of review | same |
| On 10-03, openrouter went from 591 ok at 20h UTC to 0 ok and 511 failed at 21h | spend log, by hour |
| `response.model` is empty on all 992 successful `openrouter/free` rows, so the model behind it is never known | spend log |
| The live heads of code, review and reasoning are `openrouter/free` at weight 20; strong is kimi-k3 with `timeout: 120` | live `config.yaml:434-511` |
| After a `changes` round, the next round was `ok` in 4 of 28 transitions, 1 of 12 from round 2 on; 0 of 32 rejected rooms merged | goal records |
| Live `AUTO_FIX_ROUNDS_MAX=4`; code default 2 | env; `rigcore/common/config.py:441` |
| 15 of about 28 approved, unmerged rooms are blocked by "no green test run recorded" | goal records, `merge_why` |
| No round yet carries the new `independence` field | goal records |

So the biggest stall after approval is an unrecorded test run, and the 10-04 reviewer change has no live evidence yet.

## 4. The reviewer is a different, higher-rated model (installed) - do with changes

**The flaw.** `choose_reviewer_lane` judges a lane by its **head** (`lane_head()`, `rigcore/review/independence.py:100-113`), not by its served model. The code, review and reasoning heads are the unrated `openrouter/free`, never eligible (`:134`), so `strong` (head kimi-k3) wins almost every pick. But `strong` is served 93% by nemotron-3-super. A nemotron author gets a nemotron reviewer recorded as `independent`, and `reviewer_model` stores the head (`reviewer.py:1001`). That is the original failure, one level down.

**A second risk: false approvals.** A review whose every finding is dropped lands `ok` (`reviewer.py:946-951`, `filtered_all`). "Missing caller update" or "no test for X" findings point at unchanged lines, so they are dropped and the round becomes an approval. An unreadable diff is checked for shape only (`anchors.py:67-68`).

**Changes:**
1. Judge independence by the reviewer conversation's **served** model, read from its spend rows after the round. If it equals the author's, void the round. Record the served model.
2. Findings that were all dropped by the anchor rule mean `changes-unanchored`, re-asked once, not `ok`.
3. Give review a one-shot strong path (kimi-k3 or glm-5.3, 300 s timeout) instead of an agent loop at 120 s.

**Measure:** in 15 rounds, the served reviewer differs from the author in at least 90%; the anchor drop rate; "ok then merged" against "ok then red tests".

## 1. A lane is a role, a variant is a model - do with changes, after 3 and 5

The idea is right: one model per room makes outcomes attributable, and makes the cache and escalation real. Four things break it in this rig:

1. **The timeout rule empties the strong variants.** kimi-k3 (about 110 s) and glm-5.3 (160-240 s) sit at or past `timeout: 120` (`config.yaml:511`), so "too slow for the step timeout, not built" leaves nemotron, gpt-oss-20b and `openrouter/free`: today's weak set with more names. Strong models belong in one-shot roles (scout, review, split) with a 300 s per-role timeout, not in 126-call loops.
2. **`openrouter/free` is not one model**: its served model is never recorded. Keep it as an explicit `router` variant judged by room outcome, or drop it. It can never be a reviewer.
3. **Quota cliffs are synchronised.** When openrouter's allowance ends (21h UTC on 10-03), every room on it falls into the emergency fallback at once, onto NIM nemotron. Trigger the formal switch from `model-daily-cap`'s quota state, known at once, not from "N minutes of foreign service". Stagger clean rounds to one per 5 min; each re-pays the prefix.
4. **Statistics will be thin.** 86 rooms in 7 days over 5 roles × N variants leaves most cells under n=10 for weeks. Start with N≤2; rank by rating until n≥10.

The foreign-service watcher would be a sixth policy writer; the five existing ones share no lock (`rig-model-2026-10-03-five-policy-writers-share-no-lock`). Land that lock first.

**Order:** gateway s1 behind `room_pins` (branch `f115e7e` (archive: «fix: gateway chains stop at their budget, room lanes are not led by a…»)), then bridge pinning, then the ladder. **Measure:** distinct served models per room (median today 3; target 1), and the cache-read share (today 50%).

## 2. A scout plans first - do with changes; merge it with 3's splitter

The direction is right: strong judgement before work, cheap hands after. Changes:

- **A one-shot scout, not an agent.** A script gathers the task file, `PROJECT-MAP.md`, outlines and `rg` hits; one or two completions on the strongest reachable model, 300 s timeout. A read-only agent on kimi-k3 (about 110 s per step, 51% ok) would take 30+ minutes and fail half the time.
- **One planner, not two.** The scout output and proposal 3's dispatch-time split are the same artefact: stage files with `files:`, `steps:`, `check:`. Build it once.
- **"Small goes to a cheaper variant" is wrong here.** Cheap models succeed at 0.3-7%. Use the best fast model; never gpt-oss-20b.
- **Stages run as separate rooms with their own check**, not in-room sub-agents: the implementer pilot finished 0 of 9 (`docs/research/2026-09-27-small-models-in-rooms.md`).
- **"Unclear" needs a timeout**, or tasks pile up silently.

**Measure:** the scout's estimate against actual files and rounds, and steps per room (target a median of 40 or fewer against 126).

## 3. A stage is done when its check passes - do as designed, first

This is the highest-value change. It also targets the largest measured stall: 15 approved rooms wait on a test run nobody recorded.

Add one thing to s1: the gate runs the check by itself at the room's ending. "Unknown" must never wait for the room to run it.

Keep checks to unit-test filters and `validate_code`. No e2e: the pie-js mobile e2e has killed hosts before.

**Measure:** `check_green` true then merged; rooms blocked on "no green run recorded" (today 15, target 0).

## 5. Prefix to ≤25k, skill to about 1,000 words - do as designed, in parallel

Independent, cheap, and it fixes factual errors. One correction for question c: a smaller prefix gives **more working memory, not fewer tokens**, because history refills to the condenser's 70k (mean prompt is already 57-62k per call). To save tokens too, lower `max_tokens` to about 45k after the cut: still about 20k of history against 5-15k today, and about 25% fewer tokens per call.

**Measure:** first-call prompt tokens (≤25k), mean prompt per call, and tool-misuse counts.

## The operator's questions

**a. Keep `openrouter/free` at the head?**
Keep it on `code` only, as a labelled router variant, while measured. Remove it from review and reasoning: an unknown model cannot be shown independent, and reasoning is an escalation rung. 4 of 9 has a 95% interval of about 14-79%, so it beats nemotron (9 of 38) on a point estimate only. And it dies daily: 1,000 requests is about 8 median rooms of calls.

**b. 4 fix rounds?** No.
- Set `AUTO_FIX_ROUNDS_MAX=2` today, which is the code default.
- Recovery after round 2 is 1 of 12, and 0 of 32 rejected rooms merged.
- After 2 red rounds, the stage goes back to the scout with the failure, as the 10-03 review §6.4 proposed.

**c. Strategy under token/day limits.**
- Since prompt is 99.6% of tokens, the levers in order are:
  1. fewer calls per task (scout plus small stages: 126 down to about 40);
  2. fewer tokens per call (prefix cut plus a lower condenser threshold);
  3. no repeated wasted rounds (b);
  4. spread over per-model limits only for capacity.
- Caching helps only where the provider does not count cached reads against the limit. Check that per provider before relying on it.
- Spend the few strong calls where latency does not multiply: scout, review and split.

**d. A small paid budget?** Yes, but only for the brain and not for the hands, at first.

| use | tokens | glm-5.3 ($1.40 in / $4.40 out per M, `model-catalog.json:5496`) | kimi-k3 ($3 / $15, `:5295`) |
|---|---:|---:|---|
| room as today | 7.7M | about $11 | about $23 |
| scout, 1-2 calls of about 50k | about 0.1M | about $0.15-0.30 | about $0.30-0.60 |
| review, one-shot | about 0.1M | about $0.15-0.30 | about $0.30-0.60 |
| stage room after 2+5 (40 calls × 35k) | 1.4M | about $2 | about $4 |

- A paid model in the room as it is today costs $11-23 per attempt. At about 6 merges a week, that is more than $50 per finished task, so it buys little.
- Paid scout plus paid review comes to under $1 per task. A few dollars a day covers every task.
- Once stages exist, paid stage rooms reach about $3-8 per finished stage on kimi, at an assumed 50% stage success.
- Latency on paid providers is unmeasured. Measure p50 on novita or opencode-go before committing.

**e. Is the complexity a liability?** Yes.
38 timers on 109 and 30 on 104 (2 failed); bridge 10,525 lines, rigcore 18,340, model-plan 5,237. Rule: nothing lands without deleting what it supersedes. The check retires s1's scope heuristic (`rigcore/gate/rounds.py:116-134`) and plan-file "done"; the scout retires the skill's splitting paragraph and the plan→code switch; variants retire model-plan's ordering passes and `model-repair`; goal-watch folds into the bridge loop.

## Order

| step | what | proposal |
|---|---|---|
| 0 | `AUTO_FIX_ROUNDS_MAX=2`; the gate measures tests at the ending (the 15 stuck approvals) | today |
| 1 | Fix the reviewer to use the served model, and make "all findings dropped" mean `changes-unanchored`, not `ok` | 4 |
| 2 | The check contract, s1 and s2 | 3 |
| 2 | The prefix cut and the skill rewrite, in parallel | 5 |
| 3 | The one-shot scout and splitter on a strong model with a long timeout; optionally paid | 2 with 3 s4 |
| 4 | Variants with N≤2 and quota-driven switches, after the policy lock | 1 |

**Measure on one panel:** merged per day, steps per room, distinct served models per room, reviewer = author served model, round-2+ recovery, tokens per merged task.
