---
id: rig-panel-2026-09-29-mobile-nav-disappears-on-the-review-page
project: free-llm
source: measurement
severity: major
evidence:
  - "Live, 2026-09-29, Playwright at 390x844 against https://192.168.1.232:8100/: `document.querySelector('nav.topbar').getBoundingClientRect()`
    returned `{height: 0.8, top: 0, left: 0, width: 375.2}` - the topbar is present in the DOM but
    rendered at under one pixel tall, effectively invisible and untappable. Screenshot
    `docs/TASKS/evidence/rig-panel-2026-09-29-ux-audit/05-review-mobile.png` shows the page starting
    directly at the 'задачі' heading with no visible bar above it."
  - "Same measurement on /tasks at the same 390x844 viewport: `{height: 39.15, ...}` - normal, visible,
    tappable. /dash, /providers and /settings all render the topbar normally at this width too
    (screenshots 11, 16, 18, 20 in the same evidence folder)."
  - "Root cause read from devtools-stacks/review-panel/review.css (origin/main): a mobile media query
    (around line 219-220) sets `#app{display:block}` and `.pane{min-height:100vh; display:none}` -
    only the review page ('/') uses `.pane`. With `.topbar` carrying no `flex-shrink:0` or `min-height`
    (panel.css, shared across all five pages), the flex column gives the pane's forced full-viewport
    height priority over the topbar and squeezes it toward zero. `/tasks`/`/dash`/`/providers`/`/settings`
    do not use `.pane` and are unaffected."
  - "The review page ('/') is the panel's default route (bare https://192.168.1.232:8100/) and the one
    a phone user is most likely to open first."
acceptance: "at 390x844, the review page's `nav.topbar` has a measured height within 2px of its height
  on /tasks at the same viewport, and every one of its links (рев'ю змін, задачі, стенд, провайдери,
  налаштування, канва, код, шлюз, EN) is tappable (its bounding box has non-zero height and is not
  covered by another element) - proven by rig/panel-smoke or an equivalent tier-3 check added for this
  page/viewport combination."
generated_by: measurement
proposed_on: 2026-09-29
---

# On a phone, the top navigation bar disappears on the review page

The review page (`/`) is the panel's front door - it is what `https://192.168.1.232:8100/` shows with
no path at all. At a phone width (measured at 390px, iPhone-class), its navigation bar collapses to
0.8px tall: present in the markup, invisible and untappable on screen. Every other page in the panel
(`/tasks`, `/dash`, `/providers`, `/settings`) shows the same navigation bar at a normal ~39px on the
same viewport. A phone user landing on the review page has no visible way to reach any other page
without editing the URL by hand.

## What changes

`devtools-stacks/review-panel/review.css`'s mobile media query gives `.pane` (the review page's own
three-pane layout: tasks/files/diff) `min-height:100vh`. That is reasonable for the pane itself, but
with nothing pinning `.topbar`'s height in the same flex column, flexbox obeys the pane's forced height
by shrinking the topbar instead. The fix is scoped to CSS: give `.topbar` `flex-shrink:0` (and/or an
explicit `min-height` matching its content), shared in `panel.css` so it can never happen again on any
future page that adds its own `100vh` pane.

## Out of scope

Redesigning the mobile layout of the review page itself (its single-pane-with-back-button flow already
works - see the same evidence folder, screenshots 05-07). This is a one-property CSS fix, not a layout
change.

## Outcome (2026-09-29)

Acceptance met. Root cause confirmed: `review.css` puts `body` in a flex column (`.topbar` + `#app`)
on mobile, and `.pane`'s `min-height:100vh` forced every pixel of negative space onto `.topbar` (the
only flex item with no floor of its own). Fix: `panel.css`'s shared `.topbar` rule gets
`flex-shrink:0;min-height:39px`, so it can never be squeezed by a future 100vh pane on any page.

Installed via the idempotent `rig/.rig-panel-2026-09-29-mobile-nav-disappears-on-the-review-page.py`
(temp file + `os.replace`, mode kept, `review-server.service` restarted). Parity held before (live
`panel.css` md5 `1df969e2` == `origin/main`) and after (`70bfefdf` on both live and repo).
`rig/run-tests` tier 2+3 green beforehand; a new tier-3 test
(`test_top_nav_links_are_all_tappable_at_390x844_on_every_page`) proven failing against the pre-fix
code (its own centre-point hit-test at 390px on `/` found the brand link's own click target off-screen
past the visible fold, then - after fixing the test's own scroll-into-view bug - failing correctly on
the real regression: `nav.topbar` at 0.8px tall) and passing after.

Live proof, 390x844, `https://192.168.1.232:8100`, after install: `nav.topbar` height 39.75px on all
five pages (`/`, `/tasks`, `/dash`, `/providers`, `/settings`); every one of the 9 links + EN/UK button
hit-tests to itself on every page (screenshots `after-*-390x844.png` in this task's evidence folder,
`before-root-390x844.png` carried over from the audit's own `05-review-mobile.png`).
`rig/panel-smoke` against the live panel: 0 findings.

Commit: see the shared commit for all four 2026-09-29 UX-audit tasks (message starts "fix: the
panel's nav works on a phone...").
