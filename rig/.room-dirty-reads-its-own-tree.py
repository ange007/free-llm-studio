#!/usr/bin/env python3
"""rig-canvas-19, last open clause: the panel's `dirty`/`ahead` read the ROOM's tree, not the project's.

The measurement this repairs, taken live on LXC 109 immediately before the patch (2026-09-13):

    GET http://localhost:8099/api/tasks
      767b2f21 | components/pie-js | dirty=216 ahead=0 base=main
      3931ac24 | components/pie-js | dirty=216 ahead=0 base=main
      c55b54bc | components/pie-js | dirty=216 ahead=0 base=main

    git -C /mnt/mega/components/pie-js status --porcelain --untracked-files=no | wc -l  ->  216

Three different rooms, three different worktrees, one number - because `branch_state()` asked
`git -C $PROJECTS_ROOT/<project>` and nothing else. This is the same identical-`dirty: 216` the
owner spotted on 2026-09-11 (rig-canvas-19, "A fourth confirmation, live, from the owner").

What this installs:
  * `git_in`/`git_ok_in` - git in a chosen directory; `git`/`git_ok` become the project-root case.
  * `tracked_dirty_in`/`full_status_in`/`mode_only_in` - the same, cached by directory not project.
  * `room_tree(project, workdir)` - the room's own readable worktree on this host, or why not.
  * `branch_state(project, branch, workdir)` - every figure asked of the room's own tree; `dirty`
    is None (shown as "not isolated") when the room has no readable tree of its own.
  * `room_workdirs()` + a `workdir` field on canvas rows and on each card.
  * `changed_files`/`diff_rows` read the room's tree for the uncommitted half.
  * `/api/dirty?cid=` - the ten-second untracked scan, per room.
  * the page: a "not isolated" chip instead of a borrowed number, and `fillDirty` asking per room.

Idempotent: each edit is a literal replacement, skipped when its result is already in the file.
`ast.parse` gates the install, the new content is fsynced and `os.replace`d into position, and the
previous content is kept beside it as `<file>.bak-roomdirty`.
"""

import ast
import io
import os
import sys

SLUG = "roomdirty"

EDITS = []


def edit(name, old, new):
    EDITS.append((name, old, new))


# ---------------------------------------------------------------- 1. git, in a chosen directory

edit(
    "git primitives take a directory",
    '''def git(project, *args, timeout=60):
    root = os.path.join(PROJECTS_ROOT, project)
    try:
        out = subprocess.run(("git", "-C", root) + args, capture_output=True, text=True, timeout=timeout)
        return out.stdout or ""
    except Exception:                                                  # noqa: BLE001
        return ""


def git_ok(project, *args, timeout=60):
    """True when git exits 0.

    `merge-base --is-ancestor` answers in its exit code and prints nothing at all, so `git()` - which
    returns stdout and swallows the status - cannot be used to ask it anything.
    """
    root = os.path.join(PROJECTS_ROOT, project)
    try:
        done = subprocess.run(("git", "-C", root) + args, capture_output=True, text=True, timeout=timeout)
        return done.returncode == 0
    except Exception:                                                  # noqa: BLE001
        return False
''',
    '''def git_in(root, *args, timeout=60):
    """git, run in one directory - a project checkout, or a room's own worktree.

    rig-canvas-19: every git answer behind this page used to be asked of `PROJECTS_ROOT/<project>`
    and nothing else, which is the whole reason two rooms on one project reported the same `dirty`.
    Which directory is now the caller's to decide; `git()` below is the project-root case of this.
    """
    try:
        out = subprocess.run(("git", "-c", "safe.directory=" + root, "-C", root) + args,
                             capture_output=True, text=True, timeout=timeout)
        return out.stdout or ""
    except Exception:                                                  # noqa: BLE001
        return ""


def git_ok_in(root, *args, timeout=60):
    """True when git exits 0 in that directory.

    `merge-base --is-ancestor` answers in its exit code and prints nothing at all, so `git_in()` -
    which returns stdout and swallows the status - cannot be used to ask it anything.
    """
    try:
        done = subprocess.run(("git", "-c", "safe.directory=" + root, "-C", root) + args,
                              capture_output=True, text=True, timeout=timeout)
        return done.returncode == 0
    except Exception:                                                  # noqa: BLE001
        return False


def git(project, *args, timeout=60):
    return git_in(os.path.join(PROJECTS_ROOT, project), *args, timeout=timeout)


def git_ok(project, *args, timeout=60):
    return git_ok_in(os.path.join(PROJECTS_ROOT, project), *args, timeout=timeout)
''')


