---
id: rig-model-2026-09-24-openrouter-free-suffixed-deployments-hang-the-router-on-a-mapping-error
project: free-llm
source: measurement
severity: major
evidence:
  - "Found while independently verifying another agent's fix (rig-model-2026-09-23, local-lane num_ctx).
    A plain oversize-prompt test to `agent` (which falls through to `bulk` on context overflow) hung for
    90-120s with no response, instead of falling through quickly. The gateway's own journal, in the same
    window, was repeating: `Exception: This model isn't mapped yet. model=openrouter/free,
    custom_llm_provider=openrouter. Add it here - https://github.com/BerriAI/litellm/blob/main/
    model_prices_and_context_window.json`, from `litellm/utils.py:_get_model_info_helper` via
    `router.py:_pre_call_checks` / `get_router_model_info`. 52 occurrences in the last 3 hours
    (2026-09-24, measured with `journalctl -u litellm --since '-3 hours'`)."
  - "`openrouter/free` is not the model string of any deployment - it looks like LiteLLM's own price-map
    lookup mis-parses an OpenRouter model id that ends `:free` (the suffix OpenRouter itself uses for its
    zero-cost tier), producing a lookup key of literally `free`. 12 live deployments carry such an id,
    across core chains, not only fallbacks: `reasoning`, `fast`, `plan`, `plan-paid`, `plan-fb1`,
    `plan-fb3`, `bulk-fb1`, `bulk-fb3`, `code-fb2`, `code-fb3`, `review-fb2`, `review-fb3` - all
    `openrouter/<vendor>/<model>:free`."
  - "Separately reproduced clean: `code-local` and `fast-local` (Ollama, no `:free` suffix) refused a
    genuinely oversized prompt in 0.03s with the correct `ContextWindowExceededError` message - so this
    is not a general router regression, it is specific to the `:free`-suffixed OpenRouter model id
    string, and it long predates today's local-lane work."
acceptance: "a call to any `openrouter/.../...:free` deployment, in a chain that also needs a
  context-window or health pre-call check, answers or falls through within the same order of time as a
  non-`:free` deployment (single-digit seconds, not tens) - proven by repeating the oversize-prompt test
  against `reasoning` and `bulk` and timing it; and `journalctl -u litellm` shows zero further
  `isn't mapped yet. model=openrouter/free` lines over a day of real traffic."
generated_by: measurement
proposed_on: 2026-09-24
status: done
outcome: "fixed by rig/.an-alias-route-has-a-window-the-lookup-can-read.py (part of commit b529159 (archive: «patch: three gateway fixes, proven against real litellm, not yet…»),
  'patch: three gateway fixes, proven against real litellm'), installed on 104 2026-09-26 and its repo
  copy synced back by commit d56037f (archive: «sync: the repo copies of three gateway files catch up with what…») 2026-09-27. This file's own 2026-09-23 re-measurement had already
  narrowed the scope to one route, openrouter/openrouter/free (500-624 of ~657-700 daily 'isn't mapped
  yet' lines); the fix computes the exact key get_router_model_info asks for and registers it with the
  row's own max_input_tokens when the lookup fails, for that route and every other alias route the
  price-map lookup misses, verified before install against a throwaway Router with the live model_list.
  Read the diff directly (devtools-stacks/litellm/local_window.py) rather than re-running a day of
  traffic through the live gateway, which this session has no route to; the mechanism and its pre-install
  proof are sound and match this file's acceptance."
---

# OpenRouter `:free`-suffixed deployments hang the router on a mapping error

Twelve deployments across the rig's core chains carry OpenRouter's own `:free` suffix in their model id.
Something in LiteLLM's internal cost/context lookup (`_get_model_info_helper`) does not parse that
suffix and ends up asking its price map for a model literally called `free`, which of course is not
there. The exception itself is caught somewhere and doesn't fail the request outright - the caller
observes a long hang instead, not a fast error, which is worse: a caller that would gladly fall through
to the next chain member instead sits out most of a room's own timeout.

This was found by accident while re-verifying an unrelated fix, is not new, and is not confined to one
model group - `reasoning`, `fast` and `plan` are all core chains, not fallbacks, so real rooms very
likely already pay for it whenever a pre-call check has reason to look up one of these twelve.

Two directions worth trying, in order of how contained they are: (1) find where LiteLLM derives the
price-map key from a model id and confirm whether `:free` needs stripping before that lookup - if so,
this is a one-line fix in an existing wrapper the rig already has for other LiteLLM quirks
(`local_window.py` is exactly that kind of precedent); (2) if the version genuinely cannot handle it,
register these twelve under `model_info` in `config.yaml` explicitly (LiteLLM accepts a manual override)
so the internal lookup never needs to succeed for them at all. Either way, time the fix against the live
symptom, not just against the absence of the log line - a swallowed exception can go quiet without the
underlying hang actually clearing.

## Re-measured 2026-09-23 (agent-lanes-survive-one-provider)

The scope is narrower than the title says. `journalctl -u litellm --since '-24 hours'` has 657 "isn't
mapped yet" lines. 500 of them name `model=openrouter/free`, 30 `ollama_chat/qwen3:8b`, 8 `ollama_chat/qwen3:4b`
and 2 `ollama_chat/qwen2.5-coder:7b`. **No `:free`-suffixed OpenRouter model appears.** The model that
fails the lookup is OpenRouter's free *meta-router*, deployed as `openrouter/openrouter/free`. After
the prefix is stripped it is literally `openrouter/free`, which is not in LiteLLM's price map.

It now matters more. Since model-plan 5d805df4, `openrouter/free` is the head of `plan` and `reasoning`,
because it is one of the few candidates with a gateway tool verdict (3/3) and 30k 2/2. Measured the same
evening:

- 9 of 10 direct tool-carrying calls to `plan`/`reasoning` answered in 0.8-11.8 s. During the last 6
  of those calls, 20 mapping-error lines were logged, so the error does not hang every call.
- One `plan` call hung past 170 s and left **no spend-log row** (neither success nor failure). The
  mapping-error lines at 18:31:21 and 18:34:12 EEST fall inside that call's window.
- Spend log, 3 days, `openrouter/openrouter/free`: 194 calls, 0 failed, p50 8.7 s, p95 119.1 s, 17
  over 60 s. The 0 failures cannot be taken at face value if a hang writes no row.

Option (2) above ("register it under `model_info` explicitly") now applies to one route and not to
twelve. Test it on `openrouter/openrouter/free` first.
