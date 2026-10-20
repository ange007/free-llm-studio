---
id: rig-tests-2026-10-19-the-panel-browser-tests-run-nowhere
project: free-llm
source: operator
severity: major
priority: P1
estimate_h: 3
depends_on: []
evidence:
  - "2026-10-19, panel controls ship (852f3ef9 (archive: «Merge branch 'feat/panel-project-task-controls' into ship/panel»)): tests/tier3/test_task_controls_page.py was written but never run, because `rig/slot-test` does not run tier 3. tests/tier3/test_projects_page.py and test_task_page.py did not run against the change either; every tier 3 test errored at setup in the agent's slot."
  - "The shared venv /root/rig-test-venv on CT 109 has no Playwright. The money-ceiling agent built a private /root/money-pw-venv (playwright 1.63.0) just to run its tier 3 tests by hand."
  - "rig/panel-smoke needs a local `uv run --with playwright`, which the no-local-tests rule forbids on the operator machine. The operator checked the new buttons by hand through the Playwright MCP instead."
  - "testmon (`--affected`) and `--full` never select tier 3, so a page regression ships green."
acceptance: "(1) `rig/slot-test <slot> --tier3 [files]` runs tier 3 browser tests on CT 109 in the shared test tree, with Playwright and Chromium in /root/rig-test-venv (one install, a pinned version that matches the cached browser), memory-capped like the other seats. (2) `--full` runs the tier 3 suite too, or prints in its summary that tier 3 did not run. (3) rig/panel-smoke runs from slot-test on CT 109 against the live panel (read-only: it opens pages and presses no buttons) and is the operator's post-ship check. (4) The private /root/money-pw-venv is removed. (5) The tier 3 tests that exist today run green or are fixed."
generated_by: operator
proposed_on: 2026-10-19
---

# The panel's browser tests run nowhere

Tier 3 tests check the pages in a real browser. No runner on the rig executes them, so `--full` passes while a panel page is broken. Today a whole set of panel controls shipped with its browser tests unrun, and the operator checked it by hand.

## Outcome (2026-10-19, branch feat/slot-test-tier3)

1. `rig/slot-test <slot> --tier3 [files]` runs tests/tier3 on CT 109 (host half: `rig/pt.py` mode `tier3`): one narrow seat, `-n 1` (one pytest worker, one
   Chromium), 25 min limit, short tracebacks. Playwright **1.63.0** (+ greenlet 3.5.6, pyee 13.0.1, typing-extensions 4.16.0, nothing else touched) is installed in
   `/root/rig-test-venv` and pinned in `rig/pt-install.sh`. It matches the Chromium already cached in `/root/.cache/ms-playwright` (`chromium-1243` /
   `chromium_headless_shell-1243` = Chrome for Testing 153.0.8010.12): no download was needed (`pt-install.sh` downloads only if that build is missing).
2. `--full` does **not** run tier 3 and says so: its summary ends with "tier 3 ... NOT RUN by this mode" (`TIER3_NOTE`, also for `--baseline`). Chosen because a whole tier 3 is
   624 s on one worker against 347 s for the full suite: with it `--full` would be ~16 min (347 + 624 s) instead of ~6. Follow-up: `rig-tests-2026-10-19-tier-3-takes-ten-minutes-on-one-worker`.
3. `rig/slot-test <slot> --panel-smoke [url]` runs this tree's `rig/panel-smoke` on CT 109 against the live panel `https://127.0.0.1:8100` (25 s, 0 findings). It is now read-only by
   construction (every non-GET/HEAD/OPTIONS request is aborted and reported; a control named like an action is not pressed; long token-like strings are masked in findings). Fixed in it:
   a chip in a closed group was clicked with a 30 s timeout (259 s run, 8 false findings) and a "paused until 2026-11-01" quota date was reported as a future date.
   `docs/OPERATOR.md` (test runs section, the ship steps of the controls) and the rig-change skill name `rig/slot-test <slot> --panel-smoke` as the post-ship step.
4. `/root/money-pw-venv` removed (nothing referenced it).
5. Tier 3 on this tree: 258 passed, 1 skipped, 0 failed (624 s). Before: 32 failures in 16 tests. Page bugs fixed, each with a note: `rig-panel-2026-10-19-waiting-task-buttons-are-unreadable`,
   `-the-priority-box-on-a-project-is-under-a-thumb`, `-the-task-title-has-no-width-while-a-room-works`. Stale tests updated to the pages as they are now: settings "Робота" group (12 settings,
   the first two scoped by `data-key`; a switch's target is its label), operator card (4 knobs), models fold (the recommendation is published in providers-state.json), queue block
   (a real hold code, `audit_unknown`, and a lane gauge is `lane <name>`), "Працюють:" with a no-break space, severity words (`велика`, `критична`), a project's third label (priority),
   and the audit tests: an audit mark alone holds nothing since 2026-10-15 ("retry by cause"), so a give-up is a park in the fixtures, and the task page's clear button waits while a room works the task.
   One other thing the fixtures showed: `room-audit.json` with a `told` entry that is a bare string (not a mark dict) makes `/api/inbox` answer 500 (`task_cause_fields`); no writer produces it, so it is left alone.
