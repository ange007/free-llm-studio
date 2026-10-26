"""`rigcore.panel.taskclose` - closing a task from the panel: the owner's "close as done", the audit mark reset, a merged parent's
close, and the room verdict a card reads (`room_verdict`).

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). The task file moves from
`docs/TASKS` to `docs/TASKS/done` in a commit of its own, through a scratch checkout when the project tree is dirty. Review-server's
own globals are reached lazily through `_legacy_panel`, always inside a function body."""

import io
import os
import re
import shutil
import subprocess

from rigcore import outcome as _outcome
import rigcore.common.filestore as _fs
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.stageclose as _stageclose
import rigcore.common.taskfile as _taskfile
import rigcore.common.treelease as _treelease
import rigcore.panel.stores as _stores
import rigcore.panel.taskwrite as _taskwrite
from rigcore import _legacy_panel


def task_file_facts_raw_front_matter(project, task):
    """(dict of scalar front-matter fields, whole text) for one task file - the same shape
    rig-autodispatch's own `front_matter()` returns, read fresh here rather than through
    `task_file_facts()` (which only ever returns the five fields the review list's card needs, never
    `cleared_on`)."""
    return _taskfile.read_flat(os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS", task + ".md"))


def _task_close_scratch_checkout(project, task):
    """Where the scratch integration worktree for one task-file close lives: a rig-owned path under
    `PROJECTS_ROOT/.worktrees`, the same family room worktrees use (`<tree>/.worktrees/<id>/<project>`
    per the architecture doc) - never inside the project's own tracked tree, so it can never itself
    show up as dirt in `git status`. `<leaf>` is the project's last path segment (`tree_leaf()`'s own
    rule in bridge.py: a project name can hold a slash, e.g. `components/pie-js`)."""
    safe_task = re.sub(r"[^A-Za-z0-9_.-]", "_", str(task or ""))[:120] or "task"
    leaf = str(project or "").strip("/").rsplit("/", 1)[-1] or "project"
    return os.path.join(_legacy_panel.PROJECTS_ROOT, ".worktrees", "_taskclose-%s" % safe_task, leaf)


def _nearest_existing_ancestor(path):
    """The closest directory of `path` (possibly `path` itself) that actually exists - what a write
    into a not-yet-created directory really needs permission on, since git creates the missing levels
    itself (rig-bridge-2026-09-28-a-failed-fast-forward-leaves-half-a-merge-in-the-owners-tree,
    acceptance 1)."""
    while not os.path.isdir(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path


def _strip_outcome_stanza(data):
    """`data` (bytes) with any `## Outcome (rig, ...)` section, and everything after it, removed -
    lets `_identical_untracked_file()` treat two copies of a task file as the same content even when
    one carries a freshly-stamped Outcome section the other does not (a different date, a different
    sha - a leftover from an earlier attempt, or from before this feature existed, either way not a
    real difference in the task itself). rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-
    was-done: measured live the moment the section started being written - an untracked leftover with
    no such section stopped byte-matching the freshly-built `done/` blob, which now always has one."""
    # `render_outcome_section()` always separates its own text from whatever came before with a blank
    # line (its own leading `""` entry), so the boundary this strips at is "blank line, then the
    # marker" - stripping only from the marker itself would leave that blank line behind and never
    # equal a leftover that never had a section appended to it at all.
    marker = ("\n\n" + _outcome.OUTCOME_MARKER).encode("utf-8")
    idx = data.find(marker)
    return data if idx < 0 else data[:idx + 1]


def _identical_untracked_file(root, target_rel, ref, ref_rel=None):
    """True if `target_rel` exists on disk in `root`, is untracked there, and its bytes equal `ref`'s
    copy of `ref_rel` (`target_rel` itself when not given) - shared by both salvage points in
    `move_task_file_committed()` (rig-bridge-2026-09-28, acceptance 2: the pre-existing-file check
    below, comparing against the source's own current content; acceptance 3: after a failed ff-only,
    comparing against the integration commit it failed to reach) so a path counts as "the incoming
    content" the same way in both. Compared through git, not the raw working-tree bytes of `ref_rel`,
    so this never depends on `ref_rel` still being checked out anywhere."""
    ref_rel = target_rel if ref_rel is None else ref_rel
    path = os.path.join(root, *target_rel.split("/"))
    if not os.path.isfile(path):
        return False
    if _legacy_panel.git_ok_in(root, "ls-files", "--error-unmatch", target_rel, timeout=30):
        return False                                                # tracked - never "untracked"
    try:
        got = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root,
                              "show", "%s:%s" % (ref, ref_rel)],
                             capture_output=True, timeout=30)
    except Exception:                                                # noqa: BLE001
        return False
    if got.returncode != 0:
        return False
    on_disk = _fs.read_bytes(path)
    if on_disk is None:
        return False
    if got.stdout == on_disk:
        return True
    return _strip_outcome_stanza(got.stdout) == _strip_outcome_stanza(on_disk)


