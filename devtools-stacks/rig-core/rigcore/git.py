"""`rigcore.git` - worktree, branch, claim and commit operations (container-side, L4; design section
3.1, docs/research/2026-09-29-rig-core-module-design.md). `safe_prune_command()` (the
rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees fix) landed first, ahead
of step 10's own move, because it was a behaviour fix rather than a move; the 50 functions below it
(`branch_head`, `git_commit_task`, `claim_of`, `release_claims`, `attach_branch`/`detach_branch`,
`drop_empty_branch`, `task_home`, `junk_pathspecs`, `merge_target`, `project_demo`, `warm_tree`,
`tree_teardown`, ...) are step 10's own move.

rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: bridge.py's own git
process for `git worktree prune` never runs locally - it only exists inside the canvas sandbox,
reached through `oh_post("/bash/execute_bash_command", ...)`. That sandbox sees only one of this
rig's known path views (the canvas container's own /workspace and /projects; the application host's
/opt/data/cloud/mega/Domains, what `git worktree add` run there records; 109's own /mnt/mega mount).
A bare `git worktree prune` there is exactly the bug 49441df fixed for `rig-worktree-gc` (Python) and
`sk-worktree` (POSIX shell): it trusts whichever ONE view wrote a registration's recorded path, and
deregisters anything whose spelling that view cannot resolve - even when the directory is fully
intact under a different view. Measured 2026-09-29: room 5ef39913 (still running at the time) lost
its worktree registration and `.git` link this way, and kontrl-tariff-34's worktree 16e641ba lost its
branch the same way, earlier the same day.

`safe_prune_command()` below is the same rule, reimplemented as a self-contained POSIX shell script
text - bridge.py has no local process to run Python safety logic in, only a string it hands to the
canvas's bash tool - function-for-function the same as sk-worktree's own `safe_worktree_prune()`
(49441df), so rig-worktree-gc, sk-worktree and bridge.py all apply one identical rule, even though
each runs it a different way (a local `os.path.isdir` scan, a POSIX shell function, and a shell
script text built by this module and shipped over `execute_bash_command`, respectively)."""

import hashlib
import json
import os
import re
import shlex
import subprocess
import threading
import time
from datetime import datetime, timezone

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.backend as _backend
import rigcore.common.checkpointref as _checkpointref
import rigcore.common.basebranch as _basebranch
import rigcore.common.config as _config
import rigcore.common.diskcache as _diskcache
import rigcore.common.filestore as _fs
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.projectlist as _projectlist
import rigcore.common.secretmask as _secretmask
import rigcore.common.taskdone as _taskdone
import rigcore.common.taskfile as _taskfile
import rigcore.common.text as _text
from rigcore import findings as _findings
from rigcore import notify as _notify
from rigcore import previewgc as _previewgc
from rigcore import records as _records
from rigcore import serverkit as _serverkit

# Every path view this rig is known to record a worktree registration under (49441df): the canvas's two mounts, the app host's path,
# this host's, and every alias of the projects root - `rigcore.common.config.view_roots()`, the same list `rigconf.view_roots()` gives
# sk-worktree's PRUNE_VIEW_ROOTS and rig-worktree-gc's VIEW_ROOTS (tests/test_rigcore_git_safe_prune.py).
VIEW_ROOTS_DEFAULT = _config.view_roots()


def prune_view_roots():
    """The rig's known path-view roots, overridable the same way sk-worktree's own
    `SK_PRUNE_VIEW_ROOTS` and rig-worktree-gc's own `RIG_WORKTREE_GC_VIEW_ROOTS` already are
    (49441df) - so a test, or a host gaining a new view, never needs to patch source to prove or
    extend this."""
    raw = os.environ.get("RIG_BRIDGE_PRUNE_VIEW_ROOTS")
    if not raw:
        return VIEW_ROOTS_DEFAULT
    roots = [r for r in raw.split() if r]
    return tuple(roots) if roots else VIEW_ROOTS_DEFAULT


def safe_prune_command(repo, view_roots=None):
    """A POSIX shell command that replaces a bare `git -C <repo> worktree prune`: reads every
    registration `git worktree list --porcelain` reports and removes - one at a time, by its own
    recorded spelling, via `git worktree remove --force` (proven live, 49441df, to clear an admin
    entry cleanly even when its directory is already missing - the same outcome a bare `prune` would
    reach for that one entry, just without the blind sweep of every other one alongside it) - only
    the ones whose recorded path resolves under none of `view_roots` (default: `prune_view_roots()`),
    and does not resolve as its own literal path either. A locked entry, or a path with no
    `.worktrees/` segment (a project's own primary checkout), is never a candidate.

    Returned as one shell statement, safe to splice into a larger `;`-joined `execute_bash_command`
    string the way bridge.py's own worktree call sites already build one - see
    `release_task_worktree` and `drop_empty_branch`."""
    roots = " ".join(shlex.quote(r) for r in (view_roots if view_roots is not None else prune_view_roots()))
    repo_q = shlex.quote(str(repo))
    return (
        "git -C %s worktree list --porcelain | {\n"
        "  swp_path=\"\"; swp_locked=0\n"
        "  swp_flush() {\n"
        "    [ -n \"$swp_path\" ] || return 0\n"
        "    case \"$swp_path\" in */.worktrees/*) : ;; *) return 0 ;; esac\n"
        "    [ \"$swp_locked\" = 1 ] && return 0\n"
        "    swp_suffix=$(printf '%%s\\n' \"$swp_path\" | sed -n 's#.*/\\(\\.worktrees/.*\\)#\\1#p')\n"
        "    [ -n \"$swp_suffix\" ] || return 0\n"
        "    for swp_root in %s; do [ -d \"$swp_root/$swp_suffix\" ] && return 0; done\n"
        "    [ -d \"$swp_path\" ] && return 0\n"
        "    git -C %s worktree remove --force \"$swp_path\" >/dev/null 2>&1\n"
        "  }\n"
        "  while IFS= read -r swp_line; do\n"
        "    case \"$swp_line\" in\n"
        "      \"worktree \"*) swp_flush; swp_path=\"${swp_line#worktree }\"; swp_locked=0 ;;\n"
        "      \"locked\"*) swp_locked=1 ;;\n"
        "      \"\") swp_flush; swp_path=\"\" ;;\n"
        "    esac\n"
        "  done\n"
        "  swp_flush\n"
        "}"
    ) % (repo_q, roots, repo_q)


def worktree_rebase_to_local(tree, project, branch, native_branch):
    """Put a native tree onto our default branch and give the branch a readable name.

    The server cuts the branch from `origin/<default>` after a fetch. In kontrl, origin is GitHub, which we do
    not push to: it stands on a commit from 2023, while our master is 352 commits further on and holds
    everything merged today. So immediately after creation — a `reset --hard` onto the local default branch,
    and only then does the task get its text.

    Returns `(ok, observed_native_branch)`. rig-canvas-25: the name reported back is asked of git
    (`OLD:`, captured before the reset/rename), not assumed from the caller's guess at the SDK's
    own `openhands/<uuid>` convention - `git branch -m <new>` renames whatever is actually
    checked out regardless, so nothing about the rename itself depended on the guess being right,
    but the tag recorded afterwards used to.
    """
    canon = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    # The same directory under the name the application host knows it by — that is where gc works and the tests run.
    # rig-bridge-43: the room's checkout itself, under the name the application host knows it by -
    # not its parent. `tree` is the `workspace.working_dir` the canvas reported, i.e. already exactly
    # that directory. This used to drop the last segment here and the printf below pasted the whole
    # project name back on, so `components/vue-block-builder` was registered at
    # `<trees>/<cid>/components/vue-block-builder` while the checkout is `<trees>/<cid>/vue-block-builder`.
    # rig-bridge-45: the one site that knew this translation now shares it. The mapping is unchanged;
    # it simply lives in worktree_on_host above, where the teardown paths can reach it too.
    tree_on_host = _records.worktree_on_host(str(tree).rstrip("/"))
    script = _common.NL.join([
        "cd %s" % tree,
        'echo "OLD:$(git branch --show-current)"',
        # a-room-is-cut-from-the-working-branch: the project's working branch, by the one rule
        # base_branch_cmd holds (declared, else what the main tree stands on, else master/main).
        base_branch_cmd(canon),
        'git reset --hard "$BASE" 2>&1 | tail -1',
        "git branch -m %s 2>&1 | tail -1" % branch,
        # The name of the bookkeeping directory is the last segment of what .git points at.
        "NAME=$(sed -n 's/^gitdir: //p' .git | sed 's:.*/::')",
        # The tree's pointer relative: an absolute one is right only from the side that wrote it.
        "printf 'gitdir: ../../../%s/.git/worktrees/%%s\\n' \"$NAME\" > .git" % project,
        # And the record in the repository by the application host's path: otherwise `git worktree prune` there
        # removes this registration as dead, together with the agent's work. Canvas sees this path too.
        "printf '%s/.git\\n' > %s/%s/.git/worktrees/$NAME/gitdir"
        % (tree_on_host, _config.CANVAS_PROJECT_ROOT, project),
        'echo "BRANCH:$(git branch --show-current)"',
        'echo "HEAD:$(git rev-parse --short HEAD)"',
        'echo "BASE:$BASE"',
    ])
    out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 180}) or {}
    text = str(out.get("stdout") or "") + str(out.get("stderr") or "")
    marks = {"OLD": "", "BRANCH": "", "HEAD": "", "BASE": ""}
    for line in text.splitlines():
        for key in marks:
            if line.startswith(key + ":"):
                marks[key] = line.split(":", 1)[1].strip()
    if marks["BRANCH"] != branch:
        _common.log("дерево:", "гілку не перейменував: у дереві %s (хотіли %s)"
            % (marks["BRANCH"] or "?", branch))
        return False, ""
    _common.log("дерево:", "%s на %s (%s), було %s" % (branch, marks["BASE"] or "?",
                                               marks["HEAD"] or "?", marks["OLD"] or native_branch))
    return True, (marks["OLD"] or native_branch)


def _subdirs(path):
    """Directory names directly under `path`. Paged: limit above 100 makes the endpoint 500."""
    names, page, guard = [], None, 0
    while guard < 10:
        guard += 1
        q = "/file/search_subdirs?path=%s&limit=100" % path
        if page:
            q += "&page_id=%s" % page
        d = _canvas.oh_get(q) or {}
        names.extend(i.get("name") for i in (d.get("items") or []) if i.get("name"))
        page = d.get("next_page_id")
        if not page:
            break
    return names


def _discover_projects():
    """Project paths relative to the workspace root, one level deep inside container dirs."""
    if not _backend.is_canvas():
        return list(_config.PROJECT_FALLBACK)
    try:
        top = [n for n in _subdirs(_config.CANVAS_PROJECT_ROOT) if n not in PROJECT_SKIP]
    except Exception:
        return list(_config.PROJECT_FALLBACK)
    def children(container):
        try:
            return _subdirs(_config.CANVAS_PROJECT_ROOT + "/" + container)
        except Exception:                                         # noqa: BLE001 - the container stands in for what is inside it
            return None
    # What a project is - no dot-directory, containers one level deep - is `common.projectlist`'s; the names come from the canvas's file API here.
    return _projectlist.project_paths(top, children) or list(_config.PROJECT_FALLBACK)


def mentioned_projects(text, known=None):
    """Known projects this text names, by their last path segment, in order of first mention.

    Matches whole words only (`-`/`_`/`@` count as part of a word here, so "php-foundation" cannot
    cross-match "@foundation"'s bare "foundation" leaf) and skips leaves under 3 characters — short
    enough to false-match on ordinary words.
    """
    known = known if known is not None else known_projects()
    low = (text or "").lower()
    hits = []
    for path in known:
        leaf = path.rsplit("/", 1)[-1].lstrip("@").lower()
        if len(leaf) < 3:
            continue
        m = re.search(r"(?<![a-z0-9_@-])%s(?![a-z0-9_@-])" % re.escape(leaf), low)
        if m:
            hits.append((m.start(), path))
    hits.sort()
    seen, out = set(), []
    for _, path in hits:
        if path not in seen:
            seen.add(path)
            out.append(path)
    return out


def known_projects():
    return _common.cached("projects", 300, _discover_projects) or list(_config.PROJECT_FALLBACK)


def tree_state(projects):
    """The state of the tree: path -> the volume of changes.

    Not a status mark but the size of the edit. A file that was already `M` before the run stays `M` however many
    times it is rewritten — so by the marks a run's own work on other files was invisible, and there are a hundred
    and eighty such files in the tree. `--numstat` changes together with the contents.
    """
    seen = {}
    for project in (projects or []):
        root = _config.CANVAS_PROJECT_ROOT + "/" + project
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": ("git -C %s diff --numstat; echo ---; "
                                       "git -C %s ls-files --others --exclude-standard" % (root, root)),
                           "timeout": 90}) or {}
            text = str(out.get("stdout") or out.get("output") or "")
        except Exception as e:                                    # noqa: BLE001
            _common.log("знімок дерева:", str(e)[:120])
            continue
        tracked, _, untracked = text.partition("---")
        for line in tracked.splitlines():
            parts = line.split("\t")
            if len(parts) >= 3:
                seen["%s/%s" % (project, parts[2].strip())] = "%s+%s-" % (parts[0], parts[1])
        for line in untracked.splitlines():
            name = line.strip()
            if name:
                seen["%s/%s" % (project, name)] = "new"
    return seen


