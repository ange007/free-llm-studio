---
id: rig-panel-11-a-working-room-reads-as-merged
project: free-llm
source: measurement
severity: major
evidence:
  - "2026-09-09, `GET /api/tasks` on the panel, room `bf532be6` (`vicus-arch-46-task-edit-split`): `state: merged`, `ahead: 0`, `behind: 0`, `files: 0`, `dirty: 85`, `dirty_partial: True` - while the canvas says `execution_status: running` for the same conversation id and the agent is editing files in its worktree"
  - "`item_of` in `review-server` (near line 386) decides the chip from the commit count alone: `elif state[\"ahead\"] == 0: mark = \"merged\"`, with no reference to `dirty`, to `execution_status`, or to whether the branch was ever merged into its base"
  - "the memory of two measured rig runs says agents produce no commits at all - so `ahead == 0` is the normal state of a room that is working, not the exception"
  - "the dashboard's default chip is `live`, and `live` is `state === \"live\"`; a room mislabelled `merged` is therefore hidden from the view an operator opens first, and the empty-state text says `nothing live - all merged, or the branches are gone`"
  - "the same room reached the panel only because `/api/tasks` now reads the rooms as well as the bridge's goal records (fixed 2026-09-09); before that it answered `[]` and the mislabel had nowhere to show"
acceptance: "a room whose agent is running, or whose worktree has uncommitted work, is never shown as `merged`; `merged` is claimed only when the branch's commits are reachable from its base, and the four chips' counts add up to `all` with no room in two of them"
generated_by: measurement
---

# A room that is working reads as `merged`, and the default filter hides it

The chip is derived from one number: how far the branch is ahead of its base. Nothing else is consulted -
not the 85 uncommitted files sitting in the same worktree, not the conversation's own
`execution_status: running`, and not whether the base actually contains those commits.

That would be a small inaccuracy if `ahead == 0` were rare. It is the normal case here: measured across two
specified tasks, the agents produced **no commits**, so the state a working room reports is exactly the
state the panel reads as finished. And because the dashboard opens on the `live` chip, the mislabel does not
merely look wrong - it removes the room from the page, under a sentence that says everything is either
merged or gone.

## What the three signals actually mean

| signal | what it proves |
|---|---|
| `ahead > 0` | there are commits to review; nothing about whether they landed |
| `ahead == 0` **and** `dirty > 0` | work in progress, uncommitted - the opposite of merged |
| `ahead == 0` **and** `dirty == 0` **and** the room is running | the agent has produced nothing yet |
| `ahead == 0` **and** the base contains the branch tip | genuinely merged |

Only the last row deserves the word. The distinction the current code cannot make is between *merged* and
*nothing yet*, and those are the two ends of a task's life.

## What to do

1. Ask the base, not the counter: a branch is `merged` when its tip is an ancestor of the base
   (`git merge-base --is-ancestor <branch> <base>`) **and** the worktree is clean.
2. Give the in-between state its own name and its own chip - `working` fits what it describes - and count
   `dirty` toward it. The room list already carries `dirty` and `dirty_partial`.
3. Take `execution_status` from the room record that `canvas_rows()` already reads; a running agent settles
   the question on its own, whatever git says.
4. Check the arithmetic afterwards: the four counts printed above the list must sum to `all`, with no room
   in two chips at once - that is the cheapest proof the classification is total.

## Why now

`/api/tasks` was answering `[]` until this afternoon, so this mislabel has never been visible on a real
rig. It became reachable the moment the rooms were wired in, and the first room to arrive was mislabelled.
Anything measured through that page from here on inherits the error.


## Closed 2026-09-10

The mislabel is gone and the classification is now total. `bf532be6` reads `working`.

### What the panel said before, on the live rig

```
$ ssh root@192.168.1.152 "pct exec 109 -- curl -s http://127.0.0.1:8099/api/tasks"   # summarised
room      state     ahead dirty  project            branch
bf532be6  merged        0    85  vicus              openhands/bf532be6-...
906b2a3f  merged        0    26  libs/@foundation   openhands/906b2a3f-...
3c5e6555  merged        0    85  vicus              openhands/3c5e6555-...
a4f69e5c  nobranch      0   129  kontrl             (none)
fcca452d  nobranch      0    26  libs/@foundation   (none)
cc68a54e  nobranch      0    85  vicus              (none)
48074102  nobranch      0    40  components/pie-js  (none)
```

Seven rooms, every one `ahead == 0`, three of them called `merged` with 85, 26 and 85 uncommitted files in
their worktrees. The chip arithmetic the page printed above that list: `live` counted `nobranch && dirty`
and `gone` counted every `nobranch`, so **live=4 merged=3 gone=4 all=7** — eleven over seven, with four
rooms in two chips each.

### What changed

`.working-room-not-merged.py` (5725 → 5798 lines, `review-server.bak-working-room-not-merged` beside it):

* `git_ok()`, because `merge-base --is-ancestor` answers in its exit code and prints nothing, while `git()`
  returns stdout and swallows the status. That is why the old code could not ask the question at all.
* `branch_state()` gains `merged_into_base`, asked of the base
  (`git merge-base --is-ancestor <branch> <base>`, cached with the rest of the branch answers).
