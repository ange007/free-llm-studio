# Providers to add before 2026-12-08 (research 2026-11-05, read-only, web only)

Most facts come from aggregators (free-llm.com, klymentiev, pricepertoken); official pages are marked [OFF]. [?] = not verified.
Registry file itself was not opened (no python in this shell); "not-added" list taken from the brief.

## Headline
Budget: 5,000 calls x 30k in = 150M in/day (mostly cached) + ~5M out. NO free tier covers this: Cerebras trial 1M tokens/day,
Cloudflare 10k neurons/day (~0.3M gpt-oss tokens), ModelScope ~2,000 req/day (token cap [?]), Z.ai Flash concurrency-bound.
Free lanes are overflow (hundreds to ~2-4k calls/day). The bulk needs a cheap PAID route (~$8-10/day on a Flash-class model,
e.g. DeepSeek V4.1 Flash cache hit $0.006/M, miss $0.30, out $1.20 [OFF-ish: benchlm/morphllm]) or a subscription.

## Top 8 (rank: usefulness for the Qwen3.8 replacement + NIM independence)
1. deepseek (official, paid-cheap). V4.1 Flash $0.30/$0.006 cached/$1.20 out; V4-Pro $1.32/$0.044/$3.96; automatic caching. 5M-token signup
   grant is only third-party [?]. Tools: yes (V4). Context ~1M [?]. Est. ~$8/day at our load. Best quality/reliability; replaces NIM DeepSeek.
   Owner: platform.deepseek.com, sign up, top up (card/PayPal), create key.
2. zai_api (Z.ai). GLM-4.7-Flash, GLM-4.5-Flash, GLM-4.6V-Flash are $0 [OFF docs.z.ai pricing]; limit ~1 req/s [3rd-party], ~1000 req/day [?],
   one source: non-commercial carve-out [?]. Paid GLM-5.3-Flash $0.15/$0.03 cached/$0.50; GLM-5.3 $1.4/$0.26/$4.4. Tools: yes [?].
   Free Flash = weak-ish for agents; paid Flash = cheap bulk lane. Owner: z.ai API console, sign up, create key (zai = coding-plan endpoint, check which is which).
3. zenmux. Free rotating models: z-ai/glm-5.2-free, moonshotai/kimi-k2.7-code-free, stepfun/step-3.7-flash-free (one Medium tutorial) and
   Atria Dawn (524k ctx) on the live page [OFF zenmux.ai/models]; rate limits NOT published; "may change". Base https://zenmux.ai/api/v1.
   Only strong free coder models found on any gateway. Owner: zenmux.ai sign up, create API key (no card per tutorial [?]).
4. freeinference (freeinference.org, Harvard MadSys Lab). Free: GLM-5.3 Flash, DeepSeek V4 Flash, MiniMax M3, Qwen3.6 35B, 1M ctx on large ones.
   Quota unpublished (429 when hit); labelled "Not private"; meant for research/education - agent use not addressed [?]. Base https://freeinference.org/v1.
   Reduces NIM reliance for MiniMax M3/DeepSeek. Owner: email sign-up at freeinference.org, get key. Ask them about agent volume.
5. kilo (Kilo gateway). Free models rotate (Laguna S 2.1, Beam, Nemotron variants = NVIDIA trial, no NIM relief); anon 200 req/h per IP
   (~4,800/day) [OFF kilo.ai docs]; limits for keyed users not stated. Nemotron free = "trial use only". Owner: kilo.ai account, KILO_API_KEY.
6. modelscope (NOT in registry; new). 2,000 free calls/day, 500/model, Qwen3.8 27B, DeepSeek V4, GLM-5.x, MiniMax [3rd-party]; one source: 100k tokens/24h
   per key [?]. Needs Alibaba Cloud account, phone/real-name verification (often CN number) - may be impossible. Base https://api-inference.modelscope.cn/v1.
   Owner: modelscope.ai/.cn account, try verification, API token. Drop if phone blocks.
