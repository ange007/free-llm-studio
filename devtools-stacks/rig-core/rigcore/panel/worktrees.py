"""`rigcore.panel.worktrees` - the branches and worktrees behind a dispatched room: preflight, the branch a room continues or starts,
the base it is cut from (carried stage 0, redispatch base), salvage of a broken tree, and the reset of a task branch.

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). Git is called through
review-server's own `git`/`git_ok` (reached lazily through `_legacy_panel`), never through the canvas API, which stalls under load."""

import os
import re
import subprocess
import time

import rigcore.common.basebranch as _basebranch
import rigcore.common.attemptrank as _attemptrank
import rigcore.common.cause as _cause
import rigcore.common.config as _dispatch_config
import rigcore.common.filestore as _fs
import rigcore.gate.check as _gate_check
import rigcore.common.i18n as _i18n
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.redgatedue as _redgatedue
import rigcore.common.runverdict as _runverdict
import rigcore.git as _rigcore_git
import rigcore.outcome as _outcome
from rigcore import common as _common
import rigcore.panel.stores as _stores
from rigcore import _legacy_panel
import rigcore.panel.dash_rooms as _dash_rooms
import rigcore.panel.roomguard as _roomguard
import rigcore.panel.roomstops as _roomstops
import rigcore.panel.taskrelations as _taskrelations
import rigcore.review.carryblock as _carryblock


def own_checkout(workdir, project):
    """True when a room is not editing the project's shared checkout.

    Not a pattern match on the path: the canvas documents one worktree root and creates another, and
    both are reported as paths inside its own container. The reliable question is not where the room is
    but whether it is the directory everybody else is also editing.
    """
    if not workdir:
        return False
    return workdir != _dispatch_config.canvas_project_path(project)


def worktree_branch(project, workdir):
    """The branch git says belongs to that worktree, asked of the repository that created it.

    Not asked of the worktree: its `.git` file points at `/workspace/<project>/.git/worktrees/...`,
    which is a path inside the canvas container, so from here every command in it fails with `not a git
    repository`. The project repository answers, and it lists the worktree under the same container path
    the canvas reports - so the match is exact and no naming convention is assumed.
    """
    if not workdir or not project:
        return ""
    # rig-panel-2026-09-24-an-unguarded-panel-room-does-not-run: the service has no HOME, so root's global safe.directory
    # list is never read; without this, a repository the canvas user owns (components/poster-gen, room
    # f148b92e) answered "dubious ownership", exit 128, and the room got no `branch` tag.
    repo = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + repo, "-C", repo,
                               "worktree", "list", "--porcelain"], capture_output=True, timeout=20)
    except Exception:                                              # noqa: BLE001
        return ""
    here = ""
    for line in (done.stdout or b"").decode(errors="replace").splitlines():
        if line.startswith("worktree "):
            here = line[len("worktree "):].strip()
        elif line.startswith("branch ") and here == workdir:
            return line[len("branch "):].strip().replace("refs/heads/", "", 1)
    return ""


def branch_holds_work(project, branch, workdir):
    """True when this room's branch or worktree actually holds something. Asks git, not the tags.

    A `branch` tag is written by the dispatcher at creation time, so its presence says only that a worktree
    was cut. Work is a commit the default branch does not have, or an uncommitted change in the tree.
    """
    folder = os.path.join(_legacy_panel.PROJECTS_ROOT, project)

    def git(*args, **kwargs):
        where = kwargs.get("where") or folder
        try:
            return subprocess.run(["git", "-c", "safe.directory=" + where, "-C", where] + list(args),
                                  capture_output=True, text=True, timeout=30)
        except Exception:                                          # noqa: BLE001
            return None

    if branch:
        def ask(args):
            done = git(*args)
            return (None, "") if done is None else (done.returncode, done.stdout or "")
        base = _basebranch.working_base(ask)                     # the one base-branch rule, not main-or-master
        counted = git("rev-list", "--count", "%s..%s" % (base, branch)) if base and base != branch else None
        if counted and counted.returncode == 0:
            try:
                if int((counted.stdout or "0").strip() or 0) > 0:
                    return True                                  # commits the base does not have
            except ValueError:
                pass
    if workdir:
        # The canvas sees `/workspace/...`; this host mounts the same tree under PROJECTS_ROOT.
        here = _dispatch_config.canvas_to_host(workdir, _legacy_panel.PROJECTS_ROOT)
        if os.path.isdir(here):
            dirty = git("status", "--porcelain", where=here)
            if dirty and dirty.returncode == 0 and (dirty.stdout or "").strip():
                return True                                        # uncommitted changes in the worktree
    return False


def room_left_nothing(cid, task_path):
    """True when this room is finished and left no trace, so its task is free again.

    Measured on two rooms tonight: `finished`, task file untouched since before the room existed, no
    worktree and no branch tag - and the task was unreachable because `dispatch_task` treats the mere
    existence of a room as ownership. A room that *did* write something, or that holds a branch, keeps its
    task: that is evidence for a person, not litter.
    """
    try:
        info = _legacy_panel.canvas("/api/conversations/%s" % cid, timeout=45)
    except Exception:                                              # noqa: BLE001 - gone already
        return True
    state = str(info.get("execution_status") or "").lower()
    if state not in ("finished", "error", "stopped"):
        return False
    tags = {str(k): str(v) for k, v in (info.get("tags") or {}).items()}
    # The tag only says a worktree was cut - the dispatcher writes it at creation. Ask git whether anything
    # is behind it: without this, every room dispatched with `worktree: true` held its task for ever.
    if tags.get("branch") or tags.get("workdir"):
        if branch_holds_work(tags.get("project") or "", tags.get("branch") or "",
                             tags.get("workdir") or ""):
            return False                                          # real work on the branch; leave it alone
    born = str(info.get("created_at") or "")
    try:
        import datetime
        stamp = datetime.datetime.fromisoformat(born.replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return False                                              # no date: do not guess, keep the refusal
    try:
        touched = os.path.getmtime(task_path)
    except OSError:
        return False
    # A room that worked wrote its execution log into the task file. Two minutes of slack, because the
    # dispatcher writes the room's tags into the file's neighbourhood at creation time.
    return touched <= stamp + 120


def repo_can_branch(project):
    """(True, "") when a worktree can be cut from this project, else (False, why).

    A repository with no commits has no HEAD to branch from, so the canvas's own
    `git worktree add -b openhands/<uuid> ... HEAD` fails and the conversation is never created - the
    operator sees `500 Internal Server Error` and no reason. Measured on `components/poster-gen`, whose
    `master` has never been committed to.
    """
    folder = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    if not os.path.isdir(os.path.join(folder, ".git")):
        return False, "%s is not a git repository, so a room cannot get its own branch" % project
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + folder, "-C", folder,
                               "rev-parse", "--verify", "HEAD"],
                              capture_output=True, text=True, timeout=30)
    except Exception as error:                                     # noqa: BLE001
        return True, ""                                            # cannot tell: let the canvas decide
    if done.returncode == 0:
        return True, ""
    reason = (done.stderr or "").strip().split("\n")[0][:120]
    return False, ("%s has no commit to branch from (%s) - a room needs its own worktree, so commit the "
                   "first state of the repository and dispatch again" % (project, reason or "no HEAD"))


