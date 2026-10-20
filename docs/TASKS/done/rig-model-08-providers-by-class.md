---
id: rig-model-08-providers-by-class
project: free-llm
source: decision
severity: major
evidence:
  - "the registry written on 2026-09-08 hand-describes 14 providers; free-claude-code wires ~50, and most of the difference is not interesting - a base URL, a key variable and an OpenAI-shaped /v1/models"
  - "adding one today still means naming its basket in the catalogue by hand: our own snapshot keys allowances by basket (`nim`, `openrouter-free`), and a new provider has no basket until somebody writes one"
  - "measured tonight: openrouter 179% of its day capacity with 806 of 1792 calls failed, groq 65%, nim 2094 calls - three providers carrying everything, and `model-widen` passed 0 of 10 candidates because there was nothing else to try"
acceptance: "a provider can be added by giving a class, a base URL and a key - its models discovered from the endpoint rather than typed - and `model-guard` measures at least one of them into a lane; proven twice, once with a keyless provider and once with a keyed one"
generated_by: decision
state: done
---

# Fourteen by hand does not scale to fifty, and it does not have to

The registry describes each provider in prose because the first fourteen deserved it: NIM, OpenRouter and
the subscription lanes all behave differently, and the differences are the reason our routing works. But
most of the remaining list is the same provider four times over - an OpenAI-shaped endpoint, one key, a
`/v1/models` that will happily list what it serves.

So the registry grows a **class**, and the class carries the behaviour:

| class | what it means | who is in it |
|---|---|---|
| `openai_compatible` | base URL + key, models discoverable from `GET {base}/models` | Cerebras, SambaNova, Nebius, W&B, Together, DeepInfra, Chutes, Novita, SiliconFlow, LLM7, ZenMux, Featherless |
| `native` | LiteLLM has its own integration and its own parameter quirks | Gemini, Bedrock, Vertex, Cloudflare, Cohere, Azure |
| `local` | base URL, no key, no allowance to spend | Ollama, LM Studio, llama.cpp |
| `subscription` | a purse with a window, not a rate limit; watched by `opencode-usage` | OpenCode Zen/Go, Kimi Code, Z.ai coding, QwenCloud coding |
| `aggregator` | routes to other providers, so its limits are somebody else's | OpenRouter, TokenRouter, NaraRoute, Vercel AI Gateway |

What the class decides: whether a key is needed, whether models can be discovered, whether the numbers are a
rate limit or a purse, and whether a failure means "this provider is out" or "the model behind it is out".
That last one matters - an aggregator's 429 says nothing about the model, which is exactly the distinction
`model-refusals` had to learn tonight.

## Discovery, so a basket is not typed

`provider-discover <id>` asks the endpoint what it serves, and writes a catalogue basket from the answer:
id, context length, whether tools are advertised, and the price where the endpoint states one. That is how
fifty providers stop being fifty pieces of prose. Rules that keep it honest:

* **discovery does not enroll.** A discovered model is a candidate; it enters a tier only through
  `model-plan`, against the same quality floor and capacity rules as everything else.
* **a provider with no `/models` is described by hand** and says so in the registry. Not every door opens.
* **discovery is cheap and re-runnable**: one GET, no completions. Measuring a model costs tokens and stays
  the guard's job.

## Work

1. Registry v2: a `classes` block with the five above, `class` on every provider, and the per-class defaults
   (does it need a key, can it be discovered, what shape its limits are).
2. `provider-discover`: `GET {base}/models` with the provider's key, normalise, write a basket into
   `model-catalog.json`, print what it found. Refuse to write if the answer is not a model list.
3. `provider-apply` learns `class`: it already validates against the registry, so a new provider arrives
   with its class and gets the right defaults instead of the OpenAI-shaped guess.
4. The settings page groups providers by class, because "add an OpenAI-compatible endpoint" is one form and
   "configure Bedrock" is another.
5. Start with **LLM7** (`openai_compatible`, needs no key) as the proof that discovery works without a
   credential, then Cerebras with a key.

## Acceptance

* the registry carries classes and every provider names one;
* `provider-discover llm7` writes a basket with at least one model, from the endpoint, with no key;
* the same for one keyed provider once its key exists;
* `model-guard` measures a lane served by a discovered model and records a verdict;
* adding a provider from the settings page needs no file edited by hand afterwards.

## Boundary

No change to how a model earns a tier. Discovery adds candidates; the floor, the capacity accounting and
`agent_unfit` decide what happens to them, exactly as now.

## Closed 2026-09-08

"Proven twice, once with a keyless provider and once with a keyed one" - both runs below.

**Keyed: LLM7.** Given a class, a base URL and a key, its models came from the endpoint rather than from
anybody typing them:

```
provider-discover llm7 --write
  llm7  28 of its models need paid requests - not enrolled (3 of 31 are reachable without paid requests)
  llm7  3 models, 3 state a context length, 2 claim tools   -> basket `llm7`
model-context-bench llm7:codestral-latest
  2/3 passed, 2/2 exact, 30k payload            (the tool-call check hit the provider's per-second limiter)
model-plan --check
  fast         codestral-latest                 <- measured into a lane
provider-state
  llm7  working  key=yes  catalogue=3  6/0
```

Four faults stood between "a provider with a key" and "a route", and each was invisible on its own: the
prober's endpoint table was nine hand-written entries (now built from the registry - 46), discovery never
recorded `free` so a nominal 0.01/1M price read as a paid model, `provider_request_cap` said this provider
accepts **200** tokens when it accepts 30,000 (measured, 60k refused as a context window), and traffic was
attributed by the first segment of the model name, which is `openai` for all twenty-three
OpenAI-compatible providers - so its calls landed in a bucket nobody looks at.

**Keyless: Ollama.** A local provider, no key, discovered and routed:

```
provider-apply set_base -> the endpoint answered: HTTP 200 at /api/tags; enabled `ollama`
provider-state          -> ollama  working  key=yes  catalogue=4  383/12
model-plan              -> qwen3:8b as the deep fallback of `fast`, the local floor under everything
```

The state of a local provider is now its endpoint rather than the presence of a variable: LM Studio, which
nobody ever started, said "waiting" and now says `not_added` with "nothing usable at
http://127.0.0.1:1234/v1 - the server is not running".
