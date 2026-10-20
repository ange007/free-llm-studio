# Capacity for the `code` lane: providers checked 2026-10-19

Question (owner): the `code` agent lane needs more capacity. A route that leads the lane must give reliable
tool calling, accept ~70k-token requests (context >= 128k), keep p95 under ~60 s on such requests, offer at
least ~300 calls/day, and code about as well as models the rig rates 55+. Free tiers and credits preferred; very
cheap pay-as-you-go or a flat plan with agent-suitable quotas acceptable.

Everything below was read on **2026-10-19** (the "checked" date of every row). Source type is marked:
**official** = the vendor's own page, **3P** = a third-party page or aggregator (treat as a lead, not a fact).
Nothing was signed up for and no key was used, so **no latency was measured** and **no tool-calling probe was
run**: both are listed under "Not verified".

## Method and assumptions

- Load: 300 calls/day x 70k input tokens = **21M input tokens/day**, ~1k output tokens per call = 0.3M output
  tokens/day (the output size is an assumption, not a measurement).
- Daily cost is given for 0% and 60% of input tokens served from the prompt cache (the rig's room traffic is
  reported to be about 59% cached; treat 60% as the realistic case, 0% as the ceiling).
- Quality is the rig's own `overall` score in `devtools-stacks/litellm/quality-index.json` (benchlm, updated
  2026-09-10). "Rig 55+" is met by every model named in the table unless noted.
- "Registry" = `core/litellm/providers-registry.json`. A provider is only addable from the panel's Providers
  page if it has a registry entry; see "Registry findings".

## Ranked candidates

Rank = the order to bring them in, not a quality order. Ranks 1-3 are the recommendation.

