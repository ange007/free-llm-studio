---
id: rig-model-2026-10-07-models-are-allocated-by-measured-need-and-supply
project: free-llm-studio
source: independent-review
severity: major
depends_on: [rig-model-2026-10-07-a-credits-provider-is-metered-in-dollars-from-its-own-api]
research: docs/research/2026-10-07-model-allocation-review.md
priority: P1
estimate_h: 24
triage: "Done: spent-out and capability-excludes (4a5b084e (archive: «fix: a spent provider is in no chain until its reset, and a…»)), roles by shape (e61143a8 (archive: «feat: stable lanes S3 - what a lane is for is one table keyed by role»)), lane-demand store (227b4c22 (archive: «feat: lane demand is measured from the spend log per call shape and…»), not read by planner). Missing: rations/one booking pass, size routing, outcome ranking, delete agent_unfit/midchain_unsafe/exclude_providers (2026-10-18)"
---
# Models are allocated by measured need and supply

Owner, 2026-10-07: «треба незалежне рев'ю розподілу моделей … щоб ми використовували моделі та сервіси по
максимуму (а де можна економили через малі моделі, або використовували дорогі для разових задач)».
Preferences:
- `code` may be weaker but not slow;
- `review` and `reasoning` must be smart and may be slow;
- free credits are free but measured in USD;
- a "Free" plan name is not proof of free use.

## Why
Measured 2026-10-07 on 104 (spend log, 14 days, 78k rows) and 109 (model-outcomes, 30 days). Full numbers and
file:line references are in the research note.
- **Review and reasoning are room loops, not few calls.**
  - They carry 965 and 1,133 calls a day at a 53-54k-token p50 request.
  - Six routes send room steps there: the guard's `LANES` with `canvas-lane-follow`, the `PEER_LANES` quota
    sidestep, handover's code→review, reviewer rooms, the `reasoning` conflict resolver, and the planner's
    `AGENT_LANES`.
  - So a slow, smart review head (glm-5.3-flash, p50 62 s, p95 227 s) slows rooms.
- **One model under five names.**
  - nemotron-3-super-120b (agentic 11.2) served 80% of code, 71% of reasoning, 54% of review, 38% of plan and
    30% of strong (7 days).
  - Its rooms merged 0.96 of 15 (6.5%, Wilson lower bound 1.1%).
  - 4,026 per-model 429s on NIM on 10-03/04, while the account never sustained its 40 rpm.
  - Cross-lane booking counts only each lane's head, in requests, from one day of demand
    (`model-plan:688, 6004-6009`).
- **Spent purses stay in chains, and money is not paced.**
  - opencode-go's $60 monthly window carried 3,142 calls in about 4 room-days and has served **0 calls for 15
    days** (spent until 10-11 22:23 UTC). It was still 5 of 7 review links at 18:43.
  - `spent_quotas` keeps such links on purpose (`model-plan:2040-2052`), and `quota_gate` drops them at call
    time.
  - Mistral's $10 of credits (priced $0) went in 7 days on room steps.
- **The rare high-value lanes get the weakest models.**
  - review-static's top answerer is laguna-xs-2.1 (overall 32, denied elsewhere as "prose").
  - plan-paid (`min_quality: 80`) got 27 of 61 answers from local qwen3:4b.
  - arbiter is 32% ok.
  - lead's p50 is 120 s.
  - Meanwhile Copilot (200/month) is unused, ModelScope used 6 of 80 credits today, and the Gemini 3.6-3.8
    flashes (20/day each, overall 69-74) are kept out by `midchain_unsafe: [google]` and the 300/day room bar.
- **Big models on small work.**
  - ai_command runs on `fast` (a 120B head), and nemotron-ultra-550b served bulk 1,312 and fast 116 calls.
  - Groq (0.1-0.5 s) idles behind a 7k request cap in lanes with larger requests.
- **Hand-tuned policy** decides lanes by name: `exclude_providers`, `admit`, `midchain_unsafe`,
  `model_capacity`, `capacity: google 14400` (learned: 20/day), `paid_tiers` / `paid_fallback_only`, and
  `agent_unfit` substrings.

