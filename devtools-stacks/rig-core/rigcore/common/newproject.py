"""`rigcore.common.newproject` - what a new project is, for both doors that make one (the Telegram "new project" button and the panel's form).

The Telegram door cannot write anything itself: the bridge has no access to `/workspace` and an agent room is denied `git init` there, so it
asks a room to create the folder with the minimal structure (`layout`: README.md and .gitignore). It shares the name rule (`NAME_RE`,
`valid_name`) and the promise of what the folder holds. The panel door runs on the host that owns the projects root, so it can do the whole
job: `plan` says what would be made (nothing is written), `create` makes it - the folder directly under the projects root, the files, a git
repository and a first commit (a room needs a commit to cut its worktree from). Nothing is ever cloned, pushed or made outside the root, and
an existing name is refused, never merged into.

Stdlib and `filestore` only; host-safe.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess

import rigcore.common.filestore as _fs

NAME_RE = re.compile(r"^[a-z][a-z0-9._@-]{1,40}$")
RESERVED = frozenset({"libs", "components", "project", "docs", "node_modules", "vendor"})   # the containers and what a tool puts at the top
INVALID, RESERVED_NAME, EXISTS, NO_ROOT, STALE, FAILED = "invalid", "reserved", "exists", "no_root", "stale", "failed"
BRANCH = "main"
AUTHOR = ("owner", "owner@panel")
GITIGNORE = "node_modules/\nvendor/\n.env\n.env.*\n!.env.example\n*.log\n.DS_Store\n"


def normalize(name):
    """The name as the rule reads it: trimmed and lower-case."""
    return str(name or "").strip().lower()


def valid_name(name):
    """True when `name` is one word of lower-case letters, digits and `._@-`, starting with a letter (the rule the Telegram prompt always had)."""
    return bool(NAME_RE.fullmatch(name or "")) and ".." not in name and not name.endswith((".", ".git", ".lock"))


def layout(name):
    """`[(relative path, text)]` a new project starts with. README.md and .gitignore are what the Telegram door promises too; `docs/TASKS/` is what
    the rig needs to list the project and take its tasks."""
    return [("README.md", "# %s\n\nA project of the rig. Say here what it is.\n" % name), (".gitignore", GITIGNORE), ("docs/TASKS/.gitkeep", "")]


def _leaf(path):
    return str(path).rstrip("/").rsplit("/", 1)[-1].lower()


def refusal(root, name, known=()):
    """`""` when `name` may become a new project directly under `root`, else why not: `INVALID`, `RESERVED_NAME`, `NO_ROOT`, or `EXISTS` (a
    known project of that path or last segment, or any entry of that name on disk, whatever its case)."""
    if not valid_name(name):
        return INVALID
    if name in RESERVED:
        return RESERVED_NAME
    if not root or not os.path.isdir(root):
        return NO_ROOT
    if any(_leaf(project) == name for project in known or ()):
        return EXISTS
    if name in {entry.lower() for entry in _fs.names(root)} or os.path.lexists(os.path.join(root, name)):
        return EXISTS
    return ""


def _digest(name, path, files):
    return hashlib.sha1(json.dumps([name, path, files], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def plan(root, name, known=()):
    """What creating `name` under `root` would do, written nowhere: `{name, path, branch, files: [{path, bytes}], refused, digest}`. `refused` is
    a `refusal` code or "". The `digest` identifies exactly this plan: `create` does nothing unless it is handed the digest the owner saw."""
    name = normalize(name)
    why = refusal(root, name, known)
    path = os.path.join(root or "", name)
    files = layout(name) if valid_name(name) else []
    return {"name": name, "path": path, "branch": BRANCH, "refused": why,
            "files": [{"path": rel, "bytes": len(text.encode("utf-8"))} for rel, text in files],
            "digest": _digest(name, path, files)}


def _run_git(path, *args):
    done = subprocess.run(["git", "-c", "safe.directory=" + path, "-C", path, "-c", "user.name=" + AUTHOR[0], "-c", "user.email=" + AUTHOR[1],
                           "-c", "commit.gpgsign=false", *args], capture_output=True, text=True, timeout=60)
    return done.returncode, (done.stdout + done.stderr).strip()


def _is_child(root, path):
    """True when `path` is a direct child of `root` once symlinks are resolved."""
    return os.path.dirname(os.path.realpath(path)) == os.path.realpath(root)


def create(root, name, confirm, known=()):
    """Make the project. `(result, "")` on success (`{name, path, branch, commit, files}`), else `(None, code)` with a `refusal` code, `STALE` (the
    digest is not the plan's now: the page showed something else) or `FAILED` (a step broke; what was made is removed again, and only what this
    call made). The folder is made with `os.mkdir`, so a name that appeared meanwhile is refused, not entered."""
    shown = plan(root, name, known)
    if shown["refused"]:
        return None, shown["refused"]
    if str(confirm or "") != shown["digest"]:
        return None, STALE
    path = shown["path"]
    if not _is_child(root, os.path.join(root, shown["name"])):
        return None, INVALID
    try:
        os.mkdir(path, 0o755)
    except FileExistsError:
        return None, EXISTS
    except OSError:
        return None, FAILED
    try:
        for rel, text in layout(shown["name"]):
            _fs.atomic_write(os.path.join(path, *rel.split("/")), text)
        steps = [("init", "-q", "-b", BRANCH), ("add", "-A"), ("commit", "-q", "-m", "project: %s" % shown["name"])]
        for step in steps:
            code, out = _run_git(path, *step)
            if code != 0:
                raise OSError("git %s: %s" % (step[0], out[:160]))
        sha = _run_git(path, "rev-parse", "HEAD")[1]
    except OSError:
        if _is_child(root, path):
            shutil.rmtree(path, ignore_errors=True)       # only the folder this call just made
        return None, FAILED
    return {"name": shown["name"], "path": path, "branch": BRANCH, "commit": sha[:12], "files": [item["path"] for item in shown["files"]]}, ""


__all__ = ["AUTHOR", "BRANCH", "EXISTS", "FAILED", "GITIGNORE", "INVALID", "NAME_RE", "NO_ROOT", "RESERVED", "RESERVED_NAME", "STALE", "create",
           "layout", "normalize", "plan", "refusal", "valid_name"]
