---
id: free-llm-panel-2026-10-20-the-models-table-says-which-chips-are-paid
project: free-llm
source: measurement
severity: low
status: done
resolved_on: 2026-10-20
outcome: "a chip says what the gateway can do with the model: a priced (or unknown-price) row is available only where the provider's paid lane
  setting allows it in some lane and the account is not past its money ceiling; else the chip is `$`, paid off, and sorts after the models usable
  now and after those that return. Held by tests/test_panel_allmodels.py, tests/tier2/test_all_models_api.py and tests/tier3/test_all_models_page.py."
generated_by: the agent that built the per-model /providers table (feat/models-table-by-model)
---

# The per-model table's first screen was priced models the gateway will not use

Measured on a copy of the live mirror (2026-10-20, first version of the per-model table): the first rows were `claude-fable-5`, `claude-opus-5.5`,
`claude-sonnet-5.5`, `claude-fable-5.1`, `claude-opus-5`, `gpt-6-sol`, ... - priced rows at OpenRouter (paid setting off) and Vercel (paid last, a
$0.15/day ceiling), drawn as ○ "available now" and sorted first. The gateway will not use them, so "available" was false, and a chip said nothing
of price.

Done (same branch, `feat/models-table-by-model`):

1. **A chip's state is "can the gateway use it now".** `allmodels.status_of` reads the provider's paid lane setting (`lane_setting`: `all`,
   `strong_last`, `last`, `off`; the page's own reading of the gateway's `lane_policy`). A priced row, a subscription's row or a row of unknown
   price (the lane policy counts it as priced) at a provider whose setting is `off` is a new state, `paid_off` («платна, вимкнено» / "paid, off"):
   not available for the sort, the "available now" filter, the count in the heading or "what to take now". Where the setting allows it in some
   lane it is judged like a free row: available, held, or spent - past the owner's money ceiling the gateway holds the account until 00:00 UTC,
   which is already the provider's "spent" reading.
2. **`$`.** A chip of a model that is not free carries a `$`: in place of the circle when paid is off, after the name when a lane may use it (the
   popover then says which: every lane, the strong single-shot lane and last chance, or last chance only, beside the lanes it holds there).
3. **Default order:** free and usable now, then paid usable through every lane (`paid: all`), then paid allowed only as a last resort (`last`,
   `strong_last`), then usable after a reset (held or spent somewhere), then paid-off and refused; each by coding rating.
4. **"What to take now"** takes only chips that are available, so it agrees with them by construction (a test holds it): free ones first, then
   priced ones allowed in every lane, then last-resort ones, which therefore appear only to fill the places the free ones leave; each is marked `$`.
5. **The gateway's own refusal evidence.** A route with a recent (7 days) 4xx that names access, tier, payment or "not served" in the gateway's own
   records is ✕ with the reason, whatever the settings say: the verify's direct call (`bench-big.json` `tools_direct_note` / `big_error`), the probe
   (`probe.json`) and the log's own class (`health.json` `kinds_24h`: `entitlement`, `payment`, `auth`, `gone`, with no answer in the day). A later
   success through the gateway (`ok_24h`, or a `tools_ok` verdict dated after it) clears it. Measured on the live mirror: all 8 Vercel rows of
   bench-big carry such a note (HTTP 403 "Free tier users do not have access ...", 404 "not found").

Not done, and no longer needed: a remembered "free only" default - the first screen is now what the gateway can use.
