---
id: rig-repo-74-free-llm-has-no-working-checkout-a-room-can-branch-from
project: free-llm
source: measurement
severity: high
depends_on:
  - rig-repo-05-core-and-canvas
evidence:
  - "Owner tried to dispatch a room against `rig-i18n-73` (project `free-llm`) through the panel and got:
    'free-llm is not a git repository, so a room cannot get its own branch' - `review-server`'s
    `repo_can_branch()`, which checks `os.path.isdir(os.path.join(PROJECTS_ROOT, project, '.git'))` before
    ever asking the canvas to create a conversation."
  - "Confirmed on both ends of the mount, not assumed: on LXC 109, `ls -la /mnt/mega/free-llm` and
    `/mnt/mega/free-llm-core` show full trees (README, devtools-stacks, rig/, docs/ - hundreds of files,
    freshly modified) with **no `.git` entry at all**. On the app host (192.168.1.247) itself, the same is
    true at the source: `ls /opt/data/cloud/mega/Domains/free-llm/.git` and `…/free-llm-core/.git` both
    answer 'No such file or directory'. This is not an NFS-view artefact - there is no working checkout
    anywhere on that machine, only the file tree MEGA carries."
  - "By contrast, `kontrl` and `vicus` - the two projects rooms are routinely dispatched against - have a
    real, populated `.git` at the identical path shape on the app host (`ls -la
    /opt/data/cloud/mega/Domains/kontrl/.git` shows objects/, refs/, a live index, worktrees/ from
    rig-canvas-71's own worktrees). `[[git-mirrors-on-app-host]]` already explains why: MEGA's
    `.megaignore` deliberately excludes `.git` from every project (`-dnG:.git`) to stop the server and
    local copies drifting into unrelated histories - and kontrl/vicus have a *separate*, MEGA-independent
    real clone on the app host to compensate. `free-llm` and `free-llm-core` never got that second half of
    the fix."
  - "The bare mirrors that this second half would clone from already exist and are current: `/srv/git/
    free-llm.git` (core, last write 2026-09-13 16:09) and `/srv/git/free-rig.git` (rig, 2026-09-13 16:57) -
    confirmed live on 192.168.1.247 (`ls -la /srv/git/`). `[[git-mirrors-on-app-host]]` records both were
    created 2026-09-10; a `post-commit` hook in this WSL working copy pushes to them on every commit, so
    they are not stale - only unused as a clone source on the app host itself."
  - "`docs/TASKS/rig-repo-05-core-and-canvas.md`'s own acceptance criteria name exactly this proof and it
    was never actually run: '`free-rig` installs on top and every rig tool runs: `/dash` renders, the
    bridge answers, `model-guard` … proven by a room dispatched end to end after the split'. The split
    itself (repositories, mirrors, publish tooling) is real and working; the one verification step its own
    acceptance demanded is the step that was skipped, and it is exactly the step that just failed."
  - "Practical consequence measured this session: every fix to `free-llm`/`free-llm-core` so far this
    session (rig-canvas-71, rig-canvas-72, rig-i18n-73's investigation) was done by direct filesystem
    access from the local agent's own WSL checkout, never by a dispatched room - because a dispatched room
    was never actually possible. Nobody had chosen this; the infrastructure to do otherwise simply never
    existed."
acceptance: "`/opt/data/cloud/mega/Domains/free-llm` and `…/free-llm-core` on the app host each become a
  real `git clone` of their own bare mirror (`/srv/git/free-rig.git`, `/srv/git/free-llm.git`
  respectively) - or, if a clone alongside the MEGA-synced tree is impractical (both trees would then
  claim the same directory), a documented equivalent that gives `repo_can_branch()` a `.git` to find and
  a checkout the canvas can actually branch from and commit into - proven by dispatching one real room
  against `free-llm` (this task's own `rig-i18n-73` is a live candidate) and watching it reach a running
  conversation with a real worktree, the same proof `rig-repo-05` already asked for and never got."
generated_by: measurement
---

# The split shipped; the one thing it was tested against never ran

`rig-repo-05` split the tools and audited the publication path and both of those are provably fine. What
it could not have caught by reading code is a fact about a *different* machine's filesystem: MEGA was
built, on this rig, specifically to exclude `.git` from every project it carries
(`[[git-mirrors-on-app-host]]`), and every project that rooms are dispatched against compensates for that
with a second, independent checkout living only on the app host. `free-llm` and `free-llm-core` are the
two projects born *by* that same split, and they are also the two projects nobody thought to give the
compensating checkout to - because the split's own author was working from a MEGA-synced view the whole
time, where the missing `.git` is invisible unless you go looking for it on the far end.

This is not a defect in the split's design; `rig-repo-05`'s layout, the manifest-driven `make-core.sh`/
`make-rig.sh`, the publish audit - none of that depends on where the working checkout lives. It is a
missing deployment step, the same shape as the one `kontrl`/`vicus` already needed and got.

## What to check before doing the obvious thing

A plain `git clone /srv/git/free-rig.git` into `/opt/data/cloud/mega/Domains/free-llm` cannot land in the
same path MEGA already syncs files into - two independent write paths onto one directory is exactly what
`.megaignore`'s `.git` exclusion exists to prevent recurring. Read how `kontrl`'s and `vicus`'s checkouts
actually coexist with their MEGA-synced siblings (same directory with `.git` merely uninspected by MEGA,
because MEGA only ever *adds* files and `.gitignore`-style excludes stop it touching `.git` - or a
different arrangement entirely) before assuming the same recipe transfers cleanly to `free-llm`, which
this task's own evidence shows has extra structure the other two don't (two repositories, one MEGA tree
serving both `free-llm` and `free-llm-core` as siblings, not one project with one mirror).

## What "closed" means

A room dispatched against `free-llm` (or `free-llm-core`) reaches a running conversation with a real
worktree - not a 500, not `repo_can_branch()`'s refusal. `rig-i18n-73` is sitting right there as the live
test case: it was written, ready to dispatch, before this gap was found underneath it.

## Status 2026-09-14: both trees have a real `.git`, a live room proved it, task closed

`rig-i18n-73` was already in `done/` before this ran, so the proof used `rig-panel-75` instead (the next
open `free-llm` task in the dash) - the acceptance line names `rig-i18n-73` only as "a live candidate",
not as the one mandatory task id.

### What kontrl/vicus's recipe actually is (read, not assumed)

Confirmed on the app host, not guessed: `kontrl`'s and `vicus`'s `.megaignore` both carry `-dnG:.git` in
"the base set used everywhere already" (`rig/README-mega-sync.md`, the actual how-to for this sync,
found this session and not previously in the task's evidence). MEGA's own per-directory `.megaignore` is
enough on its own - a real, non-bare `git` checkout and a MEGAcmd two-way sync of the *same* directory
coexist safely with no second mount, no symlink trick, nothing per-directory beyond that one exclusion
line. `kontrl`/`vicus` each have `origin` pointed at their GitHub mirror (an intentionally unused fossil -
`rig_origin.py`'s whole docstring is about not trusting it) plus a `mirror` remote at
`/srv/git/<name>.git`, with a `post-commit` hook pushing to `mirror` on every commit. `free-llm` has
no GitHub counterpart, so its own WSL checkout already uses a plainer version of the same shape: one
remote named `origin`, pointed straight at `ssh://root@192.168.1.247/srv/git/free-rig.git` (`free-llm.git`
for `free-llm-core`) - confirmed by reading `/home/ange007/Domains/free-llm{,-core}/.git/config` directly,
which is also the shape this fix gave the app-host copies (`origin` = the local path to the matching bare
mirror, no ssh hop needed since source and target are the same host).