# ------------------------------------------------- 2. the cached status readers, keyed by directory

edit(
    "tracked_dirty / full_status keyed by directory",
    '''def tracked_dirty(project):
    """Uncommitted changes to **tracked** files. Cheap: no untracked scan."""
    return cached(("tracked", project), CACHE_TTL, lambda: [
        line for line in git(project, "status", "--porcelain", "--untracked-files=no").splitlines()
        if line.strip()])


def full_status(project):
    """Everything git calls dirty, untracked files included. This is the 10-second one."""
    return cached(("status", project), CACHE_TTL_SLOW, lambda: [
        line for line in git(project, "status", "--porcelain", timeout=180).splitlines() if line.strip()])
''',
    '''def tracked_dirty_in(root):
    """Uncommitted changes to **tracked** files in one directory. Cheap: no untracked scan.

    Cached by the directory rather than by the project: a room's own worktree and the shared
    checkout are two different answers to the same question, and keying this by project is
    precisely how they became one answer (rig-canvas-19).
    """
    return cached(("tracked", root), CACHE_TTL, lambda: [
        line for line in git_in(root, "status", "--porcelain", "--untracked-files=no").splitlines()
        if line.strip()])


def tracked_dirty(project):
    return tracked_dirty_in(os.path.join(PROJECTS_ROOT, project))


def full_status_in(root):
    """Everything git calls dirty in one directory, untracked files included. The 10-second one."""
    return cached(("status", root), CACHE_TTL_SLOW, lambda: [
        line for line in git_in(root, "status", "--porcelain", timeout=180).splitlines() if line.strip()])


def full_status(project):
    return full_status_in(os.path.join(PROJECTS_ROOT, project))
''')

edit(
    "mode_only keyed by directory",
    '''    def produce():
        found = set()
        for line in git(project, "diff", "--summary", "HEAD", timeout=180).splitlines():
            match = re.match(r"\\s*mode change \\d+ => \\d+ (.+)$", line)
            if match:
                found.add(match.group(1).strip())
        return found
    return cached(("modes", project), CACHE_TTL_SLOW, produce)
''',
    '''    return mode_only_in(os.path.join(PROJECTS_ROOT, project))


def mode_only_in(root):
    """`mode_only`, asked of one directory - a room's own worktree, or a project checkout."""
    def produce():
        found = set()
        for line in git_in(root, "diff", "--summary", "HEAD", timeout=180).splitlines():
            match = re.match(r"\\s*mode change \\d+ => \\d+ (.+)$", line)
            if match:
                found.add(match.group(1).strip())
        return found
    return cached(("modes", root), CACHE_TTL_SLOW, produce)
''')


# ------------------------------------------------------------- 3. room_tree + branch_state

