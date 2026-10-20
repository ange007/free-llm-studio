---
id: rig-room-2026-10-19-a-room-loses-its-worktree-while-it-runs
project: free-llm
source: operator-audit
severity: major
priority: P1
estimate_h: 2
depends_on: []
status: done
resolved_on: 2026-10-19
installed: pending (branch fix/room-worktree-kept; deploy set in the outcome)
outcome: "d6eb44ce's tree was removed by the auto-merge teardown (merge ledger 04:16:22), not by a scheduled remover; every remover now reads the room's live status before it deletes, keeps the tree when a stop is not confirmed, and says every removal of a tree a conversation still references in one `tree-removal:` line"
evidence:
  - "Room d6eb44ce, 2026-10-14: `Stale file handle` in its canvas events - its worktree directory was deleted while the room stood in it
    (found 2026-10-19 by the NFS-stall audit, branch fix/nfs-test-stall; not an NFS stall)."
  - "Candidates that remove worktrees on a schedule or on an event: rig-worktree-gc (hourly), sk-worktree-gc on VM 105, the stale sweep and
    superseded-room close, a handover that releases the predecessor's tree, rig-apphost-gc. One of them judged the room gone or idle."
  - "FOUND (1): none of those. Merge ledger `/opt/stacks/oh-telegram/data/merges.jsonl` row for cid d6eb44ce: `at` 1791951382 = 2026-10-14 04:16:22 UTC,
    path auto, head 12bab3ec, merge commit c5d689dc. Canvas events: tag update at 04:16:22 (event 963), `Resuming a goal that was paused or
    interrupted` at 04:19:01 (965), first `Hook command not found ... No such file or directory: '/workspace/.worktrees/d6eb44ce.../kontrl'`
    at 04:21:06 (968), `ls: cannot open directory '.': Stale file handle` at 04:29:30 (986). The merge teardown (`merge.finish` cleanup, through
    the app host) removed the tree; the room was in `error`, then resumed by an automatic path. (That resume and the stop-before-remove were
    closed the same day by rig-room-2026-10-14-a-room-outlives-its-tree-and-writes-the-canonical-tree.)"
  - "FOUND (2): the scheduled removers, journals 2026-10-14 03:00-05:10 on CT 109. rig-worktree-gc: 00:02, 01:02, 02:05, 03:04 `room is running`; 04:01:28
    `room is error` (kept); the directory is not listed again until 12:05 and 17:03 (`not registered`, salvaged to /root/salvage-gc-d6eb44ce-kontrl.tgz,
    removed: a directory with no registration left after its tree went, 9873 bytes salvaged). room-superseded-close 03:00, 04:00, 05:00:
    `closed 0 room(s)`. rig-stale-holds 03:09, 04:09, 05:09: `paused_room` rows for other rooms, reports only. sk-worktree-gc and
    rig-apphost-gc on VM 105: unreadable (VM 105 rebooted 2026-10-16, its journal starts there); the conversation exists to this day, so the
    roster (written every 5 min throughout, `roster: 77 live room(s)`) never said it gone, and that gc judges by the roster."
  - "FOUND (3): holes the audit found in the removers, none of them hit by d6eb44ce: rig-worktree-gc read the status once, before a salvage tar
    and a `git status` that take minutes on NFS, and read a blank `execution_status` as removable; sk-worktree-rooms wrote the roster from ONE page
    of 100 conversations (the 101st room read as gone to sk-worktree gc); room-superseded-close's task-done pass listed `running` rooms as
    candidates and re-read nothing before `abandon`; merge teardown, the empty-branch drop, the handover release, the panel's release and the leak
    sweep ignored the answer of stop-before-remove, so a room that would not stop lost its tree anyway."
