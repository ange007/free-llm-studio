---
id: rig-panel-2026-10-20-an-unused-provider-reads-as-broken
project: free-llm
status: done
resolved_on: 2026-10-25
outcome: "a provider left out of every lane with no measured failure reads «не використовується» (queued chip), a plan the row now contradicts says it was not recomputed with its time, and the sub-reason is worded from a code (core part filed: free-llm-core-2026-10-25-why-none-carries-a-code-for-its-sub-reason); unit and tier 3 tests green"
source: owner
severity: minor
priority: P2
estimate_h: 2
depends_on: []
evidence:
  - "Owner, 2026-10-20, about the Vercel AI Gateway card: «не працює · за токени · 0 % добової квоти · не маршрутизується: провайдера не ввімкнено — скидання квоти цього не змінить». Vercel had been enabled at 23:20, but plan-membership.json was written before that, so the card gave the old plan's reason (`not_enabled`) with no word that the plan was older than the change. The next quota-replan (00:28) rewrote it to `no_eligible_model`."
  - "The chip said «не працює» (failing) for a provider the gateway answered with HTTP 200 (the card's own check, the same night). Nothing was broken: no model was admitted (paid off; of 10 free models one returned 503 and one had unmeasured tool calls)."
  - "The reason var came through in English inside the Ukrainian sentence: «немає придатної моделі (10: it fails the lane's rating, capacity or modality conditions)». The core planner writes `why_none.vars.reason` as English text, and the page prints it as is."
acceptance: "(1) A provider left out of every lane with no failing route reads as unused (a neutral chip, e.g. «не використовується»), never as «не працює». «не працює» needs a measured failure. (2) When plan-membership.json is older than the provider's last policy change (enable, lanes, key), the card says the plan has not been recomputed since, with the plan's time, instead of the old reason. (3) The planner's why_none carries a code for the sub-reason (rating, capacity, modality, tools unmeasured, http error) and the page words it in uk and en; no English free text in a uk sentence. (4) Tier 3 tests for the three cases (`rig/slot-test <slot> --tier3`)."
generated_by: operator
proposed_on: 2026-10-20
---

# An unused provider reads as broken

The provider card called Vercel «не працює» and «не ввімкнено» while it was enabled and answering. It used an older plan's reason, said a provider nobody routes to was failing, and printed an English reason inside a Ukrainian sentence.