edit(
    "room_tree, and branch_state asking the room's own tree",
    '''def branch_state(project, branch):
    """What git says about this branch right now: does it exist, is it ahead of its base, how big is it.

    `dirty` counts **tracked** changes only, because the untracked scan is the ten-second call and this
    function runs once per card. The full count arrives separately through `/api/dirty`, per project, and the
    page fills it in when it does - which is why `dirty_partial` is reported alongside it.
    """
    base = base_branch(project)
    state = {"base": base, "exists": False, "ahead": 0, "behind": 0,
             "files": 0, "added": 0, "removed": 0, "dirty": 0, "dirty_partial": True, "top": [],
             "merged_into_base": False}
    if not project:
        return state
    state["dirty"] = len(tracked_dirty(project))
    if not branch or not cached(("has", project, branch), CACHE_TTL,
                                lambda: git(project, "rev-parse", "--verify", "--quiet", branch).strip()):
        return state
    state["exists"] = True
    if base:
        # Asked of the base rather than inferred from a counter: `ahead == 0` is also what a branch
        # that never committed anything reports, and that is the far end of a task's life from merged.
        state["merged_into_base"] = cached(
            ("ancestor", project, branch, base), CACHE_TTL,
            lambda: git_ok(project, "merge-base", "--is-ancestor", branch, base))
        counts = cached(("counts", project, branch), CACHE_TTL, lambda: git(
            project, "rev-list", "--left-right", "--count", "%s...%s" % (base, branch)).split())
        if len(counts) == 2 and counts[0].isdigit() and counts[1].isdigit():
            state["behind"], state["ahead"] = int(counts[0]), int(counts[1])
        numstat = cached(("numstat", project, branch), CACHE_TTL, lambda: git(
            project, "diff", "--numstat", "%s...%s" % (base, branch)).splitlines())
''',
    '''def room_tree(project, workdir):
    """Where this room's own checkout is on this host, and - when it has not got one - why not.

    Returns `(host_dir, why)`. `why` is "" exactly when `host_dir` is a real linked worktree of the
    room's own that git can actually be run in from this host. Otherwise:

      "shared"     - the room's working_dir *is* the project's shared checkout (`own_checkout`
                     false), so `host_dir` is that checkout. The count is honest for that directory
                     and the page says whose directory it is rather than passing it off as this
                     room's.
      "unknown"    - no project, or no working_dir known for this room at all.
      "missing"    - the canvas reports a directory that does not exist under PROJECTS_ROOT.
      "notree"     - the directory exists but has no `.git` **file**: rig-canvas-19's own failure
                     mode, an empty directory or a disconnected `git init` (whose `.git` is a
                     directory). `os.path.isfile` tells the two apart without guessing, the same
                     way `dispatch_task` already does.
      "unreadable" - a real worktree whose `.git` still points at the canvas container's own
                     absolute path. Measured live 2026-09-13 on all three `components/pie-js`
                     rooms (`c55b54bc`, `3931ac24`, `767b2f21` - dispatched 2026-09-10, before
                     rig-canvas-25's `worktree_fix_pointer` existed): the pointer reads
                     `gitdir: /workspace/components/pie-js/.git/worktrees/pie-js` and every git
                     command in that tree answers `fatal: not a git repository` from this host.

    A room in any of the last three states has no isolated tree this panel can read, and the page
    shows "not isolated" for it rather than the shared checkout's number - which is what all three
    of those pie-js cards showed (`dirty: 216`, identical, measured the same day) until this
    existed. Read-only on purpose: repairing those rooms' pointers after the fact is explicitly not
    this task's business (rig-canvas-19, "What not to do").
    """
    if not project or not workdir:
        return "", "unknown"
    root = os.path.join(PROJECTS_ROOT, project)
    if not own_checkout(workdir, project):
        return root, "shared"

    def produce():
        # The canvas sees `/workspace/...`; this host mounts the same tree under PROJECTS_ROOT.
        here = workdir.replace("/workspace", PROJECTS_ROOT.rstrip("/"), 1)
        if not os.path.isdir(here):
            return "", "missing"
        if not os.path.isfile(os.path.join(here, ".git")):
            return "", "notree"
        if not git_ok_in(here, "rev-parse", "--git-dir", timeout=20):
            return "", "unreadable"
        return here, ""

    return cached(("roomtree", project, workdir), CACHE_TTL, produce)


def branch_state(project, branch, workdir=""):
    """What git says about this branch right now: does it exist, is it ahead of its base, how big is it.

    Every figure here is asked of the room's **own** worktree when it has a readable one, and of the
    project checkout otherwise. That is rig-canvas-19's last open clause: `dirty` used to be
    `len(tracked_dirty(project))` unconditionally, so two cards on one project were the same number
    by construction - measured live 2026-09-13, `dirty: 216` on all three `components/pie-js` rooms,
    which is exactly what `git -C /mnt/mega/components/pie-js status --porcelain -uno | wc -l`
    reports for the shared checkout. `ahead`/`behind`/`files` are asked of the room's tree for the
    same reason; they read off refs both trees share, so they answer the same either way, and that
    is worth knowing rather than assuming.

    `dirty` is **None** for a room with no readable tree of its own (see `room_tree`). A clear "not
    isolated" is the honest answer there; a number borrowed from the shared checkout is the wrong
    one. `shared_dirty` carries that borrowed number anyway, unshown, because `item_of`'s chip logic
    still has to be conservative about ever claiming `merged`.

    `dirty` counts **tracked** changes only, because the untracked scan is the ten-second call and this
    function runs once per card. The full count arrives separately through `/api/dirty`, per room or per
    project, and the page fills it in when it does - which is why `dirty_partial` is reported alongside it.
    """
    base = base_branch(project)
    tree, why = room_tree(project, workdir)
    state = {"base": base, "exists": False, "ahead": 0, "behind": 0,
             "files": 0, "added": 0, "removed": 0, "dirty": None, "dirty_partial": True, "top": [],
             "merged_into_base": False, "isolated": not why, "tree_why": why,
             "shared_dirty": 0}
    if not project:
        return state
    state["shared_dirty"] = len(tracked_dirty(project))
    if tree:
        state["dirty"] = len(tracked_dirty_in(tree))
    else:
        state["dirty_partial"] = False        # nothing arrives later: the field says "unknown", not "few"
    root = tree or os.path.join(PROJECTS_ROOT, project)
    if not branch or not cached(("has", root, branch), CACHE_TTL,
                                lambda: git_in(root, "rev-parse", "--verify", "--quiet", branch).strip()):
        return state
    state["exists"] = True
    if base:
        # Asked of the base rather than inferred from a counter: `ahead == 0` is also what a branch
        # that never committed anything reports, and that is the far end of a task's life from merged.
        state["merged_into_base"] = cached(
            ("ancestor", root, branch, base), CACHE_TTL,
            lambda: git_ok_in(root, "merge-base", "--is-ancestor", branch, base))
        counts = cached(("counts", root, branch), CACHE_TTL, lambda: git_in(
            root, "rev-list", "--left-right", "--count", "%s...%s" % (base, branch)).split())
        if len(counts) == 2 and counts[0].isdigit() and counts[1].isdigit():
            state["behind"], state["ahead"] = int(counts[0]), int(counts[1])
        numstat = cached(("numstat", root, branch), CACHE_TTL, lambda: git_in(
            root, "diff", "--numstat", "%s...%s" % (base, branch)).splitlines())
''')


