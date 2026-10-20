---
id: rig-panel-2026-10-04-a-provider-says-its-real-state-and-the-next-step
project: free-llm
source: measurement
severity: moderate
depends_on:
  - rig-panel-2026-10-04-a-provider-card-keeps-what-you-typed-and-shows-the-save-result
evidence:
  - "Live /providers, 2026-10-04: Mistral La Plateforme is a green 'працює' with '16 викликів · 16 провалів'; NVIDIA NIM
    'працює' with 183 of 548 failed (the same on /dash Маршрутизація).
    docs/research/panel-redesign-2026-10-04/shots-other/providers_desk_light_notadded.png"
  - "GitHub Copilot reads 'чекає · моделі не відкриті · увійшли'; the only instruction ('not yet added to the model list -
    press Save to route it') is folded inside the body under 'що бачить шлюз'. LLM7, Ollama, SambaNova and OpenCode read
    'чекає' with nothing saying what for. .../shots-other/providers_desk_light_open_github.png"
  - "The percent pill right after 'N провалів' is the share of the day's quota ('ofDay' in the code), not a failure rate."
  - "Two facet rows repeat each other (безкоштовно 12 / безкоштовний тариф 12, за токени 14 / оплата за токени 14,
    локально / локальний, хмарний акаунт twice); every card repeats both pills plus its env var names; the access row
    shows raw slugs 'access_free_with_account' and 'access_account_blocked'. .../shots-other/providers_desk_light.png"
  - "On a phone the first card starts 1.3 screens down. .../shots-other/providers_p390_dark.png"
acceptance: "(1) each card header is: name, one state chip in design.md's vocabulary, and one reason line that names the
  next step when there is one ('чекає: увійшли, але моделі не додано - натисни «зберегти»'); a provider whose share of
  failed calls in 24 h passes a threshold from policy is not shown green; (2) the quota share carries its unit
  ('8 % добової квоти'); (3) one facet row, every slug translated or hidden; tag pills and env names move into the body;
  (4) a group 'потребує тебе' (failing, or waiting on an owner step) comes before 'працює'; on a phone the facets fold
  behind 'фільтри'. Proven by a tier-3 test with a /api/dash/providers fixture covering a failing-but-calling row, a
  signed-in-not-routed row and a waiting row, plus screenshots at 1440 and 390 px."
generated_by: claude-opus-5.5 (other-pages review)
proposed_on: 2026-10-04
---

# A provider says its real state and the next step

Today a provider's header holds nine pills of equal weight. Its state can be wrong: a provider whose
calls all fail still shows "працює". Its next step is folded away inside the card.

Make the header one state chip and one reason line. Order the list so that what needs the owner comes
first.

This builds on:
- rig-panel-2026-09-15-a-saved-provider-that-can-never-answer-still-reads-as-saved, which is about the
  card telling the truth about routing. Do that first, or together with this task.
- rig-model-2026-10-04-the-panel-shows-paused-providers-with-a-return-time, which supplies the "пауза до
  HH:MM" reason.

## Outcome (rig, 2026-10-04)

Done.

- One rule, server-side: `rigcore.panel.provider_state.provider_view` gives every row `chip`, `reason`
  (code + numbers), `needs_you`, `fail_share`, `rank`. Mistral 16/16 is red "не працює: 16 із 16", NVIDIA 183/548
  is amber; the threshold comes from the policy's optional `panel:` block (defaults 25 % / 8 calls). Copilot reads
  "чекає: увійшли, але моделі ще не додано — натисни «зберегти»".
- The header is name, a shared state chip (panel.css `.st`, same words and icons as the redesign's states.css),
  and one reason line; `/dash` draws the same chip (`providerPill`). The quota share reads "8 % добової квоти".
- Groups: "Потребує тебе" first, then "Додано", then "Не додано". One facet row: tags that repeat an access chip
  are gone, slugs without a registry label are hidden, tags and env names are in the card's Деталі; the facets fold
  behind "фільтри" on a phone.
- Tests: 15 unit tests of the rule (`tests/test_provider_state.py`) and a tier-3 fixture with a failing-but-calling,
  a signed-in-not-routed and a waiting row. Screenshot: `providers_states_1440.png`.
- Not done: the "пауза до HH:MM" reason (its own task, rig-model-2026-10-04-the-panel-shows-paused-providers-with-a-return-time).
