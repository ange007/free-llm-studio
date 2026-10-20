---
name: model-tiering
description: >
  Which model tier for which step, the exact profile names for switch_llm, and what each one costs in
  quota and latency — plus the ones that cannot hold a request and must never be used.
triggers: ['switch_model', 'switch_llm', 'model tier', 'рівень моделі', 'перемкни модель', 'перемкнути модель', 'tier']
---

# Which tier is which, and how a switch happens

A watcher outside the conversation moves it between tiers as the work changes, and escalates when tool calls
start being rejected — that part is not yours to manage. What is yours is a deliberate move: call
`conversation_switch_model(tier, reason)` when the task plainly belongs on another tier, and keep working.
Never ask the user to switch and wait.

**Only these names are valid.** A `switch_llm` call with any other name fails, and the tier you thought
you moved to is the tier you never left.

| Tier | Who answered (2026-09-06, `model-watch --always`) | s | Price |
|---|---|---|---|
| `plan` | MiniMax M3 — OpenRouter | 2.4 | free |
| `code` | MiniMax M3 — OpenRouter | 1.4 | free |
| `review` | MiniMax M3 — OpenRouter | 21.4 | free |
| `reasoning` | MiniMax M3 — NIM (a fallback answered) | 41.3 | free |
| `fast` | MiniMax M3 — OpenRouter | 1.1 | free |
| `bulk` | Nemotron 3 Ultra 550B — NIM | 4.1 | free |
| `critic` | Gemini 3.5 Flash Lite — Google | 1.2 | free (20 req/day) |

The tiers are assembled by `model-plan` from measurements, not by hand: each has a chain of fallbacks, and if the
primary hits a limit the request walks on by itself. What is no longer in the table, and why:

- **Nemotron 3 Ultra** — 40 s and 66 s per answer through NIM. Moved to the tail of the chains; it still holds
  `bulk`, where throughput matters and latency does not.
- **GLM-5.2 through NIM** — 25-130 s. Banned by rule; **the same GLM through the subscription is 5.7 s per
  task**, and its agentic score of 80.8 is the highest we can reach. The model is not at fault, the route is.
- **MiniMax M3 on NIM** — the same story: on OpenRouter it answers in 1-2 s, on NIM the same model took 41 s in
  the run above. NIM is denied for it in `providers.yaml`; the live config still carries the old route until the
  next `model-plan --apply --write`.
- **Kimi K2.6 on NIM** — 404, the route genuinely does not exist.

## The free bench, and why it is deep

Free daily caps are **per model variant** (OpenRouter counts `:free` per variant; Google's AI Studio
shows a separate counter per model), so each of these is its own allowance of roughly a thousand requests
a day. Every chain walks them fastest-first before touching anything paid:

| Alias | Model | Latency |
|---|---|---|
| `omni` | nemotron-3-nano-omni-30b:free | 0.5 s |
| `flash-lite` | Gemini 3.5 Flash Lite (Google) | 0.6 s — 250K TPM, 500 req/day |
| `nano` | nemotron-3-nano-30b:free | 0.6 s |
| `gemma-or` | gemma-4-26b:free via OpenRouter | 0.4 s |
| `smart-reserve-or` | nemotron-3-ultra-550b:free | 3 s — same model as `reasoning` |
| `north-code` | north-mini-code:free (Cohere) | 3.5 s — code-specialised |
| `laguna` | laguna-xs-2.1:free (poolside) | 1.5 s |
| `openrouter` | gpt-oss-20b:free | 10 s |
| `super-or` | nemotron-3-super-120b:free | 16 s |

```
code      -> omni -> nano -> laguna -> north-code -> devstral -> flash-lite -> gemma-or -> code-local
fast      -> flash-lite -> omni -> nano -> fast-local
reasoning -> smart-reserve-or -> omni -> nano -> flash-lite -> super-or -> openrouter -> gemma-or -> agent
plan      -> smart-reserve-or -> super-or -> north-code -> plan-paid
review    -> smart-reserve-or -> super-or -> deep-review -> plan-paid
```

