---
id: rig-model-2026-09-15-public-benchmark-catalogues-for-the-unmeasured-pool
project: free-llm
source: research
severity: minor
evidence:
  - "116 unmeasured models; public benchmarks could pre-seed capability data to reduce local probing load"
  - "Tool calling is rarely published systematically; only OpenRouter and BFCL explicitly track it"
  - "OpenRouter API covers 41 of our models; BFCL can cover 40-50 more via name matching"
  - "Blind spots: 20-30 models are provider-internal, too new, or names may not exist publicly"
  - "VERIFIED AND CORRECTED, live 2026-09-15, before anything was built. `https://openrouter.ai/api/v1/models`
    returned **446** models; **377** list `tools` in `supported_parameters` (16 entries declare no parameter
    list at all and are therefore not a declaration either way; collapsing `:free`/`:extended`/`:nitro`
    variants onto one id leaves 430 distinct ids, 366 declaring tools and 64 declaring a list without them).
    The report's '41 of our models' undercounts: this rig holds **51** `openrouter|*` / `openrouter-free|*`
    bench rows and **49** of them match the public catalogue. Of the 29 such rows with no tool-call verdict
    of any kind, 28 match and 27 declare tool support - and one declares the opposite, so 'every one declared
    tools=True' does not hold: the catalogue is a source of free *negatives* too."
acceptance: "Catalogue candidates identified; machine-readable access confirmed; coverage estimated at 73-82% of chat/tool pool; recommendation to wire OpenRouter API (immediate) + BFCL (near-term)"
generated_by: research
proposed_on: 2026-09-15
closed_on: 2026-09-15
closed_by: rig/.record-the-failed-gate.py
outcome: "Phase 1 (OpenRouter API) is shipped and live as `/usr/local/bin/openrouter-tools-declared`.
  Phase 2 (BFCL) and everything past it is deliberately not built - carried forward as
  rig-model-2026-09-15-declared-tool-support-past-openrouter."
---

# Public Benchmark Catalogues for the Unmeasured Model Pool

**Summary:** Of 116 unmeasured models, ~110 are chat/tool models. Public benchmarks can provide tool calling and quality data for 80-90 of them. Only OpenRouter API and Berkeley BFCL explicitly track function calling capability. Recommended: wire OpenRouter API (41 models, immediate) + BFCL (40-50 models via matching, near-term), covering ~73-82% of our chat pool. Remaining 20-30 require local probing.


## Public Catalogue Inventory

### 1. OPENROUTER (openrouter.ai) — HIGHEST ROI FOR TOOL CALLING

**What it publishes:**
- Model metadata with supported parameters (tools, vision, reasoning)
- Context window, pricing, 8 benchmark scores
- Tool calling capability explicitly documented

**Machine-readable access:** YES
- `/api/v1/models` — JSON list with tool support flags
- Free access, standard OpenAI format
- Real-time: September 15, 2026

**Coverage:** All 41 `openrouter|*` and `openrouter-free|*` models (35% of our 116)
- Direct match, no name mapping needed
- Tool calling: YES via `supported_parameters.tools`
- **Recommendation: Wire in immediately**

### 2. BERKELEY FUNCTION CALLING LEADERBOARD (BFCL v4) — BEST FOR TOOL CALLING DEPTH

**What it publishes:**
- Function calling accuracy scores
- Irrelevant/incorrect rates, AST parse-ability
- Category-specific accuracy, format sensitivity testing

**Machine-readable access:** YES
- GitHub repository with results as structured data
- Results available as CSV/JSON
- Last update: April 12, 2026

**Expected coverage:** 40-50 models via name matching
- Llama 2/3.2/3.3, Mistral, Gemma, CodeGemma, Qwen, DeepSeek, Yi, etc
- Requires matching our names to BFCL base model names
- Strip provider prefix, version suffixes (e.g., `nim/meta/llama-3.1-70b-instruct` → `llama-3.1-70b`)

**Tool calling data quality:** Explicit measurement, not inference. Multi-turn scenarios tested.

### 3. ARTIFICIAL ANALYSIS (artificialanalysis.ai) — BROAD BUT WEAK ON TOOL CALLING

**What it publishes:**
- Intelligence Index, 10 evaluation axes
- Cost, speed, context window, domain indices
- **Does NOT explicitly track tool calling**

**Machine-readable access:** NO
- HTML-only dashboard; would require scraping
- Current to September 13, 2026

**Expected coverage:** 60-70 models (quality scores only)
- High probability: Claude, GPT, Gemini, Mistral, Qwen, Llama, DeepSeek
- Critical gap: No documentation of function calling support

**Why limited:** Tool calling not documented; must infer from model type.


### 4. LIVEBENCH — LIVE BENCHMARKS WITH FUNCTION CALLING

