# free-llm — the short version

One page on what this is and what it is for. Sources: `README.md`, `SETUP-NEW-RIG.md`, `log.md`,
`docs/models/providers.md` and `docs/models/models.md`.

## The goal

To have a working developer agent that **costs nothing in tokens**, without being hostage to a single
provider.

Not "try the ChatGPT API", but a rig: the agent takes a task, writes code, runs tests against a real
application and shows the result — all on free tiers, with paid models as an exception under a hard
ceiling.

## What it is made of

| part | role |
|---|---|
| **LiteLLM** | one key and aliases (`review`, `reasoning`, `bulk`) instead of a dozen different APIs; fallback chains |
| **OpenHands Canvas** | the agent itself: reads code, edits it, runs commands in a sandbox |
| **The Telegram bridge** | one group topic = one agent conversation; the work's progress in a single card, questions as buttons |
| **serverkit-mcp** | access to the application host through an **allow list** (`sk-run`) rather than a shell |
| **The MEGA mirror** | a daily copy of every compose file, script and skill — the rig is restored from it |

## The main idea behind splitting the models

> **Quality where the decisions are. Volume where the typing is.**

| tier | for | why exactly this way |
|---|---|---|
| `review` | reviewing finished work | the costliest mistake is a missed defect; the best model belongs here |
| `reasoning` | planning, finding a cause | few calls, high cost of being wrong |
| `bulk` | writing code and tests | many calls; 14,400 requests/day matter more than a couple of index points |
| `agent` (local) | the floor | it can never fail on a limit: when everything is busy it works more quietly, but it works |

Every alias has a fallback chain ending in the local model. So the rig **has no "down" state** — it has a
"dumber right now" state.

## Five rules that cost real breakages

1. **Do not trust the spec — measure.** Several models claim tool calling and then return JSON as text or
   hang. The check is a real `tools` request and structured `tool_calls` in the answer.
2. **The daily budget weighs as much as quality.** An index of 38 with 1,000 requests/day beats an index
   of 50 with 50.
3. **Cap the timeouts on free tiers.** Free Gemini returns a 503 under load after ~37 s. Without
   `timeout:` the agent stalls at every step — hence 18 s and a fast failure.
4. **Put the faster model on the path with many calls.** Planning makes many calls, review makes few. An
   18 s penalty on every planning call costs more than a slightly weaker model.
5. **A local Ollama needs `num_ctx` set explicitly**, otherwise it silently truncates the context.

## What is visible day to day

`llm-stats` reads LiteLLM's spend log straight from Postgres: calls, failures, average and maximum
latency, tokens, an estimate of the cost, and volume against the daily limits.

A healthy picture: prompts of ~12k tokens, `reasoning` 3–9 s, `bulk` ~1.4 s, failures near zero.

## Why this is not a toy

This same rig runs the task queues of two of our products: analysis, edits, test runs, review. A task
arrives as a file with an acceptance criterion that **can be measured**, and it is closed only by a green
run — not by the word "done".

A side effect, and the main result: everything that broke is written down with its cause. `log.md` is
6,600 lines of dated findings and dead ends not worth trying twice.

## What it takes to raise the same thing

The minimum: one machine with Docker, 4 vCPU / 8 GB / 40 GB. A second one if the code has to be **run**
(tests, migrations, dev servers); in that case the key to it must carry a forced command, otherwise the
agent has root.

Step by step — `SETUP-NEW-RIG.md`: steps 1–3 are done by a person (register the bot, a group with topics,
the providers), step 4 is a script.

## Limits worth knowing up front

* free limits **change without warning** — hence the fallback chains and the local floor;
* some providers promise a free tier and then ask for a card (checked, and written down in
  `docs/models/providers.md`);
* paid models are available but under a shared hard ceiling — so that "just grab the better one quickly"
  does not become a habit.
