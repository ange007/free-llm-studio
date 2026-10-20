# Each provider card lists its models (expandable), with what the rig knows about each

Owner, 2026-10-05: the panel is missing an expandable list of models under each provider, with their ratings etc.

All the data already exists, in one place per fact. The page only reads it:
- `model-catalog.json`: id, context, max output, modalities, price/free (see the pricing task `rig-model-2026-10-05-a-models-price-comes-from-its-provider-and-the-paid-switch-only-gates-paid-models`), the quality index (overall + categories, `rating_source`), and `*_inherited_from` (6b2d83b (archive: «feat: a model's tools, context, output limit and modalities are…»)).
- `model-limits.json` (`plan_limits`): learned limits per window, usable on this plan (yes/no), tools verdict (measured / inherited / refused).
- `plan-membership.json` (6640a5f (archive: «feat: one quota state, one lane-membership setting, a /providers card…»)): which lanes each model is in, or the coded reason it is in none.
- `quota-state.json`: the provider's allowance and resets.
- the spend log via `llm-stats` / `model-health`: calls, failures and 429 share over 24 h; latency p90 (`latency_plan`).

## Acceptance
- Each `/providers` card has a fold «моделі (N)». It is collapsed by default, and on a phone it opens to a compact list. One row per model, best quality first, shows:
  - name and quality score;
  - context;
  - tools (✓ measured / ~ inherited from X / ✗ refused / ?);
  - free or the price;
  - its lanes, or why it is in none (in Ukrainian);
  - its 24 h calls / failed / p90;
  - "недоступна на цьому тарифі" when a limit of 0 was learned.
- Tapping a row expands it to: the categories (agentic, coding, reasoning, ...), the learned limits with their windows, and where each value came from (provider, inherited, measured).
- Rows can be filtered: in a lane / usable / all.
- The rows come from ONE `rigcore/panel` function that joins the files above. The page does no joining of its own. No provider names in code.
- Tier 3 at 1440 and 390/360, light and dark: no sideways scroll, 44 px targets, 11 px text, and a provider with 200+ models stays fast (rendered lazily on open).

## Outcome (2026-10-05, written, tested in a 109 slot, NOT installed)

`rigcore.panel.models.provider_models` is the one join (catalogue, learned limits, the plan's lanes, the written config for per-model lanes, the 24 h health, and the account's allowance kind from `quota-state.json`); `GET /api/dash/provider-models?provider=<id>` serves it when a card's fold is opened (the card payload carries only `model_count` and `model_split`). Page: the fold «моделі (N)», collapsed, 30 rows a chunk with «показати ще», filters (у лейні / доступні / усі), a tap opens categories and learned limits with their source. Tier 3 includes a provider with 250 models at 1440, 390 and 360, light and dark. Install: `rig/provider-models-list.py` after `rig-core/install --ref <sha>`.

Not in the join, by what the files hold: a per-model p90 (no panel-side file carries it; `health.json` has none today, the row shows a dash), and per-model lanes come from the written `config.yaml` because `plan-membership.json` only counts lanes per provider.
