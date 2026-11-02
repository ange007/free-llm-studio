---
severity: moderate
priority: P2
estimate_h: 1
triage: "reader, writer, two rows done (panel/lane_setting.py, providers.html:970, provider-apply set_lanes). Left: step 4, `paid:` block in providers.example.yaml:161 and model-setup:173 (2026-10-13)"
status: done
outcome: "devtools-stacks/rig-core/rigcore/panel/lane_setting.py reads the lanes block (tests/test_lane_setting.py, tests/test_lane_setting_parity.py), providers.html shows it, and devtools-stacks/litellm/providers.yaml holds `lanes:` and no paid:/lead:/last_chance: block; landed in 966cec7e. Triage 2026-11-02."
---

# The panel reads and writes `lanes:`, the setting the gateway now understands

The gateway half of `rig-model-2026-10-05-one-lane-setting-per-price-class` is written and tested (rig/one-lane-setting-and-paid-free-audit-gateway.py, 14 files on LXC 104; rig/migrate-policy-to-lanes-gateway.py for the policy). It reads `lanes:` in `providers.yaml` and still reads the old `paid:` / `lead:` / `last_chance:` blocks for every provider `lanes:` does not name, so nothing breaks while the panel catches up. The policy is migrated ONLY after this task is done: a panel that reads the old blocks would show every switch off on a migrated policy. Files this task touches: `devtools-stacks/rig-core/rigcore/panel/*` and `devtools-stacks/review-panel/*` (another agent owned them when the gateway half was written; take them only when that work is merged).

## What the gateway does now (read `devtools-stacks/litellm/lane_policy.py`, it is the one reader)

`providers.yaml`:

    lanes:
      openrouter-free:
        free: all                 # all | strong_last | last | off
        paid: "strong_last"
        order: 2                  # place among the strong-lane / last-chance providers; lead_order only when it differs
        owner_set: {free: false, paid: true}   # a class a PERSON chose; a recommendation never replaces it

- A value may arrive as the YAML boolean: an unquoted `off` is `False`, `on` is `True` (YAML 1.1). `lane_policy.norm` maps False -> `off`, True -> `all`; the gateway writes `"off"` quoted. The panel's reader must do the same.
- The old views are derived, not stored: `lane_policy.legacy(pol)` (paid on = the priced class is not `off`; last chance = either class is `last`/`strong_last`; lead = either is `strong_last`). Anything still reading `paid`, `lead`, `last_chance` on the panel host gets them by calling the equivalent of `lane_policy.normalise`.
- A provider is named under either spelling of its account (`openrouter` / `openrouter-free`); the key written is the allowance basket.

## Request keys (`provider-apply`)

    {"provider": "openrouter", "action": "apply", "lanes": {"free": "all", "paid": "strong_last"}, "lanes_order": 2, "lanes_owner": true}

Either class may be left out. `lanes_owner` defaults to true (a person chose it: the class is recorded in `owner_set`). The «застосувати рекомендацію» tap sends `"lanes_owner": false`: the value is written and is NOT recorded as the owner's, so it stays automatic. The legacy request keys `paid`, `last_chance`, `lead` are REFUSED for a provider `lanes:` names ("set by its lane setting"): the panel must stop sending them once the policy is migrated. On activation (a key saved, a sign-in, an enable) `provider-apply` applies `lane_policy.recommend` + `settle` to a policy that already holds `lanes:`.

## To do

1. `rigcore.panel.providers`: read the policy through the same rules (`lanes:` first, the old blocks for a provider it does not name; False/True as above); the card shows two rows, «безкоштовні моделі» and «платні моделі», each with the four choices (усі лінії / сильна разова лінія і остання надія / лише остання надія / вимкнено), the recommendation beside a class the owner set, and `provider_request` sends `lanes` / `lanes_order` / `lanes_owner`. Delete the three old switch rows and their request keys.
2. Align the two twins. `rigcore.panel.recommend` and `lane_policy.recommend`/`settle`/`facts_of` are the same table on two hosts (the gateway has no rigcore): add a parity test that feeds both the same facts. `rigcore.panel.models.settled_free` (line ~113) must follow the planner's `settled_free` (gateway, 2026-10-06):
   - an account the registry calls metered (`free: false`, or `adapter.quota.billing: metered`; `lane_policy.is_metered`) is never a free account, whatever `free_providers` holds: its unpriced rows are paid;
   - a catalogue row with `included: true` and no stated zero price is a subscription's prepaid model: priced class (the card counts it with «платні»), planned as free to the lane while the subscription's switch is on and dropped when off. `model-catalog` now writes `free` only from a stated price (zero = true, above zero = false), never `true` for a flat plan.
3. Run the policy migration when 1 and 2 are merged and deployed: `python3 rig/migrate-policy-to-lanes-gateway.py` (dry run prints the lanes and the old and implied views and stops on any difference), then `--apply`, then `model-plan --check` (same lanes, line for line), `model-plan --apply --write`.
4. Delete the old blocks from `providers.example.yaml`, `model-setup` and the docs in the same change as step 3 (the gateway files that read them go through `lane_policy.normalise` and keep working until then).

## Acceptance

- `providers.yaml` on 104 holds no `paid:`, `lead:`, `last_chance:` or `last_hope:`; the card shows the two rows; a tap on the recommendation never sets `owner_set`; a class the owner changed by hand is never re-recommended.
- Tier 1 for the panel reader and the parity of the two recommend/settled_free twins; tier 2 for the panel request; tier 3 for the two rows at 1440 / 390 / 360, light and dark.
