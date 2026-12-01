"""`rigcore.common.newproject` - what a new project is, for both doors that make one (the Telegram "new project" button and the panel's form).

The Telegram door cannot write anything itself: the bridge has no access to `/workspace` and an agent room is denied `git init` there, so it
asks a room to create the folder with the minimal structure (`layout`: README.md and .gitignore). It shares the name rule (`NAME_RE`,
`valid_name`) and the promise of what the folder holds. The panel door runs on the host that owns the projects root, so it can do the whole
job: `plan` says what would be made (nothing is written), `create` makes it - the folder directly under the projects root, the files, a git
repository on the plan's branch and a first commit (a room needs a commit to cut its worktree from). The branch is `BRANCH` unless the caller
names an initial one (`initial_branch`), and the plan's digest binds the create to the branch it showed. Nothing is ever cloned, pushed or
made outside the root, and an existing name is refused, never merged into.

An EXISTING folder is taken in by the third door, `adopt_plan` / `adopt` (2026-10-25: kontrl-mobile came in by hand the day before - `git init`,
`.dart_tool` in `.megaignore` - and the owner's rule is that no such step is ever done by hand). What adopt adds is only what is missing: a git
repository with a first commit when there is none, and the directories its tools regenerate (its toolchain packs' `overlay`) in `.gitignore` and `.megaignore`, as
one commit of those two files. On a folder that has all of it, adopt changes nothing.

Stdlib and `filestore` only; host-safe.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess

import rigcore.common.filestore as _fs
import rigcore.common.packspec as _packspec
import rigcore.common.projectsource as _ps

NAME_RE = re.compile(r"^[a-z][a-z0-9._@-]{1,40}$")
RESERVED = frozenset({"libs", "components", "project", "docs", "node_modules", "vendor"})   # the containers and what a tool puts at the top
INVALID, RESERVED_NAME, EXISTS, NO_ROOT, STALE, FAILED = "invalid", "reserved", "exists", "no_root", "stale", "failed"
MISSING = "missing"
BAD_BRANCH = "bad_branch"
BRANCH = "main"
AUTHOR = ("owner", "owner@panel")
GITIGNORE = "node_modules/\nvendor/\n.env\n.env.*\n!.env.example\n*.log\n.DS_Store\n"
IGNORE_FILES = (".gitignore", ".megaignore")


def normalize(name):
    """The name as the rule reads it: trimmed and lower-case."""
    return str(name or "").strip().lower()


def valid_name(name):
    """True when `name` is one word of lower-case letters, digits and `._@-`, starting with a letter (the rule the Telegram prompt always had)."""
    return bool(NAME_RE.fullmatch(name or "")) and ".." not in name and not name.endswith((".", ".git", ".lock"))


def initial_branch(branch):
    """The initial branch of a new local repository: the trimmed name when git may start a ref with it, `BRANCH` when nothing was given, else
    None (the refusal). The shape is the clone's branch rule (`_ps.BRANCH`); on top of it git itself refuses a `..`, a `//`, a name that ends
    in `.`, `.lock` or `/`, and `HEAD` itself (a symbolic ref, not a branch)."""
    text = str(branch or "").strip()
    if not text:
        return BRANCH
    if (not _ps.BRANCH.fullmatch(text) or ".." in text or "//" in text or text.endswith((".", ".lock", "/")) or text == "HEAD"):
        return None
    return text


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


def _digest(name, path, files, branch=None):
    """The 16-hex of the plan: name, path, files - and the branch, when the plan carries one (adopt's plans do not: their digest keeps the old
    shape, so a preview that is in flight when the code moves keeps confirming)."""
    payload = [name, path, files] + ([branch] if branch is not None else [])
    return hashlib.sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def plan(root, name, known=(), branch=None):
    """What creating `name` under `root` would do, written nowhere: `{name, path, branch, files: [{path, bytes}], refused, digest}`. `branch` is
    the optional initial branch (`initial_branch`: `BRANCH` when omitted); a name git may not start with is `BAD_BRANCH`. `refused` is a
    `refusal` code or "". The `digest` identifies exactly this plan - branch included: `create` does nothing unless it is handed the digest of
    the plan the owner saw, and a create for another branch is `STALE`."""
    name = normalize(name)
    chosen = initial_branch(branch)
    why = refusal(root, name, known)
    if not why and chosen is None:
        why = BAD_BRANCH
    path = os.path.join(root or "", name)
    files = layout(name) if valid_name(name) else []
    shown = BRANCH if chosen is None else chosen
    return {"name": name, "path": path, "branch": shown, "refused": why,
            "files": [{"path": rel, "bytes": len(text.encode("utf-8"))} for rel, text in files],
            "digest": _digest(name, path, files, shown)}


def _run_git(path, *args):
    done = subprocess.run(["git", "-c", "safe.directory=" + path, "-C", path, "-c", "user.name=" + AUTHOR[0], "-c", "user.email=" + AUTHOR[1],
                           "-c", "commit.gpgsign=false", *args], capture_output=True, text=True, timeout=60)
    return done.returncode, (done.stdout + done.stderr).strip()


def _is_child(root, path):
    """True when `path` is a direct child of `root` once symlinks are resolved."""
    return os.path.dirname(os.path.realpath(path)) == os.path.realpath(root)


def create(root, name, confirm, known=(), branch=None):
    """Make the project on the branch `plan` showed (`initial_branch` of `branch`, `BRANCH` when omitted). `(result, "")` on success
    (`{name, path, branch, commit, files}`), else `(None, code)` with a `refusal` code (a name git may not start with is `BAD_BRANCH`), `STALE`
    (the digest is not the plan's now: the page showed something else, another branch among them) or `FAILED` (a step broke; what was made is
    removed again, and only what this call made). The folder is made with `os.mkdir`, so a name that appeared meanwhile is refused, not
    entered."""
    shown = plan(root, name, known, branch)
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
        steps = [("init", "-q", "-b", shown["branch"]), ("add", "-A"), ("commit", "-q", "-m", "project: %s" % shown["name"])]
        for step in steps:
            code, out = _run_git(path, *step)
            if code != 0:
                raise OSError("git %s: %s" % (step[0], out[:160]))
        sha = _run_git(path, "rev-parse", "HEAD")[1]
    except OSError:
        if _is_child(root, path):
            shutil.rmtree(path, ignore_errors=True)       # only the folder this call just made
        return None, FAILED
    return {"name": shown["name"], "path": path, "branch": shown["branch"], "commit": sha[:12], "files": [item["path"] for item in shown["files"]]}, ""



def generated_dirs(path):
    """The directories the tools of the project at `path` regenerate - never source, so out of git and out of MEGA's sync (a synced
    `.dart_tool` of 0.5 GB is every Flutter build pushed to the cloud): the `[deps] overlay` of every toolchain pack the project resolves
    to (`rigcore.common.packspec`, the one owner; flutter344 -> .dart_tool, build), in a stable order."""
    try:
        resolved, _refused = _packspec.resolve_project(path)
    except ValueError:
        return []
    out = []
    for name, _folder in resolved:
        pack = _packspec.pack_named(name)
        out += [d for d in ((pack or {}).get("deps") or {}).get("overlay") or [] if d not in out]
    return out


def _ignores(kind, text, entry):
    """True when the ignore file `kind` (`.gitignore` / `.megaignore`) already keeps the directory `entry` out. Spellings that mean the
    root directory or any directory of that name count (`build`, `build/`, `/build/`, `**/build`; MEGA's `-dnG:build`, `-:build`); a
    negation or a comment does not."""
    for raw in text.replace(chr(0xFEFF), "").splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", "!")):
            continue
        if kind == ".megaignore":
            found = re.match(r"^-[A-Za-z]*:(.+)$", line)
            if found and found.group(1).strip().strip("/") == entry:
                return True
        else:
            bare = line.strip("/")
            if (bare[3:] if bare.startswith("**/") else bare).strip("/") == entry:
                return True
    return False


def _ignore_line(kind, entry):
    return "-dnG:%s" % entry if kind == ".megaignore" else "%s/" % entry


def adopt_refusal(root, name):
    """`""` when `name` is an existing folder directly under `root` that adopt may work in, else `INVALID`, `RESERVED_NAME`, `NO_ROOT` or
    `MISSING` (no such folder, or a link: adopt never follows one out of the root)."""
    if not valid_name(name):
        return INVALID
    if name in RESERVED:
        return RESERVED_NAME
    if not root or not os.path.isdir(root):
        return NO_ROOT
    path = os.path.join(root, name)
    if os.path.islink(path) or not os.path.isdir(path) or not _is_child(root, path):
        return MISSING
    return ""


def adopt_plan(root, name, known=()):
    """What adopting the folder `name` under `root` would do, written nowhere: `{name, path, branch, git, add, nothing, refused, digest}`.
    `git` is "init" (no repository: `git init` and a first commit of the whole folder) or "present"; `add` is `{ignore file: [lines]}`
    of what is missing; `nothing` is true when there is nothing to do. `known` is accepted for the panel's one call shape."""
    name = normalize(name)
    why = adopt_refusal(root, name)
    path = os.path.join(root or "", name)
    add, git = {}, "present"
    if not why:
        git = "present" if os.path.lexists(os.path.join(path, ".git")) else "init"
        for kind in IGNORE_FILES:
            text = _fs.read_text(os.path.join(path, kind))
            lines = [_ignore_line(kind, d) for d in generated_dirs(path) if not _ignores(kind, text, d)]
            if lines:
                add[kind] = lines
    nothing = not why and git == "present" and not add
    return {"name": name, "path": path, "branch": BRANCH, "git": git, "add": add, "nothing": nothing, "refused": why,
            "digest": _digest(name, path, [git, sorted(add.items())])}


def _append(path, lines):
    """Append `lines` to the text file at `path` (made when absent), in the file's own line ending, its first byte (a BOM) kept. Returns the
    bytes it had (None: there was no file), for an undo."""
    old = _fs.read_bytes(path)
    text = (old or b"").decode("utf-8", "surrogateescape")
    eol = "\r\n" if "\r\n" in text else "\n"
    if text and not text.endswith(("\n", "\r")):
        text += eol
    _fs.atomic_write(path, (text + eol.join(lines) + eol).encode("utf-8", "surrogateescape"))
    return old


def adopt(root, name, confirm, known=()):
    """Do what `adopt_plan` showed. `(result, "")` on success (`{name, path, branch, git, added, commit}`, `commit` "" when there was nothing
    to do), else `(None, code)`: a refusal, `STALE` (not the plan the owner saw) or `FAILED` (a step broke; the ignore files are put back and
    a repository this call made is removed). With a repository already there, the commit holds the two ignore files ONLY (`git commit --
    <files>`): whatever else the owner has staged or changed stays as it was. Never pushes."""
    shown = adopt_plan(root, name, known)
    if shown["refused"]:
        return None, shown["refused"]
    if str(confirm or "") != shown["digest"]:
        return None, STALE
    path, made = shown["path"], dict(name=shown["name"], path=shown["path"], branch=BRANCH, git=shown["git"], added=shown["add"])
    if shown["nothing"]:
        return dict(made, commit=""), ""
    before = {}
    try:
        for kind, lines in sorted(shown["add"].items()):
            before[kind] = _append(os.path.join(path, kind), lines)
        files = sorted(before)
        if shown["git"] == "init":
            steps = [("init", "-q", "-b", BRANCH), ("add", "-A"), ("commit", "-q", "-m", "project: adopt %s" % shown["name"])]
        else:
            steps = [("add", "--") + tuple(files),
                     ("commit", "-q", "-m", "project: %s keeps what its tools regenerate out of git and MEGA" % shown["name"], "--") + tuple(files)]
        for step in steps:
            code, out = _run_git(path, *step)
            if code != 0:
                raise OSError("git %s: %s" % (step[0], out[:160]))
        sha = _run_git(path, "rev-parse", "HEAD")[1]
    except OSError:
        for kind, old in before.items():
            target = os.path.join(path, kind)
            if old is None:
                if os.path.isfile(target):
                    os.unlink(target)
            else:
                _fs.atomic_write(target, old)
        if shown["git"] == "init" and _is_child(root, path):
            shutil.rmtree(os.path.join(path, ".git"), ignore_errors=True)      # only the repository this call made
        return None, FAILED
    return dict(made, commit=sha[:12]), ""


__all__ = ["AUTHOR", "BAD_BRANCH", "BRANCH", "EXISTS", "FAILED", "GITIGNORE", "IGNORE_FILES", "INVALID", "MISSING", "NAME_RE", "NO_ROOT",
           "RESERVED", "RESERVED_NAME", "STALE", "adopt", "adopt_plan", "adopt_refusal", "create", "generated_dirs", "initial_branch", "layout",
           "normalize", "plan", "refusal", "valid_name"]
