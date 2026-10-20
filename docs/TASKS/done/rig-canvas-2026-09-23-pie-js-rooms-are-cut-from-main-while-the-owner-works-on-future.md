---
id: rig-canvas-2026-09-23-pie-js-rooms-are-cut-from-main-while-the-owner-works-on-future
project: free-llm
source: measurement
severity: major
evidence:
  - "Measured 2026-09-23 on VM 105, components/pie-js: `main` = 7b84692 (2026-09-16), `future` = 8ba5103
    (2026-09-23), the branch the canonical checkout and the demo (/opt/stacks/pie-js-demo) stand on. Every
    pie-js room branch listed (pie-js-14/15/17/18 task branches, all openhands/* pilot branches) has
    merge-base 7b84692 with future: rooms are cut from `main`."
  - "base_branch_cmd() (bridge.py) picks `master`, else `main`, else the checkout's branch - so for pie-js
    both branch_load() and git_finish_branch() measure and merge against `main`. The merge card's 'злити в
    master' for a pie-js-15 room would merge into `main`, not into the owner's `future`."
  - "future carries 7be69b7 'land pie-js-14/16 room work (pie-editor split ...)' and six pie-editor
    extraction commits after bef9d95; the pie-js-15 rooms (902c23b8 commit 4f3528b, 0c6429f5 commit
    d865e9b) edited pie-editor.ts and pie-editor/overlays.ts on the pre-split base, so they will conflict
    with future."
acceptance: "A project can name its integration branch (pie-js: future) and both room creation and
  base_branch_cmd() use it - proven by a new pie-js room whose merge-base with future is future's head and
  whose merge card names future."
generated_by: measurement
proposed_on: 2026-09-23
status: done
closed: 2026-09-23
---

# pie-js rooms are cut from main while the owner works on future

The two recovered pie-js-15 branches carry their work, but on a base a week behind the line the owner
integrates on. Rebasing them is the owner's call; this task is about the next room.

## Closed 2026-09-23 - `rig/.a-room-is-cut-from-the-working-branch.py`

**Where the base was chosen** (four places, all by branch name):

- the canvas's vendored `_get_worktree_start_point()` (agent-canvas, agent-server 1.49.3,
  `openhands/agent_server/conversation_service.py` md5 eafe6e0e): `origin/<default>` when origin/HEAD is a
  symref, else local `main`, else `master`, else HEAD. It cuts every `worktree: true` room. Not patched.
- `bridge.py` `worktree_rebase_to_local()`: `reset --hard` onto `master`, else `main`, right after create.
  Panel dispatches (`review-server` `dispatch_task`) had no such step, so they kept the vendored choice -
  `main` for pie-js, `origin/release` (2019) for JQueryFormStyler-Modern and jQuery.myData.
- `bridge.py` `base_branch_cmd()` for measuring, and `git_finish_branch` / `detach_branch` /
  `apply_conflict_patch` / `conflict_dispatch_key` with a literal `checkout master` / `rev-parse master`:
  a pie-js merge card could not have merged at all ("не перемкнулось на master"). Card text "злити в master".
- `review-server` `base_branch()`: origin/HEAD, else main, master, future (the panel's diff base).
- `sk-worktree add` (VM 105, no caller in the rig): master, else main.

**The rule now**, identical in bridge.py (`base_branch_cmd`, used by every place above), review-server
(`base_branch`) and sk-worktree: `.freellm/branch` in the project's main tree when it names a local branch;
else the branch the main tree has checked out unless it is `task/*`, `openhands/*`, `review/*`; else master,
else main. A panel room is put onto it canvas-side (`repoint_to_working_branch`, files stay uid 10001) before
the rename and the brief. The merge card says "злити в <branch>".

**Before switching**, evaluated inside agent-canvas for every project: only pie-js changes (main -> future).
kontrl master, vicus master, poster-gen master, php-foundation master, vue-block-builder master,
jQuery.myData master, libs/@foundation main, free-llm main, vue-edit-form-inputs main, vue-image-crop main,
JQueryFormStyler-Modern fix/crlf-drift-dev (what the bridge already used; panel rooms move off
origin/release). Rooms of the last 14 days: pie-js 14 trees, vicus 3, kontrl 2, poster-gen 2, @foundation,
JQueryFormStyler-Modern, free-llm 1 each. Synthetic check of the rule (declared, CRLF, bogus declaration,
task branch checked out, asked from a linked worktree) all as intended.

**Proof room** `pilot-base-branch` (2511de80, through the bridge's own `start_conversation`, after the
oh-telegram restart): bridge log `task/pilot-base-branch-2511de80 на future (22bd3ea)`; tree HEAD =
future = merge-base = 22bd3eab; `base_branch_name` = future; `branch_load` 0; the merge would
`checkout future` then `merge --squash`. The panel step on the same canvas-cut tree: moved to main 7b84692
first, `repoint_to_working_branch` answered "on future (22bd3eab)", no file left owned by anyone but 10001.
Deleted afterwards: conversation (200), branch, worktree registration and directory, goal record, snapshot;
bridge rooms mint no key. A first attempt (c69b880f) ran before the restart and landed on main - a
single-file bind mount keeps the old inode after `os.replace` - and was removed the same way.

**The two pie-js-15 branches** (not touched): a throwaway `clone --shared` in /root on VM 105, deleted
after. 902c23b8 `4f3528b` (pie-editor.ts, overlays.ts, PLAN) and 0c6429f5 `d865e9b` (overlays.ts,
preview.ts) both merge into future with `git merge-tree` without a conflict and cherry-pick cleanly onto
22bd3ea - the conflict predicted in the evidence above does not happen textually. Build and tests on the
result were not run. Both records carry a "changes" verdict and no topic of their own; the note went through
`say_conv` (main chat, `[cid]` prefix) - the bridge keeps no message id to reply to a card.

Follow-ups filed: `rig-bridge-2026-09-23-the-reviewer-is-told-to-diff-against-master`,
`rig-canvas-2026-09-23-rooms-outside-bridge-and-panel-keep-the-vendored-base`.
