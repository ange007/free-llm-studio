---
id: rig-model-04-provider-candidates-2026-09-14
project: free-llm
source: research
related: rig-model-04-more-free-capacity
generated_by: research
proposed_on: 2026-09-14
severity: minor
---

# Provider candidates for rig-model-04, checked against each provider's own docs

This is the research deliverable for `docs/TASKS/rig-model-04-more-free-capacity.md`: a shortlist of new
free providers, each checked today (2026-09-14) against the provider's **own** documentation rather than
taken on `free-claude-code`'s word. No config was edited, no key was obtained, nothing was signed up for.

**What I found first, before the shortlist**: `docs/providers-registry.json` (v4) already carries almost
every provider `free-claude-code` wires — 40+ entries, most correctly tagged `usage_based`/`subscription`/
`unknown` rather than free. So the open question isn't "what does free-claude-code have that we don't" (the
registry already answers that); it's "of the providers already sitting in the registry as candidates, which
ones actually check out as free-with-tools today, and is there anything real outside free-claude-code's list
at all." That's what this file answers, plus one correction to the task's own existing ranking.

I also pulled `free-claude-code`'s provider catalog directly
(`src/free_claude_code/config/provider_catalog.py`) to confirm what it does and doesn't know: it is a table
of env-var names and base URLs with **zero free-tier or rate-limit annotations of any kind** — the task
document's own characterization ("a model list and a fallback chain, no measurement") checks out. Every
number below came from the provider's own docs or, where marked, a cross-check of several third-party
trackers where the primary docs page wouldn't render for the fetch tool.

## Correction to the task's existing #1 pick: Cerebras is not a card-free tier

