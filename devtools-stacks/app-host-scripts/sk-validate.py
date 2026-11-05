#!/usr/bin/env python3
"""sk-validate.py - `sk-run validate <project> <path>...`: check code in the project's own runtime, read-only.

Why it exists (2026-09-24): the `implementer` sub-agent and every room run in the agent-canvas container on
the devtools host, which has node/npm/python3/git but no php and no composer - so a room could not even
syntax-check the PHP it had just edited in kontrl or vicus, and claimed "done" on files nothing had parsed.
The project's runtime lives here, on the app host, so the check is run here.

Called only by sk-run, which has already decided the project, the tree (canonical or a room's
`.worktrees/<id>/<leaf>`) and the containers; everything it passes arrives in SKV_* variables. This script
maps the caller's paths onto that tree and refuses any that resolve outside it, then runs one container per
language group, with every source mount read-only, no network, no capabilities beyond reading:

    .php                      php -l                    the project's image (kontrl-app, or the toolchain's)
    .js .mjs .cjs             node --check              the project's image, or node:22-slim
    .ts .tsx .mts .cts .vue   typescript API / vue-tsc  the project's own compiler and tsconfig, given files only
    .py                       compile()                 here, no execution, nothing written (no __pycache__)
    .sh .bash                 bash -n                   here
    .json (.jsonc, tsconfig)  json / json-with-comments here
    .yaml .yml                yaml.safe_load_all        here

Output, one line per path, in the order given:
    OK   <path>  [<checker>]
    FAIL <path>:<line>:<col>: <message>  [<checker>]      (one line per error, at most 12 per file)
    SKIP <path>: <why>
    REFUSED <path>: <why>
then TIMING lines (per container / checker) and a SUMMARY line. Exit 0 = every checked file is OK.
"""
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sk_wsprep  # noqa: E402  (workspace packages' build output; sits beside this script)
import rigpacks  # noqa: E402  (the toolchain packs; sits beside this script)
import sk_semgrep  # noqa: E402  (the rig's own security patterns in lint mode; sits beside this script)
import sk_riglint  # noqa: E402  (the rig's default linters for a project with none of its own; sits beside this script)

import rigconf  # noqa: E402 - /etc/rig.conf: the one reader of where the projects are (beside this file)
PROJECTS = rigconf.app_host_projects_root()
TS_HELPER = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sk-validate-ts.cjs")   # installed: /usr/local/lib
MAX_FILES = 300          # a directory expands to at most this many checkable files
MAX_ERR = 12
GROUP_TIMEOUT = {"php": 120, "node": 120, "ts": 270}
SKIP_DIRS = {"node_modules", "vendor", ".git", "dist", "build", ".debris", "storage", "coverage",
             "playwright-report", "test-results", "__pycache__", ".venv", "venv", ".worktrees"}

PHP = {".php"}
NODE = {".js", ".mjs", ".cjs"}
TS = {".ts", ".tsx", ".mts", ".cts", ".vue", ".jsx"}
PY = {".py"}
SH = {".sh", ".bash"}
JSON = {".json", ".jsonc"}
YAML = {".yaml", ".yml"}
CHECKABLE = PHP | NODE | TS | PY | SH | JSON | YAML
JSONC_NAMES = re.compile(r"^(tsconfig.*|jsconfig.*|\.eslintrc|devcontainer|settings|extensions|launch|tasks)\.json$|\.jsonc$")

# rig-bridge-2026-09-29: "run validate, and lint where the project configures it" - a linter is never
# invented here (no default eslint/phpstan/phpcs/ruff config is written or assumed): only a project that
# already ships one of these files gets linted, on the SAME changed files `validate` already checked.
# SKV_MODE keeps this one script and its mount/container plumbing rather than forking a second copy that
# would drift from it - `validate` (the default, unchanged byte-for-byte below) is the syntax/type gate
# that can block a merge; `lint` runs the project's own linter read-only and never fails (findings are
# warnings, shown beside the gate, not blocking); `fix` runs the same linter's own fixer, and is refused
# outright unless SKV_TREE names a room's own tree - a fixer never writes into the canonical checkout.
MODE = os.environ.get("SKV_MODE", "validate")
if MODE not in ("validate", "lint", "fix"):
    raise SystemExit("DENIED: bad SKV_MODE %r (validate, lint or fix)" % MODE)
GROUP_TIMEOUT["lint"] = 180

LINT_CONFIG_NAMES = {
    "eslint": (".eslintrc", ".eslintrc.js", ".eslintrc.cjs", ".eslintrc.json", ".eslintrc.yml",
               ".eslintrc.yaml", "eslint.config.js", "eslint.config.mjs", "eslint.config.cjs",
               "eslint.config.ts"),
    "phpstan": ("phpstan.neon", "phpstan.neon.dist", "phpstan.dist.neon"),
    "phpcs": ("phpcs.xml", "phpcs.xml.dist", ".phpcs.xml", ".phpcs.xml.dist"),
    "prettier": (".prettierrc", ".prettierrc.json", ".prettierrc.js", ".prettierrc.cjs",
                 ".prettierrc.yaml", ".prettierrc.yml", "prettier.config.js", "prettier.config.cjs"),
}


def find_up(start_dir, names, stop_at):
    """The nearest of `names` from `start_dir` up to (and including) `stop_at` - the same "nearest
    ancestor config" a linter would find itself, but never above the project root: a config that
    happens to sit above `stop_at` belongs to something this checkout is not."""
    d = os.path.realpath(start_dir)
    stop_at = os.path.realpath(stop_at)
    seen_stop = False
    while True:
        for name in names:
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p
        if seen_stop or d == os.path.dirname(d):
            return None
        if d == stop_at:
            seen_stop = True
        d = os.path.dirname(d)


def ruff_configured(start_dir, stop_at):
    p = find_up(start_dir, ("ruff.toml", ".ruff.toml"), stop_at)
    if p:
        return p
    pp = find_up(start_dir, ("pyproject.toml",), stop_at)
    if pp:
        try:
            with open(pp, encoding="utf-8") as fh:
                if "[tool.ruff]" in fh.read():
                    return pp
        except OSError:
            pass
    return None


env = os.environ
project = env["SKV_PROJECT"]
root = os.path.realpath(env["SKV_ROOT"])
canon = os.path.realpath(env["SKV_CANON"])
workdir = env["SKV_WORKDIR"].rstrip("/") or "/"
kind = env["SKV_KIND"]              # application | component
tree = env.get("SKV_TREE", "")
if MODE == "fix" and not tree:
    raise SystemExit("DENIED: fix only runs in a room's own tree (SKV_TREE/--in=<tree id>), never the "
                     "canonical directory")