# The reference copy of the pre_tool_use guard, as `oh-hooks-apply` writes it into every project. Compared
# by content rather than by presence: a project whose `.openhands/hooks.json` has drifted runs a room under
# a different guard than the one this rig thinks it applied.
HOOKS_SOURCE = _dispatch_config.HOOKS_PATH


def _has_ref(folder, ref):
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + folder, "-C", folder,
                               "rev-parse", "--verify", "--quiet", ref],
                              capture_output=True, text=True, timeout=20)
        return done.returncode == 0
    except Exception:                                                  # noqa: BLE001
        return False


def room_preflight(project):
    """Everything wrong with this project that would spoil a room in it. Returns (blocking, warnings).

    `blocking` is a list of reasons a room must not be dispatched at all; `warnings` is a list of things
    worth saying that do not justify refusing. Both are plain sentences meant for whoever pressed dispatch.

    Written after `components/poster-gen` was refused four times for the one condition that *was* checked
    while nothing checked the rest - see this file's patch script for the incident behind each rule.
    """
    folder = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    blocking, warnings = [], []

    fine, why = repo_can_branch(project)
    if not fine:
        blocking.append(why)
        return blocking, warnings              # nothing below means anything without a repository

    # A base to cut the worktree from: the project's base (`basebranch.working_base`, the one rule). A tree whose base is not a
    # local branch (no commit yet, a detached head with no branch) only warns: a room then branches from whatever HEAD points at.
    base = _basebranch.working_base(_basebranch.subprocess_runner(folder))
    if not base or not _has_ref(folder, "refs/heads/" + base):
        warnings.append("%s has no base branch (basebranch: .freellm/branch, the checked-out branch, master, main) - a room "
                        "will branch from whatever HEAD points at" % project)

    # The guard that runs before every tool call, per project, as oh-hooks-apply writes it.
    hooks = os.path.join(folder, ".openhands", "hooks.json")
    want = _fs.read_text(HOOKS_SOURCE)
    if not os.path.isfile(hooks):
        warnings.append("%s has no .openhands/hooks.json - a room there runs with no pre_tool_use guard "
                        "(run oh-hooks-apply)" % project)
    elif want:
        have = _fs.read_text(hooks, None, None)
        if have is None:
            warnings.append("%s/.openhands/hooks.json cannot be read" % project)
        elif have.strip() != want.strip():         # a missing final newline is not a different guard
            warnings.append("%s/.openhands/hooks.json has drifted from %s - the room's guard is "
                            "not the one this rig applied" % (project, HOOKS_SOURCE))

    # Somewhere to record the outcome.
    if not os.path.isdir(os.path.join(folder, "docs", "TASKS")):
        warnings.append("%s has no docs/TASKS/ - a room has nowhere to write its outcome" % project)

    # A MEGA-synced file arrives 0600 under another uid; the container then cannot read it and the failure
    # surfaces deep inside a test run looking like the application's fault.
    unreadable = []
    for name in (".env", "composer.json", "package.json"):
        path = os.path.join(folder, name)
        if os.path.isfile(path) and not (os.stat(path).st_mode & 0o044):
            unreadable.append(name)
    if unreadable:
        warnings.append("%s: %s readable only by the owner - the container runs as another uid and will "
                        "not see them" % (project, ", ".join(unreadable)))

    return blocking, warnings


def worktree_fix_pointer(host_dir, project):
    """Rewrite a fresh native worktree's own `.git` to a relative pointer this host can read too.

    `git worktree add`, run inside the canvas container, writes the worktree's `.git` with ITS
    OWN absolute path (`/workspace/...`), which does not resolve from this host - confirmed
    live, 2026-09-12, against a fresh `libs/@foundation` worktree: `git branch --show-current`
    inside it failed outright with "fatal: not a git repository" before this ran. A relative
    pointer resolves the same way from either mount-point convention, since this host's
    `/mnt/mega/...` and the canvas container's `/workspace/...` mirror each other 1:1 below the
    project root.

    Deliberately does NOT also rewrite the canonical repository's own
    `.git/worktrees/<name>/gitdir` (the other half of the equivalent fix in
    `studio-bridge/bridge.py`'s `worktree_rebase_to_local`, for the Telegram-dispatched path):
    tried live and reverted - it changes what `git worktree list` reports as this worktree's own
    location to this host's path, which broke `worktree_branch`'s (existing code) exact-string
    match against the canvas-reported `workdir`. Confirmed live that the one pointer here is
    the whole fix needed: with only this rewritten, both the rename below and
    `worktree_branch`'s own later read of the branch succeed.

    Silent no-op on anything unexpected (already relative, unreadable, unwritable): a room whose
    pointer could not be fixed is asked for its branch anyway right after this, gets nothing
    back, and is simply left unrenamed rather than guessed at.
    """
    git_file = os.path.join(host_dir, ".git")
    said = _fs.read_text(git_file).strip()
    if not said.lower().startswith("gitdir:"):
        return
    pointed = said.split(":", 1)[1].strip()
    if not pointed.startswith("/"):
        return  # already relative - a second call on the same tree has nothing to do
    name = pointed.rstrip("/").rsplit("/", 1)[-1]
    if not name:
        return
    try:
        _fs.atomic_write(git_file, "gitdir: ../../../%s/.git/worktrees/%s\n" % (project, name))
    except OSError as error:                                          # noqa: BLE001
        _legacy_panel.note_action("worktree pointer NOT fixed", name, str(error)[:160])


def rig_branch_name(project, task, cid):
    """This rig's own readable name for a room's branch: task/<project>-<task-slug>-<id8>.

    The native branch (`openhands/<uuid>`) traces to nothing a person recognises. This one
    traces to the task file that produced it - the same convention `bridge.py`'s own
    `branch_name` uses for Telegram-dispatched work, adapted here to lead with the project,
    since a panel dispatch is always exactly one project rather than a list.
    """
    proj_slug = re.sub(r"[^a-z0-9]+", "-", str(project or "").lower()).strip("-")[:24]
    task_slug = re.sub(r"[^a-z0-9]+", "-", str(task or "").lower()).strip("-")[:28]
    bits = [b for b in (proj_slug, task_slug) if b]
    return "task/%s-%s" % ("-".join(bits) or "task", str(cid)[:8])