def snapshot_tree(cid, projects):
    """Remember the state of the tree before the work. Quietly: without a snapshot the work must go on anyway."""
    if not projects:
        return
    try:
        _fs.write_json(os.path.join(_config.SNAP_DIR, cid + ".json"),
                       {"projects": list(projects), "files": tree_state(projects)}, ensure_ascii=False)
    except Exception as e:                                        # noqa: BLE001
        _common.log("знімок дерева:", str(e)[:120])


def git_secrets_in_staged(root):
    """The lines of a prepared diff that look like live keys. Empty means it can be committed."""
    out = _canvas.oh_post("/bash/execute_bash_command",
                   {"command": "git -C %s diff --cached -U0" % root, "timeout": 120}) or {}
    text = str(out.get("stdout") or out.get("output") or "")
    return _secretmask.find(text)


def hygiene_task_names_file(cid, filename):
    """Whether the room's own title/objective already names `filename` - then writing or changing it
    is the task's own point, not litter that snuck in beside it."""
    if not cid:
        return False
    row = _records.recall_goal(cid) or {}
    text = " ".join(str(row.get(k) or "") for k in ("title", "objective")).lower()
    return filename.lower() in text


HYGIENE_FILE_TTL_S = 30       # a project's `.freellm/hygiene` is read through the canvas at most this often (9 shell calls a minute before)


def hygiene_project_overrides(project, root=None):
    """Extra gitignore-style lines from `<project>/.freellm/hygiene` - additive to the fixed set, plus
    whatever a `!pattern` un-ignore line exempts (plain gitignore negation - later lines win).

    Additive only for `junk_pathspecs()`: a project cannot silence a default pattern for the
    commit-time skip, because git pathspec magic has no negation operator to honour a `!` line with -
    a project turning off its own core-dump check by mistake must not go unnoticed rig-wide. The
    ending diff check (`hygiene_scan_project`) reads git's own `check-ignore`, which does understand
    the negation, so a project can still legitimately un-ignore one specific path there.
    """
    if not project:
        return []
    if root:                                  # a host that has the project's tree itself (the audit) reads the file, not through the canvas
        said = _fs.read_text(os.path.join(root, ".freellm", "hygiene"), 20000, "")
    else:
        def read():
            out = _canvas.oh_post("/bash/execute_bash_command",
                                  {"command": "cat %s/%s/.freellm/hygiene 2>/dev/null || true" % (_config.CANVAS_PROJECT_ROOT, project),
                                   "timeout": 30})
            return None if not out else str(out.get("stdout") or "")           # no answer is not an empty file: not kept
        try:
            said = _diskcache.disk_cached("hygiene:%s" % project, HYGIENE_FILE_TTL_S, read) or ""
        except Exception:                                              # noqa: BLE001
            return []
    lines = []
    for raw in said.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
    return lines


def hygiene_junk_lines(project=None, cid=None, root=None):
    """The fixed junk set, task-aware exceptions applied, plus `project`'s own overrides - one list,
    read the same way whether it becomes a pathspec or a `core.excludesFile`."""
    lines = list(HYGIENE_JUNK_DEFAULT)
    for named in HYGIENE_TASK_AWARE:
        if not hygiene_task_names_file(cid, named):
            lines.append(named)
    lines.extend(hygiene_project_overrides(project, root))
    lines.extend(hygiene_project_setting(project, "hygiene_junk") or [])
    return lines


def hygiene_project_setting(project, key):
    """A hygiene field in the project's own entry of the rig settings store (`hygiene_junk`: a list of
    gitignore-style lines; `hygiene_autoclean`: false opts the project out of the branch clean-up). None
    when the project has no such field - the entry keeps extra fields (`settings._with_project_field`)."""
    try:
        entry = _records.project_policy_all().get(project)
    except Exception:                                              # noqa: BLE001
        return None
    value = entry.get(key) if isinstance(entry, dict) else None
    if key == "hygiene_junk":
        return [str(v).strip() for v in value if str(v).strip()] if isinstance(value, list) else None
    return value


def _hygiene_to_pathspec(pattern):
    """A gitignore-style line as a git pathspec glob: no slash matches at any depth, a trailing slash
    is a directory (and everything under it), anything else is used as given."""
    if pattern.endswith("/"):
        return "**/%s**" % pattern
    if "/" in pattern:
        return pattern
    return "**/%s" % pattern


def junk_pathspecs(exclude=False, project=None, cid=None):
    """The hygiene junk set as git pathspecs, quoted for the shell - `:(glob)` to select it,
    `:(exclude,glob)` to drop it from another selection."""
    magic = ":(exclude,glob)" if exclude else ":(glob)"
    out = []
    for pattern in hygiene_junk_lines(project=project, cid=cid):
        if pattern.startswith("!"):
            continue                # negation: no pathspec equivalent - see hygiene_project_overrides
        out.append("'%s%s'" % (magic, _hygiene_to_pathspec(pattern)))
    return " ".join(out)


def tree_dirty(cid, projects):
    """Uncommitted paths in the room's OWN tree, per project, junk not counted. None means unknown.

    Only a room tree is ever asked: when `task_root` resolves to the canonical checkout the answer is
    None, because nothing in this rig may commit into the shared tree on a room's behalf.
    """
    counts = {}
    for project in (projects or []):
        root = _records.task_root(cid, project)
        if not root or root == "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project):
            return None
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": "git -C %s status --porcelain -- . %s | wc -l"
                                      % (root, junk_pathspecs(exclude=True, project=project, cid=cid)),
                           "timeout": 120}) or {}
        except Exception as e:                                    # noqa: BLE001
            _common.log("дерево:", "%s: стан не прочитався: %s" % (str(cid)[:8], str(e)[:80]))
            return None
        said = str(out.get("stdout") or "").split()
        if not said or not said[-1].isdigit():
            return None
        counts[project] = int(said[-1])
    return counts


def diff_signature(cid, projects):
    """What the room's own tree differs from its base by, as one short text that changes when the diff does (`--numstat` against the base, and the untracked
    files; junk not counted): the same after a wip commit as before it, since the base is the reference. None means unknown (the shared tree, or a read that failed)."""
    parts = []
    for project in (projects or []):
        root = _records.task_root(cid, project)
        if not root or root == "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project):
            return None
        pathspec = "-- . %s" % junk_pathspecs(exclude=True, project=project, cid=cid)
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": base_branch_cmd(root) + 'git -C %s diff --numstat "$BASE" %s; echo ---; git -C %s ls-files --others --exclude-standard %s'
                                      % (root, pathspec, root, pathspec), "timeout": 120}) or {}
        except Exception:                                        # noqa: BLE001
            return None
        parts.append(str(out.get("stdout") or ""))
    return hashlib.md5("\n".join(parts).encode("utf-8")).hexdigest()[:16] if parts else None


TREE_REPEAT_COMMITS = 20     # a commit whose tree equals one of the branch's last N is not made
# The state of a merge the rig started in a room's tree (`gate.refresh.reconcile_branch`): `MERGING` when one is open, then one `MARKED:<file>` per file
# of it that still holds a conflict marker line.
MERGE_STATE_SH = ('cd %s || exit 0; git rev-parse -q --verify MERGE_HEAD >/dev/null 2>&1 || exit 0; echo MERGING; '
                  'git -c core.quotepath=off diff --name-only --diff-filter=U | while IFS= read -r f; do '
                  'grep -qE "^(<{7}|>{7}) " -- "$f" 2>/dev/null && echo "MARKED:$f"; done')


def merge_state(root):
    """`(merging, files)` of the tree `root`: whether a merge is open in it and which of its conflicted files still hold a conflict marker. Unreadable: `(False, [])`."""
    try:
        said = str((_canvas.oh_post("/bash/execute_bash_command", {"command": MERGE_STATE_SH % shlex.quote(root), "timeout": 60}) or {}).get("stdout") or "")
    except Exception:                                             # noqa: BLE001
        return False, []
    lines = said.splitlines()
    return "MERGING" in lines, [ln[len("MARKED:"):] for ln in lines if ln.startswith("MARKED:")]


UNTRACK_MAX = 500        # the most index removals one commit makes for files the branch's .gitignore newly ignores


def untrack_newly_ignored_cmd(root):
    """The shell that stages the index removal (`git rm --cached`: the file stays on disk) of every tracked file the BRANCH newly ignores:
    a tracked file the ignore rules match now (`ls-files -ci --exclude-standard`) whose matching rule (`check-ignore -v --no-index`) is a line
    of a `.gitignore` in the tree that the branch's merge-base with the base branch (`base_branch_cmd`, the one rule) does not have. A file
    tracked and ignored on the base already, a rule from outside the tree (`info/exclude`, `core.excludesFile`) and a quoted path are left
    alone; at most `UNTRACK_MAX`. Prints `UNTRACKED:<path>` per file. A room cannot do this (`deny-git-writes` refuses every git write, `git
    rm --cached` too), so before this no room could stop tracking a file it had just put in `.gitignore` (0e114731, pie-js-untrack-example-
    bundles, 2026-10-26: 7 bundles, `blocked`)."""
    quoted = shlex.quote(str(root))
    return (base_branch_cmd(root) + NEWLY_IGNORED_FN +
            "cd %s 2>/dev/null || exit 0; cd \"$(git rev-parse --show-toplevel 2>/dev/null)\" || exit 0; "
            "MB=$(git merge-base HEAD \"$BASE\" 2>/dev/null) || exit 0; [ -n \"$MB\" ] || exit 0; "
            "git ls-files -ci --exclude-standard 2>/dev/null | rig_newly_ignored \"$(git rev-parse --absolute-git-dir)\" \"$PWD\" \"$MB\" | "
            "head -n %d | while IFS= read -r path; do git rm --cached -q --ignore-unmatch -- \"$path\" >/dev/null 2>&1 && echo \"UNTRACKED:$path\"; done"
            % (quoted, UNTRACK_MAX))


# THE predicate "the branch's .gitignore newly ignores this path", shared by the rig's commit (`untrack_newly_ignored_cmd`: it takes such a file out of
# the index) and the hygiene gate (`gate.hygiene`: such a removal is not a mass deletion). Shell functions, defined once per script:
#   rig_newly_ignored GITDIR TREE MB   stdin: paths; prints each path whose matching ignore rule (`check-ignore -v --no-index`, the rules of the
#                                      `.gitignore` files under TREE) is a line the merge-base MB's copy of that `.gitignore` does not have. A rule
#                                      from outside the tree (`info/exclude`, `core.excludesFile`), a negation and a quoted path are left out.
#   rig_ref_ignores REPO REF           a scratch directory holding REF's `.gitignore` files, for TREE when the rules are a branch's, not a checkout's.
NEWLY_IGNORED_FN = (
    "rig_newly_ignored() { TAB=$(printf '\\t'); "
    "(cd \"$2\" && git --git-dir=\"$1\" --work-tree=\"$2\" check-ignore -v --no-index --stdin 2>/dev/null) | "
    "while IFS=\"$TAB\" read -r src path; do "
    "case \"$path\" in '\"'*|'') continue;; esac; "
    "file=${src%%:*}; rest=${src#*:}; pat=${rest#*:}; "
    "case \"$file\" in ''|/*|~*|../*|.git/*) continue;; esac; "
    "case \"$pat\" in '!'*) continue;; esac; "
    "git --git-dir=\"$1\" show \"$3:$file\" 2>/dev/null | tr -d '\\r' | sed 's/[[:space:]]*$//' | grep -Fxq -- \"$pat\" && continue; "
    "printf '%s\\n' \"$path\"; done; }; "
    "rig_ref_ignores() { T=$(mktemp -d); git -C \"$1\" ls-tree -r --name-only \"$2\" 2>/dev/null | grep -E '(^|/)[.]gitignore$' | "
    "while IFS= read -r g; do mkdir -p \"$T/$(dirname \"$g\")\"; git -C \"$1\" show \"$2:$g\" > \"$T/$g\" 2>/dev/null; done; printf '%s' \"$T\"; }; "
)