**What it publishes:**
- Live benchmark results with function calling as explicit category
- Multi-turn evaluation, code execution capability
- Results available as CSV/JSON via GitHub

**Machine-readable access:** YES — GitHub datasets

**Expected coverage:** 30-40 models (similar to BFCL, slightly different set)

### 5. CHATBOT ARENA / LMARENA — QUALITY ONLY, NO TOOL CALLING

**What it publishes:**
- Elo ratings from 1.5M+ human votes
- MT-Bench evaluation, 70+ models

**Machine-readable access:** Partial (HuggingFace datasets)

**Expected coverage:** Many models, but **NO tool calling measurement**

**Why not recommended:** Elo rates chat quality, not tool use capability.

### 6. HUGGINGFACE OPEN LLM LEADERBOARD — QUALITY BENCHMARKS ONLY

**What it publishes:**
- MMLU-Pro, GPQA, LiveCode, Math, IFEval, BBH scores
- Community-submitted results

**Machine-readable access:** Limited (HF Spaces + datasets)

**Why not primary:** No tool calling measurement; quality secondary to capability.

## Coverage by Provider Basket

- **OpenRouter (41 models, 35%):** All available via API, tool calling = YES
- **NVIDIA NIM (49 models, 42%):** Base models in BFCL (~20-30); custom variants may not appear
- **OpenCode-Go (13 models, 11%):** HIGH-RISK; several names may not exist publicly
- **Direct Providers (13 models, 11%):** Estimated 8-12 in public benchmarks
- **Total estimated coverage: 80-90 models (73-82% of 110 chat/tool models)**

## Non-Applicable Models (Skip Research)

- nim|baai/bge-m3 (embedding)
- groq|whisper-large-v3-turbo (speech-to-text)
- nim|google/deplot (vision)
- nim|nvidia/vila (vision)
- openrouter|google/gemini-3-pro-image (image generation)
- openrouter|google/gemini-3.1-flash-lite-image (image generation)


## Key Blind Spots

### 1. OpenCode-Go Basket (13 models) — HIGH RISK
- Provider-internal routing aliases; some names may not exist publicly
- Examples: `grok-4.5`, `grok-4.6` (not xAI official); `mimo-v2-omni`, `mimo-v2-pro` (internal branding)
- **Action:** Verify public existence before seeding measurements

### 2. Very Recent Models (5+ models)
- Gemini-2.5, DeepSeek V4 variants (Sept 2026, too new for Apr-Aug benchmarks)
- Benchmarks take time; expect Q4 2026 or later updates

### 3. NVIDIA NIM Specialized Variants (10-15 models)
- `nvidia/nemotron-*` custom models, not published separately
- Workaround: Test base model; variants may differ

### 4. Provider-Free Tiers (8 models)
- `:batch`, `:free` suffixes are endpoint/pricing detail, not model variants
- Workaround: Match base name; tier confirmed via OpenRouter API

## Recommended Wiring Strategy

### Phase 1 (Immediate): OpenRouter API
- Call `/api/v1/models` endpoint
- Extract tool calling, context window, pricing for all 41 openrouter|* models
- **Result:** 41 models seeded (35% of pool)
- **Effort:** 4-6 hours

### Phase 2 (Near-term): Berkeley BFCL via Name Matching
- Download BFCL results from GitHub
- Map BFCL model names → our model names (strip provider prefix, version suffixes)
- **Result:** 40-50 additional models seeded (73-82% total coverage)
- **Effort:** 12-20 hours (name matching is complex part)

**Matching rules:**
- Strip provider prefix and `:free`/`:batch` suffixes
- Strip trailing `-instruct`, `-chat`, `-it`, `-a3b`
- Match core name + size (Llama 3.1-70b vs 3.2-1b)

### Phase 3 (Optional): Artificial Analysis Supplements
- Defer; local probing gives better tool calling data
- Use only if quality baseline prioritized over tool calling

## What Public Data Provides vs. Doesn't

### CAN Provide
- Tool calling: YES (OpenRouter + BFCL)
- Quality benchmarks: PARTIAL (Artificial Analysis, BFCL)
- Context window: YES (OpenRouter)
- Price: YES (OpenRouter)

### CANNOT Provide
- ~20-30 models will remain unmeasured
- Tool calling on provider-specific tiers
- Real-world latency through rig's proxy
- Compatibility with our tool calling convention
- Provider-internal optimizations

## Recommendation

**Tier 1 (Deploy Now): OpenRouter API**
- Covers 41 models immediately
- Tool calling explicit (not inferred)
- Low effort, high confidence

**Tier 2 (Deploy Next): Berkeley BFCL**
- Covers 40-50 additional models
- Function calling explicitly measured
- Medium effort, high confidence

**Tier 3 (Optional): Artificial Analysis**
- Quality baseline only; defer

