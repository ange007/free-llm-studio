---
id: rig-model-2026-09-29-master-key-is-retyped-seven-times-and-disagrees-with-itself
project: free-llm-studio
source: measurement
severity: moderate
evidence:
  - "def master_key() (or _master_key()) is independently defined in devtools-stacks/litellm/model-prune:102, tool_probe.py:249, model-repair:160, litellm-reload:254, rig-api:212, model-autoroute:94, and llm-verify:17 — seven copies."
  - "They do not all do the same thing: model-prune:102-110 greps /etc/litellm/.env and config.yaml line by line for the literal substring \"sk-\" and returns the first match; litellm-reload:254-264 instead parses config.yaml as YAML, reads general_settings.master_key (an os.environ/LITELLM_MASTER_KEY reference), and resolves that reference against /etc/litellm/.env. The two approaches can return different answers if config.yaml's master_key field and the raw sk- string in .env ever diverge (e.g. during a key rotation, or if .env carries an old key alongside a new one)."
  - "Existing shared-module convention already exists in the same directory: litellm/budget_gate.py, chain_deadline.py, cooldown_bound.py, rating_match.py and rpm_gate.py are each imported by other scripts rather than copied."
acceptance: "All seven call sites import one master_key() from a new devtools-stacks/litellm/gateway_auth.py; before consolidating, the two disagreeing implementations are reconciled against the live gateway (104) by checking which one currently matches the key LiteLLM was actually started with; model-prune, tool_probe, model-repair, litellm-reload, rig-api, model-autoroute and llm-verify each still authenticate successfully against LiteLLM on 104 after the change."
generated_by: measurement
proposed_on: 2026-09-29
priority: P2
estimate_h: 2
triage: "`def master_key` still copied 6-8x (model-prune:72, tool_probe.py:255, model-repair:135, litellm-reload:290, rig-api:195, model-autoroute:100); no gateway_auth.py (2026-10-13)"
---

# master_key() is retyped seven times, and disagrees with itself

## Why
Seven scripts in `devtools-stacks/litellm/` each carry their own copy of the function that finds the
gateway's master key, and two of the seven copies read it from different sources. That is worse than
plain duplication: a master-key rotation could leave some of the seven scripts using a stale or wrong
key, or (worse) succeeding on the wrong assumption, with no test today that would catch the discrepancy.

## What changes
1. Determine, against the live gateway, which of the two existing behaviours (grep for `"sk-"` in
   `.env`/`config.yaml`, vs. resolve `general_settings.master_key`'s env-var reference) is the intended
   one. `litellm-reload`'s approach is the more principled of the two (it follows the actual
   `os.environ/...` indirection LiteLLM's config format defines) and is the better default unless
   measurement shows otherwise.
2. Move that single implementation into `devtools-stacks/litellm/gateway_auth.py`, matching the existing
   `budget_gate.py`/`chain_deadline.py` shared-module convention already used in this directory.
3. Update all seven call sites to import it.

## Out of scope
- Rotating the master key itself, or changing where LiteLLM's config stores it — this task only
  consolidates how scripts *read* the existing value.
- `rig-api`'s broader auth surface (device-code sign-in flows) beyond its use of `master_key()`.

## Depends on
None, but should land before any future master-key rotation, since today a rotation cannot be verified
to reach all seven readers at once.
