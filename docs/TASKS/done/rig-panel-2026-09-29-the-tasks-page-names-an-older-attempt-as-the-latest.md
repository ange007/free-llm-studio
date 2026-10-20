---
id: rig-panel-2026-09-29-the-tasks-page-names-an-older-attempt-as-the-latest
project: free-llm
source: measurement
severity: important
evidence:
  - "2026-09-29, /api/dash/tasks for libs/@foundation, foundation-i18n-15-locales-in-the-boot-bundle:
    `room.cid` is 15b65f2a (finished 2026-09-27, review asked changes after 1 round), and `prior_attempts`
    is {n: 1, last_cid: dff94626, last: 'finished: partial'}."
  - "actions.log shows the order is the other way round: '2026-09-28 00:16:25 room branch continues prior
    attempt dff94626 -> continuing ...'s own branch (previous attempt 15b65f2a)'. dff94626 is the newer
    attempt (133 calls, 'review asked changes, 4 rounds'), and 15b65f2a the older."
  - "99bee41 (archive: «fix: the panel sends a note to the task's latest attempt, not a…») (the panel sends a note to the task's latest attempt) was meant to fix exactly this;
    _reidentify_to_latest_attempt / _latest_open_attempt_cid pick the wrong one for this task."
  - "Not only the panel: measured 2026-09-29 01:26-01:35 UTC (found while proving rig-core step 00's
    live install), sweep_stale_runs re-gated kontrl-tariff-34 on record 16e641ba, whose worktree no
    longer holds the task branch ('no such file in the tree', 'Could not open input file: artisan'),
    while the branch is actually checked out in the escalation room aa43442d's own worktree - the
    same 'which attempt is latest' question that gate, regate and automerge all answer independently
    and inconsistently with the panel and with each other."
acceptance: "for every open task with more than one attempt, /api/dash/tasks names the attempt with the latest
  `created` (or the last 'continues prior attempt' link in actions.log) as `room`, and the others as prior;
  proven by a test built from this case (15b65f2a then dff94626) and by the live row for
  foundation-i18n-15."
generated_by: measurement
proposed_on: 2026-09-29
---

# The tasks page names an older attempt as the latest

The owner reads the room status, and sends notes, against the attempt the panel names. The wrong one
means the wrong status, and a note that goes to a dead conversation.

**Not just a panel bug.** The kontrl-tariff-34 measurement above shows `gate`'s own `sweep_stale_runs`
picking an older attempt record the same way `/api/dash/tasks` did for foundation-i18n-15 - so `regate`
and `automerge_conditions` (which read whatever `sweep_stale_runs` last touched) inherit the same wrong
answer, independently of the panel's own `_reidentify_to_latest_attempt`. Once
`docs/research/2026-09-29-rig-core-module-design.md`'s `records` module exists (step 08), it should own
one `latest_attempt(task)` function - by `created` / the actions.log handover chain, the same rule this
task's acceptance already states - and `gate`, `regate`, `automerge_conditions` and the panel's own
`_reidentify_to_latest_attempt`/`_latest_open_attempt_cid` should all call it instead of each keeping a
separate, drifting answer to "which attempt is latest".

## Closed 2026-09-29

