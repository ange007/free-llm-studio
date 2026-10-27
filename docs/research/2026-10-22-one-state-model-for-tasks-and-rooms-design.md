# One state model for tasks and rooms (design v2, 2026-10-22)

Owner, 2026-10-22: «так а чому вона взагалі показувалась тоді? Як зробити щоб подібне не повторювалось і в нас показулось завжди лише актуальні та правильні дані та стани по задачам і кімнатам. Бо постійно подібні проблеми».

Status: design v2. It was revised after an independent review that said "build after changes". Not built yet.

The operator accepted all seven of v1's decisions except decision 4, which was amended (change 3 below).

The abandon cascade (A(e)) is being fixed separately as **step 0** by another change: automatic callers no longer park siblings, and never the holder. This design relies on step 0 and does not redesign it.

Line numbers are from `2874cb90`. The fa6666f4 trace is reconstructed from the code; the live records were not re-read for this design.

## Changes since review

1. **Places.**
   - A room holds a project place when its role is `current` **or** it is working.
   - Working covers the owner's second room (`places.py:15-16`) and a resumed room.
   - Helpers (reviewers, resolvers) count as lanes and never as places, as they do today (`places.py:436-437`, `merge/conflicts.py:185`).
2. **Re-opened tasks.**
   - Holder rule (a) counts a merged attempt only if its merge is newer than the file's last re-open (into the open folder, or the owner's edit).
   - The act phase closes a task file at most once per (cid, task), through a ledger. Without it, `close_task_on_verdict` (`taskwrite.py:357-381`) would re-close a re-opened file every 20 s.
   - Step 7b ships alone, dry-run first.
3. **Decision 4 amended. An older green, reviewed attempt may hold only when all of these are true:**
   - it was created after the owner's last edit of the brief;
   - its approved head lives on its branch, not only under an `attempt/` tag.

   When it is chosen over a newer attempt:
   - it is re-gated on the current base before it can read `mergeable`, because `run_still_valid` compares heads only (`gate/tests.py:454-464`) and the merge is a textual `--no-ff` (`merge/finish.py:677`);
   - it is never auto-merged.
4. **Superseded attempts.**
   - Only attempts older than the holder, or dead or red ones, are retired.
   - Never retired: a newer attempt with a pending gate or review, or a room the owner started (`superseded.py:257-260`; the ranking flip is at `taskrows.py:371-375`).
5. **Ending a room safely.**
   - The executor is `end_obsolete_room`. The name avoids clashing with `retire_reviewer` and `retire_conflict_resolver`.
   - Heirs share their predecessor's branch (`handover.py:871-872`, `dispatch.py:1036-1038, 1166-1176`).
   - Never delete a branch that any live goal record or canvas tag names.
   - Delete with `git update-ref -d refs/heads/<b> <expected-sha>`.
   - Skip while a rig step is in flight (`places.step_in_flight`) or an heir is pending.
   - Write an `ending` mark before the DELETE.
   - Drop queued review requests the way `mark_abandoned` does (`records.py:931-941`).
   - Reuse `git.drop_empty_branch`.
   - Record `retired: true` and `retired_detail` (`places.ended_reason`, `places.py:99-101`).
6. **Archive refs** are not written into the canonical `.git`, which MEGA syncs. Synced loose refs land as 0600 files or truncated, and packed-refs rewrites collide. Archived heads are pushed instead to a local bare archive repo on CT 109, covered by rig-backup.
7. **Open cards.**
   - When the holder changes, the act phase resolves the old holder's card as `superseded`, with a note.
   - Only the holder's card, or a card touched after the holder changed, blocks closing a room.
   - `told.json` is seeded silently on the first run.
8. **Orphans.**
   - Only rig-started rooms with a task tag can be orphans.
   - The absence must hold for 3 consecutive builds with TASKS readable and the tree on its base (`git ls-tree <base>`).
   - An input error never makes an orphan.
   - A panel-started room without a goal record uses the canvas tag fallback (`records.py:989-1003`).
