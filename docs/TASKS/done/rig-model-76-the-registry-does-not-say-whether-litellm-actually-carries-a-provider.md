---
id: rig-model-76-the-registry-does-not-say-whether-litellm-actually-carries-a-provider
project: free-llm
source: measurement
severity: major
evidence:
  - "`docs/providers-registry.json` records for each of its 49 providers an `env`, a `prefix`, an `api_base`
    and an access class - and nothing at all about the one fact that decides whether the entry can work:
    whether LiteLLM, the thing this whole rig is built on, carries a native implementation for it or is
    merely being pointed at a URL with `openai/`. 27 of the entries were imported wholesale from a third
    party's catalogue (`rig/.providers-from-upstream.py`: 'base URLs and environment variable names taken
    from that catalogue'), so for those the question was never asked here at all."
  - "Measured 2026-09-14 by listing the provider modules in the LiteLLM actually installed on the gateway
    (`ls /root/.local/share/uv/tools/litellm/lib/python3.12/site-packages/litellm/llms` on LXC 104 - ~135
    modules) and cross-referencing every registry entry against it. Of 49: **22** carry a native prefix
    whose module is present; **13** are routed as generic `openai/` and no native module exists, which is
    correct and needs no change; **13** are routed as generic `openai/` while a native module plausibly
    exists; and **1** claims a native prefix for which there is no module of that name at all."
  - "The one with no module is `opencode`, prefix `opencode_go/`, and it turns out to be **deliberate, not
    broken** - which is itself the finding. `devtools-stacks/litellm/provider-audit` already carries a
    `KNOWN_PREFIXES` set containing `opencode_go/` and `opencode_zen/` under the comment 'Ours, not
    LiteLLM's: the subscription lanes are configured through `api_base` and behave like an OpenAI-compatible
    endpoint with a purse in front of it.' The live config agrees: every OpenCode model block reads
    `model: openai/<name>` with `api_base: https://opencode.ai/zen/go/v1`. So the *route* is ordinary
    generic `openai/` and works; only the registry's `prefix` field describes something that was never a
    LiteLLM prefix. The registry and the config disagree, and nothing broke because nothing routes off the
    registry's prefix - which is exactly why it drifted unnoticed."
  - "**The check this task wants already exists and is frozen.** `provider-audit`'s docstring lists 'the
    prefix is one LiteLLM knows' as one of its four checks, and it implements it against that hardcoded
    `KNOWN_PREFIXES` literal - whose own comment dates it: 'LiteLLM's own prefixes, **as of 1.79**. A prefix
    outside this list is not necessarily wrong - LiteLLM adds providers constantly - but it is worth a
    question rather than a silent route.' The gateway now runs a far newer LiteLLM (the installed tree has
    ~135 provider modules against the 29 names in that literal). A frozen snapshot cannot distinguish 'no
    such provider' from 'a provider added since 1.79', which is precisely why `chatgpt` never surfaced, and
    it asks nothing at all in the other direction - whether we ride generic where a native implementation
    exists."
  - "The thirteen routed generically while a native module appears to exist: `openai_codex`→`chatgpt`,
    `wandb`→`wandb`, `novita`→`novita`, `minimax`→`minimax`, `zai`→`zai`, `lmstudio`→`lm_studio`,
    `featherless`→`featherless_ai`, `vercel`→`vercel_ai_gateway`, `ollama_cloud`→`ollama`,
    `kimi`+`kimi_code`→`moonshot`, `qwencloud`+`qwencloud_coding`→`dashscope`. The last two pairs are
    brand-to-vendor guesses (Kimi is Moonshot's model line; DashScope is Alibaba's Qwen service) and are
    listed as hypotheses to confirm, not as findings."
  - "`openai_codex` is the case that proves the cost of not recording this. Its registry entry routes
    `openai/` at `https://chatgpt.com/backend-api/codex`, and on that basis `rig-panel-75` was first written
    to conclude that using a ChatGPT plan would need the Codex CLI installed plus a token bridge this rig
    would have to build and maintain. The installed LiteLLM has had a native `chatgpt/` provider with its
    own device-code `authenticator.py` the whole time. One unrecorded fact produced a wrong architectural
    conclusion about a whole class of work."
  - "Why native is not cosmetic: a native provider carries that vendor's request and response
    transformation, its tool-call encoding, its token and cost accounting, and - as `github_copilot` and
    `chatgpt` show - sometimes its authentication as well. Generic `openai/` gets none of that. This rig has
    already spent measurements on exactly those failure modes: malformed tool calls that rooms lost steps
    to (`rig-model-13`'s spend attribution, the `nudge_lost_call` path in the bridge), context windows
    misread against a chain (`rig-model-67`, `rig-model-68`), and prices that must never be assumed
    (`[[llm-price-sources]]`)."
acceptance: "every provider in `docs/providers-registry.json` carries a recorded, derived route - one of
  `from_litellm` (LiteLLM has a native implementation and we use it), `custom` (deliberately generic
  `openai/` + base URL, because LiteLLM has none) or `unsupported` (we claim a prefix LiteLLM does not
  have) - and that value is produced by asking the **installed** LiteLLM (`litellm.provider_list` /
  `LlmProviders`) on the gateway rather than by reading documentation or a third party's catalogue, so it
  can be re-derived after every upgrade. The thirteen generic-but-native entries are each either switched to
  the native prefix with a measured request proving the lane still answers, or left generic with a recorded
  one-line reason; `opencode`'s `opencode_go/` is resolved to one of the three values on evidence. And a
  scheduled check reports provider names present in LiteLLM's model map but absent from the registry,
  filtered to text-serving providers and validated rather than imported - proven by one run whose shortlist
  contains no `vertex_ai-*` sub-route, no speech-or-image-only provider, and not the upstream map's own junk
  entry."
generated_by: measurement
---

# The registry answers "what do I paste" and never "can LiteLLM actually reach this"

Every field in the provider registry is about the operator: which environment variable, which base URL,
what it costs, whether it is free. Nothing in it is about the gateway's own capability - and since the rig
*is* LiteLLM, that is the field that decides whether a row is capacity or fiction. 27 of the 49 rows came
from somebody else's launcher catalogue, so for most of the registry the question has never been asked
against our own installation even once.

Asked now, it splits cleanly four ways, and only one of the four groups needs no work:

| group | count | what it means |
|---|---|---|
| native prefix, module present | 22 | working as intended; record it and move on |
| generic `openai/`, no native module | 13 | correct: generic is the right route, record *why* |
| generic `openai/`, native module exists | 13 | routing around an implementation we already have |
| native prefix, no module of that name | 1 | `opencode` - a deliberate local alias; the registry's field is wrong, the route is not |

All thirteen in the third group are `installed: false` - we hold no key for any of them - so correcting
their rows touches no live traffic. Only seven providers are installed at all (`google`, `groq`, `mistral`,
`nvidia_nim`, `ollama`, `opencode`, `openrouter`), and the single installed provider in this audit is
`opencode`, whose live config is already right.

## Do the recording before the switching

The switching is the tempting half and the wrong place to start. The 13 in group three are not
automatically wrong - a generic route that has been answering for weeks is evidence of something, and
LiteLLM's native module for a vendor can be narrower than its OpenAI-compatible endpoint (fewer models
mapped, a different default base URL, an auth shape that wants a value we do not hold). So the deliverable
is first a **derived field, computed from the installed package**, and only then a per-provider decision
with a real request behind it. A registry that records "we chose generic here, and here is the reason" is
worth more than one where thirteen rows were flipped and two of them quietly stopped answering.