# ------------------------------------------------------------- 4. canvas rows carry a workdir

edit(
    "canvas rows carry the room's working directory",
    '''            rows.append((cid, {
                "branch": str(tags.get("branch") or ""),
                "projects": [str(tags.get("project"))],
''',
    '''            rows.append((cid, {
                "branch": str(tags.get("branch") or ""),
                "projects": [str(tags.get("project"))],
                # rig-canvas-19: which directory this room actually edits. Without it every card on
                # one project was measured against that project's shared checkout, and two cards on
                # one project could not differ.
                "workdir": str(((room.get("workspace") or {}).get("working_dir")) or ""),
''')

edit(
    "room_workdirs, for records that carry no directory of their own",
    '''    # Short, and shared with nothing: the page asks for this once per load and once per refresh.
    return cached("canvas_rows", 30, produce)
''',
    '''    # Short, and shared with nothing: the page asks for this once per load and once per refresh.
    return cached("canvas_rows", 30, produce)


def room_workdirs():
    """{conversation id: working_dir}, for records that do not carry one themselves.

    The bridge's `*.goal.json` records predate worktrees and have no such field, so a card built
    from one has nothing to point `branch_state` at and would fall back to the shared checkout - the
    exact bug this is part of fixing. The canvas knows; this is the same
    `/api/conversations/search` call `canvas_rows` makes, cached separately because `canvas_rows`
    drops every room missing a `task`/`project` tag and those rooms need an answer too.
    """
    def produce():
        try:
            items = canvas("/api/conversations/search?limit=40", timeout=45).get("items") or []
        except Exception:                                              # noqa: BLE001
            return {}
        return {str(room.get("id") or ""):
                str(((room.get("workspace") or {}).get("working_dir")) or "")
                for room in items if room.get("id")}
    return cached("room_workdirs", 30, produce)
''')