acceptance: "(1) Find which remover deleted d6eb44ce's tree (journal of each remover around 2026-10-14, the room's goal record and status at
  that time). (2) No remover deletes a worktree whose room is running or paused-with-a-successor-pending; the check reads the room's live
  status, not a timestamp. (3) A removal of a worktree that a canvas conversation still references is logged with the reason. (4) A test with a
  running room's tree and each remover."
generated_by: operator-audit
proposed_on: 2026-10-19
---

# A room loses its worktree while it runs

A room's worktree was deleted under it, and the room failed with "Stale file handle". Something that cleans worktrees judged a live room's tree
to be garbage.

# What was found

d6eb44ce's tree went with its own merge (04:16:22), while the conversation stood in `error`; an automatic resume woke it at 04:19:01. The scheduled
removers had kept it. The rule behind the finding: a tree must not go under a conversation that works, and the checks that exist read old
information (a status read minutes earlier, a roster, a list) or none at all.

# What changed

One predicate, `rigcore.common.treekeep`: `keep_why(status, heir, states)` ("" gone only for a 404; a blank status keeps; `running`, `idle`, `stuck`,
`waiting_for_confirmation` keep; `paused` keeps while `pending_heir` names a live heir the predecessor's record has not handed over to),
`pending_heir`, `removal_line`.

| remover | before | now |
|---|---|---|
| `rig-worktree-gc` (CT 109, hourly) | one status read before the salvage tar and `git status`; blank status removable | blank status is busy; the status is read again right before the removal (`hold_now`); a `finished` room's tree removed says one `tree-removal:` line |
| `sk-worktree gc` (VM 105) with `sk-worktree-rooms` | roster = one page of 100 rooms | roster = every page; a list that cannot be read to its end writes nothing (the gc collects nothing after 3 h without a fresh roster) |
| `rig-apphost-gc` (VM 105) | slots and docker only | unchanged; a test pins that a slot linking a room's tree loses the link, never the tree |
| `rig-stale-holds` | reports | unchanged; a test pins that it has no removal door |
| `room-superseded-close`: supersede close, task-done pass, stale sweep, unexplained-pause pass | the list's status, once; `running` rooms listed for the task-done pass | list reading excludes `running` and `paused` with a pending heir; `live(room)` reads the canvas status right before each room is ended (`kept` rows are printed); `panel_abandon` says the removal |
| the panel's `abandon`/`requeue` (`_release_stuck_room`) | stop first, remove | a rig timer (User-Agent `free-llm/...`, `rig-autodispatch`) is refused for a room the canvas says is running; a person's click still stops it first |
| merge teardown (`merge.finish`, `merge.conflicts`, `git.tree_teardown`), empty-branch drop, handover release, panel release (`_release_worktree`), leak sweep | stop-before-remove, answer ignored | the tree is kept when the stop is not confirmed (text under the room's card for the teardown; the handover stops the way it does for any release that did not verify); `stop_before_removal(cid, who=...)` / `stop_room_before_removal(cid, who=...)` say the removal (`tree-removal:` in the log / `actions.log`) |

Tests: `tests/test_a_room_keeps_its_worktree_while_it_runs_2026_10_19.py` (a running room's tree and each remover); the 2026-10-14 tests keep their
meaning (call shapes updated).

Deploy set: rigcore installer on CT 109 (`rigcore/common/treekeep.py`, `canvas.py`, `git.py`, `handover.py`, `merge/finish.py`, `merge/conflicts.py`,
`panel/roomstops.py`, `panel/worktrees.py`, `panel/roomsweeps.py`, `panel/roomguard.py`, `superseded.py`, `unexplained.py`; restarts review-server and
oh-telegram), host scripts `rig-worktree-gc`, `room-superseded-close`, `sk-worktree-rooms`, `review-server` on CT 109. No change on VM 105.

# Not done

- The scheduled removers never touched d6eb44ce, so no journal could have shown a "bad judgement": the cause is closed by the 10-14 resume gate plus
  this change; the `tree-removal:` lines are what will answer the next case in one grep.
