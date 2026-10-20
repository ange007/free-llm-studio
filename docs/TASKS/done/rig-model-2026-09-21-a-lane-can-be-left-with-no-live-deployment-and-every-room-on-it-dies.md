---
id: rig-model-2026-09-21-a-lane-can-be-left-with-no-live-deployment-and-every-room-on-it-dies
project: free-llm
source: measurement
severity: major
evidence:
  - "Two reviewer rooms died on 2026-09-21 with `litellm.BadRequestError: Litellm_proxyException -
    /chat/completions: Invalid model name passed in model=review. Call `/v1/models` to view available
    models for your key.` (`79077a0c` at 17:25:38 UTC, `9ef64ef8` at 17:05:09 UTC). Neither was reviewed;
    both rooms ended in `error`."
  - "Not a key problem: the failing calls carried alias `oh-telegram-1785886085`, whose `models` column in
    `LiteLLM_VerificationToken` is empty - which on this gateway means every model group. Minutes later the
    same key listed 100 models including `review` and every lane (`agent, plan, review, code, reasoning,
    fast, bulk`), and `canvas-llm-profiles` reported all six lanes `[ok] … key set, validated`."
  - "Not a restart window either - a restarting proxy answers connection-refused, not
    `ProxyModelNotFoundError`. The gateway's own journal logs the error from inside the running proxy:
    `19:55:05 litellm: ProxyModelNotFoundError: 400 … model=review` (host clock EEST)."
  - "Three minutes later, 19:58:08, `model-daily-cap` wrote a new `/etc/litellm/config.yaml` and printed
    **21 divergences between the policy and the applied config**, every one of the form ``opencode-go` is
    routed as `X` but is not in `enabled``, where X includes `code`, `review-fb2`, `plan`, `plan-fb2`,
    `plan-fb3`, `plan-paid-fb1`, `reasoning-paid`, `reasoning-fb3`, `ox-alpha` and more."
  - "The same restart carried, as its own stated reasons: `model-plan; model-repair: review was
    re-planned; model-plan; model-repair: review was pinned to ox-alpha; model-repair: verifying every
    tier after the repair; model-plan; model-plan`."
  - "`providers.yaml` has `opencode-go` on both sides of the question: enabled as a provider (`opencode-go:
    true  # paid for; managed by opencode-usage`) and inside deny lists with
    `reason: \"opencode-go route: 100% failure on 6 of the last 8 measured days (2026-09-07..2026-09-14),
    all throttled or failed\"`."
acceptance: "A config that would leave any lane (`code`, `review`, `reasoning`, `plan`, `fast`, `bulk`)
  with no live deployment is refused before it is applied, loudly, and the previous config stays in place.
  Proven by constructing that condition deliberately - in a copy or under `--dry-run` - and showing the
  refusal, rather than by waiting for it to happen again."
generated_by: measurement
proposed_on: 2026-09-21
---

# A lane that does not exist kills every room on it

The rooms did nothing wrong and neither did their key. For a window on 2026-09-21 the `review` model group
simply had nothing live behind it, so the gateway answered every call to it with "invalid model name" -
and a room takes that as final. Two reviews never happened; both rooms are recorded as `error`.

What makes this worth fixing at the source rather than at the room: the same window would have killed any
room on that lane, and the lane concerned is the one every finished task is supposed to pass through.

The chain visible in the evidence, though which link actually decides is still to be established:

- the planner pins lanes onto `opencode-go` routes,
- those routes are denied elsewhere in the same policy file on measured grounds (100% failure across six
  of eight measured days),
- `model-daily-cap` notices afterwards and prints twenty-one divergences - *after* writing the config,
- and nothing refuses to apply a config in which a lane has been left with no live deployment.

`policy-drift` runs after every `litellm-reload` and reports disagreement between policy and applied
config; it did not prevent this, which is itself worth understanding - a check that runs after the damage
is a report, not a guard.

Two things follow, and the second is cheap:

1. **Refuse the empty lane at apply time.** Whatever writes `config.yaml` should not be able to publish a
   state in which a named lane resolves to nothing.
2. **Stop treating "model not found" as fatal in a room.** Other transient classes here are retried; this
   one ends the conversation on first sight. Even with (1) in place, a lane can legitimately go missing for
   a moment during a planner pass, and a room should survive that.

## Closed 2026-10-11

Fixed by a02aeb73 (archive: «close: the planner could write a lane out of existence - refused now») (the planner refuses a config that leaves a lane with no deployment, previous config kept) and widened by acf02482 (archive: «fix: the running proxy must serve what the file names - every writer…») (the store guards every lane the previous config served, for every writer, model-daily-cap included); tests/test_the_running_proxy_must_serve_what_the_file_names.py.
