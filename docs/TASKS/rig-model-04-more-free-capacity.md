---
id: rig-model-04-more-free-capacity
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "2026-09-08: `code` and `review` answered HTTP 429 while `reasoning` carried three rooms - one NIM allowance serves 81 of our 201 catalogue models, and the rooms, the probes and any workstation client all draw on it"
  - "our baskets: nim 81, mistral 46, google 40, opencode-go 35, openrouter-free 21, groq 14, ollama 4; keys: NVIDIA_NIM, MISTRAL, GEMINI, OPENCODE, OPENROUTER, GROQ"
  - "free-claude-code (github.com/Alishahryar1/free-claude-code) wires ~50 providers; a dozen of them are free-tier with tool calling and we have none of them"
  - "the guard's own probes had to be cut from 25k every 20 min to 8k every 45 min because they were competing with the rooms for that same allowance"
acceptance: "at least two new free providers in the catalogue with a model that passes `model-guard` at 8k with a real tool call, and `code`/`review` no longer answer 429 while a room runs - measured twice on different days"
generated_by: measurement
priority: P1
estimate_h: 3
triage: "Cerebras is in model-catalog.json but its key answers 402 and registry:317 says installed:false (still free:true, trial fix not applied); SambaNova is paid (a4c9ac45 (archive: «revert: SambaNova is pay-as-you-go, not free - the…»)); no two-basket guard pass, no 429 proof, no keys in SETUP-PC/README (2026-10-18)"
---

# One allowance behind everything, and it is spent daily

The routing is sound and the watchdogs work; what is missing is **capacity**. NIM alone covers 81 of the
catalogue's models, so `code`, `review` and `reasoning` are usually three names for the same quota - and when
a room works, the quota empties, the probes get 429, and the guard has to be made cheaper to stop it making
things worse. That is not a routing problem to solve again; it is a supply problem.

`free-claude-code` is worth reading precisely here. Its routing is weaker than ours (a model list and a
fallback chain, no measurement, no quality floor, no capacity accounting), its admin UI duplicates our
dashboard, and its Telegram bridge does far less than ours. But its **provider table** is a list of doors we
have not opened, with the exact env variable each one wants.

## What is worth taking, in order

Ranked by what each adds to the one thing we lack - free tokens per day with working tool calls.

1. **Cerebras** (`CEREBRAS_API_KEY`). Free tier, and the fastest inference of anything on the list; serves
   Qwen3-coder and gpt-oss-120b class models with tools. A lane at 2-3 s per step instead of 6-20 s changes
   what a room can finish in an evening.
2. **SambaNova** (`SAMBANOVA_API_KEY`). Free tier, fast, tool calling; a second independent quota of the same
   shape as Cerebras, which is the point - independence, not size.
3. **Cloudflare Workers AI** (`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`). A free daily allowance that
   resets on its own clock, so it does not fail at the same moment as everything else.
4. **Nebius Token Factory** (`NEBIUS_API_KEY`) and **W&B Inference** (`WANDB_API_KEY`). Credit grants rather
   than a standing free tier: worth having as a reserve the planner may use when the free band is spent, with
   `paid_fallback_only` semantics so they are never the first choice.
5. **Together AI** (`TOGETHER_API_KEY`), **DeepInfra** (`DEEPINFRA_API_KEY`), **Chutes** (`CHUTES_API_KEY`),
   **Novita** (`NOVITA_API_KEY`), **SiliconFlow** (`SILICONFLOW_API_KEY`). Small or trial-shaped; take one,
   measure it, and only then take another - each one is a basket to keep in the catalogue and a set of limits
   to describe in the policy.
6. **LLM7.io** (`LLM7_API_KEY`, works without one). No key needed at all, so it costs nothing to try, and
   nothing is expected of it beyond `bulk`.

Deliberately **not** taken:

* **Kimi Code, Z.ai coding plan, QwenCloud Coding Plan, GitHub Copilot, OpenAI via subscription.** These are
  paid subscriptions or personal-use-only plans. The opencode purse already covers the paid case with its own
  watchdog, and QwenCloud's Coding Plan explicitly restricts to interactive personal use, which a room is not.
* **Their proxy, admin UI, model tiering (`MODEL_OPUS`/`MODEL_SONNET`/`MODEL_HAIKU`), messaging and voice.**
  We answer the Anthropic protocol on the gateway already (`/v1/messages`, measured 2026-09-08), the alias
  table covers the tier names, and the dashboard and bridge are further along than theirs.
* **Their reasoning-effort selector.** `strip_thinking.py` already normalises this per model, and per-model is
  the right granularity - a global "Medium" would be wrong for half the catalogue.

## Work

1. One provider at a time, starting with Cerebras: key in `/etc/litellm/.env`, basket in the catalogue
   (`model-catalog`), limits in `providers.yaml` (`provider_rpm`, `provider_tpm`, `provider_request_cap`), and
   `PREFIX`/`KEY_ENV`/`API_BASE` in `model-plan` if LiteLLM's prefix is not already known to it.
2. `model-plan --check` first: read which tiers it would change and why, before writing anything.
3. Then `model-guard --force` and record the table: verdict, seconds, served model, per lane.
4. Only after a provider is measured does the next one start. Two providers added blind cannot be told apart
   when something breaks.

