---
id: rig-bridge-2026-09-23-a-finished-room-strands-its-work
project: free-llm
source: owner-request
severity: blocker
evidence:
  - "Measured 2026-09-23 on VM 105 (/opt/data/cloud/mega/Domains/.worktrees) and LXC 109: of 20 room
    trees, 6 held uncommitted work with 0 commits over their base. Four were real task work: pie-js-15
    twice (902c23b8: pie-editor.ts + overlays.ts + PLAN-pie-js-15.md, 391+/25-; 0c6429f5: overlays.ts +
    new preview.ts, 121+), kontrl-e2e-61 (ae2ee82f: the task doc, 20+), vicus-prod-47 (decbf9ea: 8 files,
    75+/2-). None had a commit, a review or a merge card. Copies of every diff:
    /root/salvage-worktrees-2026-09-24/ on 247."
  - "goal-watch.py (the ending) asked branch_is_empty() - commits on the branch - and on True printed
    'гілка ще нічого не несе - кінцівки не роблю' and moved on (goal-watch.py:290 before this fix). The
    only commit in that path, git_commit_task(), sat AFTER that test (goal-watch.py:325). The agent cannot
    commit (deny-git-writes), so a room that did real work never has a commit and the ending that would
    make one is never reached."
  - "Panel-dispatched rooms (tags.source=panel-dispatch) write no goal record by design
    (review-server record_outcome()), and goal-watch walks goal records only. pie-js-15/17/18 had no
    record at all; the records that existed (decbf9ea, 1e162f29, 964ba9db) had been rebuilt from tags
    with 3 fields and no `worktree`, so task_root() resolved to the canonical checkout and
    git_commit_task() would have refused anyway ('стоїть на future, а не на task/...'). gate_run() for
    the same reason passed no `worktree` key and measured the canonical tree."
  - "task_root() returned `<tree>/<project>` (.../<id>/components/pie-js, which does not exist) where
    rig-bridge-43's rule is `<tree>/<leaf>`."
  - "Why no plan ever closed: panel rooms have no objective, so plan_names() is empty and
    open_plan_items() answers None, which the overseer reads as 'closed' - the ending was reached on every
    pass and stopped by the empty-branch test. 902c23b8's own PLAN-pie-js-15.md was untracked in its tree;
    open_plan_items() searches the canonical checkout, so it could not have been counted either."
  - "The log line 'наглядач: прохід за подією (<room> finished): decbf9ea гілка ще нічого не несе' named
    decbf9ea for every room's event because wake_watcher() logged the last two lines of the WHOLE pass,
    and decbf9ea was the last record printed. A display bug, not a wrong evaluation - it hid that the
    triggering room had no record at all."
  - "Found live on the way: 964ba9db (jqfsm-01) had 325 reviewer rounds in a day, one every ~5 min.
    collect_reviewer_verdicts() takes the verdict before goal-watch sees it and never wrote
    `review_head`, the overseer's only brake on a second reader of an unchanged branch. Every room this
    fix brings to the ending would have entered the same loop."
  - "pie-js-17 (00fee4fc) and pie-js-18 (f7d54b0f) finished empty because they did nothing: 567 and 343
    events, 0 non-view file edits, 81 and 50 'Your last response did not include a function call'
    nudges, last agent message '}' and 'ld}' - both on litellm_proxy/plan. Filed separately."