def _salvage_task_close_file(root, rel):
    """Move `rel` (already confirmed untracked and identical by `_identical_untracked_file`) aside
    into a per-project salvage directory instead of leaving it to block a task-file close (acceptance
    2) - the owner never asked for it to be deleted, only for it to stop looking like a conflict with
    work it never was. Returns the destination path, or "" if the move itself failed."""
    path = os.path.join(root, *rel.split("/"))
    salvage_dir = os.path.join(root, ".merge-salvage", "task-close")
    try:
        os.makedirs(salvage_dir, exist_ok=True)
        dest = os.path.join(salvage_dir, rel.replace("/", "__"))
        shutil.move(path, dest)
        return dest
    except OSError:
        return ""


# rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done: a task file moved to `done/`
# used to say nothing about how it got there - no merge sha, no test result, no review verdict, no
# room. `/api/dash/tasks` gave only a bare count, and the file itself carried whatever the room itself
# happened to append, in no common shape (checklists, "## Verification log", "## Outcome" with no
# date). `render_outcome_section()` (imported from `rigcore.outcome` as of step 31 - see the import
# block above) is the one place both `move_task_file_committed()` here and `bridge.py`'s own
# `git_finish_branch()`/`apply_conflict_patch()` build this text from, so a task closed by either path
# reads the same way.
OUTCOME_HEAD_RE = re.compile(r"^## Outcome \(rig, ([^)]*)\)\s*$", re.M)


def append_outcome_section(text, fields):
    """`text` (a task file's own content) with an Outcome section appended, unless one is already
    there - idempotent, so a second close (a retried commit, the backfill script re-run) never adds a
    second section. Keeps whatever the room itself wrote, verbatim, above it."""
    if _outcome.OUTCOME_MARKER in text:
        return text
    sep = "" if text.endswith("\n") else "\n"
    return text + sep + _outcome.render_outcome_section(fields)


def _merge_diffstat(root, merge_sha):
    """A `git diff --shortstat` one-liner for what a `--no-ff` merge commit `merge_sha` actually
    brought in - the first parent (the target branch before the merge) against the merge commit
    itself - or "" when `merge_sha` does not read back as a two-parent merge commit at all (a
    fast-forward, or a plain commit from `close_task_by_hand()`, which never calls this)."""
    parents = _legacy_panel.git_in(root, "rev-list", "--parents", "-1", merge_sha).split()
    if len(parents) < 3:
        return ""
    try:
        raw = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root,
                              "diff", "--shortstat", parents[1], merge_sha],
                             capture_output=True, text=True, timeout=60)
    except Exception:                                                # noqa: BLE001
        return ""
    return raw.stdout.strip()


def move_task_file_committed(project, task, message, name="owner", email="owner@panel", outcome=None, stages_merged=None):
    """`_move_task_file_committed_locked` (below: what it does and returns) inside the project's tree lease (design 2026-10-25, 4.3). A sync holding the
    lease is not waited for: (`""`, why) with the seconds left, and the task stays open for the next close."""
    try:
        with _treelease.held(os.path.join(_legacy_panel.PROJECTS_ROOT, project)):
            return _move_task_file_committed_locked(project, task, message, name, email, outcome, stages_merged)
    except _treelease.TreeBusy as busy:
        return "", str(busy)