The task file (and `providers-registry.json`'s `cerebras` entry) describes Cerebras as "a free tier" with
30 rpm / 60k tpm / 14.4k requests a day, and ranks it first to add. Fetched directly today
(`inference-docs.cerebras.ai/support/rate-limits`): the tier is called **Free Trial**, it requires **a
verified payment method** before Playground or API access activates at all, and what it grants is **$5 in
credit that expires 30 days after it's granted** — "there is no permanently free tier." The actual rate
numbers on that tier are also different from what's recorded: 5 rpm, 30k tpm uncached / 90k total, 1M tokens
a day. An independent web search corroborates the change: "Cerebras used to lead with 1 million tokens a day
but became a card-required trial in July 2026." This matches what the task's own field note already found
(our `CEREBRAS_API_KEY` answers 402 on every model until billing is enabled) — it just didn't draw the
conclusion that the *tier itself* changed shape, not just our account. **Recommendation: re-tag Cerebras
next to `nebius`/`wandb` as a time-boxed credit reserve (`paid_fallback_only`), not top-of-list supply.**
Source: https://inference-docs.cerebras.ai/support/rate-limits (fetched 2026-09-14).

## Shortlist, ranked

### 1. Cohere (trial key) — small, but a genuinely free and independently-confirmed quota

| | |
|---|---|
| Base URL / shape | `https://api.cohere.ai/compatibility/v1` — OpenAI-compatible completions endpoint (also has a native Chat API) |
| Free tier confirmed? | Yes, on Cohere's own docs: a Trial key is issued automatically on signup, "no credit card needed," full model/endpoint access, rate-limited rather than billed |
| Tool calling confirmed? | Yes — Cohere's own tool-use docs describe the Command family as having "built-in tool use capabilities such as function calling, multi-step reasoning, and citation generation," and independent sources confirm trial keys get the same tool-use access as production keys (only the call volume differs) |
| Useful models | Command A (111B), Command R+, Command R, Command R7B — mid-size, agentic-capable |
| Env var(s) | `COHERE_API_KEY` (already the name in `providers-registry.json`) |
| Signup | dashboard.cohere.com, sign in with email or Google/GitHub — no payment method requested |
| Rate limits (documented) | Chat endpoint: 20 requests/minute; account-wide: **1,000 API calls/month** total across all endpoints |
| Fit for this rig | Small — 1,000/month is roughly 33/day, nowhere near NIM's volume — so it's a `review`/`critic`/spot-check addition, not a lane head. Its value here is the same as Cerebras/SambaNova's stated value: an *independent* quota that cannot 429 in sympathy with NIM, Mistral or OpenRouter. Already `installed: false` in the registry, so this is a real gap, not a duplicate. |
| Sources | https://docs.cohere.com/docs/rate-limits, https://docs.cohere.com/docs/tool-use-overview (both fetched 2026-09-14) |

### 2. Cloudflare Workers AI — an allowance on a different clock, with a documented tool-calling model

| | |
|---|---|
| Base URL / shape | `https://api.cloudflare.com/client/v4/accounts/<account_id>/ai/run/<model>` — Cloudflare's own REST shape, not plain OpenAI-compatible chat/completions (LiteLLM has a native `cloudflare/` integration for this reason) |
| Free tier confirmed? | Yes — Cloudflare's own pricing docs: **10,000 Neurons/day** at no charge, available on both the Free and Paid Workers plans. Neuron cost varies by model (a small model like Llama 3.2 1B is far cheaper per call than a 70B+ model), so the *request* count this buys is not fixed — it could be a few dozen calls on a big model or thousands on a small one. Whether a card is required to activate the free allowance specifically wasn't stated on the page I could fetch; several third-party trackers say no card is needed for the Neurons free daily grant (separate from any premium/BYOK models that do require billing) |
| Tool calling confirmed? | Yes, on Cloudflare's own function-calling docs — they document embedded and traditional function calling and name `@hf/nousresearch/hermes-2-pro-mistral-7b` explicitly as a function-calling-tuned model in their catalogue. Their model catalogue marks other models with a "function calling" property; which of the larger models (Llama 3.3 70B, gpt-oss-120b, both mentioned as available) carry that flag needs a one-time check against the live catalogue when a key exists |
| Useful models | Hermes-2-Pro-Mistral-7B (tool calling confirmed), Llama 3.3 70B, gpt-oss-120b — a spread from `fast`/`bulk`-sized to something closer to `code`/`review`-sized |
| Env var(s) | `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` — **note**: `providers-registry.json`'s existing `cloudflare` entry currently records the first var as `CLOUDFLARE_API_KEY`, but both Cloudflare's own auth convention and `free-claude-code`'s own catalog (`config/provider_catalog.py`) use `CLOUDFLARE_API_TOKEN`. Worth fixing when this entry is wired up — a scoped API *token*, not the legacy global API *key*, is also what Cloudflare's docs recommend for anything programmatic |
| Signup | dash.cloudflare.com → sign up (email, no payment method for the base account) → Workers & Pages → AI → create an API token scoped to Workers AI, and copy the account ID shown on the dashboard's right sidebar |
| Rate limits (documented) | 10,000 Neurons/day; no separate rpm/tpm figure published in what I could fetch — worth pacing conservatively (as the registry already does with `our_day: 5000`) until measured |
| Fit for this rig | This is the task's own stated rationale for Cloudflare — "a free daily allowance that resets on its own clock" — and today's research confirms both the allowance and a real tool-calling model exist. Best independent-clock candidate on the list. |
| Sources | https://developers.cloudflare.com/workers-ai/platform/pricing/, https://developers.cloudflare.com/workers-ai/function-calling/ (both fetched 2026-09-14) |

### 3. SambaNova — unresolved, contradicts the task's own 2026-09-08 finding; needs a person, not another fetch

| | |
|---|---|
| Base URL / shape | `https://api.sambanova.ai/v1` — OpenAI-compatible |
| Free tier confirmed? | **Conflicting.** The task file's own dated note (2026-09-08) says the free-developer-tier docs page 404s and `cloud.sambanova.ai/plans/pricing` shows only per-token pricing — and my own fetch of that same pricing page today shows the same thing: a token-price table, no free-tier language anywhere on it. But a web search today turns up several trackers claiming SambaNova still runs "a permanent Free tier at $0/month... no credit card required," ~20 rpm, access to the full model catalogue including a free Llama 3.1 405B. These are SEO/aggregator sites, not SambaNova's own docs, and I could not get SambaNova's own quickstart/rate-limit page to render enough content to settle it either way (it link-farms out to a Mintlify doc index). |
| Tool calling | Not established either way from what rendered |
| Recommendation | Don't trust either the task's six-day-old negative or today's aggregator-sourced positive. The fastest way to settle it, per the task's own W&B note ("one key and one probe would settle it"), is the same here: sign up at cloud.sambanova.ai (not the old pricing-page link) and see what the signup flow itself offers before any card is entered — if it asks for a card before returning a usable key, it's a credit reserve like Cerebras now is, not free capacity. |
| Sources | https://cloud.sambanova.ai/plans/pricing (fetched 2026-09-14, no free-tier text present), web search of SambaNova's current plan pages (fetched 2026-09-14, contradicts the above) |

### 4. ModelScope API-Inference — real, free, tool-capable, and outside `free-claude-code`'s list entirely — but has real signup friction

Not in `free-claude-code`'s catalog and not in `providers-registry.json` at all — this is the independent
find the task asked for.

| | |
|---|---|
| Base URL / shape | `https://api-inference.modelscope.cn/v1` — OpenAI SDK-compatible |
| Free tier confirmed? | Genuinely free: **2,000 API-Inference calls/day** per registered user, aggregated across all models, with a per-model sub-cap (documented as dynamically adjusted, reported between ~200 and ~500 calls/model/day depending on source and model). Resets every 24h, no rollover, 429 on overrun rather than a bill. |
| Tool calling confirmed? | Documented as supporting function calling, vision, and streaming through the API-Inference layer; not independently verified against a single named model's own page today |
| Useful models | ModelScope hosts the open-weight Qwen/DeepSeek/etc. lineage directly from Alibaba's own model hub — likely overlap with models already served elsewhere (NIM, OpenRouter), so its value here is the independent quota, not new model coverage |
| Env var(s) | Not in our registry yet — would need a new one, e.g. `MODELSCOPE_API_KEY` |
| Signup | modelscope.ai → account settings → "Bind Alibaba Cloud" → sign in with an existing Alibaba Cloud account or create one with Google/GitHub, then the account requires **real-name/phone verification** to activate the key — in practice this commonly means a Chinese phone number, which is real friction for a non-Chinese team and the reason this ranks below the other three despite being technically free |
| Rate limits (documented) | 2,000 calls/day aggregate; ~200-500/model/day |
| Sources | web search aggregating ModelScope's own onboarding guide and several third-party trackers (fetched 2026-09-14) — ModelScope's own docs page (`modelscope.cn/docs/model-service/API-Inference/intro`) returned no renderable content to the fetch tool, so treat the numbers above as needing a direct re-check by whoever can read the Chinese-language docs or already holds an Alibaba Cloud login |

### Also checked, and ruled out or deprioritized

- **GitHub Models** — looked promising independently (an official, free, OpenAI-compatible endpoint tied
  to a GitHub account rather than a card) and is *not* in `free-claude-code`'s catalog, but GitHub's own
  docs, fetched today, say plainly: **"GitHub Models has been fully retired" as of July 30, 2026** — "the
  playground, model catalog, inference API, and BYOK are no longer available to any customer." Some older
  blog posts still recommend it; they're stale. Ruled out.
- **AI21 Labs (Jamba)** — a real signup-time grant ($10 credit, ~3 months, no card at signup per several
  trackers) with an OpenAI-compatible endpoint (`api.ai21.com/studio/v1`) and Jamba's long-context models,
  but it is credit-shaped and time-boxed like Nebius/W&B, not a standing free tier, and I could not get
  AI21's own tool-calling docs page to load to confirm function-calling support on Jamba directly (404 on
  the URL guessed from their docs structure). Same bucket as Nebius/W&B: a reserve worth having once the
  free tiers above are measured, not a priority.