def git_commit_task(projects, title, cid=None, extra=None):
    """A local commit per project. It sends nothing: origin is not mentioned here at all.

    The bridge commits, not the agent: the `deny-git-writes` guard stays in place, because a model that can commit
    can also rewrite history.
    """
    made = []
    want = (_records.recall_goal(cid) or {}).get("branch") if cid else None
    for project in (projects or []):
        # The task's tree, if there is one: otherwise the commit goes into the canonical directory, which is on master.
        root = _records.task_root(cid, project)
        # And a check that depends on no record at all: a branch's work is committed only in the tree that stands
        # on that branch. Its absence is exactly what put two commits of somebody else's task into master —
        # under its name, with another's content, and nobody would have looked for them there.
        if want:
            try:
                out = _canvas.oh_post("/bash/execute_bash_command",
                              {"command": "git -C %s branch --show-current" % root,
                               "timeout": 60}) or {}
                stands = " ".join(str(out.get("stdout") or "").split())
            except Exception:                                    # noqa: BLE001
                stands = ""
            if stands and stands != want:
                _common.log("коміт:", "%s стоїть на %s, а не на %s - не комітю"
                    % (project, stands, want))
                continue
        try:
            # A merge the rig started in this tree for a reconcile round: the commit is its merge commit, made only when no marker is left -
            # a marker committed would land in the branch for good. The tree stays as it is, and the gate reads the conflict again.
            merging, marked = merge_state(root)
            if marked:
                _common.log("commit:", "%s: conflict markers left in %s - no commit" % (project, ", ".join(marked[:5])))
                made.append((project, None, None))
                continue
            _canvas.oh_post("/bash/execute_bash_command",
                    {"command": "git -C %s add -A" % root, "timeout": 180})
            # C4 rule 1: a cut-over project's `.gitignore` holds `/docs/TASKS/`, so the room's own task file, its plan and the map's notes are
            # force-added on the room's branch - an heir, a fix round, a reviewer and a restored tree read them from the branch, as before.
            # Those paths only: other tasks' files of the seeded tree stay ignored.
            if _taskfile.cut_over(root):
                task = str((_records.recall_goal(cid) or {}).get("task") or "") if cid else ""
                _canvas.oh_post("/bash/execute_bash_command",
                        {"command": force_add_script(root, task), "timeout": 90})
            # a-finished-room-commits-what-it-left: a run's leftovers are not the room's work.
            _canvas.oh_post("/bash/execute_bash_command",
                    {"command": "git -C %s reset -q -- %s"
                                % (root, junk_pathspecs(project=project, cid=cid)),
                     "timeout": 90})
            # A file the branch's own .gitignore now ignores leaves the index (it stays on disk): the one index removal a room needs and
            # cannot make itself. After the junk reset above, which would put a removed path back.
            gone = _canvas.oh_post("/bash/execute_bash_command", {"command": untrack_newly_ignored_cmd(root), "timeout": 120}) or {}
            untracked = [line[len("UNTRACKED:"):] for line in str(gone.get("stdout") or "").splitlines() if line.startswith("UNTRACKED:")]
            if untracked:
                _common.log("commit:", "%s: %d tracked file(s) the branch newly ignores left the index (kept on disk): %s"
                            % (project, len(untracked), ", ".join(untracked[:5])))
            staged = _canvas.oh_post("/bash/execute_bash_command",
                             {"command": "git -C %s diff --cached --numstat | wc -l" % root,
                              "timeout": 90}) or {}
            count = str(staged.get("stdout") or "0").split()
            if not merging and (not count or not count[0].isdigit() or int(count[0]) == 0):      # an open merge is committed even when it adds nothing
                _common.log("коміт:", "%s — нічого не змінено" % project)
                continue
            # a-room-task-file-flips-every-pass: two rooms on one branch each see the other's commit as a reversal
            # in their own tree and commit it back, for ever. A staged tree equal to one the branch already had
            # (its last TREE_REPEAT_COMMITS) is that undo, never new work: no commit (the tree is left as it is: it may be a deliberate revert).
            echo = {} if merging else _canvas.oh_post("/bash/execute_bash_command",
                           {"command": "git -C %s log -%d --format=%%T HEAD | grep -qx \"$(git -C %s write-tree)\""
                                       " && git -C %s reset -q && echo UNDO"
                                       % (root, TREE_REPEAT_COMMITS, root, root),
                            "timeout": 120}) or {}
            if "UNDO" in str(echo.get("stdout") or ""):
                _common.log("коміт:", "%s: дерево повторює вже бачене в гілці - не комітю, лишаю як є" % project)
                continue
            leaks = git_secrets_in_staged(root)
            if leaks:
                _canvas.oh_post("/bash/execute_bash_command",
                        {"command": "git -C %s reset" % root, "timeout": 90})
                _common.log("коміт скасовано:", "%s: схоже на ключі %s" % (project, leaks[:3]))
                made.append((project, None, leaks))
                continue
            # A commit's subject is one line. The whole assignment text used to land here: git kept it truncated
            # mid-sentence, the chat's markup ate the quotes on top of that, and holes appeared in the words.
            subject = " ".join(str(title or "задача").split())
            if len(subject) > 64:
                subject = subject[:64].rsplit(" ", 1)[0] + "…"
            lines = ["робота агента: %s" % subject]
            if extra:
                lines.append("")
                lines.append(str(extra))
            if cid:
                lines.append("")
                lines.append("розмова %s" % str(cid)[:8])
            message = _common.NL.join(lines).replace(chr(34), chr(39))
            done = _canvas.oh_post("/bash/execute_bash_command",
                           {"command": "git -C %s -c user.name=agent -c user.email=agent@local commit -q -m \"%s\" && git -C %s rev-parse --short HEAD" % (root, message, root),
                            "timeout": 240}) or {}
            head = str(done.get("stdout") or "").split()
            made.append((project, head[-1] if head else "?", None))
            _common.log("коміт:", "%s %s (%s файлів)" % (project, head[-1] if head else "?", count[0]))
        except Exception as e:                                    # noqa: BLE001
            _common.log("коміт:", "%s не вийшов: %s" % (project, str(e)[:120]))
    return made


def commit_before_mark(cid, row=None, why=""):
    """Commit what a room left in its tree BEFORE the rig marks it ended (stuck, gave up, parked, its ladder ended): `git_commit_task`, the rig's
    one commit path (junk unstaged, the untrack rule, the key scan, only on the room's own branch). A task branch of a non-reviewer room only.
    Never raises: the mark follows whatever this answers. Returns the heads made. 2026-10-31: fb221094 did its whole task and the work sat
    uncommitted in its tree for 3 days while its task parked 'attempts: 6 rooms'."""
    try:
        row = row if row is not None else (_records.recall_goal(cid) or {})
        if not str(row.get("branch") or "").startswith("task/") or row.get("review_of"):
            return []
        made = git_commit_task(_records.row_projects(row), "work before the mark: %s" % (why or "the room ended"), cid=cid)
        return [head for _project, head, _leak in made if head]
    except Exception as e:                                        # noqa: BLE001
        _common.log("commit:", "%s: the tree was not committed before the mark (%s)" % (str(cid)[:8], str(e)[:120]))
        return []


def room_progress(cid, projects):
    """Whether a room has put anything into its work: True, False, or None when it cannot be told.

    rig-bridge-2026-10-03: the no-commit guard asked "does the branch hold a commit". A room cannot commit
    (`deny-git-writes`; only the bridge does, at an ending or a hand-over), so a room that was working, with a dirty
    tree and no ending yet, always had an empty branch - the guard told it to do what a hook refuses, then stopped
    it (10 rooms at rung 3, 151-602 calls). Progress is a commit on the branch OR a changed file in the room's own
    tree. False only when both are known and both are empty; an unknown is not "no progress".
    """
    empty = branch_is_empty(cid, projects)
    if empty is False:
        return True
    dirty = tree_dirty(cid, projects)
    if dirty and any(dirty.values()):
        return True
    if empty is None or dirty is None:
        return None
    return False


def checkpoint_commit(cid, min_age=None):
    """Commit a RUNNING room's dirty tree onto its task branch with a `wip:` title. Returns the heads made.

    The branch is then never empty once a file changed, and the round-regression check and a hand-over's
    checkpoint ref have real commits to return to. At most one per call, and none sooner than `min_age`
    seconds (default CHECKPOINT_SECONDS) after the previous one recorded in the goal record
    (`checkpoint_at`). Only a task branch of a non-reviewer record; `git_commit_task` itself refuses a tree
    that does not stand on the room's branch and one whose diff looks like a key. Local only, nothing pushed.
    """
    row = _records.recall_goal(cid) or {}
    if not str(row.get("branch") or "").startswith("task/") or row.get("review_of"):
        return []
    wait = _config.CHECKPOINT_SECONDS if min_age is None else min_age
    if time.time() - float(row.get("checkpoint_at") or 0) < wait:
        return []
    projects = _records.row_projects(row)
    dirty = tree_dirty(cid, projects)
    if not dirty or not any(dirty.values()):
        return []
    title = " ".join(str(row.get("title") or row.get("objective") or "задача").split())[:100]
    made = git_commit_task(projects, "wip: " + title, cid=cid,
                           extra="Контрольна точка: кімната ще працює, місток зберіг те, що вона вже змінила "
                                 "(%s). Нічого не надіслано." % ", ".join("%s %d" % (p, n)
                                                                         for p, n in dirty.items() if n))
    heads = [h for _p, h, _l in made if h]
    for project, head, _line in made:
        if head:                                                  # kept by a ref: `git gc` cannot drop it (`checkpointref`)
            _checkpointref.keep_head(_checkpointref.canvas_runner(_records.task_root(cid, project), _canvas.oh_post), cid, head)
    stamp = time.time()                       # an attempt counts, even a refused one: not retried every pass
    _records.update_goal(cid, lambda fresh: fresh.update({"checkpoint_at": stamp,
                                                            "checkpoint_heads": heads}) or fresh)
    if heads:
        _common.log("контрольна точка:", "%s: %s" % (str(cid)[:8], ", ".join(heads)))
    return heads


def claims_dir():
    path = os.path.join(_config.SNAP_DIR, "claims")
    os.makedirs(path, exist_ok=True)
    return path


def claim_of(project):
    """Who holds the project: (conversation, when taken) or (None, None)."""
    row = _fs.read_status(os.path.join(claims_dir(), "%s.json" % project), {}, dict)[0]
    return row.get("cid"), row.get("since")


def claim_stale(cid):
    """Whether a claim is stale: the conversation is gone, it is dead, or it has long been without events."""
    try:
        row = _canvas.oh_get("/conversations/" + cid) or {}
    except Exception as e:                                        # noqa: BLE001
        # Only a definite "there is no such conversation" releases a claim. A timeout or a broken connection is
        # "unknown", and the unknown must not release a lock: otherwise the first API failure hands the project to a second task.
        text = str(e)
        if "404" in text or "not found" in text.lower():
            return True
        _common.log("claim:", "стан розмови %s невідомий, лишаю за нею: %s" % (cid[:8], text[:70]))
        return False
    if row.get("execution_status") in ("running", "waiting_for_confirmation"):
        return False
    if row.get("execution_status") == "finished":
        # rig-canvas-66 (1): the panel's own dispatch_task treats only
        # running|idle|paused|stuck as holding a project - "a finished or errored room does not
        # hold the project - it holds a branch, which is the review page's business". A room
        # that reached a clean `finished` (done or blocked - both report `finished` here, see
        # OUTCOME_MARKS) releases at once instead of waiting out CLAIM_STALE_HOURS: that fallback
        # stays below for a room that dies without ever saying so cleanly (error, stuck, or no
        # answer at all).
        return True
    evs = _canvas.fetch_events(cid, limit=1) or []
    if not evs:
        return True
    try:
        stamp = str(evs[-1].get("timestamp") or "")[:19]
        when = datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)
        idle = (datetime.now(timezone.utc) - when).total_seconds() / 3600.0
        return idle > _config.CLAIM_STALE_HOURS
    except Exception:                                             # noqa: BLE001
        return False


def claim_projects(cid, projects):
    """Take all of a task's projects or none: half the claims means mutual blocking.

    Returns (True, []) or (False, [what is busy]).
    """
    busy = []
    # One lock for the whole check-and-take: two rooms asking for the same project at once get one answer.
    # A project may be nested (`components/x`): its claim file's folders are made by the write.
    with _fs.path_lock(os.path.join(claims_dir(), "_claims")):
        for project in (projects or []):
            holder, _since = claim_of(project)
            if holder and holder != cid and not claim_stale(holder):
                busy.append((project, holder[:8]))
        if busy:
            return False, busy
        for project in (projects or []):
            try:
                _fs.write_json(os.path.join(claims_dir(), "%s.json" % project),
                               {"cid": cid, "since": time.time()}, ensure_ascii=False)
            except Exception as e:                                # noqa: BLE001
                _common.log("claim:", str(e)[:120])
    return True, []


def release_claims(cid):
    """Release everything this conversation was holding, in every folder under the claims directory."""
    freed = []
    root = claims_dir()
    with _fs.path_lock(os.path.join(root, "_claims")):
        for folder, _dirs, names in os.walk(root):
            for name in names:
                if not name.endswith(".json"):
                    continue
                path = os.path.join(folder, name)
                if _fs.read_status(path, {}, dict)[0].get("cid") == cid:
                    try:
                        os.remove(path)
                    except OSError:
                        continue
                    freed.append(os.path.relpath(path, root)[:-5])
    return freed


