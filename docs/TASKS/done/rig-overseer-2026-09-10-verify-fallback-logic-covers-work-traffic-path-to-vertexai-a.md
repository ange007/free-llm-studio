---
id: rig-overseer-2026-09-10-verify-fallback-logic-covers-work-traffic-path-to-vertexai-a
project: free-llm
source: rig-overseer
severity: major
evidence:
  - "Original (2026-09-10): 'FAULTS: VertexAIError 429 157 today', 'Block A: work 429 189', 'LANES: usable
    deployments are openrouter/inclusionai and gemini/gemini-3.1-flash-lite' - premise: work-purpose
    requests hit VertexAI, get a 429, and stop without falling back to a known-healthy deployment."
  - "Re-checked live, 2026-09-15 ~19:40 UTC. `ssh root@192.168.1.162 grep -in vertex /etc/litellm/config.yaml`
    (1183 lines) - zero matches. No `model_name` in the live router is backed by a `vertex_ai/*` model
    string, so there is no VertexAI deployment for any fallback chain to route *to* or *away from*."
  - "`/etc/litellm/providers-state.json`: `\"vertex\": {\"basket\": \"vertex\", \"key_present\": false,
    \"needs_key\": true, \"paid_on\": false, \"in_catalogue\": 0, \"calls\": 0, \"failed\": 0,
    \"last_error\": \"\", \"state\": \"not_added\"}` - zero calls, zero failures, not in the catalogue,
    never added. `providers-registry.json` still lists Google Vertex AI as a known provider *type*
    (id `vertex`, prefix `vertex_ai/`) but nothing in the live config instantiates it."
  - "This repo's own mirror agrees: `devtools-stacks/litellm/config.yaml` (git-tracked) has zero `vertex`
    matches, and `git log -S vertex -- devtools-stacks/litellm/config.yaml` returns no commits at all -
    VertexAI has no history in this file going back to the repo's first commit."
acceptance: "Superseded - see corrected finding below. The original acceptance (a work-purpose request that
  hits VertexAI 429 retries onto OpenRouter/Gemini-3.1 and succeeds) cannot be tested because there is no
  VertexAI deployment in the router to hit."
generated_by: rig-overseer
proposed_on: 2026-09-10
closed_on: 2026-09-15
---

# Verify fallback logic covers work-traffic path to VertexAI after rig-model-17 fix

**No longer reproducible.** Whatever received the 157 `VertexAIError 429` faults the 2026-09-10 digest
measured is not part of the live fleet today: `config.yaml` has no `vertex_ai/*` deployment anywhere (zero
matches for `vertex` in 1183 lines), and `providers-state.json` carries `vertex` as `state: "not_added"`,
`key_present: false`, `calls: 0`, `failed: 0`, `in_catalogue: 0`. VertexAI is a known provider *type* in
`providers-registry.json` (so the rig could add it in the future) but nothing instantiates it, and this
repo's tracked copy of `config.yaml` has never once mentioned `vertex` in its git history. There is no
fallback path to audit because there is no deployment at the head of it.

This is the companion check to
`rig-overseer-2026-09-10-add-work-purpose-lane-to-model-guard-so-63-failure-rate-trig.md`, which found the
same day's "work" framing was itself a category error (a caller-identity bucket, not a routing lane). Both
halves of the 2026-09-10 digest entry describe a configuration that either changed before this repo's
history starts or never matched the live router the way the digest implied. Either way, there is nothing
live to fix today.

No code change made. Closed as stale/not reproducible.
