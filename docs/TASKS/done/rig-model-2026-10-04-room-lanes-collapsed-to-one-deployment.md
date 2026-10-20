---
id: rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment
project: free-llm
source: measurement
severity: urgent
evidence:
  - "Gateway (LXC 104), /etc/litellm/config.yaml written by /usr/local/bin/model-plan, measured 2026-10-03 23:19 UTC
    (2026-10-04 ~02:20 local): `code`, `review` and `reasoning` each have ONE deployment, nvidia_nim
    nemotron-3-super-120b-a12b, no -fbN link and no router_settings.fallbacks entry. `plan` has
    gemini-3.5-flash-lite -> nemotron-3-super; `strong` has a chain of five."
  - "NIM answers 429 above ~40 requests a minute for the whole account (shared): 926 NIM 429s in 30 minutes, rooms
    going to error/retrying. A lane with one deployment has nowhere to go."
  - "/etc/litellm/openrouter-credits.json: free_left 0 of 1000, free_reset 1791072000 (2026-10-04 00:00 UTC). The
    live config holds no openrouter deployment (grep -c openrouter config.yaml = 0), yet 2831 requests to
    OpenRouter in 30 minutes were each answered 429: whatever sends them (probes, a watcher, a stale pinned
    alias) ignores a spent allowance the account's own file already states."
  - "Dry run of the live model-plan on a copy of the live config (/tmp/mp-dry on 104, `--apply`, no `--write`):
    review/code/reasoning say `10 models pass the conditions`, of which nemotron-3-super is one and nine are
    google (gemini-3.6/3.8/3.7/3.5-flash, 3.5-flash-lite, 2.5-flash, 3-flash-preview, flash-lite-latest,
    robotics-er-2-preview); `review: 1 fallback position(s) dropped - midchain_unsafe google` and the volume
    reserve `repeat removed from the chain` leave one deployment."
  - "Why each other candidate was out (widen_report, same dry run): nim 35 models `the provider does not serve
    this model (measured by triage)`; nim 21 `its context is unknown`; nim 9 and mistral 13 and google 11 `another
    modality`; cohere 29 `the provider's tier does not accept requests of this size` (provider_request_cap cohere
    100); groq `7000` cap against 70000-token room requests; mistral 10 `x-ratelimit-limit-req-minute: 0 on our
    key`; google 12 unrated (`no rating and nothing admits it`) and the rated gemini ones cut by
    midchain_unsafe; cloudflare `refusing everything (HTTP 403)` and excluded by lane; github_copilot and
    sambanova `not in the catalogue`; openrouter-free paused. Unrated mistral-vibe-cli-fast and
    labs-leanstral-1-5-1 passed every hard check but sat behind the quality-first rule (e17bff5 (archive: «fix: room lanes are headed by rated models, a 429 no longer drops a…»)): an unrated
    model only behind rated ones, and for a floor of 60 an unproven unrated one is not eligible at all."
  - "Rules each reasonable together: e17bff5 (archive: «fix: room lanes are headed by rated models, a 429 no longer drops a…») (quality-first heads), 74399fe (archive: «fix: a twin obeys the lane exclude_providers and request cap») (twins obey lane rules),
    `midchain_unsafe: [google]`, `provider_request_cap`, the cloudflare lane exclusion, copilot at 3 rpm, the
    openrouter-free band paused."
acceptance: "(1) every room lane (code, review, reasoning, plan, strong) is planned with at least 3 links on at
  least 2 providers whenever candidates exist at all, relaxing in this order and printing each relaxation: an
  unrated model behind rated ones, a midchain_unsafe provider as the LAST link only, a lower floor (10, then 20
  points); (2) a lane left with fewer than 2 links raises one warn notice through rig-notify naming the dropped
  candidates and their reasons; (3) a deployment whose request cap is under the lane's request_tokens, a deny,
  a lane exclusion, a missing key, a measured failure and a paid provider are never admitted by a relaxation;
  (4) a gateway gate takes a provider whose daily allowance is known spent out of the candidate list until its
  reset - openrouter `:free` while free_left == 0 before free_reset, cloudflare under 10% left, a provider
  paused in providers.yaml with a retry_after - fails open on an unreadable file, and logs one line per
  provider per state change; (5) tests: today's candidate fixture gives code/review/reasoning at least 3 links,
  the gate filters openrouter before the reset and stops after it, the gate fails open on a missing file; (6) a
  dry run of model-plan on a copy of the live config under /tmp on 104 reports the chains of every room lane,
  before and after; (7) idempotent anchored install script rig/.room-lanes-collapsed-to-one-deployment.py with
  backups and a drift check against origin/main 3da4c7b (archive: «docs: the presiding service is built, with its outcome»); nothing installed and no live config written."
