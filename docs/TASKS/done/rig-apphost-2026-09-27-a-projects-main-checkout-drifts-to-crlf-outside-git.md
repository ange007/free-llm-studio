---
id: rig-apphost-2026-09-27-a-projects-main-checkout-drifts-to-crlf-outside-git
project: free-llm
source: owner
severity: important
evidence:
  - "2026-09-27, app host 192.168.1.247: `git -C .../components/vue-image-crop status --porcelain` shows
    `M ImageCropper.vue`; `git -C .../components/jQuery.myData status --porcelain` shows `M package.json`,
    `M .travis-ghpages-commit.sh`, `M .travis-release-commit.sh`, `?? PROJECT-MAP.md` - on `master`/`main`,
    not on any room's branch."
  - "Each diff is the whole file, every line touched (`package.json` 92 of 92 lines) - `od -c` on
    `package.json` confirms the working-tree bytes are CRLF (`{  \\r \\n     \"name\"...`) where the
    committed blob is LF. No `core.autocrlf`, no `.git/info/attributes`, no tracked `.gitattributes` on
    either repo's current branch (checked: global, system and per-repo git config are all unset) - so
    this is not a normalization view, the working tree bytes were actually rewritten to CRLF, uncommitted,
    without going through git at all."
  - "Both projects have their own 'fix CRLF drift' rooms in flight or recently finished (27f165cf
    kontrl-repo-35-crlf-drift, 964ba9db jqfsm-01-crlf-drift, and this task's own 726380ef/b93d37ef) - the
    drift recurs on the main checkout even where a room already added the `.gitattributes` fix on its own
    branch, because that branch is not merged yet and, more importantly, `.gitattributes` only changes how
    git treats line endings on checkout/commit - it does not stop whatever is writing CRLF into the
    working tree directly between checkouts."
  - "Blocks rig-bridge-2026-09-26-a-project-without-a-test-suite-can-never-merge's own proof step: that
    task's instructions require confirming the main tree clean before merging 726380ef and b93d37ef, and
    stopping without merging if it is not - both are dirty, so neither could be merged in that session
    even after the merge gate itself was fixed."
acceptance: "the source of the CRLF rewrite on 192.168.1.247's project checkouts (MEGA sync, a Windows-side
  editor or tool, sk-run's own container mounts, or a room writing into the canonical checkout instead of
  its own worktree - each is a plausible mechanism worth ruling in or out) is identified with evidence, not
  guessed. Once known: either the write path is fixed so a main checkout stays byte-for-byte what git
  committed between rooms, or - if the source cannot be stopped - a check runs before any merge that
  compares the main tree only against tracked content ignoring line-ending-only diffs, so a real
  uncommitted edit still blocks a merge and a CRLF rewrite alone does not. Proven by: leaving both
  checkouts clean for 24h without anyone touching them by hand and re-running `git status --porcelain`."
generated_by: owner
proposed_on: 2026-09-27
---

# A project's main checkout drifts to CRLF outside git

## Why it happened
Measured while proving the "no test suite" merge-gate fix (rig-bridge-2026-09-26): both projects queued
for a live merge (`726380ef` vue-image-crop, `b93d37ef` jQuery.myData) had their canonical, non-worktree
checkout on the app host reporting real, uncommitted changes - not on the branch being merged, on
`master`/`main` itself. Every changed file had every line touched, and a byte check confirmed the working
tree holds CRLF against an LF-committed blob. No git setting (autocrlf, attributesfile, a tracked
`.gitattributes`) explains it - something outside git is rewriting these files.

## What is not yet known
Which of these writes it (or something else entirely):
- The MEGA sync between the Windows side and this Linux host - `Domains tree is a WSL symlink` and CRLF
  drift are exactly the shape of problem that sync introduces.
- A room working in the *shared* canonical checkout rather than its own worktree (the panel already flags
  this distinction elsewhere - `own tree` vs `shared mirror`) - a room's own editor/agent could plausibly
  normalize line endings on save.
- sk-run's own container mounts (tool_mounts() in `devtools-stacks/app-host-scripts/sk-run`) - unlikely,
  since the mounts named there are read-only or into per-room trees, not the canonical checkout, but not
  ruled out.

## Out of scope for the task that found this
Fixing it. That task (rig-bridge-2026-09-26-a-project-without-a-test-suite-can-never-merge) only measures
the merge gate; it correctly stopped before merging either room once the main tree read dirty, per its own
instruction not to stash or force a merge past uncommitted changes it did not create.

## Outcome (2026-09-27)

### Root cause, with evidence

The write happens on the **Windows side**, not on the app host, and it is not a room writing into the
shared checkout, and not `sk-run`'s container mounts:

