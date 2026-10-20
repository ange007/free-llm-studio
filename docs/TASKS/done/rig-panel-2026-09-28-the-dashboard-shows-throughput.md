---
id: rig-panel-2026-09-28-the-dashboard-shows-throughput
project: free-llm
source: owner
severity: moderate
evidence:
  - "/dash had per-room detail (rooms, tasks, usage) but nothing answering 'how much is the rig actually
    getting done' - no merge count, no dispatch count, no read on whether rooms are ending with real
    work or empty, no timing, no idle-lane read. The owner asked for a 'Пропускна здатність' section
    naming exactly which record backs each number, over 1/7/30-day windows."
  - "Every figure has a real source already written for its own reason: reviews/*.decision.result
    (bridge.py's decision_result(), state==merged only from card_merge()'s own success path - its
    `results` argument is declared but never passed by any caller, so the project name has to come out
    of the Ukrainian sentence 'Злито в %s: %s. Гілку видалено, проект відпущено.' instead), a
    'file: <slug> merged, task moved to done/' git commit (bridge.py's
    _close_task_file_after_merge()), rig-autodispatch's own journal ('dispatched: room %s on %s/%s',
    'lanes in use: N of M', 'eligible (N), best first:'), the panel's own actions.log ('ok': True' and
    a 'cid' - rig-autodispatch's own _dispatch_line_made_a_room() rule, duplicated rather than
    imported since rig-autodispatch is a script, not a module), room-outcome-audit's room-audit.json
    (told/retried/replaced, each carrying its own kind: empty / committed_no_writeup / unknown), and
    dash_rooms()'s own rows (auto_fix_rounds, calls, refusals)."
  - "Parity checked before touching anything: live md5 on 109 changed under this task mid-flight
    (c5ac067d -> dcc6e538, an unrelated _release_worktree timeout fix, commit a2553a3 (archive: «fix: removing a room worktree over NFS gets ten minutes, so a slow…»)) - rebased onto
    origin/main and re-verified dcc6e538 == the repo copy before patching."
  - "Live numbers, /api/dash/throughput on 109, 2026-09-28T00:29:01Z (only 20 reviews/*.decision.result
    files exist on this host, spanning ~2026-09-24 to 2026-09-27, so the 7-day and 30-day windows read
    identically - an honest reflection of how little history exists yet, not a bug): 1-day window -
    2 tasks merged (2 done/ commits), 8 rooms started by the journal (10 by actions.log), outcomes
    empty=1/committed_no_writeup=5/unknown=2/replaced=0, dispatch-to-merge median 754 min (1 of 2
    matched), fix rounds median 1.0 (2 of 2 matched), calls/refusals 343/1 (2 of 2 matched); 7-day and
    30-day windows both - 6 tasks merged (2 done/ commits), 26 rooms started by the journal (46 then
    114 by actions.log), outcomes empty=1/committed_no_writeup=8/unknown=18/replaced=0, dispatch-to-
    merge median 3860 min (5 of 6 matched), fix rounds median 0.0 (6 of 6 matched), calls/refusals
    1038/2 (6 of 6 matched); lanes idle 4.12 h of the last 24 h (383 dispatch cycles read from the
    journal)."
  - "rig/panel-smoke (read-only, live, against http://192.168.1.232:8099 after install): 0 findings -
    no console errors, no raw i18n key, no horizontal overflow, no NaN/future date, on /dash with the
    new section rendered."
acceptance: "A 'Пропускна здатність' section renders near the top of /dash, right after health, for the
  last 1/7/30 days: tasks merged (decision records, cross-checked against done/-move commits, each
  source labelled), rooms started (rig-autodispatch's journal, cross-checked against the panel's own
  actions.log), rooms that ended with commits against rooms that ended empty (room-outcome-audit
  told+retried marks by kind, replaced/lane-failure marks counted apart), median dispatch-to-merge
  time, fix rounds per merged task, and calls/refusals per merged task - plus lanes-idle hours over the
  last 24h. A collapsed per-project breakdown sits under it (groupByProject()/wireGroupToggles(),
  panel.js). Every number carries a title= naming its own window and source; a figure this file cannot
  measure reads '—' with the reason, never 0. rig/mcp/rig_ops.py's rig_status() reads the same endpoint.
  Verified live on 109: parity held throughout (repo md5 == live md5 both before, dcc6e538, and after,
  d13d835d, the patch), /api/dash/throughput answers the real numbers quoted above, and rig/panel-smoke
  found 0 issues against the live page."
generated_by: claude-sonnet-5
proposed_on: 2026-09-28
---

# The dashboard shows throughput