| # | Provider / models (rig overall) | Terms and exact numbers | Context | Tools | OpenAI-compat / LiteLLM | Data / privacy | Signup | Source, checked |
|---|---|---|---|---|---|---|---|---|
| 1 | **Hetzner Inference API (experimental)**: Qwen3.8-27B (69), Qwen3.6-35B-A3B | Free while experimental. Per API key per 60 s: 4M input tokens, 100k output tokens, 10 requests. No per-day limit listed. 300 calls/day x 70k = 21M tokens/day is far inside it; 10 req/min is the binding limit. Offered "as is", "should not use ... for production", no backups, free status can change after an email. | 262,144 | **Not documented** (page silent) | OpenAI-compatible `https://inference.hetzner.com/api/v1` (`/chat/completions`) | Stores only timestamps and token counts, "not the content of request and response"; servers in Germany/Finland (3P); no DPA (3P) | Hetzner account + token at experiments.hetzner.com. Card: **sources conflict** (3P), page does not say | official docs.hetzner.com/general/company-and-policy/experiments/inference/ (page created 2026-07-24); limits cross-checked in 3P agentdeals.dev/vendor/hetzner-inference-api |
| 2 | **DeepSeek API (direct)**: `deepseek-flash` = DeepSeek-V4.1-Flash-1017 (66); `deepseek-v4-pro` = V4-Pro-0813 (64) | Pay as you go, per 1M tokens off-peak / peak. Flash: cache miss $0.15 / $0.30, hit $0.003 / $0.006, output $0.60 / $1.20. Pro: miss $0.66 / $1.32, hit $0.022 / $0.044, output $1.98 / $3.96. Peak = 01:00-04:00 and 06:00-10:00 UTC Mon-Fri; all else (weekends, Chinese holidays) off-peak. Concurrency limit 2,500 (flash) / 500 (pro), 429 above it. Est. for our load: Flash **$1.5-3.3/day off-peak, $3.0-6.7/day peak**; Pro **$6.4-14.5 off-peak, $12.8-28.9 peak** (60% / 0% cached). | 1M (max output 384K) | Yes (official, both models) | OpenAI-compatible `https://api.deepseek.com`; LiteLLM `deepseek/` prefix; also Anthropic format | **China-hosted.** Privacy policy (3P reading, updated 2026-02-10): inputs stored in PRC and used for training by default, opt-out not clearly documented; no ZDR tier | Email only (3P). New accounts reportedly get 5M free tokens for 30 days (3P, ~70 calls). Min top-up and payment methods **not verified** | official api-docs.deepseek.com/quick_start/pricing and /quick_start/rate_limit; privacy = 3P (meetily.ai/llm-privacy/deepseek) |
| 3 | **DeepInfra**: DeepSeek-V4-Flash (66), DeepSeek-V4-Pro (64), Qwen3-Coder-480B-A35B-Turbo, Kimi-K3 (80) | Pay as you go, per 1M (input / cached / output): V4-Flash $0.09 / $0.018 / $0.18; V4-Pro $1.30 / $0.10 / $2.60; Qwen3-Coder-480B $0.30 / $0.10 / $1.00; Kimi-K3 $2.85 / $0.285 / $14.25. Limit: 200 concurrent requests per account. Est. for our load: V4-Flash **$1.0-1.9/day**, V4-Pro $13-28/day, Qwen3-Coder-480B $4.1-6.6/day, Kimi-K3 $32-64/day. | 1,024k (Qwen coder 256k) | Not stated on pricing page | OpenAI-compatible `https://api.deepinfra.com/v1/openai`; LiteLLM `deepinfra/` | Not verified (US operator; no policy read) | "You have to add a card or pre-pay" (official) | official deepinfra.com/pricing |
| 4 | **Z.ai API (direct, pay-per-token)**: GLM-5.3 (64), GLM-5.3-Flash (64; coding 55.2) | Per 1M (input / cached / output): GLM-5.3 $1.40 / $0.26 / $4.40; GLM-5.3-Flash $0.15 / $0.03 / $0.50. Est.: Flash **$1.8-3.3/day**, GLM-5.3 $16-31/day. GLM-4.7-Flash / 4.5-Flash / 4.6V-Flash are listed free but GLM-4.7-Flash rates 46 (below the bar). Free-model rate limits not stated. | not on pricing page | not on pricing page | OpenAI-compatible `https://api.z.ai/api/paas/v4` | Not verified | Not verified | official docs.z.ai/guides/overview/pricing |
| 5 | **MiniMax API (pay-per-token)**: MiniMax-M3.1-Flash, MiniMax-M3 (61) | Per 1M (input / output / cache read): M3.1-Flash $0.15 / $0.60 / $0.015; M3 $0.30 / $1.20 / $0.06 (x2 above 512k input; Priority tier x1.5). Est.: M3.1-Flash **$1.6-3.3/day**, M3 $3.6-6.7/day. M3.1-Flash has no rig score yet. Rate limits for text not published. | not listed (512k pricing break implies >512k) | not stated | OpenAI-compatible `https://api.minimax.io/v1` | Not verified | Not verified | official platform.minimax.io/docs/guides/pricing-paygo |
| 6 | **LongCat API (Meituan)**: LongCat-2.5-Preview, LongCat-2.0 (no rig score) | Preview rates "limited time" $0.30 uncached / $0.006 cached / $1.20 output per 1M; standard $0.75 / $0.015 / $2.95 (3P). Est. at promo $3.0-6.7/day. **Free quota is not a standing tier**: 5M tokens/day was only the LongCat-2.0-Preview launch (official changelog 2026-04-20, up to 120M/day on feedback); 2026-09-25 free 5M for existing users is a one-time grant (3P, no "per day"). | 1M (max output 128K) | "Native tool calling" (changelog, LongCat-2.0); endpoint docs silent | OpenAI-compatible `https://api.longcat.chat/openai` | not stated | Account; phone/region **not stated** | official longcat.chat/platform/docs/ChangeLog.html and /platform/docs/; pricing = 3P (tensorfeed.ai/models/longcat-2-5-preview) |
| 7 | **OVHcloud AI Endpoints (EU)**: gpt-oss-120b (57), Qwen3.8-27B (69) | Pay per token (EUR / 1M in / out): gpt-oss-120b 0.08 / 0.40; Qwen3.8-27B 0.40 / 2.70. With API key: 400 req/min per project per model (3P, docs); anonymous 2 req/min per IP. Est. for our load, no cache discount assumed: gpt-oss-120b **~EUR 1.8/day**, Qwen3.8-27B ~EUR 9.2/day. | gpt-oss-120b 131K; Qwen3.8-27B 262K | **Yes** (catalog) | OpenAI-compatible; LiteLLM via `openai/` + base URL | EU-hosted; no retention statement on catalog page | OVH Public Cloud project + payment (not verified) | official ovhcloud.com/en/public-cloud/ai-endpoints/catalog/; rate limits 3P (docs.ovhcloud.com getting-started via search) |
| 8 | **Synthetic.new** subscription: GLM-5.3, Kimi-K3, DeepSeek V4.1 Flash, Qwen3.8-27B | Go $9, Standard $30 ("up to $300 of usage per month at API list prices"), Big $90. Weekly credits: every 202 min you get 2% of the weekly limit back. **No request count published**; credit-to-call conversion not given. 3P says "500 requests per 5 hours, 1 concurrent per model" (older). | not stated | not stated | OpenAI/Anthropic-compatible (3P) | "never trains, never stores API prompts" (3P marketing summary); official page silent | Not verified | official synthetic.new/pricing and /rate-limits |
| 9 | **Cerebras Developer tier** (card, pay as you go): gpt-oss-120b (57), Qwen3.8-27B (69) | Developer tier: gpt-oss-120b 1K RPM, 1M uncached / 3M total TPM, no hourly/daily cap; Qwen3.8-27B 300 RPM, 150K uncached / 750K total TPM. **Per-token price not found.** Fast, but the rig's current key answers 402. | not stated | Yes in registry note | OpenAI-compatible | not read | card | official inference-docs.cerebras.ai/support/rate-limits |
| 10 | **Moonshot / Kimi direct**: kimi-k3 (80), kimi-k2.7-code (55) | Per 1M (hit / miss / out): k3 $0.30 / $3.00 / $15.00; k2.7-code $0.19 / $0.95 / $4.00 (k2.7-code-highspeed $0.38 / $1.90 / $8.00). Est.: k2.7-code $12-21/day, k3 $33-68/day. Rate-limit tiers and minimum recharge not on the page ($1 min top-up and a 1.5M tokens/day tier-0 cap are 3P/2026-10-01 note). | 1,048,576 (k3), 262,144 (k2.7) | not stated | OpenAI-compatible | not read | top-up | official platform.kimi.ai/docs/pricing/chat |