t_start = time.time()
lines_out = []
results = {}                        # rel -> list of output lines
order = []
timing = []


def emit(line):
    lines_out.append(line)


def rel_of(host_path):
    return os.path.relpath(host_path, root)


# ------------------------------------------------------------------ 1. the caller's paths, mapped onto the tree
def map_path(p):
    """Return (host_path, None) or (None, reason)."""
    if not p or len(p) > 400:
        return None, "empty or too long"
    if not re.fullmatch(r"[A-Za-z0-9._/@+~-]+", p):
        return None, "only letters, digits and . _ / @ + ~ - are accepted in a path"
    cand = None
    if p.startswith("/"):
        # The canvas sees the same share at three roots; the app host knows it by one.
        for alias in ("/workspace/", "/projects/", PROJECTS + "/"):
            if p.startswith(alias):
                inner = p[len(alias):]
                break
        else:
            return None, "outside the projects root (%s)" % PROJECTS
        full = os.path.join(PROJECTS, inner)
        rel_root = os.path.relpath(root, PROJECTS)
        rel_canon = os.path.relpath(canon, PROJECTS)
        if inner == rel_root or inner.startswith(rel_root + "/"):
            cand = full
        elif not tree and (inner == rel_canon or inner.startswith(rel_canon + "/")):
            cand = full
        elif tree and (inner == rel_canon or inner.startswith(rel_canon + "/")):
            # A canonical path while validating a room's tree: the room means its own copy of that file.
            cand = os.path.join(root, os.path.relpath(full, canon))
        else:
            return None, "not inside %s (%s)" % (project, rel_root)
    else:
        cand = os.path.join(root, p)
    real = os.path.realpath(cand)
    if real != root and not real.startswith(root + "/"):
        return None, "resolves outside %s (%s)" % (project, rel_of(real) if real.startswith(PROJECTS) else real)
    if not os.path.exists(real):
        return None, "no such file in %s" % (("the tree " + tree) if tree else project)
    return real, None


def expand(real):
    if os.path.isfile(real):
        return [real], None
    if not os.path.isdir(real):
        return [], "not a regular file or directory"
    found = []
    for base, dirs, files in os.walk(real):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".bak"))
        for f in sorted(files):
            if os.path.splitext(f)[1].lower() in CHECKABLE and ".bak-" not in f:
                found.append(os.path.join(base, f))
                if len(found) > MAX_FILES:
                    return [], "expands to more than %d checkable files - name a narrower directory" % MAX_FILES
    return found, None


files = []                          # host paths, unique, in order
refused = 0
for p in sys.argv[1:]:
    real, why = map_path(p)
    if why:
        emit("REFUSED %s: %s" % (p, why))
        refused += 1
        continue
    got, why = expand(real)
    if why:
        emit("REFUSED %s: %s" % (p, why))
        refused += 1
        continue
    if not got:
        emit("SKIP %s: a directory with no checkable files" % p)
    for f in got:
        if f not in files:
            files.append(f)

by_group = {"php": [], "node": [], "ts": [], "host": [], "skip": []}
for f in files:
    ext = os.path.splitext(f)[1].lower()
    if ext in PHP:
        by_group["php"].append(f)
    elif ext in NODE:
        by_group["node"].append(f)
    elif ext in TS:
        by_group["ts"].append(f)
    elif ext in PY | SH | JSON | YAML:
        by_group["host"].append(f)
    else:
        by_group["skip"].append(f)


def env_lines(rel, errors, checker):
    out = []
    for line, col, msg in list(errors)[:MAX_ERR]:
        where = rel + (":%d" % line if line else "") + (":%d" % col if col and line else "")
        out.append("ENV  %s: %s  [%s]" % (where, msg.strip()[:300], checker))
    return out


def record(f, status, errors=(), checker="", note="", more=0):
    rel = rel_of(f)
    out = []
    if status == "ok":
        out.append("OK   %s  [%s]" % (rel, checker))
    elif status == "skip":
        out.append("SKIP %s: %s" % (rel, note))
    elif status == "env":
        # Not the code's fault: a module the canonical checkout resolves and this tree cannot (see
        # sk_wsprep.is_environment). Shown, never blocking, and the gate words it as the environment.
        out.extend(env_lines(rel, errors, checker))
    elif status == "warn":
        # lint/fix findings are never blocking (rig-bridge-2026-09-29): a distinct status so the
        # summary's exit code (validate's own `fail`/`refused`) is untouched by a linter's opinion.
        errs = list(errors)[:MAX_ERR] or [(0, 0, note or "finding")]
        for line, col, msg in errs:
            where = rel + (":%d" % line if line else "") + (":%d" % col if col and line else "")
            out.append("WARN %s: %s  [%s]" % (where, msg.strip()[:300], checker))
        if more:
            out.append("WARN %s: ... and %d more" % (rel, more))
    else:
        errs = list(errors)[:MAX_ERR] or [(0, 0, note or "failed")]
        for line, col, msg in errs:
            where = rel + (":%d" % line if line else "") + (":%d" % col if col and line else "")
            out.append("FAIL %s: %s  [%s]" % (where, msg.strip()[:300], checker))
        if more:
            out.append("FAIL %s: ... and %d more" % (rel, more))
    results[f] = (status, out)


for f in by_group["skip"]:
    record(f, "skip", note="no checker for %s" % (os.path.splitext(f)[1] or "a file without an extension"))


# ------------------------------------------------------------------ 2. the containers: mounts, read-only
def compose_runtime():
    """An application: the image and binds of its compose `app` service - the runtime `tests` uses."""
    files_arg = env.get("SKV_COMPOSE", "").split()
    r = subprocess.run(["docker", "compose"] + files_arg + ["config", "--format", "json"],
                       capture_output=True, text=True, timeout=60, env=dict(env))
    if r.returncode != 0:
        raise SystemExit("DENIED: docker compose config failed: %s" % (r.stderr.strip()[:300]))
    cfg = json.loads(r.stdout)
    app = cfg["services"]["app"]
    image = app.get("image") or "%s-app" % cfg.get("name", project)
    mounts, where = [], None
    for v in app.get("volumes", []):
        if v.get("type") == "bind" and v.get("source", "").startswith("/"):
            mounts.append((v["source"], v["target"]))
            if os.path.realpath(v["source"]) == root:
                where = v["target"]
    if where is None:
        raise SystemExit("DENIED: the app service of %s does not mount %s - nothing to check it in" % (project, root))
    return image, mounts, where