`/dash` could say what a room was doing right now, in detail, but never how much the rig was actually
getting done - no merge count, no dispatch count, no read on whether a room's silence meant "nothing
happened" or "it committed and just didn't say so", no timing, no idle-lane read. Every number below is
a plain read of a record something else already writes for its own reason; nothing here is a new count
kept anywhere - a crash-lost `/var/lib/review-server` loses no history this section depends on beyond
what its own sources already carry.

## What was added

`devtools-stacks/host-scripts/review-server` (`/usr/local/bin/review-server` on 109):

- `throughput_merged_decisions()` - every `reviews/*.decision.result` with `state == "merged"`, project(s)
  parsed out of the Ukrainian merge sentence (the only place a project name reaches this file - the
  `results` field decision_result() accepts is never actually populated by any caller).
- `throughput_done_commits(days)` - `git log --all --grep="merged, task moved to done/"` across every
  project, the cross-check that does not depend on a decision.result existing at all.
- `throughput_journal_dispatches(days)` / `_tp_parse_lane_cycles()` / `throughput_lane_idle_hours(hours)`
  - `journalctl -u rig-autodispatch`, parsed for "dispatched: room %s on %s/%s" and for
  "lanes in use: N of M" paired with the "eligible (K), best first:" line that follows it.
- `throughput_actions_log_dispatches(days)` - the panel's own actions.log, the same
  `'ok': True` + `'cid'` rule rig-autodispatch's own `_dispatch_line_made_a_room()` uses, duplicated
  here (rig-autodispatch is a script, not importable; bridge.py must not be touched by this task).
- `throughput_audit_marks()` - room-outcome-audit's `room-audit.json`, flattened to one list so it can
  be filtered by `at` and bucketed by `kind` independent of rig-autodispatch's own "latest mark per
  task" rule (a different question: what a *dispatch* decision should read, not how many rooms ended
  each way in a window).
- `throughput_dispatch_to_merge_minutes()` / `throughput_fix_rounds_and_calls()` - join merges to the
  journal (by cid, full vs. its own 8-char prefix) and to `dash_rooms()`'s live rows (by cid) - a merge
  older than that 40-conversation-wide live window is reported as unmatched, never as zero.
- `_tp_project_breakdown()` / `dash_throughput()` - the per-project rows, and the one cached (30s)
  producer registered as `"throughput": dash_throughput` in the `/api/dash/<name>` dict.
- `PAGE_DASH`: a `<section data-block=throughput>` after health; `TAB_SPECS`'s `main` tab carries the
  block/need; `applyLang()` gained its head; `drawThroughput()` renders the table (window columns,
  every cell's `title=` naming its source) plus the collapsed per-project groups
  (`groupByProject()`/`wireGroupToggles()`, reused from panel.js, not duplicated); `boot()` calls it.

`rig/mcp/rig_ops.py`: `rig_status()` now also returns `"throughput": _panel_get("/api/dash/throughput")`.

Tests: `tests/test_throughput.py` (tier 1, ~20 cases - every parser and aggregator against a fixture,
including the "unreadable source reads as None, not zero/empty" rule for each of the five sources),
`tests/tier2/test_dash_throughput_api.py` (a fixture wide enough to exercise all three window
boundaries, both cross-checks, all four outcome kinds and the join to a live room, asserted against the
real HTTP response), `tests/tier3/test_panel_rendering.py::test_dash_throughput_table_matches_the_api`
(the rendered table's three window cells equal the API's own numbers, both viewports).

## Outcome (2026-09-28)

Acceptance met. Parity held before (`dcc6e538`) and after (`d13d835d`) the patch, installed via the
idempotent `rig/.rig-panel-2026-09-28-the-dashboard-shows-throughput.py` (temp file + `os.replace`,
`review-server.service` restarted, backup left as `.bak-the-dashboard-shows-throughput`).

`rig/run-tests` (Windows, Git Bash - counts as evidence per the 2026-09-28 update to the rig-change
skill; Linux hosts reachable from this session had neither `pytest` nor `node`, so only Windows ran):
tier 1 988 passed (pytest) + 28 passed (`node --test`), tier 2 28 passed, tier 3 29 passed + 1 skipped
(the sticky-header mobile case, by design). `rig/panel-smoke` against the live panel
(`http://192.168.1.232:8099`), after install: 0 findings.

First real numbers, `/api/dash/throughput` on 109, 2026-09-28T00:29:01Z - quoted in full in the evidence
above. Not exercised live: a window wide enough to actually disagree between 7 and 30 days (this host's
review history is only ~4 days deep so far) and a lane-idle-hours read of exactly 0 (the fixtured
0.05h/4.12h cases both exercise a nonzero idle read; the "no idle at all" branch is proven only by the
tier-1 fixture, not against production).
