# Model allocation review: needs, supply, and what the planner does with them (2026-10-07)

Independent review, asked by the owner on 2026-10-07: «треба незалежне рев'ю розподілу моделей з аналізом
провайдерів і моделей за нашими потребами. Щоб ми використовували моделі та сервіси по максимуму (а де можна
економили через малі моделі, або використовували дорогі для разових задач і т.д.)».

The reviewer had no earlier context. All numbers were read on 2026-10-07 between 18:40 and 19:10 UTC, read-only:
- the LiteLLM spend log in Postgres on LXC 104 (`LiteLLM_SpendLogs`, 2026-09-23 21:58 to 2026-10-07 18:56, 78,341 rows);
- `/etc/litellm/{config.yaml, providers.yaml, providers-registry.json, quota-state.json, quality-index.json, health.json, step-size.json, room-window.json, model-limits.json}` on 104;
- `/var/lib/review-server/model-outcomes.json` and the goal records on LXC 109;
- one `model-plan --tier review --apply --no-verify` preview (it writes `config.yaml.proposed` only).

A lane in the spend log is `model_group` with the `-fbN` suffix removed.

**The live config moved three times while it was being read** (18:43, 19:02 and 19:07 UTC; writers are
model-plan, model-guard/model-repair and quota-replan). The brief's "review/reasoning have 7 links, 5 of them
opencode-go" was true at the first read. By 19:07 review and reasoning were the same four links:
glm-5.3-flash > glm-5.3 > gemini-3.8-flash > glm-5.3, all NIM except one. The findings below do not depend
on which snapshot is current.

Owner rules this review is held to: universal and self-configuring from data, no provider or model names in
code conditionals or hand-tuned lanes, light code, one source of truth, and a replacement deletes what it
replaces. Owner preferences (2026-10-07):
- `code` may be a bit weaker, but must not be slow (many steps);
- `review` and `reasoning` must be smart and may be slow (few calls);
- free credits are free to us but measured in USD;
- a "Free" plan name is not proof of free use.

---

## 1. Needs, measured (spend log, 14 days to 2026-10-07)

| lane | calls/day (avg) | ok % | prompt tok p50 / p90 | completion p50 / p90 | latency p50 / p90 s | who calls it |
|---|---:|---:|---|---|---|---|
| code | 1,269 | 89 | 47.1k / 66.1k | 108 / 396 | 2.7 / 10.9 | rooms (caller `room`, `bridge-room`, `bridge-tier`) |
| reasoning | 1,133 | 82 | 54.1k / 74.1k | 109 / 453 | 3.2 / 11.9 | rooms; reviewer rounds (7 of 71) |
| review | 965 | 84 | 52.6k / 71.3k | 104 / 475 | 3.7 / 14.4 | rooms; reviewer rounds (18 of 71) |
| plan | 457 | 85 | 46.4k / 63.7k | 106 / 456 | 2.7 / 18.0 | rooms |
| strong | 360 | 93 | 43.2k / 70.1k | 104 / 332 | 5.4 / 81.2 | rooms (escalation rung, large tasks) |
| bulk | 306 | 98 | 12.6k / 30.9k | 72 / 155 | 2.5 / 8.5 | bridge key, no room header (sub-agents, summaries) |
| fast | 42 | 92 | 0.3k / 25.8k | 26 / 139 | 1.1 / 7.3 | `ai_command` (ai-tasks.json `"lane": "fast"`), probes, rooms |
| lead | 30 | 97 | 4.4k / 21.5k | 653 / 4,000 | 120 / 227 | lead-scout 206, lead-review 113, autodispatch split 100 |
| review-static | 24 | 91 | 26.8k / 80.0k | 254 / 3,193 | 14.9 / 135 | bridge reviewer (17 of 71 rounds) |
| snippet | 12 | 91 | 74 / 14.3k | 16 / 1,114 | 0.9 / 10.1 | small one-shot helpers |
| arbiter | 8 | **32** | 57 / 426 | 8 / 122 | 3.5 / 35.7 | review disputes |
| plan-paid | 6 | 73 | 13 / 186 | 196 / 632 | 27 / 64 | escalation rung (2 ladders of 22) |
| condense | **0.5** | 100 | 0.3k / 2.8k | 46 / 3,356 | 1.7 / 31 | the canvas condenser, wired only on 2026-10-06 (c746211f (archive: «fix: bridge/canvas review 2026-10-06 - switch ids, green before…»), `RIG_CONDENSER_LANE=condense`); 7 calls since, while rooms were nearly idle |
| last-chance | **0** | – | – | – | – | 0 calls in 14 days |

