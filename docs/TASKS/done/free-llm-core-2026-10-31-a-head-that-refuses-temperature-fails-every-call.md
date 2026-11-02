---
id: free-llm-core-2026-10-31-a-head-that-refuses-temperature-fails-every-call
project: free-llm-core
source: measurement
severity: major
priority: P1
estimate_h: 4
depends_on: []
evidence:
  - "Probe from LXC 104, 2026-10-31, straight to the `lead` row's endpoint with its own headers: kimi-k3.1-pro with `temperature: 0` -> HTTP 400 `invalid temperature: only 1 is allowed for this model`; without `temperature` -> answer in 4 s (and 59-95 s on two real 20k-character split prompts). kimi-k3 and gemini-4-argon on the same endpoint take `temperature: 0`."
  - "Gateway spend log, `spend_logs_metadata.rig_failed_links` with `{code: 400, model: openai/kimi-k3.1-pro}`: 10 requests on 10-26, 129 on 10-27, 16 / 34 / 64 / 12 on 10-28..31 - every `lead` call that carried a temperature (splitter, scout, lead review) failed its head in 0.5 s and fell to the fallbacks. The row has `drop_params: true` (modelplan/writer.py:424, comment: 'Kimi K3 allows only its default temperature'); LiteLLM drops only what it knows a model lacks, and an `openai/` model on a custom base is assumed to take a temperature."
  - "The studio stopped sending a temperature from its own single completions (studio branch `splitter-works`, `rigcore.split._complete_once`, `rigcore.gateway.gateway_chat_completion`); any other client of the gateway (an IDE, an agent, a room profile that sets one) still fails that head."
acceptance: "A deployment that answers HTTP 400 naming a request parameter it refuses (the model's own words, e.g. `invalid temperature`) is recorded from data (the probe or the failed-link stamps, not a model name), and model-plan writes that parameter into the row's `additional_drop_params`; `model-plan --dry-run` on the 2026-10-31 config shows `additional_drop_params: [temperature]` on the kimi-k3.1-pro rows and on no row whose model took `temperature: 0`; a core test feeds a recorded 400 and a recorded success and checks both rows. No provider or model name is written in code."
generated_by: agent
proposed_on: 2026-10-31
status: done
outcome: "core/litellm/param_refusal.py learns a refused parameter from the 400 answer and drops or coerces it per deployment; test core/tests/param-refusal.py; landed in b7805142 (core: pin e0644a1b). Triage 2026-11-02."
---

# A head that refuses `temperature` fails every call that sends one

The planner put kimi-k3.1-pro at the head of `lead`; the model accepts only its own temperature, the row's `drop_params: true` does not drop
it, and every request that names a temperature fails the head and walks the fallbacks. For the rig's splitter that meant the slow free
reasoning links instead of a one-minute plan (42 splitter calls in 4 days, 19 "the lead lane did not answer"). The studio no longer sends a
temperature; the gateway should not depend on its clients knowing which head refuses what.

## Out of scope

Which model heads `lead` (the planner's data); the chain's budget.