**Do Not Wire:** HuggingFace Open LLM, Together AI, HF Catalog (no tool calling data)

## Conclusion

Public benchmarks can pre-seed **~80 of 110 chat/tool models** (73%) with credible tool calling capability. Only OpenRouter and BFCL explicitly track function calling; others provide quality only.

**Critical finding:** Remaining ~30 models require local probing—these are provider-internal, too new, or names that may not exist publicly.

**ROI:** Wire OpenRouter first (quick win). Add BFCL second (40% more coverage). Accept final 27% requires local confirmation—cost of provider-specific routing and very new releases.

---

# Phase 1, as built — 2026-09-15

`/usr/local/bin/openrouter-tools-declared`, installed by `rig/.record-the-failed-gate.py`, mirrored at
`devtools-stacks/litellm/openrouter-tools-declared`.

## A declaration is not a measurement, and the store must never let them blur

This was the design question, and the answer decides everything else. `tools_ok`, `tools_ok_direct` and
`tools_ok_guard` are *observations*: this rig's own `edit_file` fixture, sent through this rig's own proxy
(or straight at the provider), judged by this rig's own acceptance check, at this rig's output floor. A
vendor saying a model accepts a `tools` parameter is a *capability claim about an API surface*. It says
nothing about whether the model emits a usable call for our schema through our `strip_thinking` hook —
and this store already holds ten `tools_ok_direct: false` rows for models any vendor would have declared
tool-capable.

So the declaration is written into its own namespace and nowhere else:

```
tools_declared        true/false — what the vendor says
tools_declared_by     who said it — "openrouter /api/v1/models"
tools_declared_id     the id it was said about, so a bad match is visible rather than silent
tools_declared_when   when it was read
```

Three consequences follow from the namespace alone, with no extra machinery:

* **A measurement always wins, by construction.** There is no field a declaration can overwrite. Every
  reader that decides whether a model may lead a tier — `model-plan:479/1365/1432/1499`, `chain-audit:88`,
  `rig-health:97` — tests `tools_ok is True` and cannot see these fields at all. The import verifies this
  each run: it counts `tools_ok is True` before and after and refuses to report success if the number
  moved (it did not: 74 → 74).
* **A declared model can be preferred, strictly below a measured one.** `model-widen` adds
  `DECLARED_BONUS = 6` to a declared candidate's queue score — about a mid-sized capacity bonus, enough to
  try the likely passers first, never enough to reorder a real gap in the public index score. A declaration
  never makes a model eligible to *lead*; it only reorders whom we spend a probe on.
* **A negative declaration costs nothing and expires by itself.** `tools_declared: false` makes
  `model-widen` skip the route, and because that skip is re-derived from the store on every run, a
  re-import of a changed declaration clears it with no clock to wait out.

It writes into `bench-big.json` rather than a file of its own for the reason `tool_probe.py:526-531`
already gives about the three verdicts: a fact in a file the planner does not read is not evidence, it is
a note.

## Measured, live

```
openrouter /api/v1/models: 446 models, 366 declare tools, 64 declare a parameter list without tools
in scope: 68 routes across openrouter/openrouter-free
  matched in the public catalogue : 63 (59 declare tools, 4 declare none)
  no entry under that id          : 5  [openrouter/bodybuilder, openrouter/fusion, openrouter/pareto-code,
                                        stealth/ox-alpha ×2]
  rows whose declaration changes  : 63 (of them 14 are new rows)
  measured tools_ok=true (untouched by this tool): 74
wrote 63 declarations into /etc/litellm/bench-big.json (63 rows now carry one)
```

| | before | after |
|---|---|---|
| bench rows | 190 | 204 |
| `tools_ok` true / false / unmeasured | 74 / 0 / 116 | 74 / 0 / 130 |
| `tools_ok_direct` false | 10 | 10 |
| rows carrying a declaration | 0 | 63 (59 true, 4 false) |
| declared tool-capable but not measured | 0 | 38 |
| `model-widen` probe queue | 95 | 84 |

The 14 new rows are `openrouter-free` catalogue routes the gateway had never met; they carry the four
`tools_declared*` fields and nothing else, which is why the unmeasured count rises — that is the honest
reading, not a regression. `curl http://127.0.0.1:4000/health/liveliness` → 200 before and after.

**Cost:** one unauthenticated HTTP GET to a public endpoint. No provider quota, no tokens, no key.

## Scope held deliberately

Only the `openrouter` and `openrouter-free` baskets. The same declaration exists for models this rig
reaches through other providers, and carrying it across would be a guess about whether the weights behind
`groq|openai/gpt-oss-20b` are the ones behind `openai/gpt-oss-20b` on OpenRouter — a different deployment,
quantisation and tool-call template. `BASKETS` in the tool says so.
