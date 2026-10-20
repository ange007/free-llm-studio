---
id: rig-panel-2026-09-29-nested-clickable-rows-trigger-the-wrong-action
project: free-llm
source: measurement
severity: major
evidence:
  - "Live incident during this audit, 2026-09-29, https://192.168.1.232:8100/dash (Головне tab, 1440x900):
    the notices block read '▸ непрочитаних: 212 · найвища urgent · найновіше щойно · усього 1018,
    згорнуто за текстом' with a nested button 'позначити все прочитаним' (mark all read). A single
    click aimed at the row's expand toggle (Playwright: `getByRole('button', {name: '▸ непрочитаних:
    212'}).click()`, which targets the outer wrapper) instead fired the nested mark-all-read action.
    Immediately after, the same block read '▸ усе прочитано · найновіше щойно · усього 1018,
    згорнуто за текстом' - confirmed live and screenshotted
    (docs/TASKS/evidence/rig-panel-2026-09-29-ux-audit/15-dash-notices-markread-incident-desktop.png).
    There is no 'mark unread' control anywhere on the panel, so this is not reversible from the UI."
  - "The unread count was independently confirmed to be real and growing, not stale, in the same
    session: 211 on first read, 212 about a minute later, before the accidental click."
  - "The same nested shape recurs on /tasks: each project's group header (the row whose click toggles
    ▸/▾ to expand/collapse the project's task list) contains its own '⚙ налаштування' button in the
    same clickable row (confirmed via accessibility snapshot: `button \"⚙ налаштування\"` nested inside
    the same `group` as the expand toggle, for every one of the seven open project rows on /tasks).
    Not clicked during this audit, specifically to avoid a second incident, since it opens a
    settings-with-a-save-path surface."
acceptance: "on /dash, clicking anywhere on the notices summary row other than directly on the
  'позначити все прочитаним' button toggles the expand state and changes nothing else - proven by a
  test that clicks the row's text/arrow area and asserts the unread count is unchanged; the mark-all-read
  button itself is visually and spatially separated from the row (e.g. its own right-aligned control,
  not overlapping the row's click target). The same separation is proven for /tasks's per-project
  '⚙ налаштування' button against its group's expand/collapse toggle. Both proven by rig/panel-smoke or
  an equivalent tier-3 interaction test that asserts state-before/state-after equality for an
  expand-only click."
generated_by: measurement
proposed_on: 2026-09-29
---

# Nested clickable rows can trigger the wrong action

Two places on the panel put an action button (one that changes real state) inside the same clickable
row as a plain expand/collapse toggle: `/dash`'s notices block ("mark all read" inside the unread-count
row) and `/tasks`'s per-project header ("⚙ налаштування" inside the expand/collapse row). The first one
is not hypothetical - it happened during this very audit, live, on the real panel: an expand-click
landed on the mark-all-read button and read-marked roughly 212 real notices with no confirmation and no
way to undo it.

This is exactly the "pointer cancellation / target overlap" class of interaction bug: a user's intent
(expand a row to see what's in it) and a nearby destructive control (mark it all read / open its
settings) share enough of the same hit area that a normal click can hit either one, and the two do not
look meaningfully different from a glance.

## What changes

- Give the notices row's "mark all read" button its own, clearly separated hit target - not stacked
  inside the same header whose remaining area toggles expand. A short gap or a visually distinct
  placement (e.g., right-aligned with its own padding, or requiring the row to already be expanded
  before the button is reachable) is enough; no new interaction pattern is needed.
- Apply the same separation to `/tasks`'s per-project "⚙ налаштування" button.
- Consider whether "mark all read" deserves a lightweight confirm (a second click within N seconds, or
  an undo toast), given it just proved it can fire by accident with real consequences.

## Out of scope

Redesigning the notices block into a full triage inbox (severity/category filters, per-item mark-read)
- that is a separate, larger task
(`rig-panel-2026-09-29-the-notices-block-has-no-triage-only-a-count`). This task is scoped to making an
accidental click safe, not to rebuilding the block.

## Outcome (2026-09-29)

Acceptance met, both halves.

`/dash` notices: "mark all read" moved out of `#noticesToggle`'s own clickable div into a sibling
`.noticesHead` flex row (own right-aligned slot, `.noticesMarkBtn`) - live, measured after install at
1440x900, the toggle's own box (x 18-979.1, y 1142, h 18) and the button's box (x 989.1-1162, y 1142,
h 28) no longer overlap at all (a 10px gap). It also now asks first (`ask()`, `danger:true`, the same
confirm dialog every other real action on the panel uses) - cancelling leaves every notice unread,
confirming actually marks them read; both proven by a new tier-3 test, failing against the pre-fix
code (the button was inline in the text, no confirm existed) and passing after.

`/tasks` per-project "⚙ налаштування": `wireSettingsToggles()` now calls `preventDefault()` alongside
`stopPropagation()`. Measured: Chromium's own `<details>` toggle already respected
`stopPropagation()` alone here (the regression test for this passes against the pre-fix code too, in
both viewports) - no live incident was ever reproduced for this row, unlike the notices one. This is
still installed as a hardening guard against the same nested-hit-area shape, documented as such rather
than claimed as a reproduced bug.

Installed via `rig/.rig-panel-2026-09-29-nested-clickable-rows-trigger-the-wrong-action.py`
(review-server) and its companion `rig/.rig-panel-2026-09-29-dash-css-notices-separation.py`
(dash.css) - both idempotent, temp file + `os.replace`, `review-server.service` restarted.

Parity: `dash.css` held clean (md5 `9f616776` == `origin/main` before, `3c7e1476` after, live == repo).
`review-server`'s live md5 differed from `origin/main` at install time - another agent's uncommitted,
live-only change (`rig-bridge-2026-09-29-changed-files-are-not-checked-before-review`, card
validate/lint/autofix rendering, ~line 2740) was already installed and the service had been running on
it for several minutes. Per the rig-change skill's concurrent-agent rule, that change was never
touched or reverted: the anchors for this task's own edits were confirmed unique against the *current*
live file first (not just `origin/main`), applied on top of it, and the result still carries the other
agent's block byte-for-byte unchanged. The repo commit that carries this task's own fix is built from
`origin/main` plus only this task's own changes - not the other agent's still-uncommitted work, which
is theirs to commit. Live now runs both; the repo will match live fully once they commit their own
change too.

`rig/run-tests` tier 2+3 green beforehand (run separately, as the harness does; running tier2+tier3 in
one combined pytest session reproduces 2 pre-existing, order-dependent flaky failures unrelated to
this change - confirmed by reproducing the same two against an unpatched `origin/main` copy). Full
`tests/` also run on Linux (109, uv + Playwright's already-installed Chromium): 1273 passed, 1
pre-existing unrelated failure (`test_task_branches.py`, a `conftest` module-caching artifact,
reproduces the same way against unmodified code).

`rig/panel-smoke` against the live panel after install: 0 findings. Screenshots in this task's evidence
folder: `before-dash-notices-incident-desktop.png` (the audit's own accidental all-read state) and
`after-dash-notices-desktop.png` (the block expanded via a plain toggle click, the mark-all button
visibly separated to its own right-aligned slot).

Not exercised live: the actual accidental-click geometry from the original incident (that would require
clicking the real "mark all read" button on the real, production notices, which this session's
read-only rule forbids) - proven instead by the same shape, fixtured, in the new tier-3 tests.

Commit: see the shared commit for all four 2026-09-29 UX-audit tasks (message starts "fix: the
panel's nav works on a phone...").
