---
id: rig-bridge-2026-10-22-the-bridge-reads-a-lane-as-paid-from-provider-names
project: free-llm
source: operator
severity: major
priority: P1
estimate_h: 2
depends_on: []
evidence:
  - "`devtools-stacks/rig-core/rigcore/gateway.py` `litellm_tiers` (~line 59): `paid = (model.startswith(\"openrouter/\") and \":free\" not in model) or model.startswith(\"mistral/\")` - the bridge decides whether a lane costs money from two provider names written in code. Every other paid provider (vercel, zen, deepinfra, novita, a subscription purse) reads as free here."
  - "Callers rely on it for money decisions: `heir_lane` (a paid lane is never inherited), the 2026-10-22 ladder work (the plan call and the second free attempt must refuse a paid lane), the panel's lane views."
  - "The gateway already knows: the planner writes the price per deployment (cost fields, `model_info.free` on vendor-free rows since core 55da6f7) and core `lib/identity.py` has `price_class`."
acceptance: "(1) `litellm_tiers` reads a deployment's price class from what the planner wrote (`model_info.free` / a `price_class` the writer stamps, or `identity.price_class` over the row), never from a provider name; unknown counts as paid. (2) A test with a priced row of a provider never named in code reads as paid, and a free row as free. (3) No provider name in rigcore (`test_provider_names_are_not_in_code`)."
generated_by: operator
proposed_on: 2026-10-22
status: done
resolved_on: 2026-10-22
outcome: "ONE rig reader of the price class: `ladder.deployment_class(model_info)` (free | included | priced | unknown; the planner's `model_info.price_class` stamp, else a price above zero is priced, `free: true` is free, else unknown; zero cost fields alone are unknown). `gateway.litellm_tiers` rows carry `price_class`, `free` (class free) and `paid` (any other class: included is a purse, unknown is money); the two provider prefixes are gone. `ladder.lane_is_free` (every row free, `row_class`), `laneread.router_lane_is_free` (no `litellm_params` merge, so an included row of zero cost is no longer free) and the guards that read a row's `paid` (automatic ladder, heir, reviewer, agent switching, Telegram `/models` and `paid_profiles` in place of the `TIER_PAID` name list) all follow. `test_provider_names_are_not_in_code` now scans the rigcore price readers too. Tests: tests/test_one_price_class_reader_2026_10_22.py (priced row of an unnamed provider reads paid, included is not free, `openrouter/...` stamped free reads free, unknown reads paid, the guards and Telegram read the class). Rule in docs/OPERATOR.md. Not installed."
---

# The bridge reads a lane as paid from provider names

`litellm_tiers` decides "paid" by two provider prefixes in code. Any other priced provider looks free to the bridge, and the money rules of the
ladder (no paid lane inherited, the plan call and the second attempt on free lanes only) lean on that answer.

## Outcome (2026-10-22)

Evidence read from the live gateway config on LXC 104 (`/etc/litellm/config.yaml`, 123 deployments, read-only): `price_class: free` on 74 rows, `included` on 3 (all `lead-fb2/8/9`),
`priced` on none today, and NO stamp on 46 rows. Every planned lane (`code strong review reasoning plan lead arbiter bulk condense review-static plan-paid`) is stamped on every row. The 46
unstamped rows are older hand-written ones: `fast` (7 rows), `snippet` (6), `last-chance` (8, pay-as-you-go, written at zero cost - the old zero-cost rule read it as free), and a
set of single-row aliases (`gemini`, `flash-*`, `image*`, `*-local`, `agent`, `critic`, `transcribe` ...). They now read `unknown`, so as money: an heir on `fast` is not inherited,
`/tier paid` lists them. That is the intended direction (unknown is money); stamping them is the follow-up `rig-model-2026-10-22-unstamped-gateway-rows-read-as-money`.

What stays (named, not folded): `laneread.lane_links_free` reads core's `usage.json` `allowances[].free` per SERVICE (the quota snapshot's own, core's `settled_free` owns it); `independence`
exempts `lead` from `_paid` (F16, needs core's role data); `canvas-workspace/ai_command.lane_is_priced` + `ai-tasks.json paid_lanes` is a stdlib-only module of the canvas container
(no rigcore), and switching it to the class now would refuse its default lane `fast` (unstamped) - it follows with the stamping task; `devtools-stacks/litellm/oh-model-audit
provider_of` names providers to map a model reference to a catalogue, not to price it.