def branch_name(cid, title, projects=None):
    """A branch with the conversation's id: nobody will dare delete a branch that cannot be traced to a task.

    Our titles are Ukrainian, and the filter left only the digits of them — that is how `task/kontrl-7-e50044ed`
    came about. So we transliterate first, and if nothing is left we take the projects' names.
    """
    slug = re.sub(r"[^a-z0-9]+", "-", _text.latinize(title or "")).strip("-")[:28]
    if len(slug.replace("-", "")) < 3:
        slug = re.sub(r"[^a-z0-9]+", "-", _text.latinize("-".join(projects or []))).strip("-")[:28]
    return "task/%s-%s" % (slug or "task", str(cid)[:8])


def base_branch_cmd(root):
    """The command that puts the project's base branch into $BASE: the ONE rule of `rigcore.common.basebranch` (its docstring has the
    order: `.freellm/branch`, the main tree's own branch, `master`, `main`, what is checked out), in its shell form.

    `git symbolic-ref refs/remotes/origin/HEAD` was considered and rejected: the remote here is named `mirror`, not `origin`, and none of the
    projects checked had a symbolic HEAD ref recorded for either remote name inside agent-canvas - confirmed live, 2026-09-12.
    """
    # a-room-is-cut-from-the-working-branch: pie-js is worked on `future` while `main` sat a week behind, and every pie-js room was cut from
    # and measured against `main`. No `%` anywhere in the rule: branch_load() formats the concatenation as a whole.
    return BASE_RULE_SH.replace("@R@", str(root))


def diff_range(branch, base='"$BASE"'):
    """The revision range that shows what `branch` itself changed against `base`: the merge-base form
    `base...branch`. THE one place that rule lives - every `git diff` that judges a branch against its
    base (review, hygiene, regression, merge checks) builds its range here.

    A two-dot `base..branch` diff is tree-to-tree, so everything the base gained since the fork reads as a
    deletion by the branch (research 2026-10-04: pie-js-13 28 files two-dot, 6 three-dot; the reviewer then
    "found" reverts of other tasks' merged work). Commit counts and `git log` are unaffected: `base..branch`
    is already the right range for them. `base` defaults to the `$BASE` shell variable `base_branch_cmd`
    sets; pass a literal ref name where there is none. The result is shell-quoted, ready to embed."""
    return '"%s"..."%s"' % (base.strip('"'), branch)


def base_branch_name(project):
    """The branch `base_branch_cmd` picks for `project`, by name - for what a person reads. "" = unknown."""
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": base_branch_cmd(root) + 'echo "BASE:$BASE"', "timeout": 60}) or {}
    except Exception:                                            # noqa: BLE001
        return ""
    for line in str(out.get("stdout") or "").splitlines():
        if line.startswith("BASE:"):
            return line.split(":", 1)[1].strip()
    return ""


def is_project_root(path):
    """Whether this is a directory that merely *contains* projects. Git writes into it are forbidden.

    The branch `task/task-799e9c6f` in the Domains root appeared exactly that way: the project's path was not
    determined, and the command went to the root. A repository there breaks git in every project that has none of its own.
    """
    clean = str(path or "").rstrip(chr(47))
    return clean in (_config.CANVAS_PROJECT_ROOT.rstrip(chr(47)), _config.CANON_ROOT.rstrip(chr(47)),
                     _config.WORKTREE_ROOT.rstrip(chr(47)))


def switch_to_branch(root, branch):
    """Stand on a branch: switch to an existing one, cut a new one from the default.

    Not `checkout -B`: it means "create OR reset onto the current commit", so joining an existing branch from
    elsewhere would move its pointer and bury its commits. And a new branch is cut from the default one, not from
    wherever the tree happens to stand: otherwise a task inherits the previous one's commits.
    """
    # The projects root is not a project: a git write into it creates a repository that then answers for every
    # directory without a .git of its own.
    if is_project_root(root):
        _common.log("гілка:", "відмовляюсь працювати з git у корені %s" % root)
        return False
    check = "git -C %s rev-parse --verify --quiet %s >/dev/null 2>&1" % (root, branch)
    take = "git -C %s checkout %s 2>&1 | tail -2" % (root, branch)
    cut = 'git -C %s checkout -b %s "$BASE" 2>&1 | tail -2' % (root, branch)
    where = "git -C %s rev-parse --abbrev-ref HEAD" % root
    return "%sif %s; then %s; else %s; fi; %s" % (base_branch_cmd(root), check, take, cut, where)


def git_start_branch(cid, projects, title):
    """Create the task's branch in every project. A dirty tree is committed first: a `checkout`
    over unsaved changes either fails or drags them into somebody else's branch.
    """
    branch = branch_name(cid, title, projects)
    started = []
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        dirty = _canvas.oh_post("/bash/execute_bash_command",
                        {"command": "git -C %s status --porcelain | wc -l" % root, "timeout": 90}) or {}
        count = str(dirty.get("stdout") or "0").split()
        if count and count[0].isdigit() and int(count[0]) > 0:
            git_commit_task([project], "незавершена робота перед перемиканням гілки", cid=cid)
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": switch_to_branch(root, branch), "timeout": 180}) or {}
        current = str(out.get("stdout") or "").split()
        started.append((project, current[-1] if current else "?"))
        _common.log("гілка:", "%s -> %s" % (project, current[-1] if current else "?"))
    return branch, started


def worktree_brief(cid, projects, workdir=None):
    """What a task must know about its tree so as not to measure somebody else's work.

    From inside, a tree looks like an ordinary directory, so without the key `serverkit_run_tests` goes against the
    canonical directory and the shared database. Both tasks under observation did exactly that — which is why this
    is now part of the assignment itself rather than a separate message that is easy not to read.

    rig-bridge-42: `workdir` is the `workspace.working_dir` the canvas reported for this room, and it is
    what the brief names. The stored `worktree` field is deliberately not that: `save_goal` keeps the
    tree's ROOT (`working_dir` minus its last segment) because `task_root()` appends the project to it,
    and this function used to print that root as though it were the room's own directory. Measured on
    room `c4ccafd8`: the brief said `/workspace/.worktrees/c4ccafd8-.../` while the room worked in
    `/workspace/.worktrees/c4ccafd8-.../vue-block-builder` - the parent, holding no git repository, from
    which every relative path in the task resolves to nothing.

    With no `workdir` the room's directory is rebuilt from that root and the project's last segment.
    That is exact rather than a guess: the tree's own `.git` pointer is written as
    `../../../<project>/.git/worktrees/<name>`, which resolves only when the tree's last segment is the
    project's. With neither, the old wording stands and nothing is claimed - naming a wrong directory is
    worse than naming none.
    """
    key = str(cid)[:8]
    row = _records.recall_goal(cid) or {}
    project = str((projects or [None])[0] or "")
    here = _records.worktree_here(str(workdir or "")).rstrip("/")
    if not here:
        root = _records.worktree_here(row.get("worktree") or "").rstrip("/")
        if root and project:
            here = "%s/%s" % (root, project.rsplit("/", 1)[-1])
    branch = str(row.get("branch") or "")
    shared = ("%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)) if project else ""
    if not here:
        said = [_i18n.tr("worktree_own_tree_a"),
                _i18n.tr("worktree_branch_yours")]
    else:
        said = [_i18n.tr("worktree_in_folder", here, (_i18n.tr("worktree_on_branch", branch)) if branch else ""),
                _i18n.tr("worktree_only_there_counts")]
        if shared:
            said.append(_i18n.tr("worktree_shared_folder", shared))
        said.append(_i18n.tr("worktree_branch_yours"))
    return _common.NL.join(said + [
        "",
        _i18n.tr("worktree_test_key_note", key),
        "",
        _i18n.tr("worktree_vendor_note"),
    ])


def warm_tree(cid, app):
    """Bring the test container up for a task's tree while the agent is still reading files.

    The first run in a new tree pays for bringing the container up; after that it is eight seconds. We do it in
    advance and in the background: nobody needs the result, and a failure here must not touch the task.
    """
    def run():
        try:
            got = _serverkit.sk_call("run_tests", {"app": app, "worktree": str(cid)[:8],
                                        "filter": "ZzNoSuchTestWarmup"}, timeout=600)
            code = (got or {}).get("exit_code")
            _common.log("прогрів:", "%s/%s готовий (код %s)" % (str(cid)[:8], app, code))
        except Exception as e:                                # noqa: BLE001
            _common.log("прогрів:", "не вийшов: %s" % str(e)[:90])

    threading.Thread(target=run, daemon=True).start()


BRANCH_HEAD_TTL_S = 5      # a head read is shared by every process for this long: the shortest pass interval (goal-watch's), so no pass sees an older head than it would have


def branch_head(cid, project, fresh=False):
    """The head of the task's branch, not of the directory somebody happens to stand in.

    Branch references are shared by all the trees of a repository, so the branch is the only place that answers
    correctly from any side. Asking the task's directory for `HEAD` was possible while every task had a tree of its
    own: for a conversation working in the canonical directory that is master's head — and a run measured in the
    branch's tree would be recorded against somebody else's code.

    Read at most once per `BRANCH_HEAD_TTL_S` per branch across all processes (~45 canvas shell calls a minute before: dozens of gate readers ask the
    same head in one burst). `fresh=True` for a reader that has just moved the head itself (a commit of the rig's own).
    """
    if not project:
        return None
    try:
        want = (_records.recall_goal(cid) or {}).get("branch") if cid else None
    except Exception:                                            # noqa: BLE001
        want = None
    where = "%s/%s" % (_config.CANON_ROOT, project)
    what = want or "HEAD"
    return _diskcache.disk_cached("head:%s %s" % (where, what), BRANCH_HEAD_TTL_S, lambda: _read_head(where, what), fresh=fresh)


def _read_head(where, what):
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": "git -C %s rev-parse %s" % (where, what),
                       "timeout": 60}) or {}
        head = " ".join(str(out.get("stdout") or "").split())
        return head[:40] or None
    except Exception:                                            # noqa: BLE001
        return None


def row_head(cid, row):
    """The current head of the branch a goal record names, "" when it cannot be read: the head a recorded run, check or approval is
    compared with (`common.runverdict` - a green counts for the head it measured and no other)."""
    try:
        return str(branch_head(cid, (_records.row_projects(row or {}) or [None])[0]) or "")
    except Exception:                                            # noqa: BLE001
        return ""


def commit_tree(project, sha):
    """The tree id of commit `sha` in `project`'s repository, or None when it cannot be read: two commits with one tree are one piece of code
    (a rebase or an amend moves the head and leaves the work as it was)."""
    sha = str(sha or "").strip()
    if not project or not re.fullmatch(r"[0-9a-fA-F]{7,40}", sha):
        return None
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": "git -C %s rev-parse %s^{tree}" % ("%s/%s" % (_config.CANON_ROOT, project), sha),
                       "timeout": 60}) or {}
        return " ".join(str(out.get("stdout") or "").split())[:40] or None
    except Exception:                                            # noqa: BLE001
        return None


def head_contains(project, older, newer):
    """True when commit `older` is `newer` or one of its ancestors in `project`'s repository, False when it is not, None when git did not say
    (an unknown commit, no answer): a later head of the same branch holds every earlier one."""
    older, newer = str(older or "").strip(), str(newer or "").strip()
    if not project or not all(re.fullmatch(r"[0-9a-fA-F]{7,40}", sha) for sha in (older, newer)):
        return None
    if older == newer:
        return True
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": "git -C %s merge-base --is-ancestor %s %s; echo RIG_RC:$?" % ("%s/%s" % (_config.CANON_ROOT, project), older, newer),
                       "timeout": 60}) or {}
    except Exception:                                            # noqa: BLE001
        return None
    rc = next((line[len("RIG_RC:"):].strip() for line in str(out.get("stdout") or "").splitlines() if line.startswith("RIG_RC:")), "")
    return True if rc == "0" else False if rc == "1" else None


def _kept_under_a_running_room(cid, project, host_home):
    """The text (also under the room's card and in the journal) for a tree that was NOT removed because its room would not stop: removing a
    tree under a room that is still running is how a room ends in `Stale file handle` (d6eb44ce, 2026-10-14)."""
    text = ("tree kept: room %s was still running after the stop, so its tree %s was not removed under it; "
            "rig-worktree-gc takes it once the room is not working." % (str(cid)[:8], _records.tree_checkout(str(host_home).rstrip("/"), project)))
    _common.log("merge:", "%s: %s" % (project, text[:200]))
    _records.card_teardown_record(cid, "kept", text)
    return text