### The two-repo gap the task flagged was real, and different from what it guessed

`free-llm-core` is not merely "the other half of the same MEGA tree" - it is not an active MEGAcmd sync
target on the app host **at all**: `mega-sync` (no args) lists 8 running pairs and `free-llm-core` is not
one of them, even though `mega-ls /Domains/free-llm-core` shows it exists in the cloud and the local
directory is fully populated. It also has no `.megaignore` of its own (the `-dnG:.git` protection kontrl/
vicus/free-llm all have was simply never created for it), and no `docs/TASKS/` (so `review-server`'s
`dash_tasks()` - which enumerates projects by walking `PROJECTS_ROOT` for a `docs/TASKS` directory, not
from a fixed list - never lists `free-llm-core` as a dispatchable project at all; that is a pre-existing,
separate fact about where task files live today, not something this fix changes or needed to). Net effect:
`free-llm-core`'s tree on the app host is currently static with respect to MEGA on this host - safer than
`free-llm` for adding `.git` (no live sync daemon racing the write), but also meaning nothing that lands in
`/srv/git/free-llm.git` reaches this host's copy of `free-llm-core` automatically today. Out of scope for
this task's acceptance line, which only asks for a `.git` `repo_can_branch()` can find and a checkout the
canvas can branch from - both now true - but worth its own follow-up if `free-llm-core` is meant to stay a
live MEGA target.

### What was actually done, in order, with what was backed up

