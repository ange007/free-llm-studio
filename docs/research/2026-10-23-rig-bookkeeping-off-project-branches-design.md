# The rig's bookkeeping leaves the project branches (design v2, 2026-10-23)

v1 was `5cca61f63`. v2 answers the independent review ("go with changes"): ten findings and a list of missed readers and
writers. Section R maps each finding to the place that answers it. The owner's decisions after the review are recorded
in G.

## Коротко для власника

- **Де живуть завдання.** У кожному проєкті `docs/TASKS/**` (черга, proposed, done, rejected, докази, плани кімнат,
  нотатки до карти) живе в git-посиланні `refs/rig/tasks` того ж репозиторію. Це не гілка, тож GitHub і `push --all`
  його не бачать. Рушій пише туди комітом без робочої копії. На диску лишається копія `docs/TASKS/`, яку git ігнорує,
  а MEGA синхронізує.
- **Захист від втрати правок.** Кожен запис несе очікуваний вміст кожного файлу, тож застаріла копія не перезапише
  новішу. Нотатки кімнати зливаються тристоронньо (`git merge-file`). Коли злиття не сходиться, лишається версія
  сховища, а текст кімнати зберігається як доказ.
- **Файли самої кімнати.** Свій файл завдання і план кімната тримає на СВОЇЙ гілці (`git add -f`, тільки ці шляхи), як
  і сьогодні. Злиття прибирає їх з бази.
- **Правки копії ззовні.** Спершу копія тільки для читання: правку ззовні відновлюємо, відкладаємо і один раз
  повідомляємо. Імпорт буде окремим кроком пізніше.
- **Переписування історії.** У всіх проєктах, разом з одним читачем таблиці «старий sha → новий sha» (`rigcore.common.shamap`),
  яким користуються mergetruth, throughput і всі інші читачі sha. Є також процедура для клону на ПК.
- **Що робимо першим.** Кроки 1-4: сховище, дзеркало, перенесення історії з тіньовим порівнянням, читачі. Вони не
  змінюють поведінку.
- **Рішення D1-D6** у розділі G.

---

## A. What the problem is, measured

Measured on the canonical trees of VM 105 (`/opt/data/cloud/mega/Domains`), 2026-10-23. A commit is counted by the
paths it touches (`git diff-tree`), not by its subject.

| Project (base) | Non-merge commits since 10-01 | Touching only `docs/TASKS/`, `PROJECT-MAP.md` or a room plan |
|---|---|---|
| components/vue-edit-form-inputs (main) | 58 | 53 |
| components/vue-block-builder (master) | 66 | 48 |
| components/pie-js (future) | 449 | 169 |
| kontrl (master) | 68 | 24 |
| vicus (master) | 54 | 25 |
| libs/@foundation (main) | 175 | 16 |
| libs/php-foundation (master) | 54 | 31 |
| **total** | **924** | **366 (40%)** |

vue-edit-form-inputs since 2026-10-22: 37 commits, 32 of them bookkeeping. Over its whole life: 109 commits, 18 touch code,
16 trailers, 29 subjects longer than 72 characters. vue-block-builder: 150 commits, 64 code, 52 trailers, 59 long subjects.
Room merges are `--no-ff` (`merge/finish.py:716`), so room WIP commits (`робота агента: ...`, `git.git_commit_task`) reach
the history as second parents. pie-js has 65 merges.

**Done since v1 (removed from this plan).**
- `PROJECT-MAP.md` is untracked (in `.gitignore`, removed with `git rm --cached`) in vue-edit-form-inputs, vue-block-builder,
  pie-js and php-foundation. It already was in kontrl, vicus and @foundation. So D6 is disk only, and the map is not in
  the store.
- Merge subjects are capped at 72 characters (`merge.policy.readable_subject`, shipped `4af334c4`).

---

## B. Options (question 1) and the choice

| | (a) side ref, read with `git show` | (b) store outside git | (c) tracked on main, moves squashed into the next code commit | **(d) (a) + a git-ignored on-disk copy** |
|---|---|---|---|---|
| Rooms read the task and the evidence | needs files on disk anyway | if mounted | yes | yes: a copy in the canonical tree, seeded into each room tree |
| Owner edits in the panel | yes | yes | edits sit uncommitted; `commit_files` and the merge gate refuse a dirty tree | yes, through the store |
| History of a task | git | lost, or a second repository | split | git, same repository |
| ~35 filesystem readers | all rewritten | all re-pathed | unchanged | unchanged |
| ~12 git readers | revision changed | rewritten | unchanged | revision changed, through one function |
| MEGA | the PC loses the tasks | nothing in the tree | as today | as today (the copy syncs, `.git` does not) |
| GitHub | not pushed unless explicit | never | tasks in the public tree | not pushed unless explicit |
| An unrelated task move still needs a code commit | no | no | yes | no |

- **(b) is rejected.** It loses the history that `taskfile.open_at_close` and `state.inputs._reopened` need. Putting the
  store in free-llm brings back the 183 task-filing commits the owner squashed on 2026-10-20.
- **(c) is rejected.** It keeps a dirty tree, which blocks merges, and keeps tasks in the published tree.
- **(a) alone is rejected.** It rewrites ~35 readers and rooms still need files.
- **Choice: (d).**

---

## C. The design

### C1. The store: `refs/rig/tasks` per project repository