def parse_v(s):
    """`-v a:b[:ro] -v ...` from sk-run's tool_mounts -> [(src, dst)]."""
    toks = s.split()
    out = []
    for i, t in enumerate(toks):
        if t == "-v" and i + 1 < len(toks):
            parts = toks[i + 1].split(":")
            out.append((parts[0], parts[1]))
    return out


def ro_mounts(mounts, notes):
    """Every mount read-only. A nested mount needs its mountpoint to exist in the (now read-only) parent bind:
    Docker cannot create it there (measured: `mkdirat .../app/vendor: read-only file system`)."""
    mounts = sorted(set(mounts), key=lambda m: m[1].count("/"))
    args = []
    for src, dst in mounts:
        parent = None
        for psrc, pdst in mounts:
            if pdst != dst and (dst.startswith(pdst.rstrip("/") + "/")) and psrc.startswith("/"):
                if parent is None or len(pdst) > len(parent[1]):
                    parent = (psrc, pdst)
        if parent:
            point = os.path.join(parent[0], os.path.relpath(dst, parent[1]))
            if not os.path.isdir(point):
                leaf = os.path.basename(dst)
                ignored = subprocess.run(["git", "-c", "safe.directory=*", "-C", parent[0], "check-ignore", "-q", leaf],
                                         capture_output=True).returncode == 0
                if not by_group["ts"]:
                    continue        # php -l and node --check read one file each; no dependencies needed
                if leaf == "node_modules" and ignored and parent[0].startswith(PROJECTS + "/.worktrees/"):
                    # Only in a room's tree, only an ignored empty directory - the mountpoint the shared
                    # dependencies go on; tool_run's own read-write mount creates exactly this one.
                    os.mkdir(point)
                    notes.append("created the empty mountpoint %s (gitignored) for the shared node_modules" % rel_of(point))
                else:
                    notes.append("left out %s: its mountpoint does not exist in the read-only tree" % dst)
                    continue
        args += ["-v", "%s:%s:ro" % (src, dst)]
    return args


def scoped_mounts(mounts, notes, mode):
    """`ro_mounts()`'s own mountpoint handling, for `lint`/`fix`: a linter (unlike `php -l`/`node
    --check`) reads the package's dependencies too, so a missing `node_modules` mountpoint is always
    worth creating here, not only when TS files are present. The bind whose target is `root` itself is
    read-write in `fix` mode - never in `lint` - and only that one: a fixer must never write into a
    borrowed canonical `vendor`/`node_modules`."""
    mounts = sorted(set(mounts), key=lambda m: m[1].count("/"))
    args = []
    for src, dst in mounts:
        parent = None
        for psrc, pdst in mounts:
            if pdst != dst and (dst.startswith(pdst.rstrip("/") + "/")) and psrc.startswith("/"):
                if parent is None or len(pdst) > len(parent[1]):
                    parent = (psrc, pdst)
        if parent:
            point = os.path.join(parent[0], os.path.relpath(dst, parent[1]))
            if not os.path.isdir(point):
                leaf = os.path.basename(dst)
                ignored = subprocess.run(["git", "-c", "safe.directory=*", "-C", parent[0], "check-ignore", "-q", leaf],
                                         capture_output=True).returncode == 0
                if leaf == "node_modules" and ignored and parent[0].startswith(PROJECTS + "/.worktrees/"):
                    os.mkdir(point)
                    notes.append("created the empty mountpoint %s (gitignored) for the shared node_modules" % rel_of(point))
                else:
                    notes.append("left out %s: its mountpoint does not exist in the read-only tree" % dst)
                    continue
        rw = mode == "fix" and os.path.realpath(src) == root
        args += ["-v", "%s:%s:%s" % (src, dst, "rw" if rw else "ro")]
    return args


notes = []
if kind == "application":
    app_image, raw, workdir = compose_runtime()
    php_image = node_image = app_image
    if tree:
        # docker-compose.worktree.yml's own idea, for a stack that has no such overlay: a tree borrows the
        # canonical dependencies, read-only, when it has none of its own.
        targets = {dst for _, dst in raw}
        for dep in ("vendor", "node_modules"):
            c, t = os.path.join(canon, dep), os.path.join(root, dep)
            if workdir + "/" + dep not in targets and os.path.isdir(c) and not (os.path.isdir(t) and os.listdir(t)):
                raw.append((c, workdir + "/" + dep))
else:
    raw = parse_v(env.get("SKV_MOUNTS", ""))
    tool = env.get("SKV_TOOL_IMAGE", "")
    # The node and php images are the default packs' (rigpacks.py), which sk-run hands over; a toolchain image of the
    # project's own (`rig-node22:<hash>`, `php:8.2-cli`) is itself the one for its family.
    php_image = tool if re.match(r"^(rig-)?php", tool) else env.get("SKV_PHP_IMAGE") or rigpacks.ref("php")
    node_image = tool if re.match(r"^(rig-)?node", tool) else env.get("SKV_NODE_IMAGE") or rigpacks.ref("node")
mount_args = None


def container(image, argv, extra_env, timeout, label, user="0:0", extra_mounts=()):
    """`extra_mounts`: (host dir, container dir) pairs added read-only - the rig's own tools (sk_riglint), never a project's file."""
    global mount_args
    if mount_args is None:
        mount_args = ro_mounts(raw, notes) if MODE == "validate" else scoped_mounts(raw, notes, MODE)
    name = "skv-%d-%s" % (os.getpid(), label)
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "none", "--read-only",
           "--tmpfs", "/tmp:rw,size=64m", "--memory", "1536m", "--cpus", "1.5", "--pids-limit", "256",
           "--cap-drop", "ALL", "--cap-add", "DAC_READ_SEARCH", "--security-opt", "no-new-privileges",
           "-u", user, "-e", "HOME=/tmp", "-e", "NODE_OPTIONS=--max-old-space-size=1280",
           "-w", workdir, "--entrypoint", argv[0]]
    for k, v in extra_env.items():
        cmd += ["-e", "%s=%s" % (k, v)]
    for src, dst in extra_mounts:
        cmd += ["-v", "%s:%s:ro" % (src, dst)]
    cmd += mount_args + [image] + argv[1:]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")
        out, rc = r.stdout + r.stderr, r.returncode
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        out, rc = "", None
    return out, rc, time.time() - t0