# ---------------------------------------------------------------------------- 5. item_of

edit(
    "item_of docstring: whose tree the chip is decided from",
    '''    `merged` is therefore claimed only when the base actually contains the branch tip
    (`git merge-base --is-ancestor`) **and** the worktree is clean. `dirty` is the project's
    uncommitted count, not the branch's, which makes `merged` conservative: while anything in the
    checkout is uncommitted, no branch in it reads as landed. That is the direction to be wrong in.
    """
''',
    '''    `merged` is therefore claimed only when the base actually contains the branch tip
    (`git merge-base --is-ancestor`) **and** the tree is clean. Since rig-canvas-19 that tree is the
    room's own worktree whenever it has a readable one; when it has not, the shared checkout's count
    stands in **for the chip only**, which keeps `merged` conservative - while anything in the
    checkout is uncommitted, no branch in it reads as landed. That is the direction to be wrong in.
    """
''')

edit(
    "item_of decides the chip from the room's own tree",
    '''    projects = as_list(row.get("projects"))
    branch = row.get("branch") or ""
    state = branch_state(projects[0] if projects else "", branch)
    running = str(row.get("execution_status") or "").lower() in ACTIVE_ROOM
    if running:
        mark = "working"                                               # the agent is still in there
    elif not branch:
        # Nothing to ask git about. Uncommitted work in the project is the only thing that makes this
        # a room worth opening; without it there is nothing on the other side of the click.
        mark = "working" if state["dirty"] else "gone"
    elif not state["exists"]:
        mark = "gone"
    elif state["ahead"] > 0:
        mark = "live"                                                  # commits to review
    elif state["merged_into_base"] and not state["dirty"]:
        mark = "merged"                                                # the base has it, nothing pending
    else:
        mark = "working"
''',
    '''    projects = as_list(row.get("projects"))
    branch = row.get("branch") or ""
    # The directory this room actually edits: from the record when it carries one, and from the
    # canvas otherwise - the bridge's `*.goal.json` records predate worktrees and never do.
    workdir = str(row.get("workdir") or "") or room_workdirs().get(cid, "")
    state = branch_state(projects[0] if projects else "", branch, workdir)
    # For deciding the chip, never for display: when a room's own tree cannot be read, the shared
    # checkout's count is the conservative stand-in, because `merged` is the one word a room with
    # pending work must not get. The displayed `dirty` stays None - see branch_state.
    dirty_now = state["dirty"] if state["dirty"] is not None else state["shared_dirty"]
    running = str(row.get("execution_status") or "").lower() in ACTIVE_ROOM
    if running:
        mark = "working"                                               # the agent is still in there
    elif not branch:
        # Nothing to ask git about. Uncommitted work in the tree is the only thing that makes this
        # a room worth opening; without it there is nothing on the other side of the click.
        mark = "working" if dirty_now else "gone"
    elif not state["exists"]:
        mark = "gone"
    elif state["ahead"] > 0:
        mark = "live"                                                  # commits to review
    elif state["merged_into_base"] and not dirty_now:
        mark = "merged"                                                # the base has it, nothing pending
    else:
        mark = "working"
''')