- `D:\Domains\components\vue-image-crop` and `D:\Domains\components\jQuery.myData` exist on the owner's
  Windows machine, at the same relative path MEGA syncs to the app host - but `git log` in each is a
  **completely unrelated history** (4 commits, "extract image-cropper into standalone in-tree package",
  vs. the rig's own task-branch/squash-merge history on the app host; `767815d v0.5.0` cloned straight
  from GitHub for jQuery.myData). Two independent repos sharing a path, not two clones of one - matching
  this project's own note on git mirrors having no common ancestor.
- `git -C D:\Domains\components\vue-image-crop config -l --show-origin` shows
  `core.autocrlf=true` from `C:/Users/ExpoPlatform/AppData/Local/Programs/Git/etc/gitconfig` - the
  machine-wide Git-for-Windows install config, not a per-repo setting (the app host's own git config was
  already checked clean in the original evidence above).
- On 2026-09-27, `ImageCropper.vue` (vue-image-crop) and `package.json` /
  `.travis-ghpages-commit.sh` / `.travis-release-commit.sh` (jQuery.myData) all show `git diff
  --ignore-cr-at-eol` empty on the Windows checkout too, at mtimes 00:20:14 and 00:20:27-13 seconds
  apart, across two unrelated projects' unrelated files. A `.gitattributes` (`* text=auto eol=lf`,
  identical content in both, matching what each project's crlf-drift room had just merged into `main`/
  `master` on the app host hours earlier) appeared untracked at the same moment in both. One write
  landing in two unrelated projects at the same moment points at the sync layer picking up a change,
  not at anyone editing two unrelated files by hand thirteen seconds apart.
- MEGA syncs the plain working-tree bytes (not `.git`) between the Windows path and the app host's -
  confirmed by `.megaignore`/`.debris` artifacts at the root of both trees. The Windows-side git history
  being unrelated to the app host's own is exactly why a `git` operation there (which writes CRLF under
  `autocrlf=true`) never shows up as a git action on the app host: from that side it looks like exactly
  what the original evidence described - bytes rewritten to CRLF "without going through git at all".
- Ruled out: `sk-run`'s `tool_mounts()` only names read-only mounts and per-room worktree paths, never
  the canonical checkout - confirmed by reading the function, not just by absence of evidence.
- A fourth pattern found while surveying (kontrl: `docs/TASKS/kontrl-repo-35-crlf-drift.md` deleted,
  `docs/TASKS/done/kontrl-repo-35-crlf-drift.md` untracked, byte-identical, no CRLF involved) looked
  similar but is not this bug - `git diff --ignore-cr-at-eol` over that repo is **not** empty (a tracked
  delete is a real diff no CR flag suppresses), and it is a second occurrence of an already-stashed
  "moved task file, never `git mv`'d" pattern. Filed separately as
  `rig-repo-2026-09-27-kontrls-moved-task-file-keeps-un-committing-itself`, not folded in here.

### Survey: how many checkouts have CR-only dirt right now

12 project checkouts found under `/opt/data/cloud/mega/Domains` on the app host (excluding 2
`.worktrees/*` per-room trees, which are expected to differ from the canonical checkout by design):
4 fully clean, 8 dirty. Of the 8 dirty: 0 were CR-only at measurement time (vue-image-crop and
jQuery.myData had already been hand-stashed by the owner before this task started: `stash@{0}` in each,
"set aside 2026-09-27: CR-only drift (content diff empty) blocked the merge of ..." - left in place, not
dropped), 1 was the kontrl moved-task-file shape above, and the remaining 7 were genuine in-progress work
on their own branches (unrelated to this task).

### Fix chosen: the source is not stopped, the merge gate is made to see past it