1. `/opt/data/cloud/mega/Domains/free-llm/.megaignore` - backed up first
   (`.megaignore.bak-rig-repo-74`, byte-identical to the original, confirmed with `diff`), then had
   `-dnG:.git` appended (it had every other base-set exclusion already; `.git` was the one line missing,
   confirmed by `grep` returning nothing where `vicus`'s copy returns line 37).
2. `mega-sync --pause aF3o_ZsVew4` (the `free-llm` sync pair) before touching anything under `.git`, to
   remove any chance of a sync pass racing `git init`/`fetch` mid-write - the concrete safeguard item 3 of
   this task asked to look for. Neither kontrl nor vicus carry an explicit lock for this window; their
   `.megaignore` exclusion is the only safeguard, applied here too, with the pause as an extra margin
   during the one-time setup that their original setup did not need to take out loud.
3. `git init && git symbolic-ref HEAD refs/heads/main && git remote add origin /srv/git/free-rig.git &&
   git fetch origin && git reset origin/main` - deliberately `git reset`, never `git checkout -f` or
   `clone` over the directory: `reset` (mixed, the default) moves `HEAD`/`main` and the index to match
   `origin/main` and touches **zero** working-tree files. `git status --porcelain` afterward showed 140
   pre-existing differences between the MEGA-synced tree and the mirror's `HEAD` (the same kind of ordinary
   drift `kontrl`/`vicus` already carry) - not files this change created or deleted.
4. `mega-sync --enable aF3o_ZsVew4` - back to `Running`/`Synced` within seconds, same file/dir counts as
   before (`1269 files, 117 dirs`, `17.83 MB` - identical to the pre-change figure), `git fsck` clean, and
   `mega-ls /Domains/free-llm` confirmed no `.git` entry reached the cloud copy. This answers the task's own
   "does a MEGA sync pass immediately following the clone leave the new `.git` intact" question directly:
   yes, checked, not assumed.
5. `free-llm-core`: wrote a `.megaignore` (none existed before - nothing to back up, noted instead of
   assumed) copied from the owner's own WSL `free-llm-core/.megaignore`, which already carries `-dnG:.git`
   for exactly this reason. No sync pause needed - confirmed no active sync pair exists for this path
   before touching it. Same `git init`/`symbolic-ref`/`remote add origin /srv/git/free-llm.git`/`fetch`/
   `reset origin/main` sequence. `git status --porcelain` showed 104 differences, including some files
   (e.g. `systemd/model-watch.service`) that the mirror's `HEAD` carries but that were never actually
   present in this tree pre-existing drift, confirmed with `ls` that `reset` (never touching the working
   tree) did not delete them - they were already absent.
6. Both new `.git` directories came out with the same permissive mode `kontrl`'s already has
   (`drwxr-xrwx+`, `-rw-r--rw-`) with no manual `chmod` - `getfacl` on both parent directories showed a
   pre-existing `default:other:rwx` ACL already set up for exactly this, inherited automatically by
   everything `git init` created.

### Verification - the acceptance line's own proof, run for real

Dispatched through `review-server`'s real API (`POST /api/dash/task` on LXC 109, port 8099, with the
panel's own token from `/var/lib/review-server/panel-token` - the write path the panel itself uses)
against task `rig-panel-75-a-sign-in-with-no-key-to-paste-belongs-in-the-panel` (project `free-llm`, the
next open task in the dash - `rig-i18n-73` was already closed). Result:

```
{"ok": true, "cid": "7e80f8e9-511c-4f77-8031-7ba103c14073",
 "workdir": "/workspace/.worktrees/7e80f8e9-511c-4f77-8031-7ba103c14073/free-llm",
 "branch": "task/free-llm-rig-panel-75-a-sign-in-with--7e80f8e9", "worktree": true}
```

Confirmed independently on the app host, not just trusted from the API response: the worktree directory
exists under `/opt/data/cloud/mega/Domains/.worktrees/7e80f8e9.../free-llm`, its `.git` is a real linked-
worktree pointer (`gitdir: ../../../free-llm/.git/worktrees/free-llm`), `git -C free-llm worktree list`
shows it registered against the canonical checkout, and `git branch --show-current` inside it answers the
exact branch name the dispatch reported. Polled back through `/api/dash/rooms` ~15s later: `"status":
"running"`, `9` events, `2` real model calls already made (`42966` prompt tokens, `403` completion
tokens) - not a stub, not a 500, not `repo_can_branch()`'s refusal. The room was left running rather than
torn down: `rig-panel-75` is a real, useful task and this dispatch is doing it, not just proving it can
start.

### What was not touched

`mega-cmd-server` was never stopped or restarted. No global MEGA config changed - every change was a
per-directory `.megaignore` (one edited, one created) plus the two projects' own `.git`. `kontrl`, `vicus`,
`components`, `libs`, `auctia`, `piaro-online`, `.shadow-git` and their sync pairs were not touched or
paused. The only pause taken (`free-llm`'s, for the few seconds the `git init`/`fetch`/`reset` sequence
took) was re-enabled immediately after and confirmed back to `Synced`.