### Free routes that are too small for the lead role (numbers, not a verdict on quality)

| Provider | Exact limit | Why it cannot lead | Source |
|---|---|---|---|
| Cerebras free trial | gpt-oss-120b and qwen-3.8-27b: 5 RPM, 30K uncached TPM / 90K total TPM, 1M tokens/hour, 1M tokens/day. $5 credit for 30 days, **a payment method is required to get it** | 1M tokens/day = ~14 calls of 70k; a 70k request exceeds 30K uncached TPM unless mostly cached | official inference-docs.cerebras.ai/support/rate-limits; cerebras.ai/pricing |
| AIHubMix free catalog (GLM-5.3, Kimi-K3 "-free", up to 1.05M context) | 10 trial calls with no top-up; after a top-up of $1+: 100 requests/day, 10/min, 1M tokens/day shared; heavier models 50/day, 5/min | ~14 calls of 70k/day; $1 vs $15 minimum top-up is disputed (3P); tool calling not mentioned | official aihubmix.com/models/free (updated 2026-10-18) |
| Regolo (EU, zero-retention claim) | 30-day free trial, 1M tokens/day, no card; then pay-go gpt-oss-120b EUR 1.00 / 4.20, qwen3.8-27b EUR 0.50 / 2.10 per 1M, plans from EUR 39/month | ~14 calls/day on trial; paid price is ~10x OVH for the same models (~EUR 22/day gpt-oss-120b at our load) | official regolo.ai/pricing |
| Alibaba Model Studio intl free quota | 1M free tokens per chat model, Singapore only, 90 days | ~14 calls per model, once | 3P (cloudzero.com/blog/qwen-api-pricing) and awesome-free-ai-coding list |
| NanoGPT Pro | $12/month, 60M input tokens/week, 10 req/10 s, 10 concurrent (3P blog) | 60M/week / 70k = ~860 calls/week = ~122/day | official nano-gpt.com/pricing for price and weekly tokens; burst limits 3P |
| ModelScope API-Inference | 2,000 calls/day per account; per-model cap 200 (official onboarding guide) or 500 (3P); resets 00:00 UTC+8; real-name / Alibaba Cloud binding | Per-model cap < 300; the rig already has it and the gate is the account | 3P search results; modelscope.ai limits page returned no content |
| Ollama Cloud | Free: starter credits only, 1 concurrent request, starter models only (not named). Pro $20: $60 credits/month, 3 concurrent. Per 1M output: gpt-oss:120b $0.60, glm-5.3 $4.40 (3P table) | Credits are metered at API-like rates, so it is not cheaper than DeepSeek/DeepInfra; free tier has no numeric allowance | official ollama.com/pricing (plans); model rates 3P (ollamatps.com/pricing) |
| Vercel AI Gateway | $5/month credit, ends at the first credit purchase; a payment method may be required (conflicting 3P) | $5/month is ~one day of Flash cost | 3P |
| Mistral free (Experiment) | Mistral publishes no numbers; the 1B tokens/month and "$10/month credits" lines are unverified legacy figures | cannot be sized; rig already holds it | 3P (aifreeapi.com, pricepertoken.com) |