Derivation has to run where LiteLLM is installed - LXC 104 - and must read the package, not a document:
`litellm.provider_list` (or `LlmProviders`) is the authoritative list for the version actually running, and
it will change under upgrades. The directory listing used as this task's evidence is a good first
approximation and not the answer: a module directory is not proof of an enum member, and an enum member
need not have its own directory.

**And it is a repair of `provider-audit`, not a new tool.** That tool already owns this question; what it
lacks is a live source and the reverse direction. Three changes, in its own idiom:

1. `KNOWN_PREFIXES` stops being a literal and becomes `litellm.provider_list` read from the installed
   package, with the deliberate local aliases (`opencode_go/`, `opencode_zen/`) kept in a *separate*,
   explicitly named set so the distinction the current comment makes in prose survives in the code. If
   `import litellm` fails, the tool must say so and keep its frozen list as a fallback rather than pass
   everything silently - an audit that cannot audit has to be loud about it.
2. A second check in the other direction: a provider routed as generic `openai/` while LiteLLM carries a
   native implementation for it is reported as a question, not a fault - with the native name, so the
   decision can be made with a key in hand.
3. The registry's `prefix` is compared against what `config.yaml` actually routes, because `opencode` shows
   the two can disagree for months without a symptom.

## The same question in the other direction: what LiteLLM carries that we have never heard of