def ctr(host_path):
    return workdir + "/" + rel_of(host_path) if host_path != root else workdir


BUILT_MARK = sk_wsprep.BUILT_MARK
GROUP_TIMEOUT["build"] = 100
LOCK_DIR = "/run/sk-validate" if os.access("/run", os.W_OK) else "/tmp/sk-validate"


def _tree_ignores(path_rel):
    """Does the tree's git ignore this path (probed with a file under it, so a directory-only pattern counts)?"""
    return subprocess.run(["git", "-c", "safe.directory=*", "-C", root, "check-ignore", "-q", path_rel + "/.sk-probe"],
                          capture_output=True).returncode == 0



def prepare_workspaces(pkgs, undo, env_names):
    """Give a room's tree the build output of its workspace packages that the type check resolves through (see
    sk_wsprep). Cheapest correct first: where the room did not touch a package's source, canonical's own built
    output is mounted over the tree's (read-only, an empty gitignored mountpoint, nothing copied); where it did,
    the package's own `build` script runs once in the tree (network off, the check's own image and mounts, tree
    writable for that one container, as the tree's owner) and the result is removed again after the check - a
    left-behind build would go stale the moment the room edits the package. An output directory the room already
    has is moved aside (outside the checkout) first and put back after: nothing that was not created here is
    deleted. Must run under sk_wsprep.tree_lock. Fills `undo` (as it goes, so a failure still cleans up) and
    `env_names`: the packages that could not be provided although the room did not change them - the only ones
    whose unresolved imports are the environment's, not the room's."""
    if not tree or not pkgs or root == canon:
        return
    for p in pkgs:                      # what a killed run left behind: its build (marked) and the room's own dir aside
        for outdir in {e.split("/", 1)[0] for e in sk_wsprep.declared_entries(p["pj"]) if "/" in e}:
            point = os.path.join(root, p["rel"], outdir)
            aside = sk_wsprep.aside_path(root, p["rel"], outdir)
            if os.path.isfile(os.path.join(point, BUILT_MARK)):
                shutil.rmtree(point, ignore_errors=True)
            said = sk_wsprep.restore_aside(point, aside)
            if said:
                notes.append(said)
    to_build = []
    for it in sk_wsprep.missing_outputs(root, canon, pkgs):
        rel_out = it["rel"] + "/" + it["outdir"]
        point = os.path.join(root, it["rel"], it["outdir"])
        same = sk_wsprep.source_matches(root, canon, it["rel"], it["outdir"])
        if not _tree_ignores(rel_out):
            notes.append("%s is missing in the tree but not git-ignored there - left alone" % rel_out)
            if same:
                env_names.add(it["name"])
            continue
        if same:
            try:
                existed = os.path.isdir(point)
                os.makedirs(point, exist_ok=True)
            except OSError as e:
                notes.append("%s: cannot make the mountpoint (%s)" % (rel_out, e))
                env_names.add(it["name"])
                continue
            if not existed:
                undo.append(("rmdir", point, None))
            raw.append((os.path.join(canon, rel_out), workdir + "/" + rel_out))
            notes.append("workspace %s: canonical's built %s mounted (the room did not change its source)" % (it["name"], it["outdir"]))
        elif (it["pj"].get("scripts") or {}).get("build"):
            to_build.append(it)
        else:
            notes.append("workspace %s: %s is missing and the package has no build script" % (it["name"], it["outdir"]))
    if not to_build:
        return
    by_pkg = {}
    for it in to_build:
        by_pkg.setdefault(it["rel"], []).append(it)
    ordered = sk_wsprep.build_order([v[0] for v in by_pkg.values()])
    budget = sk_wsprep.build_timeout(time.time() - t_start)
    if not budget:
        notes.append("workspace build of %s skipped: not enough of the run's time budget is left" % ", ".join(i["name"] for i in ordered))
        return
    for it in to_build:                 # keep the room's own partial output, then let the build have the place
        point = os.path.join(root, it["rel"], it["outdir"])
        aside = sk_wsprep.keep_aside(point, sk_wsprep.aside_path(root, it["rel"], it["outdir"]))
        undo.append(("built", point, aside))
    script = " ; ".join('echo "::build %s" ; cd "%s/%s" && npm run build 2>&1 | tail -n 15 ; echo "::rc ${PIPESTATUS[0]}"'
                        % (it["name"], workdir, it["rel"]) for it in ordered)
    global mount_args
    saved = mount_args
    base_args = ro_mounts(raw, notes)
    mount_args = [a[:-3] + ":rw" if a.endswith(":ro") and a.split(":")[1] == workdir else a for a in base_args]
    st = os.stat(root)
    user = "%d:%d" % (st.st_uid, st.st_gid) if st.st_uid else "0:0"     # the tree's owner, so nothing else is left root-owned
    try:
        out, rc, secs = container(node_image, ["bash", "-c", script], {}, budget, "build", user=user)
    finally:
        mount_args = saved
    for it in to_build:
        point = os.path.join(root, it["rel"], it["outdir"])
        if os.path.isdir(point):
            try:
                os.close(os.open(os.path.join(point, BUILT_MARK), os.O_CREAT | os.O_WRONLY, 0o644))   # an empty marker, no data
            except OSError:
                pass
    failed = [ln for ln in out.splitlines() if ln.startswith("::rc") and ln.split()[-1] not in ("0", "")]
    notes.append("workspace build of %s %s in %.0fs" % (", ".join(sorted(i["name"] for i in ordered)),
                                                       "failed - imports of it stay the room's to answer for" if failed or rc is None else "ran", secs))
    timing.append("TIMING workspace build: %d package(s) %.2fs" % (len(ordered), secs))