# rig-panel-2026-09-27 (owner rule, binding): one branch per task. Its name is chosen once, at the
# task's first dispatch (`rig_branch_name()` above); every later room for the same task - a
# re-dispatch, a fix round, a hand-over - continues that one branch in a fresh worktree instead of
# minting another. Existing duplicates from before this rule (pie-js-15's 902c23b8/0c6429f5) are
# untouched by it - they are legacy, handled by the panel's own attempts/recommendation grouping
# above, never merged or deleted here.
def existing_task_branch(project, task):
    """The branch a still-open previous attempt of this task already holds, or ("", "") when there
    is nothing to continue - in which case the caller mints a branch exactly as it always has.

    Read the bridge's own memory first (`*.goal.json`, which outlives a deleted room), then a live
    canvas conversation's tags for a very fresh panel-dispatched room the bridge has not adopted
    into a goal record yet (`adopt_rooms()`, bridge.py) - the same two sources `raw_rows()` already
    reads for the review list, asked directly here because a full `tasks()` pass (every branch's
    git counts) is far more than a branch name costs.

    rig-panel-2026-09-27-pie-js-15-got-a-third-branch: when more than one attempt is still open,
    the one to continue is picked by `pick_recommended_attempt()` - the review panel's own
    mergeable-then-reviewed-then-healthy-tree-then-newest-then-more-work rule, read here for just
    this task's own candidates rather than recomputed. `existing_task_branch("components/pie-js",
    "pie-js-15-a-placed-object-is-a-dead-end")` used to rank by commits ahead alone, which is why it
    returned 0c6429f5 (2 commits, its own worktree broken) over 902c23b8 (1 commit, the recommended
    attempt by the panel's own rule) - "ahead" is now only this rule's own tie-breaker, so a branch
    with 0 commits never beats one with work, but a branch with more commits never beats the
    recommended one either.
    """
    best_branch, best_cid, best_when = "", "", -1
    seen = []
    carry_names = _parked.open_carry_names(_legacy_panel.PROJECTS_ROOT, project)
    for cid, row in _stores.goals():
        if row.get("review_of") or _mergetruth.is_merged(row) or not row.get("branch"):
            continue
        # a-tasks-branch-carries-its-work: c19f5a55's record had task=None - fall back to the branch name
        if (str(row.get("task") or "") or _taskrelations.task_id_from_branch(project, row.get("branch"))) != task:
            continue
        if project not in (row.get("projects") or []):
            continue
        if _parked.is_carried(dict(row, task=task), carry_names) and not _legacy_panel.git_ok(project, "rev-parse", "--verify", "--quiet", "refs/heads/" + str(row["branch"])):
            continue                       # a stage-0 branch that is gone cannot be continued: the stage is released for a new room
        when = row.get("last_try") or 0
        seen.append((str(row["branch"]), cid, when,
                     row.get("test_green") if isinstance(row.get("test_green"), bool) else None))
    # rig-panel-2026-09-27-pie-js-15-got-a-third-branch: rank every still-open attempt of this task
    # by the same rule the review panel recommends attempts by, not by commits ahead alone - see the
    # docstring above. `dash_rooms()` is the same cached, size-bounded canvas read `tasks()` already
    # pays for `merge_ok`/`reviewed`; `branch_state()` (also cached, per (project, branch)) gives the
    # tree health and the commit count. Bounded to this task's own candidates - normally one or two,
    # never every branch this project has - so this stays far cheaper than a full `tasks()` pass.
    if seen:
        try:
            dash_by_cid = {row["cid"]: row for row in (_dash_rooms.dash_rooms().get("rows") or [])}
        except Exception:                                          # noqa: BLE001
            dash_by_cid = {}
        workdirs = _legacy_panel.room_workdirs()

        def candidate(entry):
            branch, cid, when, green = entry
            state = _legacy_panel.branch_state(project, branch, workdirs.get(cid, ""))
            dash_row = dash_by_cid.get(cid) or {}
            return {"cid": cid, "branch": branch, "updated": when, "ahead": state["ahead"],
                    "test_green": green,
                    "tree_why": state["tree_why"], "isolated": state["isolated"],
                    "merge_ok": bool(dash_row.get("merge_ok")), "reviewed": bool(dash_row.get("reviewed")),
                    "execution_status": str(dash_row.get("status") or ""),
                    "review_verdict": str(dash_row.get("review_verdict") or "")}

        best = _attemptrank.pick_recommended_attempt([candidate(entry) for entry in seen])
        best_branch, best_cid = best["branch"], best["cid"]
    if best_branch:
        return best_branch, best_cid
    try:
        for room in _legacy_panel.canvas_rooms(timeout=45):
            tags = room.get("tags") or {}
            if str(tags.get("task") or "") != task or str(tags.get("project") or "") != project:
                continue
            if tags.get("reviewof") or _mergetruth.tags_merged(tags):
                continue
            branch = str(tags.get("branch") or "")
            if branch:
                return branch, str(room.get("id") or "")[:8]
    except Exception:                                              # noqa: BLE001
        pass
    return "", ""


def worktree_list(project):
    """[(path, branch)] for every worktree git knows about for this project's repository -
    `branch` "" for a detached one. Parsed from `git worktree list --porcelain` rather than
    word-split, since a path can hold a space."""
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    try:
        out = subprocess.run(["git", "-C", root, "worktree", "list", "--porcelain"],
                             capture_output=True, text=True, timeout=30)
    except Exception:                                                # noqa: BLE001
        return []
    found, path = [], ""
    for line in (out.stdout or "").splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):].strip()
        elif line.startswith("branch "):
            ref = line[len("branch "):].strip()
            found.append((path, ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else ""))
        elif not line.strip() and path:
            found.append((path, ""))
            path = ""
    return found


def worktree_path_for_branch(project, branch):
    """The worktree currently holding `branch`, when git still has one registered - "" otherwise."""
    for path, ref in worktree_list(project):
        if ref == branch:
            return path
    return ""


def salvage_broken_worktree(project, branch, old_path, cid):
    """Clause 2: "a broken tree is not a broken branch". The previous attempt's worktree may be
    unreadable (`.git` a directory, `rev-parse` failing - measured on pie-js-15's own 0c6429f5),
    and whatever it holds uncommitted is never dropped silently on the way to a fresh tree: the
    whole directory is tarred to `/root/salvage-<branch-slug>-<cid8>.tgz` first, in whatever state
    it is actually in - reading it apart into tracked/untracked would itself need a working git,
    which is exactly what a broken tree does not have.
    """
    if not old_path or not os.path.isdir(old_path):
        return ""
    slug = re.sub(r"[^a-z0-9]+", "-", str(branch or "salvage").lower()).strip("-")[:60]
    dest = os.path.join(_legacy_panel.SALVAGE_DIR, "salvage-%s-%s.tgz" % (slug or "salvage", str(cid)[:8]))
    try:
        out = subprocess.run(["tar", "-czf", dest, "-C", os.path.dirname(old_path.rstrip("/")),
                             os.path.basename(old_path.rstrip("/"))],
                            capture_output=True, text=True, timeout=180)
        if out.returncode != 0:
            _legacy_panel.note_action("salvage NOT written", str(cid)[:8], (out.stderr or "").strip()[:160])
            return ""
        _legacy_panel.note_action("broken tree salvaged", str(cid)[:8], dest)
        return dest
    except Exception as error:                                      # noqa: BLE001
        _legacy_panel.note_action("salvage NOT written", str(cid)[:8], str(error)[:160])
        return ""


