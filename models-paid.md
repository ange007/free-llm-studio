# Paid options under $20/month for agentic development

A dated research log that ends in a decision. Token prices and context sizes come from LiteLLM's price
list (pulled live), scores from our quality index (`quality-index.json`), plan terms from the vendors'
own pages. Check before paying: trackers disagree, GLM especially.

## The point is volume, not the price of a model

Measured on this rig: **1121 calls a day** on a single tier, averaging **54,000 input tokens** per call.
That is **60M input tokens a day**, 1.8 billion a month.

| model | $/month at our volume | times over $20 |
|---|---|---|
| DeepSeek V4 flash (cheapest) | $258 | 13× |
| MiniMax M2.7 | $480 | 24× |
| Gemini 3.5 Flash | $2,845 | 142× |

**Per-token billing does not fit into $20 at our volume by any route.** And that is not about which model
— it is that every call carries 54k of context.

What does fit into $20/month:

| context per call | calls/day on the cheapest model |
|---|---|
| 54k (as it was) | 87 |
| 30k | 155 |
| 20k | 229 |
| 14k (the fixed part: rules + tool schemas) | 322 |

The fixed 14k is the floor of that saving — below it you are cutting rules or tools.

## Scores: `agentic` matters more than `coding`

A model that writes good code and cannot hold a tool loop is useless for this work.

| model | agentic | coding | overall | context | $/M in | tools |
|---|---|---|---|---|---|---|
| Claude Sonnet 5 | **86.1** | 61.2 | 75.0 | 1,000,000 | $2.00 | yes |
| Gemini 3.5 Flash | **77.5** | 56.1 | 69.0 | 1,048,576 | $1.50 | yes |
| Grok code fast | 54.7 | 45.2 | 37.7 | 256,000 | **$0.20** | yes |
| Gemini 3.5 Flash Lite | 52.3 | 35.8 | 60.0 | 1,048,576 | $0.30 | yes |
| MiniMax M2.7 | 44.8 | 41.2 | 50.0 | 1,000,192 | $0.26 | yes |
| GLM-5 | 43.6 | 59.2 | 62.0 | 202,752 | $0.80 | yes |
| DeepSeek V4 flash | 32.9 | 38.9 | 42.0 | 1,000,000 | $0.14 | yes |
| Kimi K2.5 | 29.2 | 52.5 | 55.0 | 262,144 | $0.60 | yes |
| **Nemotron 3 ultra** (our `plan` at the time) | **27.3** | 48.4 | 54.0 | 300,000 | free | yes |

That last row explains what we were seeing: our workhorse had one of the lowest agentic scores on the
list — it read and barely acted, averaging 130 tokens of response. Best agentic-per-dollar: **Grok code
fast** (54.7 at $0.20/M) and **Gemini 3.5 Flash Lite** (52.3 at $0.30/M).

## Fixed plans under $20/month

The only realistic route at our volume: pay for a quota, not for tokens.

| plan | price | what it gives | notes |
|---|---|---|---|
| **Atlas Cloud Starter** | $10/mo | 800k credits/day; DeepSeek V4, Kimi K2, GLM-5, MiniMax M2, Qwen3 — one key, OpenAI-compatible | credits = in×multiplier + out×multiplier; weekly cap resets Monday 00:00 UTC |
| **Atlas Cloud Lite** | $20/mo | 1.8M credits/day, same families | mid-period upgrade is pro-rated |
| **OpenCode Go** | $10/mo ($5 first) | GLM, Kimi, Qwen, MiniMax, MiMo, DeepSeek under one key | daily / weekly / monthly limits |
| **GLM Coding Plan Lite** | $18/mo ($12.60 annual) | GLM-5.2, GLM-5-Turbo, GLM-4.7, GLM-4.5-air; ~80 prompts/5 h, ~400/week | **Anthropic-compatible** endpoint; GLM-5.2 eats 3× quota at peak 14:00–18:00 UTC+8 |
| **Kimi Andante** | ~$19/mo | Kimi access inside coding tools | 5-hour window |

Common to all: "unlimited" plans no longer exist, refunds do not exist, start at the lowest tier.

## What that means here

1. **Free tiers stay the workhorse.** No plan under $20 covers 60M input tokens a day.
2. **A plan is bought for one tier**, the one where the agentic score decides — `code` and `plan`. The
   rest (`fast`, `bulk`, `review`) stay free.
3. **Volume is the main lever.** Read deduplication, `/clear` and narrower tool profiles already cut
   context; at 20k per call, $20 buys 229 calls/day per-token — which makes a paid tier a working tool
   rather than a reserve.
4. **Atlas Cloud fits our shape best**: an OpenAI-compatible endpoint means it becomes one more provider
   in the LiteLLM chains with no separate integration. GLM Lite is interesting for also giving an
   Anthropic-compatible endpoint.

## What a request is made of, and what was done about it (2026-08-11)

Measured, not estimated: the average call was **54,000 input tokens** against a condensation threshold
of 60,000.

