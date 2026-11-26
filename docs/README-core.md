# free-llm

A gateway that keeps coding agents running on free models, and the tools that decide which free model is
worth running them on.

It is not a model list. Providers give away capacity and take it back, a model that answered yesterday
returns 404 today, and one of them will answer `HTTP 200` with tokens that are not text. So the routing here
is **measured**: each lane is asked the question an agent asks, judged the way an agent needs, and repaired
without anybody watching.

Point Claude Code, opencode, Codex, Cline or Continue at it and they work. Nothing else is required — no
canvas, no bridge, no orchestration.

```
    your agent ──► free-llm ──► the free model that answered a full-size request with a real tool call
                      │
                      └── watchdogs: measure, deny, re-plan, wait for a reset, resume
```

## Why this exists

The numbers below are from one night on one rig; they are the reason every piece of this is here.

* **one allowance behind everything.** NIM serves 81 of our 248 catalogue models on a single quota. When it
  is spent, three lanes with three different names stop at once. That is what fallbacks and capacity
  accounting are for.
* **a model that "works" can be useless.** `gemma-4-26b:free` passed every small probe and died on a 25k
  request: 489 calls, 21.5M tokens, nothing to show. `nemotron-3-nano-omni` answered 200 with
  `<unk><unk>…` for six hours while every counter read success.
* **a model that answers can still not do the work.** `codestral-2508` returns a real tool call in 1.4 s and
  abandons a task in four minutes. Three rooms proved it in one evening. A probe cannot see that, so the
  policy carries it as knowledge: `agent_unfit`.
* **a rate limit is not a refusal.** The sweep that denies refusing models once denied the only working head
  on 90 rate-limited failures during an outage. The two need opposite actions — one leaves the pool, the
  other is waited for.

## What is in here

| | |
|---|---|
| **the gateway** | LiteLLM, answering both the OpenAI and the Anthropic protocol on one port |
| **the policy** | `providers.yaml`: tiers, quality floors, per-provider capacity, denies with reasons, `agent_unfit` |
| **the catalogue** | every model we can reach, with what it claims and what we measured |
| **`model-plan`** | builds the chains: primary plus fallbacks, never the same provider twice in a row, and the same model through a different provider first |
| **`model-guard`** | asks each lane a full-size question with tools every pass; denies what answers rubbish, lowers a floor once per window, waits for a reset and resumes by itself |
| **`model-refusals`** | denies routes that refuse our request size, lifts the deny when a padded probe answers |
| **`model-daily-cap`**, **`quota-watch`** | allowances, free bands and paid purses, each with its own clock |
| **`provider-discover`** | asks a provider what it serves and writes the basket, so adding one is a URL and a key |
| **`provider-audit`** | checks every provider entry against reality: does the endpoint exist, is the key variable the one the planner reads, is a paid provider registered as paid |

## Getting in

Three ways, in order of how much you want to run yourself:

1. **A clean host** — `bash install.sh`. Debian or Ubuntu, one provider key, about five minutes.
   See [SETUP-CORE.md](SETUP-CORE.md).
2. **Docker** — `quickstart/`, the same thing in a container.
3. **Somebody else's gateway** — two environment variables. See [SETUP-PC.md](SETUP-PC.md).

Then, from any agent:

```bash
export ANTHROPIC_BASE_URL=http://<host>:4000
export ANTHROPIC_AUTH_TOKEN=<your key>
export ANTHROPIC_MODEL=lane          # follows the guard: always the lane measured to work
claude
```

`lane` is not a model. It is a name the guard re-points at whatever it last measured as working, and never at
a model that abandons tasks. That is the whole idea in one variable.

## What it will not do

* **It will not make a free model good.** It finds the best of what is free right now and tells you plainly
  when that is nothing: the lanes go on limit, with the reset time, instead of pretending.
* **It will not spend money by accident.** A paid provider is registered as paid and arrives switched off. A
  workstation key gets the free lanes only and `403` on the rest.
* **It does not notify.** The core measures and writes; who gets told is your business — see
  [docs/contract.md](docs/contract.md).

## The contract

Anything built on this reads two files and two endpoints, and those are versioned:
[docs/contract.md](docs/contract.md). `usage.json` says what was spent against which ceilings; `guard.json`
says what each lane is doing and whether to hold. Both carry `version`, and a consumer that reads a version
it does not know is expected to stop rather than guess.

## Licence

MIT. See [LICENSE](LICENSE).
