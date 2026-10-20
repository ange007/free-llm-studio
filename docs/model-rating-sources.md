# External model ratings: which sources are worth feeding the planner

Researched 2026-09-23. Every claim below was checked on the source's own page or data file that day,
unless it is marked **unverified**.

## The question, as free-llm has it

The planner (`model-plan`) already ranks candidates from four kinds of evidence:

| signal | tool / file | what it tells us |
|---|---|---|
| our own tasks at agent size | `model-score` → `bench.json` | seven checkable tasks, per `provider\|model` |
| a real agent step with tools | `model-guard` (every 20 min) | answers with a tool call, or gets denied |
| speed and liveness | `model-probe` → `probe.json`, `model-reliability` | latency, 404/429/503, success rate |
| allowance | `model-usage`, `model-daily-cap`, `providers.yaml` | what we can afford to send |
| published quality | `quality-index-build` → `quality-index.json` | BenchLM categories + EvalPlus |

What is missing is a rating for a model **we have never measured**, so that it gets a sensible place in
the chain (and a sensible place in the queue for `model-score`) instead of sorting to the tail as zero.

The published-quality leg exists already, so the real question is narrower than "which leaderboard":
why does it leave so much unrated, and what would fill the gap.

### What the current index actually covers

From the committed `model-catalog.json` (1,180 deployments) and a fresh copy of the BenchLM file:

- **669** chat-capable deployments have `quality: null` (media, embedding, guard and router ids excluded).
- **221** of them *are* in BenchLM; they miss only because of the name matching in `model-catalog`'s
  `enrich()`. Typical misses: `deepseek-v4-flash` against BenchLM's `deepseek-v4-flash-0731`, a leading
  `~` (`~deepseek/deepseek-v4-flash-latest`), dated snapshots (`qwen3.8-max-0902`,
  `deepseek-v4-pro-0813`). The prefix fallback only works one way: the deployment id has to start with
  the index key, never the other way round.
- **85** more are covered by LMArena and not by BenchLM: Mistral Small/Medium, Llama 3.3 70B, the older
  Nemotrons, Command A, Gemma 3.
- **363** stay unrated by every source checked. Most are old or small NIM models (codegemma, granite-code,
  starcoder2, mistral-7b) that no current leaderboard covers.

The counts are approximate (the matcher behind them strips trailing snapshot dates; see "Mapping names"),
but the order of size holds: **the biggest single gain is matching, not a new source.**

### Three defects in the current leg, found along the way

1. **BenchLM's licence changed.** `quality-index-build` says "MIT". <https://benchlm.ai/data> now says:
   *"The BenchLM dataset is published under CC BY-NC 4.0 … Commercial use — including redistributing the
   dataset or building a product on it — requires a license from us."* The page's schema.org block agrees
   (`"license":"https://creativecommons.org/licenses/by-nc/4.0/"`). A web search still returns the old MIT
   wording, so the change is recent. A homelab fetching it for its own routing is non-commercial. Shipping
   the fetcher in the public core is a question for a person to decide, not a technical one.
2. **EvalPlus is frozen.** `https://evalplus.github.io/results.json` carries `Last-Modified: 26 Dec 2024`
   and the repo's last commit is from that day. It still fills `coding` for 111 entries with 2024-era
   models. Keep it as a last resort for old code models and nothing else.