# ------------------------------------------------------------------ 3. php -l
if MODE == "validate" and by_group["php"]:
    fs = by_group["php"]
    script = 'for f; do printf "::skv-file=%s\\n" "$f"; php -d display_errors=stderr -d log_errors=0 -d error_reporting=-1 -l "$f" 2>&1; printf "::skv-rc=%s\\n" "$?"; done'
    out, rc, secs = container(php_image, ["sh", "-c", script, "sh"] + [ctr(f) for f in fs], {}, GROUP_TIMEOUT["php"], "php")
    ver = ""
    by_ctr = {ctr(f): f for f in fs}
    cur, buf, seen = None, [], set()
    for ln in out.splitlines() + ["::skv-file=__end__"]:
        if ln.startswith("::skv-file="):
            cur, buf = ln[len("::skv-file="):], []
            continue
        if ln.startswith("::skv-rc=") and cur in by_ctr:
            code = ln[len("::skv-rc="):]
            f = by_ctr[cur]
            seen.add(f)
            errs = []
            for b in buf:
                m = re.search(r"(?:PHP )?((?:Parse|Fatal) error|Warning|Deprecated):\s+(.*?) in (\S+) on line (\d+)", b)
                if m:
                    errs.append((int(m.group(4)), 0, "%s: %s" % (m.group(1), m.group(2))))
            if code == "0":
                record(f, "ok", checker="php -l")
            else:
                record(f, "fail", errs, checker="php -l", note=" ".join(b for b in buf if b.strip())[:300] or "php -l exit %s" % code)
            continue
        if cur:
            buf.append(ln)
    for f in fs:
        if f not in seen:
            record(f, "fail", checker="php -l", note="no answer from php (container exit %s) %s" % (rc, out.strip()[-200:]))
    timing.append("TIMING php -l: %d file(s) %.2fs image=%s" % (len(fs), secs, php_image))

# ------------------------------------------------------------------ 4. node --check
if MODE == "validate" and by_group["node"]:
    fs = by_group["node"]
    script = 'for f; do printf "::skv-file=%s\\n" "$f"; node --check "$f" 2>&1; printf "::skv-rc=%s\\n" "$?"; done'
    out, rc, secs = container(node_image, ["sh", "-c", script, "sh"] + [ctr(f) for f in fs], {}, GROUP_TIMEOUT["node"], "node")
    by_ctr = {ctr(f): f for f in fs}
    cur, buf, seen = None, [], set()
    for ln in out.splitlines():
        if ln.startswith("::skv-file="):
            cur, buf = ln[len("::skv-file="):], []
            continue
        if ln.startswith("::skv-rc=") and cur in by_ctr:
            f = by_ctr[cur]
            seen.add(f)
            if ln.endswith("=0"):
                record(f, "ok", checker="node --check")
            else:
                line = 0
                msg = ""
                for b in buf:
                    m = re.match(r"^(/.+?):(\d+)$", b.strip())
                    if m and not line:
                        line = int(m.group(2))
                    m2 = re.match(r"^(\w*Error\b.*)$", b.strip())
                    if m2 and not msg:
                        msg = m2.group(1)
                record(f, "fail", [(line, 0, msg or " ".join(buf)[-300:])], checker="node --check")
            continue
        if cur:
            buf.append(ln)
    for f in fs:
        if f not in seen:
            record(f, "fail", checker="node --check", note="no answer from node (container exit %s) %s" % (rc, out.strip()[-200:]))
    timing.append("TIMING node --check: %d file(s) %.2fs image=%s" % (len(fs), secs, node_image))

# ------------------------------------------------------------------ 5. TypeScript / Vue
if MODE == "validate" and by_group["ts"]:
    groups = {}
    for f in by_group["ts"]:
        d = os.path.dirname(f)
        cfg = None
        while True:
            c = os.path.join(d, "tsconfig.json")
            if os.path.isfile(c):
                cfg = c
                break
            if d == root or not d.startswith(root):
                break
            d = os.path.dirname(d)
        vue = f.endswith(".vue")
        key = (cfg, vue)
        groups.setdefault(key, []).append(f)
    spec = {"root": workdir, "groups": [{"tsconfig": ctr(c) if c else None, "files": [ctr(f) for f in fs], "vue": v}
                                        for (c, v), fs in groups.items()]}
    helper_mount = ["-v", "%s:/opt/skv/sk-validate-ts.cjs:ro" % TS_HELPER]
    ws_pkgs = sk_wsprep.workspace_packages(root)
    ws_undo, env_names = [], set()
    # one validation of a tree prepares, checks and undoes at a time: a second one (a room asking for its own check
    # while the gate runs) would otherwise purge or unmount what the first is using
    lock = (sk_wsprep.tree_lock(os.path.join(LOCK_DIR, re.sub(r"[^A-Za-z0-9._-]", "_", tree) + ".lock"))
            if tree and ws_pkgs and root != canon else contextlib.nullcontext())
    ts_budget = GROUP_TIMEOUT["ts"]
    with lock:
        try:
            prepare_workspaces(ws_pkgs, ws_undo, env_names)
            # always rebuilt here: an earlier php/node container may have fixed mount_args before the borrowed
            # outputs were added to `raw`
            mount_args = ro_mounts(raw, notes) + helper_mount
            ts_budget = sk_wsprep.ts_timeout(time.time() - t_start, GROUP_TIMEOUT["ts"])
            if ts_budget >= 20:
                out, rc, secs = container(node_image, ["node", "/opt/skv/sk-validate-ts.cjs"], {"SKV_SPEC": json.dumps(spec)},
                                          ts_budget, "ts")
            else:
                out, rc, secs = "", None, 0.0     # no time left under sk-run's own limit: not checked, never "ok"
        finally:
            mount_args = None
            sk_wsprep.undo_all(ws_undo)
    env_hits = 0
    by_ctr = {ctr(f): f for f in by_group["ts"]}
    seen = set()
    for ln in out.splitlines():
        try:
            o = json.loads(ln)
        except ValueError:
            continue
        if "file" in o and o["file"] in by_ctr:
            f = by_ctr[o["file"]]
            seen.add(f)
            checker = "vue-tsc" if f.endswith(".vue") else "tsc"
            errs = [(e.get("line", 0), e.get("col", 0), e.get("msg", "")) for e in o.get("errors", [])]
            if o.get("status") == "unchecked":      # the checker could not read the tsconfig: not looked at, never a FAIL and never an OK
                results[f] = ("skip", ["REFUSED %s: %s" % (rel_of(f), (o.get("note") or "not checked")[:300])])
                refused += 1
                continue
            envs =[e for e in errs if sk_wsprep.is_environment(e[2], canon, ws_pkgs, env_names) or sk_wsprep.tree_lacks_import(e[2], f, root, canon)]
            if envs:
                real = [e for e in errs if e not in envs]
                env_hits += len(envs)
                if real:
                    record(f, "fail", real, checker=checker, more=o.get("more", 0))
                    results[f] = ("fail", results[f][1] + env_lines(rel_of(f), envs, checker))
                else:
                    record(f, "env", envs, checker=checker)
            else:
                record(f, o.get("status", "fail"), errs, checker=checker, note=o.get("note", ""), more=o.get("more", 0))
        elif "group" in o:
            g = os.path.relpath(o["group"], workdir) if o["group"].startswith("/") else o["group"]
            extra = ""
            if o.get("other_files_errors"):
                extra += " (%d error(s) in other files of the program, not reported)" % o["other_files_errors"]
            if o.get("program_files"):
                extra += " program=%d files" % o["program_files"]
            timing.append("TIMING %s with %s: %.2fs%s" % (o.get("tool", "?"), g, o.get("secs", 0), extra))
            for gl in o.get("globals", []):
                notes.append("%s: %s" % (g, gl))
    if env_hits:
        notes.append("environment: %d unresolved import(s) name a workspace package whose build output this tree lacks "
                     "and could not be given, or a file the tree tracks but does not hold (the room did not change it) - not counted as the room's errors" % env_hits)
    for f in by_group["ts"]:
        if f not in seen:
            tail = out.strip()[-300:] if rc is not None else "timed out after %ds" % ts_budget
            record(f, "fail", checker="tsc", note="no answer from the TypeScript checker (exit %s): %s" % (rc, tail))
    timing.append("TIMING typescript container: %d file(s) %.2fs image=%s" % (len(by_group["ts"]), secs, node_image))


