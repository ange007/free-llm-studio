---
severity: moderate
---

# One lane setting per provider and price class: `free:` and `paid:` replace the paid switch, `lead:` and `last_chance:`

Owner decision, 2026-10-05. Replace the single per-provider "paid requests" switch, and the separate `lead:` / `last_chance:` membership, with ONE setting per provider and per price class:

- `free:` - where this provider's FREE models may be used;
- `paid:` - where its PRICED models may be used.

Each takes one of:

| value | meaning |
|---|---|
| `all` | every lane |
| `strong_last` | only the strong single-shot lane (internal name `lead`) and `last-chance` |
| `last` | `last-chance` only |
| `off` | nowhere |

Owner's examples: OpenRouter `free: all, paid: strong_last`; Copilot (free but scarce) `free: strong_last` (as today); OpenCode Zen `free: all, paid: off`. A scarce-free provider defaults to `strong_last` through the derived scarce rule (6640a5f (archive: «feat: one quota state, one lane-membership setting, a /providers card…»)), so nothing is hard-coded.

The lane `lead` is renamed in every user-facing label to **«Сильна разова лінія»** (English: strong single-shot lane): one request to the strongest model, used for splitting, review and scout, never for rooms. The label is done (`providers.html`). The internal model group `lead` (and `lead-fb<n>`, `lead_lane.py`, `LEAD_LANE`, the gateway keys, `chain_deadline`, `latency_plan`) is KEPT: renaming it churns the config, the spend log and the gateway callbacks for no user-visible gain.

## What this run did and did not do

