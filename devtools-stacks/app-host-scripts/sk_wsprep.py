"""sk_wsprep.py - what a room's tree lacks that its workspace packages' type declarations need (used by sk-validate.py).

Measured 2026-10-18 (an independent review of the validate gate): a pie-js room's tree has no `packages/core/dist`
(built output, gitignored), the canonical tree has. `@pie-js/core` is a workspace package whose package.json says
`types: ./dist/types/index.d.ts`; inside the check container the shared node_modules volume links it to
`<workdir>/packages/core`, i.e. the room's own tree, so tsc reports TS2307 "Cannot find module '@pie-js/core'" on
the room's files. The base comparison runs in the canonical tree, where it resolves, so every such error came out
"new" and the gate went red: 21 of 37 validate-red rooms.

Everything here is derived from the project's own files (root package.json `workspaces`, each package's declared
entry points, its own `build` script) and from git; no project is named. Pure functions over directories, so they
are testable without docker.

  workspace_packages(root)            -> [{rel, name, pj}]            the workspace packages of a checkout
  declared_entries(pj)                -> [relative path, ...]         what the package says consumers load
  missing_outputs(tree, canon, pkgs)  -> [{rel, name, outdir, pj}]    declared outputs the tree lacks, canonical has
  source_matches(tree, canon, rel, outdir) -> bool                    canonical's build is of the tree's own source
  build_order(items)                  -> items, dependencies first
  module_of(msg)                      -> the bare module a TS2307 message names, or ""
  is_environment(msg, canon, pkgs, env_names) -> bool                 unresolved, and only for a package that could not be provided
"""
import glob
import json
import os
import re
import shutil
import subprocess

GIT = ["git", "-c", "safe.directory=*"]


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _git(repo, *args):
    r = subprocess.run(GIT + ["-C", repo] + list(args), capture_output=True, text=True)
    return r.returncode, r.stdout.strip()


def workspace_packages(root):
    """Packages named by the root package.json's `workspaces` (a list, or {packages: [...]}); patterns that
    leave the checkout are ignored. [] for a project that has none."""
    ws = _load(os.path.join(root, "package.json")).get("workspaces") or []
    if isinstance(ws, dict):
        ws = ws.get("packages") or []
    found, seen = [], set()
    for pat in ws:
        if not isinstance(pat, str) or pat.startswith("/") or ".." in pat.split("/") or pat.startswith("!"):
            continue
        for d in sorted(glob.glob(os.path.join(root, pat))):
            pj = _load(os.path.join(d, "package.json"))
            rel = os.path.relpath(d, root)
            if pj and pj.get("name") and rel not in seen:
                seen.add(rel)
                found.append({"rel": rel, "name": pj["name"], "pj": pj})
    return found


def declared_entries(pj):
    """The files a consumer of the package is told to load: types/typings/main/module and every string leaf of
    `exports` (patterns with `*` and package.json itself left out). Relative to the package, `./` stripped."""
    out = []

    def add(v):
        if isinstance(v, str) and v.startswith("./") and "*" not in v:
            out.append(v[2:])
        elif isinstance(v, dict):
            for x in v.values():
                add(x)
        elif isinstance(v, list):
            for x in v:
                add(x)
    for k in ("types", "typings", "main", "module"):
        v = pj.get(k)
        if isinstance(v, str):
            out.append(v[2:] if v.startswith("./") else v)
    add(pj.get("exports"))
    return [e for e in dict.fromkeys(out) if e and e != "package.json" and not e.endswith("/package.json")]


def _outdir(entry):
    """The first directory of an entry path ('dist/types/index.d.ts' -> 'dist'); '' for a file at the top."""
    return entry.split("/", 1)[0] if "/" in entry else ""


def missing_outputs(tree, canon, pkgs):
    """One item per (package, output directory) whose declared entry is absent in the tree and present in the
    canonical checkout - the build output the tree has not got. An entry absent from both is not ours (the
    base is red the same way). A file at the package's top level cannot be borrowed as a directory: skipped."""
    items, seen = [], set()
    for p in pkgs:
        for e in declared_entries(p["pj"]):
            d = _outdir(e)
            if not d or (p["rel"], d) in seen:
                continue
            if os.path.exists(os.path.join(tree, p["rel"], e)):
                continue
            if os.path.exists(os.path.join(canon, p["rel"], e)):
                seen.add((p["rel"], d))
                items.append({"rel": p["rel"], "name": p["name"], "outdir": d, "pj": p["pj"]})
    return items