# ------------------------------------------------------------------ 6. here: python, shell, json, yaml
def strip_jsonc(text):
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            out.append(c)
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            seg = text[i:(n if j < 0 else j + 2)]
            out.append("\n" * seg.count("\n"))      # keep line numbers true
            i = n if j < 0 else j + 2
            continue
        else:
            out.append(c)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


if MODE == "validate" and by_group["host"]:
    t0 = time.time()
    try:
        import yaml
    except ImportError:
        yaml = None
    for f in by_group["host"]:
        ext = os.path.splitext(f)[1].lower()
        try:
            if ext in PY:
                with open(f, "rb") as fh:
                    compile(fh.read(), rel_of(f), "exec", dont_inherit=True)
                record(f, "ok", checker="python %d.%d compile" % sys.version_info[:2])
            elif ext in SH:
                r = subprocess.run(["bash", "-n", f], capture_output=True, text=True, timeout=15)
                if r.returncode == 0:
                    record(f, "ok", checker="bash -n")
                else:
                    errs = []
                    for ln in r.stderr.splitlines():
                        m = re.match(r"^.*?: line (\d+): (.*)$", ln)
                        if m:
                            errs.append((int(m.group(1)), 0, m.group(2)))
                    record(f, "fail", errs, checker="bash -n", note=r.stderr.strip()[:300])
            elif ext in JSON:
                with open(f, encoding="utf-8") as fh:
                    text = fh.read()
                jsonc = bool(JSONC_NAMES.search(os.path.basename(f))) or "/.vscode/" in f
                json.loads(strip_jsonc(text) if jsonc else text)
                record(f, "ok", checker="json (with comments)" if jsonc else "json")
            elif ext in YAML:
                if yaml is None:
                    record(f, "skip", note="PyYAML is not installed on the app host")
                    continue
                with open(f, encoding="utf-8") as fh:
                    list(yaml.safe_load_all(fh))
                record(f, "ok", checker="yaml safe_load")
        except SyntaxError as e:
            record(f, "fail", [(e.lineno or 0, e.offset or 0, "%s: %s" % (type(e).__name__, e.msg))], checker="python compile")
        except json.JSONDecodeError as e:
            record(f, "fail", [(e.lineno, e.colno, e.msg)], checker="json")
        except UnicodeDecodeError as e:
            record(f, "fail", [(0, 0, "not UTF-8: %s" % e)], checker=ext.lstrip("."))
        except Exception as e:                       # noqa: BLE001 - yaml's errors, and anything else, are answers
            mark = getattr(e, "problem_mark", None)
            if mark is not None:
                msg = "%s %s" % (getattr(e, "problem", "") or "", getattr(e, "context", "") or "")
                record(f, "fail", [(mark.line + 1, mark.column + 1, msg.strip() or str(e))], checker="yaml")
            else:
                record(f, "fail", [(0, 0, "%s: %s" % (type(e).__name__, str(e)[:250]))], checker=ext.lstrip("."))
    timing.append("TIMING python/bash/json/yaml on the app host: %d file(s) %.2fs" % (len(by_group["host"]), time.time() - t0))