edit(
    "the card says whose number it is",
    '''        "dirty": state["dirty"],
        "dirty_partial": state["dirty_partial"],
        "top": state["top"],
''',
    '''        "dirty": state["dirty"],
        "dirty_partial": state["dirty_partial"],
        # rig-canvas-19: whether that number is this room's own, and when it is not, why not.
        "isolated": state["isolated"],
        "tree_why": state["tree_why"],
        "shared_dirty": state["shared_dirty"],
        "workdir": workdir,
        "top": state["top"],
''')


# ------------------------------------------------------- 6. the file list and the diff itself

edit(
    "changed_files reads the room's own tree",
    '''    out = []
    for project in task.get("projects") or []:
        branch = task.get("branch")
        base = base_branch(project)
        if branch and base:
            numstat = {}
            for line in git(project, "diff", "--numstat", "%s...%s" % (base, branch)).splitlines():
                parts = line.split(None, 2)
                if len(parts) == 3:
                    numstat[parts[2].strip()] = (parts[0], parts[1])
            for line in git(project, "diff", "--name-status", "%s...%s" % (base, branch)).splitlines():
''',
    '''    out = []
    for project in task.get("projects") or []:
        branch = task.get("branch")
        base = base_branch(project)
        # rig-canvas-19: the uncommitted half of this list is whatever is in the tree, so it has to
        # be *this room's* tree. Measured 2026-09-11 by the owner: two `components/pie-js` cards
        # both listed ~228 files, because both were listing the shared checkout's changes.
        tree, _tree_why = room_tree(project, task.get("workdir") or "")
        root = tree or os.path.join(PROJECTS_ROOT, project)
        if branch and base:
            numstat = {}
            for line in git_in(root, "diff", "--numstat", "%s...%s" % (base, branch)).splitlines():
                parts = line.split(None, 2)
                if len(parts) == 3:
                    numstat[parts[2].strip()] = (parts[0], parts[1])
            for line in git_in(root, "diff", "--name-status", "%s...%s" % (base, branch)).splitlines():
''')

edit(
    "changed_files: the dirty half, from the same tree",
    '''        dirty = {}
        numstat = cached(("dirtystat", project), CACHE_TTL,
                         lambda: git(project, "diff", "--numstat", "HEAD").splitlines())
''',
    '''        dirty = {}
        numstat = cached(("dirtystat", root), CACHE_TTL,
                         lambda: git_in(root, "diff", "--numstat", "HEAD").splitlines())
''')

edit(
    "changed_files: modes and the full status, from the same tree",
    '''        modes = mode_only(project)
        for line in full_status(project):
''',
    '''        modes = mode_only_in(root)
        for line in full_status_in(root):
''')

edit(
    "diff_rows reads the room's own tree",
    '''def diff_rows(project, path, branch):
    """Diff lines carrying both line numbers: the old side and the new one."""
    base = base_branch(project)
    text = ""
    if branch and base:
        text = git(project, "diff", "%s...%s" % (base, branch), "--", path)
    if not text.strip():
        text = git(project, "diff", "HEAD", "--", path)
    if not text.strip():
        text = git(project, "diff", "--", path)
''',
    '''def diff_rows(project, path, branch, workdir=""):
    """Diff lines carrying both line numbers: the old side and the new one.

    rig-canvas-19: read from the room's own worktree when it has a readable one, so an uncommitted
    change shown here belongs to the room whose card was opened rather than to the shared checkout
    every other room on that project also edits.
    """
    base = base_branch(project)
    tree, _tree_why = room_tree(project, workdir)
    root = tree or os.path.join(PROJECTS_ROOT, project)
    text = ""
    if branch and base:
        text = git_in(root, "diff", "%s...%s" % (base, branch), "--", path)
    if not text.strip():
        text = git_in(root, "diff", "HEAD", "--", path)
    if not text.strip():
        text = git_in(root, "diff", "--", path)
''')

