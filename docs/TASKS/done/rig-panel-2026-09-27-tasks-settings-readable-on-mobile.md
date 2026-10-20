---
id: rig-panel-2026-09-27-tasks-settings-readable-on-mobile
project: free-llm
source: owner
severity: moderate
evidence:
  - "Owner report, live screenshot of /tasks at 390x844 (2026-09-27, review-server md5 71f2b976...): the
    group header's <summary> put the project name, a long status summary, the automation <select> and a
    bare \"1 ⌄\" <select> in one row, squeezing the summary to a 1-3-words-per-line column."
  - "Same screenshot: the \"паралельно безпечний\" checkbox floated alone, centred, on its own row, label
    pushed to the right; the number select next to it carried no label at all."
  - "Same screenshot: the top nav (.topbar, panel.css, shared by all four panel pages) wrapped onto 3
    rows at 390px."
acceptance: "at 390px every settings control in a project's group header carries a visible label; the
  group header's status summary is never narrower than 60% of the viewport; the top nav is one row,
  scrollable, on every page; the parallel-rooms select is disabled while \"безпечно паралельно\" is
  unticked - all four proven by tests/tier3/test_panel_rendering.py and by a live Playwright pass
  against http://192.168.1.232:8099/tasks at 390x844 and 1440x900."
generated_by: owner
proposed_on: 2026-09-27
---

# /tasks settings are unreadable at 390px, and the top nav wraps onto 3 rows

## What changed

`devtools-stacks/host-scripts/review-server` (PAGE_TASKS, the `/tasks` page's own inline style/script):

- The group header (`<details class=grp><summary>...`) is three rows now, always:
  1. chevron (native `<summary>::before`) + project name + task count (`span.hd`);
  2. the status summary (`reasonSummary()`), full width, its own line (`.grp-line2`,
     `flex-basis:100%` inside the flex `<summary>`) - never squeezed beside a `<select>` again;
  3. a settings strip (`.grp-settings`) with three **labelled** controls, each with its own "(?)"
     tooltip (`.qm`, native `title`): "автоматизація: [вимк/авто-рев'ю/авто-мерж]", "кімнат паралельно:
     [1 кімната/2 кімнати/3 кімнати]", "☐ безпечно паралельно".
- The strip is collapsed by default, behind a small "⚙ налаштування" toggle per group, remembered per
  project the same way `groupOpen()` remembers the task list itself (`grpSettings:tasks:<project>` in
  `localStorage`, a separate key - opening the task list and wanting to see its settings are different
  reasons to click).
- The "кімнат паралельно" select is `disabled` outright while "безпечно паралельно" is unticked, with
  the reason in its own tooltip; `wirePolicySelects()` keeps the select's `disabled`/`title` in lockstep
  with the checkbox the moment it changes (saved, refused by the server, or the confirm dialog
  dismissed), without a full re-render.
- Every control is at least 36px tall (`select.policy{min-height:36px}`, `.grp-field{min-height:36px}`),
  and each labelled field is one atomic flex unit (`flex-wrap:nowrap` on `.grp-field`) so a 390px wrap
  never splits a label from the control it names - only whole fields move to the next line.
- The safe checkbox's own label reads "безпечно паралельно" now (was "паралельно безпечний", floating
  centred with nothing beside it); its tooltip states the kontrl/vicus example by name (shared test
  database, so not parallel-safe).

`devtools-stacks/review-panel/panel.css` + `panel.js` (shared by all four panel pages):

- `.topbar` scrolls sideways at `<=640px` (`overflow-x:auto;flex-wrap:nowrap`) instead of wrapping to a
  second/third row.
- `drawTopbar()` scrolls the active tab into view (`scrollIntoView({inline:"nearest",block:"nearest"})`)
  after every redraw, so a person never has to guess which way to swipe.

## Proof

- **Parity before patching**: live `/usr/local/bin/review-server` md5 `71f2b9764b1822d73d4ae441c8fe974e`
  equalled the repo's `devtools-stacks/host-scripts/review-server` on `origin/main`; same for
  `panel.css`/`panel.js` against `/usr/local/share/review-panel/` - confirmed again immediately before
  installing.
- **Tests**: `rig/run-tests` (tiers 1-3) before install, `--tier 4` after, both in the worktree only.
  Tier 1's 7 pre-existing failures (`test_hygiene.py`, `test_ceiling_handover_keeps_one_branch.py`) were
  reproduced against an unmodified `origin/main` checkout in a throwaway worktree - unrelated to this
  change (Windows/git-bash environment quirks with non-ASCII git output), not a regression. Four new
  tier-3 tests added to `tests/tier3/test_panel_rendering.py`, one per acceptance clause, all passing at
  both 1440x900 and 390x844:
  - `test_tasks_group_settings_controls_all_carry_a_visible_label`
  - `test_tasks_group_summary_is_not_narrower_than_60pc_of_the_viewport`
  - `test_top_nav_is_a_single_row_on_every_page`
  - `test_tasks_parallel_rooms_select_is_disabled_until_safe_is_ticked`
  Tier 4 (`rig/panel-smoke` against the live panel, read-only): 0 findings.
- **Live pass**: installed via `rig/.rig-panel-2026-09-27-tasks-settings-readable-on-mobile.py` (whole-
  file, marker-guarded, `.bak-*` kept), `systemctl restart review-server` on 109, clean log. Post-install
  md5s equal the worktree's own (`review-server` ba05845f, `panel.css` 1df969e2, `panel.js` c4f143bd).
  Playwright MCP against `http://192.168.1.232:8099/tasks`, `grpOpen:`/`grpSettings:`/filter localStorage
  keys cleared before and after:
  - opened `vicus`'s settings strip live - all three fields labelled, the parallel-rooms select visibly
    disabled (it is not marked parallel-safe: it shares a test database with `kontrl`), tooltip text
    read back via `evaluate()` matches the text above;
  - the mobile nav bar (390x844) showed one row, `провайдери`/`налаштування` reachable by scroll, not by
    a third row; navigating to `/settings` at 390px scrolled the active tab fully into view by itself.
  - screenshots in `docs/TASKS/evidence/rig-panel-2026-09-27-tasks-settings-readable-on-mobile/`:
    `tasks-mobile-390x844-collapsed.png`, `tasks-mobile-390x844-settings-open-vicus.png`,
    `tasks-desktop-1440x900-settings-open-vicus.png`, `nav-mobile-390x844-settings-active-scrolled.png`.
  - viewport reset to 1440x900 at the end, per instructions.

## Out of scope

- The `/settings` page's own per-project schema labels (`project_policy_schema()`, still reading
  "паралельно безпечний: %s") were left as they are - that text is server-side bookkeeping for the
  generic settings schema, not shown to the owner (the /tasks page is where these controls actually
  render; `/settings` only links there, `projectsMoved`).
- `rig/panel-smoke` does not itself clear `grpSettings:*` (only `grpOpen:*`) - a pre-existing gap in that
  script, not touched here; it runs a fresh browser context each time so it did not matter for this pass.