def tree_teardown(cid, project, host_home, stopped=False):
    """a-merged-room-tree-is-removed: make sure a merged room's checkout is really gone from disk.

    The canvas-side cleanup runs as uid 10001; files a room's test runs made as root stop it half-way.
    So: ask whether the checkout is still there, and if it is, have the app host remove it as root. A tree
    that survives both is said under the room's card - path, size, the host's answer. Returns that text
    ("" when the tree is gone). `stopped`: the caller already stopped the room, so it is not stopped again.
    """
    host_home = str(host_home or "").rstrip("/")
    if not host_home.startswith(_config.CANON_ROOT + "/.worktrees/"):
        return ""
    # stop-before-remove (2026-10-14): the room is stopped BEFORE its tree goes, never left running over a deleted working_dir.
    # rig-room-2026-10-19: a stop the canvas does not confirm keeps the tree. The merge has landed; the tree is the lesser loss, and
    # `rig-worktree-gc` takes it once the room is not working (it reads the live status, never the clock).
    if not stopped and not _canvas.stop_before_removal(cid, who="merge-teardown"):
        return _kept_under_a_running_room(cid, project, host_home)
    checkout = _records.tree_checkout(host_home, project)
    probe = ('if [ -e %s ]; then echo "LEFT:$(du -sh %s 2>/dev/null | cut -f1)"; else echo GONE; fi'
             % (checkout, checkout))
    try:
        seen = str((_canvas.oh_post("/bash/execute_bash_command", {"command": probe, "timeout": 120}) or {})
                   .get("stdout") or "")
    except Exception as e:                                       # noqa: BLE001
        seen = "LEFT:? (%s)" % str(e)[:60]
    if "GONE" in seen and "LEFT:" not in seen:
        _common.log("merge:", "%s: дерево %s прибране" % (project, checkout))
        _records.card_teardown_record(cid, "gone", "дерево %s прибране" % checkout)
        return ""
    size = seen.split("LEFT:", 1)[-1].strip().split()[0] if "LEFT:" in seen else "?"
    # a-merged-room-tree-is-removed-dereg: `git worktree remove` refuses a room tree's relative pointer
    # from here ("does not point back"), so the registration, the branch and the files would all stay.
    # Only the admin entry that names exactly this checkout is dropped, then the branch, then what uid
    # 10001 may delete; root's leftovers go to the app host below.
    canon = _records.project_on_host(project)
    spelled = checkout.replace(_config.CANON_ROOT, _config.CANVAS_PROJECT_ROOT, 1)
    branch = str((_records.recall_goal(cid) or {}).get("branch") or "")
    dereg = ('for a in %s/.git/worktrees/*/; do g=$(cat "$a/gitdir" 2>/dev/null); '
             'case "$g" in "%s/.git"|"%s/.git") rm -rf "$a" && echo "DEREG:$a";; esac; done; '
             % (canon, checkout, spelled))
    if branch.startswith(("task/", "openhands/")):
        dereg += "git -C %s branch -D %s 2>&1 | tail -1; " % (canon, branch)
    dereg += "rm -rf %s 2>/dev/null; [ -e %s ] && echo STILL || echo GONE" % (checkout, checkout)
    try:
        said_dereg = " ".join(str((_canvas.oh_post("/bash/execute_bash_command", {"command": dereg, "timeout": 180})
                                   or {}).get("stdout") or "").split())
    except Exception as e:                                       # noqa: BLE001
        said_dereg = "не вийшло: %s" % str(e)[:80]
    _common.log("merge:", "%s: дерево відʼєднано вручну - %s" % (project, said_dereg[:200]))
    if said_dereg.endswith("GONE"):
        _records.card_teardown_record(cid, "gone", "дерево %s відʼєднано й прибрано (%s)" % (checkout, said_dereg[:200]))
        return ""
    got = _serverkit.sk_call("remove_room_tree", {"app": _records.project_leaf(project), "worktree": os.path.basename(host_home)},
                  timeout=400)
    said = " ".join(_text.strip_ansi(str((got or {}).get("output") or (got or {}).get("error") or "")).split())
    if isinstance(got, dict) and got.get("exit_code") == 0:
        _common.log("merge:", "%s: дерево прибрав app host: %s" % (project, said[:160]))
        _records.card_teardown_record(cid, "removed by the app host", said[:300])
        return ""
    text = ("Злито, але дерево кімнати лишилось на диску: %s (%s). App host відповів: %s. Його прибере "
            "`sk-worktree gc` або рука на app host." % (checkout, size, said[:300] or "нічого"))
    _common.log("merge:", "%s: %s" % (project, text[:200]))
    _records.card_teardown_record(cid, "left", text)
    try:
        if not _notify.card_note(cid, text):
            _notify.say_conv(cid, text)
    except Exception as e:                                       # noqa: BLE001
        _common.log("merge:", "про дерево не сказав: %s" % str(e)[:80])
    return text


def conversation_projects(cid):
    """A conversation's projects: from the goal memory, and if there is none — from the conversation's own working directory."""
    row = _records.recall_goal(cid) or {}
    if row.get("projects"):
        return list(row["projects"])
    try:
        info = _canvas.oh_get("/conversations/" + cid) or {}
        work = str(((info.get("workspace") or {}).get("working_dir")) or "")
    except Exception as e:                                        # noqa: BLE001
        _common.log("проекти:", str(e)[:100])
        return []
    if work.startswith(_config.CANVAS_PROJECT_ROOT):
        tail = work[len(_config.CANVAS_PROJECT_ROOT):].strip("/")
        if tail:
            return [tail.split("/")[0]]
    return []


def branch_state(projects):
    """Where each project stands right now and what is uncommitted in it."""
    rows = []
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": ("git -C %s rev-parse --abbrev-ref HEAD; git -C %s status --porcelain | wc -l; git -C %s log -1 --format=%%h" % (root, root, root)),
                       "timeout": 90}) or {}
        parts = str(out.get("stdout") or "").split()
        rows.append((project, parts[0] if parts else "?",
                     parts[1] if len(parts) > 1 else "?", parts[2] if len(parts) > 2 else "?"))
    return rows


def attach_branch(cid, branch, projects, title=None):
    """Attach a conversation to a branch: take the projects, switch the tree, write it into the goal memory."""
    taken, busy = claim_projects(cid, projects)
    if not taken:
        return None, busy
    switched = []
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        dirty = _canvas.oh_post("/bash/execute_bash_command",
                        {"command": "git -C %s status --porcelain | wc -l" % root, "timeout": 90}) or {}
        count = str(dirty.get("stdout") or "0").split()
        if count and count[0].isdigit() and int(count[0]) > 0:
            git_commit_task([project], "незавершена робота перед приєднанням до гілки %s" % branch, cid=cid)
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": switch_to_branch(root, branch), "timeout": 180}) or {}
        parts = str(out.get("stdout") or "").split()
        switched.append((project, parts[-1] if parts else "?"))
    row = _records.recall_goal(cid) or {}
    row["branch"] = branch
    row.setdefault("projects", list(projects or []))
    if title:
        row.setdefault("title", title)
    row.setdefault("objective", "")
    _records.save_goal(cid, row)
    return switched, []


BRANCH_LOAD_TTL_S = 90      # a branch's commit count over the base is kept this long per branch, across all processes. Not a burst: measured 2026-11-02 each branch was read once per goal-watch
                            # cycle (~190 s apart, 10 reads a minute over 65 branches; a 30 s TTL alone saved 3%), so one miss reads every task branch of the project (`_read_project_loads`) and keeps them all


def branch_load(project, branch, fresh=False):
    """How many commits the branch holds over master. None means we did not find out (and that is not "zero").

    Kept `BRANCH_LOAD_TTL_S` across processes (`common.diskcache`); `fresh=True` for a reader that acts on the answer (removes a branch) or has just committed
    to it. A failed read is not kept."""
    if not project or not branch:
        return None
    return _diskcache.disk_cached("load:%s %s" % (project, branch), BRANCH_LOAD_TTL_S, lambda: _read_branch_load(project, branch), fresh=fresh)


def _read_project_loads(project):
    """`{task branch: commits over the base}` for every `task/*` branch of the project, in ONE canvas call; {} when it could not be read.
    One `for-each-ref` with `%(ahead-behind:<base>)` counts them all in one git process (git 2.41+, `@@FAST` says it ran); a git that does
    not know it fails that command and the per-branch `rev-list` loop answers instead."""
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    fast = ("git -C @R@ for-each-ref --format='@@L %(refname:short) %(ahead-behind:'\"$BASE\"')' refs/heads/task/ 2>/dev/null && echo @@FAST\n")
    slow = ("for b in $(git -C @R@ for-each-ref --format='%(refname:short)' refs/heads/task/ 2>/dev/null); do "
            "echo \"@@L $b $(git -C @R@ rev-list --count \"$BASE\"..\"$b\" 2>/dev/null)\"; done\n")
    for body in (fast, slow):
        script = (base_branch_cmd(root) + body).replace("@R@", shlex.quote(root))
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 90}) or {}
        except Exception:                                         # noqa: BLE001
            return {}
        said = str(out.get("stdout") or out.get("output") or "")
        loads = {}
        for line in said.splitlines():
            parts = line.split()
            if 3 <= len(parts) <= 4 and parts[0] == "@@L" and parts[2].isdigit():
                loads[parts[1]] = int(parts[2])
        if loads or "@@FAST" in said:
            return loads
    return {}


def _read_branch_load(project, branch):
    """One branch's count: from the project-wide read, which keeps every other branch's count too; a branch it does not list is read on its own."""
    loads = _read_project_loads(project)
    for name, count in loads.items():
        if name != branch:
            _diskcache.keep("load:%s %s" % (project, name), count)
    if branch in loads:
        return loads[branch]
    return _read_one_load(project, branch)


def _read_one_load(project, branch):
    # Existence first: `rev-list` on a name that does not exist does not answer "zero", it complains that the name
    # looks like a path — and the answer becomes unknown where it is in fact defined.
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    probe = (base_branch_cmd(root) +
             "git -C %s rev-parse --verify --quiet %s >/dev/null 2>&1"
             " && git -C %s rev-list --count \"$BASE\"..%s 2>/dev/null || echo NEMAE") % (root, branch, root, branch)
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": probe, "timeout": 60}) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("гілка:", "не порахував коміти %s: %s" % (branch, str(e)[:80]))
        return None
    said = str(out.get("stdout") or out.get("output") or "")
    if "NEMAE" in said:
        return -1                 # гілки немає - тримати нічого, і це визначена відповідь
    for token in reversed(said.split()):
        if token.isdigit():
            return int(token)
    return None


def branch_is_empty(cid, projects=None, branch=None, fresh=False):
    """Whether the branch holds no commit in any of its projects. None means unknown."""
    row = _records.recall_goal(cid) or {}
    branch = branch or row.get("branch")
    apps = _records.row_projects(row) if projects is None else [str(p) for p in (projects or [])]
    if not branch or not apps:
        return None
    total = 0
    for app in apps:
        got = branch_load(app, branch, fresh=fresh)
        if got is None:
            return None
        total += max(0, got)      # -1 означає «немає гілки», тобто нічого не тримає
    return total == 0


def drop_empty_branch(cid, projects=None, branch=None):
    """Remove a branch that holds nothing, together with its tree and its record. Returns what it did.

    An empty branch is deleted with `-d`, not `-D`: the first will refuse if there is something in it after all,
    and we want that refusal — it is cheaper than lost work.
    """
    row = _records.recall_goal(cid) or {}
    # A reviewer's record holds the task's branch so as to know what it judges: the branch itself is not its own.
    # Removing a branch from such a record would mean a reader deciding the fate of somebody else's work.
    if row.get("review_of"):
        return "не прибираю: це запис рев'ювера, гілка не його"
    branch = branch or row.get("branch")
    apps = _records.row_projects(row) if projects is None else [str(p) for p in (projects or [])]
    empty = branch_is_empty(cid, apps, branch, fresh=True)        # it deletes: never on a count 30 s old
    if empty is not True:
        return "не прибираю: %s" % ("не порахував коміти" if empty is None else "гілка щось тримає")
    done = []
    tree = "%s/%s" % (_config.WORKTREE_ROOT, cid)
    # a-finished-room-commits-what-it-left: an empty branch says nothing about the tree. The removal
    # below is `worktree remove --force`, which deletes uncommitted work without a word - 902c23b8's
    # 376 lines were exactly that shape (conversation gone, branch empty, tree dirty). Unknown refuses.
    for app in apps:
        here = _records.tree_checkout(tree, app)
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": "if [ -e %s/.git ]; then git -C %s status --porcelain -- . %s"
                                      " | wc -l; else echo 0; fi"
                                      % (here, here, junk_pathspecs(exclude=True, project=app, cid=cid)),
                           "timeout": 120}) or {}
            said = str(out.get("stdout") or "").split()
        except Exception:                                        # noqa: BLE001
            said = []
        if not said or not said[-1].isdigit() or int(said[-1]) > 0:
            return "не прибираю: у дереві %s незакомічена робота (%s)" % (
                here, said[-1] if said else "не прочитав")
    # rig-bridge-45: the tree as git recorded it. Both halves of the command are canonical - the
    # repository behind `-C` as well as the tree - because the tree's back-pointer names that
    # repository and git compares the two as strings.
    host_tree = _records.worktree_on_host(tree)
    if not _canvas.stop_before_removal(cid, who="empty-branch-drop"):   # stop-before-remove: never a running room over a deleted tree
        return "not removed: the room is still running after the stop (its tree stays until it is not working)"
    for app in apps:
        canon = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, app)
        try:
            repo = _records.project_on_host(app)
            _canvas.oh_post("/bash/execute_bash_command",
                    # rig-bridge-43: the project's last segment, as in the merge cleanup above.
                    # rig-bridge-45: and through the canonical repository and the canonical tree.
                    # This used to name `/workspace/...` on both sides, fail for every room with
                    # "is not a working tree", and leave the checkout on disk with its branch
                    # undeletable. The tail clears the room's own tree root, which `worktree
                    # remove` never touches: `sk-worktree`'s note about this tree (it is removed
                    # on the application host beside a checkout that no longer exists, so nothing
                    # else would ever take it), and then the directory - `rmdir` refuses a root
                    # that still holds another project's checkout, which is what we want.
                    # rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees:
                    # never a bare `git worktree prune` - see safe_prune_command's own docstring,
                    # this module (bare, not `_rigcore_git.` - step 10 moved this call into the same
                    # module safe_prune_command already lives in).
                    # An abandoned branch gives its tree up: the rig's own lock (`lock_tree_script`) is lifted first.
                    {"command": "%s; git -C %s worktree remove --force %s 2>&1 | tail -1; %s; rm -f %s/.sk-worktree-* 2>/dev/null; rmdir %s 2>/dev/null || true"
                                 % (unlock_tree_script(repo, _records.tree_checkout(host_tree, app)).strip(), repo,
                                    _records.tree_checkout(host_tree, app), safe_prune_command(repo), host_tree, host_tree), "timeout": 120})
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": "git -C %s branch -d %s 2>&1 | tail -1"
                                      % (canon, branch), "timeout": 90}) or {}
            done.append("%s: %s" % (app, " ".join(str(out.get("stdout") or "").split())[:80]))
        except Exception as e:                                    # noqa: BLE001
            done.append("%s: %s" % (app, str(e)[:60]))
    try:
        release_claims(cid)
    except Exception:                                             # noqa: BLE001
        pass
    try:
        _fs.discard(_records.goal_path(cid))
        done.append("запис прибрано")
    except Exception as e:                                        # noqa: BLE001
        done.append("запис лишився: %s" % str(e)[:60])
    _common.log("гілка:", "%s: порожню гілку %s прибрано (%s)" % (str(cid)[:8], branch, "; ".join(done)))
    return "; ".join(done)


