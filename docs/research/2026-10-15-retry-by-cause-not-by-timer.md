# Retry by cause, not by timer (2026-10-15)

Owner decision, binding: after a room ends without its task file changing, what happens next is decided by WHY it ended, not by a clock.
Today the rig answers every such end with a pause (a `room-outcome-audit` mark that holds the task 72 h, doubling to 14 days, plus a 24 h
same-task cool-off), and on 2026-10-14 it sat with 0 of 3 lanes in use while tasks waited on those clocks. Design only; nothing is implemented.
Universal: lanes are roles, no project, provider or model names in any rule (task ids below are evidence, not rules). Code read at the
`installed` line; live state read-only on CT 109 (room-audit.json, goal records, the panel's `/api/inbox` and `/api/dash/rooms`, journals).
Paths are under `devtools-stacks/` unless said otherwise.

## 1. The policy

Revised after an independent review (2026-10-15): every claim in it was re-checked in the code; section 12 lists what held and what did not.

| cause (what the room left) | what happens next | a timer? |
|---|---|---|
| work exists (own commits, section 4), gate red (red check, review `changes`, stale review) | a fix round in the same room; when the fix budget is spent, the ladder as today (heir on the next rung, then split/park) at once | no |
| work exists, gate green | nothing: it is the owner's merge, not a failure and not a mark | no |
| work exists, the named test of the check was not found (and `check_expect` is neither `runs` nor `measures`) | one note per head telling the room to create the test; the same line on a DIFFERENT head again: owner park tied to the file version | no |
| work exists, merge refused for another reason (junk, overlap, approved head moved, consumer check unverified) | stays in "needs you": the owner decides; never a room fix round | no |
| no work of the room's own (`empty`) | ONE retry on the next rung (never the paid one) as soon as a lane is free; a second empty for the same file version, an empty on the top rung, or lanes that collapse to one: owner park with the reason | no |
| the room's heads survive only under an `attempt/` tag (the owner threw them away) | `superseded`: no mark, no hold, no card | no |
| the brief was edited (an owner edit, not a rig write) | lifts the parks tied to the old version and the cool-off, resets the empty count; does NOT lift the per-day cap | no |
| `cleared_on:` | is used ONCE: the first tick that sees its value lifts the parks written before that tick, and resets the counters once; the same line never lifts anything later | no |
| `unknown` (what the room left could not be read) | not a verdict: excluded while unreadable, re-read every tick; goal-watch down: one rig notice and the 24 h clock stands still; goal-watch up and still unread after 24 h: an owner park `unread` | no |
| `deferred` (the bridge has not looked yet) | excluded from dispatch until the look is recorded or `LOOK_GRACE`, then `unknown` | no |

The only thing that appears in "needs you" for this subject is the owner park and a merge decision. Everything else is the rig's, shown on the task
card as a state with its next step, not as a card to act on.


## 2. What the code does today (cited)

**How a mark is decided.** `host-scripts/room-outcome-audit` `main()` walks `finished` rooms. A room is "untouched" when neither the main
checkout's file mtime (`:1364`) nor the room's own branch (`branch_touched_task_file`, `:431`) shows the task file changed. Then the kind is read
off the branch tip only: `task_branch_empty()` (`:379`) is true when `git rev-list --count <main>..<branch>` is 0, **or the branch does not exist**
(`:415`, "never created"). The mark is `told[task] = {cid, at, kind}` where kind is `empty` (tip 0 ahead), `committed_no_writeup` (tip ahead)
or `unknown` (unreadable) (`:1437-1447`, `mark()` at `:119`). Nothing else is consulted: not the goal record, not the bridge's left-work look,
not the gate result. A mark is written once per room (`_mark_cid(told.get(task)) == cid` -> `continue`, `:1432`) and never revised.
`--migrate-marks` / `reclassify_unknown_marks()` (`:1748`, `:1812`) repeat the same tip read for old marks.

**How the dispatcher reads it.** `rig-autodispatch` `judge_task()` (`:1475`): `owner_hold` first (`:1501`), then the mark (`:1510-1549`).
`empty`/`unknown` marks hold until the file is edited (mtime later than the mark plus 300 s, `stale.audit_lapse`, `rig-core/rigcore/common/stale.py:83`),
until `audit_wait_h(n)` (72 h, doubling, cap 336 h: `stale.py:27-28,78`) or until `cleared_on:` is dated on/after the mark. The count `n` lives in the
dispatcher's own state (`note_audit_mark`, `:889`). `committed_no_writeup` is NOT excluded by the mark and falls through to the same-task
cool-off (`:1551-1555` -> `same_task_cooloff` `:1451` -> `rigcore/common/cooloff.py:cooloff_hold`). That function returns "" only for a
review that asked for changes (the ladder decides); a room whose outcome is `done`, whose review is `ok`, or that waits for a merge holds 24 h
(`cooloff.py` "waits on review or merge" line); `partial/blocked/wrong-task` hold 6 h. The only lever there is `cleared_on:` (`:1451-1458`); a file
mtime was deliberately refused because MEGA sync and the rig's own split commit also touch the file.

**What the panel does with a mark.** `host-scripts/review-server` `task_audit_hold()` (`:2521`) returns the "second empty run means a person" sentence
for ANY mark of ANY kind (it reads only `told/retried/replaced`, never `kind`), the card gets `audit_hold`, and `rigcore/panel/states.py:98-102`
turns that into state `gaveup`, whose next actor is the owner (`states.py:34`). `rigcore/panel/inbox.py` puts every `gaveup` task into the
"needs me" list (`GAVEUP`, `inbox.py:44`, actions scratch/continue/clear/split/close). Live, 2026-10-15: `/api/inbox` has 2 decisions and
**4 gaveup cards, all four `audit_hold`, each with `marks: 1`** - the first mark of a task already says "a second empty run".

**The ladder.** `rigcore/common/ladder.py`: rungs `code -> strong -> (split | park)`, plus `last-chance` for a STAGE only; `next_step()` picks the
next lane from per-lane failures, a lane that failed the task once never gets it again (`MODEL_FAIL_LIMIT = 1`). The stateful half is
`rigcore/lanes.py:rotate_worker` (`:398`), called by the fix-round path with the review fix rounds so far: it credits the failed round to the
room's lane, records `model_ladder`, `model_failures`, `ladder_state` on the goal record, and (unless `record_only`) switches the room's lane.
`end_ladder` (`:480`) acts on `split`/`park`. A NEW room starts on the rung the previous rejected room reached: `review-server attempt_lane()`
(`:1994`) -> `parked.newest_rejected` -> `ladder.reached_lane/start_lane`. `parked.newest_rejected` counts a room if its own review rejected it
**or `ceiling_cut` is stamped on it** (`rigcore/common/parked.py:160-175`) - the existing precedent for "a room that ended badly without a review
still counts as a rung".

**Fix rounds.** `rigcore/review/reviewer.py:auto_fix_round` (`:911`), counted by `rigcore/common/fixbudget.py` (`AUTO_FIX_ROUNDS_MAX = 2`,
`rigcore/common/config.py:519`; side kinds `hygiene/regression/prereview/done_refused/build`, cap `SIDE_CAP = 2`). A red task check is handed back to
the room once per head (`oh-telegram/goal-watch.py:826-832`, `gate/check.py:check_fix_note` `:445`); review waits for green
(`gate/check.py:red_at_head`). A check that is **unmeasured** (the command ran, exit 0, but the named test was not found) is neither green nor red:
`check_gate_run` gives no `False`, nothing is sent, and the gate's `merge_why` just says "check not measured".

**Parks.** `rigcore/common/parked.py`: `task-parks.json`, `park()` (`:256`), `owner_hold()` (`:521`) - the one rule both the dispatcher and the bridge
ask. The kinds: a plain park lifted by a `cleared_on:` dated on/after it; `ladder` park (a STAGE whose every rung was rejected); `rejected_hold`
(`MAX_REJECTED = 3`); `ready_unmerged`; and the new `SPLIT_PERSON` (`:33`), which is tied to the task file's **content hash**: `park(..., sig=task_sig(...))`
and `owner_hold` lifts it the moment `task_sig` differs (`:326`, `:524-531`). Pattern to reuse: a park keyed on the file version needs no clock and no
`cleared_on`.

**Bounds that exist already.** `roomburn.EMPTY_MAX = 3` (rooms the rig threw away empty per task per day -> `gaveup`, a rig problem), `parked.MAX_HEIRS = 3`,
`MAX_REJECTED = 3`, `AUTO_FIX_ROUNDS_MAX = 2`, the ladder's one-failure-per-lane rule, `FAILURE_RETRY_COOLOFF_MIN` for dispatch failures, project
cool-offs, and `MAX_PER_DAY = 200` (an absurdity guard, `:256`). Nothing bounds "rooms started on one task per day" by cause.

## 3. The root causes of the idle day

1. **The wrong tool for the question.** A clock answers "how long since", while the question is "what did the room leave, and what can be done
   about it". `empty` waits 72 h+ for no reason (the next rung has never been tried); `committed` work with a red gate waits 24 h for a clock that
   the ladder and fix rounds were built to replace; and an edited file does not clear the cool-off (mtime was refused, nothing else was offered).
2. **The mark is the wrong classifier** (section 4). It is read off the current branch tip, before the bridge has looked at the tree, and never
   revised; a wrong `empty` then holds the task for days and puts a card in front of the owner.

3. **`cleared_on` is a day-long amnesty (found by the review).** `parked.cleared_epoch` dates a `cleared_on:` 23:59:59 of its day and `parked.lifted()`
   accepts any park written before that instant (`parked.py:335,508`), so a park the rig writes LATER the same day is lifted too; the dispatcher's cool-off does the same
   (`rig-autodispatch:1455`). A person who writes today's date cancels every park and cap for the rest of the day. Any cap the new design adds would be void at the owner's
   first `cleared_on`; section 6.3 fixes the lever itself.

## 4. Classification: `empty` vs `committed` vs `superseded` vs the wip path

Facts, measured:

* Two wip paths exist. (a) While a room runs, goal-watch commits its dirty tree as `wip:` at most every `CHECKPOINT_SECONDS = 600`
  (`oh-telegram/goal-watch.py:~591`, `rigcore/git.py:checkpoint_commit` `:472`, commit subject prefix "робота агента:" at `git.py:437`, identity
  `agent <agent@local>` at `git.py:446`). (b) When a room has ended, `commit_left_work` (`goal-watch.py:333`, called at `:621`) commits what is left in the tree,
  then records `left_work_state` (`clean|committed|refused|unread`, `records.py:work_pending` `:950`). Agents cannot commit (deny-git-writes): the bridge is the only
  committer on the agent's behalf, under that one identity. The rig's own commits use other identities (`rig`: hygiene `gate/hygiene.py:419`, lint autofix `gate/validate.py:398`).
* **The audit decides the kind before (b) has necessarily run.** It does not wait for `left_work_state`; `work_not_secured()` (`room-outcome-audit:152`)
  is called only on the delete-and-redispatch path (`:1388`), never on the mark path (`:1432-1447`). Room 6296c655: ended 19:19:59, audit wrote
  `empty` at 19:21:21, goal-watch's look at the tree ran at ~19:22:35-46 - an 85 s race won by the wrong process.
* **The tip is the wrong evidence, in BOTH directions.**
  * Too little: case 4f10b259, the branch tip was reset to base by the owner's "from scratch" (`reset_task_branch`, defined `review-server:5074`, called at `:6229`), so
    `rev-list --count` read 0. The same function returns "empty" for a branch that no longer exists (case 861712bb).
  * Too much (found by the review): a room inherits. `continue_task_branch` (`review-server:4720`) puts a fresh room on a previous attempt's branch, so "tip ahead of
    base" is true for a room that did nothing; the heir's `copy_checkpoint` (`gate/rounds.py:289`, called from `handover.py:1138`) points its `refs/rig/best/<cid>` at the
    parent's commit, so "a best ref exists" is true too. And the rig's own commits move the tip (hygiene, lint autofix).
  * After the owner's reset, an old best ref names a commit that is not an ancestor of the new base, so "is it an ancestor of the start" alone is not enough (4.1).

### 4.1 Evidence of work is the room's own commits

* `start_head`: the branch tip at the moment the room was made. Stamped on the goal record by `dispatch_task` (`review-server:6083`, after `continue_task_branch`/
  `reset_task_branch` have settled the branch) and by the handover that creates an heir (the tip it hands over). A record without one (every room that exists
  today) has none: `classify_end` never invents a start (rule 4 below).
* **Work** = at least one commit in `start_head..<tip>` whose author is the agent identity (`agent`: the bridge's `wip:` and "робота агента:" commits) and that changes
  at least one non-junk path. Junk is the hygiene module's own pattern list (one shared function, not a second list). Commits by `rig` (hygiene, autofix, scout, split, gate)
  are not work. A commit that only touches the task file under `docs/TASKS/` is not work either.
* A best ref `refs/rig/best/<cid>` counts only if its commit is not `start_head` and `start_head` is its ancestor (it lies ahead of the start, on this room's own line).
  An inherited one is `start_head` or an ancestor of it; after a reset it is off the line: neither counts.
* Heads recorded by the look (`checkpoint_heads`, `left_work_heads`) count only when they pass the same two tests (agent author, inside `start_head..`).

### 4.2 The kinds

`classify_end` returns one of:

1. **`deferred`**: no verdict yet. `records.work_pending(row, branch, ended_at, grace=None)` is true (the bridge has not looked since the end) and `now - ended_at < LOOK_GRACE = 2 h`.
   `unread` or `refused` keeps it deferred; after `LOOK_GRACE` it is `unknown`. `deferred` is EXCLUDED from dispatch (no new room on a branch whose look is pending),
   without a mark, a card or a timer.
2. **`committed`**: work exists by 4.1.
3. **`superseded`**: no work by 4.1 on the live line, but the room's heads (`checkpoint_heads`, `left_work_heads`, best ref, read as commits) are reachable from an
   `attempt/<task>/*` tag and from no branch. That is work the owner threw away on purpose (`reset_task_branch` tags the old head first). No mark, no hold, no card, no retry.
4. **`empty`**: the look recorded `clean` (or `committed` with nothing passing 4.1), and none of the above. A room without `start_head` is `empty` only when the old tip evidence
   says 0 ahead AND the look says `clean`; otherwise `unknown`.
5. **`unknown`**: the evidence cannot be read: a missing branch without a `clean` look, no look recorded, a look `unread`/`refused` past `LOOK_GRACE`.

The branch name comes from the room's tags (the `task/...` tag on the conversation), not from the goal record: a record can lack `branch` (`records.py:963` reads it as optional).
The room's own claim (`outcome_note`) is kept beside the verdict, so "said it changed X, the tree held nothing" is visible to the owner.

Was 6296c655 misclassified? By ordering yes (decided before the look), by outcome probably not: no wip was possible (ended in ~3 min), the look recorded `clean` with
no heads. It stays `empty` with the claim recorded - the fix is ordering plus evidence. 4f10b259 changes: section 5.

## 5. The five cases of 2026-10-14

| room | what the live record shows | verdict today | what the new policy does |
|---|---|---|---|
| **kontrl-ts-16e s1, 8a2bf978** | finished, 90 calls, commits, review `ok`, `merge_ok: false`, `merge_why` "task check not measured: named test not found" (`left_work clean`, `review_ok`). Mark `committed_no_writeup`; dispatcher "dispatched 5.0 h ago (cool-off 24 h)", `gaveup`/`audit_hold` card. The operator then edited the file; the clock still held. | held 24 h, card in "needs you" | `committed` (agent commits in `start_head..`). Gate `named_test_missing`: the check line is the named-test branch (`check.py:355-357`) and `check_expect` is neither `runs` nor `measures`, read from the `check_*` fields, not from `merge_why`. goal-watch sends `check_fix_note` once per head (side kind `check`, cap 2). The same line on a DIFFERENT head again: owner park `check_unmeasurable` tied to `brief_sig`. The operator's edit is an owner edit (a hash that is neither the room's start hash nor a rig hash): park and cool-off lifted the same tick, the new room starts on the rung the old one reached. No `audit_hold` card; the card shows "fix round 1/2" or "waiting for the file". |
| **foundation-test-14 s1, 6296c655** | 25 calls, 3 min, ended 19:19:59; no commit, no checkpoint, tree `clean` at the look, claim: "updated package.json ...". Mark `empty` 19:21:21 held to 2026-10-17. | held 72 h | `deferred` until the look (19:22:46), then `empty` #1 for this `brief_sig`, claim kept. The next room starts on the strong rung as soon as a lane is free (never the paid rung). If that is `empty` too, or this room already ran on the top rung, or the lanes collapse to one: owner park `empty` with both room ids and the claim vs tree line, tied to the file version. |
| **foundation-test-13 s1, f7144cd6** | wip commit 19:13, agent-work commit 19:18, review `changes`, `merge_ok: false`; mark `committed_no_writeup`; the stage was later closed because its parent merged whole. | an orphan on the audit list | `committed`, gate `review_changes`: fix round (it was pending) then `rotate_worker`. A task whose file is in `done/` or gone has no hold and no card; the mark is dropped by the audit's "no task file any more" branch (`room-outcome-audit:1351`) and by the migration. |
| **kontrl-e2e-61 s1, 861712bb** | 43 calls, outcome note claims spec edits "unable to verify locally"; look `clean`, no heads, no checkpoint; the branch no longer exists. Mark 2026-10-13, due 10-16; still a `gaveup` card on 10-15. | held 72 h | `empty` #1 because the look recorded `clean`; with a missing branch and no clean look it would be `unknown`. One retry on the strong rung at once; whatever it does, the owner sees a fix round on real work or a park with reasons, never a 72 h wait. |
| **foundation-test-12, 4f10b259** | two wip commits (2026-10-05), review `ok` on the later one; the owner's "from scratch" reset the branch to base, old head kept as `attempt/<task>/1` and `refs/rig/best/4f10b259-...`. Tip reads 0 ahead; mark `empty` 10-10, held to 10-16. | `empty`, 144 h, `audit_hold` card | **`superseded`** (a correction of the first draft, which said `committed`): the heads are reachable only from an `attempt/` tag, i.e. the owner threw the work away. No mark, no hold, no card; the migration drops the mark and the task is dispatchable. The gate fact "approved ce6c22e, branch is on f155f2eb" is no longer a fix-round matter: nothing waits on that head. |

## 6. The design

### 6.1 One pure module: `rigcore/common/cause.py` (replaces `stale.audit_*`)

```
classify_end(room_row, goal_row, facts) -> {"kind": committed|empty|superseded|unknown|deferred, "why", "claim", "heads"}   # section 4, no I/O
decide(kind, gate, ledger, now)         -> {"action": none|fix_round|next_rung|retry_rung|owner|wait_look|reread|notice, "why", "park_kind"}
brief_sig(text)                         -> hash of the task text the room is briefed with (6.3)
```

`gate` is read from the goal record's `check_*` fields (`check_state`, `check_green`, `check_line`, `check_expect`, `check_unmeasured_head`) plus `review_verdict` and
`merge_ok`, NEVER from the `merge_why` sentence (it is a human line, and a consumer-check "unverified" is worded there too). One of:
`ok | red | named_test_missing | rig_unmeasured | review_changes | review_stale | merge_refused_other | none`.

* `named_test_missing` is a distinct cause code set ONLY at the `gate/check.py:355-357` branch (a step naming a test or filter ran no test), and only when `check_expect` is neither `runs`
  nor `measures`; it is recorded next to `check_state` (a code, not a reading of the line).
* `rig_unmeasured` is every other `unmeasured(...)` exit (`check.py:299-332`, `:349-354`: retired tree, a command that does not run, no worktree, serverkit unreachable, a broken base).
  These are rig faults, not the room's: the decision is `notice` (measured again next tick), never a fix round, never a park, never a rung.
* `merge_refused_other` = `merge_ok` false while the check and review are green: junk, overlap, approved head moved, consumer check unverified. `decide` returns `owner`.

### 6.2 `cause.decide`, the final table

Inputs: kind, gate, the ledger (`empties_since_sig`, rooms in the last day, rooms for this file version) and the ladder (whether the room's lane is the top rung, and whether `code` and
`strong` resolve to different links).

| kind | gate | decide returns | park kind (lifted by) | note |
|---|---|---|---|---|
| deferred | any | `wait_look` | none | excluded from dispatch; no card |
| superseded | any | `none` | none | no mark, no hold, no card |
| unknown | any | `reread` (goal-watch up) or `notice` (goal-watch down) | `unread` after 24 h with the watcher up (edit or once-used `cleared_on`) | no per-task owner park when the watcher is down |
| committed | `ok` | `none` | none | the owner's merge |
| committed | `red`, `review_changes`, `review_stale` | `fix_round`; budget spent: `next_rung` (`rotate_worker` as today, incl. split/park) | the ladder's own parks | unchanged path; `cooloff_hold` returns "" for these |
| committed | `named_test_missing` | `fix_round` (side kind `check`, one note per head); the same signature on a DIFFERENT head a second time: `owner` | `check_unmeasurable` (edit or once-used `cleared_on`) | the file is the defect, no rung is spent |
| committed | `rig_unmeasured` | `notice` (measure again) | none | rig fault; never a fix round |
| committed | `merge_refused_other` | `owner` | none (a card, not a park) | stays in "needs you" |
| empty | any | first empty for this file version and a distinct non-paid rung exists: `retry_rung` | none | uses `empties_since_sig`, not the ladder's failure count (below) |
| empty | any | second empty for this file version, OR the room ran on the top rung, OR `code` and `strong` resolve to the same links: `owner` | `empty` (edit or once-used `cleared_on`) | the reason names the rooms and the claim vs tree line |
| any | any | per-file-version cap reached: `owner` | `attempts` (a `brief_sig` change only) | |
| any | any | per-day cap reached: `owner` | `attempts_day` (a once-used `cleared_on` only; an edit does not lift it) | |

**Empties and the ladder (decided).** The first draft recorded an empty as a failed round through `rotate_worker(record_only=True)`. That is wrong in two places: on the strong rung
`record_only` records the rung `split` (`lanes.py:398+`), and `ladder_split_why` (`rig-autodispatch:578`, used at `:1551`, `:1997`, `:2086`) would send the task to the splitter instead of the
owner; and a stage's third rung is `last-chance`, a paid lane. So:

* an empty is counted in its own counter, `empties_since_sig` (kept with the park store, keyed by task, reset by an owner edit), and NEVER moves `model_failures`, `ladder_state` or `model_ladder`;
* the start lane of the retry is picked by a new small function next to `ladder.start_lane`: `retry_lane(own, strong, empties)` returns the `strong` lane after the first empty on `own`, and "" (owner)
  for an empty on `strong`; it never returns the `last-chance` lane (a stage's money rung is never spent on an empty);
* `parked.newest_rejected` is NOT extended for empties (the first draft's idea of counting `ended_empty` beside `ceiling_cut` is dropped): `attempt_lane()` (`review-server:1994`) asks `retry_lane`
  first when the newest room of the task is `empty` for the current file version, and falls back to the ladder's own answer otherwise;
* if `code` and `strong` resolve to the same links (`lanes.strong_rung`, the usable-lane check), "retry on another model" collapses: the answer is `owner` at once with the reason
  "the code and strong lanes resolve to the same links, a retry would be the same attempt".

### 6.3 `brief_sig`, `cleared_on` once, and what counts as an edit

**What is hashed.** An ALLOW-list of what the room is briefed with (`worker_brief`, `review-server:4215`): the title, the body (all sections EXCEPT a `## Outcome (rig,` section, cut only up to
the next `## ` heading, not to the end of the file: `review-server:_strip_outcome_stanza` `:2587` strips everything after the marker, which would hide an owner's note appended after it), and the
front-matter keys `files`, `check`, `check_expect`, `acceptance`, `assumptions`, `steps`, `carried_from`, `depends_on`. NOT hashed: `lane`, `scouted`, `cleared_on`, `blocked_on`, anything else.
Whitespace-normalised. The owner's `## Owner's note (date)` (`panel/taskfile.py:52`) and the panel's "assume" edit (`panel/taskfile.py:65`) are body or `assumptions` changes, so they change the hash.

**The scout and the splitter write allow-listed keys** (`scout.task_fields`, `scout.py:481-486`: `files`, `check`, `acceptance`, `assumptions`, `steps`, plus `lane` and `scouted`; a re-scout also runs
`merge_files`, `scout.py:467-478`, applied at `:739-740` with `overwrite=False`). A hash of the allow-list alone would read a scout write as an owner edit. Hence:

* **Rig hashes.** Every rig writer records the hash it produced in a small store (`brief-sigs.json`: per task, the room-start hash, a short list of rig hashes, `owner_edit_at`): the scout and split
  writers, `commit_files` called by a rig caller, `write_task` (`common/taskfile.py:245`) for rig callers, the audit's writes and the stage-close notes. `_split.commit_files` is shared with the OWNER's
  panel edit (`panel/taskfile.py:78`), so "this is a rig write" is a parameter of the CALLER (default: owner), and the panel never passes it.
* **An owner edit** is a hash that is neither the room's start hash nor a rig hash.
* A rig writer that finds the file's current hash is neither a start nor a rig hash first records that hash as an owner edit (`owner_edit_at = now`), then writes. Otherwise a rig write laid over an
  unseen owner edit would hide it.
* A record with no start hash takes the file's current hash as its baseline at first read, so only edits after the migration count.

**`cleared_on` is used once.** Today `cleared_epoch` is 23:59:59 of the named day and `lifted()` accepts any park written before it, so a `cleared_on` cancels every park and cap for the rest of the day.
New rule: a small store (`cleared-seen.json`, written by the one tick that reads it, under the park store's lock) records `{task: {value, first_seen}}`. The first time a value is seen it gets
`first_seen = now`; `lifted(entry, ...)` compares the park's time to `first_seen`, not to the end of the named day, so it lifts only parks written BEFORE that moment; the same tick resets
`empties_since_sig` and the counters of the task once (a base time `counted_after = first_seen`). The same date written again lifts nothing. The cool-off at `rig-autodispatch:1455` uses
`first_seen >= sent` instead of the end-of-day epoch (one comparison, same store).

**Parks and what lifts them.**

| park kind | lifted by |
|---|---|
| `empty`, `check_unmeasurable`, `unread` | an owner edit (`brief_sig` change) or a once-used `cleared_on` |
| `attempts` (per file version) | ONLY a `brief_sig` change; a `cleared_on` resets the counters once but does not lift this park |
| `attempts_day` (per day) | ONLY a once-used `cleared_on`; an edit does not lift it |
| `split_person` | as today (the content hash of the raw file) |

`owner_hold` generalises the `SPLIT_PERSON` branch (`parked.py:524-531`) over these kinds. `same_task_cooloff` is skipped when the newest room's start hash differs from the file's hash now AND that
hash is an owner edit.

**The `cooloff_hold` order.** The exemption for a room whose own gate is red or unmeasured must come BEFORE the "review ok / merge_ok" branch (`cooloff.py:32,38`), otherwise a room with a green
review and a red check still holds 24 h.

### 6.4 Where each piece lives (one place per decision)

| decision | owner | note |
|---|---|---|
| when is the end read | the audit defers on `work_pending`; the bridge's look is the source | no new store |
| kind | `cause.classify_end`, called by the audit and by goal-watch (one pure function) | the tip is one input; `start_head` is the anchor |
| what next | `cause.decide` | called by the audit for the stamp, by `rig-autodispatch.judge_task`, by `parked.owner_hold` for admission, by the panel for the card words |
| every cap and every park | `parked.owner_hold` | the dispatcher and the bridge both call it; caps are computed there and nowhere else |
| the rung | `ladder` + `lanes.rotate_worker` for rejections; `ladder.retry_lane` for empties | reused, not copied |
| the stop | `parked.park(..., sig=brief_sig)` | reused |
| the card | `panel.states.task_state` + `owner_hold` in the dashboard row | section 8 |

### 6.5 What the audit walks

* `room-outcome-audit` lists only the newest 30 rooms (`:1303`, `limit=30`); a mark for an older room is never revisited. The new pass walks the MARK STORE (`told`/`retried`/`replaced`) plus the rooms
  that finished since the last pass, not the room list.
* A handed-over room is skipped (goal-watch skips it too, `goal-watch.py:567-574`, so it never gets a fresh `left_work_state`).
* If the bridge is down, every room would read `unread`. When goal-watch is not running (its heartbeat is stale), the 24 h `unread` clock is PAUSED and ONE rig notice is raised, not one owner park per
  task. The pause is a stored "paused since", so the clock resumes where it stopped.

## 7. Budget and safety: what stops a task consuming the lanes

1. **A retry only fills a free lane.** `places.admit` is the gate; fix rounds and transient resumes keep priority. New: among dispatchable tasks of equal severity, the one with fewer rooms in the last 24 h goes first.
2. **Empty is bounded by 2 per file version** (first -> next rung, second -> owner; empty on the top rung -> owner).
3. **A per-task per-day room cap, with no edit exemption.** `ATTEMPTS_PER_DAY = 4`: rooms opened for the task in the last 24 h, counted from the `roomburn` ledger (`room-burn.jsonl`, per task per
   day, `roomburn.per_task`, event `opened`), not from `room_ended_badly` (`rig-autodispatch:1089-1119`: it judges one room, it is not a ledger) and not from goal records (goal-watch prunes them,
   `goal-watch.py:491-523`). Every room counts, including the first one after an edit. At the cap: park `attempts_day`; only a once-used `cleared_on` lifts it (6.3). Rooms that ended on an infra fault are
   written to the ledger with `infra: true` and skipped when counting.
4. **A per-file-version cap.** `ATTEMPTS_PER_SIG = 6` rooms since the last owner edit; then park `attempts`, lifted only by a `brief_sig` change. A task the owner never touches cannot cost more than 6 rooms.
5. **All caps are computed inside `parked.owner_hold`**, which the dispatcher and the bridge both call, so a heir, a findings room or a fix round is held by the same count as a new room.
6. **Existing limits stay:** fix rounds 2 + side kinds 2 each, the ladder's one failure per lane, `MAX_HEIRS 3`, `MAX_REJECTED 3`, `roomburn.EMPTY_MAX 3`, the project cool-offs.
7. **The failure breaker** (`rig-autodispatch:1124-1159`: 3 rooms in a row that `room_ended_badly`, which says "finished with 0 commits" for an empty): retrying an empty at once makes three in a row more likely, and
   each would trip it. Decision: an `empty` room whose verdict is `retry_rung` is NOT counted by `scheduler_failure_streak` (the rig is executing a policy, not failing); an `empty` that ends in an owner
   park is counted. The breaker guards a broken scheduler; a task-level policy has its own, tighter caps (2 per version, 4 per day).
8. **The owner park is the end state and the only one.** Every road ends in `parked.park` with a reason, a kind and the file version; the lever is an owner edit or a once-used `cleared_on`. No state ends in a timer.

## 8. What the panel shows

`panel.states.task_state` (`panel/states.py:117`) reads the end verdict, not the `audit_hold` string, AND it reads parks: today it never does (no read of `parks` in that function), so a park written by
`parked.park` would show as `queued`. Add `owner_hold` (`{kind, reason}` from `parked.owner_hold`) to the dashboard task row; any park maps to `gaveup` / `owner_park`. `audit_hold` (and `task_audit_hold`,
`review-server:2521`) is removed once the migration below has run.

| state of the task | panel state, next actor | "needs you"? | the words on the card |
|---|---|---|---|
| work exists, red gate, fix budget left | `working` / `fix_round`, rig | no | "fix round N of 2: what the gate said" |
| work exists, fix budget spent, next rung available | `queued` / `next_rung`, rig | no | "rejected on code, next attempt on strong" |
| work exists, green | `mergeable`, owner (as today) | yes - a merge decision | unchanged |
| merge refused for another reason (junk, overlap, approved head moved, consumer unverified) | `needs` / `merge_refused`, owner (`decide()` returns `owner`) | **yes** | the gate's own sentence |
| rig-unmeasured check | `waiting` / `check_unmeasured`, rig | no (rig section) | "the check could not be run: why; measured again" |
| empty #1 | `queued` / `retry_rung`, rig | no | "a room left nothing (tree clean); one retry on the next rung" + the claim |
| superseded | not shown for this subject | no | none |
| any park (`empty` #2, empty on top rung, lanes collapsed, `attempts`, `attempts_day`, `check_unmeasurable`, `unread`) | `gaveup` / `owner_park`, owner | **yes** | kind + reason + the way out (edit the file; for `attempts_day` use "clear") |
| unknown / deferred | `waiting` / `unread` or `look_pending`, rig | no (rig section, info) | "the rig cannot read / has not yet read what room X left" |
| task file edited by the owner | back to `queued`; parks tied to the old version are gone | no | "the file changed: starts fresh" |

Actions for the owner-park card are the existing `gaveup` ones (`inbox.py` `ACTIONS["gaveup"]`). The `clear` action writes `cleared_on:` as today; the store of 6.3 makes it a once-used lever.

## 9. Migration of the existing marks

One pass, `room-outcome-audit --migrate-causes`, dry-run by default, backing the state file up first (the same pattern as `reclassify_unknown_marks`). It walks the mark store (6.5), not the room list.
State on 109 today: 32 `told/empty`, 11 `told/committed_no_writeup`, 3 `replaced/null`, 2 `retried/empty`, 1 `retried/committed_no_writeup`.

1. Task file gone or in `done/`: drop the entry.
2. Rooms have no `start_head` (all existing ones), so read the evidence conservatively:
   * heads (`checkpoint_heads`, `left_work_heads`, best ref) reachable only from an `attempt/` tag: **`superseded`**, drop the mark (4f10b259 lands here).
   * heads on the live branch authored by `agent` and not junk: `committed`, drop the mark, the bridge's gate decides (the list goes in the report).
   * `empty` and the file was edited since (mtime later than the mark: the only evidence an old mark has): drop it.
   * `empty`, unedited, look `clean`: keep as `empties_since_sig = 1`, baseline hash = the file's hash now; the task is dispatchable at once and its next room starts on the strong rung. If the mark's lane was the
     top rung: write the park `empty` instead.
   * anything unreadable: `unknown` (re-read each tick, no timer).
3. `replaced` entries: keep as history; the new code does not read `replaced` as an exclusion.
4. Remove `audit_expiry` from the dispatcher's state.

Output: a table (task, old kind, new kind, action). The four live `audit_hold` cards become: 8a2bf978 not a mark (committed, gate), 4f10b259 gone (superseded), 6296c655 and 861712bb `empty #1`,
dispatched on the strong rung.

## 10. Implementation plan (small, ordered, each step green on its own)

All tests are written in `tests/` and run ONLY in the 109/105 test slots (never locally), narrow first (`--grep`), the full suite once before the merge, at most 2 agents.

1. **`start_head` + `classify_end` + `brief_sig`** (pure; no behaviour change). Stamp `start_head` on the goal record in `dispatch_task` and in the handover. `cause.classify_end` with the 4.1 evidence rules and
   `taskfile.brief_sig` (allow-list, Outcome cut to the next `## `). Tests: the five cases as fixtures; an inherited branch with no new agent commit is `empty`; a rig-only commit (hygiene, autofix) is not work;
   an inherited best ref is not work; a reset branch with heads only under an `attempt/` tag is `superseded`; a missing branch with `clean` is `empty`, without is `unknown`; no look yet is `deferred`; `brief_sig`
   ignores `lane`, `scouted`, `cleared_on`, whitespace and a rig Outcome section, but changes on an owner's note placed after an Outcome section.
2. **The rig-hash store and the once-used `cleared_on`** (`brief-sigs.json`, `cleared-seen.json`; `parked.lifted` and the cool-off compare to `first_seen`). Tests: a scout write is not an owner edit; a panel assume edit is;
   a rig write over an unseen owner edit records the owner edit first; the same `cleared_on` value written twice lifts nothing the second time; counters reset once.
3. **The audit uses `classify_end`** (`room-outcome-audit`): walk the mark store, skip handed-over rooms, defer on `work_pending`, no mark for `committed` or `superseded`, the branch from the room tags. Tests: extend
   `tests/test_room_outcome_audit_reclassify_unknown.py`; the 85-second race; the reset-branch case; a mark for a room older than the newest 30 is revisited; goal-watch down pauses the 24 h clock and gives one notice.
4. **`cause.decide` + `ladder.retry_lane`** + `empties_since_sig`; `attempt_lane()` asks `retry_lane` first. Tests in `test_rejected_task_ladder.py` / `test_worker_ladder.py` style: first empty -> strong; an empty on strong ->
   owner; never the `last-chance` lane; `model_failures` and `ladder_state` do not move; `ladder_split_why` stays empty after two empties; the same links on both lanes -> owner with that reason.
5. **Parks keyed on the right signal, caps in `owner_hold`**: `empty`, `check_unmeasurable`, `unread`, `attempts` (edit only), `attempts_day` (once-used `cleared_on` only); caps counted from the `roomburn` ledger.
   `same_task_cooloff` uses the owner-edit signal; the red/unmeasured exemption in `cooloff_hold` goes before the "review ok" branch; the breaker skips a retried empty. Tests:
   `test_cooloff_follows_how_the_room_ended.py`, `test_autodispatch_audit_mark_expiry.py` (rewrite: no `audit_wait_h`), a no-loop test, the per-day cap is not lifted by an edit, a once-used `cleared_on` test.
6. **Gate causes**: `named_test_missing` (set only at `check.py:355-357`, `check_expect` neither `runs` nor `measures`) vs `rig_unmeasured`; `check_fix_note`, side kind `check`; the same signature on different heads twice
   -> park; the gate read from `check_*` fields. Tests: a retired tree or an unreachable runner is a notice, not a note; a consumer-check "unverified" is never a fix round.
7. **Panel**: `task_state` reads `owner_hold` and the cause codes; `decide()` returns `owner` for `merge_refused_other`; remove `task_audit_hold` / `audit_hold` / `AUDIT_WAIT_*` from the card; words in both languages
   (`rigcore/i18n`). Tests: replace `test_review_server_task_audit_hold.py`, a `tests/tier2/` API test for the states in section 8 (any park -> `gaveup`/`owner_park`), `test_stale_rules.py` trimmed.
8. **Migration** `--migrate-causes` (dry-run on 109, read the table, apply), then delete `stale.audit_*` and `audit_expiry` in the same change that stops reading them.
9. **Install**: the `rigcore` release and the three scripts together (`rig-change`: md5 parity repo -> CT 109 and 105 for the bridge), goal-watch last. One live proof per batch: edit a test task's file and see the
   park lifted within a tick; run an empty room twice and see the park with its reason; write a `cleared_on` twice and see it lift once.

## 11. Open points

* The writers of `brief_sig` keys: step 2 must list every rig writer by reading the callers of `commit_files`, `write_task` and `set_fields`; a missed one is bounded by the caps of section 7, not a loop, and the step-2
  test must cover each known writer.
* Other teardown paths of a branch (worktree gc, a branch deleted after a merge) are not audited here; they read as `unknown`, which is safe.
* `LOOK_GRACE = 2 h`, `UNREAD_PARK_H = 24`, `ATTEMPTS_PER_DAY = 4`, `ATTEMPTS_PER_SIG = 6` are first values from the existing bounds, not measured. They are settings, not code.
* How often `code` and `strong` collapse to the same links is measured in the first week from the park reasons.

## 12. Review log: what was checked in the code

Held as the review stated: `cleared_epoch` 23:59:59 and `lifted()` (`parked.py:335,508`); the cool-off at `rig-autodispatch:1455`; `continue_task_branch` (`review-server:4720`); `copy_checkpoint`
(`gate/rounds.py:289`, used by `handover.py:1138`); hygiene and autofix commit as `rig` (`gate/hygiene.py:419`, `gate/validate.py:398`); `reset_task_branch` called at `review-server:6229`; `rotate_worker(record_only=True)`
records the rung `split`, and `ladder_split_why` is used at `rig-autodispatch:1551,1997,2086`; scout `task_fields` (`scout.py:481-486`) and `merge_files` (`:467-478`); the panel's assume edit (`panel/taskfile.py:65`) and
the Owner's note section (`:52`); the audit's `limit=30` (`room-outcome-audit:1303`); goal-watch skipping handed-over rooms (`:567-574`); `check.py:299-332` unmeasured exits and `:355-357` named-test-not-found; the
`roomburn` ledger per task per day; the `cooloff.py` order; the breaker (`rig-autodispatch:1124-1159`).

Did not hold, or held differently:

* `scout.py:798-817` does not exist as a writer: the file has 846 lines and the re-scout path that applies `merge_files` is at `:739-740`, with `overwrite=False` (a re-scout fills absent keys only).
* "Every rig writer (`commit_files` ...) records the hash" cannot be done inside `commit_files`: it is shared with the OWNER's panel edit (`panel/taskfile.py:78`), so the flag belongs to the caller.
* `reset_task_branch` is DEFINED at `review-server:5074`; the review's `:6229` is its call site.
* `goal-watch.py:491-523` prunes a record only after two 404s ten minutes apart and never one with an unmerged branch, so it prunes less than implied; it still removes records of rooms whose conversation was deleted,
  so the `roomburn` ledger stays the right source.
* `_strip_outcome_stanza` strips the Outcome section and everything after it (confirmed), so it cannot be reused unchanged.
* `panel.states.task_state` reads no parks (confirmed): the card for a park needs the new `owner_hold` row field.
* The first draft's case 4f10b259 as `committed` was wrong: it is `superseded`.