Totals and context:
- **Volume.** The five room-step lanes (code, reasoning, review, plan, strong) carried 58,576 calls and
  2.73 billion tokens in 14 days: 4,184 calls and about 195 M tokens a day. The peak day was 2026-10-04 with
  13,891 calls and 472 M tokens.
- **Step size.** `step-size.json` gives p50 43.9k and p90 51.9k prompt tokens per room step over 48 h; the
  condenser ceiling is 70k.
- **Outcome.** `model-outcomes.json` on 109, 30 days: 75 rooms seen, about 4.0 merged in total (nvidia_nim
  2.18, gemini 0.89, openrouter 0.93).
- **Most of the volume buys nothing.** About 2.7 billion tokens per fortnight produced roughly two merged
  rooms per fortnight. The model is not the only cause, but allocation decides which model spends those tokens.
- **Rejected before routing.** 12,679 calls (906 a day) were refused before reaching any lane: 4,051 were the
  rate-limited key `room-…-pilot-supervise-chain` on 09-24 to 09-26; about 2,500 were revoked room keys still
  polling (filed as `rig-canvas-2026-10-03-a-finished-conversation-keeps-a-revoked-key…`). This is not an
  allocation matter.

**Review and reasoning are room lanes in practice, not "few calls".** They carry 965 and 1,133 calls a day at
the room step size. Six mechanisms put room steps there:
1. **The guard.** `model-guard` plans rooms over `LANES = ("code", "review", "reasoning", "plan")`
   (`devtools-stacks/litellm/model-guard:93`), and `best_lane()` recommends the one whose served model rates
   highest (`model-guard:811-841`). `canvas-lane-follow` then repoints every agent and worker profile at
   `recommended_lane` (`devtools-stacks/host-scripts/canvas-lane-follow:529,595`). So the better review is
   headed, the more rooms are sent to it.
2. **The quota sidestep.** It moves a running room between `PEER_LANES = ("reasoning", "code", "plan",
   "review")` on a quota error (`devtools-stacks/rig-core/rigcore/lanes.py:117-118`). 7 of the 13
   `model_switches` in the 77 goal records of 14 days are such outage switches.
3. **Self-review.** It moves a `code` room that wrote files onto `review`
   (`rigcore/handover.py:82-88`).
4. **Reviewer rooms.** These are full agent rooms on a lane from `REVIEW_POOL = ("lead", "strong",
   "reasoning", "review", "plan", "code", "review-static")` (`rigcore/review/independence.py:29`, rooms
   created in `rigcore/review/reviewer.py:318-422`).
5. **Conflict resolvers.** They run on `RESOLVER_LANE = "reasoning"` (`rigcore/common/ladder.py:168`).
6. **The planner.** It classes review and reasoning as room lanes: `AGENT_LANES = ("code", "plan", "review",
   "reasoning", "strong")` (`model-plan:3867`). Each head must carry 300 requests a day
   (`model-plan:3067-3081, 4253-4254`), and `volume_reserve` (5,000/day) covers code, review and reasoning
   (providers.yaml).

So the owner's "review/reasoning smart and slow" cannot be applied today. A slow head on review is a slow head
for every room that the follower points there. The 19:07 review head, glm-5.3-flash at **p50 62 s, p95 227 s**,
is such a head.

## 2. Supply, measured (spend log 7 days, quota-state, registry, policy)