edit(
    "the diff route hands the room's directory through",
    '''            return self._json(diff_rows(project, path, branch))
''',
    '''            return self._json(diff_rows(project, path, branch, (task or {}).get("workdir") or ""))
''')


# ------------------------------------------------------------------ 7. /api/dirty, per room

edit(
    "/api/dirty answers per room when asked for one",
    '''        if parts.path == "/api/dirty":
            # The untracked scan, on purpose behind its own request: it is the ten-second call, and the page
            # is drawn and usable before it answers.
            project = (query.get("project") or [""])[0]
''',
    '''        if parts.path == "/api/dirty":
            # The untracked scan, on purpose behind its own request: it is the ten-second call, and the page
            # is drawn and usable before it answers.
            # rig-canvas-19: asked per room when the page names one. A room with its own worktree
            # must not be handed the project-wide answer - that is the bug this route was half of.
            asked = (query.get("cid") or [""])[0]
            if asked:
                card = task_by_cid(asked)
                if not card:
                    return self._json({"error": "no such room"}, 404)
                tree, why = room_tree((card.get("projects") or [""])[0], card.get("workdir") or "")
                if not tree or why:
                    return self._json({"cid": card["cid"], "isolated": False, "tree_why": why})
                lines = full_status_in(tree)
                return self._json({"cid": card["cid"], "isolated": True, "dirty": len(lines),
                                   "untracked": len([1 for line in lines if line.startswith("??")])})
            project = (query.get("project") or [""])[0]
''')


# ------------------------------------------------------------------------- 8. the page itself

edit(
    "the chip says 'not isolated' rather than borrowing a number",
    '''  const dirty = item.dirty
    ? "<span class='tag wip'>" + t("dirty", {n: (item.dirty_partial ? "≥" : "") + item.dirty}) + "</span>"
    : "";
''',
    '''  // rig-canvas-19: a number here is this room's own tree or it is nothing. When a room has no
  // readable worktree of its own the chip says so, instead of borrowing the shared checkout's count -
  // which is how three `components/pie-js` cards all read "216 uncommitted" until 2026-09-13.
  const dirty = (item.dirty === null || item.dirty === undefined)
    ? "<span class='tag wip' title='" + esc(t("why_" + (item.tree_why || "unknown"))) + "'>" +
      t("notisolated") + "</span>"
    : (item.dirty
        ? "<span class='tag wip'" +
          (item.tree_why === "shared" ? " title='" + esc(t("why_shared")) + "'" : "") + ">" +
          t("dirty", {n: (item.dirty_partial ? "≥" : "") + item.dirty}) +
          (item.tree_why === "shared" ? " · " + t("sharedtree") : "") + "</span>"
        : "");
''')

edit(
    "fillDirty asks per room for a room that has its own tree",
    '''async function fillDirty(){
  const projects = [];
  TASKS.forEach(x => (x.projects || []).forEach(p => { if(projects.indexOf(p) < 0) projects.push(p); }));
  for(const project of projects){
    try {
      const answer = await get("/api/dirty?project=" + encodeURIComponent(project));
      TASKS.forEach(x => {
        if((x.projects || []).indexOf(project) >= 0){
          x.dirty = answer.dirty; x.dirty_partial = false;
          // The server classified this card from the tracked-only count. A project whose only changes
          // are untracked files reads as clean there, and `merged` is the one word it must not get.
          if(x.dirty && x.state === "merged") x.state = "working";
        }
      });
      drawTasks();
    } catch(e){ /* a card with a tracked-only count is still a usable card */ }
  }
}
''',
    '''async function fillDirty(){
  // rig-canvas-19: a room with its own worktree is asked about its own worktree, by cid, and the
  // project-wide pass below is kept away from it - otherwise two cards on one project are handed
  // the same number again at exactly this point, whatever the server computed.
  for(const item of TASKS.filter(x => x.isolated)){
    try {
      const answer = await get("/api/dirty?cid=" + encodeURIComponent(item.cid));
      if(answer && answer.isolated){
        item.dirty = answer.dirty; item.dirty_partial = false;
        if(item.dirty && item.state === "merged") item.state = "working";
      }
      drawTasks();
    } catch(e){ /* a card with a tracked-only count is still a usable card */ }
  }
  const projects = [];
  TASKS.forEach(x => { if(x.tree_why === "shared"){
    (x.projects || []).forEach(p => { if(projects.indexOf(p) < 0) projects.push(p); }); } });
  for(const project of projects){
    try {
      const answer = await get("/api/dirty?project=" + encodeURIComponent(project));
      TASKS.forEach(x => {
        // Only a room that is editing the shared checkout itself. For a room with its own tree this
        // number is somebody else's; for one whose tree cannot be read at all it is a guess, and the
        // card already says "not isolated" instead.
        if(x.tree_why === "shared" && (x.projects || []).indexOf(project) >= 0){
          x.dirty = answer.dirty; x.dirty_partial = false;
          // The server classified this card from the tracked-only count. A project whose only changes
          // are untracked files reads as clean there, and `merged` is the one word it must not get.
          if(x.dirty && x.state === "merged") x.state = "working";
        }
      });
      drawTasks();
    } catch(e){ /* a card with a tracked-only count is still a usable card */ }
  }
}
''')

