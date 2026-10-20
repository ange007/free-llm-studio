---
id: rig-panel-2026-10-04-a-provider-card-keeps-what-you-typed-and-shows-the-save-result
project: free-llm
source: measurement
severity: important
evidence:
  - "devtools-stacks/review-panel/pages/providers.html (origin/main, byte-identical on LXC 109): `setInterval(boot, 120000)`,
    and `watchRequest()` calls `boot()` when a save is done. `draw()` rebuilds #providers with innerHTML; a card's open
    state is only the class `.open`."
  - "Live, 2026-10-04, headless Chromium on 109: three cards opened, then `boot()` - open cards 3 before, 0 after, at
    1440, 390 and 360 px. Values typed but not saved are gone with the old DOM."
  - "The live status line `[data-said]` (saved -> picked up -> route works) is re-written by `watchRequest` into the new,
    collapsed card, so the answer of a save is invisible exactly when it arrives; only a toast is left. A gateway answer
    slower than 2 min (the page itself says 'за хвилину-дві') loses the line mid-wait."
  - "Paid / last-chance / lead are checkboxes that act only on 'зберегти'; nothing marks a card as changed and unsaved.
    Screens: docs/research/panel-redesign-2026-10-04/shots-other/providers_desk_light_open_github.png,
    .../shots-other/providers_p390_dark_card_nvidia_full.png"
  - "Review: docs/research/panel-redesign-2026-10-04/other-pages-review.md, /providers, P1."
acceptance: "(1) a redraw (the 2-min timer, the post-save boot, a language switch) keeps every open card open and every
  typed value in place; the timer skips while any card is open with unsaved changes; (2) a changed card shows
  'не збережено' and a sticky bar 'зберегти · скасувати' (bottom of the viewport on a phone); (3) after save the bar
  becomes the status line and stays visible until the gateway's final answer; (4) leaving the page with a changed card
  asks first. Proven by a tier-3 Playwright test on LXC 109 against a fixture provider (no live key change): open two
  cards, type into a limit box, call boot(), assert both still open and the value kept; plus a screenshot of the status
  line after a fixture request reaches 'done', in docs/TASKS/evidence/<id>/."
generated_by: claude-opus-5.5 (other-pages review)
proposed_on: 2026-10-04
---

# A provider card keeps what you typed, and shows the save result

The providers page redraws itself every two minutes and again when a save finishes. Each redraw collapses
every open card and throws away what was typed. It also hides the new live status line inside a collapsed
card, at the moment that line has the answer.

Keep the operator's place across redraws: which cards are open, and the values typed but not saved. Mark a
changed card and give it a sticky save bar. Turn that bar into the status line after a save.

Out of scope:
- the header and state wording (rig-panel-2026-10-04-a-provider-says-its-real-state-and-the-next-step);
- the body layout (rig-panel-2026-10-04-the-provider-card-body-works-on-a-phone).

Do not press save on a real provider while testing.

## Outcome (rig, 2026-10-04)

Done. /providers redraws by patching, never rebuilding an open card.

- `patchKeyed` (panel.js, shared): a card that is open, changed or waiting on the gateway is only refreshed in
  its `[data-live]` slots; a closed clean one is replaced; a language switch rebuilds and carries state across.
- One definition of "changed" (`data-f` + baseline, `changedFields`, shared with /settings). A changed card shows
  "не збережено" and its own sticky bar (зберегти / скасувати); after a save the bar is the status line and stays
  until the gateway's final answer. The 2-minute timer skips while a card is changed; leaving asks first.
- Evidence: tier 3 on LXC 109 (`tests/tier3/test_provider_and_settings_pages.py`): a refresh and a language
  switch keep two open cards and a typed value; a redraw in the middle of a save keeps the status line.
  Fails on the old page. Screenshot: `docs/TASKS/evidence/<id>/providers_status_in_place_1440.png`.
- Two older tier-3 tests asserted the old behaviour (the redraw un-ticked the switch); they now assert the card
  keeps it.
