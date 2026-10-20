---
id: rig-canvas-25-native-worktree-rename-and-review-button
project: free-llm
source: owner-request
severity: major
depends_on: [rig-canvas-19, rig-canvas-23]
evidence:
  - "Part A, review-server (panel dispatch): `dispatch_task` already asked for `worktree: true` and
    read `workspace.working_dir` back from `ConversationInfo`, but never renamed the branch or recorded
    both its names. Verified live, three real dispatches against `libs/@foundation` (2026-09-12): 1st
    attempt - real worktree, real files, but rename silently no-opped (`git worktree add`, run inside
    the canvas container, writes the fresh worktree's own `.git` with the container's absolute path
    `/workspace/...`, which does not resolve on the devtools host where review-server runs git
    directly - `git branch --show-current` failed with `fatal: not a git repository`); 2nd attempt,
    with a first fix that also rewrote the canonical repository's own `.git/worktrees/<name>/gitdir`
    to this host's path (mirroring `bridge.py`'s `worktree_rebase_to_local`) - the rename worked, but
    it broke `worktree_branch` (existing code)'s exact-string match against the canvas-reported
    `workdir`, so the `branch` tag/field came back empty; 3rd attempt, with only the worktree's own
    `.git` made relative (the canonical repo's pointer left untouched) - `git worktree list` in the
    real `libs/@foundation` repository showed a genuine linked entry for
    `task/libs-foundation-foundation-dx-12-new-project-<id8>`, `main..<branch>` was 0 commits (rename
    happened before anything could commit), the directory held the project's real files, and
    `GET /api/conversations/<cid>` echoed `tags: {\"branch\": \"task/libs-foundation-...\",
    \"nativebranch\": \"openhands/<uuid>\", ...}` - both names present. Test room/branch/worktree
    removed after each attempt."
  - "Part A, bridge.py (Telegram dispatch): `start_conversation`'s native-tree branch already called
    `worktree_rebase_to_local` (rename before the brief is sent - the create body carries no
    `initial_message` when `native_tree` is true) but (1) a redundant manual `oh_patch(tags=...)` a few
    lines after `save_goal` was silently erasing the `native_branch`/`nativebranch` tag `tags_mirror`
    had just written, because the conversations API's tags PATCH replaces the whole object rather than
    merging it - confirmed by `tags_mirror`'s own read-merge-write pattern, which would otherwise be
    pointless; (2) the rebase function trusted the caller's *assumption* of the SDK's
    `openhands/<uuid>` naming (`native_branch = \"openhands/%s\" % created[\"id\"]`) rather than asking
    git. Both fixed; verified live via a real dispatch against `components/vue-image-crop`
    (2026-09-12): log line `дерево: task/test-rig-canvas-25-delete-me-<id8> на main (<sha>), було
    openhands/<uuid>` confirms the observed (not assumed) pre-rename name, and the conversation's tags
    carried both names correctly with no further manual-patch bug (this path's pointer already resolves
    correctly on its own, since its git calls run inside the canvas container via the bash tool, not
    from this host)."
  - "Also removed, confirmed already-unreachable in production: `worktree_make`/`worktree_settle`/
    `project_has_git` and the `WORKTREE_TASKS` rollout flag that gated the old homegrown-tree fallback
    in `bridge.py`'s `start_conversation`. `WORKTREE_TASKS` has been `1` in
    `/opt/stacks/oh-telegram/compose.yaml` since before this patch, which already made `native_tree`'s
    own guard (`NATIVE_WORKTREE and WORKTREE_TASKS and projects and not parent and not work_dir`)
    identical to the fallback branch's guard (`WORKTREE_TASKS and projects and not parent and not
    work_dir and not native_tree`) - `not native_tree` was therefore always false whenever the
    fallback's other conditions were true, so the fallback could never run. `WORKTREE_ROOT`,
    `WORKTREE_ROOT_WAS` and `worktree_here` were checked and kept: still load-bearing for
    `worktree_rebase_to_local`'s own host-path translation and for five separate read sites
    (`worktree_brief`, `task_home`, `drop_empty_branch`, `is_project_root`) unrelated to the removed
    fallback."
  - "Part B: `ask_merge`'s keyboard gained a `незалежний рев'ювер` (`revsub:<cid8>`) button, wired to
    the existing `start_reviewer` (the same function the `mrg:` handler's own review-missing fallback
    already calls - confirmed no second review mechanism was built). Found while wiring it: reviewer_
    verdict`, `say_verdict` and `retire_reviewer` were real, already-working code with zero callers
    beyond their own definitions anywhere in the file (confirmed by grep, the same way `ask_merge` was
    before rig-canvas-23) - a reviewer is created with `no_topic=True`, so it is invisible to the
    per-binding poll loop that would otherwise have picked up its finish. `collect_reviewer_verdicts`,
    called from `events_loop` next to `follow_reviewers`, is the missing caller."
  - "Part B verified live end to end (2026-09-12), real dispatch against `components/vue-image-crop`
    via `bridge.py`'s Telegram path (room `ca84b215`, a real one-line README commit made in its own
    isolated worktree): `revsub:ca84b215` invoked through `handle_callback` (the exact function a real
    Telegram tap reaches) - log confirms `рев'ю: <rcid> переведено на рівень review` /
    `рев'ю: <rcid> читає гілку task/test-rig-canvas-25-delete-me-ca84b215`, and `GET
    /api/conversations/<rcid>` showed `workspace.working_dir` equal to the task's own worktree, not the
    shared checkout. First reviewer attempt hit a pre-existing, unrelated gateway fault (`review` model
    group's whole fallback chain: `litellm.BadRequestError ... reasoning_content ... must be passed
    back`, all six fallbacks exhausted) - switched that one instance to a known-working tier
    (`code`) to continue verifying past it, since the fault is in the model/gateway layer rather than
    anything this task built. Second attempt reached a real `ok` verdict; live logs then showed
    `рев'ю: вердикт інструментом: ok, знахідок 0` and `рев'ю: розмову <rcid8> прибрано - вердикт уже в
    записі задачі` (`collect_reviewer_verdicts` -> `say_verdict` -> `retire_reviewer`, unattended, from
    the running container's own event loop), and the task's own record afterward showed `review_ok:
    True, review_rounds: 1, review_cid: None` (cleared, ready for a next review). Real delivery into
    the exact Telegram thread confirmed via a direct `tg(\"sendMessage\", ...)` probe against the same
    chat_id/thread right after (`'ok': True`, landed in the same forum topic the task's own card was
    in). Test conversation, reviewer conversations, worktree, branch, room key, and the Telegram topic
    itself all removed after."
  - "A git-mechanics mistake, caught and only partly fixable after the fact: the first commit
    (`4056acc` (archive: «Native worktree branch rename + tags, and an independent review…»)) was built by staging an isolated, HEAD-based diff via `git add`, restoring the working
    tree to its pre-existing (unrelated-backlog-carrying) state, and then running `git commit -- <the
    two files>` - which, per git's own documented behaviour, re-adds the *working tree's current
    content* for any path named on its command line rather than committing what was staged for it. The
    result swept in review-server's full ~40-hunk uncommitted backlog (settings-page UI, dashboard
    rendering, none of it touched by this task) and bridge.py's own unrelated same-night
    spend-attribution rewrite, rather than the isolated diff the commit message describes. Caught by
    diffing the actual commit against its parent after the fact (`git show --stat`), not before pushing
    - already pushed by the time it was found. The one true follow-up commit (`8e84168` (archive «review-server - fix the worktree pointer so the branch rename in…»), the pointer
    fix) was built correctly, using `git commit --only`, which commits from the index regardless of the
    working tree. Nothing in the swept-in backlog is broken (all of it was already running live,
    unchanged in content, before this commit) - the mistake is one of commit-boundary hygiene and an
    inaccurate commit message, not of function, and is recorded here rather than concealed. Not
    corrected by rewriting already-pushed shared history."
acceptance: "at task-dispatch time, both the panel (`review-server`'s `dispatch_task`) and the Telegram
  path (`bridge.py`'s `start_conversation`) rename a room's native worktree branch from
  `openhands/<uuid>` to this rig's own `task/...` convention before any commit or agent activity can
  land in it, and record both names in the conversation's own tags - verified live for both paths
  against real projects, with the room/branch/worktree removed afterward each time. A new button on
  `ask_merge`'s keyboard starts an independent review subagent on the room's real isolated diff via the
  existing `start_reviewer`, and its verdict is collected automatically (no manual step) and lands as
  the existing `say_verdict` card in the same Telegram thread the task's own card is in - verified live
  end to end against a real room with a real commit, with all test artifacts (conversations, worktree,
  branch, room key, Telegram topic) removed afterward."
generated_by: owner-request
---

# A room's branch gets this rig's own name before it can do anything, and a button asks an
independent reviewer for a second opinion

Native `worktree: true` dispatch (already live from an earlier phase of the canvas-migration plan) was
producing real, isolated worktrees for both dispatch paths by tonight - the empty-`.git` and
disconnected-registration failure modes `rig-canvas-19` measured were already gone. What was missing was
the second half: nothing renamed the branch away from the SDK's own `openhands/<uuid>`, and nothing
recorded either name where a person or the merge pipeline could read it.

## What changed

**`devtools-stacks/host-scripts/review-server`** (`dispatch_task`): immediately after the room is
created - still idle, since the create body carries no `initial_message` and the brief/`run: true`
event is the very last thing this function does - the branch actually checked out in the new worktree
is read with `git branch --show-current` and renamed with `git branch -m` to
`task/<project>-<task-slug>-<id8>` (new helper, `rig_branch_name`). Both names land in the
conversation's tags: `branch` (the new one, read back via the existing `worktree_branch`) and
`nativebranch` (the one observed before the rename). Guarded, checked with git and the filesystem
rather than assumed: skipped entirely on the shared canonical checkout (`own_checkout` false - a room
there must never have anything renamed under it), and skipped if the worktree is not a real linked one
(a genuine worktree's `.git` is a *file* holding a gitdir pointer; `rig-canvas-19`'s empty-`git init`
failure mode is a directory - `os.path.isfile` tells them apart without guessing).

A second, small patch (`worktree_fix_pointer`) was needed once the first was live-tested: the fresh
worktree's own `.git` is written by `git worktree add`, run inside the canvas container, with that
container's absolute path (`/workspace/...`), which does not resolve on the devtools host where
review-server's own git calls run directly - so the rename attempt failed silently the first time
tried for real. Fixed by rewriting only that one pointer to a relative path (resolves identically from
either mount-point convention). A second form of the fix - also rewriting the canonical repository's
`.git/worktrees/<name>/gitdir` to this host's path, the way `bridge.py`'s own equivalent function does
- was tried and reverted after live testing showed it broke `worktree_branch`'s existing exact-string
match; see the evidence above for the measured reason.

**`devtools-stacks/oh-telegram/bridge.py`**:
- Fixed a real bug in the already-existing native-tree rename path: a redundant manual tags PATCH,
  running immediately after `save_goal`'s own `tags_mirror` call, was overwriting the whole tags object
  (the API replaces rather than merges) and silently dropping the `nativebranch` tag that call had just
  written. Removed.
- `worktree_rebase_to_local` now captures the branch's real pre-rename name from git (`OLD:` in its own
  script) instead of trusting the caller's assumption of the SDK's naming convention, and returns
  `(ok, observed_native_branch)`.
- The homegrown `worktree_make`/`worktree_settle`/`project_has_git` fallback and the `WORKTREE_TASKS`
  flag gating it are gone - confirmed already unreachable in production (see evidence). `WORKTREE_ROOT`,
  `WORKTREE_ROOT_WAS` and `worktree_here` were checked and kept: still load-bearing elsewhere,
  unrelated to the removed fallback.
- `ask_merge`'s keyboard gained a `незалежний рев'ювер` button (`revsub:<cid8>`), wired to the existing
  `start_reviewer` - the same function the `mrg:` handler's own review-missing fallback already calls.
  No second review mechanism.
- `collect_reviewer_verdicts` (new, called from `events_loop` next to `follow_reviewers`): the missing
  caller for `reviewer_verdict`/`say_verdict`/`retire_reviewer`, which had zero callers beyond their own
  definitions before this - a reviewer's `no_topic=True` keeps it outside the per-binding poll loop that
  would otherwise have picked up its finish. On a terminal verdict, sets the task's
  `review_ok`/`review_rounds`, shows the existing `say_verdict` card in the task's own topic, clears
  `review_cid` (so either the button or the `mrg:` fallback can ask for a fresh review later), and
  retires the reviewer conversation.

## Verified live (2026-09-12), evidence in the frontmatter

Part A: three real dispatches against `libs/@foundation` via `review-server`'s own endpoint (the
`.git`-pointer bug found and fixed along the way), one real dispatch against
`components/vue-image-crop` via `bridge.py`'s Telegram path. Part B: the same `vue-image-crop` room,
carried through a real `revsub:` press (via `handle_callback`, the function a real Telegram tap
reaches), a real independent reviewer reading the room's own isolated diff, a real `ok` verdict
collected unattended by the running container's own event loop, and a real Telegram delivery confirmed
by direct API probe into the same thread. All test conversations, worktrees, branches, the minted room
key, and the Telegram topic were removed afterward.

## What is deliberately not done here

- The panel's own `dirty`/`ahead` display fields (review-server's dashboard rendering, not its dispatch
  code) are untouched - `rig-canvas-19`'s acceptance criterion about them stays open; see the update
  made there.
- `rig-canvas-24` (three `bridge.py` helpers - `branch_load`, `branch_summary`, `diff_is_docs_only` -
  hardcoding `master`) was read but not fixed here: none of it sits on the path this task actually
  touches (worktree creation, the new button, verdict collection), and forcing it in would have been
  scope creep past what this task's boundary asked for. Still open, filed separately as before.
- A git-mechanics mistake in how the first commit was built swept in two files' worth of unrelated,
  already-live backlog rather than the isolated diff intended (see evidence) - not corrected by
  rewriting already-pushed shared history; recorded plainly instead. The one genuine follow-up commit
  was built correctly with `git commit --only`.
