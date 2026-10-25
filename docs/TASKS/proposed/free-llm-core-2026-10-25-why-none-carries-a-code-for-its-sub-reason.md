---
id: free-llm-core-2026-10-25-why-none-carries-a-code-for-its-sub-reason
project: free-llm-core
source: operator
severity: minor
priority: P3
estimate_h: 2
depends_on: []
evidence:
  - "Owner, 2026-10-20, the Vercel AI Gateway card: «немає придатної моделі (10: it fails the lane's rating, capacity or modality conditions)». `plan-membership.json` `why_none.vars.reason` is English free text, and the page prints it inside a Ukrainian sentence."
  - "core 698dd978: `modelplan/write.py` `why_none` (the `no_eligible_model` branch, ~line 176) copies `reasons[0][0]` from `eligibility.absent_providers`, whose reasons are the sentences `eligibility.why_not_in_lane` returns (lines 312-335: `the lane excludes this provider by policy`, `it cannot call tools`, `tool calling is only inherited from X, not yet confirmed here`, `its context is under the lane's N tokens`, `the provider's request cap is under ...`, `it fails the lane's rating, capacity or modality conditions`, `a candidate, but the chain took others`, and `denied`'s own words). The file carries no code for any of them; `WHY_NONE_CODES` (settings.py:220) names only the outer code."
  - "The rig's panel (`rigcore/panel/provider_state.py`, `/providers` page) now words a sub-reason code in uk and en when `why_none.vars.reason_code` is present (`exr_<code>` in providers.html) and falls back to the English `reason` text when it is not, so the core can add the code at any time."
acceptance: "`why_not_in_lane` returns, besides its sentence, a code from a fixed list (`WHY_NOT_IN_LANE_CODES` in settings.py): `denied`, `lane_excludes`, `no_key`, `no_tools`, `tools_unmeasured`, `context`, `request_cap`, `conditions` (rating, capacity or modality), `not_chosen`; `absent_providers` keeps the commonest (code, sentence) pair, and `write.why_none` writes `{\"code\": \"no_eligible_model\", \"vars\": {\"n\", \"reason\", \"reason_code\"}}` (`reason_code` is `no_models` when the catalogue holds no model of the provider). `reason` stays as the English fallback. A core test pins every code of the list to the branch of `why_not_in_lane` that returns it, and a plan-membership.json written by `plan_membership` carries `reason_code` for a provider with no eligible model. The rig then pins the core with `rig/core-pin`; its page already words the codes (`exr_no_models`, `exr_denied`, `exr_lane_excludes`, `exr_no_key`, `exr_no_tools`, `exr_tools_unmeasured`, `exr_context`, `exr_request_cap`, `exr_conditions`, `exr_not_chosen`)."
generated_by: operator
proposed_on: 2026-10-25
---

# why_none carries a code for its sub-reason, not only English text

The planner's `plan-membership.json` says why a provider is in no lane as a code (`no_eligible_model`) plus `vars.reason`, a sentence in English. A page in
Ukrainian can only print it as it is. The outer code was already a fixed list (`WHY_NONE_CODES`) the page words in both languages; the sub-reason needs the
same: a code from a fixed list beside the sentence, so no English free text lands in a uk sentence. The rig side (the page words, falls back to the sentence
without a code) is done in `rig-panel-2026-10-20-an-unused-provider-reads-as-broken`; only the core's file lacks the code.