| provider | kind (verified) | allowance | state 2026-10-07 | 7-day calls / ok % / p50 s | what it actually carried |
|---|---|---|---|---|---|
| NVIDIA NIM | free | 40 rpm per account, one purse for ~80 models (registry); observed up to 9.4k calls/day | live; **4,026 HTTP 429 on 10-03/04** with a peak of only 57/min: per-model overload, not the account rpm | nemotron-3-super 20,158 / 81 / 2.4; nemotron-3-ultra-550b 2,955 / 98 / 3.4; kimi-k3 1,432 / 87 / **72**; glm-5.3 903 / 74 / **33**; gpt-oss-20b 774 / 99 / 4.2; glm-5.3-flash 326 / 84 / **60**; deepseek-v4.1-flash 166 / **5** (now 404) | 70% of all calls; 776 M tokens on nemotron-super alone |
| OpenRouter | free band 1,000 req/day with $10 credit; credit **spent** (-$0.20 left) | 20 rpm | free band only | `openrouter/free` router 2,623 / **48**; nemotron-super:free 2,263 / 100 / 3.1; ultra:free 482 / 100 | second copy of the same nemotron models |
| Mistral | **free credits = a USD budget** (console: $10.02 for 4.07k requests Oct 1-7) | priced $0 by the gateway; no USD meter (no admin key) | **spent until 2026-11-01** (402 `billing_api_budget_exhausted`, 3,582 calls this month) | mistral-code-latest 2,882 / 99 / **1.2**; ministral-14b 496 / 100 / 5.5; codestral-2508 200 / 100 / 0.8 | 125 M tokens of room steps in a week, at the fastest latency in the rig |
| Google Gemini | free | **20 req/day per flash model** (learned from 429s, `model-limits.json`); flash-lite 500-1,000/day; 15 rpm, 250k tpm. Policy still says `capacity: google: 14400` | flash-3.5-lite spent 1,000 of 1,000 today; 3.7-flash spent 20 of 20 | 3.5-flash-lite 1,690 / 90 / 1.4; 3.1-flash-lite 535 / 98 / 2.3; 3.6/3.7/3.8-flash 27-59 each | best free ratings (3.8-flash overall 73.7, 3.7-flash 72.7), but tens a day |
| opencode-go | **paid subscription**: $60/month, $30/week, $12/5h windows (quota-state, from the API) | – | **monthly window spent until 2026-10-11 22:23 UTC**; **0 successful calls from 09-23 to 10-07** | – | in the last window (09-11 to 09-22): 3,142 calls, 157 M tokens, about $0.38 per M tokens |
| ModelScope | free credits (magicubes: 80/day; flagship 2, standard 1, light 0.5 per call) | – | 74 of 80 left today | Qwen3.8-27B 165 / 93 / 8.5; DeepSeek-V4.1-Flash 104 / 88 / 4.4; DeepSeek-V4-Pro 67 / 87 / 9.6 | lead and last-chance; 40-160 calls/day possible, 6 used today |
| GitHub Copilot | flat free plan, 200 premium requests/month | – | 200 of 200 left | gpt-4.1 and gpt-4o usable (overall 49 / 47) | last links of lead and last-chance; 0 used |
| Groq | free | 30 rpm, **8k tpm, request cap 7k tokens** | live | gpt-oss-120b 92 / 100 / **0.3**; qwen3.8-27b 24 / 100 / **0.1** | almost only probes: every lane it sits in has p50 requests above its 7k cap (bulk p50 12.6k) |
| llm7 | free | 40 rpm, 1 M tokens/day | live | codestral-latest 60 / 100 / 1.1 | head of condense and snippet, both nearly unused |
| Cloudflare | free | 10,000 neurons/day | 13% used | gemma-4-26b 24, llama-4-scout 11 | fallback tails of bulk, fast and condense |
| Local (ollama, 192.168.1.112) | free | host memory | live | qwen3:4b 30 / 80 / **29**; granite4:tiny-h 50 / 52 / 7.4 | **plan-paid: 27 of 61 answers** came from qwen3:4b |
| SambaNova | pay-as-you-go (needs a payment method) | 20/day per model on the free tab | paused, owner step | – | – |

Quality of what actually serves (quality-index.json):

| model | overall | coding | agentic |
|---|---:|---:|---:|
| nemotron-3-super-120b | 53.4 | 40.9 | **11.2** |
| gpt-oss-20b | 51.5 | 28.7 | 7.9 |
| nemotron-3-ultra-550b | **unrated** | | |
| glm-5.3 / glm-5.3-flash | 70.0 | 60.7 / 59.5 | |
| kimi-k3 | 75.1 | 69.2 | 80.0 |
| qwen3.8-27b | 68.4 | 58.3 | 78.7 |
| qwen3.8-max | 76.7 | 66.9 | 82.6 |
| gemini-3.8-flash | 73.7 | 70.7 | 72.5 |
| laguna-xs-2.1 | 32 | 19 | |
| gemini-3.1-flash-lite | 55.6 | 46.5 | 10.5 |

**Room outcomes by model, 30 days** (`model-outcomes.json`):

| model | rooms | merged | merge rate | error rate |
|---|---:|---:|---:|---:|
| nemotron-3-super (NIM) | 15 | 0.96 | **6.5%** | 78% |
| gpt-oss-20b | 12 | 0 | 0% | 61% |
| glm-5.3-flash | 6 | 0 | 0% | 100% |
| gemini-3.5-flash-lite | 5 | 0.89 | 19% | |
| nemotron-super:free (OpenRouter) | 3 | 0.83 | 32% | |
| kimi-k3 | 2 | 0 | | |

