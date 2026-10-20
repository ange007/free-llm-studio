# Free providers for room-sized requests (2026-10-01)

Question (owner): which free services with adequate limits could help NIM and OpenRouter.
Requirement: OpenAI-compatible tool calling, ~70k-token requests, ~200 a day, models at AA Intelligence
Index ~34+ (GLM-5.x, Kimi K3, DeepSeek V4, Qwen3.8).

Result of a check against providers' own pages (third-party figures marked 3P): **no provider meets all of
it.** At 70k tokens a request, 200 a day is ~14M tokens a day; the binding limit everywhere is tokens per day,
not requests.

| Candidate | What it gives | Catch |
|---|---|---|
| ModelScope API-Inference | 2,000 calls/day total, ~500/model (3P); GLM-5.2, DeepSeek V4 Pro/Flash; OpenAI-compatible `api-inference.modelscope.cn/v1` | Alibaba Cloud binding / real-name verification; limits dynamic; 70k context, TPM and tools unverified |
| FreeInference | GLM-5.1 (200K), DeepSeek V4 Flash (1M) free | limits, tools and logging not documented; prompts may not be private (3P) |
| AIHubMix free catalog | GLM 5.1-5.3, Kimi K3; 1M tokens/day shared (~14 room calls) | $1 top-up unlocks the daily quota (3P) |
| Moonshot Kimi direct | Kimi K3, tier0 1.5M tokens/day (~21 room calls) | $1 minimum top-up |
| Z.ai GLM-4.7-Flash | free, 200K, tools documented | below the quality bar |
| Ollama Cloud | no logging; gpt-oss-120b, gemma4, nemotron-3-ultra on a free key (3P) | strong models not confirmed free |

Gone or not free: iFlow (shut 2026-04-17), Chutes (free retired 2026-03-15), Kluster (sunset 2026-06-09),
GitHub Models (retired 2026-07-30), Together ($5 minimum), Novita, Nebius. Tiny: SambaNova (200K tokens/day),
Scaleway and Alibaba Model Studio (1M tokens once), Hugging Face ($0.10/month).

Conclusion: more free supply exists only in small slices (ModelScope is the one large candidate, gated by
account). The larger lever is fewer tokens per call: prompt-cache hit rate and the room prefix
(rig-model-2026-09-30-more-capacity-from-the-providers-we-already-have, item 1), clean rounds (s4) and the
outline guard, since every provider limits tokens, not requests.