def source_matches(tree, canon, rel, outdir):
    """Is the canonical checkout's built output of `rel` a build of the very source the tree holds?
    Three facts, all from git: the canonical package source is committed-clean, the output is newer than the
    last commit that touched that source (`outdir`: the output directory in question), and the tree's package files (tracked and untracked, working copy
    included) equal canonical HEAD's. Any doubt -> False (then it is built, not borrowed)."""
    rc, head = _git(canon, "rev-parse", "HEAD")
    if rc != 0 or not head:
        return False
    rc, dirty = _git(canon, "status", "--porcelain", "--", rel)
    if rc != 0 or dirty:
        return False
    rc, stamp = _git(canon, "log", "-1", "--format=%ct", "--", rel)
    if rc != 0:
        return False
    newest = 0
    for base, _dirs, files in os.walk(os.path.join(canon, rel, outdir)):
        for f in files:
            try:
                newest = max(newest, os.path.getmtime(os.path.join(base, f)))
            except OSError:
                pass
    if stamp and newest and newest < int(stamp):
        return False
    rc, _ = _git(tree, "diff", "--quiet", head, "--", rel)
    if rc != 0:
        return False
    rc, extra = _git(tree, "ls-files", "--others", "--exclude-standard", "--", rel)
    return rc == 0 and not extra


def build_order(items):
    """Dependencies first: a package that depends (any dependency field) on another of the set comes after it."""
    names = {i["name"] for i in items}
    done, order = set(), []

    def deps(i):
        pj = i["pj"]
        return {n for f in ("dependencies", "devDependencies", "peerDependencies") for n in (pj.get(f) or {})} & names

    pending = list(items)
    while pending:
        ready = [i for i in pending if deps(i) - {i["name"]} <= done]
        if not ready:
            ready = pending[:1]            # a cycle: take them in order rather than never
        for i in ready:
            pending.remove(i)
            done.add(i["name"])
            order.append(i)
    return order


def _package_name(spec):
    parts = spec.split("/")
    return "/".join(parts[:2]) if spec.startswith("@") else parts[0]


def module_of(msg):
    """The bare module a 'cannot find module' message names; '' for anything else (relative paths included)."""
    m = re.search(r"\bTS(?:2307|2792)\b.*?Cannot find module '([^']+)'", msg or "")
    if not m and re.search(r"^TS(?:2307|2792):", msg or ""):
        m = re.search(r"module '([^']+)'", msg)
    spec = m.group(1) if m else ""
    return "" if not spec or spec.startswith((".", "/")) else spec


def _subpath_known(canon, pkg, sub):
    """Does the canonical checkout's own copy of the package offer `sub` (what follows the package name in the
    import)? Through its `exports` map when it has one, else as a file or directory of the package."""
    if not sub:
        return True
    exports = pkg["pj"].get("exports")
    if isinstance(exports, dict) and any(k.startswith(".") for k in exports):
        for k in exports:
            if k == "./" + sub or (k.endswith("*") and ("./" + sub).startswith(k[:-1])):
                return True
        return False
    base = os.path.join(canon, pkg["rel"], sub)
    return any(os.path.exists(base + ext) for ext in ("", ".ts", ".js", ".d.ts", "/index.ts", "/index.js", "/index.d.ts"))


def is_environment(msg, canon, pkgs, env_names):
    """An unresolved import is the environment's, not the room's, only when it names (the full spec, subpath
    included) a workspace package that is in `env_names` - the packages whose build output the tree lacks, whose
    source the room did not touch, and which could not be provided here - and the canonical checkout's own copy
    offers that spec. Everything else (a package that was provided, one the room changed, a third-party module, a
    relative path) is the room's to answer for."""
    spec = module_of(msg)
    if not spec:
        return False
    name = _package_name(spec)
    if name not in env_names:
        return False
    pkg = next((p for p in pkgs if p["name"] == name), None)
    return bool(pkg) and _subpath_known(canon, pkg, spec[len(name):].lstrip("/"))


# ------------------------------------------------------------------ the run's own bookkeeping
def ts_timeout(elapsed, cap=270, total=320, reserve=10):
    """The TypeScript container's time limit: the group's own cap, but never more than what is left of the whole
    run (sk-run kills it at 330 s, and a killed run prints nothing - which the gate must not read as green)."""
    return max(0, min(cap, int(total - elapsed - reserve)))


