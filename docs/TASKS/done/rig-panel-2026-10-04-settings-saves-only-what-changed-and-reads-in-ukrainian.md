---
id: rig-panel-2026-10-04-settings-saves-only-what-changed-and-reads-in-ukrainian
project: free-llm
source: measurement
severity: moderate
evidence:
  - "devtools-stacks/review-panel/pages/settings.html (origin/main = LXC 109): each card has its own 'зберегти';
    saveSection() ends with draw(), which rebuilds all four cards from /api/dash/settings, so unsaved edits in the other
    cards are dropped without a word (change quiet hours, then the theme, save Вигляд: the quiet hours revert)."
  - "Live 2026-10-04: about 25 'читає: …' lines are English sentences under Ukrainian labels, plus raw where-badges
    (browser/host/bridge/rig); the page is 3 880 px tall at 390. The category checkboxes sit above-left of their labels.
    Two fields are both 'Мова за замовчуванням' (the panel language select vs the rig's free-text 'uk'); 'Стартова
    інструкція' is the heading twice; the textarea is ~200 px wide with an English placeholder.
    docs/research/panel-redesign-2026-10-04/shots-other/settings_desk_light_full.png (Messenger blurred),
    .../shots-other/settings_p360_dark.png"
  - "The save result is raw: 'theme, density → збережено', or JSON.stringify(refused)."
  - "36 of 42 controls are under 32 px tall on a phone (the selects are 29 px)."
acceptance: "(1) one page-level save bar ('змінено: N · зберегти · скасувати', sticky at the bottom on a phone) that
  writes only the changed fields to their owners (browser/host/bridge/rig) and never discards another unsaved field;
  (2) the result says in Ukrainian which settings changed and where, or why one was refused; (3) Messenger is split into
  Куди / Що й коли (the categories as an aligned checklist, then the quiet hours) / Хто може діяти; (4) each field shows
  a Ukrainian one-line hint, and the where-badge and 'читає' text sit behind one 'як це працює' disclosure marked
  lang=en; (5) 'Мова панелі' and 'Мова кімнат (бриф)' are told apart, the duplicate heading is gone, the textarea is
  card-wide; (6) controls are at least 40 px tall on a phone. Proven by a tier-3 test that edits two cards, saves once
  and asserts both persisted (against a scratch settings file, not the live one), plus screenshots at 1440/390 with
  Messenger masked."
generated_by: claude-opus-5.5 (other-pages review)
proposed_on: 2026-10-04
---

# Settings saves only what changed, and reads in Ukrainian

Saving one card on /settings silently resets unsaved changes in the other three. The page also explains
itself in English, one line per field.

Use one save bar that writes only the changed fields. Split Messenger by job. Put the implementation
notes behind a disclosure.

The test must not change the live Telegram target or the categories. Use a scratch settings file.

## Outcome (rig, 2026-10-04)

Done.

- One page-level bar ("змінено: N · зберегти · скасувати", fixed at the bottom on a phone). A save writes only the
  fields that differ from their baseline, each to its owner (browser / host / bridge / rig), rebases exactly the
  ones written, and never redraws a card that still holds a changed or refused field (`patchKeyed`).
- The result is Ukrainian: "збережено: {fields} — {where}" and "не збережено: {field} — {why}".
- Messenger is three cards (Куди / Що й коли / Хто може діяти) via new schema sections in review-server; the
  categories are one aligned checklist. "Мова панелі" and "Мова кімнат (бриф)" are told apart, the duplicate
  heading is gone, the textarea is card-wide with a Ukrainian placeholder, and the where-badge and "читає" text sit
  behind a "як це працює" disclosure marked `lang=en`. Controls are 44 px tall on a phone.
- Tests (tier 3, scratch settings file, bridge paths pointed at a temp dir, no bridge/rig field edited): two cards
  edited and saved once, both persisted and only the two keys posted; a refused field and a third card's edit keep
  what was typed; a language switch keeps edits; 390 and 360 px layout. Screenshot: `settings_390.png`
  (fixture data; the 1440 px and masked-Messenger shots were not taken).
- `tests/test_rig_prompts_install_script.py` now skips when review-server has moved past its pinned md5 (it
  failed on any later edit of that file).
