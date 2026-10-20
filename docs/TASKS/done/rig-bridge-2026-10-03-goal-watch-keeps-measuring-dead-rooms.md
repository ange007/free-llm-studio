---
id: rig-bridge-2026-10-03-goal-watch-keeps-measuring-dead-rooms
project: free-llm
source: measurement
severity: important
evidence:
  - "Read-only analysis 2026-10-03: goal-watch re-supervises ~58 finished or dead rooms every ~40 min (~109 passes
    each; 5123 'план закритий' lines), re-running sk-run each time (1099 pie-js and 1043 @foundation measurements) and
    repeating 'коміт: … стоїть на master' up to 509 times per room. 82 worktree dirs remain under /mnt/mega/.worktrees."
  - "sk-run answers 'declares no toolchain and has neither package.json nor composer.json' or 'worktree
    …/.worktrees/<cid8>/<project> does not exist' ~1500 times; these become test_unmeasured on live rooms too
    (c13feea2, c3edc6c6, 94b176d9, 955deafd), which now blocks their merge as 'done over an unmeasured run'."
  - "poster-gen runs `npm test` inside a PHP container: exit 127 'npm: not found'."
  - "Paused rooms dc8598cc, de9f914d, 0877cd56 sat 68 h on our own InterruptEvent from before 47d7377 (archive: «fix: a room our own message paused is run again»); rerun-after-
    inject only acts at inject time, nothing sweeps older pauses. 0 'inject:' log lines since the fix."
acceptance: "(1) goal-watch stops supervising a room that is finished and past its hand-off, or whose worktree is gone;
  one final record, no further sk-run; (2) sk-run reports a missing tree as 'room retired', not a project defect, and
  an empty tree is diagnosed (why it sees no toolchain) and fixed; (3) a project's test command runs in a container
  that has its toolchain (poster-gen: node, not the PHP image); (4) a sweeper re-runs a paused room whose last event is
  our own injected message followed by InterruptEvent, once, with a notice; (5) tests for 1, 2, 4; journal volume
  from goal-watch drops by an order of magnitude, measured before/after."
generated_by: measurement
proposed_on: 2026-10-03
---

# goal-watch keeps measuring dead rooms

The watcher spends its passes re-measuring rooms that ended days ago, and the measurements it makes for live rooms
often cannot see the tree, which now blocks them from merging.


## Outcome

Proven cause (goal-watch journal on 109, 6 h, 2026-10-03: 2,975 lines). The measurement of a finished room is
idempotent per head, but a room that could not be measured was asked again on every pass: the trees of those rooms
are gone or are the `git init` skeleton the agent server makes of a released path (docs/TASKS/done/
rig-bridge-2026-09-30-a-released-worktree-comes-back-as-an-empty-git-init.md). Top lines: `план закритий` 205,
`про злиття вже питали` 106, `рев'ю вже схвалило` 104, `прогін ... declares no toolchain` 46+34 (pie-js,
@foundation), `коміт: ... стоїть на master ... не комітю` ~100 (the skeleton stands on master), each followed by a
`test_unmeasured` record that blocks the room's merge. poster-gen has no package.json: `npm run test` ran in its
PHP container ("npm: not found", 127). VM 105 was in `io-error` while this was written, so the live trees could not
be listed; the skeleton cause is read from the sk-run code path and the 09-30 outcome, not from a live tree.

Fix:
- **(1) stop supervising.** `rigcore.git.room_tree_retired` (a room with a recorded own tree whose tree has no `.git`
  link file); `gate_run` answers `room retired: ...` for it with NO sk-run, records it once as `test_unmeasured`, and
  goal-watch skips the whole measuring chain and `git_commit_task` for it. goal-watch also records `settled_head` /
  `settled_sig` where the pass reaches "nothing can happen until the branch moves" (merge already asked, waiting for
  fixes on the same head, two voids, empty branch) and then skips the room silently for GOAL_WATCH_SETTLE_SECONDS
  (6 h) unless the head or a gating field of the record changed. The hand-over line is printed once. A reviewer start
  still re-adds the tree (`ensure_task_tree`), after which the next pass measures normally.
- **(2) sk-run** (host 105, install script): a missing tree and a tree with only a `.git` directory are refused as
  `room retired: ...` with the cause, `tree-rm` still removes a skeleton, "declares no toolchain" now names what the
  directory holds.
- **(3) poster-gen**: `npm` for a component that declares a toolchain but has no package.json prints npm's own
  `Missing script` line and `---EXIT:1---` without starting a container; the gate takes that to its no-suite
  fallback (syntax check). NOTE the acceptance sentence said "node, not the PHP image": poster-gen has no npm
  suite at all, so it is no longer run in any container instead of in a node one.
- **(4) sweeper**: `rigcore.room.sweep_interrupted_pause`, called by goal-watch for a `paused` room: newest meaningful
  events = a user MessageEvent then an InterruptEvent (not a PauseEvent, not the pause+interrupt of a server
  restart), the interrupt at least 120 s old, not already answered (`interrupt_rerun` = the interrupt's timestamp)
  -> `canvas_run` once and a room notice.

Tests: `tests/test_goal_watch_stops_measuring_dead_rooms.py` (17 test cases, 16 fail on the old code): gate not measuring a
room with no tree; the real `goal-watch.py` executed twice over a dead room (first pass one gate call and zero sk-run,
second pass none, new head ends the settle); settle semantics; sk-run installer reproduces the repo copy from the
old file, is idempotent and refuses drift (also checked on LXC 109 against the origin/main copy: byte-equal result);
the sweeper positives and five negatives.

Not yet proven: (5) "journal volume drops by an order of magnitude": baseline is 2,975 lines per 6 h
(`journalctl -u goal-watch.service --since -6h -o cat | wc -l`); measure the same after the install. The sk-run
messages and the poster-gen `Missing script` path are proven by the installer test and `bash -n`, not by a live
sk-run call (105 down).