- **Hugging Face Inference Providers** — already in the registry and already correctly described there. Own
  docs fetched today confirm it's not worth ranking higher: **$0.10/month** for a free account (subject to
  change), $2/month for PRO. That's a handful of small requests, not capacity.

## Summary for the person deciding what to sign up for

1. **Cohere** — sign up now, no card, confirmed tool calling, small but free and independent. Lowest-effort
   win on this list.
2. **Cloudflare Workers AI** — sign up now, confirmed free allowance and a confirmed tool-calling model;
   fix the `CLOUDFLARE_API_KEY` → `CLOUDFLARE_API_TOKEN` naming mismatch in `providers-registry.json` when
   wiring it in.
3. **SambaNova** — worth five minutes at the signup page specifically to see whether a card is asked for
   before anything else; don't trust either the 2026-09-08 negative or today's aggregator-sourced positive
   without seeing the signup flow with your own eyes.
4. **ModelScope** — only worth it if someone already has, or is willing to get, an Alibaba Cloud login with
   phone verification; the quota itself (2,000/day) is bigger than Cohere's.
5. **Cerebras** — not a new-supply candidate anymore; re-tag it as a credit reserve, same shelf as
   Nebius/W&B, per the correction above.

None of these were signed up for, no key was obtained, and no config file was edited — this is the research
step the task calls for before "one provider at a time... key in `/etc/litellm/.env`."

## Closed 2026-10-13 (triage): merged into rig-model-04-more-free-capacity

Every requirement and acceptance item was carried to the target under `## Merged from rig-model-04-provider-candidates-2026-09-14.md (2026-10-13)`.