def _worktree_has_more_than_node_modules(path):
    """True when `path` holds anything besides `.git` and `node_modules` - the "worth salvaging"
    test clause 2 asks for, so a worktree that is really just an old `npm install` is not tarred to
    `/root` for no reason. A directory walk, not a git question: the exact worktree this exists for
    (pie-js-15's own 0c6429f5) cannot answer a git question about itself at all (`.git` a plain
    directory)."""
    if not path or not os.path.isdir(path):
        return False
    return (any(name not in (".git", "node_modules") for name in _fs.names(path))
            or not os.access(path, os.R_OK))                           # unreadable reads as "salvage it"


def continue_task_branch(project, task, host_dir, native_branch, cid):
    """Switch this fresh worktree onto a previous, still-open attempt's branch instead of keeping
    the one the canvas just cut - the same primitive a hand-over already uses
    (`bridge.py`'s `switch_to_branch`), mirrored here because the panel's own dispatch runs on this
    host, outside that container, and cannot import it.

    Returns (branch, note, refusal). `branch` and `refusal` are both "" when there was nothing to
    continue (`existing_task_branch()` found no still-open attempt) - the caller mints one exactly
    as it did before this existed. `branch` is "" and `refusal` names why when a previous attempt's
    branch DOES exist but this dispatch could not safely hand it over - a stale worktree that would
    not salvage or release, or the checkout itself failing.

    rig-panel-2026-09-27-pie-js-15-got-a-third-branch: that refusal case used to fall through to
    minting a fresh branch anyway (0c6429f5's own broken worktree could not be released by the old
    inline `worktree remove --force` / `rm -rf` sequence below, silently, because nothing here ever
    checked whether it had worked) - the exact bug the room 76a91fd4 measured. The one sanctioned
    way to a fresh start is the owner's own explicit "з нуля" (`reset_task_branch()`, clause 3);
    everything else that finds an existing branch it cannot continue must refuse the dispatch
    rather than mint a second one.
    """
    branch, source_cid = attempt_to_continue(project, task)
    if not branch:
        return "", "", ""
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    old = worktree_path_for_branch(project, branch)
    if old and os.path.normpath(old) != os.path.normpath(host_dir):
        if _worktree_has_more_than_node_modules(old):
            archive = salvage_broken_worktree(project, branch, old, cid)
            if not archive:
                return "", "", ("could not continue %s: its stale worktree %s holds files that "
                                "could not be salvaged" % (branch, old))
        released, release_why = _release_worktree(root, old)
        if not released:
            return "", "", ("could not continue %s: could not release its worktree %s: %s"
                            % (branch, old, release_why))
        # Verified rather than assumed: `_release_worktree()` can answer "ok" off a `prune` that
        # cleared a stale registration while the directory itself, unregistered but still present,
        # would refuse a second worktree from claiming the branch just the same.
        still = worktree_path_for_branch(project, branch)
        if still:
            return "", "", ("could not continue %s: %s still holds it after release"
                            % (branch, still))
    try:
        out = subprocess.run(["git", "-c", "safe.directory=" + host_dir, "-C", host_dir,
                             "checkout", branch], capture_output=True, text=True, timeout=60)
    except Exception as error:                                     # noqa: BLE001
        return "", "", "could not continue %s: %s" % (branch, str(error)[:160])
    if out.returncode != 0:
        return "", "", "could not continue %s: %s" % (branch, (out.stderr or "").strip()[:160])
    if native_branch and native_branch != branch:
        try:
            subprocess.run(["git", "-c", "safe.directory=" + host_dir, "-C", host_dir,
                            "branch", "-D", native_branch],
                           capture_output=True, text=True, timeout=20)
        except Exception:                                          # noqa: BLE001
            pass
    return branch, "continuing %s's own branch (previous attempt %s)" % (task, source_cid[:8]), ""


ROOM_FAILURES_FILE = os.environ.get("ROOM_FAILURES_OUT", "/var/lib/review-server/room-failures.jsonl")


def room_failure_record(cid8):
    """The last room-failures record for this room, None when there is none or a `resolved` marker
    came after it (the same reading as room-failures' own `read_records()`)."""
    last = None
    for rec in _fs.read_jsonl(ROOM_FAILURES_FILE):
        if str(rec.get("cid8") or "") == cid8:
            last = rec
    return None if not last or last.get("resolved") else last


def _continuation(project, task, rows=None):
    """`(branch, cid8, row, known)`: the walk behind `newest_task_attempt`; `known` is True when the task's records decided (a room of the task with a
    branch, or a merged one, was met), so `attempt_to_continue` does not fall back to the ranked or canvas-tagged branch."""
    rows = _parked.load_rows(_legacy_panel.SNAP_DIR) if rows is None else rows
    known = False
    only = ""                                          # set by a newest room whose work is over: nothing older but ITS branch may be carried on
    for row in reversed(_parked.task_rooms(rows, project, task)):
        if _mergetruth.is_merged(row):
            return "", "", {}, True                    # the task's work went into the base after every older room: their branches are over
        branch = str(row.get("branch") or "")
        if not branch:
            continue
        known = True
        if only and branch != only:
            continue                                   # the walk stopped at a room that was over: an older room's other branch is not what the task went on with
        if row.get("parked"):
            continue                                   # the branch was declined by the owner
        if any(row.get(flag) for flag in _places.OVER_FLAGS):
            only = only or branch                      # abandoned, superseded, closed, retired, handed over, parked for the owner: the newest room's work is over,
            continue                                   # and its (older) siblings on other branches are older still; only a room on this very branch may be carried on
        if _legacy_panel.git_ok(project, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch):
            return branch, str(row.get("_cid") or "")[:8], row, True
    return "", "", {}, known