edit(
    "words for the two new states, uk",
    '''       dirty:"{n} незакомічених",
''',
    '''       dirty:"{n} незакомічених",
       notisolated:"без свого дерева",
       sharedtree:"спільний checkout",
       why_shared:"кімната редагує спільний checkout проєкту — число справжнє, але воно не лише її",
       why_unknown:"канвас не каже, який каталог редагує ця кімната",
       why_missing:"каталогу, який називає канвас, на цьому хості немає",
       why_notree:"каталог є, але це не робоче дерево git (rig-canvas-19)",
       why_unreadable:"робоче дерево є, але його .git показує на шлях контейнера — звідси git його не читає",
''')

edit(
    "words for the two new states, en",
    '''       dirty:"{n} uncommitted",
''',
    '''       dirty:"{n} uncommitted",
       notisolated:"no tree of its own", sharedtree:"shared checkout",
       why_shared:"this room edits the project's shared checkout — the number is real, but it is not only this room's",
       why_unknown:"the canvas does not say which directory this room edits",
       why_missing:"the directory the canvas reports does not exist on this host",
       why_notree:"the directory exists but is not a git worktree (rig-canvas-19)",
       why_unreadable:"a real worktree whose .git points at the container's own path — git cannot read it from here",
''')


def main(target):
    with io.open(target, encoding="utf-8") as handle:
        text = handle.read()
    before = text
    done, skipped = [], []
    for name, old, new in EDITS:
        if new in text:
            skipped.append(name)
            continue
        if old not in text:
            print("MISS: %s - neither the old text nor the new one is in %s" % (name, target))
            return 2
        if text.count(old) != 1:
            print("AMBIGUOUS: %s - the old text appears %d times" % (name, text.count(old)))
            return 2
        text = text.replace(old, new, 1)
        done.append(name)

    for name in skipped:
        print("already there: %s" % name)
    for name in done:
        print("applied      : %s" % name)
    if text == before:
        print("nothing to do - %s is already patched" % target)
        return 0

    try:
        ast.parse(text, filename=target)
    except SyntaxError as error:
        print("REFUSED: the patched text does not parse: %s" % error)
        return 3

    backup = "%s.bak-%s" % (target, SLUG)
    if not os.path.exists(backup):
        with io.open(backup, "w", encoding="utf-8", newline="") as handle:
            handle.write(before)
            handle.flush()
            os.fsync(handle.fileno())
        print("kept the previous content at %s" % backup)

    tmp = "%s.new-%s" % (target, SLUG)
    with io.open(tmp, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.chmod(tmp, os.stat(target).st_mode & 0o7777)
    except OSError:
        pass
    os.replace(tmp, target)
    print("installed %s (%d edits)" % (target, len(done)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "/usr/local/bin/review-server"))
