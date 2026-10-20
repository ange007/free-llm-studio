---
id: rig-panel-2026-09-27-three-tier-3-gaps-the-test-agent-left
project: free-llm
source: measurement
severity: minor
evidence:
  - "The test agent that built tests/tier3 (Playwright rendering) named three behaviours it did not get
    to: sticky group headers not overlapping their first item after scrolling halfway, filter chip
    counts matching what clicking the chip actually shows, and /dash's own summary cards matching the
    APIs they are built from."
  - "review.css's own comment (.grp>summary) names the exact historical bug this class of test guards
    against: a group header once stuck at a stale top:96px offset (left over from when .head/.chips
    lived in the same scroll container as .grp), painting over its own group's first row the moment
    that group reached the top of the list - already fixed, but never proven by an automated test."
  - "drawChips() (review-server) prints counts[name] for every filter chip regardless of which one is
    active, and visible()/drawTasks() filter TASKS by the same filterBucket() the counts were computed
    from - true by construction, but likewise never asserted end-to-end against the rendered page."
  - "drawCards() (review-server, /dash's 'Разом' section) builds cardRunning/cardRooms/cardOpen/cardDone
    from /api/dash/rooms and /api/dash/tasks - a plain pass-through in places, never proven against a
    fixture with a known room/task count."
acceptance: "three new tests/tier3 cases, each passing against the current code: (1) a sticky group
  header's own bounding box does not overlap its own first row's bounding box at the exact moment that
  group becomes the one stuck at the scroll container's top edge; (2) for every review-page filter chip,
  the number printed on the chip equals the number of rows the page actually shows once that chip is
  clicked; (3) /dash's cardRunning/cardRooms/cardOpen/cardDone equal the counts a fixture's
  /api/dash/rooms and /api/dash/tasks would give directly."
generated_by: measurement
proposed_on: 2026-09-27
---

# Three tier-3 gaps the test agent left

`tests/tier3/test_panel_rendering.py` proved the review/dash/tasks pages load without console errors or
raw i18n keys, have no horizontal overflow, and render sane dates - but never touched three specific,
previously-fixed-by-hand behaviours the owner asked to be pinned down with real bounding-box/DOM
comparisons rather than a visual read.

## What was added

- **Sticky group header vs. first row** (`test_review_sticky_group_header_never_overlaps_its_first_row`,
  desktop viewport only - at review.css's own 900px breakpoint `.scroll{overflow:visible}` moves the
  scrolling context to the document and puts `.grp>summary` in the same top:0 layer as `.topbar`, a
  materially different question this test does not claim to answer). Two fixture projects
  (`demo-proj-a`/`demo-proj-b`), both opened; rather than a percentage-of-scroll guess, the exact
  `<details>` boundary between them is read from the DOM (unscrolled) and `#tasks.scrollTop` set to
  precisely that offset - the instant project B's header becomes the one stuck at the container's own
  top edge. Its own first row's top must be at or after the header's own bottom.
- **Filter chip counts** (`test_review_filter_chip_counts_match_what_clicking_the_chip_actually_shows`):
  for each of the five chips (`needsYou`/`worksAlone`/`merged`/`noBranch`/`all`), click it, read the
  number printed on the chip itself and the `tasks-sub` line ("N / total"), assert they agree - proven
  for both a populated bucket and one left at zero.
- **/dash summary cards** (`test_dash_summary_cards_match_the_apis_they_are_built_from`): three fixture
  rooms (`add_conversation`, 2 running + 1 finished) and four `docs/TASKS/*.md` files (3 open + 1 in
  `done/`) under a fixtured `PROJECTS_ROOT`; the four unformatted-integer cards
  (cardRunning/cardRooms/cardOpen/cardDone) must read 2/3/3/1. Scoped away from cardTokens/cardRoomShare
  (go through `mtok()`/a percentage) and cardCalls/cardFailed (need a full `usage.json` snapshot) - none
  of which this fixture needs to prove the pass-through itself.

## Outcome (2026-09-27)

Acceptance met. `pytest tests/tier3`: 15 passed, 1 skipped (the sticky-header case on the mobile
viewport, by design - see above), both at 1440x900 and 390x844 where applicable. Full suite unaffected:
tier-1 784/784 (excluding a pre-existing, unrelated `test_hygiene.py` gap - five failures already present
before this session touched anything, filed separately if not already), tier-2 18/18.