Stopping the write outright would mean either changing a machine-wide Windows git setting the owner's
other repositories may depend on, or carving MEGA's sync scope around every project's working tree -
both bigger and riskier than this task's own reach, and outside this rig's control (the Windows machine
is the owner's, not provisioned by this rig). Per the acceptance's own second branch: a check now runs
before every merge.

`devtools-stacks/oh-telegram/bridge.py` (`/opt/stacks/oh-telegram/bridge.py` live, single-file bind
mount into the `oh-telegram` container) - `git_finish_branch()`'s dirty-tree check, found near the text
"має незакомічені зміни" (in `merge_unblock()`, which formats it for the panel):

- previously: `git status --porcelain | head -5` - truncated at 5 lines (a 6th dirty file was invisible
  to it) and refused on any output at all.
- now: reads the **full** `git status --porcelain`, plus `git diff --ignore-cr-at-eol` (worktree vs
  index) and `git diff --cached --ignore-cr-at-eol` (index vs HEAD). The new `crlf_only_dirt()` says a
  tree is safe only when every dirty line is a tracked plain "modified" (never add/delete/rename/copy)
  with both those diffs empty, or an allow-listed regenerated untracked file (`PROJECT-MAP.md`).
  When safe, `git checkout --` restores exactly the CR-drifted tracked paths, a fresh
  `git status --porcelain` proves the tree is actually clean afterward (falling back to a refusal if
  restoring did not fully clean it), the restored paths are logged, and folded into the merge result's
  own detail text (e.g. `81a75ac (crlf-only відновлено: ImageCropper.vue)`).
- a real content change, an add, a delete, a rename, or an unlisted untracked file still refuses exactly
  as before - unchanged behavior on that path, only the false-positive CR-only refusal is removed.

Patch: `rig/.a-crlf-only-tree-refuses-a-mergeable-project.py` (idempotent, exact anchors, `ast.parse`,
`.bak-crlfonlydirt`, post-install asserts). Installed live on devtools (192.168.1.232, where
`/opt/stacks/oh-telegram` lives) 2026-09-27; `oh-telegram` container restarted and confirmed listening
(`слухаю порт 8099`) with no import/crash errors afterward.

### md5s

- live `/opt/stacks/oh-telegram/bridge.py` before patching: `99ab5b38b3adadec40c39d2d055f1846`
- repo copy `devtools-stacks/oh-telegram/bridge.py` (this commit's parent): `99ab5b38b3adadec40c39d2d055f1846`
  (checked equal before installing, per this task's patch discipline - they matched, so it was safe to
  proceed)
- live file after installing: `6faebbbb9533bfda12d0324691a575b0`
- repo copy after copying the live file back: `6faebbbb9533bfda12d0324691a575b0` (parity confirmed)

### Proof

1. `crlf_only_dirt()` extracted verbatim (via `ast`, from the installed source, not reimplemented) and
   run standalone against 10 cases: clean tree; the measured single-file shape; the measured
   multi-file shape (jQuery.myData's three files); CR-drift plus the allow-listed untracked file;
   only the allow-listed untracked file; a real (unstaged) content change; a real *staged* content
   change; an unlisted untracked file; a deleted tracked file (kontrl's shape); an added tracked file.
   All 10 passed - every "real edit" shape refuses, every CR-only shape passes.
2. End-to-end reproduction in a scratch git repo on the devtools host (not a real project,
   `/tmp/crlf-proof-repo`, `core.autocrlf` confirmed unset both locally and globally there, matching the
   app host's own environment): committed a file, rewrote it to CRLF on disk exactly like the measured
   drift, and confirmed `git status --porcelain` shows ` M file.txt`, both `git diff --ignore-cr-at-eol`
   and `git diff --cached --ignore-cr-at-eol` exit 0 (empty), `git checkout -- file.txt` followed by
   `git status --porcelain` leaves only the allow-listed untracked `PROJECT-MAP.md` behind, and a
   genuine content edit on the same file makes `git diff --ignore-cr-at-eol` exit 1 (non-empty) - the
   real-edit case that must still refuse, does.

### What is left

- The acceptance's literal proof clause ("leaving both checkouts clean for 24h ... and re-running `git
  status --porcelain`") was written for the *first* branch of the acceptance (the write path stopped).
  This outcome took the *second*, explicitly-offered branch (source not stopped, merge gate tolerant
  instead) - proven the way this task's own delegated instructions specified for that branch: a scratch
  reproduction showing the check passes CR-only dirt and still refuses a real edit (above), not a passive
  24-hour observation. `vue-image-crop` and `jQuery.myData` were confirmed clean at measurement time
  (their stashes still in place, not dropped) but were not watched for a full 24 hours under this task.
- Filed as separate follow-up tasks rather than folded in here (each is either out of this task's
  measured scope, or explicitly named as a follow-up rather than a same-change fix by the task's own
  instructions):
  - `rig-repo-2026-09-27-three-projects-have-no-gitattributes-line-ending-policy` - free-llm-core,
    components/poster-gen and components/pie-js have no `.gitattributes` at all.
  - `rig-bridge-2026-09-27-a-conflict-proposal-still-truncates-dirty-status-at-five-lines` -
    `apply_conflict_patch()` in the same file has the identical `head -5`, no-CR-tolerance shape, not
    touched by this task's own scope.
  - `rig-repo-2026-09-27-kontrls-moved-task-file-keeps-un-committing-itself` - a real, recurring,
    non-CRLF bug found while surveying.
- Stopping the write at its actual source (the owner's Windows machine's `core.autocrlf`, or MEGA's sync
  scope) remains open; nothing here changes either.
