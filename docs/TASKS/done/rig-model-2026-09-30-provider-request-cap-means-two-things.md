---
id: rig-model-2026-09-30-provider-request-cap-means-two-things
project: free-llm
source: measurement
severity: major
evidence:
  - "model-plan: over_request_cap() and entry_request_cap() read policy `provider_request_cap.<provider>` as the
    largest single request in TOKENS (written onto the router as max_input_tokens); providers.yaml comments say
    so (`groq: 7000`, 'Groq refuses one request larger than the model's minute budget')."
  - "docs/providers-registry.json `caps.provider_request_cap` and the /providers form offer the same key as
    'requests/day (our ceiling)', min 10, defaulted from each provider's `limits.our_day`; provider-apply
    caps_write() stores whatever the panel sends."
  - "Live /etc/litellm/providers.yaml, 2026-09-30: `provider_request_cap` holds `cohere: 100` and
    `cloudflare: 5000`, both 'via the panel'. Read as tokens, 100 is below every tier's request_tokens
    (6000 to 128000), so cohere is over the cap for every lane; 5000 was below the smallest (fast/bulk, 6000)."
acceptance: "(1) one meaning per key: either the panel field is renamed and mapped to a policy key the planner
  reads as requests a day, or the form says 'largest request, tokens' and defaults from a documented token
  limit; (2) live providers.yaml no longer holds a panel-written value that contradicts the meaning (cohere,
  cloudflare checked by name); (3) a test that a value saved from the panel with its default reaches
  over_request_cap() as the meaning the form promised."
generated_by: agent
proposed_on: 2026-09-30
---

# `provider_request_cap` means two things

The panel writes requests a day into a key the planner reads as tokens per request. The Cloudflare change
worked around it for one provider (`rig/.cloudflare-basket-limits.py` sets 6000 on purpose and the registry's
`our_day` says so), but every other panel-added provider with a small `our_day` is at risk of being planned out
of every lane. `cohere: 100` on the gateway looks like one.

Not verified by a plan run: read from the code and the live policy only.

## Closed 2026-10-11

Fixed by 660f04e7 (archive) ('the panel no longer fills a tokens-a-request cap with a requests-a-day figure') and the registry text (providers-registry.json: the field is 'the largest single request, in tokens', not a number of requests a day). Verified live on 104 (read-only): /etc/litellm/providers.yaml provider_request_cap now holds only token figures (groq 7000, llm7 30000, cloudflare 6000); the contradicting cohere and sambanova values are gone; tests/test_provider_fields.py covers over_request_cap().