7. cerebras (trial). $5 credit, verified card required, expires 30 days; qwen-3.8-27b and gpt-oss-120b, 5 RPM, 30k uncached TPM, 1M tokens/day, ~64k ctx
   [OFF inference-docs.cerebras.ai rate-limits]. Same model as Hetzner head, very fast, but ~30 calls/day at 30k: a 30-day bridge only.
   No permanent free tier since 2026-07-16. Owner: cloud.cerebras.ai, add card, key. Cancel/watch expiry.
8. vertex (Google Cloud) $300 / 90 days for new accounts, card needed [dev.to/klymentiev]; ~$3.3/day, covers Gemini + (Vertex partner models: Kimi/GLM/DeepSeek/Qwen) [?].
   Since 2026-03-02 credit may not cover AI Studio Gemini API, Vertex ok. Alt: bedrock up to $200 credits (3rd-party). One-off, so a bridge. Owner: cloud.google.com/free, project, service-account key.

## Not recommended / could not make free
- opencode_zen: free models "only through OpenCode"; other clients need paid/Go [OFF opencode.ai/docs/zen]. Free list rotates, "limited time". Skip (we have Go).
- kimi/kimi_code: no free API tier, $1 min top-up; K3 $3/$0.30/$15; K3.1 Pro $2/$10 [cloudzero, benchlm]. K2 series closes to new users 2026-10-31.
- minimax: no standing free credit; M3 $0.30/$1.20; trial needs +86 phone [?]. Free M3 via freeinference/NIM instead.
- qwencloud / Alibaba Model Studio: 1M tokens per model, 90 days, Singapore only, payment info required; qwen3-coder, glm-5.1/5.2, deepseek-v4-flash removed from quota 2026-10-29 [OFF]. qwencloud_coding = $50/mo paid plan, no free.
- cline_pass: $9.99/mo paid (Kimi K3, GLM-5.3, DeepSeek V4.1 Flash). Cline's own free list rotates, needs Cline account [3rd-party]. Possible paid bulk lane.
- wafer: paid ($10/week pass or prepaid credits); "free" GLM-5.2/Kimi-K2.7 listing is stale [?]. wandb: promo credits only, expired for most. 
- Nebius $1/30d (card), Fireworks $1 one-off (10 RPM), Novita ~$0.50 [?] / $10 referral, SiliconFlow intl ~$1 (CN site free models need CN phone), HuggingFace $0.10/mo,
  together (min $5, no trial), deepinfra (none), xai (none), chutes (none), azure_openai ($200/30d, OpenAI models unconfirmed).
- poolside: Laguna M.1/XS.2/S 2.1 already free on OpenRouter (200 req/day [?]); direct free period unconfirmed [?].
- ollama: Ollama Cloud Free = small monthly starter, 1 concurrent, unclear since 2026-08-31 pricing change [conflicting sources].
- agnes, nararoute, tokenrouter, featherless: nothing reliable found [?].
- Cloudflare Workers AI (not in registry): 10k neurons/day free, resets 00:00 UTC, no card; gpt-oss-120b ~314k in / 147k out tokens/day; Kimi/GLM need paid plan [OFF]. Too small.

## Sources
- https://inference-docs.cerebras.ai/support/rate-limits  - https://docs.z.ai/guides/overview/pricing  - https://opencode.ai/docs/zen/
- https://kilo.ai/docs/gateway/models-and-providers  - https://zenmux.ai/models  - https://developers.cloudflare.com/workers-ai/platform/pricing/
- https://www.alibabacloud.com/help/en/model-studio/new-free-quota  - https://free-llm.com/  - https://klymentiev.com/blog/free-llm-api
- https://freeinferencing.com/provider/freeinference_org/  - https://www.morphllm.com/deepseek-api  - https://benchlm.ai/deepseek/api-pricing
- https://www.cloudzero.com/blog/kimi-api-pricing/  - https://github.com/ai-gateways/awesome-free-ai-providers  - https://docs.cline.bot/getting-started/clinepass
- https://www.freellms.org/providers/modelscope  - https://pricepertoken.com/endpoints/nebius/free  - https://docs.wafer.ai/serverless/setup
