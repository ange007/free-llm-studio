---
id: rig-model-2026-10-04-provider-map-s05-serving-headers-in-one-place
project: free-llm-studio
source: measurement
severity: important
status: done
depends_on: [rig-model-2026-10-04-provider-map-s01-one-map-for-the-gates]
evidence:
  - "docs/research/2026-10-04-provider-specific-code-audit.md row 19 and the copies table: x-opencode-session is built at model-plan:71, model-probe:213, model-score:235, provider-state:298, model-catalog:387; one missed copy caused 51 `missing x-opencode-session` failures over three days (model-plan comment)."
priority: P1
estimate_h: 1
triage: "Mostly done by a174f480 (archive: «gateway: the headers an endpoint requires are decided in…») (2026-10-18): serving_headers in provider_map.py:93, five copies removed, test_serving_headers_one_place. Missing: ox-alpha hand-written-deployment apply test, recording-opener tests for the probes (2026-10-18)"
---

# A provider's required headers live in one adapter entry

Slice 5 of 9 (audit section 7).

## What to do
Move the header to the registry `adapter.headers` (value read from a file, with a default). Add `serving_headers(api_base)` to
`provider_map` and call it from every site; delete the five private copies and `model-plan`'s `SERVING_HEADERS` /
`_opencode_session`.

## Acceptance
- `grep -rn 'x-opencode-session' devtools-stacks` finds the registry data and one reader.
- A deployment on a host listed in `adapter.headers`, however it entered the config (generated, hand-written, pinned head), carries
  the header after `model-plan --apply` (test built from the `ox-alpha` case).
- `model-probe`, `model-score` and `provider-state` calls to that host carry it (unit test with a recording opener).

## Rules for every slice
- Tests run only in the 109/105 slots, never locally. Each slice deploys alone; the replacement deletes what it replaces.

## Audit 2026-10-26 (PARTLY)

Mostly done by a174f480 (serving_headers in provider_map.py, five copies removed, tests/test_serving_headers_one_place.py, test_provider_map.py). Remains: the ox-alpha hand-written-deployment apply test and recording-opener tests for the probes. Small.

## Done 2026-11-10 (installed 71cd4932c)

`tests/test_serving_headers_one_place.py` gained the two missing tests: `model-probe`, `model-score` and `provider-state` send the header to the
listed host and nothing elsewhere (a recording opener), and the write pass gives every deployment on the host the header however it entered the
config (generated, the hand-written `ox-alpha` shape, a pin's empty copy), leaving a set value alone.