def build_timeout(elapsed, ts_floor=150, cap=100, total=320):
    """The build's limit, leaving the check `ts_floor` seconds; 0 means there is no time to build."""
    left = int(total - elapsed - ts_floor)
    return 0 if left < 30 else min(cap, left)


def aside_path(tree_root, rel, outdir):
    """Where an output directory the room already had is kept while a build takes its place: next to the checkout
    (never inside it, so git never sees it), on the same filesystem so the move is a rename."""
    return os.path.join(os.path.dirname(tree_root), ".sk-validate-aside", rel.replace("/", "__") + "__" + outdir)


BUILT_MARK = ".sk-validate-built"


def keep_aside(point, aside):
    """Move an output directory the room already has out of the way of a build (nothing is deleted). Returns the
    aside path, or None when there was nothing at `point`."""
    if not os.path.exists(point):
        return None
    os.makedirs(os.path.dirname(aside), exist_ok=True)
    os.rename(point, aside)
    return aside


def restore_aside(point, aside):
    """Put a kept-aside directory back. What stands at `point` meanwhile is removed only if it carries our marker
    (it is then our own build); a directory there that is not ours is never touched and the original stays aside.
    Returns "" or a sentence saying what was left as it is."""
    if not aside or not os.path.isdir(aside):
        return ""
    if os.path.lexists(point):
        if not os.path.isfile(os.path.join(point, BUILT_MARK)):
            return "%s was kept aside at %s and what is at %s is not our build - both left as they are" % (point, aside, point)
        shutil.rmtree(point, ignore_errors=True)
    os.makedirs(os.path.dirname(point), exist_ok=True)
    os.rename(aside, point)
    return ""


def undo_all(undo):
    """Take back what a preparation made, and only that: ("rmdir", path, None) an empty mountpoint it created;
    ("built", path, aside) a build it ran - the build goes, the directory the room had there comes back from aside."""
    for how, path, aside in undo:
        try:
            if how == "rmdir":
                os.rmdir(path)
            elif how == "built":
                shutil.rmtree(path, ignore_errors=True)
                if aside and os.path.isdir(aside):
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    os.rename(aside, path)
        except OSError:
            pass


class tree_lock:
    """An exclusive lock for one tree around prepare -> check -> undo, so two validations of the same tree never
    undo each other's mounts or builds. `wait=False` raises BlockingIOError instead of waiting."""

    def __init__(self, path, wait=True):
        self.path, self.wait, self.fd = path, wait, None

    def __enter__(self):
        import fcntl
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | (0 if self.wait else fcntl.LOCK_NB))
        except BaseException:
            os.close(self.fd)
            self.fd = None
            raise
        return self

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)             # closing releases the flock
            self.fd = None
        return False


# ------------------------------------------------------------------ a tree that lost a file it tracks
SOURCE_EXT = ("", ".ts", ".tsx", ".mts", ".cts", ".js", ".mjs", ".jsx", ".vue", ".json", ".d.ts", "/index.ts", "/index.tsx", "/index.js", "/index.vue", "/index.d.ts")


def relative_module_of(msg):
    """The relative path a 'cannot find module' message names ('../../src/x'); '' for anything else."""
    m = re.search(r"^TS(?:2307|2792):.*?module '(\.[^']*)'", msg or "")
    return m.group(1) if m else ""


def tree_lacks_import(msg, file, root, canon):
    """True when `msg` is a TS2307 for a relative import whose target is not on disk in the room's tree although the tree's own HEAD tracks it (and the
    canonical checkout holds it): the tree is incomplete (a skeleton or half-restored room tree, measured on room 0431df9c 2026-11-05 - `src/` absent, so
    `../../../../src/components/inputs` was "not found" in a spec the room had only reformatted), which is the environment's to answer for, not the
    room's. A target the room's own commit deleted is not tracked at HEAD and stays the room's error."""
    spec = relative_module_of(msg)
    if not spec or not file.startswith(root.rstrip("/") + "/"):
        return False
    rel = os.path.normpath(os.path.join(os.path.dirname(os.path.relpath(file, root)), spec))
    if rel.startswith(".."):
        return False
    cands = [rel + ext for ext in SOURCE_EXT]
    if any(os.path.exists(os.path.join(root, c)) for c in cands) or not any(os.path.exists(os.path.join(canon, c)) for c in cands):
        return False
    got = subprocess.run(GIT + ["-C", root, "ls-tree", "--name-only", "HEAD", "--"] + cands, capture_output=True, text=True)
    return got.returncode == 0 and bool(got.stdout.strip())