3. **One failed source can empty the index.** In `quality-index-build`, if the BenchLM fetch fails and the
   EvalPlus one succeeds, `built` holds only EvalPlus rows, is not empty, and gets written. That shrinks
   553 entries to about 115. The rule has to be per source: keep the last good copy (see "Failure
   behaviour").

Also out of date: the `model-catalog` docstring says the index comes "from artificialanalysis.ai
(hand-read, it has no API)". Artificial Analysis has had a free API for a while (see §4).

## Recommendation, ranked

### 1. BenchLM: keep it, fix the matching, record the evidence level

- **File:** `https://benchlm.ai/data/models.json` (1.6 MB, one request). `robots.txt` allows `/data/` and
  disallows `/api/`, so use the `/data/*.json` files and not `/api/data/leaderboard`.
- **Content (2026-09-22 build):** 505 models, 379 canonical, 232 ranking-eligible. Per model it carries
  category scores (`agentic`, `coding`, `reasoning`, `knowledge`, `instructionFollowing`, …) plus the raw
  benchmarks behind them, many of them re-published from Artificial Analysis (`aaAgenticIndex`,
  `aaCodingIndex`, `tau2Bench`, `terminalBench2`, `sweVerified`, `mcpAtlas`, `bfclV4`).
- **Fields to use:** keep `scores.displayCategoryScores.*` and `scores.displayScore`. Add
  `evidenceStatus` (`supported` / `estimated` / null: 130 / 102 / 273 of 505), `scoreInterval90`,
  `family.familyKey`, `family.relatedModelKeys`, `family.snapshotLabel`, `releaseDate`. Only
  `evidenceStatus: supported` should count at full weight.
- **Note:** the top-level `displayScore` (45.9 for gpt-oss-120b) differs from `scores.displayScore` (56).
  The builder reads the second one. Keep it that way, and say so in the code.
- **Cadence:** "typically several times per week, and within hours for major model launches" (their
  wording). Fetch once a day inside `model-autoroute --check`.
- **Licence:** CC BY-NC 4.0, attribution "Source: BenchLM.ai (https://benchlm.ai), retrieved [date]".
  See defect 1.

### 2. LMArena leaderboard dataset: coverage for the models BenchLM skips

- **Files:** Hugging Face dataset `lmarena-ai/leaderboard-dataset`, Parquet, one subset per arena, split
  `latest` = the current board:
  `https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset/resolve/main/<subset>/latest-00000-of-00001.parquet`
  with `<subset>` = `text_style_control`, `webdev`, `agent`. Licence tag `cc-by-4.0`. Last modified
  2026-09-16, and the boards publish about weekly (text 2026-09-13, webdev 2026-09-11, agent 2026-09-15).
- **What it measures:** human pairwise preference (Elo-style). Useful subsets for us:
  - `text_style_control`, `category == "coding"` (397 models) and `"overall"` (402 models). This is the
    wide net: `gpt-oss-120b/20b`, `llama-3.3-70b-instruct`, `mistral-small-2506`, `mistral-medium-3.5`,
    all the Nemotron 3 variants, `command-a-03-2025`, `gemma-4-31b`, `deepseek-v4-flash`, GLM, Kimi, Qwen.
  - `webdev` (128 models): builds a web app. The closest thing to "does it finish a coding task" among
    the preference boards.
  - `agent` (46 models, `score` field, not `rating`): an agent arena with tool calls, plus side subsets
    such as `agent_tool_hallucination` and `agent_bash_recovery_steps`. The most relevant to us, but
    frontier-heavy: no Gemma, gpt-oss, Llama or Mistral Small.
- **Fields:** `model_name`, `rating` (or `score` for `agent*`), `rating_lower`, `rating_upper`,
  `vote_count`, `category`, `leaderboard_publish_date`, `license`.
- **Caveat:** preference is not tool-call competence. Use it only as a coverage filler, fitted onto the
  BenchLM `coding` scale over shared models, the way `merge_evalplus` already fits EvalPlus. Never let it
  outrank a BenchLM `agentic` figure.
- **Practical cost:** Parquet needs `pyarrow` on the LiteLLM host. That is a new dependency; it installed
  cleanly into a scratch venv here. The JSON route (`datasets-server.huggingface.co/rows`, 100 rows per
  call) works but takes about 107 calls for the text board. `/filter` answered 500/502 when tried.

### 3. OpenRouter: the id-mapping spine, and Artificial Analysis indexes under an open licence

Two endpoints, both from a service already in `providers.yaml`:

- **`GET https://openrouter.ai/api/v1/models`**: public, no key, 454 models today. Per model: `id`,
  `canonical_slug` (the dated permaslug, e.g. `deepseek/deepseek-v4-flash-20260423`), `hugging_face_id`
  (182 of 454, e.g. `deepseek-ai/DeepSeek-V4-Flash`), `name`, `supported_parameters` (385 list `tools`),
  `context_length`, `pricing`. It carries **no quality field**. Its value is the mapping:
  `hugging_face_id` is the same string NIM, DeepInfra, Hugging Face and Novita use as their model id,
  and `canonical_slug` separates snapshots that bare names blur (`deepseek-v4-flash` from April vs
  `-0731`).
- **`GET https://openrouter.ai/api/v1/benchmarks?source=artificial-analysis&task_type=agentic|coding|intelligence&max_results=100`**:
  needs any OpenRouter key; 30 requests a minute, 500 a day per account. The docs say Artificial Analysis
  rows carry `model_permaslug`, `display_name`, `intelligence_index`, `coding_index`, `agentic_index`,
  `meta.as_of` and `meta.citation`, and that the data is under CC BY 4.0. That makes it an open-licence
  way to get AA's **agentic** index, which AA's own free API does not document (§4).
  **Unverified:** no response was fetched (it answered 401 without a key, and no host was touched for
  one). `max_results` tops out at 100 with no offset parameter, so expect the top 100 models per
  `task_type`. Weak models will be missing, and the absence says nothing about them. That CC BY 4.0
  covers the re-published AA numbers is OpenRouter's claim; AA's own terms were not checked against it.
- **Cadence:** weekly is enough (six calls).
- `GET /api/v1/datasets/rankings-daily` (token usage per model) is popularity, not quality. At most a
  tie-breaker, and it is left out here.

### 4. Artificial Analysis direct API: optional, only if the relay in §3 falls short

- **Endpoint:** `GET https://artificialanalysis.ai/api/v2/data/llms/models`, header `x-api-key`. It
  answers `401 {"error":"API key is required"}` without a key, so the endpoint exists.
- **Fields (per the docs):** `id`, `name`, `slug`, `model_creator`,
  `evaluations.{artificial_analysis_intelligence_index, artificial_analysis_coding_index,
  artificial_analysis_math_index, mmlu_pro, gpqa, hle, livecodebench, scicode, math_500, aime}`,
  `pricing`, `median_output_tokens_per_second`, `median_time_to_first_token_seconds`.
- **Terms:** attribution required; the free tier is "Internal use only with attribution". Individual
  evaluation scores and per-provider data belong to the commercial tier.
- **Conflicts on their own pages:** `/documentation` says 1,000 requests a day, `/data-api` says 100.
  The docs list no agentic index for the free tier, although OpenRouter re-publishes one. Both are
  **unverified** until a key is registered.
- AA is already the upstream of most of BenchLM's `aa*` fields. Taking it directly buys freshness and a
  second opinion, not coverage.

## Mapping names to our deployment ids

The matcher is where the 221 lost ratings are, so it deserves its own module shared by `model-catalog`
and `quality-index-build`, instead of two slightly different `norm()` functions:

1. **Canonicalise the deployment id:** lower-case, drop the provider prefix (`nvidia/`, `openai/`,
   `accounts/.../models/`), a leading `~`, and suffixes `:free`, `-latest`, `-instruct`, `-it`, and an
   Ollama tag after `:`. Keep the parameter count (`-120b`) and the variant (`flash`, `lite`, `mini`).
2. **Resolve through OpenRouter first.** If the id, or its `hugging_face_id` form, appears in
   `/api/v1/models`, take its `canonical_slug`. That handles most NIM, DeepInfra, HF and Novita ids.
3. **Exact match** on the flattened name against every alias a source gives (BenchLM `slug`,
   `canonicalModelKey`, `model`; Arena `model_name`; OpenRouter `model_permaslug`).
4. **Snapshot-family match, both ways:** strip a trailing date or snapshot (`-0731`, `-20260813`,
   `-0902`, `-preview`) from **either** side, and try BenchLM `family.relatedModelKeys`. Mark the result
   `matched: family` and discount it (×0.85, the same as `imputed`), because `deepseek-v4-flash` and
   `-0731` are different releases.
5. **Never cross a size or variant qualifier.** The existing `weaker` list (`lite`, `mini`, `nano`,
   `8b`, …) stays a hard stop. `gemini-3.5-flash-lite` must not inherit `gemini-3.5-flash`.
6. **Arena effort suffixes** (`-high`, `-max`, `(xHigh)`, `-thinking`) are how that deployment is
   called, not a separate model. Take the lowest-effort entry, because that is what a plain call gets.
7. Write the match kind and the source key into the index row (`matched_as`, `matched_by`) so a wrong
   match can be seen and pinned by hand.

GitHub Copilot, Cerebras, Groq and Gemini direct have no leaderboard of their own. They are matched
through the underlying model name like everything else.

## Combining external ratings with our measurements

External ratings are a **prior**, and they only ever order things we have not measured:

```
rating(model, tier) =
    measured      if bench.json has provider|model for this task set        (ours wins)
    denied        if model-guard denied it, or bench failed the tool task    (external cannot lift)
    prior         otherwise, where
        prior  = best available category score for the tier's rating_category
                 BenchLM supported                          × 1.00
                 BenchLM estimated / imputed                × 0.85
                 LMArena coding/webdev, fitted onto BenchLM × 0.80
                 OpenRouter/AA agentic_index, fitted        × 0.90
               × 0.85 again if matched by family, not exactly
```

- A measured failure is final until it is measured again. The prior may **raise the priority of a
  re-measurement** but never the model's rank.
- When a measurement and a prior disagree by more than about 25 points, log it. That is either a wrong
  name match or a model that is bad at our kind of work (Gemma 4 31B: coding 18.5 in BenchLM, 1/4 in
  our bench). Either finding is worth seeing.
- The best use of the prior is choosing **what `model-score` measures next**: the unmeasured models with
  the highest prior in each tier's category, a few per run, until they carry a measurement of their own.
- Scales differ, so fit a line over shared models (`fit_line`, at least 10 of them as now) before
  mixing. Below that, keep the raw figure and do not use it for ranking.

## Refresh and failure behaviour

| source | cadence | stale after | on failure |
|---|---|---|---|
| BenchLM `models.json` | daily (`model-autoroute --check`) | 14 days | keep last good copy |
| LMArena `latest` parquet ×3 | weekly | 30 days | keep last good copy |
| OpenRouter `/models` | daily (already fetched for the catalog) | 7 days | keep last good copy |
| OpenRouter `/benchmarks` | weekly | 30 days | keep last good copy |

Rules, all of them stale-not-empty:

- Cache each source raw, with its fetch time: `/etc/litellm/ratings/<source>.json` plus `fetched_at`,
  and the source's own date (`sourceLastUpdated`, `leaderboard_publish_date`, `meta.as_of`).
- A failed fetch, a non-2xx, a parse error, or a row count under half the previous copy **keeps the
  previous copy** and logs it. It never writes a smaller index.
- Build the index from the cached copies, so one source going down takes its own contribution to
  "stale", not to "gone" (this fixes defect 3).
- Past the "stale after" age, keep the source but lower its weight, and say so in the `model-refresh`
  output and through `rig-notify`. Rankings do not change much in a month; disappearing does more harm.
- Record attribution strings in the index metadata: BenchLM, "Source: Arena (lmarena.ai)" per CC BY,
  "Source: Artificial Analysis via OpenRouter (openrouter.ai/rankings), as of {as_of}".

## The rest, and why not

| source | what it is | why not (as of 2026-09-23) |
|---|---|---|
| Aider polyglot | code edits in 6 languages; YAML in `Aider-AI/aider` (`aider/website/_data/polyglot_leaderboard.yml`, Apache-2.0) | last result dated 2025-10-03, 69 rows; nothing from 2026 |
| BFCL (Berkeley function calling) | tool-call accuracy; `https://gorilla.cs.berkeley.edu/data_overall.csv`, 108 rows | newest models from about Dec 2025 (GPT-5.2), data licence not stated. The one use: it has `Qwen3-8B/14B/4B (FC)`, i.e. our Ollama floor. Already inside BenchLM as `bfclV4` |
| SWE-bench | resolved % on real repos; `SWE-bench/swe-bench.github.io` `data/leaderboards.json` (branch `master`) | newest Verified entry 2026-02-26, mostly agent+model combinations, licence NOASSERTION. BenchLM carries `sweVerified` |
| LiveBench | contamination-limited, includes "Agentic Coding"; `livebench.github.io/public/table_YYYY_MM_DD.csv` | latest table 2026-06-25 with 28 models, frontier-only (it does have `deepseek-v4-flash`); licence NOASSERTION |
| LiveCodeBench | fresh competitive-programming problems | site repo last committed 2025-08-01; BenchLM carries `valsLiveCodeBench` |
| EvalPlus | HumanEval+/MBPP+ | frozen since 2024-12-26; demote as in defect 2 |
| HF Open LLM Leaderboard | open-weight evals | retired March 2025 (announced on its Space); archived only |
| Scale SEAL / labs.scale.com | private expert evals | no data download or API; contact by e-mail only |
| Vellum leaderboard | curated vendor numbers | no API or data file; frontier-only |
| τ²-bench | tool-agent-user tasks; `sierra-research/tau2-bench` `web/leaderboard/public/submissions/manifest.json` (MIT) | 29 text submissions, frontier-only; BenchLM carries `tau2Bench` |
| Epoch AI Benchmarking Hub | own runs + external; `https://epoch.ai/data/benchmark_data.zip`, CC BY | frontier-heavy (SWE-bench Verified: 35 models, none of Gemma, gpt-oss, Mistral, Llama). Good for research, weak for our free tail |
| models.dev | provider catalogues (`https://models.dev/api.json`, 223 providers) | no quality at all; `family` is too coarse (`llama`) for mapping. Already used for context and price |
| ClawLabsAI/free-ai-models | daily list of free models with a derived score | a score derived from the same indexes and Arena, no cross-provider mapping |
| OpenRouter rankings-daily | tokens per model per day, CC BY 4.0 | popularity, not quality |

## Not verified

- The OpenRouter `/api/v1/benchmarks` response itself (needs a key; not fetched). Whether it really
  holds `agentic_index` for our free models, and whether 100 rows is a hard cap.
- Artificial Analysis free-tier limit (100 vs 1,000 a day) and whether its free tier includes an
  agentic index.
- Whether CC BY 4.0 on OpenRouter's relay covers the Artificial Analysis numbers, given AA's own
  "internal use only" wording for its free tier.
- The 221/85/363 coverage split comes from the committed `model-catalog.json` snapshot, not the live
  host, with a matcher that strips snapshot dates. The live figure will differ somewhat.
- Whether BenchLM's CC BY-NC terms treat a self-hosted, open-source router as "building a product on
  it". That needs a person, or a question to BenchLM.