def newest_task_attempt(project, task, rows=None):
    """`(branch, cid8, row)` of the task's NEWEST attempt that a new room may carry on (the one the rig judges when it decides where a new room starts):
    not the one ranked "recommended" (`existing_task_branch`: mergeable, then reviewed, then newest), whose verdict would follow every later room.
    ("", "", {}) when there is none. THE rule of which branch a new room of a task continues (2026-11-22, the review of 072572fb):
      - newest first, and the walk STOPS at a merged room: the task's work went into the base after it, every older branch is over (continued,
        replaced or rejected before that merge) and carrying one on would bring stale work back;
      - the newest room with a branch whose work is over by a mark of its record (`places.OVER_FLAGS`: retired, closed, abandoned, superseded, handed
        over, parked for the owner) STOPS the walk: an older room's other branch is not carried on behind it (an older room on the same branch still is);
      - a room whose branch the owner declined (`parked`) is skipped;
      - a branch that no longer exists is skipped."""
    return _continuation(project, task, rows)[:3]


def attempt_to_continue(project, task):
    """`(branch, cid8)` of the ONE attempt a new room of `task` is judged on and, when it is good, continues: the task's NEWEST attempt that still has a
    branch (`newest_task_attempt`), else - only when the records know no room of the task with a branch at all (a room the canvas tags and no record
    holds yet) - the ranked one (`existing_task_branch`). `redispatch_base` and `continue_task_branch` both read it, so the branch that was judged is
    the branch that is continued - never a newer attempt judged and an older one handed over, nor an older one picked behind a merge."""
    branch, cid, _row, known = _continuation(project, task)
    if branch and cid:
        return branch, cid
    return ("", "") if known else existing_task_branch(project, task)


def red_gate_carry(project, task, branch, rows):
    """The brief's paragraph for a new room that continues `branch` while the branch's red gate still waits for its fix round (`redgatedue.round_pending`,
    the reason `redispatch_base` continued it): the work there is unverified, not rejected, and what is red is said first - the numbered failing
    lines the round would have carried (`redgatedue.red_gate_note`). "" for any other branch. `rows`: the goal records the dispatch already read."""
    for row in reversed(_parked.task_rooms(rows, project, task)):
        if str(row.get("branch") or "") != branch:
            continue
        reasons = _cause.red_gate_reason(row)
        if not _redgatedue.round_pending(row, reasons):
            return ""
        note = ("The branch you continue holds earlier work that is unverified, not rejected: the rig measured its gate red (room %s) and no fix round "
                "has turned it green yet. Make the gate green first, then go on with the task:\n%s"
                % (str(row.get("_cid") or "?")[:8], _redgatedue.red_gate_note(reasons, carried=True)))
        # studio-room-check-evidence (2026-11-29): the room that continues the branch is told the one command that proves the red on
        # its own head - the audit found a retry passing broad green checks while the line the gate measured red was still red.
        carried = _carryblock.acceptance_note(row)
        return note + (_common.NL + _common.NL + carried if carried else "")
    return ""


# `check_cause` values (`gate.check._record`) that are a defect of the check itself: the named test is missing from what the runner collects. Every other
# cause of an unmeasured check (the rig's own - serverkit unreachable, a retired tree, no worktree -, or a red base) says nothing against the room's work.
CHECK_DEFECT_CAUSES = ("named_test_missing",)


def measure_head_for_redispatch(row, head):
    """What the rig's own measurement of the attempt's head is, for `outcome.attempt_ended_badly`: `unrunnable` when the check was tried on that head and
    the CHECK is what is wrong (`CHECK_DEFECT_CAUSES`); `unmeasured` when the rig could not measure it (its own fault, or the bounded background tries are
    spent): not held against the room; else the measurement is started (`gate.check.measure_in_background`, no new room) and the answer is `pending`."""
    if str(row.get("check_unmeasured_head") or "") and _runverdict.same_head(row.get("check_unmeasured_head"), head):
        return "unrunnable" if str(row.get("check_cause") or "") in CHECK_DEFECT_CAUSES else "unmeasured"
    cid = str(row.get("_cid") or "")
    return _gate_check.measure_in_background(cid, head) if cid and head else "unmeasured"


def redispatch_base(project, task):
    """None when the task's earlier attempt may be continued as it is (the one-branch-per-task rule).
    Otherwise a dict: {"ref": <ref the new room's tree goes onto, "" = refuse>, "kind", "line", "refusal"}.

    a-re-dispatched-task-inherits-the-broken-branch: an earlier room that ended badly (its own outcome,
    a `done` over a red or unmeasured run, or an open room-failures record) is not continued - except a red gate whose own fix round is still
    pending or was never sent (`redgatedue.round_pending`) on a room that did not say it failed: that work is unverified, not rejected, and is
    continued. The new room
    gets a branch of its own name, cut from the project's working branch (`base_branch()`, the merge
    gate's `into`) - or from the old room's `refs/rig/best/<cid>` checkpoint when its measured run beat the
    old tip's. The old branch is never touched. The rules are `rigcore.outcome`'s; this only reads facts.
    """
    if _legacy_panel._attempt_ended_badly is None:
        return None
    branch, source = attempt_to_continue(project, task)
    if not branch:
        return None
    full, row = source, {}
    names = [n for n in _fs.names(_legacy_panel.SNAP_DIR, ".goal.json") if n.startswith(source)]
    if names:
        full = names[0][: -len(".goal.json")]
        row = _stores.goal(full)
    if (_redgatedue.round_pending(row) and str(row.get("outcome") or "").strip().lower() not in _outcome.BAD_OUTCOMES
            and not room_failure_record(str(source)[:8])):
        # a red gate whose fix round is pending or was never sent did NOT end badly: its work is unverified, not rejected (2026-11-21: four rooms of one
        # stage, each cut fresh from the base over a `done` with a red check whose round waited for a lane). It is continued; the brief says what is red.
        # Only that judgement ("a done over a red run") gives way: a room that said itself it did not solve the task, or an open room-failures record, still does not.
        _legacy_panel.note_action("redispatch: continues an unverified branch", str(source)[:8],
                                  "%s: its gate is red and its fix round is pending or was not sent - not a bad end" % branch)
        return None
    tip = _legacy_panel.git(project, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch).strip()
    row = dict(row, _cid=full)
    answers = []

    def measure(record, head):
        answers.append(measure_head_for_redispatch(record, head))
        return answers[-1]
    why = _legacy_panel._attempt_ended_badly(row, room_failure_record(str(source)[:8]), tip, measure)
    if not why and "pending" in answers:
        # its check is being measured: the tree is not handed over meanwhile (a room taking the branch would release the very worktree the measurement runs in).
        # The dispatch is refused and asked again; the measurement is bounded (`gate.check.BG_TRIES`), after which the attempt is judged without it.
        return {"ref": "", "kind": "", "line": "", "refusal": "attempt %s: its check is being measured on the head %s - no room takes the branch until it is" % (branch, tip[:12])}
    if not why:
        note = _outcome.soft_quote_note(row, tip)
        if note:
            _legacy_panel.note_action("redispatch: done proven by the rig's own run", str(source)[:8], note[:200])
        return None
    target = _legacy_panel.base_branch(project)
    if not target:
        return {"ref": "", "kind": "", "line": "", "refusal": "earlier attempt %s ended badly (%s) and the "
                "project has no working branch to start over from" % (branch, why)}
    tip_failed = None
    # the failed count of the tip counts only when the run measured the tip (`common.runverdict`: a run with no head measured nothing of it)
    if _runverdict.same_head(row.get("test_head"), tip):
        tip_failed = _legacy_panel._run_failed_count(row.get("test_line"), row.get("test_green"))
    best = None
    sha = _legacy_panel.git(project, "rev-parse", "--verify", "--quiet", "refs/rig/best/%s" % full).strip() if len(full) > 8 else ""
    if re.fullmatch(r"[0-9a-f]{7,40}", sha):
        snap = [s for s in (row.get("round_snapshots") or [])
                if sha.startswith(str(s.get("head") or "-")) or str(s.get("head") or "-").startswith(sha)]
        best = {"ref": "refs/rig/best/%s" % full, "sha": sha,
                "failed": snap[-1].get("failed") if snap else None}
    picked = _legacy_panel._choose_base(target, {"failed": tip_failed}, best,
                          "рання кімната %s закінчила погано: %s" % (str(source)[:8], why))
    picked["refusal"] = ""
    return picked