## Acceptance

* two new baskets in `model-catalog.json`, each with at least one model that passes the guard at 8k with a
  real tool call;
* `code` and `review` measured `ok` **while a room is running** - that is the failure this task exists for -
  on two different days;
* `providers.yaml` carries each new provider's limits with the source of the numbers in a comment;
* `SETUP-PC.md` and `README.md` list the new keys among the optional ones.

## Boundary

No change to how lanes are chosen. This task adds supply; the measurement, the floors and `agent_unfit` stay
exactly as they are, and a new provider earns its place in a tier the same way as the old ones.

## 2026-09-08: where the capacity actually went

Two of this file's assumptions were wrong, and both were about our own tooling rather than about providers.

**LLM7 was not a small provider - it was an invisible one.** It is enabled, marked free and has a documented
million tokens a day, and it appeared in **no chain at all**. Five faults, each invisible on its own:

1. `model-probe`'s endpoint table was nine hand-written entries and LLM7 was not among them, so
   `model-context-bench llm7:codestral-latest` answered `unknown service` - and an unranked model earns a
   place only through our own measurement at agent size. No endpoint, no measurement, no route. The table is
   built from the registry now: **46 endpoints**.
2. `provider-discover` never wrote `free` on the rows it enrolled, and LLM7 prints 0.01 per 1M tokens next
   to models that answer on a free token - so the planner read a price and concluded "paid provider with
   paid requests off".
3. `provider_request_cap: llm7: 200` - the policy believed it accepted requests of 200 tokens. Measured:
   200, 1k, 4k, 8k, 16k and **30k all answer** (0.5-2.5 s); 60k is refused as a context window. The cap is
   30,000 now.
4. traffic was attributed by the first segment of the model name, which is `openai` for all twenty-three
   OpenAI-compatible providers - so its calls landed in a bucket nobody reads, and the panel said "waiting"
   about a provider that was answering.
5. and in my own patch for (1), `io` was not imported and a bare `except Exception` swallowed the
   `NameError`: eight endpoints instead of forty-six, silently.

Result: `llm7 | codestral-latest` is the primary of `fast` and a fallback in five chains, `provider-state`
reads `working 6/0`. Its real shape, measured: 3 of 44 models answer on a free token, the 40-per-minute limit
is enforced **per second** so a burst reads as 429, and `mistral-Nemo-Instruct-2407` refuses tools (denied on
this provider).

**OpenRouter's free tier is one allowance, not one per model.** Today: 4,818 attempts, 4,196 refusals, 622
answers - five times the documented 1,000 requests a day for an account with credits. Nothing compared the
day's traffic with `capacity[basket]`, so the chains kept routing there and every step paid a 429 before
falling through. `model-daily-cap` now parks a refusal storm (200+ failures with under 10% answers) and
pauses a basket whose shared daily allowance is spent, both without probing - a spent window is a fact about
a clock, and a request sent to find out is one more error in the log.

**And a new tool for the general case**: `model-health` sorts every failure into `throttled`, `too_big`,
`payment`, `gone`, `broken` or `other`, and only `broken` counts against a model. It keeps a 24-hour health
per route (`(ok+1)/(ok+broken+2)`, and 1.0 when nothing broke) which the planner multiplies the score by, so
a flaky model drifts down the queue rather than being banned; and it rests a route for 30 minutes when it
broke five times in half an hour, answered nothing, and the same model answered nowhere else. It refuses to
write a rest that would leave a lane with no head. First run over a real day: 37 routes, **zero** broken
attempts - today's four thousand failures were all windows, which is exactly the distinction the tool exists
to make.

### What is still missing, and needs a person

* **SambaNova**: no key. Its free developer tier is also gone - the page we linked answers 404 and
  `cloud.sambanova.ai/plans/pricing` prices per token, so it is a paid reserve now, not free capacity.
* **Cerebras**: key present, 402 on every model - the account needs billing enabled before its free tier
  answers. 16 attempts today, all refused.
* **W&B Inference**: recorded as `unknown` rather than free, because nobody has verified it serves anything
  without a card. One key and one probe would settle it.

## Merged from rig-model-04-provider-candidates-2026-09-14.md (2026-10-13)

Source closed to `docs/TASKS/rejected/rig-model-04-provider-candidates-2026-09-14.md` (full text preserved there).

Carry-over (verifier): the Cerebras correction. `providers-registry.json:314-325` still says Cerebras is a "free tier, 14.4k/day", while the research in the source file shows it is a card-required $5 trial. Correct the registry and do not count Cerebras as a free basket when judging this task's acceptance. The source file is the research deliverable behind this task (candidate list and per-provider findings): read it in docs/TASKS/rejected/.

## Audit 2026-10-26 (REAL)

Still open 2026-10-26: no second free provider added since 2026-10-18 (Cerebras key answers 402). `model-plan --verify` shows code served by 2 providers, review 2; the rate-limit part is now small (RateLimitError 96 in 24 h against 4912 Timeouts), so the acceptance "code/review no longer answer 429" is nearly met and the open part is only "two new free providers with a model passing model-guard at 8k with a tool call".
