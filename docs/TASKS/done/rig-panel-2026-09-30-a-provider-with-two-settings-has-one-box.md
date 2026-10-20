---
id: rig-panel-2026-09-30-a-provider-with-two-settings-has-one-box
project: free-llm
source: owner
severity: minor
evidence:
  - "Owner, 2026-09-30: 'how do I add Cloudflare Workers AI if the provider settings have only one field?'"
  - "docs/providers-registry.json: cloudflare lists env [CLOUDFLARE_API_KEY, CLOUDFLARE_ACCOUNT_ID]; it is the only
    provider with more than one. rigcore/panel/providers.py accepts exactly one `secret_enc` per save and has no
    place for a second, non-secret value."
acceptance: "(1) the provider form renders one input per registry `env` name; a name that is not a secret (an
  account id, a region) is a plain text field sent in clear, a secret goes through the existing browser
  encryption; which is which comes from the registry (add `env_plain: [CLOUDFLARE_ACCOUNT_ID]`), not from the
  name; (2) the gateway writes each value to its own env name in /etc/litellm/.env and the provider's route
  check runs only when every required name is set, saying which one is missing otherwise; (3) Cloudflare
  added this way answers a tool-call probe on one Workers AI model; (4) tests for the form, the save and the
  missing-name message. PART A, extended 2026-09-30: (5) after Save the page shows the status at once and keeps
  it current without a reload - saved, picked up by the gateway, route check, result (ok / the missing name /
  the provider's own error text with no secret in it) - and any failure stays visible on the provider's row,
  not only in a log. PART B, Cloudflare Workers AI: (6) the basket is named by hand in the catalogue from the
  registry, tool-capable models only, and the existing tool-call probe decides which reach lanes; (7) the
  10,000 neurons a day are modelled as the basket's allowance - read from GraphQL when the token may, else
  estimated from our own spend log and marked as an estimate - and published as used/left/reset in usage.json
  so the planner treats a spent allowance as spent; (8) the basket can never lead a room lane and serves only
  small one-shot lanes, through the existing policy numbers (`provider_request_cap`, `capacity`), not a
  special case."
generated_by: owner
proposed_on: 2026-09-30
---

# A provider with two settings has one box

Cloudflare needs an API token (secret) and an account id (not secret). The panel can store only the first.
Until this is done, the operator writes the account id to the gateway by hand.

## Outcome

Done in the repo on branch `worktree-agent-aa6e3c721c8188a11`; not yet installed (the operator deploys).

**A.** `docs/providers-registry.json` gets `env_plain` (cloudflare: `CLOUDFLARE_ACCOUNT_ID`). The form renders
one box per `env` name (text for plain, password for secrets); the panel accepts `plain` and `secrets_enc`
(`secret_enc` still works and files under the first secret name). `provider-apply` writes each value to its own
name with one backup, then asks for a route check only when every `env` name is set, else it names the missing
ones. The provider's error text goes through `scrub()`, which replaces every `.env` value of 8+ characters.
`GET /api/dash/provider-status?request=<name>` reports saved / picked_up / done (and `stalled` after 10 min),
the page polls it every 3 s, and `dash_providers` puts the newest answer on the row (`last_result`, a red pill
in the header when it is a failure).

**B.** Cloudflare is routed through the OpenAI-compatible endpoint (the operator's tool call worked there), not
LiteLLM's `cloudflare/` route: `prefix: openai/`, `api_base: os.environ/CLOUDFLARE_API_BASE`, and
`provider-apply` derives that variable from the account id (`env_derived`). The registry names the 18
tool-capable models (of 31) with context and neuron rates (`USD price / 0.000011`, which reproduces the
operator's figures exactly); `provider-discover` writes them as the basket - also under `--all --merge`, so the
weekly refresh keeps them. `cloudflare-watch` (10-minute timer) writes `cloudflare-credits.json`;
`model-usage-json` publishes a `daily allowance` row; `model-plan` plans under 10% left as spent (zero
capacity, never a head), the same consequence as a spent purse. `rig/.cloudflare-basket-limits.py` sets
`provider_request_cap.cloudflare: 6000` and `capacity.cloudflare: 100`: `over_request_cap()` then removes the
basket from every 70k-token room lane and admits fast/bulk (6000).

Measured: live `providers.yaml` held `cloudflare` cap 5000 and capacity 10000 (the panel's registry defaults),
so at 5000 no tier could use it; the `neurons` field of a real answer (3.318 for 127 in / 37 out on
gpt-oss-20b) equals tokens x the registry rates, so the estimate is exact for our own traffic. Direct tool
calls (2 of the 3 allowed probes; 1 was the model listing): `gpt-oss-20b` 1.1 s and `glm-4.7-flash` 1.9 s both
returned `get_weather {"city": "Paris"}`.

Tests: `tests/test_provider_fields.py` (28) and `tests/tier3/test_provider_fields_rendering.py` (6). Run on 109
slot `provider-fields`: tier 1 pytest 1516 passed / 4 skipped, node 28 passed; tier 2 rc 0; tier 3 56 passed /
2 skipped.

Not exercised live: a real Save through the panel, the GraphQL reader (the field names in `cloudflare-watch`
are the documented ones and unconfirmed - the token lacks Analytics: Read, so the estimate is what runs), and
the gateway's tool probe on the Cloudflare rows (it needs the basket installed first).

Found on the way, filed separately: `rig-model-2026-09-30-provider-request-cap-means-two-things` - the panel
offers `provider_request_cap` as requests a day, the planner reads it as the largest request in tokens.