- **The ref.** A ref under the rig's namespace `refs/rig/` (as `refs/rig/best/<cid>` is today, `gate/rounds.py:282`). It
  is not a branch, so `clone`, `push --all` and `branch` do not see it. It holds:
  - `docs/TASKS/**`: the queue, `proposed/`, `done/`, `rejected/`, `evidence/` (the readiness messages already name it,
    `i18n/en.json:477`), `plans/` (room plans, moved from `docs/plans/PLAN-<task>.md`), `notes/map.md` (the map's
    hand-written notes, C7) and `outside/` (set-aside outside edits, C3).
  - `rig/shamap/<date>-<project>.txt`: the old-to-new commit maps of history rewrites (C8). Never put on disk.

  Every path string a reader holds (`docs/TASKS/<id>.md`) stays valid on disk and as `refs/rig/tasks:docs/TASKS/<id>.md`.
  Subfolders are never task files: `_fs.names(tasks_dir, ".md")` lists the top level only.
- **Derived files are not stored.** `docs/TASKS/index.json` is tracked today in 5 projects. It is written by
  `libs/@foundation/tools/tasks-index.cjs:85` and `host-scripts/task-forge:382`, and read by the project-side tools
  `tasks-check.cjs` and `task-proof.cjs`. It is listed as derived (`taskfile.DERIVED`): it stays on disk, those tools
  read and write it as now, and the drift check ignores it.
- **One writer: `rigcore.common.taskstore`** (new, stdlib, about 300 lines). It uses plumbing only, as `rig-overseer`
  does today (`host-scripts/overseer_drafts.py:264-307`): a private `GIT_INDEX_FILE`, `read-tree <tip>`, `hash-object -w`,
  `update-index`, `write-tree`, `commit-tree -p <tip>`, and one compare-and-swap `update-ref refs/rig/tasks <new> <tip>`.
  HEAD, the index and the working tree are never touched. There is no scratch worktree: today one costs 8-22 s per
  task move (`panel/roomsweeps.py:144`).
- **Every write names the blob it expects for every path it touches** (finding 4):

  ```
  commit(root, changes: {rel: (expected_blob | NEW | ANY, text | None)}, message, author, rig=False) -> (sha, why)
  update(root, fn(read) -> changes, message, author, rig=False)          # re-reads and recomputes on a lost swap, 3 tries
  ```

  - A path whose tip blob is not the expected one is refused with "`<rel>` changed meanwhile". The CAS on the tip
    is not relied on for content.
  - `NEW` means the path must not exist. `ANY` is allowed only for the rig's own appends that cannot lose text: the
    harvest's evidence files and set-aside copies.
  - Writers read the store, never the disk copy (`taskstore.read(root, rel) -> (blob, text)`). The panel edit form gets
    the blob in `read_form` and sends it back with `apply`, so an edit made on a stale form is refused, not applied.
  - `rig=True` calls `editsig.note_rig_write` for the resulting brief hash, as `split.commit_files` does today
    (`split.py:772-783`).
- **The lock.** `refs/rig/tasks.lock` is held for milliseconds. One older than 120 s is a dead writer's and is removed
  (finding 9). The checkout is shared over NFS by three hosts, so a process list cannot prove it dead. Its age can.
- **Two forms, as in `common.taskdone`.**
  - The Python form is for processes that see the tree: review-server and the dispatcher on CT 109 over NFS, and the
    app-host timers.
  - The script form (`commit_script` / `parse_said`) is for the bridge, which reaches projects only through the canvas
    shell. Contents go in files, not arguments: each file is appended in chunks of 64 KB or less
    (`printf %s <b64> | base64 -d >> .git/rig-tasks-in/<n>`), then `hash-object -w <file>`. A single argument is
    capped at 128 KB (finding 9).
- **The one owner of "where a task lives"** stays `rigcore.common.taskfile` (audit F7). It gains `TASKS_REF`,
  `STORE_PATHS = ("docs/TASKS/",)`, `DERIVED`, `in_store(rel)`, and two functions:
  - `place_rev(root)`: the revision a reader asks "where is the task NOW". It is the base until the project is cut over,
    then `TASKS_REF`. A project is cut over when it is in the settings list `tasks.store_projects`, which is data, not
    a rule.
  - `history_rev(root)`: the revision a reader asks "when did the file move". It is `TASKS_REF` from the moment the
    replay exists (step 3), for every project, whether or not it is cut over. History therefore never depends on a
    rollback (finding 7).
- **Missing ref, missing base.** Each git reader treats a missing ref as UNKNOWN, never OPEN or DONE (finding 5). See C6.

### C2. The disk copy

- **Ignored by git.** The cut-over commit adds `/docs/TASKS/` to the project's `.gitignore`. It uses `.gitignore`, not
  `.git/info/exclude`, so that the owner's PC copy (files via MEGA, its own `.git`) and any clone ignore it too.
- **Written only by `taskstore`.** After each commit it writes the changed paths (`filestore.atomic_write`, removals
  deleted). It stamps `.git/rig-tasks-view.json` with the tip and the blob it laid down per path.
- **`taskstore.sync(root)`** runs on each `rig-state` build. It is one `rev-parse` when the stamp matches the tip. It
  writes paths that are missing or behind. A file whose bytes hash to the tip's blob is in sync, whatever the stamp says
  (finding 4).
- **Pages read the disk copy, gates read the ref.** Pages, listings, the dispatcher's file reads and `taskready` read
  the copy. The start and resume gates, the merge gate and the state model's "task on base" read the ref.

### C3. A change to the disk copy that the store did not make (finding 3, decision D2)

**Phase 1, shipped with the cut-over: read-only.** A copy file that is not the tip's blob and not the stamped blob was
changed from outside. That covers a PC edit through MEGA, an operator's `cp`, MEGA re-sending an older copy, or an
emptied file after an unclean stop.
- The file is restored from the tip.
- Its text is set aside as `docs/TASKS/outside/<utc>/<rel>`, an `ANY` write that loses nothing.
- One notice is sent naming the file and where the text went. This is a real loss of the owner's typing, so it
  qualifies under "Telegram only what needs me".
