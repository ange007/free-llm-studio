---
id: rig-panel-2026-10-04-settings-s10-the-page-is-grouped-by-what-the-owner-decides
project: free-llm-studio
source: measurement
severity: moderate
status: proposed
depends_on:
  - rig-panel-2026-10-04-settings-s01-one-registry-and-one-store
  - rig-panel-2026-10-04-settings-s02-autodispatch-mode-from-the-panel
  - rig-panel-2026-10-04-settings-s03-one-limit-for-rooms-at-once
  - rig-panel-2026-10-04-settings-s04-review-and-merge-knobs-leave-the-env
evidence:
  - "docs/research/panel-redesign-2026-10-04/shots-settings/settings-phone-dark.png: page 4,242 px tall at 390.
    Вигляд is first; the notice checklist detaches each box from its label, and labels break mid-phrase."
  - "The page has no control for how the rig works (dispatch, rooms, review, money). See
    docs/research/2026-10-04-settings-review.md section 6."
priority: P2
estimate_h: 4
triage: "registry has sections work/notify/look/operator only; the specified groups not verified. Unverified (2026-10-13)"
---

# The Settings page is grouped by what the owner decides

## What to do

1. Render the groups in this order: Робота, Перевірка і злиття, Гроші, Сповіщення, Вигляд, then two
   folded sections, "Що зараз діє" (read-only) and "Підключення". The layout and the Ukrainian labels and
   hints are in the research file, section 6.
2. Groups and labels come from the registry, with no per-setting markup.
3. Make every switch one row: box, label, hint under the label, 44 px tall on a phone.
4. Show the history line per group ("змінено: …, коли · повернути").
5. "Що зараз діє" shows:
   - lane heads;
   - pauses and bans with return times;
   - today's caps against usage;
   - step budgets;
   - auto-merge size limits;
   - failed timers.

## Acceptance

- Screenshots at 390 and 1440, light and dark, are taken on 109 with non-GET requests blocked and digits
  masked.
- On the phone, "Автозапуск задач" is visible without scrolling.
- Every switch's box and label share one row.
- There is no horizontal overflow.
- The page is shorter than today's 4,242 px with the folds closed.
- Every visible label and hint is Ukrainian when the page is uk.
