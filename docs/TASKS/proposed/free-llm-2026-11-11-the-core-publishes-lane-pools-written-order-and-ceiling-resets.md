---
id: free-llm-2026-11-11-the-core-publishes-lane-pools-written-order-and-ceiling-resets
project: free-llm
status: proposed
source: owner
severity: major
priority: P1
estimate_h: 6
generated_by: operator
proposed_on: 2026-11-11
evidence:
  - "docs/research/2026-10-22-decisions-without-one-owner-audit.md F16: the rig keeps its own lane lists (rigcore/lanes.py PEER_LANES, review/independence.py REVIEW_POOL and AGENT_POOL, review/static.py REVIEW_CAPABLE_LANES, panel/rooms.py MAIN_TIERS, panel/allmodels.py CLIENT_LANES, split.py LANE/FALLBACK_LANE, common/ladder.py STRONG_LANE/PAID_LANE/LAST_CHANCE_LANE/DEFAULT_WORK_LANE/RESOLVER_LANE); core lane_roles.ROLES['lead'] said paid: no while independence lets lead be paid"
  - "usage.json lead.queue (2026-11-11) lists github_copilot first (the policy's order) while the written lead head is another model"
  - "rig panel allmodels.status_of words the money ceiling's end as 00:00 UTC while core lane_policy.money_ceilings counts the provider's own day (day_window)"
acceptance: "the core publishes the three documents below on every planner run / provider-state run; core tests/lane-pools-published.py holds that the published pools equal lane_roles and that the written order is the config's; the rig reads them (the rig half is its own agent's)"
check: "python3 tests/lane-pools-published.py"
files: litellm/lane_roles.py, litellm/modelplan/lane_rules.py, litellm/modelplan/write.py, litellm/model-usage-json, litellm/provider-state, litellm/lane_policy.py
---

# The core publishes lane pools, the written lane order and the money ceiling's reset

Core half of the last "decided in more than one place" items (owner, 2026-11-11). The rig agent switches its readers to these names; the names
are fixed here first so both halves can ship apart. Every document is additive (contract version 1 stays).

## What the rig reads (the published names)