def _move_task_file_committed_locked(project, task, message, name="owner", email="owner@panel", outcome=None, stages_merged=None):
    """Move `docs/TASKS/<task>.md` into `done/` **as a commit**, through a scratch integration
    worktree cut from the project's own current HEAD - never a bare filesystem rename in the owner's
    live main checkout, and never a commit made directly in it either.

    Ports bridge.py's `git_finish_branch()`/`apply_conflict_patch()` design ("design item 4",
    rig-bridge-writeup-2026-09-28) to review-server, which runs on the host directly rather than
    through the canvas sandbox, so it drives git with `subprocess` instead of `oh_post`: build the
    rename+commit away from the owner's tree, then advance the owner's tree with a plain
    `git merge --ff-only` - which itself refuses, named, if the move would overwrite a real
    uncommitted edit of the owner's (including the source file never having been committed at all, so
    the scratch worktree - cut from HEAD - never had it to `git mv` in the first place). A path that
    cannot land as a commit never moves the file.

    Measured 2026-09-28 (rig-panel/rig-bridge): the old plain `os.replace()` this replaces left
    `D docs/TASKS/<id>.md` / `?? docs/TASKS/done/<id>.md` uncommitted in the owner's own tree on
    pie-js-19, repo-35 (ts-16f) and jqfsm-01, alike - and that uncommitted move then blocked the
    *next* merge into the same project ("злиття торкається файлів, які ти змінив і не закомітив").

    rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done: `outcome`, when given, is a
    `render_outcome_section()` fields dict - its `## Outcome (rig, <date>)` section is appended to the
    file in the very same commit that moves it, right after `git mv` and before `git commit`, so a
    closed task never exists without one. `None` (the default) changes nothing: the move is exactly as
    plain as before.

    `stages_merged`, a list of stage ids, appends the note that all the task's stages merged (the parent-closes-with-its-last-stage
    rule, `rigcore.common.stageclose`). The parents this move completes - the closed task was their last open stage, and so up
    the chain - go in the same commit, each with that note.

    Returns (`done/`-relative path or `""`, why - `""` on success).
    """
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    # Forward-slash always: these are git pathspecs (and the `done/`-relative path handed back to the
    # caller), not OS filesystem paths - `os.path.join` would give back backslashes on Windows, which
    # git itself accepts on the command line but which then fail an exact-string comparison against
    # the repo-relative convention every other caller in this file uses (`"docs/TASKS/%s.md" % task`).
    source_rel = "docs/TASKS/%s.md" % task
    done_rel = "docs/TASKS/done/%s.md" % task
    if not os.path.isfile(os.path.join(root, *source_rel.split("/"))):
        return "", "no such open task file"
    if os.path.exists(os.path.join(root, *done_rel.split("/"))):
        # acceptance 2 (rig-bridge-2026-09-28): an untracked file already sitting at the destination
        # is not necessarily a real conflict - if its content is already what the move would write
        # (the source's own current content), it is a leftover, not the owner's work, and moving it
        # into a salvage directory lets the close proceed instead of refusing forever. A file that
        # differs, or is already tracked (really "closed earlier"), still refuses exactly as before.
        if _identical_untracked_file(root, done_rel, "HEAD", ref_rel=source_rel):
            salvaged = _salvage_task_close_file(root, done_rel)
            if not salvaged:
                return "", "already in done/ (untracked, identical - salvage failed)"
        else:
            return "", "already in done/"
    if not os.path.isdir(os.path.join(root, ".git")):
        return "", "%s is not a git repository" % project
    head = _legacy_panel.git_in(root, "rev-parse", "HEAD").strip()
    if not head:
        return "", "could not read HEAD"

    # acceptance 1: checked before any scratch worktree is even built - a directory this uid cannot
    # write into is refused by name, and nothing is touched. Measured on @foundation
    # (rig-bridge-2026-09-28): 15 directories were 0755, root-owned, while 109 writes over NFS as a
    # mapped uid, and a bare `git merge --ff-only` failed part-way through with `Permission denied`.
    write_probe = _nearest_existing_ancestor(os.path.dirname(os.path.join(root, *done_rel.split("/"))))
    if not os.access(write_probe, os.W_OK):
        return "", ("каталог без права запису: %s"
                    % (os.path.relpath(write_probe, root).replace(os.sep, "/") or "."))

    merge_checkout = _task_close_scratch_checkout(project, task)
    ident = ["-c", "user.name=" + name, "-c", "user.email=" + email]

    def _prune():
        # rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: NEVER a bare
        # `git worktree prune` here - that sweeps every registration in the whole project, and a
        # registration recorded under a different host's own path view (109's /mnt/mega, the app
        # host's /opt/data/cloud/mega/Domains, the canvas container's /workspace) reads as gone from
        # THIS process's view even while it is a live room's own worktree, still being written to.
        # `worktree remove --force <merge_checkout>` above already deregisters this scratch worktree's
        # own entry on its own - even when the directory is already gone (measured live on 109) - so
        # nothing here needs to touch any other project's entry at all.
        subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root,
                         "worktree", "remove", "--force", merge_checkout],
                       capture_output=True, text=True, timeout=60)

    _prune()
    added = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root,
                            "worktree", "add", "--detach", merge_checkout, head],
                           capture_output=True, text=True, timeout=90)
    if added.returncode != 0:
        return "", "integration worktree did not build: %s" % (added.stderr or "").strip()[:160]
    # `git mv` does not create the destination directory itself (measured: it fails "No such file or
    # directory" renaming into a `done/` that does not exist yet) - bridge.py's own move script always
    # `mkdir -p`s first, and this needs the same.
    os.makedirs(os.path.join(merge_checkout, "docs", "TASKS", "done"), exist_ok=True)
    mv = subprocess.run(["git", "-c", "safe.directory=" + merge_checkout, "-C", merge_checkout,
                         "mv", source_rel, done_rel],
                        capture_output=True, text=True, timeout=60)
    if mv.returncode != 0:
        _prune()
        return "", "git mv failed (source not committed?): %s" % (mv.stderr or "").strip()[:160]
    # the stages of this task still open in the tree: a parent closed whole leaves them pointless, so they go in the same commit
    tasks_in_checkout = os.path.join(merge_checkout, "docs", "TASKS")
    own_stages = _taskfile.open_stages_of(tasks_in_checkout, task)
    for stage in own_stages:
        stage_rel = "docs/TASKS/%s.md" % stage
        stage_done = "docs/TASKS/done/%s.md" % stage
        if os.path.exists(os.path.join(merge_checkout, *stage_done.split("/"))):
            continue
        if subprocess.run(["git", "-c", "safe.directory=" + merge_checkout, "-C", merge_checkout, "mv", stage_rel, stage_done],
                          capture_output=True, text=True, timeout=60).returncode != 0:
            continue                                  # best-effort: the parent's own move still lands
        stage_path = os.path.join(merge_checkout, *stage_done.split("/"))
        before = _fs.read_text(stage_path, None, None)
        if before is not None:
            try:
                _taskfile.write_task(stage_path, _taskfile.with_closed_note(before, task))
            except OSError:
                pass
        subprocess.run(["git", "-c", "safe.directory=" + merge_checkout, "-C", merge_checkout, "add", stage_done],
                       capture_output=True, text=True, timeout=30)
    # the parents this close completes (every stage of theirs now in done/), in the same commit, upward
    notes = [(task, stages_merged)] if stages_merged else []
    notes += _stageclose.finished_parents(tasks_in_checkout, [task] + own_stages)
    for parent, stage_ids in notes:
        parent_done = "docs/TASKS/done/%s.md" % parent
        if parent != task and subprocess.run(["git", "-c", "safe.directory=" + merge_checkout, "-C", merge_checkout, "mv",
                                              "docs/TASKS/%s.md" % parent, parent_done],
                                             capture_output=True, text=True, timeout=60).returncode != 0:
            continue                                  # best-effort: the task's own move still lands
        parent_path = os.path.join(merge_checkout, *parent_done.split("/"))
        before = _fs.read_text(parent_path, None, None)
        if before is not None:
            try:
                _taskfile.write_task(parent_path, _stageclose.with_stages_note(before, stage_ids))
            except OSError:
                pass
        subprocess.run(["git", "-c", "safe.directory=" + merge_checkout, "-C", merge_checkout, "add", parent_done],
                       capture_output=True, text=True, timeout=30)
    if outcome is not None:
        done_path = os.path.join(merge_checkout, "docs", "TASKS", "done", task + ".md")
        before = _fs.read_text(done_path, None, None)
        if before is not None:
            after = append_outcome_section(before, outcome)
            if after != before:
                try:
                    with io.open(done_path, "w", encoding="utf-8") as fh:
                        fh.write(after)
                    subprocess.run(["git", "-c", "safe.directory=" + merge_checkout, "-C", merge_checkout,
                                    "add", done_rel], capture_output=True, text=True, timeout=30)
                except OSError:
                    pass                              # best-effort: the move itself still lands
    commit = subprocess.run(["git", "-c", "safe.directory=" + merge_checkout, "-C", merge_checkout]
                            + ident + ["commit", "-q", "-m", message],
                           capture_output=True, text=True, timeout=60)
    if commit.returncode != 0:
        _prune()
        return "", "git commit failed: %s" % (commit.stderr or "").strip()[:160]
    final_sha = _legacy_panel.git_in(merge_checkout, "rev-parse", "HEAD").strip()
    _prune()
    if not final_sha:
        return "", "could not read the integration worktree's new head"

    ff = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root]
                        + ident + ["merge", "--ff-only", final_sha],
                       capture_output=True, text=True, timeout=90)
    if ff.returncode != 0:
        # acceptance 2, at the ff-only step itself: git may name `done_rel` here as "would be
        # overwritten" because an untracked file identical to what this same commit carries is
        # already sitting there (the check above only sees this *before* the scratch worktree
        # builds - a race with another process can still land one in between) - salvage it and
        # retry exactly once.
        if _identical_untracked_file(root, done_rel, final_sha):
            salvaged = _salvage_task_close_file(root, done_rel)
            if salvaged:
                ff = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root]
                                    + ident + ["merge", "--ff-only", final_sha],
                                   capture_output=True, text=True, timeout=90)
        if ff.returncode != 0:
            # acceptance 3: whatever this failed attempt had already written into `root` that is
            # still untracked there and byte-identical to `final_sha`'s own copy is removed, so the
            # next attempt sees the tree exactly as it was before this one ran.
            if _identical_untracked_file(root, done_rel, final_sha):
                try:
                    os.remove(os.path.join(root, *done_rel.split("/")))
                except OSError:
                    pass
            return "", ("advance refused (an owner edit overlaps the move, or the tree moved "
                        "meanwhile): %s" % (ff.stderr or ff.stdout or "").strip()[:200])
    return done_rel, ""