def detach_branch(cid, projects):
    """Return the tree to master and release the project — without merging. For an abandoned line of work."""
    done = []
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        dirty = _canvas.oh_post("/bash/execute_bash_command",
                        {"command": "git -C %s status --porcelain | wc -l" % root, "timeout": 90}) or {}
        count = str(dirty.get("stdout") or "0").split()
        if count and count[0].isdigit() and int(count[0]) > 0:
            git_commit_task([project], "робота, залишена в гілці", cid=cid)
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": base_branch_cmd(root) + "git -C %s checkout \"$BASE\" 2>&1 | tail -1; git -C %s rev-parse --abbrev-ref HEAD" % (root, root), "timeout": 180}) or {}
        parts = str(out.get("stdout") or "").split()
        done.append((project, parts[-1] if parts else "?"))
    row = _records.recall_goal(cid) or {}
    if row:
        row.pop("branch", None)
        _records.save_goal(cid, row)
    freed = release_claims(cid)
    return done, freed


def task_branches():
    """All the task branches across the projects, together with their owner where it is known."""
    owners = {}
    for cid, row in _records.iter_goals():
        if row.get("branch"):
            owners[row["branch"]] = cid
    # The project directories live in canvas, not here: `/workspace` does not exist in the bridge's container, and
    # the first attempt to list it locally failed. We ask canvas in one pass over all the repositories.
    out = _canvas.oh_post("/bash/execute_bash_command",
                  {"command": ("for d in %s/*/.git; do p=$(dirname \"$d\"); n=$(basename \"$p\"); for br in $(git -C \"$p\" branch --format='%%(refname:short)' 2>/dev/null | "
                               "grep '^task/' || true); do echo \"$n $br\"; done; done" % _config.CANVAS_PROJECT_ROOT),
                   "timeout": 180}) or {}
    rows = []
    for line in str(out.get("stdout") or "").splitlines():
        parts = line.split()
        if len(parts) == 2:
            rows.append((parts[0], parts[1], owners.get(parts[1], "власник невідомий")))
    return rows


def branch_summary(projects, branch, cid=None):
    """What exactly is proposed for merging — in a form one can answer "yes" or "no" to.

    The commit subjects used to be the answer here, and it came out unreadable: the assignment's text landed in
    them, cut off in the middle. A decision about master is taken on other grounds: how much was changed, where the
    weight is, whether the plan is closed and what the run said. The run's line matters more than the rest — it is
    written by the test tool rather than by the agent, so it is the only thing here that cannot be a wish.
    """
    lines = []
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": (base_branch_cmd(root) +
                                   "git -C %s rev-list --count \"$BASE\"..%s 2>/dev/null; git -C %s diff --shortstat %s 2>/dev/null; "
                                   "git -C %s log --format='%%s' \"$BASE\"..%s 2>/dev/null | head -3"
                                   % (root, branch, root, diff_range(branch), root, branch)),
                       "timeout": 120}) or {}
        rows = [x for x in str(out.get("stdout") or "").splitlines() if x.strip()]
        count = rows[0].strip() if rows else "?"
        stat = rows[1].strip() if len(rows) > 1 else ""
        lines.append("• %s: %s комітів, %s" % (project, count, stat or "змін не видно"))
        # Where the weight is: the five largest files say more about a branch than any subject line.
        weight = _canvas.oh_post("/bash/execute_bash_command",
                         {"command": base_branch_cmd(root) +
                                     "git -C %s diff --numstat %s 2>/dev/null | sort -k1 -rn | head -5" % (root, diff_range(branch)), "timeout": 120}) or {}
        for row in str(weight.get("stdout") or "").splitlines():
            parts = row.split()
            if len(parts) >= 3:
                # The last two components of the path: cutting from the start gave a non-existent path
                # ("p/Http/Controllers/…"), which reads as a typo.
                short = "/".join(parts[2].split("/")[-2:])
                lines.append("    %s  +%s/−%s" % (short, parts[0], parts[1]))
        # Whether the plan is closed — we count it ourselves rather than from somebody's words; deferred items do not count.
        plan = _canvas.oh_post("/bash/execute_bash_command",
                       {"command": "cd %s && for f in $(find . -maxdepth 3 -iname 'PLAN*.md' -not -path './vendor/*'); do o=$(grep '^- \\[ \\]' \"$f\" | grep -civ -e відкладено -e deferred -e '(людина)' -e 'чекає людину' -e 'user:'); c=$(grep -c '^- \\[x\\]' \"$f\"); [ \"$o\" != 0 ] && echo \"$(basename $f): відкритих $o, закритих $c\"; done" % root, "timeout": 120}) or {}
        left = [r for r in str(plan.get("stdout") or "").splitlines() if r.strip()]
        for row in left[:3]:
            lines.append("    ⚠ план не закритий - %s" % row.strip()[:80])
        if not left:
            lines.append("    план закритий: відкритих пунктів не лишилось")
    # The run: the only thing in this message written by a tool rather than by the agent.
    if cid:
        row = _records.recall_goal(cid) or {}
        line = _findings.clean_test_line(row.get("test_line"))
        # a-room-ends-with-a-card-the-owner-can-open: a green run used to be followed by "no run
        # recorded", and a red one vanished as soon as there was history.
        if row.get("test_green") is True and row.get("test_vs_base"):
            lines.append("• прогін: %s (%s)" % (row["test_vs_base"], line or "без подробиць"))
        elif row.get("test_green") is True:
            lines.append("• прогін зелений: %s" % (line or "без подробиць"))
        elif row.get("test_green") is False:
            lines.append("• прогін ЧЕРВОНИЙ: %s" % (line or "без подробиць"))
        elif row.get("test_unmeasured"):
            lines.append("• прогін не виміряно: %s - злиття буде відмовлено"
                         % str(row.get("test_unmeasured"))[:200])
        else:
            lines.append("• прогону не зафіксовано - злиття буде відмовлено")
        history = [h for h in (row.get("test_history") or []) if h.get("line")]
        if len(history) > 1:
            marks = ["%s %s" % ("✓" if h.get("green") else "✗", h["line"][:60])
                     for h in history[-3:]]
            lines.append("• прогони до цього: %s" % " | ".join(marks[:-1]))
    return _common.NL.join(lines)


def preview_stack_name(project, tree_id):
    """sk-run's own name for a preview stack: <leaf, 9 chars>-pv-<first 8 of the tree id>."""
    return _previewgc.stack_name(_records.project_leaf(project), tree_id)


def project_demo(project, row=None):
    """What the app host would preview for this project: "compose", "legacy", "" (none), None (unknown).

    The same order as sk-run `preview`: the room tree's compose.demo.yaml, else the project's, else a
    legacy `.freellm/deploy` (`.rig/deploy`) of the project - read in the canvas, which sees both trees.
    """
    canon = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    home = str((row or {}).get("worktree") or "").rstrip("/")
    tree = "%s/%s" % (home, _records.project_leaf(project)) if home else canon
    command = ("if [ -f %s/compose.demo.yaml ] || [ -f %s/compose.demo.yaml ]; then echo DEMO:compose; "
               "elif [ -r %s/.freellm/deploy ] || [ -r %s/.rig/deploy ]; then echo DEMO:legacy; "
               "else echo DEMO:-; fi" % (tree, canon, canon, canon))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": command, "timeout": 60}) or {}
    except Exception as e:                                       # noqa: BLE001
        _common.log("прев'ю:", "%s: не прочитав, чи є демо - %s" % (project, str(e)[:80]))
        return None
    for line in str(out.get("stdout") or "").splitlines():
        if line.startswith("DEMO:"):
            got = line.split(":", 1)[1].strip()
            return "" if got == "-" else got
    return None


def merge_target(projects):
    """The branch (or branches) a room's work is merged into, by name - base_branch_cmd's rule."""
    names = sorted(set(n for n in (base_branch_name(p) for p in (projects or [])) if n))
    return "/".join(names) or "master"


def task_done_check(project, task, branch="", root=""):
    """`(state, why)` from `common.taskdone` for `task` in `project`: DONE when its file is under docs/TASKS/done/ on the
    project's base branch (`base_branch_cmd`'s rule) or gone from docs/TASKS/ there. THE helper every start/resume path and
    the superseded sweep ask. Without `root` the probe runs in the canvas shell (the bridge); with `root` (a host path of
    the project's repository) it runs in a local bash. `branch` is the asking room's own branch: one the base already
    contains answers OWN (the room whose merge moved the file is not obsolete). UNKNOWN never stops anything."""
    if not project or not _taskdone.is_task_slug(task):
        return _taskdone.UNKNOWN, ""
    where = root or "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    return _taskdone.task_done_state(where, task, _probe_runner(root), base_branch_cmd(where), branch)


def _probe_runner(root=""):
    """`run(script)` for a read-only probe of a project's repository: a local bash when `root` (a host path) is given, else the
    canvas shell (the bridge's way in). Returns the script's stdout; raises when it cannot run (callers read that as unknown)."""
    def run(script):
        if root:
            done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
            return done.stdout
        return str((_canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 60}) or {}).get("stdout") or "")
    return run


def room_merged_check(project, row, cid="", root=""):
    """`(merged, how)` from git for the room `row` of `project` (`common.mergetruth.merged_in_git`, kept per head), or `(None, "unknown")`.
    THE helper every reader that needs to know whether a room's work reached the base asks when the stored flag may be stale: a merge
    a person, an operator branch or a cherry-pick made sets none. Without `root` the probe runs in the canvas shell, with `root` (a
    host path of the project's repository) in a local bash. Never raises."""
    if not project or not row:
        return None, "unknown"
    where = root or "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    try:
        return _mergetruth.merged_cached(row, where, _probe_runner(root), base_branch_cmd(where), str(row.get("task") or ""), cid)
    except Exception:                                            # noqa: BLE001 - an unread repository is not an answer
        return None, "unknown"


def room_merged_proof(project, row, cid=""):
    """`(merged, how)` for a room whose branch the canvas view does not show: `(True, how)` only when `common.mergetruth` proves the work is in
    the base (the branch or a measured head is, or a recorded head that the room itself made is - a hand fast-forward merge - or the rig's
    own merge commit is, or a base commit closed the task naming this room). Asked
    fresh each time, never from the per-head memory, and in both spellings of the repository - the canvas view and the canonical path - so that
    a wrong root in one of them cannot decide: a "yes" from either is proof, nothing else is. A branch that is simply gone is not a merged one.
    `(False, "no")` when git answered no, `(None, "unknown")` when it could not be asked. Never raises."""
    if not project or not row:
        return None, "unknown"
    seen, said = [], []
    for where in ("%s/%s" % (_config.CANVAS_PROJECT_ROOT, project), "%s/%s" % (_config.CANON_ROOT, project)):
        if where in seen:
            continue
        seen.append(where)
        try:
            got = _mergetruth.merged_in_git(row, where, _probe_runner(), base_branch_cmd(where), str(row.get("task") or ""), cid, gone=True)
        except Exception:                                        # noqa: BLE001 - an unread repository is not an answer
            got = (None, "unknown")
        if got[0]:
            return got
        said.append(got[0])
    return (False, "no") if False in said else (None, "unknown")