9. **The producer.**
   - It is a separate small systemd unit with a watchdog, not a thread inside review-server. Review-server is one GIL process (`ThreadingHTTPServer`, `review-server:3009`), and NFS hangs.
   - `room_last_step` and `room_fail` are cached by `(cid, updated_at)`.
   - One `for-each-ref` per project per build.
   - Pokes come only from card, decision, outcome and merge events, with a minimum gap.
   - The act phase runs in its own worker, and only after a build whose inputs were all OK.
   - The dispatcher skips a pass when the canvas input is not OK or the snapshot is older than 2 build intervals.
   - Admission's fresh inputs are specified (B2).
   - The history ring is dropped; captures are kept.
10. **Invariants.**
    - `working_silent` is restricted to `running` (B1's `live` already maps idle silence to quiet or stuck; `waiting_for_confirmation` is excluded).
    - `stopped_dispatched` checks only "eligible in verdicts".
    - A violation must persist for at least 2 builds before it is told or captured.
    - `page_split` is dropped.
    - The lint also covers `fix_round_startable` (`admission.py:171-174`), `recommended_of_tasks` (`roomadmission.py:108-120`) and `fix_round_will_start` (`dispatcher/rooms.py:236-244`).
    - Step 12 also deletes those three, `superseded.run`'s revoke pass, and the two separate silence rules (`places.py:215`, 6 h; `room_dead`, 15 min).
11. **Migration.**
    - Step 4 shows a stale badge instead of falling back to the old path.
    - Step 5 shows close plans only from step 9 on.
    - Step 3 also writes the dispatcher verdicts and runs the act and close plans dry.
    - The step 2 corpus gets synthetic fixtures for a re-open, a stale brief, a shared-branch handover and an owner's second room.
    - 7b is its own install.

## Why

This week each of these was fixed on its own, and each was the same bug: a reader decided a task's or a room's state from its own inputs.

1. **fa6666f4 (pie-js-30-s3) on Now.** An empty branch, idle for 47 h, never closed after 7d6fae9d took the task over. It carried the task's merge-refused card.
2. **Now and the inbox judged one task from different rooms** (`b3c760c7`).
3. **A park was shown as the rig's** behind a dead room (`2d6008ea`).
4. **"rig зіллє сам" was shown with no time.**
5. **Stage tasks appeared on the tasks page only.**
6. **74 tasks were labelled "rig"** although the dispatcher never dispatches them (`f70a4cea`).
7. **A check-green park was lifted for the dispatcher but not for the panel's admission.**
8. **Nine leftover rooms** stayed after their tasks merged elsewhere.
9. **The breaker counted rooms, not tasks** (`839faf4e`).
10. **The "what to take now" box named fallback links.**

The class has three causes:

- There is no single answer to "which room is this task's".
- Every page computes its own state, from snapshots of different ages.
- Rooms have no role.

## A. Inventory: who decides what today

### (a) Which room speaks for a task: eight rules

| # | Place | Rule | Used by |
|---|---|---|---|
| 1 | `panel/states.task_room` :246 + `speaking_rooms_by_task` :213 | an active room (running, idle, waiting), else a newer failed room, else `row.room`. A **dead** idle room still wins: it is in `ACTIVE_STATUSES`. | inbox, Now |
| 2 | `panel/dash_tables.dash_tasks` :187-253 | `pick_recommended_attempt` via `_taskrows.tasks()`, else last-write-wins over a canvas list of **40** | `row.room`: task page, dispatcher `judge_task`, `room_still_holds` |
| 3 | `panel/rooms.task_cause_fields` :416-417 | the newest goal record by `created` | the task's `cause` |
| 4 | `panel/states.latest_rooms_by_task` :234 | the newest by `updated` | the inbox's "how the last attempt ended" |
| 5 | `panel/taskpage.default_room` :198, `task_page` :330 | the `?cid`, else its own default | task page |
| 6 | `superseded.candidates`, `stale_candidates` :202 | the newest by `created`, and `recommended` from `/api/tasks` | room-superseded-close |
| 7 | `dispatcher/rooms.room_still_holds` :217, `project_locks` :338, `places.superseded_by_merge` :307, `task_moved_on` | own readings of the panel rows plus records | dispatcher, admission |
| 8 | `panel/working.working_tasks` | any room of the task is active | action refusals |

The same question is also answered inside `admission.fix_round_startable` (:171-174), `roomadmission.recommended_of_tasks` (:108-120) and `dispatcher/rooms.fix_round_will_start` (:236-244).

### (b) Who judges the task: six judges

- **`inbox.inbox_answer` :257 runs four times per page set.** `/api/inbox`, `/api/projects` (`projects.py:115`) and `/api/now` (`now.py:424`) each call it. The task page calls it on a **one-row project** (`taskpage.py:340`), which loses stages and `open_ids`, and then calls `task_state` again at :344 on rule 2's room.
- **`now.room_rows` :293 re-joins rooms to answers** through `room_state` (`states.py:287`).
- **`review-panel/panel.js` has its own classifier.** `taskStatus` :274 and its family form a 12-state vocabulary that matches Ukrainian words in `merge_why`. It drives the `/dash` summaries (`dash.html:1144`).
- **`taskclose.room_verdict` is a room-level classification** (`dash_rooms.py:280`).
- **The dispatcher has its own rules for "whose move".** `dispatcher/eligibility.judge_task` :68 applies room on it, owner hold, park or unread lifted, look pending and file holds.
- **room-superseded-close takes "the owner's" from Now's room cards** (`room-superseded-close:223`).

### (c) Snapshot skew

`dash_tasks` is cached 120 s and lists 40 rooms. `canvas_rows` and `dispatching.py:94` are cached 30 s and list 40 rooms. `dash_rooms` is cached 30 s and lists 100. `panel_now` is cached 15 s. `cause_stores` is cached 5 s. The dispatcher reads `/api/dash/tasks` and `/api/dash/rooms` from those caches.

### (d) Reads that write

- **`GET /api/dash/tasks` moves task files to `done/`** (`close_task_on_verdict`, `dash_tables.py:235`) and PATCHes room tags (`record_outcome` :195).
- **`GET /api/inbox` writes card notes** (`inbox_say_closed`).
- **`parked.owner_hold_detail(write=True)` updates the edit-signature store.**

### (e) Room lifecycle

room-superseded-close runs hourly with four overlapping rule sets: superseded, done, stale (live) and unexplained. They overlap further with `places.stale`, `holds_nothing_why`, `ended_reason` and the dispatcher's `stale_room`. Two silence rules disagree: `places.py:215` holds a silent room's place for 6 h, while `room_dead` calls a room dead after 15 min.

- **A feedback loop.** The stale sweep spares every room Now shows as the owner's, so fa6666f4 was protected by the very bug that showed it.
- **A cascade, fixed by step 0.** The sweeps end rooms through `abandon`. `abandon`'s `park_siblings` (`records.py:951`) also stops a finished holder that is waiting for a merge decision.

### The fa6666f4 trace

1. 7d6fae9d finished with the gate `merge_refused_other`; its goal record is the newest.
2. fa6666f4 is `idle`, so `speaking_rooms_by_task` and `task_room` pick it.
3. `room_dead` is true at 47 h, so `_judge` reads the room as `stuck`.
4. `cause` comes from rule 3, which is 7d6fae9d's gate. The result is `needs` / `merge_refused` with `room = fa6666f4`, and the card's merge and park buttons target the empty branch.
5. `now.room_rows` keeps fa6666f4 (it is the `task_room`) and skips 7d6fae9d.
6. The stale sweep sees fa6666f4 as the owner's and never ends it.

## B. Design

### B1. The model: `rigcore/state/` (pure, stdlib, no I/O except `inputs.py`)

| Module | What | Built from |
|---|---|---|
| `inputs.py` | one gather per build, every source stamped `{at, ok, error, n}` | the existing readers, minus their writes |
| `roles.py` | `classify(inputs) -> {cid: Room}`, `holder(task, rooms)` and `holds_place(room)` | the eight rules of A(a) plus the three helpers named under it, merged into one |
| `model.py` | `build(inputs, prev, now) -> Snapshot` | `states.task_state` unchanged, plus the classification loop, cards, umbrellas and counts moved out of `inbox.py` |
| `invariants.py` | `check(snapshot, inputs)` and `cross(snapshot, raw)` | new |
| `view.py` | the projections pages ask for | grouping and filtering only |

Every function is pure. Readers of the snapshot are the pages, Telegram, the dispatcher and the sweeps. Actors that need fresher data call the same functions on fresh inputs (B2).

**Inputs.**

| Input | Reader | Note |
|---|---|---|
| canvas rooms | `/api/conversations/search`, `ROOM_LIST_LIMIT`, paginated | one list for everything; `room_fail`, `room_pending` and `room_last_step` cached by `(cid, updated_at)` and asked only for error, stuck, waiting and silent rooms |
| goal records | `records.iter_goals`; for a panel-started room without a record, the canvas tag fallback (`records.py:989-1003`) | |
| parks, holds, audit | `parked.read_parks`, `holds.read_holds`, `cause_stores` | parks get one reading: `owner_hold_detail(..., write=False)` |
| task files | the parse half of `dash_tasks` | mtime-keyed; `readable` per project |
| task on base | `git ls-tree <base> docs/TASKS/` per project | done, open or gone, keyed by base sha |
| refs | one `git for-each-ref refs/heads refs/tags/attempt` per project | branch heads, `ahead` (`rev-list --count`, keyed by (head, base) sha), `attempt/` tags |
| re-open and brief edit | `editsig.owner_edit_at`; when the file last entered the open folder (git log of the path, keyed by base sha) | for change 2 and change 3 |
| asks, decisions, card store | `inbox.asks_from_state`, `decisions.pending_all`, `records.card_load` (state and `touched_at`) | |
| policy, limits | `settings.projects()`, `states.room_limits` | |
| dispatcher verdicts | `last.json`'s complete `verdicts` map (written from step 3) | |

Spend, tokens and event counts are not state. They stay in `dash_rooms`, joined by cid.

**A room's `live`, from one silence rule.**

| Status | `live` |
|---|---|
| `running` | `working` |
| `waiting_for_confirmation` | `waiting` |
| `idle` or `paused` | `quiet` below the lane's stuck limit; `stuck` above it (one limit: `room_dead`'s) |
| `stuck` or `error` | `stopped` |
| `finished`, `deleted` | `ended` |
| status unreadable | `unknown`, never `working` |