Commits `3b1afa4` (archive: «fix: a task always resolves to its latest attempt, not its oldest…») (the shared rule) and `ac872ea` (archive: «fix: sweep_stale_runs never found kontrl-tariff-34's own task at all») (a live-only gap the first commit's own proof found:
`16e641ba`'s real record carries no `task` field at all). `rigcore.records.latest_attempt(task)`: the
still-open (not merged/parked/review_of/superseded_by) record for a task with the latest `created` -
`save_goal()` now stamps `created` once, the first time a record is written, and never moves it again.
File mtime/ctime is used only as a fallback for a record saved before this field existed - the actual
root cause of both measured bugs (`pick_recommended_attempt()`'s own tiebreaker, and the panel's
`item_of()`, both read `stat.st_mtime`/`st_ctime`, which a write to *either* record moves).

`bridge.py`'s `sweep_stale_runs` skips a stale record unless it is its own task's `latest_attempt()` -
deriving the task id from the branch (`branch_task_id()`, bridge.py's own version of review-server's
`task_id_from_branch()`) when the record itself has none, exactly `16e641ba`'s own shape.
`review-server` gained its own `latest_attempt(task)` wrapper (`rigcore.records` is not HOST_SAFE as a
whole, but this one function only reads goal-record files off disk); `_reidentify_to_latest_attempt`
and `_latest_open_attempt_cid` call it instead of `existing_task_branch()`, which is untouched and
still owns `continue_task_branch()`'s own, legitimately different, mergeable-then-reviewed-then-
healthy-tree recommendation.

Proof:
- **Linux, on 109 itself**, a real `git clone` of a full bundle, both commits in turn: `rig/run-tests`
  - `3b1afa4` (archive: «fix: a task always resolves to its latest attempt, not its oldest…»): tier 1 pytest 1,305 passed/4 skipped (parent `bde29f3` (archive: «docs: move rig-core steps 05 and 06 to done»), same clone technique: 1,296
    passed/4 skipped - the parent's count plus this commit's 9 new tests); tier 1 node --test 28/28;
    tier 2 32/32; tier 3 50 passed/2 skipped.
  - `ac872ea` (archive: «fix: sweep_stale_runs never found kontrl-tariff-34's own task at all»): tier 1 pytest 1,306 passed/4 skipped (+1, this commit's own new test); tier 1 node
    --test 28/28; tier 2 32/32; tier 3 50 passed/2 skipped.
  - All four tiers green both times.
- **Tests failing first**, confirmed by direct reproduction, not by inference: `test_rigcore_records_
  latest_attempt.py`'s 7 tests against the parent's `records.py` (`AttributeError` - the function did
  not exist); `test_stale_run_regate.py`'s 3 new tests against each commit's own parent bridge.py in
  turn (the worktree-loss case measured `count == 1`, not `0` - the older record really was regated;
  the branch-fallback case the same, `1` not `0`) - both confirmed by temporarily reverting the file,
  rerunning, then restoring.
- Live parity on 109: `install --ref <sha> --source-dir ...` for both commits in turn - live md5
  checked equal to the parent before each install; the container-side `import rigcore` check passed
  both times; `bridge.py`'s live md5 matches `git show HEAD:devtools-stacks/oh-telegram/bridge.py |
  md5sum` exactly after each. `review-server` deployed separately (it is not part of the rigcore
  package): backed up
  (`/usr/local/bin/review-server.bak-rig-panel-2026-09-29-the-tasks-page-names-an-older-attempt-as-
  the-latest`), `ast.parse`-checked before the swap, `os.replace`d in, `systemctl restart
  review-server` - live md5 `2357c9e8...` matches `git show HEAD:devtools-stacks/host-scripts/
  review-server | md5sum` exactly; `journalctl -u review-server` shows a clean start, no error.
- `docker logs --since Nm oh-telegram`: no Traceback, checked repeatedly across both installs and two
  goal-watch passes.
- `rig/panel-smoke` against the live panel: 0 findings, after each install.
- `automerge_conditions()` for the three named rooms (`479478ed-...`, `16e641ba-...`, `decbf9ea-...`):
  clean, structurally unchanged 7-category output both times.
- `goal-watch.service`: one full clean pass observed end to end under the final installed code
  (19:16:21 -> 19:29:54 UTC, "повернуто цілей: 0", "Deactivated successfully"), the real fleet, no
  Traceback - plus one earlier pass killed mid-flight (`status=137`) by this step's own `docker
  restart` during the first install, the same documented, expected collision every prior step's
  own install produces (goal-watch.timer is stopped for the swap; an already-running `docker exec`
  is not).
- **The task's own literal live proof, both halves, run against the real panel and the real gate
  after the final install:**
  - `/api/tasks` (the live panel, `https://127.0.0.1:8100/api/tasks` with the real panel token) now
    names `dff94626-35a1-4d2a-9811-c0344d58d988` for `foundation-i18n-15-locales-in-the-boot-bundle` -
    the newer attempt this task's own acceptance names, not `15b65f2a`.
  - `sweep_stale_runs(dry_run=True)` never reaches `16e641ba-10ae-425c-a12a-dcc4e81fbfea` at all (its
    own worktree does not appear among the candidates `run_still_valid()` actually probed, confirmed
    by the live log) - **deviation from the task's own literal wording**: real time passed between
    this task being filed and this step's own live proof, and the room named in the task's own
    evidence (`aa43442d`) has itself since been superseded - `recall_goal("aa43442d...")` now finds no
    record at all. `latest_attempt("kontrl-tariff-34-benefits-not-editable")` (the task id
    `branch_task_id()` derives from `16e641ba`'s own branch, since its record carries no `task` field)
    now correctly names `3e0b594c-7b38-41a0-b5fc-b3ef8c113c44` - the room genuinely holding that
    branch right now, confirmed by its own `branch` field matching `16e641ba`'s exactly, not merged/
    parked/review_of/superseded, and independently confirmed as the same room `/api/tasks` itself
    names for that task. The mechanism is proven live exactly as asked; the specific cid the fix
    resolves to has moved on with the fleet's own real work, which is the fix behaving correctly, not
    a gap in the proof.

Every acceptance item is proven; this file moves to `docs/TASKS/done/`.