Asked with the same machine source rather than the documentation page, because the page is prose and lags
the package. LiteLLM's own `model_prices_and_context_window.json` (2 395 003 bytes, fetched 2026-09-14;
the proxy's `/get/litellm_model_cost_map` answers **404** on our running version, so the raw file - or the
copy shipped inside the installed package - is the route) carries **3 923 models across 130 distinct
`litellm_provider` values**. Against our 49, **103 are absent**, and the number is far less alarming than it
looks once it is split by what the models actually are:

| bucket | count | what it is |
|---|---|---|
| sub-routes of providers we already carry | 17 | `bedrock_converse`, `bedrock_mantle`, and fifteen `vertex_ai-*_models` variants |
| no text models at all | 32 | speech, image, video, embeddings, search tools - `deepgram`, `fal_ai`, `stability`, `elevenlabs`, `voyage`, `tavily`, `serper`… |
| genuine text providers we do not have | **54** | the only bucket worth a decision |

And a chunk of that 54 is this task's own naming problem seen from the other side - the same vendors we
already carry, under LiteLLM's name rather than ours: `chatgpt` (14 text models - the native ChatGPT
provider `rig-panel-75` needs), `moonshot` (24, our `kimi`), `dashscope` (41) and `qwen_ai_platform` (41,
our `qwencloud`), `vercel_ai_gateway` (95, our `vercel`), `featherless_ai` (2, our `featherless`),
`cohere_chat` (7, a sub-route of our `cohere`), plus legacy completion routes (`text-completion-openai`,
`azure_text`, `text-completion-codestral`). Resolving the thirteen rows in group three above removes most
of this apparent gap without adding a single provider.

What remains after that is a genuine shortlist of text providers nobody here has ever evaluated -
`perplexity`, `hyperbolic`, `nscale`, `scaleway`, `ovhcloud`, `lambda_ai`, `gmi`, `baseten`, `anyscale`,
`volcengine`, `gradient_ai`, `friendliai`, `publicai`, `crusoe` and similar - and the question for each is
not "is it in LiteLLM" (it is) but "does it have an allowance we can actually use", which is the rig's
existing `access`/`access_source` discipline and must not be guessed.

**The deliverable here is a diff, not an import.** Bulk-adding 54 rows we hold no keys for would fill the
providers page with things that cannot answer, and the map is not clean enough to trust blindly - one of
its `litellm_provider` values is literally the string `one of https://docs.litellm.ai/docs/providers`, an
upstream data bug that would become a provider row in any unvalidated import. What is worth having is a
scheduled check, in the same shape as this rig's other watchers: compare the map's provider list against
the registry, and report **newly appeared** names. That is the part that pays off over time - new free
capacity shows up in that file when it is added upstream, and today nothing here would notice.

## What this unblocks

`rig-panel-75` (the sign-in tool for `github_copilot` and `chatgpt`) depends on `openai_codex`'s row being
corrected to the native `chatgpt` provider first - otherwise the panel would sign an account in to a
provider the gateway never routes to. That is the immediate consumer; the rest of the registry benefits by
stopping the next architectural decision from being made on an unverified inherited row.