### Flat plans that look attractive but do not fit an automated lane

| Plan | Numbers | Problem | Source |
|---|---|---|---|
| Alibaba Coding Plan (Pro) | Pro only: CNY 200/month (intl docs show $50 on 3P); 6,000 requests/5 h, 45,000/week, 90,000/month; models qwen3.7-plus, qwen3.6-plus, kimi-k2.5, glm-5, MiniMax-M2.5 | The official page says "Do not use the plan's API key for automated scripts, application backends, or other non-interactive scenarios"; violation can suspend the plan. Lite closed 2026-03-20. Registry entries `qwencloud_coding`/`qwencloud` should not be used for rooms | official help.aliyun.com/en/model-studio/coding-plan |
| Z.ai GLM Coding Plan | Lite $18, Pro $80, Max $168 (3P; official page says only "from $18"); credits per 5 h 2,000 / 12,000 / 28,000, per week 10,000 / 60,000 / 140,000; GLM-5.3 costs 1x off-peak, 3x at peak (Mon-Fri 14:00-18:00 UTC+8) | Usage Policy: plan "may only be used within officially supported tools and products"; a LiteLLM gateway is not one. Credit-to-call conversion not published (legacy plan: ~15-20 model calls per prompt) | official docs.z.ai/devpack/overview, /devpack/notice/usage-revision, /devpack/usage-policy (all read 2026-10-19) |
| Kimi Code, MiniMax M Plan | Kimi: 300-1,200 requests per 5 h (range, official overview via 3P), tiers ~$19-199; MiniMax M Plan: Go/Explore/Build at 1x/3x/7.5x with no absolute quota | No published numeric quota per tier; third-party-tool terms not read | 3P (kunavo.com, codingplan.org); official platform.minimax.io/docs/token-plan/intro |
| Fireworks Fire Pass | Experimental promo-code pass, personal agentic coding, "production use explicitly prohibited" (3P); currently Kimi K3 Fast | Promo only, no price, production use prohibited | 3P (usagepricing.com) |

## Recommendation: top 3