# ------------------------------------------------------------------ 6b. lint / fix: the project's OWN
# linter, only where the project already configures one - nothing here writes a config that was not
# already there (rig-bridge-2026-09-29: "lint where the project configures it, warnings only").
lint_notes = []
if MODE in ("lint", "fix"):
    # ESLint's own scope: .js/.jsx/.mjs/.cjs plus .ts/.tsx/.vue when the project's config accepts them -
    # not this script's business to guess narrower; the project's own config decides what it lints.
    eslint_files = [f for f in files if os.path.splitext(f)[1].lower() in (NODE | TS)]
    php_files = [f for f in files if os.path.splitext(f)[1].lower() in PHP]
    py_files = [f for f in files if os.path.splitext(f)[1].lower() in PY]

    def parse_marker_rc(out):
        if "::skv-rc=" not in out:
            return out, None
        head, tail = out.rsplit("::skv-rc=", 1)
        digits = tail.strip().split()[0] if tail.strip() else ""
        return head, (int(digits) if digits.isdigit() else None)

    # ---- eslint (.js/.jsx/.mjs/.cjs/.ts/.tsx/.mts/.cts/.vue) --------------------------------------
    if eslint_files:
        cfg = None
        for d in sorted({os.path.dirname(f) for f in eslint_files}):
            cfg = find_up(d, LINT_CONFIG_NAMES["eslint"], root)
            if cfg:
                break
        exe = os.path.join(root, "node_modules", ".bin", "eslint")
        # no ESLint config of the project's own: the rig's (sk_riglint), lint mode only, findings tagged for the gate
        rig_eslint = sk_riglint.eslint_default(cfg, MODE)
        checker = sk_riglint.ESLINT_TAG if rig_eslint else "eslint"
        if not cfg and not rig_eslint:
            lint_notes.append("eslint: не налаштовано (немає eslint.config.*/.eslintrc* у проєкті)")
            for f in eslint_files:
                record(f, "skip", note="eslint: не налаштовано")
        elif cfg and not os.path.isfile(exe):
            lint_notes.append("eslint: конфіг є (%s), але node_modules/.bin/eslint немає - не встановлено"
                               % rel_of(cfg))
            for f in eslint_files:
                record(f, "skip", note="eslint: конфіг є, не встановлено")
        else:
            fix_flag = ["--fix"] if MODE == "fix" else []
            script = ('%s --no-color -f json %s "$@" 2>/tmp/skv-eslint.err; '
                      'printf "::skv-rc=%%s" "$?"' % (rig_eslint or "./node_modules/.bin/eslint", " ".join(fix_flag)))
            argv = ["sh", "-c", script, "sh"] + [ctr(f) for f in eslint_files]
            out, rc, secs = container(node_image, argv, {}, GROUP_TIMEOUT["lint"],
                                      "eslint-fix" if MODE == "fix" else ("eslint-rig" if rig_eslint else "eslint"),
                                      extra_mounts=[(sk_riglint.LIB, sk_riglint.MOUNT)] if rig_eslint else ())
            body, marker_rc = parse_marker_rc(out)
            by_ctr = {ctr(f): f for f in eslint_files}
            seen = set()
            try:
                reports = json.loads(body) if body.strip() else []
            except ValueError:
                reports = None
            if reports is None:
                for f in eslint_files:
                    record(f, "warn", checker=checker,
                          note="eslint не віддав JSON (код %s): %s" % (marker_rc, body.strip()[-300:]))
            else:
                prefix = (checker + ": ") if rig_eslint else ""
                for rep in reports:
                    fp = rep.get("filePath", "")
                    f = by_ctr.get(fp)
                    if not f:
                        continue
                    seen.add(f)
                    msgs = [m for m in rep.get("messages") or []
                            if not (rig_eslint and str(m.get("message", "")).startswith(sk_riglint.UNKNOWN_RULE))]
                    if not msgs:
                        record(f, "ok", checker=checker)
                        continue
                    errs = [(m.get("line", 0), m.get("column", 0),
                            "%s%s%s" % (prefix, m.get("message", ""), (" [%s]" % m["ruleId"]) if m.get("ruleId") else ""))
                           for m in msgs]
                    record(f, "warn", errs, checker=checker, more=max(0, len(errs) - MAX_ERR))
                for f in eslint_files:
                    if f not in seen:
                        record(f, "ok", checker=checker)
            timing.append("TIMING eslint%s: %d file(s) %.2fs" % (" --fix" if MODE == "fix" else "",
                                                                  len(eslint_files), secs))

        # prettier --write: fix mode only, and only over files prettier itself would format, and only
        # when the project ships its own prettier config - never a config invented here.
        if MODE == "fix" and eslint_files:
            pcfg = None
            for d in sorted({os.path.dirname(f) for f in eslint_files}):
                pcfg = find_up(d, LINT_CONFIG_NAMES["prettier"], root)
                if pcfg:
                    break
            pexe = os.path.join(root, "node_modules", ".bin", "prettier")
            if not pcfg:
                lint_notes.append("prettier: не налаштовано (немає .prettierrc/prettier.config.*)")
            elif not os.path.isfile(pexe):
                lint_notes.append("prettier: конфіг є (%s), але node_modules/.bin/prettier немає - "
                                  "не встановлено" % rel_of(pcfg))
            else:
                script = './node_modules/.bin/prettier --write "$@" 2>&1; printf "::skv-rc=%s" "$?"'
                argv = ["sh", "-c", script, "sh"] + [ctr(f) for f in eslint_files]
                out, rc, secs = container(node_image, argv, {}, GROUP_TIMEOUT["lint"], "prettier-fix")
                lint_notes.append("prettier --write: %d file(s), %.2fs" % (len(eslint_files), secs))

    # ---- phpstan / phpcs (.php) - both tools' findings merge before recording, so a hit from one
    # never gets overwritten with an "ok" from the other checked afterwards -------------------------
    if php_files:
        php_hits = {}                                              # file -> [(line, col, "tool: msg")]
        php_ran = []
        for tool, bin_rel in (("phpstan", "vendor/bin/phpstan"), ("phpcs", "vendor/bin/phpcs")):
            cfg = None
            for d in sorted({os.path.dirname(f) for f in php_files}):
                cfg = find_up(d, LINT_CONFIG_NAMES[tool], root)
                if cfg:
                    break
            exe = os.path.join(root, bin_rel)
            # no PHPStan config of the project's own: the rig's level 0 (sk_riglint), lint mode only, findings tagged for the gate
            rig_cmd = sk_riglint.phpstan_default(root, canon, cfg, MODE) if tool == "phpstan" else ""
            if not cfg and not rig_cmd:
                lint_notes.append("%s: не налаштовано (немає конфігу в проєкті)" % tool)
                continue
            if rig_cmd:
                tool = sk_riglint.PHPSTAN_TAG
            elif not os.path.isfile(exe):
                lint_notes.append("%s: конфіг є (%s), але %s немає - не встановлено"
                                  % (tool, rel_of(cfg), bin_rel))
                continue
            fixer = tool == "phpcs" and MODE == "fix"
            real_bin = bin_rel.replace("phpcs", "phpcbf") if fixer else bin_rel
            if fixer and not os.path.isfile(os.path.join(root, real_bin)):
                lint_notes.append("phpcbf: %s немає - phpcs лишається лише перевіркою" % real_bin)
                real_bin, fixer = bin_rel, False
            files_ctr = [ctr(f) for f in php_files]
            if rig_cmd:
                cmd = rig_cmd
            elif tool == "phpstan":
                cmd = "./%s analyse --no-progress --error-format=raw" % real_bin
            else:
                cmd = "./%s --report=emacs" % real_bin
            # The marker always comes last on the SAME stream as the tool's own output (`2>&1` merges
            # both into stdout before it), whether this is the checker or phpcbf's own fixer run -
            # printing it before the tool's output (as an earlier draft of this did for phpcbf) put the
            # marker at the head of `out` instead of the tail, and `parse_marker_rc` never found it.
            script = '%s "$@" 2>&1; printf "::skv-rc=%%s" "$?"' % cmd
            argv = ["sh", "-c", script, "sh"] + files_ctr
            out, rc, secs = container(php_image, argv, {}, GROUP_TIMEOUT["lint"],
                                      ("%s-fix" % tool) if fixer else ("phpstan-rig" if rig_cmd else tool),
                                      extra_mounts=[(sk_riglint.LIB, sk_riglint.MOUNT)] if rig_cmd else ())
            body, marker_rc = parse_marker_rc(out)
            by_ctr = {ctr(f): f for f in php_files}
            php_ran.append(tool if not fixer else "phpcbf")
            for ln in body.splitlines():
                m = re.match(r"^(.+?):(\d+):\s*(?:error|warning)?\s*-?\s*(.*)$", ln.strip())
                if not m:
                    continue
                fp, line, msg = m.group(1), int(m.group(2)), m.group(3)
                f = by_ctr.get(fp) or next((cf for cp, cf in by_ctr.items() if cp.endswith(fp) or fp.endswith(cp)), None)
                if f:
                    php_hits.setdefault(f, []).append((line, 0, "%s: %s" % (tool, msg)))
            timing.append("TIMING %s: %d file(s) %.2fs" % (tool if not fixer else "phpcbf", len(php_files), secs))
        if php_ran:
            for f in php_files:
                if f in php_hits:
                    record(f, "warn", php_hits[f], checker="+".join(php_ran),
                          more=max(0, len(php_hits[f]) - MAX_ERR))
                else:
                    record(f, "ok", checker="+".join(php_ran))

    # ---- ruff (.py) - runs directly on the app host, like section 6, never in a container -----------
    if py_files:
        cfg = None
        for d in sorted({os.path.dirname(f) for f in py_files}):
            cfg = ruff_configured(d, root)
            if cfg:
                break
        if not cfg:
            lint_notes.append("ruff: не налаштовано (немає ruff.toml і немає [tool.ruff] у pyproject.toml)")
        else:
            ruff_exe = None
            for cand in (os.path.join(root, ".venv", "bin", "ruff"), os.path.join(root, "venv", "bin", "ruff")):
                if os.path.isfile(cand):
                    ruff_exe = cand
                    break
            if not ruff_exe:
                lint_notes.append("ruff: конфіг є (%s), але виконуваного файлу ruff немає в проєкті - не встановлено"
                                  % rel_of(cfg))
            else:
                t0 = time.time()
                argv = [ruff_exe, "check", "--output-format=concise"]
                if MODE == "fix":
                    argv.append("--fix")
                argv += py_files
                try:
                    r = subprocess.run(argv, capture_output=True, text=True, timeout=60, cwd=root)
                    out = r.stdout + r.stderr
                except subprocess.TimeoutExpired:
                    out = ""
                hits = {}
                for ln in out.splitlines():
                    m = re.match(r"^(.+?):(\d+):(\d+):\s*(.*)$", ln.strip())
                    if m:
                        f = os.path.join(root, m.group(1)) if not os.path.isabs(m.group(1)) else m.group(1)
                        hits.setdefault(f, []).append((int(m.group(2)), int(m.group(3)), m.group(4)))
                for f in py_files:
                    if f in hits:
                        record(f, "warn", hits[f], checker="ruff", more=max(0, len(hits[f]) - MAX_ERR))
                    else:
                        record(f, "ok", checker="ruff")
                if MODE == "fix":
                    try:
                        subprocess.run([ruff_exe, "format"] + py_files, capture_output=True, text=True,
                                       timeout=60, cwd=root)
                    except subprocess.TimeoutExpired:
                        pass
                timing.append("TIMING ruff%s: %d file(s) %.2fs" % (" --fix" if MODE == "fix" else "",
                                                                    len(py_files), time.time() - t0))

    # ---- semgrep (the rig's own security rules, every language it parses) - lint only, never fix; here like ruff -------
    # rig-gate-2026-10-31-changed-files-get-no-security-pattern-check: warnings added to whatever the project's own linter said
    sg_files = [f for f in files if os.path.splitext(f)[1].lower() in sk_semgrep.EXTS]
    if MODE == "lint" and sg_files:
        sg_hits, sg_notes, sg_secs = sk_semgrep.run(sg_files, root)
        lint_notes.extend(sg_notes)
        for f in sg_files:
            before = results.get(f)
            if f in sg_hits:
                record(f, "warn", sg_hits[f], checker="semgrep", more=max(0, len(sg_hits[f]) - MAX_ERR))
                results[f] = sk_semgrep.merge(before, results[f])
            elif not sg_notes and (not before or before[0] == "skip"):
                record(f, "ok", checker="semgrep")
        if sg_secs:
            timing.append("TIMING semgrep: %d file(s) %.2fs" % (len(sg_files), sg_secs))