* `canvas_rows()` carries `execution_status` out of the room record it was already reading. A goal record
  from the bridge has no such field, so it stays empty there and git alone decides that card.
* `item_of()` classifies into exactly four states, in this order: a running room is `working` whatever git
  says; no branch is `working` when the worktree is dirty and `gone` when it is not; a named branch that is
  missing is `gone`; commits ahead is `live`; and `merged` needs **both** the tip reachable from the base
  **and** a clean worktree. Anything left over is `working` — which is the `ahead == 0, not an ancestor`
  case the old code had no name for.
* the page counts one chip per state name (`CHIPS.forEach(name => { counts[name] = ... })`), so a card in
  two chips is no longer expressible. `nobranch` is gone as a *state*; the card still says "no branch" in
  its target tag, which is where that belonged.
* the review page opens on `working` rather than `live`, and the two empty-state sentences now say which
  question came back empty instead of asserting that everything is merged.
* `fillDirty()` re-reads the state when the full untracked count arrives: `dirty` in the first answer is
  tracked-only, so a project whose only changes are untracked files reads as clean there, and `merged` is
  the one word this task forbids for it.

`merged` is deliberately conservative: `dirty` is the project checkout's count, not the branch's, so while
anything in a checkout is uncommitted no branch in it reads as landed. That is the direction to be wrong in.

### The arithmetic, on the live rooms

```
$ ssh root@192.168.1.152 "pct exec 109 -- python3 /tmp/chipcheck.py"
room      execution_status  ahead  dirty  merged_into_base  branch?  -> chip
3c5e6555  finished              0     85  True              yes      -> working
48074102  finished              0     41  False             no       -> working
906b2a3f  finished              0     26  True              yes      -> working
a4f69e5c  finished              0    129  False             no       -> working
bf532be6  finished              0     85  True              yes      -> working
cc68a54e  finished              0     85  False             no       -> working
fcca452d  finished              0     26  False             no       -> working

chips: working=7  live=0  merged=0  gone=0   all=7
sum(four chips) = 7, all = 7
rooms in two chips or in none: none
rooms called `merged` while running or dirty: none
VERDICT: the classification is total and nothing dirty is called merged
```

`bf532be6` is `working`, not `merged`. Note what its row proves: `merged_into_base: True` and `ahead: 0` —
by the old rule it *is* merged, and by every other signal it is not.

**Honest limit on the running case.** All seven rooms report `execution_status: finished` tonight; the room
that was `running` when this was first measured has since stopped, so the live rig cannot show the
running-agent branch. It was checked against the task file's own table instead, by driving the installed
`item_of` with a stubbed `branch_state` (`.chip-truth-table.py`; importing review-server starts no server,
it has a `__main__` guard):

```
$ ssh root@192.168.1.152 "pct exec 109 -- python3 /tmp/tt.py"
imported /usr/local/bin/review-server: CHIPS = ('working', 'live', 'merged', 'gone'),
                                       ACTIVE_ROOM = ('running', 'idle', 'paused', 'stuck')

situation                                      status    ahead  dirty  ancestor  expect   got
running agent, nothing committed, clean tree   running   0      0      True      working  working
running agent, dirty tree, tip in base         running   0      85     True      working  working
finished, ahead 0, dirty 85, tip in base       finished  0      85     True      working  working
finished, ahead 0, clean, tip in base          finished  0      0      True      merged   merged
finished, ahead 0, clean, tip NOT in base      finished  0      0      False     working  working
finished, 3 commits ahead                      finished  3      0      False     live     live
finished, 3 commits ahead, dirty too           finished  3      40     False     live     live
branch named but gone from the repo            finished  0      12     False     gone     gone
no branch, dirty worktree                      finished  0      129    False     working  working
no branch, clean worktree                      finished  0      0      False     gone     gone
a bridge goal record: no status at all         -         0      0      True      merged   merged

VERDICT: every row of the task file's table classifies as the table says
```

### In the browser

`http://192.168.1.232:8099/?plain=1`, clean profile, nothing in `reviewFilter`:

```
chips:  "у роботі 7 [selected]"   "живе 0"   "злито 0"   "гілки немає 0"   "усі 7"
tasks-sub: 7 / 7
first card: vicus-arch-46-task-edit-split | у роботі / openhands/bf532be6-... → master / vicus
console errors: 0
```

Mirrored with `stacks-backup` (77 files) and at parity in all three places:

```
6cadc7ba589063539e5740bf5f4ec7b7  /usr/local/bin/review-server
6cadc7ba589063539e5740bf5f4ec7b7  /mnt/mega/free-llm/devtools-stacks/host-scripts/review-server
6cadc7ba589063539e5740bf5f4ec7b7  /home/ange007/Domains/free-llm/devtools-stacks/host-scripts/review-server
```

That md5 is the file after `rig-panel-07` also landed in it. Immediately after this task alone it was
`db783ca361a05e5171c7fbcb38ec64dc`, mirrored and proved at parity at the time.

Acceptance met in full: a room whose agent is running, or whose worktree has uncommitted work, is never
shown as `merged`; `merged` is claimed only when the branch's commits are reachable from its base and the
tree is clean; the four chips' counts add up to `all` with no room in two of them.
