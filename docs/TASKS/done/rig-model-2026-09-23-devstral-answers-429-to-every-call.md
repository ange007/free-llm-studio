---
id: rig-model-2026-09-23-devstral-answers-429-to-every-call
project: free-llm
source: measurement
severity: minor
depends_on: []
evidence:
  - "10 of 10 calls to `mistral/devstral-medium-latest` (a `snippet-fb4` row during the bench,
    2026-09-23 15:56-16:09 UTC) answered HTTP 429 `MistralException - Rate limit exceeded`. In the same
    minutes `mistral/codestral-2508`, on the same `MISTRAL_API_KEY`, answered 10 of 10
    (measurements/snippet-lane-bench-2026-09-23.md). The account was not spent: usage.json showed 15
    mistral calls that day against a documented 2,000."
  - "The live config keeps a hand-written `devstral` group and names it in two fallback rows:
    `mistral: [devstral, agent]` and `devstral: [mistral, agent]`."
acceptance: "One more probe of devstral-medium-latest on a quiet minute, recorded. If it still answers 429
  while codestral answers, `devstral` leaves the fallback rows that name it and the reason is written where
  the group was."
generated_by: measurement
proposed_on: 2026-09-23
status: done
closed: 2026-09-23
---

# devstral answers 429 to every call while codestral on the same key answers

A per-model limit on our Mistral tier, or a model the tier does not really serve - either way the group is
a hop that only adds a failure and a retry to the chains that name it. Not diagnosed further here: the
snippet lane simply leaves it out.

## Done (2026-09-23)

The quiet-minute probe, straight to api.mistral.ai on the same key, 2026-09-23 ~20:20 UTC:
`devstral-medium-latest` 429 "Rate limit exceeded" (code 1300) with `x-ratelimit-limit-req-minute: 0`, while
`codestral-2508` answered 200 with `x-ratelimit-limit-req-minute: 125`. Not a spent minute: the key has a
zero allowance for this model. The same zero for `devstral-2512`, `mistral-medium-latest` (the `mistral`
group), `mistral-small-latest`, `magistral-medium-latest`; `mistral-large-latest` 403 tier_not_allowed.

So `devstral`, `mistral-medium`, `mistral-small`, `magistral` are denied in providers.yaml for
`providers: [mistral]`, kind structural, recheck 2026-10-23, with the header in the reason. `model-plan
--apply --write` removed the two deployments (`devstral`, `mistral`) and every hop naming them:
`smart-reserve: [agent]`, `minimax: [smart-reserve, agent]`, `deep-review: [agent]`, `gemini: [bulk,
agent]`, `auto: [smart-reserve, agent]`, `review-paid: [deep-review, agent]`. Before, a call to `devstral`
reached `bulk` after 7.5 s and one to `mistral` reached `bulk-fb1` after 17.9 s; both names now answer 400
"Invalid model name" in 0.0 s. usage.json's day rows show no caller of either name; the spend log does not
store the requested name, so a by-name caller cannot be ruled out entirely.

Installed 2026-09-23 ~20:34 UTC on LXC 104 by `rig/.provider-limits-policy.py`, `rig/.provider-limits-model-plan.py` and `rig/.provider-limits-stream-deadline.py`, then the normal path: `model-plan --verify` (proposal, exit 0), `model-plan --apply --write` ("Proxy restart: ok"). model-plan md5 9039299e -> 446af247 (repo == host), stream_deadline.py efb44f27 (repo == host). Prisma query-engine RSS after each restart 27-33 MB.