1. Lane roles and pools: `guard.json` key `lane_roles` (written by `model-plan`, `modelplan.lane_rules.publish_roles`, beside `lane_floors`):
   - `lane_roles.lanes.<lane>` holds, besides `client`, `shape`, `tools`, `category`, `why`, `patience`, `rooms`: `paid` (`any` | `tail` | `no`: where a
     priced row may stand on the lane), `paid_by_design` (bool), `steps` (bool), `few_calls` (bool) and `pools` (the pool names the lane is in).
   - `lane_roles.pools`: `{pool: [lane, ...]}`, each list in the pool's own order (the first is the one a caller takes when it takes one):
     `work` (the lanes a room works a task on and is moved between sideways: rig `PEER_LANES`), `start` (where a room starts when nothing routed it:
     `DEFAULT_WORK_LANE`), `escalation` (the rung a room on a work lane escalates to: `STRONG_LANE`, `split.FALLBACK_LANE`), `resolver` (`RESOLVER_LANE`),
     `presiding` (`split.LANE`, `independence.LEAD_LANE`), `review` (every lane a review may run on, preferred first: `REVIEW_POOL`), `agent_review`
     (those a room runs steps on: `AGENT_POOL`), `static_review` (a review round's rotation, the one-completion reviewer first: `REVIEW_CAPABLE_LANES`),
     `paid_rung` (`PAID_LANE`), `last_resort` (`LAST_CHANCE_LANE`), and the ones read off the role fields: `loop` (`lane_roles.loop_lanes`), `client`
     (`client_lanes`: `CLIENT_LANES`), `paid` (role `paid` is not `no`), `paid_by_design`.
   - `lead` is `paid: any` in the core now (its marked providers' priced rows lead it in the owner's order), so `independence` letting `lead` be paid is the core's answer.
2. The written lane order: `guard.json` key `lane_order` (written by `model-plan` after it writes the config): `{version: 1, written, lanes: {lane:
   [{alias, provider, model}, ...]}}`, head first, every lane the config holds. `usage.json` `lead.queue` and `last_chance.queue` take it: the
   providers in the lane's written order, each `{provider, order (the policy's number or null), place (1 = the head's provider), model (its first
   written link)}`, then a marked provider with nothing written (`place: null`).
3. The money ceiling's reset: `providers-state.json` `providers.<id>.money_ceiling` = `{usd, resets_at (epoch: the end of the provider's own day,
   `day_window`), reset_label ("00:00 UTC", or "00:00 <zone> (HH:MM UTC)"), day_zone (null = UTC)}` for an account the policy's `paid_daily_usd:`
   names. The panel words the end from `reset_label` / `resets_at`, never "00:00 UTC" of its own.

## Also in this batch (core only)

- One reading of the owner's paid switch: `lane_policy.paid_accounts(pol)` (and `paid_switches(pol)`, the map) - right for a policy that holds only
  `lanes:` (the live one has no `paid:` block) as for a normalised one; every core reader calls it (ratchet in `tests/lane-pools-published.py`).
- C10 follow-up (`free-llm-2026-11-10-drop-the-legacy-route-reads-of-the-three-stores`).

## Core half done (core 7a3e88c, installed 939ef2d8, 2026-11-11)

- Shipped: core main 8b9f6f0..7a3e88c (pinned in rig 939ef2d8), `CORE_PIN` on 104 7a3e88c. `lead` is `paid: any` also under the live policy's old
  `paid_tiers` (they never named it; `lane_roles._legacy`); the planner's config goldens did not change, guard.json's did (the new keys).
- Live on 104 and in the rig's mirror (CT 109 `/mnt/mega/free-llm-studio/devtools-stacks/litellm/`) after one planner write: guard.json `lane_roles.pools`
  (14 pools) and `lane_order` (77 lanes); usage.json `lead.queue` now `opencode-go` (place 1, the written head `openai/kimi-k3.1-pro`) ... `github_copilot`
  (place 5) where it listed `github_copilot` first; providers-state.json `providers.vercel.money_ceiling` = `{usd 0.15, resets_at, reset_label "00:00 UTC", day_zone null}`.
- `lane_order` is written by the full planner write (`model-plan --apply --write`) only, not by `--adapt` (timeouts): measured 2026-11-11 the full write
  had last run 8 h before; the order between two full writes is the last one's.
- Left for the rig agent: the readers (rigcore `laneroles`, panel `allmodels.status_of` / providers card, usage.json queue on the panel). The rig's own
  `room_plan` (strong, reasoning) and the Telegram `menu` list have no core pool: they are rig purposes; `panel_main` is `loop` + `client`.

## Core half done (core 7a3e88c, installed 939ef2d8, 2026-11-11)

- Shipped: core main 8b9f6f0..7a3e88c (pinned in rig 939ef2d8), `CORE_PIN` on 104 7a3e88c. `lead` is `paid: any` also under the live policy's old
  `paid_tiers` (they never named it; `lane_roles._legacy`); the planner's config goldens did not change, guard.json's did (the new keys).
- Live on 104 and in the rig's mirror (CT 109 `/mnt/mega/free-llm-studio/devtools-stacks/litellm/`) after one planner write: guard.json `lane_roles.pools`
  (14 pools) and `lane_order` (77 lanes); usage.json `lead.queue` now `opencode-go` (place 1, the written head `openai/kimi-k3.1-pro`) ... `github_copilot`
  (place 5) where it listed `github_copilot` first; providers-state.json `providers.vercel.money_ceiling` = `{usd 0.15, resets_at, reset_label "00:00 UTC", day_zone null}`.
- `lane_order` is written by the full planner write (`model-plan --apply --write`) only, not by `--adapt` (timeouts): measured 2026-11-11 the full write
  had last run 8 h before; the order between two full writes is the last one's.
- Left for the rig agent: the readers (rigcore `laneroles`, panel `allmodels.status_of` / providers card, the panel's queue). The rig's own `room_plan`
  (strong, reasoning) and the Telegram `menu` list have no core pool: they are rig purposes; `panel_main` is `loop` + `client`.