Per-token numbers below assume the 21M-input-tokens/day load above.

**1. Hetzner Inference API (free), Qwen3.8-27B.** Zero cost, 262k context, no daily token cap, a request limit
(10/min) far above the ~0.2/min average of 300 calls/day, and a stated no-content-storage policy. The rig scores this
model 69 (agentic 82.4, coding 55.6). Risks: Hetzner calls it experimental, not for production, free status can
end; one 3P tester measured 24-50 tokens/s (Qwen3.6, 21 Sep) down from 181 tokens/s in July, so p95 on a 70k
request may miss 60 s; tool calling is undocumented. It is worth a probe because the price is zero.

**2. DeepSeek direct, `deepseek-flash` (V4.1 Flash, rig 66) with `deepseek-v4-pro` as the hard-step model.** The only
candidate whose price, 1M context, tool calling and concurrency (2,500 / 500) are all on one official page.
About $1.5-3.3/day at off-peak, $3-6.7/day at peak for Flash. Both models default to thinking mode, so the code
lane should request non-thinking mode or p95 may suffer (page: "thinking is the default"). Privacy cost: China
hosting and training on inputs by default (3P reading of the policy); the rig already declined FreeInference for
the same reason, so this is the owner's call.

**3. DeepInfra, DeepSeek-V4-Flash / V4-Pro / Qwen3-Coder-480B.** The same DeepSeek models at lower per-token
prices ($0.09 / $0.018 / $0.18 for Flash, about $1.0-1.9/day) from a non-China operator, 200 concurrent requests,
1M context, and a card/prepay. Use it as the paid second source when Hetzner is throttled and when the owner does
not want code going to DeepSeek.

Not recommended yet: everything in the second and third tables, and Z.ai / Alibaba subscriptions (terms bar
unattended use). For reference the cheapest already-held route for the same DeepSeek V4.1 Flash model is
OpenRouter at $0.0344 in / $0.08 out per 1M (OpenRouter model page, read 2026-10-19; about $0.75/day at 0% cache),
if the OpenRouter credit balance is topped up; which provider serves it was not checked.

## What the owner must do

1. **Hetzner (rank 1).** Sign up at hetzner.com, create a token at experiments.hetzner.com, and note whether
   a card is demanded. The rig has **no registry entry** for it, so this is a two-step: (a) a rig task adds a
   registry entry (`class: openai_compatible`, `api_base: https://inference.hetzner.com/api/v1`, `access:
   free_tier`, `limits.rpm: 10`, model id `Qwen3.8-27B`; the env variable name is ours to choose, e.g.
   `HETZNER_INFERENCE_API_KEY`) and deploys it; (b) then paste the token in the panel's Providers page on that
   new row. Before enabling, run a tool-calling request and a 70k-token request through it.
2. **DeepSeek (rank 2).** Create an account at platform.deepseek.com, top up a small balance, create a key at
   platform.deepseek.com/api_keys and paste it in the Providers page on the existing **DeepSeek** row
   (`DEEPSEEK_API_KEY`). In the registry the row's own ceilings are `rpm 20` and `usd_day 0.25`: those are
   placeholders (their `source` says so) and would stop the lane at about 10% of a 300-call day; they need to
   be raised to about $3-7/day for Flash. Decide first whether private project code may go to a China-hosted,
   train-by-default service.
3. **DeepInfra (rank 3).** Create an account at deepinfra.com, add a card or prepay, create a key and paste it
   on the existing **DeepInfra** row (`DEEPINFRA_API_KEY`). Its registry ceilings are `rpm 20`, `our_day 200`,
   `usd_day 0.5` (also placeholders) and `model-catalog.json` policy has `deepinfra: false` under `paid`, so it
   stays off until switched on.

## Registry findings (found while reading, not fixed here)

- The `cerebras` entry is stale: its limits say 30 rpm / 60k tpm / 14.4k requests per day. The current
  rate-limits page lists a free trial of 5 RPM / 30K uncached TPM / 1M tokens per day and says there is
  "no permanently free tier"; the $5 credit needs a payment method. `access: free_tier` and
  `our_day: 2000` are therefore wrong for planning.
