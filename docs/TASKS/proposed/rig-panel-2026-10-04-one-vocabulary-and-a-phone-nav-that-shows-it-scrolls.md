---
id: rig-panel-2026-10-04-one-vocabulary-and-a-phone-nav-that-shows-it-scrolls
project: free-llm-studio
source: measurement
severity: minor
evidence:
  - "Live 2026-10-04, one concept, four words: 'смуга' (/dash Смуги агента, Ліміти), 'доріжка' (Простій доріжок, збій
    доріжки), 'рівень' (/dash Історія), 'лейн' (/providers)."
  - "Plural agreement: '3 кімната вже працювала', '6 кімната …' (/, /tasks, /dash), '1 відкритих задач' (/tasks),
    'червон(а/і)'; 'з parentом і чеканням' (/tasks lede); 'За проектом' (/dash) beside 'проєкт' elsewhere; 'Риґ'
    (/settings) beside 'rig' everywhere else; English values in Ukrainian lines: 'off', 'connected', '19d тому',
    'рев'ю: changes', 'остання: finished: done'; '0 днів тому'.
    docs/research/panel-redesign-2026-10-04/shots-other/tasks_p360_dark.png, .../shots-other/dash_p390_dark_tab0.png"
  - "The hand-over page (every page request on 8099 while TLS is up): English only, always dark, and at 390 px its box
    touches both screen edges. .../shots-other/handover_p390.png"
  - "Phone nav: the bar scrolls sideways and scrolls the active tab into view, which pushes FreeLLM and the first tabs
    off the left edge with no cue; канва / код / шлюз and EN are 26-28 px tall. .../shots-other/settings_p360_dark.png"
acceptance: "(1) one Ukrainian word for lane across the panel's own text (pick one; 'смуга' is the most used), 'проєкт'
  everywhere, 'rig' spelled one way; (2) a plural(n, one, few, many) helper in panel.js used by every count the panel
  composes, with a tier-3 check that renders 1, 3, 5 and 21 rooms/tasks and asserts the forms; (3) no English value
  inside a Ukrainian sentence the panel composes (grep the dictionaries and composed strings; agent prose excepted and
  marked lang=en); (4) the hand-over text is Ukrainian with English under it, has side padding, and follows the carried
  theme; (5) the phone nav shows a fade or arrow on whichever edge has more tabs, and every nav control is at least
  40 px tall. Proven by panel-smoke plus screenshots of each page at 360 px."
generated_by: claude-opus-5.5 (other-pages review)
proposed_on: 2026-10-04
priority: P2
estimate_h: 3
triage: "unverified (2026-10-13)"
---

# One vocabulary, and a phone nav that shows it scrolls

The pages the redesign keeps disagree on basic words, get Ukrainian plurals wrong in every composed count,
and leave English values inside Ukrainian lines. This is one pass over the shared dictionaries and
panel.js. It is not a redesign.

The phone nav part is the same need as top-fix 6 in visual-review.md. Do it once in panel.css, so the
redesign's pages inherit it.

Agent-written English is out of scope. That is
rig-panel-2026-09-29-small-polish-favicon-and-mixed-language-labels.
