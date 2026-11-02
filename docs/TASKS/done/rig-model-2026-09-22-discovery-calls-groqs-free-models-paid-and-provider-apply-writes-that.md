---
id: rig-model-2026-09-22-discovery-calls-groqs-free-models-paid-and-provider-apply-writes-that
project: free-llm-studio
source: measurement
severity: major
evidence:
  - "Measured 2026-09-22 on a clean container (CT 111 `gateway-next`, litellm 1.102.0, one free-tier
    GROQ_API_KEY). `provider-discover groq`, verbatim: `groq           8 of its models need paid requests -
    not enrolled (3 of 11 are reachable without paid requests)` and then `groq             3 models, 3 state
    a context length, 0 claim tools` - the three being `whisper-large-v3-turbo`, `whisper-large-v3`
    (audio in, transcript out) and `allam-2-7b` (4k window)."
  - "The same key, same minute, straight at Groq: `openai/gpt-oss-120b -> 200 0.457313`, `qwen/qwen3.8-27b
    -> 200 1.556714`, `openai/gpt-oss-20b -> 200 0.186483`. The models dropped as `need paid requests`
    answer on the free key. Groq's `/openai/v1/models` now carries a `pricing` object - its paid-tier list
    price - and `reachable_rows` (provider-discover:249) drops any row with a price above zero and no
    `usage_based_only` marker, although `groq` is in the policy's `free_providers`."
  - "`--write` replaces the basket (provider-discover:433 `models[basket] = rows`). In `install.sh` that
    turned the 11 Groq rows `model-catalog` had just written into those 3, and `model-bootstrap` built all
    six starter lanes from them: `code groq whisper-large-v3-turbo ordinary agent work, the default`.
    install.sh now uses `--merge`, as `model-refresh` already did, and model-bootstrap skips speech and
    classifier families - so the installer is fixed. **This path is not:** `provider-apply:444` still runs
    `/usr/local/bin/provider-discover %s --write` when a provider is added from the panel, so adding
    Groq from the panel on any gateway would replace a working basket with the same three rows."
acceptance:
  - "`provider-discover groq` on a free-tier key lists the chat models the key answers (gpt-oss-120b,
    gpt-oss-20b, qwen3.8-27b at least), measured by a call, not by the price field."
  - "`provider-apply` for groq on a host whose catalogue already holds the 11-row basket leaves
    gpt-oss-120b in it (either `--merge`, or `--write` that no longer drops free-tier rows)."
  - "A basket in `free_providers` whose listing carries a price is not emptied by that price alone; a
    provider that really does sell only paid models (a `usage_based_only: true` row) still is."
priority: P2
estimate_h: 2
triage: "provider-discover:418-431 `reachable_rows` has no free-basket check; provider-apply:575 still `--write` (full replace) (2026-10-13)"
status: done
outcome: "core/litellm/provider-discover:411-455 (free_account, reachable_rows with free=True) no longer drops a free-tier key's priced listing and still drops usage_based_only rows; first carried by dd86dc80 (core: the pinned free-llm-core). Triage 2026-11-02."
---

# Discovery calls Groq's free models paid, and `provider-apply` writes that

Groq's model listing started carrying `pricing`, which is the list price of its paid tier. The free
tier serves the same models, rate-limited. `provider-discover` reads any price above zero without a
`usage_based_only` marker as "needs paid requests", which is right for LLM7-style listings and wrong
here. With `--write` it then replaces the whole basket.

The installer no longer takes that path (`--merge`, 2026-09-22). The panel's `provider-apply` still does.

Where to look: `reachable_rows` in `devtools-stacks/litellm/provider-discover`. `free_basket(item)` is
already computed a few lines above and could decide whether a price on a free-listed provider is a gate
at all. The alternative is the `modalities` fields Groq now also lists: `output_modalities` of `speech`
or `transcription` is the reliable way to leave whisper and orpheus out, rather than the price.