The planner prints "evidence code: 1 route(s) served merged rooms: nemotron-3-super (1)" and counts that as positive evidence.

## 3. Allocation today against the needs

### 3.1 One model serves every room lane, under five names
Successful calls by served model, 7 days:

| lane | nemotron-3-super (NIM + OpenRouter copy) | next |
|---|---:|---|
| code | **80%** | mistral-code 8% |
| reasoning | **71%** | mistral-code 15% |
| review | **54%** | mistral-code 19%, ministral-14b 12% |
| plan | 38% | gemini flash-lite 42% |
| strong | 30% | nemotron-ultra 30%, kimi-k3 20% |

- The same model is the head the bridge escalates *to*: on 22 goal-record ladders, "own lane, then strong".
- It is the reviewer of its own work too: reviewer rounds use review 18 and reasoning 7 of 71.
- The lanes differ in name, timeout and floor, not in what answers. Escalation and independent review are
  mostly fiction (already measured on 10-03 in `rig-model-2026-10-03-lanes-serve-their-weakest-model`; it has
  not changed).

### 3.2 One purse is planned five times
- At 19:07 every room lane headed on NIM, except code and plan, whose head was gemini-3.1-flash-lite
  (1,000/day).
- NIM's 429s are per-model: 4,026 on 10-03/04, while the account never sustained 40/min (5 minutes at the cap
  in a week).
- The planner's cross-lane booking (`BOOKED`, `model-plan:6004-6009`) adds only the head's provider. It adds
  only the lane's *last day* of calls (`usage_now`), and counts requests only (no tokens, no fallbacks).
- NIM's declared `day: 57,600` never binds, so five lanes stack on nemotron-super and fall over together at
  the peak.

### 3.3 Spent purses are still placed, and paid money is burnt on room steps
- **opencode-go:**
  - Its $60 monthly window carried 3,142 calls (157 M tokens) and was gone in about four room-days
    (09-13/14 and 09-21/22).
  - It has served **nothing for 15 days**, yet at 18:43 it was 5 of 7 links in review and reasoning and half
    of code, and 3 of 8 links in last-chance at 19:07.
  - The planner says "plans at zero capacity and does not lead a lane". It still keeps the links.
  - Sizing: the rare high-value lanes (lead 30, review-static 24, arbiter 8, plan-paid 6 a day, about
    68/day, about 2,000 a month) fit inside one monthly window. One room-day of review alone (965 calls) is
    a third of it.
- **Mistral's $10 of free credits** went in 7 days on room steps (3,582 requests, about 155 M tokens). The
  gateway prices it at $0, so nothing paced it; it is out until 2026-11-01.

### 3.4 The rare high-value lanes are served by the weakest models
The lanes whose single answer decides a merge or a plan:
- **review-static** (the static code review, 24/day): the top answerer is laguna-xs-2.1 (94 of 336). It is
  overall 32 / coding 19 and is itself *denied* from code and review as "prose at agent request size". The
  19:07 head is gemini-3.1-flash-lite (agentic 10.5).
- **plan-paid** (`min_quality: 80`): 27 of 61 answers came from **local qwen3:4b**, its `-fb2`. At 19:07 the
  whole lane is glm-5.3 > qwen3:4b.
- **arbiter**: 32% ok; 52 timeouts on NIM deepseek-v4.1-flash, which NIM now answers 404.
- **lead**: p50 120 s, 73% served by kimi-k3 at 114 s.
- **last-chance**: 0 calls in 14 days, though it holds the best free reasoning models (ModelScope
  DeepSeek-V4-Pro, Qwen3.8-27B).

Unused capacity that fits these lanes:
- Copilot: 200 requests/month, unused.
- ModelScope: about 80 credit-calls a day, 6 used today.
- Gemini 3.6/3.7/3.8-flash: 20/day each, overall 69-74. This tens-a-day class is the right size for lanes of
  6-30 calls a day.

