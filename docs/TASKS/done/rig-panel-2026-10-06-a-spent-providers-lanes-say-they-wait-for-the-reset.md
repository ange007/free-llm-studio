# A spent provider's lanes say they wait for the reset

Owner, 2026-10-06: OpenCode Go is shown with "квоту вичерпано" and also "лейни: arbiter 2, code 2, plan 2, ...". LLM7 is shown the same way with "bulk 1, fast 1". Is it normal that a spent provider sits in lanes?

It is. The gateway keeps the provider's deployments in the lanes as fallbacks. `quota_gate.async_filter_deployments` removes them from every candidate list until the reset, so no call reaches them. The gateway journal says so: `quota_gate: opencode-go is out of the candidate lists until 2026-10-11 22:23 UTC`. A short per-model hold works the same way, for example LLM7's daily 429s: `hold LLM7_API_KEY codestral-latest for 900 s ... (429, as the 429 said)`. When the quota returns, the provider is back without a replan. The card does not say any of this, so the lane list reads as if the provider were serving now.

## Acceptance
- On a provider whose allowance is spent until a known reset, the lane line reads «лейни (чекають скидання до {date}): ...». The reset comes from the same `quota.spent_until` the chip uses.
- On a provider with live per-model holds (from `holds.json`, carried to the panel by `litellm-usage-push` beside the other gateway files), the card says how many of its models are held now and until when. It shows the earliest and the latest release.
- A per-model daily hold (for example LLM7) is not called "квоту вичерпано" for the whole provider while other models of that provider still serve. The chip reads "частина моделей утримується до {time}".
- One `rigcore/panel` function builds this from the carried files. No provider names in code. Tier 3 covers the line at 390 and 1440.

## Closed 2026-10-11

Built by a6b8b937 (archive: «panel: the lane setting per price class, real-unit quotas, spent/held…»): providers.html carries lanesLabelSpent ('лейни (чекають скидання до {until})') and the per-model held line (heldLabel / heldText); tests/test_panel_lane_held.py.
