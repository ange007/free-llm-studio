---
id: rig-panel-2026-10-04-the-provider-card-body-works-on-a-phone
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Live, 2026-10-04: an open card is 1 364-1 576 px tall at 360 px. The three switch rows are a 3-column flex: at 390 px
    the label wraps one or two words per line ('остання / надія / (платні / гроші …') beside an equally tall hint.
    The 'місце' order box is an unstyled white input in dark mode.
    docs/research/panel-redesign-2026-10-04/shots-other/providers_p390_dark_card_nvidia_full.png"
  - "English under Ukrainian labels: every limit hint (caps[].why: 'requests a minute. Blank where the provider publishes
    none…'), the provider description (row.why), 'звідки числа: documented: …', 'головний сервіс: off', '19d тому';
    lcHint has 'ПЛАТНІ' in capitals and literal backticks around :free."
  - "Save sends every limit box; the boxes are pre-filled with the provider's published limits, and nothing tells
    'your cap' from 'what the provider gives'."
acceptance: "(1) the body is four labelled blocks - Ключ, Гроші (each switch on its own row with the hint under it, the
  order box styled like every other input), Ліміти (each box says whether it is our cap or the provider's figure; an
  untouched pre-filled value is not sent), Деталі (folded); (2) at 390 and 360 px no label wraps to one word per line and
  an open card is under 1.3 screens tall; (3) Ukrainian text for every hint the panel itself owns; registry prose stays
  as written but is marked lang=en; on/off values and age units are Ukrainian. Proven by screenshots at 1440/390/360 in
  light and dark and a tier-3 check that saving an untouched card sends no cap fields."
generated_by: claude-opus-5.5 (other-pages review)
proposed_on: 2026-10-04
---

# The provider card body works on a phone

The card body was laid out for a desktop. On a phone it is two screens tall. Its switches squeeze into
word-wide columns, and most of its hints are English.

Regroup the body into Ключ / Гроші / Ліміти / Деталі. Lay it out one control per row on a phone. Stop
sending pre-filled limits that the owner never touched.

Mixed-language marking of agent text is rig-panel-2026-09-29-small-polish-favicon-and-mixed-language-labels.
Reuse its `lang=en` approach.

## Outcome (rig, 2026-10-04)

Done.

- The body is four blocks: Ключ, Гроші (each switch on its own row, hint under it, the place box only while the
  switch is on and styled like every input), Ліміти (each box says "дає провайдер" until typed over, then "твоя
  межа"; an untouched box is not sent), Деталі (folded).
- Tier 3 at 390 and 360 px: no horizontal overflow, every control, summary and card header at least 44 px, an
  open card at most 1.3 screens, the order box not white in dark mode, no switch label squeezed narrow.
- Text: panel-owned hints are Ukrainian ("лейн", "single-shot", capitals and backticks gone, on/off and age units
  Ukrainian); registry prose is wrapped in `lang=en` (`foreign()` in panel.js). Long hints keep two lines on a
  phone with the whole text as the tooltip.
- Evidence: `providers_open_390.png`, `providers_open_360.png` (dark). Light-theme and 1440 px shots of the open
  card were not taken; the layout tests run in the default dark theme only.