generated_by: operator brief (urgent), measured on 104
proposed_on: 2026-10-04
---

# Room lanes collapsed to one deployment

## What was wrong

See the evidence. The planner's rules are each defensible; their conjunction left `code`, `review` and
`reasoning` with a single NIM deployment on an account that is rate limited as a whole. `plan_lane` has no rule
that says "a room lane is never one deployment".

## Plan

1. `widen_lane` in `model-plan`, run at the end of `plan_lane`: bring a short lane to 3 links on 2 providers,
   one relaxation at a time, and say each one.
2. `quota_gate.py`: `async_filter_deployments` hook that removes a spent provider's deployments.
3. Tests, a dry run, the install script.

## Outcome

Built, tested on 109, NOT installed (the live gateway is untouched; install steps below).

- `model-plan` (`widen_lane`, `widen_report`, `widen_notice`, `quota_gate_hooked`) - a room lane short of 3 links
  on 2 providers is widened in the order unrated-behind-rated, midchain_unsafe provider as the last link, floor
  10 then 20 points lower; two passes, the first never putting one provider twice in a row. Each relaxation and
  the candidates left out (grouped by provider and reason) are printed; a lane left under 2 links raises one
  `rig-notify` warning (kind `lane-short-<lane>`, `--write` only). Never relaxed: a deny, a lane exclusion, a
  missing key, a measured failure, a request cap under `request_tokens`, the price ceiling, a paid provider.
- `quota_gate.py` - `async_filter_deployments`; openrouter `:free` while `free_left` <= 0 before `free_reset`,
  cloudflare under 10%, a provider paused with `retry_after` (from 00:00 UTC of the date). Fails open; one journal
  line per provider per state change. `model-plan` adds `quota_gate.handler` to the callbacks once the module
  exists in /etc/litellm.
- Dry run on 104 (`/tmp/mp-dry2`, `model-plan --apply` on a copy of the live config, no `--write`), chains
  before -> after:
  - code      nim nemotron-3-super -> nemotron-3-super | mistral mistral-vibe-cli-fast | google gemini-3.8-flash
  - review    nim nemotron-3-super -> nemotron-3-super | mistral mistral-vibe-cli-fast | google gemini-3.8-flash
  - reasoning nim nemotron-3-super -> nemotron-3-super | mistral mistral-vibe-cli-fast | google gemini-3.8-flash
  - plan      google flash-lite | nim nemotron-3-super -> google flash-lite | nim nemotron-3-super | mistral vibe-cli-fast
  - strong    unchanged in length (5); its google head-adjacent link is now nim (the planner's own reorder)
- Tests: `tests/test_model_plan_room_lanes_widen.py` (6), `tests/test_quota_gate.py` (9),
  `tests/test_room_lanes_install.py` (4); whole tier 1 on 109 PASS.
- Finding to follow up: the live config has no openrouter deployment at all, so the 2831 requests to a spent
  OpenRouter come from outside the router's lane chains (probe/watch scripts or a stale alias); the gate removes
  them from candidate lists only where a deployment exists. mistral-vibe-cli-fast is unrated and unproven: it is
  the second link only because nothing rated and eligible exists behind nemotron-3-super today.
- Follow-up, sender found (2026-10-04, measured on 104): the requests came from the router's own room lanes. The
  spend log for 22:50-23:00 UTC has 104+ failures on `openrouter/openrouter/free` (api_base openrouter.ai) in
  model_group code 58, review 42, reasoning 20, under room-* key aliases; the journal's 2831 lines are ~10
  attempts' worth of lines per failure. Those lanes still carried `openrouter/free` links planned before the band
  ran out (openrouter-watch: 779 left at 03:00 local, 0 of 1000 at 00:31 local), and nothing took them out until
  a model-repair re-plan at 22:58 UTC (spend rows stop at 22:59:26). No probe was involved: model-repair's three
  probes went through the same lanes. The "no openrouter deployment at 23:19" reading was after that re-plan.
  Fixed in rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider (a 429 naming
  `free-models-per-day` closes the band at once; direct callers skip a spent provider).
- Install: `python3 rig/.room-lanes-collapsed-to-one-deployment.py --check`, then without `--check`, then the
  steps it prints (`model-plan --apply`, read, `model-plan --apply --write`, journalctl for `quota_gate`).