def close_finished_parents(apply=False, projects=None):
    """The one-shot sweep of the parents-close-with-their-last-stage rule (`rigcore.common.stageclose`): every open parent in
    every project whose stages are all in `done/`. Returns `[(project, parent, stage ids, result)]`; `result` is "would close"
    in a dry run (the default), "closed" or "already closed" (an earlier close of its stage took it up the chain) when applied,
    else why the project or the parent was left (a staged change in the canonical index, a refused advance). Each close is
    `move_task_file_committed()`, the same single path, so a parent's own parents follow in its commit. Idempotent."""
    rows = []
    for project in (projects if projects is not None else _stores.project_dirs(dirs_only=True)):
        root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
        tasks_dir = os.path.join(root, "docs", "TASKS")
        if not os.path.isdir(os.path.join(root, ".git")) or not os.path.isdir(tasks_dir):
            continue
        found = _stageclose.finished_parents(tasks_dir)
        if not found:
            continue
        if not _legacy_panel.git_ok_in(root, "diff", "--cached", "--quiet", "HEAD"):
            rows += [(project, parent, stage_ids, "skipped: the canonical index has staged changes") for parent, stage_ids in found]
            continue
        for parent, stage_ids in found:
            if not apply:
                rows.append((project, parent, stage_ids, "would close"))
            elif not os.path.isfile(os.path.join(tasks_dir, parent + ".md")):
                rows.append((project, parent, stage_ids, "already closed"))
            else:
                done_rel, why = move_task_file_committed(
                    project, parent, "close: all stages of %s merged" % parent, name="rig", email="rig@local", stages_merged=stage_ids)
                rows.append((project, parent, stage_ids, "closed" if done_rel else "left: " + why))
    return rows