Done, in the pricing change (a585b02 (archive: «feat: a model's price comes from its provider, an unpriced model is…»)): a model is free or priced by what its provider states (or, with no stated price, by the account's allowance kind); the planner's one gate (`model-plan` main loop, `settled_free` + `paid_names`) already separates the two classes: a free model of a provider is never held by that provider's `paid` switch, a priced one is planned only while the switch is on. The card says it («безкоштовні моделі» / «платні моделі»). That is the data half of this task.

NOT done: the setting itself. It touches the schema of `providers.yaml` and about 35 readers of it (`grep -rl providers.yaml devtools-stacks`: `model-plan` reads `paid` at 17 places, `last_chance.py`, `lead_lane.py`, `quota-watch`'s spend guard WRITES `paid`, `provider-apply` writes all three blocks as text, `policy-drift`, `model-widen`, `model-advise`, `provider-audit`, `provider-state`, `model-daily-cap`, `model-catalog`, `provider-discover`, `rigcore.panel.providers` and `review-server`). Done blind (no local run is allowed) a partial replacement would leave two sources of truth, which is worse than the present one.

## Recommendation, applied as the default on activation (owner, 2026-10-05)

The rig recommends the setting for each provider from what it knows, and applies it when the provider is activated.

Done in this run (a585b02 (archive: «feat: a model's price comes from its provider, an unpriced model is…»)..): `rigcore.panel.recommend`, ONE function, no provider named. `facts_of` collects the allowance (the quota reading's `per_day`, else the biggest per-day limit a refusal named, else the registry's figure; the gateway's `scarce` flag), the best and median rating of the USABLE models (the plan gives them, a probe did not see them refuse tool calls), and the price class (unknown counts as priced). `recommend` applies the rules and gives a code plus numbers for the reason; the thresholds are settings with defaults (`recommend:` block of the policy: `strong_quality` 70, `large_per_day` 1000, `small_per_day` 100, `priced_last_quality` 80, `priced_last_margin` 10):

| facts | `free:` | `paid:` |
|---|---|---|
| scarce allowance, best model >= strong_quality | `strong_last` | |
| scarce allowance, best model below it (a weak model never leads the strong lane) | `last` | |
| a medium or large allowance, or none known | `all` | |
| no usable free model | `off` | |
| no priced model | | `off` |
| best priced model >= priced_last_quality, or 10 points above the best free one | | `last` |
| any other priced model | | `off` |

`settle(current, recommended)` is the owner-set rule: a class the owner set is kept exactly, whatever the facts become; a class nobody chose (absent, or written by an earlier recommendation) takes the recommendation again when the facts change; what it returns as `changed` never contains an owner's choice. The card shows «рекомендовано · безкоштовні/платні: <лінія> · <причина>» (`row.recommended`). Tier 1 holds the cases the owner named (scarce + strong, large + medium, priced + strong, weak) and the owner-set rule.

NOT done, because it needs the setting to exist: (1) writing `settle`'s values into `lanes:` on a provider's first activation (a key saved, a sign-in, an enable) - `provider-apply` calls `recommend` + `settle` where it enables a provider; (2) the stored `owner_set` marker per class (`lanes.<basket>.owner_set: {free: bool, paid: bool}`), set by the panel request when the owner changes a class by hand; (3) the one-tap «застосувати» on the card when the setting differs from the recommendation (it sends the recommended value as an ordinary owner-less request, so it stays automatic); (4) re-evaluation whenever `provider-state` / `quota-watch` / `model-catalog` publish new facts (`provider-state` runs it per provider and `settle`s).

## Plan

1. One reader, `lane_policy.py` (gateway, beside `last_chance.py`): `setting(pol, basket, kind)` -> one of the four values; `members(pol, lane)`; `legacy(pol)` -> the three old views (`paid`, `lead`, `last_chance`) derived from `lanes:`. The planner and every other reader call it; nothing else parses the block.
2. `providers.yaml` gets `lanes: {basket: {free: <v>, paid: <v>}}`. Migration (a `rig/` script, md5-checked, backed up, rollback): `paid: true` -> `paid: all` (or `strong_last` where the basket is in `lead`/`last_chance` only), `paid: false` -> `off`; `lead: {b: n}` -> `strong_last`; `last_chance: {b: n}` -> `last`; the queue ORDER (the numbers) moves to `lanes.<basket>.order` unchanged; `last_hope:` is dropped. Verify with a read-only `model-plan --check` before and after: the same lanes (this run's preview harness, `.scratch/preview.py` pattern: old module vs new module on the live catalogue, diff of the lane lines).
3. Writers: `provider-apply` (`set_paid`, `set_last_chance`, `set_lead` -> `set_lanes`), `quota-watch`'s spend guard (`switch_off` writes `paid: off` for the basket), the panel request (`rigcore.panel.providers.provider_request`).
4. `/providers`: each card gets two rows, «безкоштовні моделі» and «платні моделі», each with four choices in Ukrainian (усі лінії / сильна разова лінія і остання надія / лише остання надія / вимкнено). Delete the three old switch rows.
5. Delete the old blocks from `providers.yaml`, `providers.example.yaml`, `model-setup` and the docs.

## Acceptance

- `providers.yaml` holds no `paid:`, `lead:`, `last_chance:` or `last_hope:`; one reader serves them all; the b525c8b (archive: «provider_map: one reader of the registry for the gates, the planner…») test passes (no provider name in the reader).
- A read-only `model-plan --check` on 104 before and after the migration gives the same lanes, line for line.
- Tier 1 for the reader and the migration, tier 2 for the panel request, tier 3 for the two rows at 1440 / 390 / 360, light and dark.

## Status 2026-10-06: the gateway half is written (not installed), the panel half is filed

Done in `devtools-stacks/litellm/lane_policy.py` (the one reader: `setting`, `queued`, `lead_marked`, `is_off`, `legacy`/`normalise`, `migrate`/`migrate_text`, `set_entry_text`, and the port of `recommend`/`settle`/`facts_of` that `provider-apply` calls on activation) and in the planner, `last_chance.py`, `quota-watch`'s spend guard and `provider-apply`'s writers. Reading choices where this text was ambiguous: a row of class `all` is a room-lane row and not also a queue row (as the free band of a split account always was); the strong lane's own rows are the classes set to `strong_last`; one `order` per provider (a separate `lead_order` only when the two old places differed); `lead:` alone migrates to `strong_last` for both classes, as the table above says; a class the old blocks set explicitly is recorded as `owner_set` by the migration. A policy with no `lanes:` plans exactly as before; the old blocks stay readable for any provider `lanes:` does not name. The migration is `rig/migrate-policy-to-lanes-gateway.py`, run only after the panel reads `lanes:`: see `rig-panel-2026-10-06-the-panel-reads-and-writes-the-lane-setting-the-gateway-now-understands.md`.

## Closed 2026-10-13 (triage): done

Evidence: `lanes: {free, paid}` (all/strong_last/last/off) provider-apply:489,1045, providers.yaml:127-152; panel a6b8b937 (archive: «panel: the lane setting per price class, real-unit quotas, spent/held…») (old-key readers not fully audited)