| part | was | became | how |
|---|---|---|---|
| SDK system prompt | 4,195 | 4,195 | not ours, cannot change |
| MCP schemas | 4,206 | **3,381** | 14 descriptions shortened in `serverkit-mcp` (2,532 → 1,707) |
| MCP schemas in the `dev` profile | 4,206 | **2,349** | `context7` left only in `full` and `research` — zero calls in 3,771 |
| skills and repo context | ~6,000 | ~5,700 | the habits section moved into an on-demand `tool-habits` skill (−1,805 chars) |
| **one observation in history** | up to 30,000 chars (~7,500 tokens) | **8,000 chars (~2,000)** | `max_message_chars` |

The last row did most of the work. In a live conversation a single `browser_get_state` observation was
**107,691 characters (~26,900 tokens)**, and there were two of them; seventeen observations together came
to 63,558 tokens. Truncating at 8,000 characters takes ~50,000 tokens out of a history like that.

On the browser specifically: a tool set is chosen whole, so `browser_get_state` cannot be dropped from a
profile on its own — its cost is now cut by the output truncation instead.

**Hooks that keep history from growing** (`pre_tool_use`, refusing before execution):

- `dedupe-reads` — the same file byte for byte, from the third time (sha256 comparison);
- `big-read-guard` — a file over 1,200 lines in full; asks for a range or `grep -n`.

Both cap out at 10 refusals per conversation: a guard that can jam the agent is worse than the problem.

**What it does for the budget.** At 20k per call, $20/month buys 229 calls a day per-token (against 87 at
54k). That is what turns a paid tier from a reserve into a working one — and why volume is worth
squeezing before a plan is bought.

### Measured on a live conversation, 2026-08-11 (not an estimate)

The first request of a new conversation, from the server's own events:

| part | was | became |
|---|---|---|
| tool schemas | 10,442 | **9,376** (sub-agent launching removed) |
| skills triggered by the text | 7,972 (9 skills) | **1,803** (2 skills) |
| always-on skills | 8,726 | **5,617** |
| SDK system prompt | 4,019 | 4,019 |
| the message | 487 | 487 |
| **total** | **31,482** | **≈ 21,304** |

What made the difference:

- **Triggers were far too wide.** `model-tiering` listened for 181 words — among them "make", "create",
  "write", "fix" — so it fired on nearly every message, carrying 8.7 KB. Now 7 words, all about models.
- **`project-selection` duplicated the map** already in the always-on `01-workspace`. Disabled.
- **Two skills came from `vendor/`**: an `AGENTS.md` from eloquent-power-joins and a `CLAUDE.md` from
  livewire. The loader walks the project directory and picks them up — somebody else's instructions to
  their contributors, in every one of our requests.
- **Sub-agent launching** cost 1,066 tokens of schema and, across 2,112 recorded calls, was used **not
  once**. The task tracker next to it — 84 calls — stayed.