def close_finished_parents_main(argv):
    """`review-server --close-finished-parents [--apply]`: print the sweep's list; nothing is written without `--apply`."""
    apply = "--apply" in argv
    rows = close_finished_parents(apply=apply)
    for project, parent, stage_ids, result in rows:
        print("%s %s: %s (%s)" % (project, parent, result, ", ".join(stage_ids)))
    print("%d finished parent(s)%s" % (len(rows), "" if apply else " - dry run, pass --apply to close them"))
    return 0


def close_task_by_hand(project, task, note=""):
    """Move a task file into `done/` on the owner's own say-so - "закрити як зроблене"
    (rig-panel-2026-09-27-tasks-that-need-a-person). Unlike `close_task_on_verdict()` (a room's own
    outcome plus a passed gate, or the bridge's own `merged` record), this never asks what a room
    claimed - the owner looked at the file and decided it is done. Returns (moved_path_or_"", why").

    rig-panel-2026-09-28: moves the file as a commit through `move_task_file_committed()` - an
    `os.replace()` here used to leave the move uncommitted in the owner's own tree (measured on
    pie-js-19, repo-35, jqfsm-01), which then blocked the next merge into the same project.

    rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done: carries an `## Outcome`
    section naming `how: closed by hand` and the owner's own `note`, verbatim - the only facts this
    path actually has."""
    done_rel, why = move_task_file_committed(
        project, task, "file: %s closed by hand, task moved to done/" % task,
        name="owner", email="owner@panel",
        outcome={"how": "closed by hand", "closing_note": note})
    if not done_rel:
        return "", why
    target = os.path.join(_legacy_panel.PROJECTS_ROOT, project, *done_rel.split("/"))
    return target, ("closed by hand" + (": %s" % note if note else ""))


