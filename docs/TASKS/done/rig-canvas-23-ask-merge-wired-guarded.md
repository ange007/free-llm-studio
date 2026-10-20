---
id: rig-canvas-23-ask-merge-wired-guarded
project: free-llm
source: owner-request
severity: major
depends_on: []
evidence:
  - "`ask_merge(cid, projects, branch, title)` (bridge.py:9482, before this patch) had zero callers anywhere
    in the file - confirmed by grep across the whole file and by `git log -p --all -S \"ask_merge(\"`, which
    shows exactly one commit ever touching it: `b32c6fb` (archive: «The rig, as it stands: gateway tooling, canvas, bridge, panel and the…»), 2026-09-10, the commit that introduced it. Built,
    never wired."
  - "`merge_ask_key(cid, projects, branch)` (bridge.py:9354, before this patch) - the head+gate bookkeeping
    key clearly built for exactly this once-only-ask purpose - also had zero callers, confirmed the same
    way."
  - "`maybe_redrive_goal`'s empty-plan branch (`if not left: return False`, bridge.py:9593 before this
    patch) was the one place in the poll loop that already noticed a closed plan and did nothing further
    with it - the poll loop's only call site for `maybe_redrive_goal` (bridge.py:12886 before this patch)
    discards the return value entirely."
  - "rig-canvas-19 (docs/TASKS/rig-canvas-19-room-worktrees-are-not-worktrees.md) measured `ahead: 0` for
    every one of seven canvas rooms across four projects the night before this - real branches, real
    `openhands/<uuid>` names, zero real commits, because `worktree: true` dispatches were not producing
    isolated trees. Re-verified live for this patch (2026-09-12) against the real repos inside
    `agent-canvas`'s `/workspace`: `git -C /workspace/vicus rev-list --count master..openhands/<uuid>` = 0
    for three real vicus room branches (`3c5e6555…`, `bf532be6…`, `d6d916a3…`) - the exact accounting
    `branch_load`/`branch_is_empty` use. Unconditionally wiring `ask_merge` to a closed plan would have put
    a real merge card in front of a person for every one of these, with nothing behind it."
  - "found along the way, not fixed here (out of this task's boundary - filed separately as
    rig-canvas-24-branch-helpers-assume-master.md): `branch_load`/`branch_summary`/`diff_is_docs_only` all
    hardcode `master` as the base branch. `components/pie-js`'s real default branch is `main`
    (`git branch --list master main` inside `agent-canvas` shows only `main`; its checked-out HEAD is a
    third branch, `future`), so `rev-list --count master..<branch>` fails with \"unknown revision\" for
    every pie-js room, and `branch_load` reads that failure as `None` (unknown), not zero. This patch's own
    guard already treats `None` as \"do nothing this cycle, try again next poll\" rather than guessing in
    either direction, so it degrades safely for pie-js rooms without this being fixed - but it will keep
    silently doing nothing there until rig-canvas-24 lands."
  - "deployed live on LXC 109 (2026-09-12): `bridge.py.bak-mergereal` written beside the live file before
    the patch, `ast.parse` run against the patched file before and after `docker restart oh-telegram`, the
    container back with `Up` status and no traceback/exception in its logs in the two minutes after
    restart - only the pre-existing, unrelated `TOPIC_NOT_MODIFIED`/`TOPIC_ID_INVALID` Telegram noise that
    was already present before the restart."
acceptance: "a finished conversation whose plan just closed (`maybe_redrive_goal` returns `\"plan_closed\"`)
  and whose branch holds a real commit over master gets `ask_merge`'s actual card, exactly once per branch
  head (`merge_ask_key`); one whose branch holds no real commit (`branch_is_empty` is `True` - the normal
  case for every room today, per rig-canvas-19) gets a distinct, honest notice instead, naming
  rig-canvas-19 as the known, temporary reason, also exactly once per head, and never gets the real merge
  card; one whose branch state cannot be read this cycle gets neither and is retried next poll. Every other
  reason `maybe_redrive_goal` returns `False` (no goal row, a fatal stop, cooldown, redrives exhausted, a
  busy outcome) is untouched by this patch and does not call the new function at all."
generated_by: owner-request
---

# `ask_merge` now has exactly one caller, and it checks the branch first

Two things sat in `bridge.py` built and never connected to anything: the merge question itself
(`ask_merge`) and the bookkeeping key meant to ask it only once per branch head (`merge_ask_key`). The
place they were missing from was already known and already computed the one fact that matters -
`maybe_redrive_goal` decides a plan is closed (`open_plan_items(...)` comes back empty) and, until this
patch, silently returned `False` and did nothing further.