def task_done_sentence(projects, task, branch="", root=""):
    """"" when a room may work `task` in `projects` (the first is the task's project), else the refusal sentence. The hook
    `rigcore.admission` reaches this through (`common.hooks.task_done_why`). `root`: the projects root on this host."""
    project = next((p for p in (projects or []) if p), "")
    state, why = task_done_check(project, task, branch, root=os.path.join(root, project) if root and project else "")
    return _taskdone.task_sentence(project, task, why, state) if state in _taskdone.CLOSED else ""


def home_exists(cid, row=None):
    """Whether the directory a conversation works in exists. None means we did not find out."""
    where = task_home(cid, row)
    if not where:
        return None
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": "test -d %s && echo YES || echo NO" % where,
                       "timeout": 60}) or {}
    except Exception:                                             # noqa: BLE001
        return None
    said = str(out.get("stdout") or out.get("output") or "")
    if "YES" in said:
        return True
    if "NO" in said:
        return False
    return None


_HOME_GONE = {}                 # conversation id -> when the canvas last answered 404 for it (`task_home`)
HOME_GONE_TTL_S = 600


def task_home(cid, row=None):
    """The directory the task worked in — as the server recorded it, not as we remembered it.

    Our record holds the root of the tree (`<root>/<id>`), while the working directory is one level below
    (`<root>/<id>/<project>`): the server makes the tree per conversation and puts the repository inside it.
    A reviewer given the root stands outside the repository: git answers from what is above, i.e. master, and the
    reviewer goes looking for files upwards — into other projects. So we ask the server.
    """
    gone_at = _HOME_GONE.get(str(cid))
    if gone_at is not None and time.time() - gone_at < HOME_GONE_TTL_S:
        pass                                                      # the canvas said 404 a moment ago: not asked again (and not said again) before the record's own tree is tried
    else:
        try:
            info = _canvas.oh_get("/conversations/" + str(cid)) or {}
            said = str((info.get("workspace") or {}).get("working_dir") or "").strip()
            _HOME_GONE.pop(str(cid), None)
            if said:
                return _records.worktree_here(said)
        except Exception as e:                                        # noqa: BLE001
            gone = "404" in str(e)
            # a deleted conversation (390b9585, 9211a2a2: 456 and 429 such lines in 24 h, one canvas request each, from the auto-merge pass that
            # still walks their unmerged branches): said once, asked again after HOME_GONE_TTL_S in case it was only restarting
            if not gone or gone_at is None:
                _common.log("рев'ю:", "теку задачі %s не запитав: %s" % (str(cid)[:8], str(e)[:80]))
            if gone:
                _HOME_GONE[str(cid)] = time.time()
    row = row if row is not None else (_records.recall_goal(cid) or {})
    tree = _records.worktree_here(row.get("worktree"))
    if not tree:
        return ""
    projects = row.get("projects") or []
    if isinstance(projects, str):
        projects = [p for p in projects.replace(chr(91), chr(32)).replace(chr(93), chr(32))
                    .replace(chr(39), chr(32)).replace(chr(44), chr(32)).split() if p]
    if projects:
        # rig-bridge-43: the project's last segment, which is the directory `git worktree add` made -
        # `libs/php-foundation` lives in the tree as `php-foundation`, not as `libs/php-foundation`.
        return _records.tree_checkout(tree, projects[0])
    return tree


TREE_HEALTH_ARGS = ("rev-parse", "HEAD")
# THE definition of a healthy tree: `<tree>/.git` is a file and git resolves HEAD in it. `rig-worktree-gc` (a host script that cannot import this)
# keeps the same words in its own `tree_healthy`; tests/test_rig_worktree_gc_one_health_2026_10_21.py pins the two together, so a tree the restore
# calls healthy is never one the sweep calls broken (rig-worktree-2026-10-21: the sweep said "broken" of every tree, for want of `$HOME`).
TREE_HEALTH_SH = "git -c 'safe.directory=*' -C \"$p\" " + " ".join(TREE_HEALTH_ARGS)


def own_task_paths(task):
    """The paths a room's own commit force-adds in a project cut over to the task store (design C4 rule 1): its task file, its plan
    and the map's notes. THOSE paths only - every other task's files of the seeded tree stay ignored. `[]` for no id or a malformed one."""
    task = str(task or "")
    if not task or "/" in task or ".." in task.split("/"):
        return []
    return ["docs/TASKS/%s.md" % task, "docs/TASKS/plans/PLAN-%s*.md" % task, "docs/TASKS/notes/map.md"]


def force_add_script(root, task):
    """Shell text that force-adds the room's own paths (`own_task_paths`) in the tree `root`, and does nothing when there are none
    (`git add -f` is the only way past a `.gitignore` that holds `/docs/TASKS/`)."""
    paths = own_task_paths(task)
    if not paths:
        return "true"
    body = 'cd %s && for f in %s; do [ -f "$f" ] && git add -f -- "$f"; done'
    return body % (shlex.quote(str(root)), " ".join(shlex.quote(item) for item in paths))


def seed_task_tree_script(repo, path, task):
    """Shell text that seeds a room's tree of a CUT-OVER project (design C4 rule 2): every store path the tree does not track is written from
    `refs/rig/tasks` through `git archive` (the index and HEAD are never touched), the canonical `PROJECT-MAP.md` is copied when the tree has
    none, and - only when the branch does not yet track the room's own task file - that file, its plan and the map's notes are written and
    committed on the branch as `task: <id> seeded (<tip12>)`, authored `rig` (the rig commits, never the room). Other tasks' files are written
    but never added: they are ignored, so `git status` stays clean. A project that is not cut over is not seeded."""
    q = shlex.quote
    store_rev = _taskfile.TASKS_REF                     # the one owner of the ref name: `taskfile`
    return _common.NL.join([
        "rig_seed() {",
        "  [ -n \"$rig_task\" ] || return 0;",
        "  TASKS_REF=%s" % q(store_rev),               # the store's revision, from `taskfile`: no reader names it by hand
        "  git -C \"$p\" rev-parse --verify --quiet \"$TASKS_REF\" >/dev/null 2>&1 || return 0;",
        "  T=$(mktemp -d) && mkdir -p \"$T/docs/TASKS\" && git -C \"$p\" archive \"$TASKS_REF:docs/TASKS\" 2>/dev/null | tar -x -C \"$T/docs/TASKS\" 2>/dev/null;",
        "  if [ -d \"$T/docs/TASKS\" ]; then",
        "    (cd \"$T\" && find docs/TASKS -type f 2>/dev/null) | while IFS= read -r f; do",
        "      git -C \"$p\" cat-file -e \"HEAD:$f\" 2>/dev/null && continue;",
        "      mkdir -p \"$p/$(dirname \"$f\")\" && cp \"$T/$f\" \"$p/$f\" 2>/dev/null;",
        "    done;",
        "  fi;",
        "  rm -rf \"$T\";",
        "  [ -f \"$p/PROJECT-MAP.md\" ] || cp \"$rig_map\" \"$p/PROJECT-MAP.md\" 2>/dev/null;",
        "  if ! git -C \"$p\" cat-file -e \"HEAD:docs/TASKS/$rig_task.md\" 2>/dev/null; then",
        "    git -C \"$p\" show \"$TASKS_REF:docs/TASKS/$rig_task.md\" > \"$p/docs/TASKS/$rig_task.md\" 2>/dev/null || true;",
        "    if [ -f \"$p/docs/TASKS/$rig_task.md\" ]; then",
        "      (cd \"$p\" && for f in \"docs/TASKS/$rig_task.md\" docs/TASKS/notes/map.md docs/TASKS/plans/PLAN-$rig_task*.md; do [ -f \"$f\" ] && git add -f -- \"$f\"; done) >/dev/null 2>&1;",
        "      tip=$(git -C \"$p\" rev-parse --short \"$TASKS_REF\" 2>/dev/null);",
        "      git -C \"$p\" -c user.name=rig -c user.email=rig@localhost commit -q -m \"task: $rig_task seeded ($tip)\" >/dev/null 2>&1 || true;",
        "    fi",
        "  fi;",
        "  return 0;",
        "}",
        "rig_task=%s" % q(str(task or "")),
        "rig_map=%s" % q(os.path.join(str(repo), "PROJECT-MAP.md")),
    ])


def restore_tree_script(repo, path, branch, lock="", seed=""):
    """Shell text that leaves `path` a live checkout of `branch`; its last line is `RIG_TREE:<verdict>`.

    A healthy tree is left alone; one on a detached HEAD that the branch already contains is put back on
    the branch (`checkout`). A broken tree - a bare `git init` skeleton (what the agent server makes of a
    released path a conversation starts in, with or without the room's uncommitted files in it) or a `.git`
    file pointing at a repository the canvas cannot open - is moved aside, the tree re-added from the branch
    ref with `git worktree add -f`, and the room's own files copied back over it (`RIG_TREE:restored:aside
    <dir>`; nothing is deleted). Anything else in the path, and a detached HEAD holding commits the branch
    lacks, is refused untouched. Never `git init`, never `git worktree prune`.

    A branch that ANOTHER worktree already holds is refused too (`RIG_TREE:refused:branch <b> is held by another tree, <path>`): the
    `worktree add -f -f` below passes git's own "already used by worktree" check, so a room whose tree had been released for its
    task's next room was put back on the branch of the room that replaced it - two live rooms on one branch (2026-11-21).
    "Another" is by identity, not by spelling: a registration is the same tree when the part after `/.worktrees/` (`<id>/<leaf>`) is the same (the panel
    leaves a room's registration in the canvas spelling, `/workspace/.worktrees/...`, while the restore is asked for CANON_ROOT's), and a holder whose
    directory is gone (git lists it `prunable`) holds nothing.

    `seed` (a task id, design C4 rule 2): a tree of a project cut over to the task store is seeded on every verdict - the store's files the tree
    does not track, the map, and the seed commit of the room's own task file when the branch has none (`seed_task_tree_script`). A project that is
    not cut over passes none and the tree is exactly as it was."""
    q = shlex.quote
    body = r'''p=@P@; r=@R@; b=@B@
if [ -f "$p/.git" ] && @H@ >/dev/null 2>&1; then
  if git -C "$p" symbolic-ref -q HEAD >/dev/null 2>&1; then rig_seed; echo RIG_TREE:healthy; exit 0; fi
  git -C "$p" merge-base --is-ancestor HEAD "refs/heads/$b" 2>/dev/null \
    || { echo "RIG_TREE:refused:it is on a detached HEAD that holds commits branch $b lacks"; exit 0; }
  out=$(git -C "$p" checkout -q "$b" 2>&1) && { rig_seed; echo RIG_TREE:reattached; } \
    || echo "RIG_TREE:refused:detached HEAD, checkout of $b failed: $(printf %s "$out" | tail -n 2 | tr '\n' ' ')"
  exit 0
fi
git -C "$r" rev-parse --verify --quiet "refs/heads/$b" >/dev/null 2>&1 || { echo "RIG_TREE:refused:branch $b is not in $r"; exit 0; }
other=$(git -C "$r" worktree list --porcelain 2>/dev/null | awk -v want="refs/heads/$b" -v me="$p" 'function key(s, i) { i=index(s, "/.worktrees/"); return i ? substr(s, i+12) : s } /^worktree /{w=substr($0,10)} /^branch /{if (substr($0,8)==want && key(w)!=key(me)) print w}' \
  | while IFS= read -r w; do [ -d "$w" ] && { printf '%s\n' "$w"; break; }; done)
[ -n "$other" ] && { echo "RIG_TREE:refused:branch $b is held by another tree, $other"; exit 0; }
aside=
if [ -e "$p" ] || [ -L "$p" ]; then
  if [ -f "$p/.git" ] || { [ -d "$p/.git" ] && [ ! -L "$p/.git" ] && [ ! -e "$p/.git/packed-refs" ] && [ ! -e "$p/.git/index" ] \
     && [ -z "$(find "$p/.git/objects" "$p/.git/refs" -type f 2>/dev/null | head -n 1)" ]; }; then
    if [ -z "$(find "$p" -mindepth 1 -maxdepth 1 ! -name .git ! -name node_modules 2>/dev/null | head -n 1)" ]; then
      rm -rf "$p/.git"; [ -L "$p/node_modules" ] && rm -f "$p/node_modules"
    else
      aside="$p.rig-aside-$(date +%s)"; mv "$p" "$aside" || { echo "RIG_TREE:refused:cannot move it aside"; exit 0; }
    fi
  fi
  [ -z "$aside" ] && { rmdir "$p" 2>/dev/null || { echo "RIG_TREE:refused:it holds files that are not a git init skeleton"; exit 0; }; }
fi
out=$(git -C "$r" worktree add -f -f "$p" "$b" 2>&1) || { [ -n "$aside" ] && [ ! -e "$p" ] && mv "$aside" "$p"; echo "RIG_TREE:refused:$(printf %s "$out" | tail -n 2 | tr '\n' ' ')"; exit 0; }
if [ -n "$aside" ]; then
  (cd "$aside" && tar cf - --exclude=./.git --exclude=./node_modules .) | tar xf - -C "$p" 2>/dev/null
  rig_seed; echo "RIG_TREE:restored:aside $aside"
else
  rig_seed; echo RIG_TREE:restored
fi'''
    body = body.replace("@P@", q(path)).replace("@R@", q(repo)).replace("@B@", q(branch)).replace("@H@", TREE_HEALTH_SH)
    seed_body = seed_task_tree_script(repo, path, seed) if seed else "rig_seed() { return 0; }"
    return "(\n" + seed_body + "\n" + body + "\n)" + (lock_tree_script(repo, path, lock) if lock else "")