def clear_audit_mark(cid, task=""):
    """Drop room-outcome-audit's "this wants a person" marks for one room. Returns what it removed.

    Takes the task name as well as the cid, and it matters: `held_gave_up` names the room, while
    `told`/`retried` name whichever room most recently worked the *task* - measured, a room the owner
    resumed was in `held_gave_up` while `retried` held the same task under a different cid entirely, so
    clearing by cid alone left the dispatch gate closed.

    The mark means two runs produced nothing and a person is wanted. A person clicking resume is that
    person arriving, so the request has been answered and the mark has done its job. If the resumed run
    also ends empty, room-outcome-audit's next pass re-marks it - clearing is not a promise, it is an
    acknowledgement.

    `held_gave_up` is keyed by cid; `told`/`retried`/`told_stranded`/`held` are keyed by task name with
    the cid as the value, so they are found by searching the values rather than needing the task name.
    """
    path = os.path.join(_legacy_panel.STATE_DIR, "room-audit.json")
    if not os.path.exists(path):
        return []                                                  # no file, nothing to clear
    cid = str(cid)
    task = str(task or "")
    removed = []

    def clear(data):
        by_cid = data.get("held_gave_up")
        if isinstance(by_cid, dict) and cid in by_cid:
            by_cid.pop(cid, None)
            removed.append("held_gave_up")
        for field in ("told", "retried", "told_stranded", "held"):
            table = data.get(field)
            if not isinstance(table, dict):
                continue
            # by cid, for a map that happens to name this room ...
            hits = [k for k, v in table.items() if str(v) == cid]
            # ... and by task name, because `told`/`retried` name whichever room last worked the task,
            # which is usually not the room a person just resumed.
            if task and task in table and task not in hits:
                hits.append(task)
            for key in hits:
                gone = table.pop(key, None)
                if field == "told" and isinstance(gone, dict) and gone.get("cid"):
                    # the audit never makes a mark again for the room the owner just answered (`room-outcome-audit` main loop)
                    cleared = data.setdefault("cleared", {})
                    cleared[key] = str(gone["cid"])[:8]
                    for old in list(cleared)[:-200]:
                        cleared.pop(old, None)
                removed.append("%s[%s]" % (field, key))
    # Under the file's lock, with room-outcome-audit's own merging `save`: the clear is not undone by a pass that
    # is running now.
    try:
        _fs.update_json(path, clear, default={}, ensure_ascii=False, indent=1)
    except Exception:                                              # noqa: BLE001 - an unreadable file clears nothing
        return []
    return removed


