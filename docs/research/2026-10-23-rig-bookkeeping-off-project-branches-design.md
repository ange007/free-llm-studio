# The rig's bookkeeping leaves the project branches (design, 2026-10-23)

## Коротко для власника

- **Що пропоную:** у кожному проєкті завдання, плани розвідки/маршруту/поділу, план кімнати і карта проєкту живуть
  в окремому git-посиланні `refs/rig/tasks` того ж репозиторію (не гілка: GitHub і `git push --all` його не бачать).
  Рушій пише туди комітом без робочої копії (як уже робить `rig-overseer`). На диску в канонічному дереві лишається
  копія `docs/TASKS/` і `PROJECT-MAP.md` для читання. Git її ігнорує, її пише лише рушій, і MEGA її синхронізує як і зараз.
- **Що лишається на `main`:** тільки код (кімнати, агенти, ти) з коротким заголовком. Перенесення завдань,
  scout/route/split, «project map: regenerated», закриття після злиття, нотатки й плани кімнат на `main` більше не потрапляють.
- **Чому так:** ~35 модулів, які читають файли з диска, працюють без змін. ~11 модулів, які читають git, міняють
  тільки ревізію (`$BASE:` → `refs/rig/tasks:`). Історію кожного завдання видно в `git log refs/rig/tasks`. Перенесення
  в чергу перестає будувати робоче дерево на 8-22 с.
- **Масштаб:** з 2026-10-01 у 7 проєктах 924 звичайних коміти, з них 366 (40%) змінюють лише файли завдань або карту.
  У vue-edit-form-inputs з 2026-10-22 таких 32 з 37.
- **Кроки:** сховище → дзеркало → перенесення історії і тіньове порівняння → читачі → злиття прибирає файли завдань з
  гілок кімнат → письменники → копії в деревах кімнат → перехід по одному проєкту → охорона від дрейфу → видалення
  старого → переписування історії двох бібліотек.
- **Рішення за тобою:** D1-D6 у розділі G.

---

## A. What the problem is, measured

The rig writes its own bookkeeping as commits on the project's base branch, in every project it runs. Measured on the
canonical trees of the app host (VM 105, `/opt/data/cloud/mega/Domains`), 2026-10-23:

| Project (base) | Non-merge commits since 10-01 | Touch ONLY `docs/TASKS/`, `PROJECT-MAP.md` or a room plan | Authors of bookkeeping |
|---|---|---|---|
| components/vue-edit-form-inputs (main) | 58 | 53 | owner 24 `task: ... moved proposed -> queue by the owner`, rig 22 `project map: regenerated`, rig-autodispatch 6 (scout, route, split) |
| components/vue-block-builder (master) | 66 | 48 | rig 22 project map, owner 17 task moves, rig-autodispatch 6 |
| components/pie-js (future) | 449 | 169 | owner 39, rig 22, rig-autodispatch scout/merge/file, agent `file: <task> merged, task moved to done/` |
| kontrl (master) | 68 | 24 | agent `file: ... merged, task moved to done/`, operator `tasks:`, rig-autodispatch split |
| vicus (master) | 54 | 25 | same kinds |
| libs/@foundation (main) | 175 | 16 | same kinds |
| libs/php-foundation (master) | 54 | 31 | rig 17 project map, rig-autodispatch, operator |
| **total** | **924** | **366 (40%)** | |

vue-edit-form-inputs since 2026-10-22: 37 commits, 32 of which touch nothing but `docs/TASKS/` or `PROJECT-MAP.md` (path
count via `git diff-tree`, not subject guessing). Over its whole life: 109 commits, 18 touch code, 16 trailers, 29
subjects over 72 characters. vue-block-builder: 150 commits, 64 touch code, 52 trailers, 59 long subjects.

Room merges add a second kind of noise. Merges are `--no-ff` (`rigcore/merge/finish.py:716`), so every WIP commit of a
room reaches the history: pie-js has 65 merge commits and 60+ commits titled `робота агента: wip: ...`
(`rigcore.git.git_commit_task`). @foundation has 141 such commits for one task.

### Every commit path that writes bookkeeping into a project branch (the "find every rule" step)