TREE_LOCK_PREFIX = "rig:"             # a lock this rig took; `rig-worktree-gc`, `safe_prune_command` and sk-worktree skip any lock


def lock_tree_script(repo, path, reason):
    """Shell text that `git worktree lock`s the checkout `path` of `repo` with `reason`, only when it is a live checkout.

    rig-review-2026-10-11-a-review-reads-the-branch: `rig-worktree-gc` removed the trees of finished but unmerged rooms
    304 times in 30 h, under reviewers that were reading them. Every tree handed to a review, a preview or a merge is
    locked with a reason that names who holds it (`rig: <holder>`); a merge or an abandon removes it with `-f -f`, a
    retired reviewer unlocks its own (`unlock_tree_script`). Locking an already locked tree is a silent no-op."""
    q = shlex.quote
    return ("\n[ -f %s/.git ] && git -C %s worktree lock --reason %s %s >/dev/null 2>&1; true"
            % (q(path), q(repo), q("%s %s" % (TREE_LOCK_PREFIX, reason)), q(path)))


def unlock_tree_script(repo, path):
    """Shell text that unlocks the checkout `path` of `repo` when this rig locked it (reason `rig: ...`); anything else stays."""
    q = shlex.quote
    return ("\ncase \"$(git -C %s worktree list --porcelain 2>/dev/null | grep -A3 -Fx %s | grep '^locked')\" in "
            "'locked rig:'*) git -C %s worktree unlock %s >/dev/null 2>&1;; esac; true"
            % (q(repo), q("worktree " + path), q(repo), q(path)))


def _tree_of(path):
    """(`<CANON_ROOT>/.worktrees/<id>/<leaf>`, leaf) for a path inside a room's tree, else None."""
    host = _records.worktree_on_host(path).rstrip("/")
    prefix = _config.CANON_ROOT.rstrip("/") + "/.worktrees/"
    if not host.startswith(prefix):
        return None
    parts = host[len(prefix):].split("/")
    return (prefix + "/".join(parts[:2]), parts[1]) if len(parts) >= 2 and parts[0] and parts[1] else None


def seed_task_of(project, task):
    """The task id a room's tree is seeded for, or "" when the project is not cut over to the task store (design C4 rule 2: the seed is active
    only in a cut-over project, and `tasks.store_projects` is data, not a rule)."""
    if not task or "/" in str(task) or ".." in str(task).split("/"):
        return ""
    root = os.path.join(_config.projects_root(), project) if project else ""
    try:
        return str(task) if _taskfile.cut_over(root) else ""
    except Exception:                                            # noqa: BLE001 - a setting that cannot be read cuts nobody over
        return ""


def ensure_task_tree(home, projects, branch, lock="", task=""):
    """(ok, why): a task's tree under `.worktrees/` is a live checkout of `branch`, re-added if released.

    False only on a positive refusal, which the caller says once and stops on. An unreadable answer is
    "unknown" and passes, as `home_exists` does - the canvas being down is not this function's news.

    `lock` (a holder, e.g. "review of 1a2b3c4d"): the tree is also `git worktree lock`ed for it (`lock_tree_script`), so
    that no sweep removes it while the branch is unmerged; a merge or an abandon removes it regardless.

    `task` (a task id): the tree is seeded from the task store when its project is cut over (design C4 rule 2), so a restored tree - and a
    healthy one - gets the store's files, the map and the seed commit of the room's own task file. Nobody passes it before step 9 of the
    bookkeeping design: `RIG_TASKS_STORE_PROJECTS` lists the projects that read their tasks from the store, and it is empty of everyone else."""
    found = _tree_of(home) if home else None
    if not found:
        return True, ""
    checkout, leaf = found
    project = next((p for p in (projects or []) if _records.tree_leaf(p) == leaf), None)
    if not project or not branch:
        return False, "дерево %s: невідомо, чий це проєкт або гілка (%s / %s)" % (checkout, project or "?", branch or "?")
    script = restore_tree_script(_records.project_on_host(project), checkout, branch, lock=lock, seed=seed_task_of(project, task))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 180}) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("дерево:", "%s не перевірилось: %s" % (checkout, str(e)[:80]))
        return True, ""
    marks = [l for l in str(out.get("stdout") or out.get("output") or "").splitlines() if l.startswith("RIG_TREE:")]
    said = marks[-1][len("RIG_TREE:"):] if marks else ""
    if said.startswith("restored"):
        _common.log("дерево:", "%s було відпущене або зламане - повернуте на гілку %s (git worktree add)%s"
                    % (checkout, branch, "; файли кімнати перенесено, стара тека: " + said[len("restored:aside "):]
                       if said.startswith("restored:aside ") else ""))
    if said == "reattached":
        _common.log("дерево:", "%s стояло на відчепленій голові - знову на гілці %s" % (checkout, branch))
    if said.startswith("refused:"):
        if "is held by another tree" in said:
            _common.log("tree:", "%s: branch %s is held by another tree - no second place on the branch is opened, the room is not restored (%s)"
                        % (checkout, branch, said[len("refused:"):].strip()[:160]))
        return False, "дерево %s: %s" % (checkout, said[len("refused:"):].strip()[:200])
    return True, ""


def tree_missing(path):
    """True only when `path` is inside `<root>/.worktrees/<id>/<leaf>`, the `.worktrees` root itself is readable, and that tree has
    no `.git` link file. A root the shell cannot see is a host or mount problem: unknown, not gone.

    A conversation started in such a path makes the directory and runs `git init` in it (agent-server
    `_ensure_workspace_is_git_repo`), so a caller refuses before the canvas is asked."""
    found = _tree_of(path) if path else None
    if not found:
        return False
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                      {"command": "[ -d %s ] || echo RIG_ROOT_UNREADABLE; [ -f %s/.git ] && echo RIG_TREE_OK || echo RIG_TREE_GONE"
                                  % (shlex.quote(found[0].rsplit("/", 2)[0]), shlex.quote(found[0])),
                       "timeout": 60}) or {}
    except Exception:                                             # noqa: BLE001
        return False
    said = str(out.get("stdout") or out.get("output") or "")
    return "RIG_TREE_GONE" in said and "RIG_ROOT_UNREADABLE" not in said


ROOM_RETIRED_MARK = "room retired"        # also the first words of sk-run's refusal for a tree that is gone


def room_tree_retired(cid, row=None):
    """"" for a room that still has its own tree, else the sentence that says why it has none.

    rig-bridge-2026-10-03: goal-watch re-ran sk-run for ~58 finished rooms every pass (1099 pie-js and 1043
    @foundation runs); each answered "worktree ... does not exist" or "declares no toolchain" because the room's
    tree was gone, or was only the `git init` skeleton the agent server makes of a released path, and each
    answer became `test_unmeasured` on the room. A missing tree is the room's retirement, not a defect of the
    project, and measuring in it is pointless; the branch is untouched and a reviewer start re-adds the tree
    (`ensure_task_tree`). Only a room with a recorded own tree is asked; an unreadable answer is "not retired".
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    if not row.get("worktree"):
        return ""
    home = task_home(cid, row)
    if not home or not tree_missing(home):
        return ""
    return ("%s: its own tree %s is gone or holds only a git-init skeleton - nothing here can be measured; the "
            "work stays on branch %s (a reviewer start re-adds the tree). Not a project defect."
            % (ROOM_RETIRED_MARK, home, row.get("branch") or "?"))


def task_repo(cid, project=None, row=None):
    """Where this task's work actually is: its worktree, or the canonical checkout of the project.

    A task with a worktree commits there; `/workspace/<project>` stands on master and is almost always
    clean, so asking it about changes answers "nothing" about work it cannot see.
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    home = task_home(cid, row)
    if home:
        return home
    if not project:
        apps = _records.row_projects(row)
        project = apps[0] if apps else ""
    return "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)


def git_changes(cid, project):
    """Changed files, from the server rather than from a shell.

    `/api/git/changes` is server-level and takes an absolute `path`: there is no per-conversation git
    route in this build (checked in /openapi.json, 05.09.2026), and the one this used to call answered
    404 on every invocation.
    """
    return _canvas.oh_get("/git/changes", path=task_repo(cid, project))


def git_commits(cid, project=None, limit=10):
    """The task tree's recent commits — `/api/git/commits`, previously unused."""
    return _canvas.oh_get("/git/commits", path=task_repo(cid, project), limit=limit)


def git_commit_changes(cid, sha, project=None):
    """Which files one commit touched — `/api/git/commits/{sha}/changes`, previously unused."""
    return _canvas.oh_get("/git/commits/%s/changes" % sha, path=task_repo(cid, project))


def git_diff(cid, path):
    """The endpoint returns both sides, not a patch, so the patch is built here."""
    import difflib

    d = _canvas.oh_get("/git/diff", path=path)
    old = (d.get("old_content") or "").splitlines()
    new = (d.get("new_content") or "").splitlines()
    body = list(difflib.unified_diff(old, new, fromfile="a/" + path, tofile="b/" + path,
                                     lineterm="", n=3))
    return d.get("type"), _common.NL.join(body)


# -- tables this module reads, moved here from bridge.py
PROJECT_CONTAINERS = _projectlist.CONTAINERS
# Not a project: per-conversation scratch space that the sandbox image ships.
PROJECT_SKIP = {"project"}
SECRET_SHAPES = _secretmask.PATTERNS         # the commit gate's shapes ARE the masking shapes: one table, `rigcore.common.secretmask`
HYGIENE_JUNK_DEFAULT = (
    "core.[0-9]*", "*.log", "*.tmp", "*.bak*", "*.backup", "*.swp", "*~", "*.orig", "*.rej",   # *.bak* misses .backup (s15)
    ".DS_Store", "Thumbs.db",
    "tmp_*", ".scratch/",               # a room's scratch scripts (poster-gen-01 left tmp_*.php; the rig's own convention is .scratch/)
    "__pycache__/", ".pytest_cache/", "coverage/", "node_modules/", ".freellm/obs/",
    "*.timestamp-*.mjs", "*.timestamp-*.js",
    # test-runner artefacts (rig-bridge-2026-09-30-a-blocked-room-with-artefacts-is-shown-mergeable)
    "test-results/", "playwright-report/", "blob-report/", ".nyc_output/", "*.tsbuildinfo", ".last-run.json",
)
HYGIENE_TASK_AWARE = ("PROJECT-MAP.md",)
BASE_RULE_SH = _basebranch.RULE_SH          # the one base-branch rule (rigcore.common.basebranch): its shell form, for the canvas shell
_hooks.set_task_done(task_done_sentence)
__all__ = ['UNTRACK_MAX', 'untrack_newly_ignored_cmd', 'VIEW_ROOTS_DEFAULT', '_discover_projects', '_hygiene_to_pathspec', '_subdirs', 'attach_branch', 'base_branch_cmd', 'base_branch_name', 'branch_head', 'branch_is_empty', 'branch_load', 'branch_name', 'branch_state', 'branch_summary', 'claim_of', 'claim_projects', 'claim_stale', 'ROOM_RETIRED_MARK', 'room_tree_retired', 'checkpoint_commit', 'commit_tree', 'claims_dir', 'conversation_projects', 'detach_branch', 'diff_range', 'drop_empty_branch', 'ensure_task_tree', 'lock_tree_script', 'unlock_tree_script', 'TREE_LOCK_PREFIX', 'git_changes', 'git_commit_changes', 'git_commit_task', 'git_commits', 'git_diff', 'merge_state', 'git_secrets_in_staged', 'git_start_branch', 'head_contains', 'home_exists', 'hygiene_junk_lines', 'hygiene_project_overrides', 'hygiene_project_setting', 'hygiene_task_names_file', 'is_project_root', 'junk_pathspecs', 'known_projects', 'mentioned_projects', 'merge_target', 'preview_stack_name', 'project_demo', 'prune_view_roots', 'release_claims', 'restore_tree_script', 'room_progress', 'diff_signature', 'row_head', 'safe_prune_command', 'snapshot_tree', 'switch_to_branch', 'task_branches', 'task_done_check', 'task_done_sentence', 'task_home', 'task_repo', 'tree_dirty', 'tree_missing', 'tree_state', 'tree_teardown', 'warm_tree', 'worktree_brief', 'worktree_rebase_to_local', 'PROJECT_CONTAINERS', 'PROJECT_SKIP', 'SECRET_SHAPES', 'HYGIENE_JUNK_DEFAULT', 'HYGIENE_TASK_AWARE', 'BASE_RULE_SH']