## Acceptance
Each step deletes what it replaces. No provider or model name appears in a code conditional or a lane rule,
apart from the owner's own `lanes:` per-provider setting.
1. **Demand is measured.** The planner reads 7-day calls × tokens per lane and per call shape (loop vs
   few-call, from spend-log `caller`/`room`), not `model-usage` `day.rows`. `usage_now` booking goes.
2. **Spent means out until the reset.** At plan time no chain holds a link whose purse quota-state marks spent.
   - `quota-replan` restores it at the reset.
   - An emptied lane is reported and widened from live links.
   - The keep-the-last-link exception and `exclude_providers: [opencode-go]` go.
3. **A capability verdict excludes.**
   - A model whose measured verdict fails a lane's need (tool call at the lane's request size) is in no chain
     of that lane.
   - Judgment lanes (review-static, arbiter, plan-paid, lead) hold no local-floor or unfit model. With none
     above the floor, a judgment lane is empty and the caller takes its next rung.
   - Over 7 days: 0 answers in those lanes from a model below the lane's floor.
   - `demote_unfit`, the `agent_unfit` name list and `local_floor` outside local lanes go.
4. **One booking pass with rations.**
   - Every link's measured share is booked across all lanes against each purse's real windows: requests per
     day and minute, the per-model concurrency learned from 429s, tokens per minute, and USD, credit or
     percent rations of *left ÷ days to reset*.
   - Few-call lanes book scarce purses first. Peer and escalation lanes book different model families where
     the catalogue has them.
   - Verified on recorded inputs before the first live write.
   - Measured after a week:
     - NIM 429s are under 2% of NIM calls on the busiest day (10-04 baseline: 2,751 of 9,412);
     - opencode-go's daily spend stays within its ration and the monthly window reaches its reset unspent;
     - no lane's head and first fallback are the same model.
   - `model_capacity`, the per-provider `capacity:` numbers, `paid_tiers`, `paid_fallback_only`, the kimi-k3
     deny, `strong.admit` and `midchain_unsafe` go. The 429-inside-400 is classified instead.
5. **Call shape.**
   - A room's steps run only on loop lanes. The guard, the follower, the quota sidestep, handover and the
     conflict resolver choose among loop lanes only.
   - A reviewer room runs on a loop lane whose model is independent of the author's.
   - Measured over 7 days: room-step calls on review and reasoning are under 10% of the 965 and 1,133 a day
     baseline.
   - The review and reasoning heads may then exceed the loop latency bound (`LONG_BOUND_LANES`); the code
     head may not.
6. **Single-shot by size.**
   - ai_command, snippet, fast and condense calls go to the smallest class that clears the task's floor and
     fits the request, ordered by latency. `ai-tasks.json` names a class, not `fast`.
   - The hand-written `snippet` lane is planned like the others.
   - Measured: ai_command p50 latency is 1.5 s or less, and 0 of its calls are served by a model of the
     loop class while a small one has headroom.
7. **Loop workers are ranked by outcome.**
   - With enough rooms, the merge-rate lower bound from `model-outcomes.json` ranks loop workers ahead of
     the public rating. The "1 merged route = evidence" rule goes.
   - Unrated models are measured per `rig-model-2026-10-05-a-model-with-no-rating-is-measured-on-our-own-stages`.
8. **Consolidation.** This task absorbs or closes `rig-model-2026-10-03-lanes-serve-their-weakest-model` and
   `rig-model-2026-10-04-a-lane-is-a-role-and-a-variant-is-a-model`. It names which parts of
   `…models-get-roles-by-capability-class…`, `…small-jobs-go-to-small-providers` and
   `…the-rig-does-not-rate-models-by-what-their-rooms-achieve` it covers.
9. **Tests** cover booking, rations, spent exclusion, capability exclusion and call-shape routing on fixtures,
   and run in the test slots only (no local runs).

## Merged from rig-model-2026-10-07-allocation-wave-2-no-hand-written-names.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-model-2026-10-07-allocation-wave-2-no-hand-written-names.md` (full text preserved there).

