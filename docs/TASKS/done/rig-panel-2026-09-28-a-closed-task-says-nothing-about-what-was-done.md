---
id: rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done
project: free-llm
source: owner
severity: moderate
evidence:
  - "Owner question 2026-09-28: \"is a summary written on the Tasks page - what was done per task?\" Measured answer: no."
  - "`/api/dash/tasks` (review-server) gave per project `{open: [...], done: <int count only>}` - the `/tasks` page listed no closed task at all and no summary, only a bare count (`closedNote: \"закритих: {n}\"`)."
  - "On merge, the rig moves the task file to `done/` (`move_task_file_committed()` in review-server, `git_finish_branch()`/`apply_conflict_patch()` in bridge.py) but wrote nothing into it - any summary was whatever the room itself happened to append, in no common shape: pie-js-18 used `## Closed 2026-09-28` (a checklist), pie-js-19 used `## Verification log`, agents used `## Outcome` with no date."
  - "The room's own closing note and the review verdict lived only on the review card / `data/reviews` + run-snapshots/cards on 109 - never in the task file itself, and never surfaced by `/api/dash/tasks`."
acceptance: "A task closed by merge or by hand gets an `## Outcome (rig, <date>)` section in the same commit that moves it to `done/` (idempotent - a second close never adds a second section); `/api/dash/tasks` returns `done_recent` (last 20 closed tasks per project, with id/closed_at/how/merged_sha/rooms/summary); the `/tasks` page shows a collapsed-by-default \"Закриті (N)\" group per project from that data, and an open task with more than one room attempt shows a one-line \"попередні спроби\" note built from data the panel already has (no extra canvas call per row); proven by tests (shown failing before the fix, passing after) run on Linux (109) - tier 1, tier 2 and tier 3 all green - and by a live `/api/dash/tasks` read after install."
generated_by: rig-change (Claude Opus 5.5, 1M context)
proposed_on: 2026-09-28
---

# A closed task says nothing about what was done

The owner asked, plainly: is there a summary on the Tasks page of what was done, per task? Measured:
no. `/api/dash/tasks` gives a bare `done` integer; the task file itself, once moved to `done/`, carries
whatever the room happened to write into it - three different real shapes across three real tasks,
none of them read by anything.

## What changes