Wiring the two together unconditionally would have been wrong on `rig-canvas-19`'s own evidence from the
night before: every canvas room measured that night showed `ahead: 0` - a `worktree: true` dispatch that
never produced a real, isolated tree, so a room's actual edits, if any, landed in the shared checkout
instead of its own branch. A "merge?" card over a branch with nothing in it is worse than silence; it
teaches a person that the button is decoration.

## What changed (`devtools-stacks/oh-telegram/bridge.py`, deployed live on LXC 109)

1. `maybe_redrive_goal`'s empty-plan branch now returns the string `"plan_closed"` instead of a bare
   `False`. Every other `False` this function returns (no goal row, a fatal stop, cooldown not elapsed,
   redrives exhausted, a busy `set_goal` outcome) is unchanged - those are "not now", and only the plan
   closing is "done". This function had exactly one caller (the poll loop), and that caller discarded the
   return value entirely before this patch, so the new value is additive and changes no existing branch of
   behaviour.

2. A new function, `maybe_offer_merge(key, cid, chat_id, thread)`, called only when the above answers
   `"plan_closed"`. It reads the branch's real state with `branch_is_empty` (already in the file, next to
   `branch_summary` - the same `rev-list --count master..<branch>` accounting `branch_summary`'s own commit
   line already uses), deliberately not the panel's `dirty`/`merged_into_base`, which `rig-canvas-19` found
   are computed against the *shared* checkout project-wide and are not a trustworthy per-room signal:
   - unknown (a bash call failed) -> do nothing this cycle, try again next poll, no message either way;
   - empty (every project's branch holds zero real commits - the normal case for essentially every room
     today) -> one honest, non-alarming notice naming `rig-canvas-19` as the known reason, gated by its own
     once-per-head key (`nomerge_told_key`) so it does not repeat every poll cycle;
   - not empty (real commits exist) -> `ask_merge(cid, projects, branch, title)`, the real card, gated by
     `merge_ask_key` and recorded via `row["merge_asked"]`/`row["merge_asked_key"]` - kept as its own field
     rather than reused for the "nothing to merge" notice, because `waits_for_person` already reads
     `merge_asked` to mean "the real card is up, a person owes a decision", and folding the empty-branch
     notice into that field would make every such room look like it were waiting on a person who has
     nothing to press.

3. The poll loop's `status == "finished"` block keeps `maybe_redrive_goal`'s return value and calls
   `maybe_offer_merge` only on `"plan_closed"` - every other reason a redrive did not happen is left exactly
   as it was.

## Verification actually run before and after deploying

- `ast.parse` on the patched file, both in a throwaway dry-run copy on 109 (`/tmp/bridge-dryrun.py`) before
  touching the live file, and on the live file itself immediately after patching, before restarting
  anything.
- The guard's classification checked against three real, live vicus room branches inside `agent-canvas`'s
  `/workspace` (the same shared checkout the bridge's bash calls address): `rev-list --count master..<br>`
  = 0 for all three - `branch_is_empty` reads this as `True`, so these rooms get the honest notice, not the
  merge card, matching `rig-canvas-19`'s reading that no room this rig has run yet holds a real commit.
- `components/pie-js` rooms exercise the `None` (unknown) path instead, for a pre-existing, separate reason
  (see evidence above and `rig-canvas-24`) - confirmed this degrades to "do nothing, retry next poll" rather
  than a wrong guess in either direction.
- Live deploy: `.bak-mergereal` written beside `/opt/stacks/oh-telegram/bridge.py` before patching,
  `docker restart oh-telegram`, container confirmed `Up` and logging normally (no traceback, no exception)
  for two minutes after restart.
- The identical patch applied to the git repo's copy of `bridge.py` on top of its own `HEAD` blob (not the
  working tree, which already carried an unrelated, pre-existing uncommitted backlog spanning many files
  from earlier sessions) - producing an isolated three-hunk diff staged for this commit alone, so this
  commit does not bundle in that unrelated backlog. The backlog itself is untouched, still present and
  uncommitted in the working tree, for whichever task actually owns it.

## What is deliberately not done here

- The real merge card (`ask_merge`) has never actually fired in production yet, because no room has a
  non-empty branch today - that is expected, not a gap in this patch; `rig-canvas-19`'s own fix (native
  `worktree: true` handling, tracked separately) is what will make a room's branch hold real commits in the
  first place.
- The `master`-vs-`main` mismatch in `branch_load`/`branch_summary`/`diff_is_docs_only` (found while
  verifying this patch against `components/pie-js`) is filed as its own task
  (`rig-canvas-24-branch-helpers-assume-master.md`), not fixed here - it is a pre-existing, neighbouring
  problem, not part of wiring `ask_merge`.