Wave 2 of this task: hand-written names remain in eligibility.py (`agent_unfit` lines 319-325, `exclude_providers` lines 131 and 281). Replace them with measured eligibility, with no provider or model names in code.

### Source text

> # Allocation wave 2: no model or provider is named by hand
>
> ## Why
> Owner, 2026-10-07: «для того щоб цим могли користуватись інші - не має бути ніяких хардкодів по моделям і т.д.» Wave 1 is live (ad0cdbce (archive: «fix: the install scripts that pin model-plan and quota-watch follow…»)): spent providers leave every chain until their reset, and unfit models are excluded rather than demoted. These hand-written names remain:
> - `agent_unfit` in the policy, a list of model names written by hand from old measurements;
> - `LEAD_TIER` in `model-plan` (~1807): `exclude_providers: [cloudflare, opencode-go]` in code;
> - policy keys that name providers and models: `exclude_providers`, `admit`, `midchain_unsafe: [google]`, `model_capacity`, `capacity: google: 14400` (it contradicts the measured 20 a day), `paid_fallback_only`.
>
> Measured on 104 the same day:
> - the room lanes run almost entirely on one NIM account (code/plan: Gemini, then NIM four times);
> - review and reasoning carry 1,284 and 813 room calls a day;
> - opencode-go's $60 monthly window lasted about 4 days.
>
> See `docs/research/2026-10-07-model-allocation-review.md` and `rig-model-2026-10-07-models-are-allocated-by-measured-need-and-supply.md`.
>
> ## Acceptance
> - **Fitness comes from measurements.** "Unfit for agent work" is written by the system: tool-call probe verdicts (`tool_probe`), non-text answers, and room outcomes (`model-outcomes`). Each verdict carries the date and the evidence, and expires. The hand-written `agent_unfit` list is deleted.
> - **No provider or model name in code or in a lane rule.** `LEAD_TIER`'s exclusion, `midchain_unsafe`, `admit`, `model_capacity` and per-provider `capacity` are replaced by measured facts:
>   - 429 and 503 behaviour;
>   - real requests per day from the spend log and the quota windows;
>   - the request cap.
>
>   A static test fails on any provider or model name in model-plan's rules or in the policy's lane rules.
> - **Capacity is booked per provider across all lanes**, from `lane-demand` (wave 1 store) against the provider's measured allowance, not per lane head.
> - **A purse is rationed by its kind, from the registry**: free daily, free credits (USD), monthly subscription, pay-as-you-go. The daily share is what is left divided by the days to reset. A limited purse serves the few-call decisive lanes (lead, plan, arbiter, review-static, plan-paid, last-chance) and one-shot strong work, not room-step lanes (owner, 2026-10-07). The same rule applies to every provider of that kind.
> - **Room steps go only to room-loop lanes; review and reasoning become decisive lanes** (review change #1). The six routes that send room steps there are removed (see the review).
> - **One-shot calls are routed by request size and latency**, smallest capable model first (review change #7).
> - **An independent design review comes before implementation.** The result is installed in waves and measured.
> - **Owner overrides stay, and only as overrides** (owner, 2026-10-07: «ручне виключення в нас можливе, але за якимись своїми певними вимогами (і це через панель налаштовується) - але вся базова логіка - автоматизована»). An exclusion, pin or admit set from the panel is recorded with who, when and why (`owner_set`). The planner applies it on top of the automatic result, and the panel shows it as the owner's choice. The code and the shipped default policy name no model or provider. An agent or a tool never writes such an override; only the owner does, through the panel.

## Audit 2026-10-26 (PARTLY)

Done: spent-out and capability-excludes (4a5b084e), roles by shape (e61143a8), lane-demand store (227b4c22, not read by the planner). 2026-10-22 added "a lane's head bars are its role's" (core branch feat/lane-needs-by-role). Missing: rations / one booking pass, size routing, outcome ranking, deletion of agent_unfit/midchain_unsafe/exclude_providers.