`places.HOLD_SILENT_MIN` (6 h) stops being a second rule. Its job, keeping a place while a room is quiet, is done by `holds_place` below together with the holder rule.

Ruled 2026-10-27 (`docs/TASKS/done/rig-state-2026-10-27-a-stale-current-room-would-hold-its-place-forever.md`): `HOLD_SILENT_MIN` is not deleted, it
became THE one rule. `places.released` (a silent room that `places.stale` lets go) / `places.holds_place` are read by the dispatcher
(`room_still_holds`), the model (`roles.holds_a_place`: a released holder stays the task's holder and holds no place) and the pages' room rows; the
task reads `queued` / `released` (the next room continues its branch). Without it step 8 would have kept 15 tasks' places for rooms paused 30-100 h.

**Room kinds and roles.** A room's `kind` is `attempt`, `reviewer`, `resolver` or `service`, read from its tags. Roles are decided in this order, first match wins:

1. `done`: the attempt is merged and that merge is newer than the task's last re-open; or the task's file is in `done/` on the base.
2. `orphan`: all of these hold.
   - The room is rig-started and carries a task tag.
   - Its task is gone: the file is neither open nor in `done/` per `git ls-tree <base>`.
   - That absence held for 3 consecutive builds with TASKS readable and the tree on its base.

   A helper whose subject is over (`superseded._reviewer_over`, moved here) is also an orphan. An input error never makes an orphan.
3. `current`: the holder.
4. `reviewer` / `resolver`: a helper whose subject is the holder.
5. `superseded`: every other attempt.

**Holder, first match wins:**

- **a.** A merged attempt whose merge is newer than the file's last re-open, while the file is not yet in `done/`. The task reads `merged`.
- **b.** An attempt carrying the owner's in-flight decision (`deciding`).
- **c.** An attempt whose `live` is `working` or `waiting`, or `quiet` while not dead. The newest by `created` wins.
- **d.** `pick_recommended_attempt` over the eligible attempts. An attempt is eligible when all of these hold:
  - it is not `done` or `orphan`;
  - it is not `task_moved_on` and has no `superseded_by`;
  - it was created after the owner's last edit of the brief;
  - its approved head is on its branch, not only under an `attempt/` tag.

  If (d) picks an attempt older than the newest eligible one, the holder is marked `outranked_newer: true`, with the consequence below.
- **e.** None.

**The task answer.**

- `cause` comes from the **holder's** goal record. `owner_hold` stays task-level.
- `states.task_state(task, holder_room, open_ids, automerge)` and `_as_stopped` are used unchanged.
- An `outranked_newer` holder that would read `mergeable` instead reads `waiting` / `regate_on_base` until a check of its head merged onto the current base is recorded green. The bridge's existing check and merge-check paths do this, asked by the act phase.
  - After that it reads `mergeable` with next actor **owner**, whatever the project's auto-merge setting.
- The card, the stages (`_umbrellas`) and the counts are computed once.
- A card exists exactly when `next_actor == owner`. Its `room` is the holder, or `""` for a task-level card.

**Places and lanes.**

- `holds_place(room)` is true when `role == current` or `live in (working, waiting)`.
- Helpers hold no place and count toward lanes (`rooms.count_reviewers`), as today.
- `places.admit` and the dispatcher's `project_locks` ask this one function.

**Snapshot** (`/var/lib/rig-state/state.json`, atomic rename, not on MEGA):

```
{version, at, built_ms, rules: <sha of rigcore/state>, inputs_ok: bool, inputs: {name: {at, ok, error, n}},
 tasks: {"<project>/<task>": {project, task, state, next_actor, reason: {code, vars}, holder, outranked_newer, card: {id, kind, group, room, actions} | null,
         stop, parent, stages, since, dispatch: {verdict, code, category} | null, automerge_at, rooms: [cid...]}},
 rooms: {cid: {project, task, kind, role, of, origin: rig|panel|owner, status, live, silent_min, holds_place,
         branch, branch_shared_with: [cid...], ahead, card: {open, touched_at} | null, close: {rule, due_at, blocked: [..]} | null}},
 counts, info, closed, changes: [{key, from, to, at}], violations: [{code, key, first_build, builds}]}
```

- **`since` and `changes`** come from the previous snapshot. A holder change appears in `changes`.
- **The card id** is `<kind>:<project>/<task>@<holder8>`.
- **Scrubbing.** Free text is scrubbed on the way in, and the snapshot holds no key or token.

### B2. Where it runs and how it is published

**A separate unit on CT 109: `rig-state.service`.**

- Long-running, `Type=notify`, `WatchdogSec=90`, with a restart on failure.
- It runs `rigcore.state.producer`, writes `/var/lib/rig-state/state.json`, and pings the watchdog after each build.
- Every git and NFS call has a timeout. A hung build misses its ping and is restarted; it never blocks the panel.
- Review-server only serves the file: `GET /api/state` and `?min_version=N`, which waits up to 5 s.

**Builds run:**

- every 20 s;
- on a **poke**: `POST /api/state/poke` or a poke file, sent only by card, decision, outcome and merge writers (the panel's decide endpoints and the bridge), with at least 5 s between builds.

**Failures.**

- A failed input keeps its last good value with its age, and `inputs_ok` becomes false.
- A canvas list older than 2 min turns every `live` into `unknown`.
- Pages show one "дані N хв тому" badge when the snapshot is older than 60 s.

**The act phase** runs in its own worker, only after a build with `inputs_ok`, and its writes are idempotent.

- `close_task_on_verdict` runs at most once per (cid, task), recorded in `/var/lib/rig-state/acted.json`. It runs only when the merge is newer than the file's last re-open.
- `record_outcome` and the inbox's closed-question note.
- When the holder changes, the old holder's card is resolved as `superseded` (`cards.card_resolved`, with a note naming the new holder).
- The re-gate request for an `outranked_newer` holder.
- From step 9, the due room endings (C).

**Admission's fresh inputs.** Today admission asks the canvas live at each start or resume. It now calls `roles.classify` with:

- a **fresh** canvas list;
- the **fresh** goal records of the task being admitted and of the rooms in its project;
- everything else (task files, refs, parks, cards) from the snapshot.

**The dispatcher** skips its pass, saying why in `last.json`, when the snapshot's canvas input is not OK or the snapshot is older than 2 build intervals.

**Captures** go to `state/captures/`, kept for 14 days. They are written by the checker (D) and on demand. There is no history ring.

### B3. Who renders what (nothing below computes a state)

| Reader | Reads | Deleted there |
|---|---|---|
| `/api/inbox`, `/api/projects` | `view.inbox`, `view.projects` | the `inbox_answer` calls, `inbox_say_closed` |
| `/api/now` | the task and room parts from `view.now_rooms`; quotas, fallbacks, health, plan and why stay in `now.py` | `room_rows`' join, `attach_reviews`' re-judging, `room_state`'s task branch, `task_answers` |
| task page | `snap.tasks[k]` + its rooms, plus goals and card for the detail sections | the one-row `inbox_answer`, the second `task_state`, `default_room` |
| `/dash`, `/api/dash/tasks`, `/api/dash/rooms` | state, next actor, reason, holder, role and close from the snapshot | `panel.js` `taskStatus`, `reasonBucket`, `statusActions`, `cardActionsFor`, `NEEDS_OWNER_ACTIONS`; `taskclose.room_verdict`; `pick_task_room` and `taken` |
| dispatcher | candidates are `next_actor == rig and state == queued and reason in WAITS_FOR_A_ROOM`; a room is on the task when it `holds_place` | `judge_task`'s whose-move block, `rooms.stale_room`, `fix_round_will_start`, `project_locks`' dead-room rules |
| admission, fix rounds | `roles.classify` on fresh inputs (B2), and the holder | `superseded_by_merge`, `task_moved_on`, `holds_nothing_why` as separate readers; `fix_round_startable`'s and `recommended_of_tasks`' own choice of room |
| room-superseded-close | `snap.rooms` with `close.due_at <= now`, re-checked live | the three candidate rule sets, the `/api/now` owner read, `superseded.run`'s revoke pass |
| Telegram (bridge) | a decision card only for the holder; summary counts from `snap.counts` | its own recounts |

The dispatcher keeps scheduling only: lanes, budget, cool-off, overlap, `check_on_base`, rank, split and scout. It writes a complete `verdicts: {"p/t": [category, code]}`.

## C. Room lifecycle (folds in `rig-bridge-2026-10-22-a-room-whose-task-moved-on-closes-itself`, branch `ship/planner`)

The model gives every non-`current` room a `close` plan. It is shown only from step 9 on.

**When a room becomes due:**

| Role | Due |
|---|---|
| `done` | silent ≥ 1 h (`TASK_DONE_CLOSE_HOURS`) |
| `orphan` | silent ≥ 6 h (`room_close_grace_h`, policy `panel:` block) |
| `superseded`, an older attempt or one dead or red (`live` stopped or stuck, or a red gate) | silent ≥ 6 h |
| `superseded`, a newer attempt (a pending gate or review, or rig-started and not dead) | **never** due; it shows as "kept: newer attempt" |
| `superseded`, a room the owner started (`origin == owner`, `superseded.py:257-260`) | **never** due |

**Never closed:** each item below goes into `close.blocked`.

- the room `holds_place`, re-read live with `treekeep.keep_why`;
- its project is paused or held (`rooms.project_stop`);
- **the holder's card**, or a card touched after the last holder change, is open on it;
- a person's stop (`places.stopped_by_hand`);
- a rig step in flight (`places.step_in_flight`);
- a pending heir (`treekeep.pending_heir`);
- uncommitted work in its tree.

**`end_obsolete_room(cid)`**, the executor, in order:

1. Write `ending: {at, rule}` into the goal record.
2. If the branch has commits that no other ref holds, push its head to the archive repo `/var/lib/rig-archive/<project>.git` on CT 109, as `refs/rooms/<cid>`. That repo is local, not MEGA-synced, and in `rig-backup.d`. Verify the ref is there.
3. Drop the room's queued review requests, the way `records.mark_abandoned` does at :931-941.
4. Remove the room with step 0's automatic path: no sibling parking, never the holder. That means DELETE the conversation, revoke the key and sweep the profiles.
5. Delete the branch only when all of these hold:
   - no live goal record and no canvas tag names it (heirs share it);
   - it is archived or fully merged, and no worktree holds it.

   Use `git.drop_empty_branch` for an empty branch, else `git update-ref -d refs/heads/<b> <expected-sha>`.
6. Write `retired: true` and `retired_detail: {rule, archive, branch_deleted}` into the record. `places.ended_reason` reads `retired` already.
7. Add one card note.

**Other changes:**

- room-superseded-close becomes one pass over the due rooms, with `STATE_CLOSE_DRY_RUN=1` for a day.
- `handle_unexplained` stays as it is.
- Now's "ще N" line becomes a fold by role with "closes at" or "kept: why", from step 9 on.

## D. Invariant checker

**In every build** (goes to `snap.violations`):

| Code | Impossible state |
|---|---|
| `holder_unique` | a task with two `current` rooms, or a room current for two tasks |
| `two_working` | a non-holder attempt is `working` and was not started by the owner |
| `card_off_holder` | an owner card whose `room` is not the holder, or an open card on a non-holder that was touched after the holder changed |
| `working_silent` | a `running` room silent past the lane's stuck limit |
| `counts` | the badge differs from the owner cards, or `open` by state does not sum to the open tasks |
| `stage_orphan` | an open stage whose umbrella is neither open nor closed, or an open umbrella with no open stage |
| `automerge_untimed` | `mergeable`, next actor rig, and no `automerge_at` and no blocked reason |
| `input_stale` | any input older than 5 min |

**Hourly and post-deploy** (`rig-state-check`, a timer plus a rig-ship post-install call) re-reads the raw sources:

| Code | Check |
|---|---|
| `card_no_work` | an owner merge card's branch has `ahead == 0` (fresh `rev-list`) |
| `rig_no_path` | `next_actor == rig` with no dispatcher eligibility, held-category verdict, startable round, running reviewer, pending look or schedule |
| `park_split` | the dispatcher's park reading (`task_owner_hold`) and the model's `owner_hold` disagree |
| `stopped_dispatched` | a `stopped` task is eligible in `verdicts` |
| `leftover` | a room 24 h past `close.due_at` |
| `merged_open` | the holder is merged (newer than the last re-open) and the file is not in `done/` after 2 h |

**Telling the owner.**

- A violation counts only when it persists for at least 2 consecutive builds, or 2 checker runs for the hourly codes. That filters out handover and stage transients.
- Keys are (code, subject). `told.json` is seeded silently on the first run.
- A new key gets one batched rig-notify message per run. Owner-facing codes ring (`card_off_holder`, `card_no_work`, `rig_no_path` > 1 h, `leftover`); the rest are badge-only plus a daily line.
- A resolved key is dropped. One that returns after 24 h counts as new.
- A new told violation writes a capture.

**The harness.**

- `tests/fixtures/state/*.json` holds `{inputs, expected_violations, note}`. `test_state_corpus.py` asserts `check(build(inputs)) == expected`. It is tier 1 and needs no network.
- Synthetic fixtures from step 2:
  - fa6666f4;
  - a task re-opened after its merge;
  - a stale brief that blocks an older green attempt;
  - a shared-branch handover;
  - an owner's second room;
  - an older green attempt outranking a newer red one, which reads `regate_on_base`.
- Live captures are added after each batch install.
- **Lint.** Outside `rigcore/state`, nothing may define or import a choice of the task's room or state: `states.task_state`, `task_room`, `fix_round_startable`'s room pick, `recommended_of_tasks`, `fix_round_will_start`. Nor may a page's JS hold a classifier (`needsOwner`).

## E. Migration (one commit each; step 0 lands first, separately)

| Step | Change | What changes live |
|---|---|---|
| 1 | `inputs.py` and `rig-state-check --capture`; the first fixture | nothing |
| 2 | `roles.py`, `model.py`, `invariants.py`, pure, with tier-1 tests and the corpus including the synthetic fixtures | nothing |
| 3 | the `rig-state.service` unit, `/api/state`, poke. The dispatcher writes `verdicts`. A shadow journal line for each task whose answer differs from today's pages. The act and close plans are computed **dry** and logged. | a new unit, file and endpoint; pages unchanged. Run 24 h and classify every diff before step 4 |
| 4 | inbox and projects render from the snapshot; a stale snapshot shows the badge, with no fallback | they change only for the diffs accepted in step 3 |
| 5 | Now's room cards from roles; non-current rooms in a plain fold (no close plans yet) | leftover rooms leave the card list |
| 6 | task page from the snapshot | it names the same room as the inbox |
| 7a | `/dash` rows from the snapshot; `taskStatus` and its family deleted | `/dash` uses the 10-state vocabulary |
| 7b | **its own install.** The act phase: the file moves through the ledger, tag writes, notes, holder-change card resolution and re-gate requests. One day with `STATE_ACT_DRY_RUN=1`, then live | the reads stop writing; task files move within 20 s, once |
| 8 | the dispatcher reads `/api/state`; admission uses `roles.classify` on fresh inputs; `holds_place` decides places | dispatch differs only where step 3 showed a split |
| 9 | `end_obsolete_room` and the archive repo; the one-pass sweep, dry for a day, then live; close plans shown on Now | obsolete rooms go after their grace; archived heads appear in `/var/lib/rig-archive` |
| 10 | `rig-state-check` timer, the rig-ship hook, telling once, the badge | at most one message per persisting new contradiction |
| 11 | the bridge sends decision cards only for the holder; summaries from the snapshot | no card on a non-holder |
| 12 | delete the replaced code (list below), plus the lint test | lines go |

**Step 12 deletes:**

- `speaking_rooms_by_task`, `task_room`, `latest_rooms_by_task`;
- `room_state`'s task branch and `task_answers`;
- `pick_task_room` and `room_verdict`;
- `superseded_by_merge` and the separate `holds_nothing_why` readers;
- `stale_room`;
- the room choices inside `fix_round_startable`, `recommended_of_tasks` and `fix_round_will_start`;
- `superseded.run` / `candidates` / `done_candidates` / `stale_candidates`, with `run`'s revoke pass;
- ~~the `HOLD_SILENT_MIN` rule~~ - kept: it is `places.released`, the one hold rule (ruling of 2026-10-27, above).

**Installs** come in five batches: 1-3, 4-7a, 7b, 8-9 and 10-12. Each batch gets one full suite, and the other steps run `--affected`.

**Universal.** No project, provider or model name appears. Thresholds are data.

**Light.** About 1,000 new lines. The new unit is about 150 of them. The deletions in steps 4-12 are larger.

## F. Owner decisions (settled 2026-10-22)

1. **Where it runs: a separate unit on CT 109.** Review-server only serves the file. v1's thread is replaced, per the review.
2. **Close grace:** 6 h for superseded and orphan rooms, 1 h for rooms whose task is done.
3. **Archive then delete branches; never prune.** The archive lives in a local bare repo on CT 109 under rig-backup, not in the canonical `.git` and not on the mirrors.
4. **Amended.** An older green, reviewed attempt holds only when all of these are true:
   - it was created after the owner's last brief edit;
   - its approved head is on its branch, not only under an `attempt/` tag;
   - it has been re-gated on the current base before it reads `mergeable`.

   It is never auto-merged.
5. **A non-holder's open card:** it is resolved as `superseded` when the holder changes. Only the holder's card, or a card touched after the change, blocks closing.
6. **Telegram rings once** for owner-facing contradictions that persist for 2 builds; the rest are badge plus daily line.
7. **A `blocked_on:` that does not name the owner, and `project.level=off`,** go to `stopped`.

## Risks

- **The build is heavier than any single page.** It is bounded by caches keyed on `(cid, updated_at)` and on sha, and one `for-each-ref` per project. The watchdog stops a hung build from blocking anything.
- **One room list.** Rooms past 100 are invisible to all readers equally; paginate if the canvas grows.
- **A wrong rule is now wrong everywhere.** The step 3 shadow, the corpus and the hourly cross-check exist for that.
- **The re-gate adds latency** for an outranked older attempt. That is acceptable: today it would merge untested on a moved base.