acceptance: "A finished room's uncommitted work lands as a local commit on its own branch, made by the
  bridge, and the ending then runs (own run, independent reviewer, owner's card) - proven on the four
  stranded trees."
generated_by: owner-request
proposed_on: 2026-09-23
done_on: 2026-09-23
---

# A finished room strands its work

## What was wrong

The ending tested "does the branch carry commits" before the one line that makes the commit. The agent
may not commit, so for every room that did real work the answer was "no" and the ending stopped. On top of
that, panel-dispatched rooms were invisible to the ending (no goal record), and the records that did exist
pointed every git write at the canonical checkout.

## What changed

Three patch scripts, all live on LXC 109 and mirrored in the repo (md5 parity):

- `rig/.a-finished-room-commits-what-it-left.py`
  - bridge.py: `task_root()` uses the conversation's own `working_dir` for a record without `worktree`, and
    `<tree>/<leaf>`; `tags_recall()` turns a panel room's `workdir` tag into `worktree` and its `task` tag
    into `title`; new `LEFT_WORK_JUNK`/`tree_dirty()` (junk such as `vitest.config.ts.timestamp-*.mjs` is
    never counted or committed); `git_commit_task()` unstages junk after `add -A` (key-shape scan
    unchanged); `drop_empty_branch()` refuses a tree with uncommitted work (its `worktree remove --force`
    would delete it); `collect_reviewer_verdicts()` records `review_head` (and `review_void`/`review_stop`
    for no-verdicts); `wake_watcher()` logs the lines about the room that woke it.
  - goal-watch.py: finished panel rooms with a branch get a record; the ending commits what a finished
    room left **before** the empty-branch test; the same salvage on "redrives used up" and "fatal"; a
    confirmed-gone conversation whose branch carries work goes through the ending; the head compared with
    `review_head` is the branch ref; at most one new reviewer per pass (`GOAL_WATCH_REVIEWS_PER_PASS`).
- `rig/.a-gone-room-keeps-its-record-until-asked.py` - `retire_gone_record()` leaves an `ending_open`
  record alone until its merge question is asked (902c23b8's record was retired mid-ending, 17:50, and
  restored by hand after the restart).
- `rig/.left-work-is-committed-only-for-a-task-branch.py` - the salvage commit is made only for a record
  with a `task/...` branch; pilot rooms (`openhands/<id>`, another agent's measurements) are never touched.

Live md5 after install (repo == LXC 109): bridge.py `bbd127edeee99c83944674cec04e1770`, goal-watch.py
`62e9d8004b7c612d77997de8c5a5bb88`.

Never pushes, never merges, and the agent still cannot commit: every commit goes through
`git_commit_task()`, which refuses a tree that does not stand on the room's branch.

## Result (2026-09-23, first passes after install)

| room | project / task | salvage commit | own run | review | owner sees |
|---|---|---|---|---|---|
| 902c23b8 | pie-js-15 | 4f3528b (3 files) | not measurable (serverkit: bad app name) | changes, 5 findings | verdict card |
| 0c6429f5 | pie-js-15 | d865e9b (2 files, junk left out) | not measurable | no verdict, then changes | verdict card |
| ae2ee82f | kontrl-e2e-61 | e14ec36 (task doc) | green, 430 passed | ok | merge card |
| decbf9ea | vicus-prod-47 | 920233f (8 files) | red, 5 failed / 301 passed | changes | verdict card + red run |

decbf9ea's five failures are QueryExceptions in AuthApiTest/AuthManualTest/PublicApiSurfaceTest, none
touched by the diff; the canonical vicus master measured in the same minute failed 12 (a different set).
That points at the shared test database, not at the change - not proven.

Also brought to the ending by the adoption: 16e641ba (kontrl-tariff-34) had a commit b877bdc on its branch
that **the agent made itself** (`cd <tree> && git commit -m "feat(tariffs): ..."`, 01:20:47, no hook
refusal in its events) - filed separately; its run is green (432 passed), two reviewers gave no verdict,
so no third is started on that head. 964ba9db's loop stopped at 333 rounds (review_head now recorded).

## Not done here

- 902c23b8 and 0c6429f5 are both pie-js-15, cut from `main` (7b84692), while the owner's line is `future`;
  the merge card merges into `main`. Filed.
- ec726fc7 (vicus-settings-59, 3 commits, conversation deleted) is not stranded: its retired record says
  the merge question was asked, and its last commit says why it is not merged.

## The same pattern elsewhere (2026-09-23 18:00, all 22 trees, all records of the last 7 days)

- 12 task-room trees (`task/...`): 4 stranded with work and 0 commits (the four above, now committed);
  1 with a commit and no ending ever run (16e641ba, now adopted); 1 with commits and an asked merge
  (ec726fc7); 6 with nothing at all (pie-js-17 00fee4fc, pie-js-18 f7d54b0f, foundation-test-11 1e162f29,
  poster-gen-01 1799f794, free-llm rig-model-04 18f282df, vicus-web-50 dd27b3bd - paused).
- 1 tree not on its own branch (964ba9db stands on `dev`; the canonical checkout on `fix/crlf-drift-dev`) -
  the bridge refuses to commit there, correctly.
- 9 pilot trees (`openhands/<id>`, another agent's snippet-lane measurements; 5 dirty, 2 with a commit) -
  left alone as instructed.
- Bridge records of the last 7 days: 11 live + 12 retired (`.gone`); of the retired, 7 are 964ba9db's
  reviewers, 2 are pie-js-14/16 (landed on `future` by 7be69b7), 2 vicus-e2e-60 and ec726fc7, all three with the merge asked.
