---
id: rig-model-2026-09-23-groq-limits-in-the-policy-are-not-groqs
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "providers.yaml (live, 2026-09-23): `provider_tpm: groq 6000`, `provider_request_cap: groq 13000`."
  - "Groq's own answer to one 9,570-token request (gateway counter) through the `snippet` chain,
    2026-09-23 ~16:45 UTC (measurements/snippet-lane-bench-2026-09-23.md): gpt-oss-120b `Request too
    large ... on tokens per minute (TPM): Limit 8000, Requested 9903`; qwen3.8-27b `... on input tokens
    per minute (ITPM): Limit 7000, Requested 11098`. Both answered a 4,855-token request."
  - "So `provider_request_cap: 13000` admits requests these two models refuse, and `provider_tpm: 6000` is
    under both models' real per-minute figure. The caps are per model at Groq, not per provider."
  - "The 429 was retried inside one link for 31 s (gpt-oss-120b) and 73 s (qwen3.8-27b) before the router
    gave up on it - LiteLLM's RateLimitError retries on a request that can never fit."
acceptance: "providers.yaml carries Groq's limits per model (`model_request_cap` / `model_tpm` for
  gpt-oss-120b and qwen3.8-27b at least), each with the Groq error it came from, and a request larger than
  the model's limit is refused by the router's pre-call check in under a second instead of being sent."
generated_by: measurement
proposed_on: 2026-09-23
status: done
closed: 2026-09-23
---

# Groq's limits in the policy are not Groq's

The policy states one per-minute figure and one request cap for the whole provider. Groq enforces them per
model, and for the two models the rig uses most, both numbers are wrong: the cap is too high and the
per-minute figure too low. A request between ~8k and 13k tokens passes every gate on our side and is then
refused by Groq, after half a minute or more of retries.

## Done (2026-09-23)

Groq, one direct call each (key read on the host, never printed): gpt-oss-120b, gpt-oss-20b, qwen3.8-27b
all `x-ratelimit-limit-tokens: 8000`, `x-ratelimit-limit-requests: 1000`, each with its own counter. A
7,000-word request: qwen3.8-27b 413 "on input tokens per minute (ITPM): Limit 7000, Requested 7026";
gpt-oss-120b 200 at 7,085 prompt tokens. console.groq.com/docs/rate-limits: 30 RPM / 1K RPD / 8K TPM for
these three.

providers.yaml now: `provider_tpm: groq 8000`, `provider_request_cap: groq 7000`, and `model_limits.groq`
`gpt-oss-120b`/`gpt-oss-20b` `{rpm 30, tpm 8000, request_cap 7000}`, `qwen3.8-27b` `{rpm 30, tpm 8000,
request_cap 6000}` (Groq counts x1.16 of the gateway's tokens for it: 11,098 for 9,570), each with the Groq
text it came from. `model-plan` writes the tightest cap as `model_info.max_input_tokens` (it was read by the
planner only - `entry_request_cap()` had no caller) and mirrors such a group's chain into
`context_window_fallbacks`.

Router refusals, 2026-09-23 after the install: `oss-groq` 9,070 tokens 400 in 0.0 s ("Max Input
Tokens=7000, Got=9070") - before, 429 after 11.0 s; `cloud-fast` 9,000 words 200 in 0.4 s via `fast` -
before 11.8 s; `snippet-fb4` and `fast-fb4` (qwen3.8-27b) 6,557 tokens refused in 0.0 s and moved to their
next link; `snippet-fb3` (gpt-oss-120b) 6,585 tokens sent, 200 in 0.4 s upstream. `bulk-fb5`/`fast-fb4`
stay in their lanes: those lanes' `request_tokens: 6000` is not over the 6,000 cap.

Installed 2026-09-23 ~20:34 UTC on LXC 104 by `rig/.provider-limits-policy.py`, `rig/.provider-limits-model-plan.py` and `rig/.provider-limits-stream-deadline.py`, then the normal path: `model-plan --verify` (proposal, exit 0), `model-plan --apply --write` ("Proxy restart: ok"). model-plan md5 9039299e -> 446af247 (repo == host), stream_deadline.py efb44f27 (repo == host). Prisma query-engine RSS after each restart 27-33 MB.