- **ponytail and caveman** are on demand now rather than always on. Their substance (the "laziest thing
  that works" ladder, and terseness) is already in `00-defaults` in ten lines; the plugin bodies are the
  same advice as 20 KB of slash-command reference.

The heaviest schemas are **built-in, not MCP**: the task tracker at 1,364 tokens, `file_editor` 613,
`terminal` 518. All MCP servers together weigh less than the tracker plus sub-agent launching did.

## Plans, not tokens — as of 2026-08-11

Prices move faster than this file, so every row carries a date. Checked that day:

| Service | Plan | Price | Quota and window | Models |
|---|---|---|---|---|
| OpenCode | Go | **$10/mo** | $12 / 5 h · $30 / week · $60 / month *of API spend* | Grok 4.5, GLM-5.2, Kimi K3, Qwen3.8 Max, DeepSeek V4, MiniMax M3 |
| MiniMax | Token Plan Starter | $10/mo | 100 requests / 5 h | M3, M2.7, M2.7-highspeed |
| Z.ai | GLM Coding Lite | $18/mo ($12.60 annual) | 10,000 credits / week | GLM-5.2 … GLM-4.7, 1M context |
| Anthropic | Claude Pro | $20/mo ($17 annual) | 5-hour window + weekly cap, shared with the chat | Sonnet 4.6/4.5 (no Opus) |
| Anthropic | Claude Max 5x | $100/mo | 5× Pro | + Opus |
| Cerebras | Code Pro | $20–100/mo | daily reset | Qwen3-Coder 480B, GLM-4.6; up to 2,000 tok/s |

**What changed from the morning's version.** GLM's entry price doubled: $10 → $18. Kimi moved to five
tiers from ¥49 and keeps K3 behind a waitlist. `OpenCode Go` appeared — the only one found that gives a
straight spend ceiling ($12/5 h) rather than credits, so it can be compared with our tokens without a
translator.

**The shape of a plan matters more than its price.** Three different windows: 5-hour (MiniMax, Claude),
weekly (GLM, Kimi) and daily (Cerebras). Our profile is long agent chains in the evening; a weekly window
means the longest wait if it is exhausted on Monday.

**The number that is not ready yet.** Our cost is not a price per million, it is a *number of calls*:
1,121 a day, measured. No $20 plan survives that per-token, so the question is not "which plan" but
"does a stronger model take fewer calls per task". That can only be answered on conversations created
after these cuts — `oh-context-meter` writes it hourly into `measurements/context-meter.tsv`, and the
decision is worth waiting for the data.

**Check prompt caching before buying.** We have a stable request prefix of ~15k tokens (tool schemas
9.4k + always-on skills 5.6k). Providers that support prompt caching charge about 10% for such a prefix.
That changes the arithmetic more than the choice between $10 and $18, and none of the vendors'
calculations mention it.

## Prompt caching: who does it and what they charge

| Provider | Caches | Cache read | Write | Minimum |
|---|---|---|---|---|
| DeepSeek | automatic | **0.1×** | 1× | — |
| Anthropic | only with `cache_control` | **0.1×** | 1.25× (5 min) / 2× (1 h) | 1,024–4,096 tok |
| Z.AI (GLM) | automatic | ~0.2× | free | — |
| Grok (xAI) | automatic | 0.25× | free | — |
| Moonshot (Kimi) | automatic | 0.25× | free | — |
| Google Gemini | 2.5+ implicit, others explicit | 0.25× | input + a 5-minute charge | 1,024–4,096 tok |
| OpenAI | automatic | 0.25–0.5× | free / 1.25× | 1,024 tok |
| Groq | automatic | 0.5× | free | — |

**It already works here, partly.** In a conversation running at the time: 65,920 tokens read from cache —
the provider's automatic caching, which nobody configured.

**What we do not do is set cache points.** The SDK has `caching_prompt: true`, but caching only engages
when the model is marked `supports_prompt_cache`, and for our `litellm_proxy/*` aliases it does not know
that:

```
litellm_proxy/code      cache=False
claude-sonnet-4-5       cache=True
```

Cured with `capability_overrides: {"supports_prompt_cache": true}` in the settings. Worth doing together
with a move to a paid Anthropic route — that is where 0.1× on the prefix becomes money. For the
automatic providers (DeepSeek, GLM, Kimi, Grok) nothing needs enabling.

## The models we care about — our numbers, not the marketing

`agentic` and `overall` from our own `/etc/litellm/quality-index.json`. Prices from LiteLLM's data, i.e.
the same route we actually call through.

| Model | Where it sits here | in/out $/1M | cache read | agentic | overall |
|---|---|---|---|---|---|
| Kimi K3 | no route (in OpenCode Go, $10) | — | 0.25× auto | **94.9** | 83 |
| Claude Sonnet 5 | `reasoning-paid` (OpenRouter) | 3.00 / 15.00 | 0.30 (needs `cache_control`) | 86.1 | 75 |
| Qwen3.8 Max | no route (in OpenCode Go) | — | — | 85.9 | 78 |
| Gemini 3.6 Flash | `review`, `gemini36` | 1.50 / 7.50 | 0.15 | 82.3 | 69 |
| **GLM-5.2** | **`glm` — NVIDIA NIM, free** | **0** | ~0.2× auto | **81.0** | 70 |
| MiniMax M3 | `code`, `reasoning` — NIM, free | 0 | — | 63.3 | 59 |
| Ling 3.0 Flash | `ling-paid` | — | — | 54.0 | 53 |
| Gemini 3.5 Flash Lite | `fast`, `bulk`, `critic` | 0.30 / 2.50 | 0.03 | 52.3 | 60 |
| DeepSeek V4 Pro | `deep-review`, `review-paid` | 0.28 / 0.42 | 0.028 auto | 49.4 | 49 |
| GLM-5 | — | 0.40 / 1.75 | auto | 43.6 | 62 |
| DeepSeek V4 Flash | — | ~0.14 | 0.028 auto | 32.9 | 42 |
| Kimi K2.5 | — | — | 0.25× auto | 29.2 | 55 |
| **Nemotron 3 Ultra** | **`plan`, `smart-reserve` — free** | 0 | — | **27.3** | 54 |

**The most expensive mistake in this table is ours.** The `plan` tier held the weakest agentic model on
the list (27.3) while GLM-5.2 at 81.0 sat at the same free provider, already configured as `glm`.
Planning is exactly where weak agency costs steps. Moving the route is one line of LiteLLM config.

## OpenRouter: worth paying, but not for tokens

| What | How much |
|---|---|
| Token markup | **none**, the provider's price |
| Card top-up fee | 5.5%, minimum $0.80 |
| Free models, no purchase | **50 requests/day**, 20/min |
| Free models, after a $10 purchase | **1,000 requests/day**, 20/min |
| BYOK | free quota, then 5% |

**This is what is worth paying for there: the limit, not the tokens.** A one-time $10 raises the daily
free-model quota from 50 to 1,000 requests — against our measured 1,121 calls a day. The money stays on
the balance and is only spent if a paid model is called. The $0.80 minimum fee means: put in $10 at once,
not two at a time.

What not to do there: keep the main volume on paid tokens. 20 requests/min cannot be bought with any
top-up, and that is the ceiling for agent loops.

**The order of steps, each cheaper than the next:**

1. Move `plan` from Nemotron (27.3) to GLM-5.2 (81.0) — free, the largest quality gain.
2. A one-time $10 on OpenRouter — quota 50 → 1,000 requests/day.
3. Wait for `oh-context-meter` data from conversations created after the cuts.
4. Only then a $10–20 plan, if steps per task are still too many. `OpenCode Go` is interesting for
   giving access to exactly Kimi K3 (94.9) and Qwen3.8 Max (85.9) — the two strongest agentic models in
   the table.

## Speed: measured, and what it changed (2026-08-11, evening)

Tiers through the proxy, after the chains were rebuilt:

| Tier | Who answers | Measured | Before |
|---|---|---|---|
| `plan` | GLM-5.2 — Mistral | **0.4 s** | Nemotron 3 Ultra, 8.8 s in the chain, the model itself 40–66 s |
| `code` | Gemini 3.5 Flash — Google | **0.8 s** | 8.6 s |
| `review` | Gemini 3.5 Flash | 1.1 s | 4.4 s |
| `reasoning` | GLM-5.2 — Mistral | 0.5 s | 7.9 s |
| `fast` | Nemotron 3 Nano 30B — NIM | **0.9 s** | 32.8 s (failing over to laguna) |
| `bulk` | Nemotron 3 Nano 30B — NIM | 0.5 s | 8.2 s |

**The route matters more than the model.** GLM-5.2 through NIM: 25, 40 and 130 s across three
measurements. The same GLM-5.2 through Mistral: 0.4 s. The ban is on the route now, not on the model.

**What lost its place as a primary, from that evening's measurements:**

- Nemotron 3 Ultra (NIM) — 40 s, then 66 s. Into the tail of the chains.
- MiniMax M3 (NIM) — 429 three times in a row. A NIM account can be exhausted, while the generator was
  treating its capacity as 57,600/day.
- Kimi K2.6 (NIM) — 404 twice: the route does not exist, though the model is in the catalogue.
- Gemini 3.1 Pro (Google) — 429 on the first request: no pro quota on our key.
- Poolside Laguna XS (NIM) — 503 "worker local total request limit reached (338/32)".

### Two holes in our own generator that this exposed

1. **`model-catalog` set `latency = None`** on every model (bench latency is four tasks, so it was kept
   separately) and the probe was only read under `--verify`. So in a normal run the speed criterion was
   missing **for everyone** — and a missing criterion is renormalised away, which is to say it does not
   penalise. That is how a 40-second model won the thinking tier. The catalogue now merges the probe:
   `latency`, `probe_slow`, `probe_missing`, ignoring measurements older than two weeks.
2. **The rule "slower than local goes to the tail" only saw the flag from `--verify`**, not from the
   catalogue. Now it sees both.

The policy was wrong too: `openrouter-free` capacity was 50/day (as if nothing had been bought) when the
$10 was already paid — now 1,000. And `code` got a quality floor of 55, or the tier went to whatever was
half a second faster and worse at the tasks.

**How to check from now on.** `model-probe --force <service:model>` measures one model,
`model-plan --verify` builds chains only from what answered, `llm-verify` shows who actually answers each
tier. Measurements go stale in days: NIM is exhausted today and may be the fastest tomorrow.

## Weighing intelligence against speed (a method, not a preference)

"Smart but slow — is that acceptable?" has no answer while the quantities are in different units. Here
they reduce, because `oh-model-bench` gives **a score and a time on the same four checkable tasks**:

```
seconds per solved task = bench time / score
```

A model twice as slow but twice as reliable gives the same result — which is what "acceptable" means.
Look at `model-value` (sorts by that number and shows the agentic score next to it), `model-value --tier
plan` for the limit.

**What this cannot be measured with: a short probe.** Measured 2026-08-11: the `code` tier answered two
tokens in **0.8 s** and took **50 s** for the four bench tasks; `review` — 1.1 s against **8.5 minutes**.
A short request tests the route, not the model.

**"Acceptable up to a point" is now a number in the policy.** `tiers.<tier>.max_step_seconds`, by profile:

| Profile | Per-step limit | Why that number |
|---|---|---|
| `quality` (plan, code, review) | 45 s | one long deliberation is cheaper than a wrong plan |
| `balance` (reasoning) | 15 s | many steps in a row, each multiplied by their count |
| `speed` (fast) | 3 s | the bridge calls this inside its own work — titles, summaries |
| `throughput` (bulk) | 10 s | daily capacity matters, but not at the price of hangs |

Above the limit a model does not disappear — it stays in the **tail of the chain**, where waiting beats
failing. A model the bench has never seen is not penalised: "not measured" is not "slow".

### What that produced that day

| Tier | Was | Became | s/solved |
|---|---|---|---|
| `plan` | Nemotron 3 Ultra, 40–66 s | GLM-5.2 (Mistral) | 0.53 |
| `code` | Gemini 3.5 Flash | GLM-5.2 (Mistral) | **0.55 instead of 16.8** |
| `review` | Gemini 3.5 Flash, 8.5 min on the bench | GLM-5.2 (Mistral) | 0.57 |
| `reasoning` | GLM-5.2 (Mistral) | unchanged | 0.51 |
| `fast` | failing over to laguna, 32.8 s | Nemotron 3 Nano (NIM) | 2.7 |

The agentic score did not drop, it rose: 78.1 (Gemini) → 81.4 (GLM-5.2). Smarter **and** faster — because
the problem was the route, and the fact that nobody was weighing speed.

### Three data errors this dragged out

1. **Gemini's free quota is 20 requests a day per model**, not 500. Taken from the API's own refusal:
   "limit: 20, model: gemini-3.5-flash". With 500 in the policy the generator made Gemini the primary, it
   burned out in minutes, and the tier fell through to the local `qwen3:8b`.
2. **`code` and `review` were rated on the `coding` category**, where half our models have no data. Now
   on `agentic`: this tier edits files and calls tools, it does not write olympiad functions.
3. **`--write` could write a config from stale data.** I did exactly that, and got 77 s on `code` and a
   local model on `plan` for a few minutes. `--write` now turns on `--verify` itself; `--no-verify`
   disables it.

**What stayed awkward.** Four tiers ended up at one provider (Mistral, 2,000 requests/day against our
~1,121). The fallback chains differ, but if Mistral starts throttling, all four sag together.

## Looking for a second provider (2026-08-11, night)

Four tiers on Mistral is one bad evening at a provider and four dead tiers.

**Found: Groq.** It had been in the catalogue registry all along, failing with `403 Forbidden`, which
reads as "bad key". It was Cloudflare: `get()` sent no `User-Agent` and the answer was `error code:
1010`. The same bug was in `model-probe`. Both fixed; the key had always worked.

What is there on our key (15 models) and what our bench showed:

| Model | Bench | s/solved | Index (agentic) |
|---|---|---|---|
| `openai/gpt-oss-120b` | **3/4** in 2,140 ms | **0.71** | 28.9 |
| `llama-3.3-70b-versatile` | 2/4 in 612 ms | 0.31 | — |
| `qwen/qwen3.6-27b` | 1/4 in 6,731 ms | 6.7 | 49.1 |

The interesting part next to it: **the same `gpt-oss-120b` on NIM** benched as four timeouts across 240
seconds. On Groq — 3/4 in 2.1 seconds. The route is not a detail.

**Not found: a free model of GLM-5.2's calibre (agentic 81) outside Mistral.** Everything we can reach was
checked: GLM-5.2 on NIM is 25–130 s; Gemini 3.6 Flash is 82.8 but 20 requests a day; the best free thing
on OpenRouter is `poolside/laguna-s-2.1` at 65.3 and it does not call tools. There is no second one.

**What was done instead — different providers inside the chains.** Every tier now falls between services
rather than within one:

```
plan       mistral -> gemini -> mistral -> gemini -> ollama -> nim -> openrouter
code       mistral -> gemini -> nim -> gemini -> mistral -> openrouter -> ollama
fast       nim -> mistral -> openrouter-free -> google -> groq -> ollama
```

**One change in the generator.** It declared "our bench outranks any leaderboard" while the code only used
the bench when the index had nothing. So `gpt-oss-120b` with 3/4 of our tasks carried a rating of 28.9 and
failed even the `fast` floor (30). The rating is now the better of the two, with the bench still capped at
0.6 of the scale: four small tasks show that a model follows instructions and say nothing about twenty
steps in a row. So this promotion opens `fast` and `bulk`, and does not open `code`.

**What remains as a paid option if Mistral fails.** GLM-5.2 through OpenRouter — ~$0.40/1M input with
automatic caching at ~0.2×. At our volume as a primary that is ~$9/day, so no. As a fallback that engages
for hours during an outage — cents. `paid: openrouter: true` in the policy plus a spend limit is enough.

## Paid plans at our volume: the first filter is whether there is an API

Our bridge goes through LiteLLM, so a plan without an open endpoint does not exist for us, whatever the
model: **Claude Pro/Max is a CLI, Cursor and Copilot are IDEs.** Their models are unreachable for an
agent, and that rules out most of the market before price comes up.

The second filter is the baseline. GLM-5.2 works here for free (agentic 81.4; 0.53 s per solved task). A
plan has to beat that, or it is a paid step backwards.

| Service | Price | What it gives | API | Models against our baseline |
|---|---|---|---|---|
| **OpenCode Go** | **$10** ($5 first month) | officially **$12 per 5 h, $30 per week, $60 per month** of volume; per-model limits differ and they publish no table | yes, OpenAI-compatible `opencode.ai/zen/go/v1/chat/completions` | **above**: Kimi K3 94.7; Qwen3.8 Max 86.4 |
| Synthetic | $20 | 125 requests / 5 h (~600/day) | yes, OpenAI-compatible | **below**: GLM-4.5, Kimi K2, DeepSeek 3.1 |
| CheapestInference Core | $14.99 | an 8-hour window per day, unlimited, 1 concurrent request | yes, OpenAI + Anthropic | **below**: DeepSeek V4 Flash 32.9 |
| CheapestInference Frontier | $57 | same window | yes | above (Kimi K2.7, GLM-5.2, MiniMax M3), but out of budget |
| Featherless Premium | $25 | units of concurrency, not tokens | yes | middling, depends on the model |
| Standard Compute | from $39 | no windows or caps | yes | above (closed models available), out of budget |
| Atlas Cloud Coding Plan | from ~$10 | a daily credit allowance | yes, for Claude Code/Cline/Codex | GLM, Kimi, MiniMax, DeepSeek |

### In our calls

Per million: Kimi K3 — $3 in / $15 out, cache read **$0.30**; Qwen3.8 Max — $2 / $6, cache $0.25. Our
call: 21.3k in (15k of it the stable, cacheable prefix) and ~1k out.

| Model | Cost per call with caching | What $15/month of the Go plan buys |
|---|---|---|
| Kimi K3 (94.7) | $0.038 | ~395 calls/month = **13 a day** |
| Qwen3.8 Max (86.4) | $0.022 | ~680 calls/month = **23 a day** |
| DeepSeek V4 Flash (32.9) | $0.0026 | from the $60 allowance — ~770 **a day** |

### Conclusion at that point

**No plan under $20 replaces our free primary tier.** Our volume is 1,121 calls a day and $20 does not buy
it anywhere: Synthetic gives half, CheapestInference Core gives unlimited on a model three times weaker
than our free one.

**But $10 for OpenCode Go buys something we do not have — a ceiling.** Our maximum is 81.4 agentic, and it
is on the hard steps that it runs out. Kimi K3 (94.7) and Qwen3.8 Max (86.4) are unreachable by any free
route and are here for ten dollars, behind an OpenAI-compatible endpoint LiteLLM treats as an ordinary
provider.

Thirteen K3 calls a day is not a working tier. It is an **escalation tier**: when a step has failed twice,
when a plan will not come together, when one accurate conclusion is needed. The bridge already escalates
on repeated tool failures — that is where this plugs in.

## The official Go limits, and what they buy us

One purse across all models: **$12 per 5 hours, $30 per week, $60 per month.** There is no separate
premium quota — those models simply buy less for the same money, because no discount was negotiated on
them. After the limits are spent the free models remain available.

Their table (requests per month, "under typical usage patterns") against our measurement at 21.3k of
context with caching:

| Model | Score | $/our call | Ours per day | Their estimate/day | Coverage of our volume |
|---|---|---|---|---|---|
| Kimi K3 | 94.7 | 0.0384 | 52 | 16 | 5% |
| Qwen3.8 Max | 86.4 | 0.0224 | 89 | 27 | 8% |
| **GPT 5.6 Luna** | **86.0** | **0.0028** | **724** | **341** | **65%** |
| Grok 4.5 | 84.8 | 0.0261 | 77 | 20 | 7% |
| MiniMax M3 | 64.4 | 0.0034 | 587 | 533 | 52% |
| Kimi K2.7 Code | 64.2 | 0.0136 | 147 | 225 | 13% |
| DeepSeek V4 Pro | 50.3 | 0.0026 | 768 | 571 | 68% |
| DeepSeek V4 Flash | 33.9 | 0.0014 | 1,457 | 5,271 | 130% |

The gap between the columns is the price of our prefix: their numbers ignore caching, ours pay $0.02
instead of $0.20 for 15k of the 21.3k input. We plan against theirs, the pessimistic one.

### The main find: cheap and smart both exist

I had priced "frontier" by Kimi K3 ($3/$15) and Claude ($3/$15) and concluded strong models were out of
reach. Price and intelligence do not correlate the way I assumed:

| Model | Score | $/1M in | $/1M out | cache in | $/our call | Calls/day for $20 |
|---|---|---|---|---|---|---|
| gpt-5.6-sol | 94.7 | 5.00 | 30.00 | 0.50 | 0.069 | 10 |
| claude-fable-5 | 93.1 | 10.00 | 50.00 | 1.00 | 0.128 | 5 |
| gpt-5.6-terra | 91.9 | 2.00 | 12.00 | 0.20 | 0.028 | 24 |
| claude-sonnet-5 | 87.0 | 2.00 | 10.00 | 0.20 | 0.026 | 26 |
| **gpt-5.6-luna** | **86.0** | **0.20** | **1.20** | **0.02** | **0.0028** | **241** |
| grok-4.5 | 84.8 | 2.00 | 6.00 | 0.50 | 0.026 | 26 |
| gemini-3.6-flash | 82.8 | 1.50 | 7.50 | 0.15 | 0.019 | 35 |
| grok-code-fast-1 | 55.0 | 0.20 | 1.50 | 0.02 | 0.0031 | 218 |
| gpt-5.1-codex-mini | 41.3 | 0.25 | 2.00 | 0.025 | 0.0040 | 169 |

`gpt-5.6-luna` — 86.0 agentic at $0.20 per million input. That is **25× cheaper than gpt-5.6-sol** for a
score of 86.0 against 94.7, and **4.6 points above our free GLM-5.2** (81.4). Per call: 0.28 cents.

At 15k per call Luna gives 1,333 a day — **119% of our volume**. The same ten-dollar plan covers all the
work with a model smarter than our current primary. The order does not change — context first, then money
— but every trimmed token now has a price attached.

Recalculate with: `model-budget --budget 20 --calls 50 --min-agentic 80` (across LiteLLM's whole price
list) and `plan-coverage` / `plan-coverage --input 15000`. Both take the request size from the meter.

## 2026-08-13 — looking for a free model for `code`, with volume

The arithmetic first, because it eliminates most offers. One agent step is 22–30 thousand **input**
tokens. So "a million tokens a day" means about thirty steps, not a thousand. We need limits **in
requests**, not in tokens.

| Service | Free limit | Verdict |
|---|---|---|
| **NIM `gpt-oss-120b`** | 40 req/min, no daily cap (~57,600/day) | **fits.** Measured 2026-08-13: 2.6 s at 30k, correct answer, correct tool call |
| Google Gemma 4 | 14,400 req/day | tool calls work (3/3 through the native API), but the quota limits **size**: 2,000 words in 1.4 s, 8,000 → 429. Small calls, not an agent step |
| Google Gemini Flash | ~20 req/day | can call tools, has no volume |
| Groq | 1,000/day | **HTTP 413 at 30k** — the free tier's request-size limit, measured twice |
| OpenRouter free | 1,000/day across all models | works; kept as the second free pool |
| GitHub Models | — | service closed 2026-07-30 |
| Chutes.ai | no free tier any more ($3/mo = 300 req/day) | no |
| Nebius Token Factory | $1 trial only | no |
| Zhipu / Z.ai GLM-4.7-Flash | free, 200k context, function calling | registration needs a Chinese phone number; 1 concurrent request |
| Cerebras | 1M tokens/day, 30k TPM | ~33 steps a day, but very fast — useful as a quick fallback, not a primary |
| Cloudflare Workers AI | 10,000 "neurons"/day | too little for our size |

The volume was already there, at NIM. What was missing was not a service but a measurement:
`gpt-oss-120b` had never been checked at our size and on tool calling, because the public index gives it
no agentic score. Our own measurement is the stronger argument: our task, our context length, our schema.

**Mistral (added 2026-08-14).** Its 402 is not a vanished credit but a spent monthly free allowance: 1
req/s, 500k tokens/min, **1 billion tokens a month**. So it is not disabled but paused until 1 September
(the `paused` section of the policy) and returns by itself after one probe request.

Gemma is the sharpest lesson: 14,400 requests a day looked like the answer to the volume problem, and on
that route the model simply cannot call tools. Volume without the ability to act is worth nothing at an
agent tier.

## The paid-services decision — end of August 2026

The question is not "which service is better" but "what exactly are we paying for, if free already
carries the daily volume".

### What the measurements showed

Peak agent work is about **1,000 steps a day** (measured 17.08). The free pool covers that with room:

| Source | Volume per day | Tools | Speed |
|---|---|---|---|
| `gemini-3.5-flash-lite` | 1000 | yes (3/3) | 0.5–0.6 s |
| `gemini-3.1-flash-lite` | 1000 | yes | 2.1 s (sometimes 10) |
| OpenRouter free | 1000 **shared across all** `:free` | yes (gemma-4-26b) | 2.5 s |
| NIM | 40/min, no daily cap | yes (`gpt-oss-120b`) | 2.6 s, sometimes 30 s |
| `gemma` via Google | 14,400 | **no** (Gemma has no function calling on Google's API) | — |
| `gemini-3.6-flash` | 20 | yes | 3.4 s |

So every tier stands on free, and paid engages only when daily quotas are spent or a provider is down.

### What we have that is paid

**OpenCode Go — $10/month.** A shared purse across all subscription models: $12 per 5 hours, $30 per
week, $60 per month. Measured: `gpt-5.6-luna` — 1.5–2.9 s, correct tool calls, agentic 86 (the highest
available), about 341 requests a day by their table. First week: 15% of the weekly window. Its weak spot
was measured too — on the evening of 17.08 the service returned 503 for several models in a row.

**OpenRouter — pay per token, $8.18 left** of the $10 put in. That $10 was needed anyway to raise the free
limit from 50 to 1,000 requests a day, so the money is already working. Over 250 models under $1/M input
with context ≥25k; our step is ~25k tokens, so on `gpt-oss-120b` ($0.03/M) a step costs **$0.00075** and
the remainder covers roughly **10,000 steps**.

### How it is configured

* both paid services are **backup only** on `code`, `reasoning`, `review`: the primary is always free;
* a price ceiling of `max_input_price: $1/M` — the planner may not pick a frontier model and burn the
  credit over a few dozen steps;
* `quota_gate` holds the subscription out of the candidate lists from the moment a window is used up until its reset
  (`quota-watch` keeps the windows in `quota-state.json`);
* `rig-health` reports the remaining credit daily.

### OpenCode Go — verdict on 2026-08-19

**Keep it.** $10/month, $18–35 of inference used in the current cycle (37% of the monthly window).
`gpt-5.6-luna` is the only model here with agentic 100% and 1.5 s latency — it is what kept work going
when Gemini hit its per-minute limit.

Capacity is no longer typed in by hand: `quota-watch` stores the window percentages every few minutes
in `/etc/litellm/quota-state.json`, and the planner divides the remainder by the cost of a step. The
window limits live in `providers.yaml` → `opencode_purse`.

## Updated 2026-08-24: a decision, not a survey

Checked against live vendor pages and our own logs. Our 30-day profile: **~12,000 calls, ~640M in, ~6M
out**; ~400 calls/day; ~60k tokens per call at the plan tier.

**What we have:** OpenCode **Zen Go, $10/month** — a shared purse of $12 / 5 h, $30 / week, $60 / month of
API cost. Leverage ~6×. Automatic: above 85% of any window the paid providers leave the policy, below 40%
they return.

**What not to buy — and why exactly, rather than "expensive".** Credit-based coding plans count tokens
with multipliers, and our token volume is enormous while the call count is small:

| Plan | What it gives | Our month in their units | Verdict |
|---|---|---|---|
| Z.ai GLM Lite $18 | 10,000 credits/week | **456,000 credits** by `(in×6.9 + cache×1.7 + out×24)/10000` | ~10% of the need |
| Z.ai GLM Max $168 | 140,000/week | same | borderline, at the price of two DeepSeek months |
| Atlas Starter/Lite $10/$20 | 120M credits/month (dual caps) | 640M in | ~⅕ of the need |
| MiniMax Starter $10 | 100 prompts / 5 h | 85 prompts / 5 h **fits**, the token caps do not | no |
| Kimi Andante ¥49 | ~10M in+out / 5 h, **cache not counted** | ~4–5M / 5 h | the only cheap one that theoretically fits |
| Featherless $25 "unlimited" | thousands of models | — | **terms forbid** API traffic and background automation |

**What to buy as a reserve: DeepSeek directly.** Peak is 01:00–04:00 and 06:00–10:00 UTC (Mon–Fri) — we
are always outside it. Cache hit **$0.007/M** against $0.22 miss, output $0.66/M (v4-flash, off-peak):

| cache hits | our month |
|---|---|
| 0% | $145 |
| 50% | $73 |
| 80% | **$32** |
| 90% | **$18** |

For scale: the same volume at OpenRouter list prices is **$165–300/month**, and `nemotron-3-ultra` alone
($0.60/M) comes to $160.

**Why caching genuinely works here** (verified, not assumed): the SDK's prompt sections carry a
`CacheTier`, the time in the dynamic block is frozen at conversation creation, and our LiteLLM hook
rewrites messages deterministically. The prefix is byte-stable.

**The next lever is not a vendor but prompt size:** 60k tokens per call at the plan tier.

## The money decision (2026-08-24): OpenCode Go plus free tiers

DeepSeek as a paid reserve was rejected: at our volume it costs more than the $10 plan, and per-token
billing grows with volume while a plan does not. So the shape is: **$10/month OpenCode Go plus the free
tiers**, and no second paid provider.

**The plan's purse is eaten by review.** Measured over a week through the subscription: `review` — 304
calls and **39.4M** input tokens, i.e. ~130k per call. A reviewer's brief is a few thousand; the rest is
its own history, which grows with every file it opens and is resent on every step. Reviewers were running
with the server limit of **500 steps**, so the ones that did not stop ate the pool.

A reviewer is now created with its own limit: `REVIEW_ITERATIONS = 80`. Those that reached a verdict spent
34–78 steps; 80 leaves room and cuts off the runaway. Tasks stay on the server's 500 — they need to work.

**What this means in practice:** for ten days at the end of a cycle the rig runs on free models. Review
then goes to `nemotron-3-nano-omni` (which already does most reviews — 459 calls a week against 304 paid),
code to `ling-3.0-flash`, `ox-alpha` and the free `nemotron-3-ultra`, planning to `nemotron-3-ultra`.

**What we do not do, and why:** no second paid key (volume makes per-token billing dearer than a plan); no
upgrade to a costlier plan until the current one is spent to its ceiling at least once; no response cache
in the proxy (agent conversations have no identical requests).

## Price sources (verified 2026-08-24)

None of the numbers here are invented — each has a page. When they stop adding up, start here rather than
with a search.

| What | Where | What we take from it |
|---|---|---|
| **OpenCode Go** (our plan) | https://opencode.ai/docs/en/go | per-million prices for each model of the plan; which model is free. The table lives in `model-catalog` as `GO_PRICES`, next to `GO_PRICES_SOURCE` and the date it was checked |
| **OpenCode Zen** (the gateway without a plan) | https://opencode.ai/docs/zen/ | per-token prices and the gateway's free models. A **different lane**: `Nemotron 3 Ultra Free`, `Nemotron 3.5 Lightning Free`, `MiMo V2.5 Free`, `DeepSeek V4 Flash Free` exist here and are **absent** from the Go list |
| **OpenCode: purse remaining** | `GET https://opencode.ai/zen/go/v1/usage` | percentages of the three windows and their reset times. Read by `quota-watch` |
| **OpenRouter** | `GET https://openrouter.ai/api/v1/models` | per-token prices for every model, and the `:free` variants |
| **OpenRouter: our key** | `GET https://openrouter.ai/api/v1/key` | total spent, and whether we are still on the free tier |
| **DeepSeek** | https://api-docs.deepseek.com/quick_start/pricing | prices with cache hit, and the peak/off-peak schedule |
| **Z.ai GLM Coding Plan** | https://docs.z.ai/devpack/overview | the credit formula and the weekly caps per tier |
| **Coding-plan comparison** | https://codingplan.org/en | prices and limits for Claude Code, GLM, MiniMax, Kimi, Qwen — for a quick survey, not as a primary source |
| **Our own numbers** | `llm-stats <hours>` | calls, tokens and spend per alias. The only source for our **volume**; a vendor's price says nothing without it |

The rule worth keeping: **an unknown price is not zero.** A model missing from the table gets the median
of the known ones and a `purse_unknown` flag; otherwise it looks free and takes the purse for itself. That
is exactly how eleven models looked free here for two weeks.