| # | Writer | How it commits | Subject |
|---|---|---|---|
| W1 | `rigcore.split.commit_files` (`split.py:786`) | a scratch worktree (`.worktrees/_split-<key>`), commit, `merge --ff-only` into the canonical checkout | (the caller's) |
| W1a | `panel.taskedit.apply` (`taskedit.py:241`) | W1, author `owner` | `task: <id> moved <a> -> <b> by the owner` / `edited` |
| W1b | `panel.taskfile` (assumption, run whole, split again, cleared, decision, sent back) | W1 | `task: <id> ... by the owner` |
| W1c | `panel.improvefile` (`improvefile.py:94`) | W1, author `owner` | `task: <id> proposed by the review of <task>` |
| W1d | `scout` (`scout.py:897,912`) | W1, `rig=True` | `scout: plan <id> as <route> (...)`, `scout: <id> needs a person` |
| W1e | `dispatcher.scouting` (`scouting.py:182`): lane and `## Plan` | W1 | `route: <id> starts on ...; planned on strong` |
| W1f | `split.run_split`, `unpark`, `close_measured` (`split.py:376,718,1054,1173`) | W1 | `split: <id> into N stages`, `... wants a split by a person`, `close: ...` |
| W2 | `panel.taskwrite.add_task_write` (`taskwrite.py:176-187`) and through it the MCP `task_propose` | `git add` + `git commit` **directly in the canonical tree's index** | `task: <id>` |
| W3 | `panel.taskclose.move_task_file_committed` (`taskclose.py:158`) | its own scratch worktree, `git mv`, commit, ff-only | (caller's) |
| W4 | `merge.finish._task_close_move_commands` (`finish.py:226`), used by `git_finish_branch` and `merge.conflicts` | shell in the merge's integration worktree, a commit after the merge, advanced together | `file: <id> merged, task moved to done/` |
| W5 | `host-scripts/project-map` `commit_map` (`project-map:448`) | `git commit` in the canonical tree, daily timer | `project map: regenerated` |
| W6 | `common.newproject` | first commit holds `docs/TASKS/.gitkeep` | `project: <name>` |
| W7 | rooms: their task file (the brief says "after each slice, write the command and its output into the task file", `panel/brief.py:44`), `docs/plans/PLAN-<task>.md` (`common/prompts.py:14` `PLAN_DIR`), notes under `PROJECT-MAP.md`'s hand-written mark (`i18n.py:82` `project_notes`) | committed on the room branch by `git_commit_task`, merged with the code | `робота агента: ...` |
| W8 | operators by hand (`tasks: ...`, `docs: an independent review ... and 25 proposed tasks`) | `git commit` in the canonical tree | free text |
| W9 | `host-scripts/task-forge`, `oh-provision` smoke project | write files; smoke commits once on a fresh rig | - |

Rules that decide the same question (where a task lives, or which paths are the rig's): `taskfile.place_of / task_place /
PLACE_FOLDERS` (the owner after audit F7), `taskdone.task_probe_script` (the same rule in shell, on the base), `taskedit.FOLDER /
where()` (a second folder map), `state.inputs._on_base / _reopened`, `prompts.PLAN_DIR`, `merge.finish.GENERATED_PATHS_DEFAULT`
(`PROJECT-MAP.md`), `merge.policy._CRLF_ALLOWLISTED_UNTRACKED` and `git.HYGIENE_TASK_AWARE` (both `PROJECT-MAP.md`),
`gate.rounds.own_doc` (task and plan file paths), and the canvas hooks that leave `docs/TASKS/` writable
(`deny-canonical-tree-writes.py:226`, `deny-main-tree-writes.py:96`, `deny-shared-checkout-writes.py:264`). Section E folds them
into one owner.

Prior art already in this repo: `rig-overseer` writes its drafts as commits on a side ref with plumbing only. It uses a
private index, `hash-object`, `write-tree`, `commit-tree` and one compare-and-swap `update-ref`, and never touches
HEAD, the index or the working tree (`host-scripts/overseer_drafts.py:264-307`, OPERATOR "The overseer's drafts are
commits on a branch"). `refs/rig/best/<cid>` (`gate/rounds.py:282`) already puts rig refs under `refs/rig/`.

---

## B. Options (question 1)

What has to keep working: a room reads its task (the brief) and opens the evidence the task cites, from its own worktree.
The owner edits in the panel. A task's history can be read. The MEGA sync of trees, the `/srv/git` mirrors, the GitHub
copies of pie-js, kontrl, vicus and vue-edit-form-inputs (`origin` = github.com/ange007/...), and the readiness check
(`taskready`, which reads the project's tree) all keep working.

| | (a) side branch/ref, read with `git show` | (b) store outside git (`/var/lib`, or the free-llm repo) | (c) files stay tracked on main, moves committed on a side ref and squashed in at merge | **(d) hybrid: (a) as the record + a git-ignored on-disk view** |
|---|---|---|---|---|
| Rooms read the task and its evidence | needs files on disk anyway (a room has a shell, not a ref reader) | yes if mounted | yes | yes: the view in the canonical tree and copied into each room worktree |
| Owner edits in the panel | yes | yes | edits sit uncommitted in the tree: `commit_files` refuses a dirty file, the merge gate refuses a dirty tree | yes |
| History / audit of a task | full git history | lost, unless the store is itself a repo | split between the side ref and code commits | full git history in the same repo |
| ~35 filesystem readers | all rewritten | all re-pathed | unchanged | **unchanged** |
| ~11 git readers (`$BASE:docs/TASKS/...`) | revision changed | rewritten to a new API | unchanged | revision changed |
| MEGA | nothing on disk, the PC loses the tasks | nothing in the tree | as today | as today (the view syncs; `.git` does not) |
| Mirrors | one line in mirror-sync | a new backup path | as today | one line in mirror-sync |
| GitHub publication | not pushed unless `--mirror` | never | tasks stay in the public tree | not pushed unless `--mirror` (a guard refuses that) |
| Readiness check | must read the ref | must read the store | as today | as today (it reads the tree; the view is in it) |
| Unrelated task moves still need a code commit | no | no | yes: 24 queue moves land in some code commit | no |

Rejected:
- **(b)** loses the git history that `taskfile.open_at_close` (follow-up versus obsolete stage) and `state.inputs._reopened` (when
  the task re-entered the queue) depend on. Putting the store in the free-llm repo moves the noise into the rig's own line,
  which the owner squashed on 2026-10-20 because of 183 task-filing commits.
- **(c)** keeps a dirty tree, which already blocks merges, and keeps tasks in the published tree. A move the owner made
  would land inside an unrelated room's code commit.
- **(a) alone** costs ~35 reader rewrites and still needs files on disk for rooms and evidence.

**Recommendation: (d).** It is (a), plus a view that is a disposable cache of the ref.

---

## C. The design

### C1. The store: `refs/rig/tasks` in each project repository

- **What it is.** A ref outside `refs/heads` and `refs/tags`, in the project's own repository. The rig owns the
  `refs/rig/` namespace. Because it is not a branch, `git clone`, `git push --all` and `git branch` do not see it.
  `git log refs/rig/tasks -- docs/TASKS/<id>.md` is the task's history.
- **Its tree** holds the project-relative paths the rig owns (`taskfile.STORE_PATHS`):
  - `docs/TASKS/**`: the queue, `proposed/`, `done/`, `rejected/`, `evidence/` (the readiness messages already name it,
    `i18n/en.json:477`) and `plans/` (room plans, moved from `docs/plans/PLAN-<task>.md`);
  - `PROJECT-MAP.md`.

  Every path string a reader holds today (`docs/TASKS/<id>.md`) stays valid, both in the view and as
  `refs/rig/tasks:docs/TASKS/<id>.md`.
- **History.** The ref's history is linear and is pure bookkeeping. Its commit subjects follow the one-line rule but may be
  as chatty as they are today. Nobody publishes it.
- **One writer: `rigcore.common.taskstore`** (new, stdlib, about 250 lines). A commit:
  1. reads the tip (`rev-parse refs/rig/tasks`);
  2. uses a private `GIT_INDEX_FILE`: `read-tree <tip>`, `hash-object -w`, `update-index --add --cacheinfo` or `--force-remove`;
  3. runs `write-tree` and `commit-tree -p <tip>`;
  4. runs `update-ref refs/rig/tasks <new> <tip>` (compare-and-swap).

  If the swap is lost, `taskstore.update(root, fn, message, author)` reads again and recomputes, up to 3 times. A writer
  that changed the same path loses with "changed meanwhile", like a stale edit today. A `refs/rig/tasks.lock` older
  than 30 minutes is removed, the same rule as `split._clear_stale_index_lock`: the checkout is shared over NFS by several
  hosts. No worktree is built, no checkout is advanced, and no "has uncommitted edits" or "advance refused" can happen.
  Today every owner click builds a worktree: a healthy `git worktree add` takes 8-22 s (`panel/roomsweeps.py:144`,
  measured 2026-09-21), and kontrl's split failed every 6 h for a week on a stale `index.lock` (`split.py:857`).
- **Two forms, as in `common.taskdone`.** The Python form (`commit`, `update`) is for processes that see the tree:
  review-server and the dispatcher on CT 109 over NFS, the project-map timer. A script form (`commit_script` plus
  `parse_said`) is for the bridge, which reaches projects only through the canvas shell (`_canvas.oh_post`). Contents go in
  base64, as `finish.py:236-243` already does for the outcome text.
- **Where the rule lives.** `rigcore.common.taskfile` stays the one owner of "where a task lives" (audit F7) and gains
  `TASKS_REF`, `STORE_PATHS`, `in_store(rel)` and `tasks_rev(root)`. During migration `tasks_rev` returns
  `refs/rig/tasks` for a cut-over project and the base for the others, so every git reader asks one function. After
  migration it returns `TASKS_REF` and the base fallback is deleted.

### C2. The view: `docs/TASKS/` and `PROJECT-MAP.md` on disk, written only by the store

- **Ignored by git.** The cut-over commit adds two lines to the project's `.gitignore`: `/docs/TASKS/` and `/PROJECT-MAP.md`.
  `.gitignore` rather than `.git/info/exclude`, because the owner's PC copy (files via MEGA, its own `.git`) and any
  GitHub clone must ignore them too. The lines reveal nothing.
- **Written after each commit.** `taskstore.commit` writes the paths it changed into the canonical tree (`filestore.atomic_write`,
  removed paths deleted). It stamps `.git/rig-tasks-view.json` with the tree sha and per-file blob ids it laid down.
- **`taskstore.sync(root)`** runs on each `rig-state` build and dispatcher pass, and costs one `rev-parse` when the stamp
  matches. It repairs a view that is missing or behind: after a crash between the ref update and the write, after a
  `git clean -x`, or after MEGA emptied a file in an unclean stop (memory: crash truncation). A file that differs from the
  stamp and was not written by the store is an **outside edit**; D2 below decides what happens to it.
- **What reads the view.** Pages, listings, the readiness check (`taskready.tree.exists` is a filesystem check), the
  dispatcher's file reads, and rooms through the canonical path. Gates that must be right read the ref: the start and
  resume gates through `taskdone`, the merge gate, and the state model's "task on base". This is the same split as today,
  where pages read the working tree and gates read the base branch.

### C3. Rooms

- **At room start**, after the canvas cut the worktree (`panel/dispatching.py:282-291`, where `worktree_fix_pointer` runs),
  `taskstore.materialise(root, worktree)` writes the store paths into the room's worktree. They are ignored there too.
  The brief (`panel/brief.py:103`) keeps pointing at `<workdir>/docs/TASKS/<task>.md`. Evidence paths
  (`docs/TASKS/evidence/...`) resolve inside the worktree. Until materialise has run, the brief's existing fallback reads
  the canonical view (`brief.py:110-114`).
- **The room's own writes** (its task file notes, `docs/TASKS/plans/PLAN-<task>.md`, map notes) stay uncommitted in its
  worktree: ignored paths are not staged by `git_commit_task`'s `git add -A`.
- **`taskstore.harvest(root, worktree, task)`** collects them:
  - at the merge, into the close commit;
  - when a room ends without merging (the outcome step), as `task: <id> notes of room <cid8>`, so an heir with a new tree
    still has the plan.

  The task file is taken as the room left it (what lands on main today), plus `## Outcome`. Plans are copied. Map notes:
  lines under the hand-written mark that the store copy lacks are appended.
- **`PLAN_DIR` moves** to `docs/TASKS/plans` (`common/prompts.py:14`). The texts naming it change with it:
  - `i18n.py:88,97`
  - `canvas-workspace/dedupe-reads.py:309`
  - `openhands-canvas/skills/01-workspace.md:44`
  - `gate/rounds.own_doc`
  - `gate/hygiene.py:218`
  - `review/fixround.py:105`

  The owner's own plans in `docs/plans/` (kontrl `PLAN-comprehensive.md`, ...) stay project docs.
- **Hooks.** The canvas hooks stop leaving the canonical `docs/TASKS/` writable for rooms (the three deny-* lines above). A
  room files a task through `task_propose`, which the room skill `task-writing` already prescribes. A room's write to the
  view would otherwise be an outside edit.

### C4. Merging a room

- **Stripping store paths.** In the integration worktree, after `merge --no-ff`, `finish.py` removes every store path the
  merge brought (`git rm -r -q --cached --ignore-unmatch docs/TASKS PROJECT-MAP.md`, then the room's tracked
  `docs/plans/PLAN-<task>*.md`) and amends the merge. A modify/delete conflict on a store path, from a branch cut before
  the cut-over that edited its task file, resolves the same way. It joins the generated-path rule (`finish.py:722-745`):
  a conflict only on store or generated paths resolves silently, a mixed one still goes to a resolver room. The room's
  version of those files is first read off the branch for the harvest.
- **Close order.** First the base ref advances (ff-only or update-ref, unchanged). Then one store commit moves the task
  to `done/` with its `## Outcome`, its stages and the parents it completes. That logic moves out of the shell
  (`finish.py:226-284`) and `taskclose.py:158-330` into `taskstore`, shared by the panel close and the merge. The commit
  is `file: <id> merged (<sha12>), task moved to done/`, so `throughput`'s grep and `mergetruth`'s `MERGED:task` keep
  matching, and the sha lets the probe check `merge-base --is-ancestor <sha12> $BASE` instead of trusting the store alone.
- **Not atomic, and that is covered.** Merge and close are two ref updates now. If the store commit fails, the state
  model's holder rule (a) already reads the task as `merged` while its file is not in `done/`. Its act phase runs
  `close_task_on_verdict` once per (cid, task), and the merge ledger (`merges.jsonl`) still has the line. A shadow
  counter makes this visible: merged and not closed for over 10 minutes.

### C5. Everything else that commits

| Writer | Becomes |
|---|---|
| W1 `split.commit_files` | `taskstore.commit` with the same `(files, message, author, rig)`. `editsig.note_rig_write` stays. The dirt-ledger note for the canonical checkout (`split.py:840`) goes: nothing writes the checkout's tracked files any more. Its scratch-worktree body is deleted (step 10). |
| W2 `taskwrite.add_task_write` | `taskstore.commit` (it no longer touches the canonical index) |
| W3, W4 closes | `taskstore.close` (C4) |
| W5 project-map | the generator writes through `taskstore.commit(root, {"PROJECT-MAP.md": body}, "project map: regenerated", rig)` when the generated part changed. The `/mnt/mega/.tools/project-map` copy for rooms writes the ignored file in the worktree. |
| W6 newproject | first commit holds `.gitignore` with the two lines. `taskstore.init` makes an empty `refs/rig/tasks` with `docs/TASKS/.gitkeep`. |
| W8 operators | a batch (an independent review's report and 25 proposals) is `rig-taskstore put <project> <dir> -m "<one line>"`: one store commit, every file to `proposed/` through the readiness door for anything aimed at the queue. Or, with D2 = import, copy the files into the view. |
| W9 task-forge | writes into the view's `proposed/`, so D2 applies |

### C6. Mirrors, backup and publication

- **mirror-sync** carries `refs/rig/tasks`. Its hook filter (`mirror-sync:50`, `refs/(heads|tags)/`) and its
  `for-each-ref` list (`mirror-sync:89`) gain that one ref, as data next to `/etc/mirror-sync.conf`. The `/srv/git` mirror
  is then the store's backup. The "tree wins, overwritten tip kept under `refs/overwritten/`" rule applies unchanged.
- **A `pre-push` hook** that mirror-sync installs beside its reference-transaction hook refuses to push `refs/rig/*` to
  any remote except `mirror`. This guards against a `git push --mirror origin` that would publish tasks to GitHub.
- **free-llm itself** is not one of these projects. Its `docs/TASKS/` is the operator's record and follows the line's own
  rule: one commit per change or per batch. Out of scope.

---

## D. Which commits stay on the project branch (questions 2 and 3)

| Kind | Where | Subject |
|---|---|---|
| A room's merge (code) | base branch | the task's title, one line, ≤72 chars (`merge.policy.readable_subject` now cuts at 110), no trailer, no task id (the close commit in the store names the merge sha; the ledger names both) |
| An owner's or an agent's code change | base branch | one short line, no trailer (OPERATOR "Commit messages") |
| A task's "done" mark | store only (`file: <id> merged (<sha>), task moved to done/`) | - |
| Task create, edit, move, reject, assumptions, run whole | store | `task: ...` as today |
| scout plan, route/lane, `## Plan`, split stages, person marks, unpark, measured close | store (they are edits of task files) | `scout:`, `route:`, `split:` as today |
| Project map | store (`PROJECT-MAP.md`), view on disk and in each room tree | `project map: regenerated` |
| Room plans and notes | store, harvested (C3) | `task: <id> notes of room <cid8>` |
| Reviews the rig or an operator writes about the project for its tasks, and the evidence they cite (screenshots, measurements) | store, `docs/TASKS/evidence/<date>-<name>/` (D3) | one line |
| Documentation of the code for its users or maintainers (README, MIGRATION, an architecture decision the owner wants published) | base branch | one line |

The test for a document: is it about the code, for whoever uses or maintains it (it goes on the branch), or is it about
the rig's work on the code (it goes in the store)? Today kontrl's `docs/research/2026-10-23-review-shots/` is task
evidence. Some of its other 70 research files are older project analysis. Moving existing files is D3.

Room WIP commits (`робота агента: ...`) are the second parent of a `--no-ff` merge. The merge subject becomes short (C4),
but the WIP subjects stay in the full history. Squash merges would remove them. That is D4, with its own design, because
`taskdone`'s `BRANCH:merged` (OWN), `merge.heirok` and attempt tags rely on ancestry. `mergetruth` already finds a squash
by patch id (`MERGED:same`), and by the close commit's sha once C4 is in.

---

## E. Migration (question 4): every reader, and the one owner

`taskfile` owns `TASKS_REF`, `STORE_PATHS`, `in_store`, `tasks_rev` and the place rules. `taskstore` is the only writer.
Below, each reader is placed in one of four groups. Counts are of live code files; `rig/.*` patch scripts are history and
are not counted.

**G2 - read task files through git on the base: change the revision to `taskfile.tasks_rev(root)` (11 files).**
1. `common/taskdone.task_probe_script`: `has`, `closes` and the `gone` log. `BRANCH:merged` still reads `$BASE`. Every
   start, resume, heir and fix-round gate goes through `git.task_done_state`.
2. `common/mergetruth` `MERGED:task`: the close commit, now in the store, plus the ancestor check on the named sha.
3. `common/taskfile._first_commit / open_at_close`: `git log` of the store.
4. `state/inputs._on_base / _reopened`: `ls-tree` and `log` of the store tip, memo keyed by the store sha.
5. `gate/check._task_file_body`: `git show`.
6. `review/static._bundle_task_file_text`: `git show`.
7. `merge/policy._carry_names / _carry_probe`: `git grep` / `cat-file`.
8. `panel/throughput`: the `--grep "task moved to done/"` read covers `--all`, which includes `refs/rig/`. `in_base` becomes
   "the named merge sha is in the base".
9. `audit/taskfacts`: "did the branch change its task file". This becomes "did the room's tree change it": the view copy in
   the worktree against the store.
10. `merge/leftovers` (`merge-crosscheck --leftovers`): through `taskdone`.
11. `host-scripts/overseer_facts.py:129,166`: "task file commits" become `git log` of `refs/rig/tasks` per project.

**G3 - write: route through `taskstore` (13 files).** W1-W9 above:
- `split.py`, `scout.py`
- `dispatcher/scouting.py`
- `panel/taskedit.py`, `panel/taskfile.py`, `panel/improvefile.py`, `panel/taskwrite.py`, `panel/taskclose.py`
- `merge/finish.py`, `merge/conflicts.py`
- `common/newproject.py`
- `host-scripts/project-map`
- `host-scripts/task-forge`

**G1 - read the files on disk: unchanged, because the view keeps the paths (about 35 files).**
- `common/taskfile.task_place`, `parent_in_done`, `evidence_paths`, `open_stages_of`, `umbrella_stages`
- `admission`, `handover`, `roomplan`
- `panel/`: `brief`, `dash_tables`, `dispatching`, `pageactions`, `proposed`, `rungates`, `roomadmission`, `taskdetail`,
  `taskedit.read_form/where`, `taskrelations`, `worktrees`
- `dispatcher/`: `branches`, `eligibility`, `laneread`, `picking`, `rooms`, `taskstate`
- `common/`: `cause`, `dispatchnudge`, `editsig`, `parked`, `parkclose`, `places`, `stageclose`, `taskready`
- `audit/`: `finished`, `migrate`, `stranded`
- `state/inputs._project_entry`
- `host-scripts/`: `rig-autodispatch`, `model-outcomes`, `rig-stale-holds`
- `rig/mcp/rig_ops.py`, which goes through the panel for projects; its `_PROPOSAL_DIRS` is the rig repo's own and is out of scope

They read the view. Their one assumption, that the folder is the truth for pages, is the same as today's working tree.

**Path rules and prompts that name store paths: fold into `taskfile.STORE_PATHS` / `PLAN_DIR` (about 12 places).**
- `merge/finish.GENERATED_PATHS_DEFAULT`, `merge/policy._CRLF_ALLOWLISTED_UNTRACKED`, `git.HYGIENE_TASK_AWARE`
  (all `PROJECT-MAP.md`; with the file ignored they are no longer needed, and are deleted in step 10)
- `gate/rounds.own_doc`, `gate/hygiene` plan file
- `common/prompts.PLAN_DIR` and its i18n texts and skills
- the three canvas deny-* hooks and `hooks-dispatch.py:81`
- `panel/worktrees` preflight ("has no docs/TASKS/")
- `taskedit.FOLDER` (a second copy of `PLACE_FOLDERS`, an F7 leftover, folded)

**Tests:** 101 files under `tests/` mention `docs/TASKS`. Fixtures that build a tree on disk keep working. Fixtures that
commit task files to a fixture repo's HEAD and expect a commit there change with their writer (step 6). A new ratchet test,
`tests/test_task_store_owner.py`, fails when a file outside `taskfile` and `taskstore` uses one of these:
- `$BASE:docs/TASKS`, `"$BASE":docs/TASKS`, `ls-tree ... docs/TASKS`;
- `git commit`, `merge --ff-only` or `git mv` with a `docs/TASKS` or `PROJECT-MAP.md` path.

The existing data in each project:
- **Replay.** `rig-taskstore replay <project>` builds the ref from
  `git rev-list --first-parent --reverse <base> -- docs/TASKS PROJECT-MAP.md docs/plans` (plus room plans matched to task ids).
  For each commit it builds a tree of the store paths with `mktree`, from the commit's own subtrees, and writes
  `commit-tree` with the original author, dates and subject and a body line `base <sha12>`.
- **Why the history is kept.** First-parent history keeps "when did this file reach the base" exact, and that is what
  `open_at_close` and `_reopened` ask.
- **Why one import commit is not enough.** It would put every file in the same commit. `open_at_close` would then answer
  True for every follow-up, and `parent_in_done` would hold every open "Improvements after <task>" task as obsolete.
- **Check.** The tree of the store tip equals `<base>:docs/TASKS`, compared by sha, for every project.

---

## F. Steps (question 6): each small, shippable, tested

Tests run on CT 109 slots (`rig/slot-test`), never locally. Each step is one commit on the line.

1. **The store module, inert.**
   - What: `common/taskstore.py` (commit, update with CAS retry, read, materialise, sync, harvest, script forms) and
     `taskfile.TASKS_REF/STORE_PATHS/in_store/tasks_rev`. The CLI `rig-taskstore {init,replay,status,log,put,sync,cutover}`.
     Nothing calls any of it yet.
   - Tests (`tests/test_taskstore.py`, against a temporary repo):
     - a commit leaves HEAD, the index and the working tree byte-equal;
     - two writers race and one retries;
     - the same-path loser is refused;
     - a stale lock is cleared by age;
     - materialise and sync restore a deleted and an emptied view file;
     - the script form gives the same tree as the Python form.
2. **Mirror and publication guard.**
   - What: mirror-sync pushes `refs/rig/tasks`; a pre-push hook refuses `refs/rig/*` to anything but `mirror`.
   - Tests: the existing mirror-sync tests plus one ref outside heads and tags. A `push --mirror` to a fake origin is refused.
3. **Replay and shadow.**
   - What: replay all 7 projects (dry run first, it prints the commit count and the final tree sha). Then
     `rig-taskstore replay --incremental` runs on each `rig-state` build until cut-over, appending what the base gained,
     and the shadow log records the tree comparison (`shadow: store != base` lines).
   - Tests: `open_at_close` gives the same answer from the store and from the base for every open task with a `parent:`,
     on a fixture with a follow-up made after its parent closed.
   - Live proof: one day of equal trees.
4. **Readers through `tasks_rev` (G2, 11 files).**
   - What: behaviour does not change while no project is cut over, because `tasks_rev` gives the base. The
     `tests/test_task_store_owner.py` ratchet goes in here.
   - Tests: each G2 reader against a fixture where the store and the base differ, so it is proven to read the one
     `tasks_rev` names.
5. **The merge strips store paths and harvests.**
   - What: C4's strip and conflict rule, the harvest, `PLAN_DIR` to `docs/TASKS/plans` with its texts. Active only for
     a cut-over project (`tasks_rev` says so).
   - Tests (tier 2): a branch cut before the cut-over that edited its task file merges without conflict, its edit is in
     the store, and the base has no `docs/TASKS`.
6. **Writers through the store (G3).**
   - What: `commit_files`, `taskwrite`, the closes, project-map and newproject call `taskstore`, which picks the store
     for cut-over projects and the old path otherwise. The panel's "has uncommitted edits" refusal becomes "changed
     meanwhile".
   - Tests: the panel controls tests (`tests/test_panel_project_task_controls_2026_10_19.py`,
     `tests/tier2/test_panel_controls_api.py`, `tests/tier2/test_proposed_api.py`) run against a cut-over fixture
     project: a queue move is one store commit, and the base's head does not move.
7. **Room trees and hooks.**
   - What: materialise at room start (C3), the outcome-step harvest, the deny-* hooks closing the canonical view to rooms.
   - Tests: the hook tests, and a dispatch tier-2 test where the room's tree has the task file and the evidence, and
     `git status` is clean.
8. **Cut-over, one project at a time.** Pilot: vue-edit-form-inputs (4 task branches open on 2026-10-23 must merge or end first, or ride on step 5).
   Then vue-block-builder, php-foundation, @foundation, vicus, kontrl, and pie-js last (152 task files, base `future`).
   For each:
   - pause the project (indefinite hold);
   - run the last incremental replay;
   - commit in the canonical tree: `git rm -r -q --cached` the store paths and `.gitignore` +2 lines, one commit
     `tasks leave the branch`. The files stay on disk as the view;
   - `tasks_rev` switches by data (`tasks.store_projects`, a list in the settings registry);
   - `sync`, then a dispatcher dry pass with an unchanged verdict map (`last.json` `verdicts` before and after);
   - release the pause.

   On the owner's PC: `git rm -r -q --cached docs/TASKS PROJECT-MAP.md` before pulling. Otherwise the pull deletes the PC
   copies, MEGA deletes the view on the server, and sync restores it within a pass. That is harmless but noisy.
9. **Drift guard and audit.**
   - What: the outside-edit policy (D2). A nightly `rig-taskstore audit` lists commits on each base since its cut-over
     that touch a store path or carry an attribution trailer. Exit 1 is a failed unit that tells the owner once
     (`rig-failed-units`).
   - Tests: a MEGA revert of an older blob is restored, not imported (its blob is in the path's history); an emptied file
     is restored.
10. **Delete what was replaced.**
    - What:
      - the scratch-worktree and ff-only body of `commit_files`;
      - `taskclose.move_task_file_committed`'s git half and `finish._task_close_move_commands`;
      - the `PROJECT-MAP.md` allow-lists;
      - the dirt-ledger notes for task writes;
      - the base fallback in `tasks_rev` and `--incremental` replay.
    - Docs: OPERATOR.md gets the rule (where tasks live, how an operator files a batch) in the same turn; the
      `rig-task-writing` skill says the same in one line.
11. **Rewrite vue-edit-form-inputs and vue-block-builder** (section H).

Steps 1-4 change no behaviour, and 1-7 change nothing for a project that has not been cut over. Step 8 is reversible until
step 10: revert the cut-over commit, take the project out of `tasks.store_projects`, and replay the store's tip tree back
into `docs/TASKS` as one commit.

---

## G. Owner decisions

- **D1. The ref's name.** Recommended: `refs/rig/tasks`, not a branch, so GitHub and `push --all` never see it.
  Alternative: `refs/heads/rig/tasks`, which is browsable as a branch but is published by `push --all`.
- **D2. An edit of the view made outside the rig** (the PC via MEGA, an operator's `cp`, a stray write).
  - Recommended: **import through the store's door, with guards.** An empty, unparsable or deleted file is restored. A
    file whose blob is an older version of the same path is a MEGA revert and is restored. A new or changed file outside
    the queue folder is committed as author `outside`. A file that lands in the queue folder must pass `taskready`; if it
    is refused, it is committed into `proposed/` instead. Each import is logged once.
  - Alternative: a read-only view. Every outside edit is restored and set aside, and edits go only through the panel or
    the MCP.
- **D3. Rig-written reviews and evidence.** Recommended: in the store under `docs/TASKS/evidence/<date>-<name>/` from the
  cut-over on. Existing `docs/research` in projects stays unless the rewrite moves it; that is per project.
- **D4. Squash room merges** (one commit per task on the base). Recommended later, with its own design, after step 10.
- **D5. Rewrite scope.** These two repos now. Should the rewrite also flatten room merges to their first parent, so the
  WIP commits go (R2 below)?
- **D6. The project map.** Recommended: in the store, as above. Alternative: not kept at all, generated on disk only, with
  rooms' map notes dropped.

---

## H. The history rewrite (question 5)

**What must exist first, so the noise does not return.**
- Steps 1-10 are done for the project, so nothing writes a store path to the base.
- The step-9 audit has been clean for 7 days.
- The project has no room in flight (paused, all task branches merged or ended). A room branch cut from the old history
  has no common ancestor with the new one.

**How, on a clone on VM 105.**
1. Tag the old tip `archive/pre-rewrite` in the mirror (as free-llm's `archive/pre-squash`).
2. Run `git filter-repo --invert-paths --path docs/TASKS --path PROJECT-MAP.md --path-glob 'docs/plans/PLAN-<task ids>*'
   --prune-empty always`. Pruning empties drops 53/58 since 10-01 in vue-edit-form-inputs.
3. Rewrite the messages from `subjects.tsv`: old sha, new one-line subject. An agent drafts it, the owner approves it. It
   covers 18 code commits in vue-edit-form-inputs and 64 in vue-block-builder. All `Co-Authored-By:` and "Generated
   with" lines are removed by rule; nothing is shortened by guess.
4. **R2 option (D5).** Rebuild along first parents with `commit-tree`, so each room merge is one commit with the merge's
   tree and subject.
5. Save filter-repo's `commit-map` to the store as `docs/TASKS/evidence/<date>-history-rewrite/commit-map.txt`, so old
   shas cited in tasks, the ledger and goal records can be resolved.

**Landing.**
- In the canonical tree: `git fetch <clone> main`, `git update-ref refs/heads/main <new> <old>`, `git reset -q --mixed`.
  The working tree is unchanged except that it no longer tracks what is now the view.
- `mirror-sync` pushes: the tree wins, and the old tip is kept as `refs/overwritten/...`.
- GitHub (vue-edit-form-inputs only; vue-block-builder has no `origin`): `git push --force-with-lease origin main` is the
  owner's step.
- The store is untouched: its history was replayed from the old base in step 3 and does not depend on it.

**After.**
- `attempt/*` tags and `refs/rig/best/*` keep old commits alive in the repo and mirror. They are never pushed to GitHub.
  Delete the ones of done tasks if the size matters.
- `mergetruth` for old rooms answers by their task's place in the store (done), which every gate reads first.

---

## Risks

- **R1. A G2 reader missed at cut-over reads `$BASE:docs/TASKS` and finds the file gone.** `taskdone` would answer
  `TASKFILE:gone`, that is DONE, and stop every room of the project as "already done". This is the most dangerous failure.
  Guards: step 4 completes before any step 8, the ratchet test fails on a new base read, and the cut-over's dispatcher dry
  pass must give an unchanged verdict map.
- **R2. The store's history differs from the base's.** `open_at_close` and the re-open time would change answers. Guards:
  first-parent replay, and the step-3 equality and `open_at_close` comparison before any cut-over.
- **R3. Merge and close are no longer one advance.** C4: the holder rule (a) and the act phase already handle "merged,
  not closed". The shadow counter makes it visible.
- **R4. Branches cut before the cut-over that edited their task file.** The strip and conflict rule (step 5) ships
  before any cut-over and is tested on such a branch.
- **R5. MEGA.** The PC pull deletes the view once (step 8's PC note), and the store restores it. An old copy re-uploaded by
  MEGA is restored, not imported (D2's blob-history guard). The view gives MEGA nothing it does not already sync.
- **R6. The view and the ref disagree** (a crash between the two writes). The stamp and `sync` on every build repair it.
  Gates read the ref, so a stale view can mislead a page for one build at most, never a gate.
- **R7. NFS.** The lock of `update-ref` is a plain exclusive-create file. A dead writer's lock is cleared by age (30 min),
  as `index.lock` is today.
- **R8. Publication.** `refs/rig/*` goes out only with an explicit refspec or `--mirror`, and the pre-push hook refuses
  both for any remote but `mirror`.
- **R9. Habit.** Operators and agents used to `git commit` task files in the canonical tree. `.gitignore` makes
  `git add docs/TASKS` a no-op (it needs `-f`), and the nightly audit reports a forced one.
- **R10. Reviewers no longer see the task-file and plan diff in the room's change.** This is intended: it was noise. The
  review packet reads the task from the store, as `review/static` already reads it off the base.
- **R11. Cost.** A plumbing commit is a few git calls, without the 8-22 s worktree add per task move. The store adds one
  ref per project, and its objects are task texts (vue-edit-form-inputs `docs/TASKS` is 216 KB).