- No registry entry exists for Hetzner, OVHcloud AI Endpoints, Regolo, LongCat, Synthetic, AIHubMix or
  NanoGPT, so none of them can be added from the panel today.
- `qwencloud_coding` and `zai` (coding plan) carry no note that their terms bar unattended use; the Alibaba and
  Z.ai texts quoted above say so.

## Not verified

- **Latency (p95 under 60 s at 70k tokens) for every candidate.** No key, no probe. The only speed figure found is a
  3P Hetzner measurement of 24-50 tokens/s.
- **Tool calling** for Hetzner (page silent), DeepInfra, Z.ai, MiniMax, Kimi, Cerebras, OVH models other than the
  two listed with "Yes", and LongCat's endpoint (changelog claims it for the model, endpoint docs do not).
- **Hetzner card requirement** (3P sources conflict) and whether its limit is per key or per account.
- **DeepSeek**: minimum top-up, payment methods, and the actual privacy-policy text (read via 3P analyses, not the
  policy itself); whether the 5M free signup tokens exist today.
- **DeepInfra**: data policy, GLM-5.3 price (named on the page but not priced in the extract).
- **Z.ai pay-per-token and MiniMax pay-per-token**: context windows, rate limits, signup terms.
- **Cerebras** per-token price; **Kimi** rate-limit tiers; **Synthetic** credit-to-request conversion and
  concurrency; **NanoGPT** privacy claims; **LongCat** whether any free daily quota survives past the Preview.
- **ModelScope** official limits page (fetch returned no content); the 200 vs 500 per-model figure is disputed.
- Prices change often (DeepSeek, Z.ai and Ollama all changed plans in 2026-07 to 2026-08): re-read the
  linked page before paying.

## Sources (all read 2026-10-19)

Official: api-docs.deepseek.com/quick_start/pricing; api-docs.deepseek.com/quick_start/rate_limit;
docs.hetzner.com/general/company-and-policy/experiments/inference/; deepinfra.com/pricing;
docs.z.ai/guides/overview/pricing; docs.z.ai/devpack/overview; docs.z.ai/devpack/notice/usage-revision;
docs.z.ai/devpack/usage-policy; help.aliyun.com/en/model-studio/coding-plan;
platform.minimax.io/docs/guides/pricing-paygo; platform.minimax.io/docs/token-plan/intro;
platform.kimi.ai/docs/pricing/chat; longcat.chat/platform/docs/ChangeLog.html;
longcat.chat/platform/docs/; inference-docs.cerebras.ai/support/rate-limits; cerebras.ai/pricing;
aihubmix.com/models/free; regolo.ai/pricing; ovhcloud.com/en/public-cloud/ai-endpoints/catalog/;
synthetic.new/pricing; synthetic.new/rate-limits; ollama.com/pricing; nano-gpt.com/pricing;
openrouter.ai/deepseek/deepseek-v4.1-flash.

Third-party (leads only): agentdeals.dev/vendor/hetzner-inference-api; meetily.ai/llm-privacy/deepseek;
tensorfeed.ai/models/longcat-2-5-preview; ollamatps.com/pricing; kunavo.com/guides/kimi-code-pricing;
codingplan.org; cloudzero.com/blog/qwen-api-pricing; aimultiple.com/flat-rate-llm-api;
github.com/mvalentsev/awesome-free-ai-coding; mvalentsev.github.io/awesome-free-ai-coding (Vercel);
usagepricing.com (Fireworks Fire Pass); pricepertoken.com and aifreeapi.com (Mistral);
modelscope onboarding article on x.com/ModelScope2022.

Prior work: `docs/research/2026-10-01-free-providers-for-room-sized-requests.md` (ModelScope, FreeInference,
AIHubMix, Moonshot tier 0). This note does not repeat those except where a number changed.
