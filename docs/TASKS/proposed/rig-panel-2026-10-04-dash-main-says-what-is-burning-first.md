---
id: rig-panel-2026-10-04-dash-main-says-what-is-burning-first
project: free-llm-studio
source: measurement
severity: moderate
depends_on:
  - rig-panel-2026-09-29-the-notices-block-has-no-triage-only-a-count
evidence:
  - "Live /dash 2026-10-04: Головне is 11 blocks (3 544 px desktop, 5 576-5 748 px phone) in the order the code grew;
    'Задачі' repeats /tasks, which is linked right above it; 'За проектом' and 'Ціна задачі' are two per-project
    collapsed lists; each notice is 15 px bold, louder than the 14 px section headings.
    docs/research/panel-redesign-2026-10-04/shots-other/dash_desk_light_tab0_full.png"
  - "The Головне tab badge '286' is the unread-notice backlog drawn as a red alarm, at 2.02:1 contrast in dark mode."
  - "Маршрутизація is 9 419 px on desktop and 17 061 px at 360: a second, read-only providers list with English
    descriptions cut mid-word and Mistral 'працює' at 16 of 16 failed; about 40 of the ~50 'Здоров'я маршрутів' rows are
    100 % / 1.00. .../shots-other/dash_desk_dark_tab1_full.png"
  - "Історія: a US axis ('4am … 12pm', '10/3/26'), legend values '--' until hover (a phone cannot hover), two y-scales
    with no label saying which line uses which. .../shots-other/dash_desk_light_tab2.png"
  - "English in Ukrainian lines: 'шлюз: connected', 'the canvas holds 40 conversation(s): 2 machinery, 38 work'."
acceptance: "(1) Головне opens with the health pills, then one 'що горить' list (failed units, failing or exhausted
  providers, degraded lanes, paid limits near their cap; empty means a green 'нічого не горить'), then Разом with
  units, then throughput collapsed to one 7-day sentence, then the notices; the Задачі, За проектом and Ціна задачі
  blocks leave (project figures belong to /tasks, later /projects); (2) the tab badge counts only critical unread
  notices of the last 24 h; (3) Маршрутизація's providers block lists only providers with a problem and links to
  /providers; healthy routes fold behind 'ще N здорових'; (4) Історія uses 24-hour uk-UA times, shows the latest values
  without a hover, and labels both axes. Proven by panel-smoke on 109 and screenshots at 1440/390 in both themes;
  Головне under 3 000 px tall at 390."
generated_by: claude-opus-5.5 (other-pages review)
proposed_on: 2026-10-04
priority: P2
estimate_h: 2
triage: "dash.html still 2096 lines, eleven blocks; Now page covers health but not the trim. Unverified live (2026-10-13)"
---

# /dash Головне says what is burning, first

design.md moves Головне's health line and its rooms to Now, and keeps the rest of /dash "as it is". The
rest is eleven blocks in the order the code grew. A red badge counts a backlog, and two tabs are thousands
of pixels of healthy rows.

Trim it to "is anything burning, and what does it cost". Leave the per-project figures to /projects.

Related tasks:
- The notices triage is rig-panel-2026-09-29-the-notices-block-has-no-triage-only-a-count. This task only
  changes the notices block's size and the badge.
- Degraded lanes come from rig-panel-2026-10-03-the-panel-shows-which-model-serves-each-lane.
- Demo stacks go to rig-panel-2026-09-29-live-apps-and-demos-have-no-page.

Do not move Кімнати here. Slice 2b moves it to Now.
