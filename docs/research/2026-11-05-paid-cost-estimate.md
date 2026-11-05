# Paid-equivalent cost of the rig's free traffic (estimate, 2026-11-05)

## Measured volume (gateway spend log, LXC 104, last 14 days to 2026-11-05 17:41, status=success)
Source: "LiteLLM_SpendLogs"; cached = metadata.usage_object.prompt_tokens_details.cached_tokens (reported by the provider).
79,717 successful calls (5,694/day); 5,034 failed calls excluded (failed calls are not billed by most vendors).
Per day (millions of tokens): input 163.05 (cached 96.58 = 59%, uncached 66.48), output 4.29.

| lane (model_group, -fbN stripped) | calls/day | input M/day | cached M/day | output M/day |
|---|---|---|---|---|
| strong | 1934 | 64.40 | 41.45 | 1.444 |
| code | 2005 | 62.41 | 35.73 | 1.317 |
| reasoning | 368 | 12.16 | 9.02 | 0.278 |
| review | 457 | 10.05 | 4.07 | 0.249 |
| bulk | 268 | 7.17 | 3.83 | 0.085 |
| plan | 136 | 3.09 | 1.56 | 0.047 |
| lead / condense / other | ~600 | ~3.8 | ~0.9 | ~0.9 |

Per provider (input M/day, cached, output M/day), host-normalised: Hetzner 70.0 / 56.1 / 2.42 (43% of input, Qwen);
NVIDIA NIM 57.1 / 22.4 / 0.82; OpenRouter 18.7 / 6.5 / 0.53; opencode.ai go 6.1 / 4.9 / 0.10; Gemini API ~5.5 / 4.2 / 0.04;
Mistral 2.3 / 1.1 / 0.07; Vercel gateway 1.9 / 0.4 / 0.27; ollama.com, Copilot, ModelScope, others < 1 each.
Caveat: OpenRouter "code" shows 0 cached (provider does not report), so paid caching could be better than measured; NIM cache
figures are low for the same reason. Real cached share on a paid cache-capable vendor is likely >= 59%.

"Strong-type lanes" = strong + reasoning + plan (the ones Hetzner's free Qwen serves until 2026-12-08):
79.64 M input/day (52.03 cached, 27.61 uncached), 1.77 M output/day.

## Prices used (USD per 1M tokens; input miss / cached input / output)
- DeepSeek V4 Pro 1.32 / 0.044 / 3.96 peak; half off-peak. V4.1 Flash 0.30 / 0.006 / 1.20 peak. Peak = 01-04 and 06-10 UTC Mon-Fri.
  https://api-docs.deepseek.com/quick_start/pricing (official). "blend" = 20.8% of week peak, rest off-peak (x0.604), assuming uniform load.
- Qwen3.8 27B (Alibaba Cloud) 0.425 / 0.085 / 2.55; Qwen3.8 Max 2.00 / 0.25 / 6.00. https://www.mercatus-ai.com/blog/qwen-api-pricing
  (third-party summary of official, Sept 2026). Qwen3-Coder-Plus is being retired (no longer on Alibaba's page), so not used.
- GLM-5.3 (Z.ai) 1.40 / 0.26 / 4.40. https://www.maximem.ai/blog/glm-api-pricing-2026 ; docs https://docs.z.ai/guides/overview/pricing
- Kimi K2.7 Code 0.95 / 0.19 / 4.00; K3.1 Pro 2.00 / 0.20 / 10.00 (Moonshot). https://benchlm.ai/moonshot/api-pricing , https://oxyy.ai/blog/kimi-k2-and-moonshot-ai-api-pricing
- Mistral Medium 3.5 1.50 / 0.15 / 7.50; Codestral 0.30 / 0.03 / 0.90. https://benchlm.ai/mistral/api-pricing
- OpenRouter: Qwen3.8 27B hosts 0.15-0.45 in / 2.0-3.2 out, cache 0.032-0.225 (low end used = floor); GLM 5 0.60 / 0.12 / 1.92.
  https://www.mercatus-ai.com/blog/qwen-api-pricing , https://openrouter.ai/z-ai/glm-5

## Result (30 days = 30 x daily volume; ESTIMATE, USD/month)
| option | all lanes | strong+reasoning+plan only |
|---|---|---|
| DeepSeek V4 Pro, peak rate (upper) | 3,270 | 1,372 |
| DeepSeek V4 Pro, blended peak/off-peak | 1,975 | 829 |
| DeepSeek V4.1 Flash, peak | 770 | 322 |
| DeepSeek V4.1 Flash, blended | 465 | 194 |
| Qwen3.8 27B, Alibaba Cloud (same model Hetzner serves) | 1,422 | 620 |
| Qwen3.8 Max, Alibaba Cloud | 5,486 | 2,365 |
| GLM-5.3, Z.ai | 4,112 | 1,799 |
| Kimi K2.7 Code, Moonshot | 2,960 | 1,296 |
| Kimi K3.1 Pro, Moonshot | 5,856 | 2,499 |
| Mistral Medium 3.5 | 4,392 | 1,875 |
| Codestral | 801 | 343 |
| OpenRouter Qwen3.8 27B, cheapest host (floor) | 649 | 280 |
| OpenRouter GLM 5 | 1,792 | 787 |

## Notes and uncertainty
- Realistic band for a coding-agent-grade paid mix: about 1,000-4,000 USD/month for all lanes; 450-1,900 for strong-type only.
- Prices come mostly from third-party trackers (DeepSeek is official); re-check before any decision. Cache storage fees not modelled.
- Output includes reasoning tokens (billed as output). Cached share is as reported by free providers; paid caching rules differ.
- Volume is the free-tier pattern; paid pricing would change routing (fewer retries/fallbacks), so true volume may be lower.
- Hetzner's free Qwen ends 2026-12-08: its 70 M input/day (mostly strong/code) is the part that becomes paid first.
