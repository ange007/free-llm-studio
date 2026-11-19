---
id: rig-panel-2026-11-08-a-rooms-card-shows-its-runs-screenshots
severity: critical
priority: P0
project: free-llm-studio
status: proposed
source: owner-report
estimate_h: 4
depends_on: rig-apphost-2026-11-08-a-red-runs-screenshots-are-kept-with-the-run
files: devtools-stacks/app-host-scripts/sk-run, devtools-stacks/serverkit-mcp/server.py, devtools-stacks/rig-core/rigcore/panel/rooms.py, devtools-stacks/review-panel/pages/now.html, tests/test_panel_run_screenshots_2026_11_08.py
check: rig/slot-test <slot> tests/test_panel_run_screenshots_2026_11_08.py
evidence:
  - "The owner asked on 2026-11-08 whether the panel shows a task's test screenshots while they still exist; it shows none: a red run reaches the card only as text (test_fail_excerpt)."
  - "rig-apphost-2026-11-08-a-red-runs-screenshots-are-kept-with-the-run keeps them under /var/lib/rig-artifacts/<project>/<key>/<stamp>/ with an index.json."
acceptance: "tests/test_panel_run_screenshots_2026_11_08.py (new) fails before the change and passes after it: for a room with a stored run, the card's facts list its screenshots (test title, kind, url), newest run first; the image endpoint serves only a file named in that run's index (a name with '..' or '/' is refused); a room with none lists nothing; the rest of the panel tests stay green."
---

# A room's card shows its runs' screenshots

Once the app host keeps a red run's screenshots with the run (the task this depends on), the owner should see them where the run is
judged: on the room's card, under the red line, as thumbnails with the failing test's title; agent before/after shots beside them.

## What changes

1. sk-run: a read-only verb `artifacts <project> --in=<key>` (lists the runs and their index) and `artifact <project> <stamp>/<file>
   --in=<key>` (prints one file base64-encoded); refuses a path outside the key's directory. serverkit-mcp exposes both (the image stays
   in the stack's baked file: rebuild the stack).
2. `rigcore/panel/rooms.py`: the card's facts carry `screenshots: [{run, test, kind, url}]` for the room's tree key, newest run first, at
   most the last 3 runs; `GET /api/dash/screenshot?cid=&run=&file=` serves the PNG through the panel (token as every dash call), cached a day.
3. `review-panel/pages/now.html` (the card): a strip of thumbnails under the red run line, failure shots first, agent shots after;
   a click opens the full image. Strings through i18n (uk, ru, en).

## How to verify

`rig/slot-test <slot> tests/test_panel_run_screenshots_2026_11_08.py`, then `rig/slot-test <slot> --tier3` on the card page.

## Out of scope

Collection and retention (the task this depends on), Telegram, proj-test slots that belong to no room.