## The tail of every chain: free but slow

Nothing free is thrown away, only ranked. When the fast rungs are rate-limited the router walks into
these — all free, all cloud, all far stronger than the local 7B that waits at the very bottom:

| Alias | Model | Measured |
|---|---|---|
| `openrouter` | gpt-oss-20b:free (OpenRouter) | 10 s |
| `inkling` | inkling (NIM) | 5–11 s |
| `minimax` | minimax-m3 (NIM) | 9–40 s |
| `super-or` | nemotron-3-super-120b:free | 16 s |
| `gptoss120` | gpt-oss-120b (NIM) | 8–67 s |
| `nemo-mistral` | mistral-nemotron (NIM) | 38–175 s |
| `llama70` | llama-3.1-70b (NIM) | 0.4–57 s |
| `deep-review` | deepseek-v4-pro (NIM) | 100 s — flagship quality, worth the wait when nothing faster answers |
| `glm` | glm-5.2 (NIM) | 150 s |

Latency on the NIM free tier swings by two orders of magnitude between runs, so treat this order as
approximate. The rule that matters: **every free option before a paid one, every cloud option before a
local one.** A 100-second flagship still beats a 78-second 7B.

## Only two things are genuinely unusable

Both fail because a full step (~22 000 tokens) does not fit inside their per-minute allowance:

| Model | Limit | Still good for |
|---|---|---|
| Gemma 4 31B / 26B (Google direct) | 16K TPM — measured: 8 008 tokens accepted, 16 508 refused with 429 | short prompts; two separate buckets of 14 400 requests/day |
| Groq llama-3.3-70b (`cloud-fast`) | 12K TPM, 100K tokens/day | short prompts; Groq also serves `transcribe` |

Short work — a summary, a title, a commit message, a one-line transformation — belongs on those rather
than on a tier you are saving for real steps.

## The loop

1. **Plan** on `plan`: read the code, find the real cause, name the files and the exact change in each.
2. `switch_llm` → `code` and write it, tests included. Escalate to `devstral` only when the free coder is
   visibly out of its depth — that one spends the Mistral balance.
3. `switch_llm` → `review` and read your own diff and tests as if someone else wrote them: logic errors,
   edge cases, does it match the plan, would the tests fail if the code were wrong.
4. Fix what review found — small things on `review`, larger ones back on `code` — then review again.

Long mechanical stretches belong on `reasoning`: free, and its chain has eight rungs before anything paid.

**The critic already reviews at the end** with the `review` model and iterative refinement, so a final
pass happens whether you ask for it or not. That is a safety net, not a substitute for step 3: the critic
judges the answer, step 3 is you reading the diff.

## The paid rungs are capped per day

Every key an agent runs on carries `max_budget` $0.50 with a one-day window. Free models cost nothing, so
the cap only ever bites on `review`, `plan-paid`, `devstral` and `fast` — and when it does, those calls
start failing and the router walks down to the free rungs by itself. At our request size (~25k in, ~2k
out) $0.50 buys roughly 40 review passes, 135 planning steps on `plan-paid`, 35 on `devstral`, or 7 on
Sonnet 5. Mistral's own $10/month credit is the other wall: keep its share under ~$0.30 a day.

Spending a paid rung on something a free one could have done is worth a sentence in your report.

## Reading the failures

- A 429 is not a wall: the router falls down the chain by itself, so a call never hard-fails — it gets a
  different provider. If quality drops mid-task, suspect that and say so.
- A trivial reply taking 15+ seconds means the chain reached its slow end or a local model. Report it.
- Reasoning models spend the output budget on thinking: with a small `max_tokens` they return **empty
  content**. Four of the models above looked broken for exactly this reason. Raise the budget before
  blaming the model.
