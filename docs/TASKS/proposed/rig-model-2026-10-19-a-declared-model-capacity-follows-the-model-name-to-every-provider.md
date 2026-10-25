---
id: rig-model-2026-10-19-a-declared-model-capacity-follows-the-model-name-to-every-provider
project: free-llm-studio
source: measurement
severity: minor
depends_on: []
evidence:
  - "providers.yaml `model_capacity` on LXC 104, 2026-10-19: bare numbers written for the opencode-go subscription's own monthly counts
    (`kimi-k2.6: 191`, `kimi-k2.7-code: 225`, `minimax-m2.7: 566`, `deepseek-v4-flash: 5271`, `qwen3.7-plus: 720`, `mimo-v2.5-pro: 543`,
    `gpt-5.6-luna: 341`, `grok-4.5: 20`, `qwen3.8-max: 27`). `limits.capacity_for` matches a bare pattern by substring on every provider;
    only `{value, providers}` is scoped (`kimi-k3` is, since 2026-09-29)."
  - "`model-plan --check` pool rows, same day: nim `moonshotai/kimi-k2.6` capacity 191 against nim's own 57,600; llm7 and cloudflare copies of
    kimi-k2.6 191, of kimi-k2.7-code 225; llm7 minimax-m2.7 566. A provider's copy of a model plans at another provider's subscription count."
  - "Effect today is nil (the nim copy is denied for a 404, the others fail the request cap), but a model that comes back (kimi-k2.6 is rated 60.8 for
    coding) would plan at 191 a day, under the 300 a room lane needs to head, and be held out by a number that is not its own."
acceptance: "A `model_capacity` pattern that matches rows of more than one provider is reported by `model-plan --check` (as `unscoped_deny_spread`
  does for denies) naming the pattern and the providers; the opencode-go figures in providers.yaml carry `providers: [opencode-go]`; after
  that, `model-plan --check` shows no capacity of an opencode-go figure on a nim, llm7 or cloudflare row."
generated_by: measurement
proposed_on: 2026-10-19
priority: P3
estimate_h: 2
---

# A declared model capacity follows the model name to every provider

The scoped form exists and the 2026-09-29 fix used it once. The rest of the subscription figures are still bare, and nothing says so.