def carried_base(project, task):
    """None when `task` takes no stage-0 test in: no `carried_from:`, or that stage is no longer open (its test is in the base).
    Otherwise `{"sha", "line", "refusal"}`: `task` is the LAST stage of a split whose stage 0 is never merged alone. Its room is cut from the
    current base, which already holds the stages merged before it, and the approved stage-0 head `sha` is merged into it
    (`merge_stage0_head`): the same for every kind of start (the base, a better checkpoint, a continued branch, "from scratch"). `sha` is the
    head recorded at the approval (`parked.carried_sha`), never the branch name: the branch may move afterwards. `refusal` when no stage-0 room
    is approved with a head that still exists: the stage must not start on a base that lacks the test it is measured by. The dispatcher then
    holds it on `depends_on` and releases stage 0 for a new room (`rig-autodispatch owner_hold`)."""
    facts = _taskrelations.task_file_facts(os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS", task + ".md"))
    stage0 = str(facts.get("carried_from") or "").strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9\-]{6,}", stage0) or not os.path.isfile(os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS", stage0 + ".md")):
        return None
    room = _parked.carried_room(_parked.load_rows(_legacy_panel.SNAP_DIR), project, stage0, _legacy_panel.PROJECTS_ROOT)
    if not room:
        return {"sha": "", "line": "",
                "refusal": "stage %s has no approved room whose head still exists: this stage waits for a new stage 0 and does not start without its test" % stage0}
    sha = _parked.carried_sha(room)
    return {"sha": sha, "refusal": "", "line": _i18n.t("dispatch.carried_base", sha=sha[:12], branch=str(room.get("branch") or ""),
                                                      room=str(room.get("_cid") or "?")[:8])}


def merge_stage0_head(workdir, sha):
    """`(state, note)` after the approved stage-0 head `sha` is made part of the room tree `workdir` (run through the canvas's own shell, so
    the files stay the room's). `state` is `in` (already an ancestor), `merged`, `conflict` (git stopped on conflicting files; the merge was
    aborted, the tree is as it was) or `fault` (the rig could not do it: no tree, a canvas error or timeout, a repository hook, local changes -
    nothing the owner resolves in the code, so the caller retries instead of parking)."""
    if not re.fullmatch(r"[0-9a-f]{7,40}", sha or "") or not _dispatch_config.canvas_tree_path(workdir):
        return "fault", "no tree or no head to merge (%r, %r)" % (workdir, sha)
    script = ("cd %s || exit 1; "
              "if git merge-base --is-ancestor %s HEAD; then echo MERGE:in; "
              "elif git -c user.name=rig -c user.email=rig@localhost merge --no-edit %s >/dev/null 2>&1; then echo MERGE:merged; "
              'else if [ -n "$(git ls-files -u)" ]; then K=conflict; else K=fault; fi; git merge --abort >/dev/null 2>&1; echo MERGE:$K; fi'
              % (workdir, sha, sha))
    try:
        out = _legacy_panel.post_json(_legacy_panel.CANVAS + "/api/bash/execute_bash_command", {"command": script, "timeout": 180}, timeout=200) or {}
    except Exception as error:                                     # noqa: BLE001
        return "fault", "canvas shell refused: %s" % str(error)[:120]
    text = str(out.get("stdout") or "") + str(out.get("stderr") or "")
    for state in ("in", "merged"):
        if "MERGE:" + state in text:
            return state, "stage-0 head %s %s" % (sha[:12], "was already in the tree" if state == "in" else "merged into the tree")
    if "MERGE:conflict" in text:
        return "conflict", "stage-0 head %s conflicts with the tree; the merge was aborted" % sha[:12]
    return "fault", "stage-0 head %s did not merge into the tree and git named no conflict (%s); the merge was aborted" % (
        sha[:12], " ".join(text.split())[:100] or "no answer")


def hold_stage0_carry(project, task, cid, workdir, branches, keyed, why, fault=False):
    """The last stage cannot take the approved stage-0 head in. A real git conflict parks the task once (hold code `carry_conflict`, lifted
    by the owner's `cleared_on:`) so the dispatcher does not make another room every tick, says it once, and drops the room made for it.
    A rig fault (`fault`: a canvas error or timeout, a hook, no tree of its own) is the rig's to retry: the room is dropped, nothing is parked,
    nobody is told, and the answer is a 503 the dispatcher treats as transient, so the next tick tries again."""
    if not fault:
        _parked.park(_legacy_panel.SNAP_DIR, project, task, "carry_conflict", why, cid, "")
    gone = _roomguard.drop_unguarded_room(cid, project, workdir, branches, keyed)
    _legacy_panel.note_action("dispatch %s: stage-0 test not carried" % ("RETRY" if fault else "HELD"), "%s/%s" % (project, task), "%s - %s" % (why, gone))
    if fault:
        return {"ok": False, "cid": cid, "error": why[:300]}, 503
    _roomstops.rig_notify_rooms("%s/%s: %s (room %s dropped: %s)" % (project, task, why, cid[:8], gone))
    return {"ok": False, "cid": cid, "error": why[:300]}, 409