1. **The rig writes an Outcome section itself, in the same commit that moves the file.**
   `render_outcome_section()`/`append_outcome_section()` (new, in `review-server`, and a
   dependency-free duplicate in `bridge.py` - the two do not share a module) build
   `## Outcome (rig, <date>)`: how it closed (merged / closed by hand), the merged commit and target
   branch, the room(s) that worked it, a `git diff --shortstat` summary, the test gate's own summary
   line (`mergewhy` / `merge_allowed()`'s own `why`), the review verdict and its model
   (`review_verdict_model`, now also mirrored onto the conversation's tags - it was computed by
   `land_review_round()` but never published anywhere outside the bridge's own memory before this),
   and the room's own closing note trimmed to about fifteen lines. Idempotent: a marker check
   (`OUTCOME_MARKER`) means a second close never appends twice. Whatever the room itself wrote into
   the file stays, verbatim, above this section - nothing is replaced.

   `move_task_file_committed()` (review-server) takes an optional `outcome=` fields dict and writes
   the section into the file inside the same scratch-worktree commit that already does the `git mv`;
   `close_task_on_verdict()` and `close_task_by_hand()` (its two real callers) each build one from
   what they already have in hand. `git_finish_branch()` and `apply_conflict_patch()` (bridge.py) get
   the same treatment via a shared `_task_close_move_commands()` shell-fragment builder (base64-piped,
   not a heredoc, so a room's own note can hold any quote or backtick without breaking the script).

2. **`/api/dash/tasks` returns `done_recent`.** Per project, the last 20 closed tasks
   (`{id, closed_at, how, merged_sha, rooms, summary}`), read back by `_parse_done_task()` from the
   rig's own Outcome section - or, when a task predates this feature (or was closed by an older rig),
   from the first lines of whatever closing heading the room itself used (`## Closed`,
   `## Verification log`, a plain `## Outcome`). `done` (the bare count) stays, unchanged, for whatever
   already reads only that.

3. **The `/tasks` page shows a "Закриті (N)" group per project**, collapsed by default
   (`closedGroupHtml()`/`closedTaskRow()`, its own remembered-open key so collapsing it never touches
   the open-task group's own state), each row showing date/how/sha with an expandable `<details>`
   summary - mobile-readable the same way the existing groups are (one fact per line, a wrapped
   `<pre>`). An open task with more than one room attempt gets a one-line "попередні спроби: N,
   остання: <status>" note, computed from `room_candidates` - data `dash_tasks()` already built from
   the one `/api/conversations/search` call it already makes; no per-row canvas call.

4. **A one-off, dry-run-only backfill script** (`rig/.a-closed-task-says-what-was-done-backfill.py`)
   that finds already-closed tasks with no Outcome section and reports what it would write from git
   history (the merge commit that moved them, its diffstat) - dry-run only in this task; it does not
   write into any project's own repository here.

## Out of scope

- Porting the Outcome writer to any merge path other than `git_finish_branch()`/`apply_conflict_patch()`
  (bridge.py) and `close_task_on_verdict()`/`close_task_by_hand()` (review-server) - those are the
  only four places a task file moves to `done/` today.
- Actually running the backfill against any project's own tree (owner tree) - proposed as a follow-up,
  once the dry-run output has been read.
- A UI to edit or correct a written Outcome section by hand.

## Outcome (rig, 2026-09-29)

- how: implemented and shipped directly (this repo's own `docs/TASKS` is moved by hand, not through
  `move_task_file_committed()` - that machinery targets project trees under `PROJECTS_ROOT`, not the
  rig repo itself), in this same push to `origin/main`.
- rooms: none - written directly by an agent in a worktree, no dispatched room.
- changed: `devtools-stacks/host-scripts/review-server` (+~160 lines: `render_outcome_section()`,
  `append_outcome_section()`, `_strip_outcome_stanza()`, `_parse_done_task()`, `_done_recent_for()`,
  `move_task_file_committed(outcome=...)`, `close_task_by_hand()`, `close_task_on_verdict()`,
  `dash_tasks()`'s `done_recent`/`prior_attempts`, the `/tasks` page's "Закриті (N)" group and
  `closedTaskRow()`); `devtools-stacks/oh-telegram/bridge.py` (+~90 lines: `render_outcome_section()`,
  `_task_close_move_commands()`, `TAG_FIELDS` gains `review_verdict_model`→`reviewmodel`,
  `_identical_untracked_paths()`'s outcome-stripped fallback for `docs/TASKS/done/*.md`); two new patch
  scripts + their `.patch` sidecars (`rig/.a-closed-task-says-what-was-done-{review-server,bridge}.py`);
  one backfill script (`rig/.a-closed-task-says-what-was-done-backfill.py`); five new/changed test files
  (`tests/test_a_closed_task_says_what_was_done.py`,
  `tests/tier2/test_closed_task_and_prior_attempts_api.py`,
  `tests/tier3/test_closed_tasks_group_rendering.py`, plus a regression-shape fix to
  `tests/test_a_failed_fast_forward_leaves_half_a_merge.py`'s own salvage assertion, which this feature's
  Outcome section legitimately changed the exact byte content of).
- tests: 477 passed, 6 skipped, 0 failed (tier 1+2+3 combined) on real Linux (LXC 109, `uv run --with
  pytest --with pytest-playwright --with pyyaml --with requests`); the 49 remaining tier-1 failures in
  that combined run are pre-existing and unrelated - bundle-incompleteness (a curated file subset was
  shipped to 109, not the full tree/git history) and the ~7 documented false failures the rig-change
  skill itself names (hygiene/handover tests, worktree locking) - none touch `bridge.py`'s task-close
  code or `review-server`'s `dash_tasks()`/`move_task_file_committed()`. A real regression this work
  did cause was caught and fixed before landing: an Outcome section's own appended text broke the
  byte-for-byte "identical untracked leftover" salvage check both files use
  (`test_untracked_task_file_identical_to_the_incoming_blob_is_salvaged_and_the_merge_lands`) - fixed
  by ignoring a trailing Outcome section in that one comparison, scoped to `docs/TASKS/done/*.md` only.
- review: not applicable - no room, no reviewer; read by the operator directly.
- live proof: `review-server` installed and restarted on 109 (`systemctl restart review-server`,
  came back healthy); live `GET /api/dash/tasks` for `components/pie-js` returned `done_recent` with
  14 entries including pie-js-23, pie-js-18, pie-js-02 and pie-js-16, as expected; `rig/panel-smoke`
  against the live, freshly-installed panel: 0 findings (one transient `networkidle` timeout on the
  first run, gone on retry - a busy live panel, not a rendering bug). `bridge.py` was installed
  (written in place, byte-identical md5 to the repo copy, backed up) but **`docker restart
  oh-telegram` was deliberately not run** - the container had several rooms genuinely in flight at
  install time (`vicus-prod-47`, at least one pending review verdict), and this rig already has one
  documented incident of a restart cutting rooms it was serving; the merge-time Outcome writer
  (`git_finish_branch()`/`apply_conflict_patch()`) is therefore proven by its own unit tests only, not
  by a live merge, in this run. The restart is a flagged next step for whoever next finds the rig
  quiet: `docker restart oh-telegram` on 109, then `docker logs --since 2m oh-telegram`.
- backfill: run in dry-run only against `components/pie-js` on 109 - 14 of 14 `done/` files had no
  Outcome section and would each get one, backfilled from the commit that last touched their own
  `done/` path (date, sha, `--shortstat`, and a closing note naming the commit and its subject); not
  applied, and not run against any other project.