Two rules keep the Gemini flashes out of these lanes:
- `midchain_unsafe: [google]` drops them from mid-chain positions ("review: 2 fallback position(s) dropped -
  midchain_unsafe google").
- `room_lane_min_daily` (300) keeps them from heading anything that is an AGENT_LANE.

### 3.5 Big models burned on small work, small models idle
- **nemotron-3-ultra-550b**, the largest NIM model (98% ok, p50 3.4 s), is unrated, so it clears no room-lane
  floor. It served **bulk 1,312 and fast 116** calls in 7 days, and the policy has a hand `admit:` for it in
  `strong` only.
- **ai_command** runs on lane `fast` (`devtools-stacks/canvas-workspace/ai-tasks.json`, `"lane": "fast"`).
  Its head is nemotron-3-super-120b, so a 120B (or 550B) model shortens a paragraph. The request p50 is 299
  tokens.
- **Groq** (0.1-0.5 s p50) sits in bulk, fast and condense, whose requests mostly exceed its 7k request cap. It
  answered 127 calls in a week, almost all probes.
- **The condense lane is too new to judge.** The condenser was pointed at it only on 2026-10-06
  (c746211f (archive: «fix: bridge/canvas review 2026-10-06 - switch ids, green before…»); live on 109: `RIG_CONDENSER_LANE=condense`, canvas restarted 15:20 UTC today) and has served 7
  calls since. Its chain (llm7 codestral > NIM gpt-oss-20b > gemma-4-26b > ... > local qwen3:4b) is the right
  class of model. The room-call drop on 10-07 (about 500 room calls in 24 h) means it has not been loaded yet.
- **The snippet lane** is hand-written in `config.yaml` (`hand_lane: snippet`) and never planned.
- **llm7** (1 M tokens/day) carried 60 calls; **Cloudflare** (10k neurons) 35.

### 3.6 Heads that fail their own lane's conditions
The planner's own review preview (19:02) says:
- "providers with a head that passes: none";
- the head glm-5.3-flash is "below the lane's quality floor; real p95 227 s over the 60 s head bound";
- it is a "volume reserve" head with 57,600 requests/day.

The floor itself is relative: "derived 61.7: the 0.5 quantile of overall on 10 routes that pass the hard
checks". It moves with whatever is reachable, so a thin catalogue lowers the bar instead of saying the lane is
thin.

### 3.7 Hand-tuned policy that data should decide
`/etc/litellm/providers.yaml` on 104 holds, written by agents and the panel:
- `strong.exclude_providers: [cloudflare, opencode-go]` and `strong.admit: [nemotron-3-ultra-550b-a55b]`;
- `midchain_unsafe: [google]`;
- `paid_tiers` and `paid_fallback_only` lists;
- `model_capacity` per model name (kimi-k3 16, qwen3.8-max 27, gemini 20, ...);
- `capacity: google: 14400`, contradicted by the learned 20/day;
- a `deny: kimi-k3 … plan-paid only`;
- per-model `model_tpm` and `model_rpm`;
- dated temporal denies that duplicate the quota state.

Each is a lane decision made by hand. Each goes stale; `capacity: google` already has.

## 4. Root causes: generic rules the planner lacks or gets wrong

Each root cause is stated as the generic rule that is missing, so the fix is a rule and not a list of edits.
Line numbers are `devtools-stacks/litellm/model-plan` at origin/main f5aadc61 (archive: «fix: the local-refusal install script pins provider-state as it is now») unless named.

**RC1. A lane name is both a role and a worker pool.**
- **Where:** the six mechanisms in section 1 (`model-guard:93, 811-841`; `canvas-lane-follow:529, 595`;
  `rigcore/lanes.py:117`; `rigcore/handover.py:82-88`; `rigcore/review/independence.py:29`;
  `rigcore/common/ladder.py:168`; `model-plan:3867, 3067, 4253`).
- **Missing rule:** a lane declares its *call shape*, and only work of that shape is sent to it.
  - A *loop of steps* is a room's own work, many calls at full step size. It is judged on speed first
    (owner: code).
  - *Few calls that must be right* are review, reasoning, arbiter, plan-paid and lead. They are judged on
    quality first (owner: review/reasoning).
  - The shape is measured: calls per caller per day from the spend log's `caller` and `room` metadata.
  - A room sidesteps or escalates only into lanes of its own shape.
  - A reviewer room is still a loop. It gets a loop lane whose model is independent of the author's model,
    not the judgment lane.
- **Today:** `LONG_BOUND_LANES = ("strong", "review", "reasoning")` (3374) gives review and reasoning the slow,
  smart head the owner asked for. The guard and the sidestep then send room loops to that head.

**RC2. A spent purse is demoted, not removed.**
- **Where:** `spent_quotas()` (2040-2052) says "The account is not removed: a lane it is the last link of
  keeps that link". The mark is applied at 6288-6292 (`capacity = 0`, `_purse_spent`).
- **At call time** `quota_gate.py:625-632, 787-796` drops every deployment of a spent provider anyway. So the
  planned links are dead until the reset.
- **Effects:**
  - At 18:43 review had 7 links and 2 live.
  - Chain length, provider diversity, the widen threshold (3 links on at least 2 providers,
    `WIDEN_LINKS`/`WIDEN_PROVIDERS` 5550-5551) and the panel all count dead links. So a lane that is really
    one or two links deep is never widened.
- **Missing rule:** a link whose purse is spent until T is out of the plan until T. `quota-replan` already
  re-plans at the reset. An emptied lane is reported and widened from live candidates.

**RC3. Booking is for the head only, by requests only, from one day of demand.**
- **Where:** `BOOKED` (688) is filled at 6004-6009 with `usage_now` (the lane's calls in `model-usage`'s
  `day.rows`) and only for `picked[0].provider`. `provider_headroom` (3095-3119) compares it with a declared
  `day` (NIM 57,600) that never binds. Fallback links are not booked, so one model sits in five lanes'
  fallbacks.
- **Measured effect:** nemotron-3-super serves 30-80% of five lanes, with 4,026 per-model 429s on 10-03/04.
- **Missing rule:** one booking pass over all lanes against every purse's real windows: requests per day and
  per minute, tokens per minute, USD or credits per period, and the per-model concurrency learned from 429s.
  - Every link's expected share is booked: the head share plus the fallback spill, both measured.
  - Demand is 7-day measured calls × tokens per lane, not the head's last day. A lane led by a 20-a-day model
    measures 17 a day, which the code itself notes (3074-3076).
  - Lanes book in order of value per call: few-call lanes take the scarce purses first, and loop lanes take
    the volume purses.

**RC4. Money purses are not paced.**
- **Where:**
  - opencode-go (flat $60/month, $30/week, $12/5h) is a `_prepaid` free row capped only by purse capacity
    (6228-6232, `purse_capacity` 838).
  - Mistral credits are priced $0 with a USD window that has no meter (no admin key).
  - Only ModelScope credits are "spent evenly" (`credit_capacity` 2179-2189 → `quota_state.credits_day_capacity`).
- **Measured effect:** opencode-go was gone in about 4 room-days and has served nothing for 15 days. Mistral
  was gone in 7 days.
- **Missing rule:** every purse with a period budget (USD, credits, percent-of-plan) gets a daily ration of
  *left ÷ days to reset*. A ration that cannot carry a loop lane's demand makes the purse a few-call purse.
  - This one rule replaces `paid_tiers`, `paid_fallback_only`, the `model_capacity` per-name table and
    `deny: kimi-k3 … plan-paid only`.

**RC5. Unfit is demoted, not excluded, and a local floor sits in judgment lanes.**
- **Where:**
  - `demote_unfit` (4072-4098) says "Only the order changes: an unfit model deep in a chain is a fallback of
    last resort". It applies to `AGENT_LANES` only.
  - `agent_unfit` is a substring list of model names (3870-3876; providers.yaml).
  - Widening may add an unrated model and lower the floor by 10, then 20 points (5544-5552).
  - `local_floor: qwen3:4b` reaches plan-paid.
- **Measured effect:**
  - review-static: laguna-xs-2.1 (overall 32, denied elsewhere as "prose") is its top answerer.
  - plan-paid: 27 of 61 answers from a 4B local model.
  - strong carries laguna and nemotron-nano-omni.
- **Missing rule:** a measured capability verdict (tool call at the lane's request size, `tool_probe` /
  capability_carry) excludes a model from every lane that needs that capability.
  - A judgment lane with no candidate above its floor is *empty*, and the caller takes its next rung or waits.
  - The floor is never satisfied by a model the lane would refuse at its head.

**RC6. The quality floor is relative to whatever is reachable.**
- **Where:** "floor review: derived 61.7: the 0.5 quantile of overall on 10 routes that pass the hard checks";
  code is the 0.25 quantile (42.3).
- **Effect:** when good providers are spent, the floor drops with them, and a thin lane looks healthy.
- **Missing rule:** the floor is the role's absolute bar from outcome data. Below it the lane is reported
  thin, and the call is sent to a rung that clears it.

**RC7. Ratings outrank outcomes, and unrated means excluded.**
- **Where:** "evidence code: 1 route(s) served merged rooms: nemotron-3-super (1)" treats 1 merge in 15 rooms
  (6.5%, Wilson lower bound 1.1%) as positive evidence.
- **Effect:**
  - nemotron-3-ultra-550b (98% ok, 3.4 s) is unrated. It clears no loop-lane floor and is spent on bulk and
    fast. Only a hand `admit:` lets it into strong.
- **Missing rule:** with enough rooms, rank loop workers by the measured merge rate (Wilson lower bound) from
  `model-outcomes.json`. Otherwise use the public rating, else a rating measured on our own stages (proposal
  `rig-model-2026-10-05-a-model-with-no-rating-is-measured-on-our-own-stages`).

**RC8. Single-shot work is routed by lane name, not by request size.**
- **Where:**
  - `ai-tasks.json` fixes `"lane": "fast"` (`ai_command.py:256`).
  - The `fast` head is nemotron-3-super-120b, with nemotron-ultra-550b behind it in practice.
  - Groq's 7k request cap sits in lanes whose p50 request is larger.
  - `snippet` is a hand lane.
  - `single_shot_order` (3563) applies only to review-static and arbiter.
- **Missing rule:** a single-shot call goes to the smallest capability class that clears its task's floor and
  fits its request size, ordered by latency. A big model is taken only when the small class is spent.

**RC9. Provider names and figures are hand-written in policy.**
- **Where:**
  - `midchain_unsafe: [google]` (5953-5959) works around Google returning its 429 inside a 400.
  - `exclude_providers: [cloudflare, opencode-go]` and `admit:` sit under strong, and `LEAD_TIER` hard-codes
    the same pair at 1806-1807.
  - `capacity: google: 14400` is contradicted by the learned 20/day.
  - Per-model `model_tpm` and `model_rpm`.
- **Missing rule:**
  - Error classification fixes the 429-in-400.
  - Allowances come from learned limits (`model-limits.json`, quota-state), and a declared number is only an
    unconfirmed prior.
  - Lane admission comes from the call shape and the ration (RC1, RC4).
  - No provider or model name appears in policy except the owner's own `lanes:` setting
    (`rig-model-2026-10-05-one-lane-setting-per-price-class`).

**RC10. No diversity between lanes.**
- **Where:** at 19:07 review and reasoning are the *same* chain (glm-5.3-flash > glm-5.3 > gemini-3.8-flash >
  glm-5.3). A room sidestepping review → reasoning "on quota" lands on the same exhausted models.
  `choose_reviewer_lane` cannot find a reviewer independent of the author when every lane serves the same
  family.
- **Missing rule:** lanes that stand in for each other (sidestep peers, escalation rungs, author vs reviewer)
  book *different* model families when the catalogue has them. This is booking (RC3) with family as a
  dimension.

## 5. Ranked changes

Ranked by expected effect on what the owner asked for: use every service to the full, small models where they
suffice, expensive models for rare high-value calls. Each change names what it deletes.

| # | change (generic rule) | expected effect (measured base) | risk | deletes |
|---|---|---|---|---|
| 1 | **Call shape per lane (RC1).** Loop lanes carry room steps: `code` and its variants, `strong`, and a reviewer-loop lane. Judgment lanes (review, reasoning, arbiter, plan-paid, lead, review-static) take few calls and are never a room's work lane. The guard, follower, sidestep, handover and resolver choose among loop lanes only. | review and reasoning drop from 965 and 1,133 room-step calls a day to their own few-call demand. The owner's "smart and slow" then works without slowing rooms. The loop lanes get the volume purses. | Medium: loop capacity at peak (13.9k calls a day) must come from booked variants (#3), not from sidestepping into judgment lanes. | review/reasoning in `model-guard` `LANES` and `PEER_LANES`; handover's code→review switch; `RESOLVER_LANE = reasoning`; `volume_reserve` and `room_lane_min_daily` on review/reasoning |
| 2 | **Spent means out until the reset (RC2).** | Chains show their real depth: review was 2 live links of 7 at 18:43, and opencode-go was 5 of 7. Widening fills from live candidates, and the guard and panel stop counting dead links. | Low: `quota-replan` already re-plans at the reset, and an empty lane is reported. | the keep-the-last-link exception in `spent_quotas`; the `_purse_spent` demotion path; `exclude_providers: [opencode-go]` |
| 3 | **One booking pass over all lanes, with every money purse paced (RC3, RC4, RC10).** Demand is 7-day calls × tokens per lane and shape. Every link's share is booked against requests/day, per-model concurrency (learned from 429s), tokens per minute and USD or credit rations. Few-call lanes book scarce purses first. Peer lanes book different model families. | NIM's per-model overload (4,026 429s in 2 days) is spread over its other models (ultra 98% ok, glm-5.3, gpt-oss-20b) instead of five lanes on nemotron-super. opencode-go's $60 lasts the month as about 68 judgment calls a day on models rated 73-77 (qwen3.8-max, mimo-v2.6-pro, grok-4.7, kimi-k3), instead of about 4 room-days. Mistral, when back on 11-01, gets about $0.33 a day. | Medium: the planner core. Verify on recorded inputs (quota-state, spend log, catalogue) before a live write. | head-only `BOOKED` and `usage_now`; `model_capacity` name table; per-provider `capacity:` numbers; `paid_tiers` / `paid_fallback_only`; `deny: kimi-k3 … plan-paid only` |
| 4 | **A capability verdict excludes; judgment lanes have no unfit or local floor (RC5, RC6).** | review-static, plan-paid and arbiter stop being answered by laguna-xs-2.1 (overall 32) and local qwen3:4b (27 of 61 plan-paid answers). An empty judgment lane hands the call to the next rung. | Low to medium: more empty-lane events. Each must say so and fall to the ladder, not fail silently. | `demote_unfit` and the `agent_unfit` name list; `local_floor` outside local lanes; floor-lowering widen steps on judgment lanes |
| 5 | **Fill the rare lanes from scarce purses by value.** This mostly falls out of #3. In addition, fix the 429-inside-400 classification so Google flashes can sit mid-chain (RC9). | Gemini 3.6/3.7/3.8-flash (20/day each, overall 69-74), ModelScope (about 80 credit-calls a day, 6 used today) and Copilot (200 a month, unused) carry the 68 judgment calls a day. Arbiter today is 32% ok, lead p50 120 s. | Low | `midchain_unsafe: [google]`; `strong.admit` |
| 6 | **Rank loop workers by outcome (RC7).** Use the merge-rate lower bound when n is enough, else the public rating, else a rating measured on our stages. | nemotron-3-super (6.5% merged, n = 15) stops winning on the "1 merged route" evidence rule. nemotron-ultra-550b gets measured instead of being spent on bulk. | Low to medium: small n. Use the Wilson bound and say n. | the "≥ 1 merged = evidence" rule |
| 7 | **Single-shot calls by request size and latency (RC8):** ai_command, snippet, fast and condense take the smallest class that clears the task floor. | ai_command (p50 299 tokens) moves off a 120B/550B model to Groq, llm7 or Cloudflare at 0.1-1 s, and the big NIM models are freed for loops. Groq, llm7 and Cloudflare stop idling (127, 60 and 35 calls a week today). | Low | the fixed `"lane": "fast"` in `ai-tasks.json` (it becomes a size class); the hand-written `snippet` lane in `config.yaml` |

### Migration order: each step deletes what it replaces
1. **Demand input.** 7-day lane demand per call shape from the spend log, which the planner reads instead of
   `model-usage` `day.rows`. Deletes `usage_now`-based booking. This step is a prerequisite and changes no
   chain by itself.
2. **#2, spent out until the reset.** Small and independent; it makes every later measurement honest.
3. **#4, capability exclusion and no local or unfit floor in judgment lanes.**
4. **#3, all-lane booking and rations,** with #5's classification fix. Deletes the hand capacity, the paid
   lists, `exclude_providers` and `admit`.
5. **#1, call shape.** It needs #3 so that loop capacity is booked before review and reasoning stop
   absorbing room steps. Deletes the sidestep, handover and resolver routes into judgment lanes.
6. **#7, single-shot by size.**
7. **#6, outcome ranking,** together with the existing proposal for measured ratings.

### Existing proposals this consolidates
These are already filed and overlap. They should be merged into the task this review files, or closed by it:
- `rig-model-2026-10-03-lanes-serve-their-weakest-model`: the same finding on 10-03, unchanged on 10-07.
- `rig-model-2026-10-04-a-lane-is-a-role-and-a-variant-is-a-model`: the loop-lane variants in #1.
- `rig-model-2026-10-06-models-get-roles-by-capability-class-and-sub-agents-a-runner-lane`: classes for #4
  and #7.
- `rig-model-2026-10-05-one-lane-setting-per-price-class`: the owner's only remaining hand setting.
- `rig-model-2026-10-05-a-model-with-no-rating-is-measured-on-our-own-stages`
- `rig-model-2026-09-29-the-rig-does-not-rate-models-by-what-their-rooms-achieve`: #6.
- `rig-model-2026-09-23-small-jobs-go-to-small-providers`: #7.
- `rig-bridge-2026-10-03-the-reviewer-is-the-authors-model`: RC10.
- `rig-model-2026-10-07-a-credits-provider-is-metered-in-dollars-from-its-own-api`: the meter that #3's
  rations read.