def room_verdict(row):
    """(verdict, why): what became of a room, from the fields the row already carries.

    `merged` and `mergeable` are two different facts and the page had neither.  `merged` is the bridge's
    own record that the branch went in (`TAG_FIELDS` -> `merged`); `mergeable` is `merge_allowed()`'s
    answer published as `mergeok`, which says the gate is open, not that anybody walked through it.
    """
    status = str(row.get("status") or "")
    # `retryable: false` is the canvas's own word that another run cannot help. It outranks a hold:
    # measured 2026-09-21 23:08, the only broken room in the rig read as "being retried" because the
    # hold was tested first, which is the failure-goes-quiet mistake this whole change exists to stop.
    dead_end = row.get("fail_retryable") is False
    # rig-panel-confirm: the room is not running and not stopped - it is paused on a decision only a
    # person can make, and that outranks the audit's held/retrying reading below the same way a live
    # `running` already does, for the same reason: the present state of the room wins over its history.
    if status == "waiting_for_confirmation":
        what = str(row.get("pending_action") or "").strip()
        risk = str(row.get("pending_risk") or "").strip()
        return "confirm", ("the room is waiting for a decision%s%s"
                           % ((" on " + what) if what else "",
                              (" - risk %s" % risk) if risk else ""))
    # A live status outranks anything the audit concluded earlier. The audit describes the task's
    # history; `running`/`idle` describes this room right now, and for "what is it doing" the present
    # wins. Measured 2026-09-22: the owner pushed room 902c23b8 by hand, the canvas reported `running`,
    # and the page still read "stranded - needs a person" because `held_gave_up` was tested first. Same
    # ordering mistake as the `retryable: false` one noted above, which was fixed and this one was not.
    # The audit's judgement is kept in the reason rather than dropped - a person who restarted a room
    # the machine had given up on should still be told that it had.
    if status in ("running", "idle"):
        if row.get("held_gave_up"):
            return "alive", ("the canvas says it is %s - room-outcome-audit had given up on this task "
                             "(%s attempts or %s h), so something restarted it deliberately"
                             % (status, row.get("held_limit"), row.get("held_max_age_h")))
        return "alive", "the canvas says it is %s" % status
    if row.get("held_gave_up"):
        return "stranded", ("room-outcome-audit stopped holding it - it passed %s attempts or %s h and "
                            "needs a person" % (row.get("held_limit"), row.get("held_max_age_h")))
    if row.get("held") and not dead_end:
        return "retrying", ("room-outcome-audit is holding it: attempt %s%s%s"
                            % (row.get("held_attempts") or 0,
                               (" on lane %s" % row["held_lane"]) if row.get("held_lane") else "",
                               ("; the canvas says `%s` and its own reason could not be read (%s), so "
                                "nothing here knows whether retrying can help"
                                % (status, row["fail_unread"])) if row.get("fail_unread") else ""))
    if status in ("running", "idle"):
        return "alive", "the canvas says it is %s" % status
    if status == "paused":
        why = str(row.get("pause_why") or "").strip()
        return "paused", ("paused - %s" % why) if why else "paused with no recorded reason (nobody the rig knows paused it)"
    if status in ("error", "stuck"):
        said = str(row.get("fail_detail") or "").strip()
        code = str(row.get("fail_code") or "").strip()
        if said or code:
            tail = "" if row.get("fail_retryable") is None else (
                " - the canvas classifies it as %s"
                % ("worth another try" if row["fail_retryable"] else "not worth another try"))
            if row.get("held"):
                tail += (" - and room-outcome-audit is holding it anyway, which is worth a look on "
                         "its own")
            return "failed", ("%s%s%s" % (code, (": " + said) if said else "", tail)).strip()
        if row.get("fail_unread"):
            return "failed", ("the canvas says `%s`; its own reason for it could not be read (%s) - "
                              "open the room" % (status, row["fail_unread"]))
        return "failed", ("the canvas says `%s` and left no error event to read" % status)
    if status == "finished":
        if _mergetruth.tags_merged(row):
            return "merged", "the bridge recorded this branch as merged"
        if _parked.waits_for_merge(row):
            return "mergeable", (row.get("merge_why")
                                 or "the merge gate is open; nothing has merged it yet")
        if str(row.get("outcome") or "") == _taskwrite.CLOSING_OUTCOME:
            return "done", ("the room reported `done`; the merge gate is shut: %s"
                            % (row.get("merge_why") or "no reason published"))
        if str(row.get("outcome") or "").strip():
            return "finished", "the room stopped and reported `%s`" % row["outcome"]
        return "finished", "the room stopped without reporting an outcome at all"
    return (status or "unknown"), ("the canvas says `%s`" % status if status
                                   else "the canvas gave this room no execution_status")


__all__ = ['OUTCOME_HEAD_RE', '_identical_untracked_file', '_merge_diffstat', '_nearest_existing_ancestor', '_salvage_task_close_file', '_strip_outcome_stanza', '_task_close_scratch_checkout', 'append_outcome_section', 'clear_audit_mark', 'close_finished_parents', 'close_finished_parents_main', 'close_task_by_hand', 'move_task_file_committed', 'room_verdict', 'task_file_facts_raw_front_matter']