- A deleted file is restored. Deleting a file is not how a task is closed.

Nothing is imported. The store keeps one write channel.

**Watching the copy.** `shared-checkout-write-watch` reads `git status --porcelain`, and would not see ignored files
(`shared-checkout-write-watch:18-22`). It adds `git status --porcelain --ignored=matching -- docs/TASKS` for the rooms it
already checks, so a room that writes the canonical copy is still named. The deny hooks close that copy to rooms anyway
(C4).

**Phase 2, later and separate (step 13):** a guarded import. An outside edit is imported only when the stamp's blob for
that path still equals the tip's blob, which means it was edited from the current version. The import goes through
`taskstore.commit` with that blob as the expected one. A file aimed at the queue folder passes `taskready`, the queue's
one door; if refused, it goes into `proposed/`. Anything else stays set aside. Until phase 2, operators file a batch with
`rig-taskstore put` (C5).

### C4. Room trees (finding 2)

**What a room has today and keeps.** A room's own task file and its plan are committed on the room's branch on every
`git_commit_task`. They are visible to heirs, fix rounds, reviewers and `git.restore_tree_script` (`git.py:1393`, which
re-adds a lost tree from the branch).

**Rule 1: the room's own files stay on its branch.**
- The room's own task file, `docs/TASKS/<task>.md` (wherever it sits: queue, proposed or a stage file of the same task),
  and its plan, `docs/TASKS/plans/PLAN-<task>*.md`, are force-added on the room's branch.
- `git_commit_task` runs `git add -f -- <those two paths>` after its `git add -A`. These paths only: other store paths in
  the tree stay ignored.
- An heir, a fix round, a reviewer and a restored tree therefore get them from the branch, exactly as now.

**Rule 2: one function builds a task tree, and it seeds the tree.**
- `rigcore.git.ensure_task_tree` and its shell, `restore_tree_script`, become the one owner of "a room's tree exists".
- The canvas-cut path (`panel/dispatching.py:282-291`, after `worktree_fix_pointer`) calls the same seed step.
- Seeding writes every store path the tree does not track: other tasks, the evidence the task cites, `plans/` of the
  stages before it. It also copies the canonical `PROJECT-MAP.md` (untracked now, so no room tree has it today, although
  the brief says to read it, `panel/brief.py:41-42`).
- **The seed commit.** When the branch does not yet track the room's own task file, the seed writes it from the store
  and commits it on the branch with `git add -f` as `task: <id> seeded (<tip12>)`, authored `rig` (the rig commits, never
  the room). That commit's blob is the base of the merge-back (C5).
- **Trees that are not room trees** get no seed, and the ratchet test lists them by name, each with its reason:
  - `gate/base.py:55`, the scratch tree of a fail-to-pass check: it overlays the files it tests.
  - `app-host-scripts/sk-worktree:699` and `slotenv.py:866`: test slots that run suites, which never read `docs/TASKS`.
  - The merge's integration tree.
  - The `slot-test` snapshot.

**Rule 3: rooms never write the canonical copy or move task files.** The deny hooks stop leaving the canonical
`docs/TASKS/` writable for rooms:
- `deny-canonical-tree-writes.py:226`
- `deny-main-tree-writes.py:96`
- `deny-shared-checkout-writes.py:264`
- `hooks-dispatch.py:81`

`ws-grounding/SKILL.md:83` (both copies, `openhands/` and `openhands-canvas/`) tells a room to move its file to `done/`.
It is rewritten: the rig closes a task, and the room reports through its outcome tool. A room files a new task with
`task_propose` (the `task-writing` skill).

### C5. Merging a room, and closing a task (finding 1)

**In the integration tree**, after `merge --no-ff` (`finish.py:716`): `git rm -r -q --cached --ignore-unmatch docs/TASKS`,
plus any tracked `docs/plans/PLAN-<task>*.md` of a branch cut before the cut-over, then amend the merge.
- A conflict whose paths are all store paths (or the existing generated paths) resolves this way silently.
- A mixed conflict still goes to a resolver room (`finish.py:722-745`).
- The room's versions of those files are read off the branch head first, for the merge-back.

**The base advances** as today: ff-only, or update-ref.

**One store commit then closes the task** (`taskstore.close`, which replaces `finish._task_close_move_commands`
`finish.py:226-284`, the git half of `taskclose.move_task_file_committed` `taskclose.py:158-330`, and the copy in
`merge.conflicts`). For the room's task file and its plan:
1. **Three versions.** *base* is the blob of the room's seed commit, or for a branch cut before the cut-over the path's
   blob at `merge-base(branch, base)`. One function, `taskstore.seed_blob`. *ours* is the store tip. *theirs* is the
   branch head.
2. **Merge.** `git merge-file -p --diff3 <theirs> <base> <ours>`, run in a temporary directory.
   - A clean merge is the new text.
   - On a conflict the store's text is kept and the room's whole text is added as evidence,
     `docs/TASKS/evidence/<task>/room-<cid8>-task.md` (or `-plan.md`). The Outcome section says "the room's notes are in
     evidence: they conflicted with an edit made while it worked".