# ------------------------------------------------------------------ 7. the answer
head = "%s %s %s" % ({"validate": "VALIDATE", "lint": "LINT", "fix": "FIX"}[MODE], project,
                     ("tree " + tree + " ") if tree else "") + "(%s)" % os.path.relpath(root, PROJECTS)
print(head)
for ln in lines_out:
    print(ln)
counts = {"ok": 0, "fail": 0, "skip": 0, "warn": 0, "env": 0}
# A directory can expand to hundreds of files: past COLLAPSE of them, the OK lines are folded into one, so
# the answer stays about what is wrong (measured: libs/php-foundation/src, 112 files, 112 OK lines).
COLLAPSE = 15
folded = {}
for f in files:
    status, out = results.get(f, ("fail", ["FAIL %s: not checked" % rel_of(f)]))
    counts[status if status in counts else "fail"] += 1
    if status == "ok" and len(files) > COLLAPSE:
        checker = out[0].rsplit("[", 1)[-1].rstrip("]")
        folded[checker] = folded.get(checker, 0) + 1
        continue
    for ln in out:
        print(ln)
for checker, n in folded.items():
    print("OK   %d file(s), not listed one by one  [%s]" % (n, checker))
for n in (lint_notes if MODE in ("lint", "fix") else [])[:12]:
    print("NOTE " + n)
for n in notes[:8]:
    print("NOTE " + n)
for t in timing:
    print(t)
print("SUMMARY files=%d ok=%d fail=%d warn=%d skip=%d refused=%d time=%.2fs"
      % (len(files), counts["ok"], counts["fail"], counts["warn"], counts["skip"], refused,
         time.time() - t_start) + (" env=%d" % counts["env"] if counts["env"] else ""))
# lint/fix findings never fail the run - `merge_allowed()` reads validate's own FAIL, never a linter's
# opinion (rig-bridge-2026-09-29): only `validate` mode's own exit code can be 1.
sys.exit(1 if MODE == "validate" and (counts["fail"] or refused) else 0)