# rig-repo-2026-09-27-reset-task-branch-fails-on-a-stale-worktree: `git branch -f <b> <base>` refuses
# outright - "fatal: cannot force update the branch '<b>' checked out at '<path>'" - the moment any
# worktree still has that branch checked out, stale or not (a room whose teardown never ran
# `git_finish_branch`, a worktree left behind by a crash). Found by the test agent, not from a
# specific live incident - handled here rather than left to `reset_task_branch`'s own caller, the
# same way it already recovers from every other partial-git-state it can name.
def _worktree_holding_branch(root, branch):
    """The path of the worktree that currently has `branch` checked out, or "" - `git worktree list
    --porcelain` (the same source `worktree_branch()` above already reads), one stanza per worktree,
    `worktree <path>` then `branch refs/heads/<name>`."""
    try:
        out = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root,
                             "worktree", "list", "--porcelain"], capture_output=True, text=True, timeout=30)
    except Exception:                                                  # noqa: BLE001
        return ""
    if out.returncode != 0:
        return ""
    here = ""
    want = "refs/heads/%s" % branch
    for line in (out.stdout or "").splitlines():
        if line.startswith("worktree "):
            here = line[len("worktree "):].strip()
        elif line.startswith("branch ") and line[len("branch "):].strip() == want:
            return here
    return ""


def _worktree_is_dirty(path):
    """True when `path` has uncommitted changes, untracked files, or could not even be asked (the
    safest reading of "unknown" here is "salvage it" - never silently drop something that might
    hold work)."""
    try:
        status = subprocess.run(["git", "-c", "safe.directory=" + path, "-C", path,
                                 "status", "--porcelain"], capture_output=True, text=True, timeout=30)
    except Exception:                                                  # noqa: BLE001
        return True
    if status.returncode != 0:
        return True
    return bool((status.stdout or "").strip())


def _salvage_worktree(path, branch):
    """A tar.gz of `path`, beside it, before it is ever removed - the "salvaging" the task asks
    for. Returns the archive's path, or "" on failure (the caller must not remove anything it could
    not first save). Named by branch and a timestamp: a second reset of the same task's branch
    tomorrow must not silently overwrite today's salvage."""
    parent = os.path.dirname(path.rstrip("/")) or "/tmp"
    safe_branch = re.sub(r"[^A-Za-z0-9._-]+", "_", branch).strip("_") or "branch"
    dest = os.path.join(parent, ".worktree-salvage-%s-%d.tar.gz" % (safe_branch, int(time.time())))
    try:
        made = subprocess.run(["tar", "-czf", dest, "-C", parent, os.path.basename(path.rstrip("/"))],
                              capture_output=True, text=True, timeout=180)
    except Exception:                                                  # noqa: BLE001
        return ""
    if made.returncode != 0 or not os.path.isfile(dest):
        return ""
    return dest


def _release_worktree(root, path):
    # worktree-removal-gets-ten-minutes: a big room tree on NFS takes longer than 60 s to remove.
    """(ok, why): `path` no longer registered against `root`'s repository, so a branch it held can
    be force-updated or checked out elsewhere. `worktree remove --force` first (the ordinary case,
    the directory still exists and git can read it).

    When that refuses because the directory itself is what is wrong with it - pie-js-15's own
    0c6429f5, `.git` a plain directory, "is not a .git file" (also matched by git's own "unable to
    stat" for the same family of corruption) - the directory is removed directly (the caller must
    have salvaged anything worth keeping first; this never drops work on its own) and a second,
    scoped `worktree remove --force <path>` clears the now-dangling registration - never a bare
    `worktree prune`, which would sweep every OTHER registration in the same project too
    (rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees). Anything else
    `worktree remove --force` refuses for - a *locked* worktree above all ("cannot remove a locked
    working tree") - is refused here too, never wiped: a lock is the rig's own signal that an agent
    may still be standing in that tree, and forcing it off would drop whatever it has not committed
    yet.

    Kept as the one place both `reset_task_branch()` (clause 3) and `continue_task_branch()` ask -
    the release used to be inlined twice, once per caller, and only one of the two copies knew
    about the broken-directory case."""
    # stop-before-remove: the room that stands in this tree is stopped first, never left running over a deleted working_dir.
    # rig-room-2026-10-19: a stop the canvas does not confirm keeps the tree.
    if not _roomstops.stop_room_before_removal(_roomstops._room_of_tree(path), who="panel-release"):
        return False, "the room standing in this tree is still running after the stop - its tree is kept"
    # A tree the rig itself locked for a review, a preview or a merge (`rigcore.git.lock_tree_script`, reason `rig: ...`)
    # is the rig's to release when the owner abandons the branch; any other lock still refuses below.
    try:
        listing = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "worktree", "list", "--porcelain"],
                                 capture_output=True, text=True, timeout=60, env=dict(os.environ, LC_ALL="C", LANG="C")).stdout
        for block in listing.split("\n\n"):
            lines = block.splitlines()
            if lines and lines[0] == "worktree " + path and any(
                    ln.startswith("locked " + _rigcore_git.TREE_LOCK_PREFIX) for ln in lines):
                subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "worktree", "unlock", path],
                               capture_output=True, text=True, timeout=60)
    except Exception:                                                  # noqa: BLE001 - the remove below says what is wrong
        pass
    try:
        # release-worktree-speaks-c-locale: the markers below are git's English text - force it.
        removed = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root,
                                 "worktree", "remove", "--force", path],
                                capture_output=True, text=True, timeout=600,
                                env=dict(os.environ, LC_ALL="C", LANG="C"))
    except Exception as error:                                         # noqa: BLE001
        return False, str(error)[:160]
    if removed.returncode == 0:
        return True, ""
    stderr = removed.stderr or ""
    # release-worktree-repairs-a-link-that-does-not-point-back: a .git file whose admin link no longer
    # matches (2026-09-28, 15b65f2a) - `worktree repair` first, then remove again.
    if "does not point back" in stderr:
        try:
            subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "worktree", "repair", path],
                           capture_output=True, text=True, timeout=600,
                           env=dict(os.environ, LC_ALL="C", LANG="C"))
            again = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root,
                                    "worktree", "remove", "--force", path],
                                   capture_output=True, text=True, timeout=600,
                                   env=dict(os.environ, LC_ALL="C", LANG="C"))
        except Exception as error:                                     # noqa: BLE001
            return False, str(error)[:160]
        if again.returncode == 0:
            return True, ""
        stderr = again.stderr or stderr
    if not any(marker in stderr for marker in ("is not a .git file", "unable to stat", "does not point back")):
        return False, stderr.strip()[:200] or "git worktree remove --force failed"
    if os.path.isdir(path):
        try:
            wiped = subprocess.run(["rm", "-rf", "--", path], capture_output=True, text=True, timeout=60)
        except Exception as error:                                     # noqa: BLE001
            return False, str(error)[:160]
        if wiped.returncode != 0:
            return False, ((wiped.stderr or "").strip() or stderr.strip())[:200]
    # rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: NEVER a bare
    # `git worktree prune` to clear the now-dangling registration - that sweeps every registration in
    # the whole project, including one recorded under a different host's own path view (109's own
    # /mnt/mega, the app host's /opt/data/cloud/mega/Domains, the canvas container's /workspace),
    # which reads as gone from THIS process's view even while it is a live room's own worktree. A
    # second, scoped `worktree remove --force <path>` - naming only the one entry this call was asked
    # to release - clears it just the same: proven live to deregister an admin entry cleanly even when
    # the directory it names is now entirely missing (which is exactly the case just above, having
    # just `rm -rf`'d it), with no special case needed.
    try:
        cleared = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root,
                                  "worktree", "remove", "--force", path],
                                 capture_output=True, text=True, timeout=60,
                                 env=dict(os.environ, LC_ALL="C", LANG="C"))
    except Exception as error:                                         # noqa: BLE001
        return False, str(error)[:160]
    if cleared.returncode == 0:
        return True, ""
    return False, (stderr.strip() or (cleared.stderr or "").strip())[:200]