3. **The rest of the close.** The file moves to `done/` with `## Outcome` (it keeps its `rooms: <cid8>` line, which
   `mergetruth`'s `closed()` reads, `mergetruth.py:105-111`). Its open stages move too, and so do the parents it
   completes.
4. **One expected-blob commit.** The commit is `file: <id> merged (<sha12>), task moved to done/`. It is written as
   `rig=True`, so `editsig.note_rig_write` registers the brief hash the merge produced. Harvested notes are never read as
   an owner's edit (`editsig.py:1-10`).

**A room that ends without a merge** (its outcome recorded, or its tree swept) needs no harvest. Its files are on its
branch (C4 rule 1), and that is where an heir reads them.

**Merge and close are two ref updates.** If the close fails, the state model's holder rule (a) reads the task as
`merged`. The act phase runs `close_task_on_verdict` once per (cid, task), and `merges.jsonl` has the line. A shadow
counter reports a task that has been merged and not closed for more than 10 minutes.

### C6. Readers that ask git, and what they answer when the store is missing (finding 5)

Each reader below gets the revision from `taskfile.place_rev` or `history_rev`. Each prints UNKNOWN when that revision
does not resolve: `rev-parse --verify --quiet refs/rig/tasks` replaces `taskdone.py:48`'s `refs/heads/$BASE` test for the
task part.

- **One runtime rule in `taskdone`.** The base lost the file (`gone`) while the store has it open: UNKNOWN, plus one notice
  naming the project. This is the transition's failure mode, where a reader still asks the base after the cut-over.
  UNKNOWN stops nothing and closes nothing.
- **One semantic test, `tests/test_task_store_readers.py`.** Every reader in the G2 list (E) runs against a fixture
  repository whose base has no `docs/TASKS` and whose store holds one open task, one done task, one rejected task and
  one re-opened task. Each reader must give OPEN, DONE, REJECTED and OPEN for them. With the store ref removed, each must
  give UNKNOWN and none DONE.

  This replaces v1's text-grep ratchet. A grep cannot see `:(glob)` pathspecs, `ls-tree <sha> -- docs/TASKS/`
  (`state/inputs.py:384,406`), a `git log` of HEAD (`taskfile.py:389`) or a `%(t)s` template (`merge/policy.py:640`).
- **The grep stays as a cheap second net,** for new code that calls `git commit` or `git mv` on a store path outside
  `taskstore`.

### C7. The project map's hand-written notes

- **Where notes go.** The generated map is disk only (D6, done). The notes rooms add under its hand-written mark
  (`i18n.py:82` `project_notes`, `supervise/nudges.nudge_project_notes`) now go in `docs/TASKS/notes/map.md`.
  - A room edits the seeded copy in its tree, and it is force-added like its plan (C4 rule 1).
  - The close merges it back three-way (C5).
  - `host-scripts/project-map` writes the stored notes below the mark when it regenerates the disk map.
- **Readers that follow.** `project-notes-publish:78-80` and `records.map_notes_state` (`records.py:261`) hash
  `notes/map.md` from the store instead of the map's tail. `host-scripts/project-brief:36,86` keeps reading the disk map.

### C8. History rewrite and the one sha reader (finding 6, owner decision: rewrite everywhere)

**`rigcore.common.shamap`** is the one owner of "which commit is this sha now".
- **Data.** One file per rewrite in the store, `rig/shamap/<date>-<project>.txt`, with lines `<old40> <new40|->`. Files
  chain in date order. A commit the rewrite dropped maps to the rewritten commit that first contains its change:
  - a pruned bookkeeping commit maps to its nearest kept first-parent descendant;
  - a flattened room WIP commit maps to the new commit of its merge.

  Therefore "is X in the base" keeps its answer.
- **API.** `resolve(root, sha) -> sha` accepts 7-40 hex characters. A prefix matches only when it is unique in the map.
  An unknown sha is returned unchanged. `resolve_many(root, shas)` is one read, cached by the store tip.
- **Who calls it.** Every reader of a stored sha, before it asks git:
  - `common/mergetruth`: `row_heads` (`HEAD_KEYS`), and the shas the probe script gets for `landed`, `inbase` and
    `closed` (`mergetruth.py:97,103,111`). Python resolves them before building the script, so the shell needs no map.
  - `panel/throughput.in_base` (`throughput.py:161`) and the `(<sha12>)` in the store's close messages.
  - `merge-crosscheck` (`merges.jsonl` lines) and `merge.heirok` (approved heads).
  - The `refs/rig/best/*` and `attempt/*` tag targets: `filter-repo` rewrites those refs itself. The map covers the
    records that name them.
  - `taskstore.replay`'s `base <sha12>` lines.
  - Task evidence that cites a sha: the panel's task page shows the resolved one next to it.
- **Ratchet.** A test lists the modules that read a sha out of a record or a stored text (the list is the set above) and
  fails if one of them calls `merge-base --is-ancestor`, `rev-parse` or `cat-file` on such a sha without `shamap.resolve`.

**The rewrite procedure for one project** is section H. The PC clone resync is H.4.

### C9. Mirrors, backup and publication (finding 8)

- **To the mirror.** mirror-sync carries `refs/rig/tasks` (and `refs/rig/best/*`, 31-146 refs per tree) to `/srv/git` from
  its **timer only**.
  - The reference-transaction hook stays limited to `refs/(heads|tags)/` (`mirror-sync:50`). It runs synchronously
    with `timeout 120` (`mirror-sync:52`), so a store write on the app host must not wait for a push.
  - The timer's `for-each-ref` list (`mirror-sync:89`) gains `refs/rig/tasks`, as data.
- **Backup.** `/srv/git` is on the same disk as the trees. The real backup is restic, `rig-backup.d/app-host.toml:11`
  (`path = "/srv/git"`), so carrying the ref to the mirror is what puts it in the backup.
- **GitHub: no `pre-push` hook.** kontrl and vicus already have a `pre-push` hook (yorkie), an `npm install` rewrites it,
  and `--no-verify` bypasses it.
  - Each canonical tree with an `origin` gets `remote.origin.push = refs/heads/<base>:refs/heads/<base>`, so a bare
    `git push origin` sends only the base.
  - Publishing is a script, `rig-publish <project>`, that pushes the base and the release tags with explicit refspecs and
    refuses `--mirror` and `--all`.
  - OPERATOR.md says "never push a project to GitHub by hand". That cannot be enforced against `--mirror`. It is a rule,
    and the nightly audit compares GitHub's refs with the allowed set (`git ls-remote origin`).
- **shadow-snap** honours `.gitignore` (`git add -A`, `shadow-snap:112`), so task texts would drop out of shadow copies.
  It adds `git add -f -- docs/TASKS` for trees that have a store.

### C10. What stays on the project branch (questions 2 and 3)

| Kind | Where | Subject |
|---|---|---|
| A room's merge (code) | base | the task title, ≤72 characters (shipped), no trailer |
| An owner's or an agent's code change | base | one short line, no trailer |
| A task's "done" mark | store: `file: <id> merged (<sha12>), task moved to done/` | - |
| Task create, edit, move, reject, assumptions, run whole, unpark | store | `task: ...` |
| scout plan, route/lane, `## Plan`, split stages, person marks, measured close | store | `scout:`, `route:`, `split:` |
| Room task notes, room plans, map notes | room branch while it works, then the store at merge | - |
| Reviews written for the rig's tasks, and their evidence | store, `docs/TASKS/evidence/<date>-<name>/` | - |
| Documentation of the code (README, MIGRATION, a published decision) | base | one line |
| The project map (generated) | disk only (done) | - |

The test for a document: is it about the code, for whoever uses or maintains it (base)? Or is it about the rig's work on
the code (store)?

---

## D. Every commit path that wrote bookkeeping, and what it becomes

| # | Writer today | Becomes |
|---|---|---|
| W1 | `split.commit_files` (`split.py:786`): scratch worktree, commit, ff-only | `taskstore.commit` with expected blobs. Its callers read the store: `taskedit.apply` `:241`, `panel/taskfile.py:105`, `improvefile.py:94`, `scout.py:897,912`, `dispatcher/scouting.py:182`, and `split.py:376,718,1054,1173`. |
| W2 | `taskwrite.add_task_write` (`taskwrite.py:176-187`): `git add` + `commit` in the canonical index; the MCP `task_propose` goes through it | `taskstore.commit` with `NEW` |
| W3 | `taskclose.move_task_file_committed` | `taskstore.close` |
| W4 | `finish._task_close_move_commands`, `merge.conflicts` | `taskstore.close` (C5) |
| W5 | `project-map` commit | done: the map is disk only. Map notes per C7. |
| W6 | `newproject` (`docs/TASKS/.gitkeep` in the first commit) | `.gitignore` holds `/docs/TASKS/`, and `taskstore.init` makes the ref |
| W7 | rooms (task notes, plan, map notes) committed on the room branch | the same paths, force-added (C4); merged back three-way (C5) |
| W8 | operators by hand | `rig-taskstore put <project> <dir> -m "<one line>"`: one store commit, every file `NEW` into `proposed/`, unless it is aimed at the queue and passes `taskready` |
| W9 | `task-forge` (files, `index.json`), `@foundation/tools/tasks-index.cjs` (`index.json`), `oh-provision` smoke | task-forge writes through `rig-taskstore put`. `index.json` is derived (C1). The smoke project gets the ref at provision. |

---

## E. Every reader (question 4)

`taskfile` owns the place and revision rules. `taskstore` is the one writer and `shamap` the one sha reader. Counts are of
live code files; `rig/.*` patch scripts are history and are not counted.

**G2 - read tasks through git: revision from `place_rev` / `history_rev`, UNKNOWN on a missing ref, covered by the
semantic test (12):**
1. `common/taskdone.task_probe_script` (`has`, `closes`, `gone`; `BRANCH:merged` still on `$BASE`)
2. `common/mergetruth` (`closed()` reads the store's close commits; all heads go through `shamap`)
3. `common/taskfile._first_commit / open_at_close` (`history_rev`; today it runs `git log` of HEAD, `taskfile.py:389`)
4. `state/inputs._on_base / _reopened` (`state/inputs.py:384,406`; `ls-tree` and `:(glob)` log on the store tip)
5. `gate/check._task_file_body`
6. `review/static._bundle_task_file_text`
7. `merge/policy._carry_names / _carry_probe` (`merge/policy.py:620,640`)
8. `panel/throughput` (its `--all --grep` covers `refs/rig/`; `in_base` checks the resolved sha of the close message)
9. `audit/taskfacts` ("did the room change its task file": its branch against `seed_blob`)
10. `merge/leftovers` and `merge-crosscheck --leftovers` (through `taskdone`)
11. `host-scripts/overseer_facts.py:129,166` (`git log refs/rig/tasks` per project)
12. `state/inputs` and `review-server` project discovery: today a project counts when `docs/TASKS` exists on disk
    (`state/inputs.py:298-300`, `review-server:1458`). During the PC-pull window the copy is missing and projects would
    vanish from the lists (finding 9). One predicate, `taskfile.is_task_project(root)`, answers "the ref exists or the
    folder exists".

**G3 - writers: the D table (13 code files).** `split.py`, `scout.py`, `dispatcher/scouting.py`, `panel/{taskedit,taskfile,
improvefile,taskwrite,taskclose}.py`, `merge/{finish,conflicts}.py`, `common/newproject.py`, `host-scripts/task-forge`,
`git.git_commit_task` (force-add, C4).

**G1 - read the disk copy, unchanged (about 35).**
- `common/taskfile.task_place` and its family
- `admission`, `handover`, `roomplan`
- `panel/`: `brief`, `dash_tables`, `dispatching`, `pageactions`, `proposed`, `rungates`, `roomadmission`, `taskdetail`,
  `taskrelations`, `worktrees`
- `dispatcher/`: `branches`, `eligibility`, `laneread`, `picking`, `rooms`, `taskstate`
- `common/`: `cause`, `dispatchnudge`, `editsig`, `parked`, `parkclose`, `places`, `stageclose`, `taskready`
- `audit/`: `finished`, `migrate`, `stranded`
- `host-scripts/`: `rig-autodispatch`, `model-outcomes`, `rig-stale-holds`
- `rig/mcp/rig_ops.py` (projects go through the panel)
- the project-side `@foundation/tools/tasks-check.cjs` and `task-proof.cjs`

The one exception is `taskedit.read_form / apply`, which reads the store (C1).

**Tree builders (C4).**
- Seed: `git.ensure_task_tree` / `restore_tree_script` (`git.py:1393,1470`) and `panel/dispatching.py:282`.
- Named as not room trees: `gate/base.py:55`, `sk-worktree:699`, `slotenv.py:866`, the merge's integration tree, `slot-test`.

**Map notes (C7).** `project-notes-publish:78-80`, `records.map_notes_state`, `supervise/nudges.nudge_project_notes`,
`host-scripts/project-map`.

**Path rules and copies to delete or fold (step 10).**
- `merge/policy._CRLF_ALLOWLISTED_UNTRACKED` (`policy.py:1089`) and its second copy `review-server:1305`.
- `git.HYGIENE_TASK_AWARE` and `merge/finish.GENERATED_PATHS_DEFAULT`. The map is untracked everywhere, so all four
  are dead.
- `shared-checkout-write-watch:82` (`NOISE_SUFFIXES` map entry).
- `taskedit.FOLDER` (a second copy of `PLACE_FOLDERS`).
- `prompts.PLAN_DIR` moves to `docs/TASKS/plans`, together with `gate/rounds.own_doc`, `gate/hygiene.py:218`,
  `review/fixround.py:105`, `canvas-workspace/dedupe-reads.py:309` and `i18n.py:88,97`.

**Prompts and skills that name the paths.**
- Room side:
  - `oh-skills/01-workspace.md.tmpl:12,44`
  - `openhands/skills/01-workspace.md` and `openhands-canvas/skills/01-workspace.md` (plan path; the map is now seeded)
  - `ws-grounding/SKILL.md:83` (both copies)
  - `ws-search/SKILL.md:31`
- Operator side:
  - `.claude/skills/rig-proposals` (`git mv` at lines 56 and 63: becomes the panel or `rig-taskstore`)
  - `rig-change:169-170`
  - `rig-architecture:82` (where tasks are)
  - `claude-commands/rig-scan.md:20`

**Tests.** 101 files mention `docs/TASKS`. Fixtures that build a tree on disk keep working. Fixtures that expect a
commit on the project's HEAD change with their writer (step 7). New:
- `tests/test_taskstore.py` (step 1)
- `tests/test_task_store_readers.py` (semantic, step 4)
- `tests/test_task_trees.py` (seed and force-add, step 5)
- `tests/test_task_merge_back.py` (three-way, step 6)
- `tests/test_shamap.py` (step 11)

---

## F. Steps (question 6)

Each step is one commit on the line. Tests run on CT 109 slots, never locally. **Steps 1-4 come first (owner) and do
not change behaviour.**

1. **Store module, inert.**
   - What: `taskstore` (commit and update with expected blobs; read, materialise, sync, `seed_blob`, close; script form
     via files) and the `taskfile` additions. CLI: `rig-taskstore {init,replay,status,log,put,sync,cutover,rollback}`.
   - Tests:
     - HEAD, the index and the working tree are byte-equal after a commit;
     - two writers race and one recomputes;
     - a stale expected blob is refused even when the tip moved for another path;
     - a 120 s lock is cleared;
     - a 300 KB file goes through the script form;
     - sync restores a deleted and an emptied file, and leaves a file equal to the tip blob alone.
2. **Mirror, backup, publication.**
   - What: the mirror-sync timer carries `refs/rig/tasks` and `refs/rig/best/*` (not the hook);
     `remote.origin.push = refs/heads/<base>` on each tree with an origin; `rig-publish`; shadow-snap force-adds
     `docs/TASKS`.
   - Tests: a store write on the app host returns without waiting for a push; `git push origin` sends only the base.
3. **Replay and shadow.**
   - What: `rig-taskstore replay <project>` walks
     `git rev-list --first-parent --reverse <base> -- docs/TASKS docs/plans`. For each commit it builds a tree of the
     store paths from that commit's own subtrees (`mktree`) and writes `commit-tree` with the original author, dates
     and subject, plus a body line `base <sha12>`. Room plans are matched to task ids. First parent keeps "when it reached
     the base" exact. A single import commit would make `open_at_close` call every follow-up obsolete.
   - Until a project is cut over, `--incremental` runs on each `rig-state` build. The shadow log records "store tip
     tree != `<base>:docs/TASKS`" and "merged, not closed".
   - Tests: `open_at_close` and `_reopened` answer the same from the store and from the base for every open task, on a
     fixture with a follow-up made after its parent closed.
   - Live: one day of equal trees in all 7 projects.
4. **Git readers through `place_rev` / `history_rev`, UNKNOWN on a missing ref, the `gone`-while-open notice, and the
   semantic test (C6).**
   - Behaviour does not change: until a cut-over, `place_rev` is the base. `history_rev` is the store, whose history
     equals the base's (step 3).
5. **Room trees.**
   - What: the seed in `ensure_task_tree` and `dispatching.py:282`; `git_commit_task` force-adds the room's own task and
     plan paths; `PLAN_DIR` moves with its texts and skills; the deny hooks; `ws-grounding` and the other room skills.
     Active only in a cut-over project.
   - Tests (tier 2):
     - a dispatched room's tree has its task, the cited evidence and the map, and `git status` is clean;
     - a tree removed and restored by `restore_tree_script` gets its task file and plan back from the branch;
     - the ratchet lists every `worktree add` site as seeded or named.
6. **Merge strip and merge-back (C5)** for cut-over projects.
   - Tests:
     - a branch cut before the cut-over that edited its task file merges cleanly, and the base has no `docs/TASKS`;
     - the owner edited the acceptance and the room added notes: both survive;
     - an edit to the same line keeps the store's text and the room text lands in evidence;
     - `editsig` reads no owner edit after a merge-back.
7. **Writers through the store (D table)**, with expected blobs. The panel form carries the blob.
   - Tests: the panel controls tests (`tests/test_panel_project_task_controls_2026_10_19.py`,
     `tests/tier2/test_panel_controls_api.py`, `tests/tier2/test_proposed_api.py`) run against a cut-over fixture: a
     queue move is one store commit; the base head does not move; a stale form is refused by name.
8. **The disk copy is read-only (C3 phase 1),** the watch's `--ignored` question, and `is_task_project`.
   - Tests: a MEGA re-send of an older blob is restored and set aside, and one notice is sent; an emptied file is
     restored; a file equal to the tip passes.
9. **Cut-over, one project at a time.** Order: vue-edit-form-inputs, vue-block-builder, php-foundation, @foundation,
   vicus, kontrl, and pie-js last. For each project:
   - pause it (indefinite hold);
   - its task rooms merge or end, or carry on: step 6 handles their branches;
   - a last incremental replay;
   - in the canonical tree: `git rm -r -q --cached docs/TASKS docs/plans/PLAN-<task ids>*` and `.gitignore` +1 line, one
     commit, `tasks leave the branch`. The files stay on disk as the copy;
   - add it to `tasks.store_projects`;
   - sync;
   - a dispatcher dry pass whose verdict map (`last.json` `verdicts`) equals the one before;
   - release the pause.
   - **On the owner's PC**, before pulling: `git rm -r -q --cached docs/TASKS`. Otherwise the pull deletes the PC copy,
     MEGA deletes the server's, sync restores it, and `is_task_project` keeps the project listed meanwhile.
   - **Rollback** (`rig-taskstore rollback <project>`, finding 7): take the project out of `tasks.store_projects`, then
     one base commit re-adds `docs/TASKS` from the store tip. `history_rev` stays on the store, and `--incremental`
     replay resumes from the base. No history is lost and nothing reads the base's history.
10. **Delete what was replaced** (E's list).
    - The scratch-worktree body of `commit_files`, `taskclose`'s git half, `_task_close_move_commands`.
    - The four dead `PROJECT-MAP.md` allow-lists, including `review-server:1305`.
    - `taskedit.FOLDER`, the dirt-ledger notes for task writes, and `--incremental` replay once every project is cut
      over.
    - OPERATOR.md and the operator skills in the same turn.
11. **`shamap`** and its ratchet (C8). It ships before any rewrite.
    - Tests: `resolve` with a chain of two rewrites, unique and ambiguous prefixes, an unknown sha.
    - Tests: `mergetruth` answers merged for a room whose head was flattened away.
12. **Rewrite every project** (H), one at a time, the two libraries first.
13. **Later and separate:** the guarded import (C3 phase 2, D2b); squash merges (D4, own design).

---

## G. Owner decisions (final, 2026-10-23)

- **D1.** The store ref is `refs/rig/tasks`, not a branch.
- **D2.** The disk copy is read-only: restore, set aside, one notice. A guarded import comes later as step 13.
- **D3.** Reviews and evidence the rig writes for its tasks go in the store, `docs/TASKS/evidence/<date>-<name>/`.
  Existing `docs/research` in projects is reviewed per project at its rewrite: task evidence moves into the store,
  project documentation stays.
- **D4.** Room merges stay `--no-ff` for now (subject capped, shipped). Squash comes later with its own design. It would
  rely on `mergetruth`'s `same` and on the close commit's sha, and `taskdone`'s `BRANCH:merged` and `merge.heirok` need
  a decision first.
- **D5.** Rewrite every project with `shamap`. The rewrite flattens room merges to their first parent, which drops the
  WIP commits; `shamap` maps them to their merge's new commit.
- **D6.** The project map is disk only (done). Its hand-written notes live in the store, `docs/TASKS/notes/map.md` (C7).

---

## H. The history rewrite (question 5)

**H.1 Preconditions for a project.**
- Steps 1-11 are done for it.
- The step-10 audit (bookkeeping paths on the base, trailers) has been clean for 7 days.
- No room in flight: the project is paused and every task branch is merged or ended. A branch of the old history has no
  common ancestor with the new one.
- `git -C <tree> status` is clean.

**H.2 Rewrite**, on a clone on VM 105 (not in the canonical tree).
- **Tag** the old tip `archive/pre-rewrite/<date>` in the mirror.
- **Refs.** `git filter-repo` runs with explicit `--refs` for the base, the release tags, `attempt/*` and `refs/rig/best/*`.
  It **never touches `refs/rig/tasks`**: inverting `docs/TASKS` on the store would empty it.
- **Paths.** `--invert-paths --path docs/TASKS --path-glob 'docs/plans/PLAN-<task ids>*'`, plus `--path PROJECT-MAP.md`
  for the old history. Add D3's evidence paths per project.
- **Pruning.** `--prune-empty always`.
- **Flattening.** Each merge on the base's first parent becomes one commit with the merge's tree, the merge's author and
  date, and its subject. This is a `commit-tree` pass along the first parents, as free-llm's per-component squash did.
- **Messages** come from `subjects.tsv` (old sha, new one-line subject), drafted by an agent and approved by the owner.
  `Co-Authored-By:` and "Generated with" lines are removed by rule. Nothing is shortened by guess.
- **The map.** filter-repo's `commit-map` is extended by the flatten pass, every dropped commit mapping to its containing
  commit. It is written to the store as `rig/shamap/<date>-<project>.txt` in one `taskstore.commit`.

**H.3 Land.**
- **Canonical tree:** `git fetch <clone>`, then `git update-ref refs/heads/<base> <new> <old>`, then `git reset -q --mixed`.
  The working files are unchanged. The rewritten tags and refs are taken from the clone the same way.
- **Mirror:** the next mirror-sync run pushes the rewrite. The tree wins, and every old tip is kept under
  `refs/overwritten/` (the mirror and restic hold it).
- **GitHub:** `rig-publish <project> --force-with-lease`. Only vue-edit-form-inputs, pie-js, kontrl and vicus have an `origin`.
- **The rig's records keep their old shas.** `shamap` answers for them.

**H.4 The owner's PC clone**, per project. The PC's working files come from MEGA and its `.git` is local.
- `rig-taskstore pc-resync <project>` prints the commands and checks each one. Run on the PC:
  1. `git fetch mirror`
  2. `git branch pc-before-rewrite` (keeps the old history and any local commit)
  3. `git log --format=%H mirror/<base>@{1}..pc-before-rewrite`: commits the PC has that the server never had. Usually
     none.
  4. `git update-ref refs/heads/<base> mirror/<base>`
  5. `git reset -q --mixed`
  6. cherry-pick the commits from step 3 onto the new base, if there are any
- The working files do not change, because MEGA already carries the server's files.
- **Order:** do this before the PC's next pull of that project. A pull of a rewritten base without it merges two
  unrelated histories, which the OPERATOR rule forbids.

---

## Risks

- **R1 (the worst).** A git reader still asks the base after a cut-over. It reads `gone`, which means DONE, and every room
  of the project is stopped. Guards:
  - the semantic test on a base with no `docs/TASKS` (step 4);
  - `gone` while the store has the file open answers UNKNOWN and sends a notice;
  - a missing ref answers UNKNOWN;
  - the cut-over's verdict map must be unchanged.
- **R2.** A lost edit. Guards: expected blobs on every write; the panel reads the store; a three-way merge-back that
  keeps the store's text on conflict and saves the room's as evidence; a read-only disk copy.
- **R3.** Room files less durable than today. Guard: they stay on the room branch (force-added), seeded by the one tree
  builder.
- **R4.** Merge and close are two updates. Guards: holder rule (a), the act phase, the shadow counter.
- **R5.** The store's history differs from the base's. Guards: first-parent replay, step 3's equality checks, and a
  rollback that keeps the history in the store.
- **R6.** A filter-repo run touches `refs/rig/tasks`. Guard: explicit `--refs`, and a step-12 check that the store tip is
  the same before and after.
- **R7.** A sha reader forgets `shamap`. Guards: the ratchet (C8), and `mergetruth` resolves before it builds its script.
- **R8.** MEGA. Guards: the PC procedure before pulls; sync restores a missing copy; `is_task_project` keeps the lists
  stable.
- **R9.** Publication. Guards: the push refspec, `rig-publish`, and the nightly `ls-remote` check. A hand `--mirror`
  stays a rule, not a lock.
- **R10.** Habit: an operator runs `git add` on a task path. Guard: `.gitignore` makes it a no-op without `-f`, and the
  audit reports a forced one.
- **R11.** Cost.
  - A store write is a handful of git calls, against the 8-22 s worktree add of today.
  - The seed copies at most a few hundred KB per room tree (vue-edit-form-inputs `docs/TASKS` is 216 KB).
  - The timer, not the hook, carries the store to the mirror, so it lags up to a minute.

---

## R. Review findings and where they are answered

| # | Finding | Answer |
|---|---|---|
| 1 | The harvest overwrites edits made meanwhile, and harvested notes read as an owner edit | C5: three-way `merge-file` against the seed blob; on conflict the store's text is kept and the room's goes to evidence; `rig=True` calls `note_rig_write` |
| 2 | Room notes and plans less durable; materialise only at one start path | C4: force-added on the room branch as today; one tree builder seeds (`ensure_task_tree`, `restore_tree_script`, `dispatching.py:282`); other builders named |
| 3 | D2 import is a second write channel that loses edits; the watch goes blind | C3: read-only first (restore, set aside, one notice); import later only when the stamped blob equals the tip blob; the watch asks `--ignored=matching` |
| 4 | "Changed meanwhile" protects only the tip | C1: an expected blob per path on every write; the panel reads the store; tip-equal counts as in sync |
| 5 | R1 guard too weak | C6: semantic fixture test for every G2 reader; `gone`-while-open and a missing ref answer UNKNOWN |
| 6 | The rewrite breaks sha references | C8 `shamap`, the one owner, and its callers; H.4 PC resync |
| 7 | Rollback loses data | C1 `history_rev` stays on the store; F step 9 rollback |
| 8 | Hooks, mirror and backup | C9: no pre-push; `remote.origin.push`; `rig-publish`; timer, not hook; restic through `/srv/git`; shadow-snap `-f` |
| 9 | Lock age, argument size, projects vanishing | C1 (120 s; files in chunks), E item 12 `is_task_project` |
| 10 | One owner; the second allow-list | C3 phase 1 has one write channel; `review-server:1305` is in step 10 |
| missed | Readers and writers the review listed | E (tree builders, map notes, skills, `index.json`, project-side tools), D (W9) |
| done | Map untracked, merge subject cap | A "Done since v1", D6 |