def base_with_stage0(project, base, sha):
    """`(commit, why)`: the commit a branch of the last stage is reset to, `base` with the approved stage-0 head `sha` merged in - made without
    a work tree (`git merge-tree`), so nothing is checked out and no file changes owner. `base` itself when it already holds `sha`, `sha` when
    `base` is behind it. `("", why)` on a conflict or a git that cannot do it; the reset is then refused."""
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    if _legacy_panel.git_ok(project, "merge-base", "--is-ancestor", sha, base):
        return base, ""
    if _legacy_panel.git_ok(project, "merge-base", "--is-ancestor", base, sha):
        return sha, ""
    try:
        merged = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "merge-tree", "--write-tree", base, sha],
                                capture_output=True, text=True, timeout=120)
        tree = (merged.stdout or "").splitlines()[0].strip() if merged.returncode == 0 and merged.stdout else ""
        made = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "-c", "user.name=rig", "-c", "user.email=rig@localhost",
                               "commit-tree", tree, "-p", base, "-p", sha, "-m", "Merge approved stage-0 head %s" % sha[:12]],
                              capture_output=True, text=True, timeout=60) if tree else None
    except Exception as error:                                     # noqa: BLE001
        return "", "could not merge the stage-0 head %s into %s: %s" % (sha[:12], base, str(error)[:120])
    if not made or made.returncode != 0 or not (made.stdout or "").strip():
        return "", "the stage-0 head %s does not merge into %s (conflict, or git cannot merge without a tree)" % (sha[:12], base)
    return made.stdout.strip(), ""


def reset_task_branch(project, task):
    """Clause 3, "з нуля": the owner's own explicit choice to abandon what a task's one branch
    holds and start it over - never done by an agent on its own, and never a second branch. The
    old head is not dropped: `attempt/<task>/<n>` tags it first (the next free `n`, so a second
    "з нуля" on the same task does not overwrite the first tag), then the branch itself is reset
    to the project's base - for the last stage of a split, the base with the approved stage-0 head merged in (`base_with_stage0`), and an
    unknown head refuses the reset. `continue_task_branch()`, called right after this by the caller,
    finds the very same branch name - now sitting at base - and hands the fresh worktree that,
    exactly the way an ordinary continuation works.

    Returns (ok, note). Never partial in a way that loses work: if the tag fails, the branch is
    not touched at all - and if a stale worktree still holds the branch and cannot be salvaged, the
    branch is not force-updated either (see `_worktree_holding_branch()` below).
    """
    branch, _source_cid = existing_task_branch(project, task)
    if not branch:
        # no branch yet: a new room already starts from the clean base, so "from a clean base" is that start - not a refusal (2026-10-25: the
        # owner's "from a clean base" on two given-up tasks that never had a room answered "no branch, nothing to reset")
        return True, "no branch yet: the room starts from the base"
    base = _legacy_panel.base_branch(project)
    if not base:
        return False, "не визначив базову гілку проєкту %s" % project
    carried = carried_base(project, task)
    if carried:                                    # never a plain base for a stage that is measured by the stage-0 test
        base, why = base_with_stage0(project, base, carried["sha"]) if not carried["refusal"] else ("", carried["refusal"])
        if not base:
            return False, why
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    n = 1
    while _legacy_panel.git_ok(project, "rev-parse", "--verify", "--quiet", "refs/tags/attempt/%s/%d" % (task, n)):
        n += 1
    tag = "attempt/%s/%d" % (task, n)
    try:
        tagged = subprocess.run(["git", "-C", root, "tag", tag, branch],
                                capture_output=True, text=True, timeout=30)
    except Exception as error:                                       # noqa: BLE001
        return False, "не позначив старий head тегом %s: %s" % (tag, str(error)[:160])
    if tagged.returncode != 0:
        return False, "не позначив старий head тегом %s: %s" % (tag, (tagged.stderr or "").strip()[:160])
    salvage_note = ""
    stale_path = _worktree_holding_branch(root, branch)
    if stale_path:
        if _worktree_is_dirty(stale_path):
            archive = _salvage_worktree(stale_path, branch)
            if not archive:
                return False, ("позначив старий head тегом %s, але гілку %s досі тримає робоче "
                               "дерево %s (не порожнє) - не зміг зберегти його архівом, тому не "
                               "скидаю" % (tag, branch, stale_path))
            salvage_note = " (застаріле робоче дерево збережено: %s)" % archive
        released, release_why = _release_worktree(root, stale_path)
        if not released:
            return False, ("позначив старий head тегом %s%s, але не зміг звільнити робоче дерево "
                           "%s: %s" % (tag, salvage_note, stale_path, release_why))
    try:
        moved = subprocess.run(["git", "-C", root, "branch", "-f", branch, base],
                               capture_output=True, text=True, timeout=30)
    except Exception as error:                                       # noqa: BLE001
        return False, ("позначив старий head тегом %s%s, але гілку %s не скинув: %s"
                       % (tag, salvage_note, branch, str(error)[:160]))
    if moved.returncode != 0:
        return False, ("позначив старий head тегом %s%s, але гілку %s не скинув: %s"
                       % (tag, salvage_note, branch, (moved.stderr or "").strip()[:160]))
    return True, ("гілку %s скинуто на %s (%s)%s; старий head лишився на тегу %s"
                  % (branch, base, project, salvage_note, tag))


__all__ = ['HOOKS_SOURCE', 'ROOM_FAILURES_FILE', '_has_ref', '_release_worktree', '_salvage_worktree', '_worktree_has_more_than_node_modules', '_worktree_holding_branch', '_worktree_is_dirty', 'base_with_stage0', 'attempt_to_continue', 'branch_holds_work', 'carried_base', 'continue_task_branch', 'existing_task_branch', 'hold_stage0_carry', 'merge_stage0_head', 'newest_task_attempt', 'own_checkout', 'red_gate_carry', 'redispatch_base', 'repo_can_branch', 'reset_task_branch', 'rig_branch_name', 'room_failure_record', 'room_left_nothing', 'room_preflight', 'salvage_broken_worktree', 'worktree_branch', 'worktree_fix_pointer', 'worktree_list', 'worktree_path_for_branch']
