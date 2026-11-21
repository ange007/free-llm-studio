#!/usr/bin/env python3
"""packnode - the `builtin:node` runner of a proj-test slot (toolchain packs design 2026-10-25, 2.2 and step s6): node22's suites on a
slot of a node project, moved here from proj-test as they were, with the deltas that make the slot runner and sk-run's (a room's tree)
one runner:

  D1  every container gets NODE_OPTIONS=--max-old-space-size=1024 and CI=1, as sk-run's tool_run gives them;
  D2  a suite is `npm run <script>` (no --if-present): a project without the script says npm's "Missing script" - no suite, unmeasured;
  D3  e2e runs under sk-run's caps: 3 GB = swap, 3 cpus, --workers=2, /dev/shm 512 MB, in a named container removed whatever happens;
  D6  the slot sits at the project's own path in the container - /components/<name>, /libs/<name>, an application at /app - the paths
      sk-run's containers and the live app containers use, so a node_modules installed by one runner carries links that resolve in the other;
  D7  e2e is the project's own `test:e2e` script (or `playwright test --config`), its projects chosen by pwselect.py (sk-run's one reader),
      on docker's own bridge network: the webServer port is the container's own, no host port and no project's file names here.

The suites are packspec.BUILTIN_SUITES["builtin:node"] (the one table sk-run's `suite` verb and the rig read): unit = `npm run test`,
typecheck = the project's `typecheck` or `type-check`, build, lint, script <name>, deps (the slot's node_modules), e2e-desktop, e2e-mobile
(slots only). The first line of the output is the suite header (`---SUITE pack=node22@<md5> suite= parser=vitest|jest|playwright|- ---`).

Host 105 has no npm or node of its own: every step runs in the pack's image (rigpacks.ensure). Each container also gets the canonical
neighbours (`neighbour_mounts`): /components and /libs, read-write as in sk-run (a package's `pretest` builds its neighbour in place), and
each neighbour's `nodedeps_<name>` volume read-only over its node_modules (refreshed against its lock first, nodedeps.ensure).

Node deps: the slot's own node_modules comes from the shared lockfile-keyed cache (slotenv.nm_cache_*) instead of `npm ci` per slot.
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.environ.get("SLOTENV_LIB", "/usr/local/lib"))
import nodedeps  # noqa: E402 - the volume name rule and the check of a neighbour's volume against its lock (also run by sk-run)
import packrun  # noqa: E402 - the one container runner: named, removed on exit, signal and timeout
import pwselect  # noqa: E402 - which Playwright projects run, the reader sk-run's e2e uses
import rigpacks  # noqa: E402 - which image, built how
import slotenv  # noqa: E402
from rigpacks import packspec  # noqa: E402

RUNNER = "builtin:node"
SUITES = packspec.BUILTIN_SUITES[RUNNER]
NODE_ENV = ("NODE_OPTIONS=--max-old-space-size=1024", "CI=1")          # sk-run's tool_run gives node exactly these (D1, D8)
# A folder's dependencies from its own lock (`npm ci`), or resolved when it has none - without writing a lock into the project's tree (a
# room's tree would get a file it did not make; measured 2026-10-25 on a scratch Wails tree): a `prepare_from` step's first half.
INSTALL = "if [ -f package-lock.json ]; then npm ci --no-audit --fund=false; else npm install --no-audit --fund=false --no-package-lock; fi"
E2E_PROJECTS = {"e2e-desktop": "project", "e2e-mobile": "skip"}       # pwselect's desktop lines, or the mobile ones it skips for a room
E2E_CAPS = ("--memory", "3g", "--memory-swap", "3g", "--cpus", "3", "--shm-size", "512m")   # sk-run's component e2e (D3)
UNIT_CAPS = ("--memory", "2g", "--memory-swap", "2g", "--cpus", "2", "--pids-limit", "256")   # the unit suites' own containers: capped like the e2e ones (was a hand edit on app host 105, 2026-11-13; ported here)
E2E_WORKERS = "2"
PW_BROWSERS_VOLUME, PW_BROWSERS_PATH = "sk_pw_browsers", "/pw-browsers"      # sk-run's e2e names the same two
# Other spellings of the mobile suite are not aliases: one name, one cap.
REFUSED_SUITES = {"e2e:mobile", "mobile", "test:e2e:mobile"}
NEIGHBOUR_GROUPS = ("components", "libs")          # the live app containers mount exactly these two, at /components and /libs
SCRIPT = re.compile(r"^[a-z0-9][a-z0-9:._-]{0,40}$")
TIMEOUT_S = 1800                                   # sk-run's MAX_SECONDS


class Refused(Exception):
    """The suite cannot run here (not a suite, a bad argument, no package.json): said, never a red result."""


def _say(text):
    print(text, file=sys.stderr, flush=True)


def workdir(projects, pdir):
    """Where the project sits in its container (D6): /components/<name> and /libs/<name> as sk-run's tool containers mount a library,
    /app as an application's own stack mounts it - `..` then names the same neighbours in every runner."""
    rel = os.path.relpath(pdir, projects).replace(os.sep, "/")
    group = rel.split("/", 1)[0]
    return "/" + rel if group in NEIGHBOUR_GROUPS and "/" in rel else "/app"


def node_image(pack_name):
    """The pack's image (node22: node:22-slim plus the pinned DejaVu fonts pie-js's canvas text tests measure with and Chromium's system
    libraries), built here on first use under the lock sk-run takes."""
    try:
        return rigpacks.ensure(pack_name, log=lambda text: _say("proj-test: " + text))
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        raise Refused("the %s image cannot be had: %s" % (pack_name, error))


def _docker_volumes():
    """{volume name: host mountpoint} of the nodedeps_* docker volumes, {} when docker cannot say."""
    try:
        names = subprocess.run(["docker", "volume", "ls", "--format", "{{.Name}}"], capture_output=True, text=True, timeout=30).stdout.split()
        out = {}
        for name in names:
            if name.startswith("nodedeps_"):
                got = subprocess.run(["docker", "volume", "inspect", "-f", "{{.Mountpoint}}", name], capture_output=True, text=True, timeout=30)
                out[name] = got.stdout.strip()
        return out
    except (OSError, subprocess.SubprocessError):
        return {}


def _dep_volume_mounts(projects, own, image):
    """A library's dependencies are not in its folder: sk-run keeps them in a docker volume per package (`nodedeps_<name>`) and mounts it,
    read-only, over /<group>/<name>/node_modules (sk-run-tools.sh, tool_mounts) - the folder's own node_modules is empty. A neighbour's
    `npm run build:lib` (vue-block-builder's pretest builds ../vue-edit-form-inputs) finds no `vite` without it. The project under test is
    skipped: the slot's own node_modules is its own. vite writes `.vite` below node_modules at start, so a volume that has one gets a tmpfs
    there. A volume not installed from its package's current lock is refreshed before it is mounted (`nodedeps.ensure`, sk-run's check too)."""
    volumes, args = _docker_volumes(), []
    if not volumes:
        return args
    for group in NEIGHBOUR_GROUPS:
        base = os.path.join(projects, group)
        for pkg in (sorted(os.listdir(base)) if os.path.isdir(base) else []):
            path = os.path.join(base, pkg)
            vol = nodedeps.volume_name(pkg)
            if path == own or vol not in volumes or not os.path.exists(os.path.join(path, "package.json")) \
                    or not re.fullmatch(r"@?[A-Za-z0-9._-]+", pkg):
                continue
            _state, said = nodedeps.ensure(projects, group, pkg, lambda: image, mountpoint=volumes[vol])
            if said:
                _say(said)
            target = "/%s/%s/node_modules" % (group, pkg)
            args += ["-v", "%s:%s:ro" % (vol, target)]
            if os.path.isdir(os.path.join(volumes[vol], ".vite")):
                args += ["--tmpfs", target + "/.vite"]
    return args


def neighbour_mounts(projects, canonical_dir, image=""):
    """`docker run` -v arguments that give a container the canonical neighbours of its project: /components and /libs as the live app
    containers and sk-run's tool containers mount them (read-write: a package's `pretest` builds its neighbour in place), and every
    neighbour's dependency volume. A project's `../x` then resolves from its own path (`workdir`) as it does in sk-run's runs. Without these
    a slot typechecked kontrl with 3 false errors ("Cannot find module @foundation-types") and could not run its unit suite."""
    args = []
    for group in NEIGHBOUR_GROUPS:
        path = os.path.join(projects, group)
        if os.path.isdir(path):
            args += ["-v", "%s:/%s" % (path, group)]
    return args + _dep_volume_mounts(projects, os.path.abspath(canonical_dir) if canonical_dir else None, image)


class Run:
    """One suite of one slot: the image, the mounts and the path every container of the run shares."""

    def __init__(self, projects, pdir, slot, pack_name):
        self.projects, self.pdir, self.slot, self.pack_name = projects, pdir, slot, pack_name
        self.image = node_image(pack_name)
        self.workdir = workdir(projects, pdir)
        self.neighbours = neighbour_mounts(projects, pdir, self.image)

    def argv(self, cmd, name, extra=()):
        env = []
        for pair in NODE_ENV:
            env += ["-e", pair]
        return (["docker", "run", "--rm", "--name", name] + list(extra) + self.neighbours
                + ["-v", "%s:%s" % (self.slot, self.workdir), "-w", self.workdir] + env + [self.image, "sh", "-c", cmd])

    def docker(self, cmd, label, extra=()):
        name = "rigsuite-%s-%s-%d" % (self.pack_name, label, os.getpid())
        return packrun.run_container(self.argv(cmd, name, extra), name, TIMEOUT_S)


def ensure_lockfile(slot_dir, canonical_dir):
    """pie-js's own package-lock.json (like node_modules) is gitignored - `git ls-files package-lock.json` is empty on every branch (measured
    2026-09-30) - so a fresh `git worktree add` never brings one. A slot missing its own copy borrows the canonical project's, the same
    trust a room's node_modules symlink already extends."""
    dst = os.path.join(slot_dir, "package-lock.json")
    src = os.path.join(canonical_dir, "package-lock.json")
    if not os.path.exists(dst) and os.path.exists(src):
        shutil.copy2(src, dst)
        _say("package-lock.json: borrowed from the canonical checkout (gitignored, not in the branch)")


def _lockfile(slot_dir, canonical_dir):
    lockfile = os.path.join(slot_dir, "package-lock.json")
    return lockfile if os.path.exists(lockfile) else os.path.join(canonical_dir, "package-lock.json")


def sync_node_modules_in(run):
    """The slot's node_modules: kept when it has a real install, else a copy of the shared cache entry of its lock, else `npm ci` (or
    `npm install` when a borrowed lock does not match this branch's package.json: that install becomes the slot's own cache entry)."""
    lockfile = _lockfile(run.slot, run.pdir)
    if not os.path.exists(lockfile):
        return
    nm = os.path.join(run.slot, "node_modules")
    if os.path.isdir(nm) and os.listdir(nm):
        return
    cached = slotenv.nm_cache_get(lockfile)
    if cached:
        slotenv.nm_cache_copy_in(cached, nm)
        _say("node_modules: shared cache hit (%s)" % os.path.basename(cached))
        return
    _say("node_modules: shared cache miss - npm ci")
    rc, out = run.docker("npm ci --no-audit --fund=false", "deps")
    if rc != 0 and "in sync" in out:
        # A lockfile borrowed from the canonical checkout is only consistent with the branch the canonical has checked out; a slot on
        # another branch can have a different package.json (pie-js's `main` lacked a workspace `future` added, 2026-09-30).
        _say("node_modules: the borrowed lockfile does not match this branch's package.json - npm install instead (the slot's own cache entry)")
        os.remove(lockfile)
        rc, out = run.docker("npm install --no-audit --fund=false", "deps")
    if rc != 0:
        raise Refused("could not seed node_modules for the slot:\n%s" % out[-2000:])


def publish_node_modules(run):
    lockfile, nm = _lockfile(run.slot, run.pdir), os.path.join(run.slot, "node_modules")
    if os.path.exists(lockfile) and os.path.isdir(nm):
        try:
            slotenv.nm_cache_put(nm, lockfile)
        except RuntimeError as exc:
            _say("node_modules cache publish skipped: %s" % exc)


def narrow_args(narrow):
    """`--spec`/`--grep` (proj-test only, D4) as Playwright arguments, each shell-quoted: they go into the container's `sh -c` line."""
    spec, grep = (narrow or {}).get("spec") or [], (narrow or {}).get("grep")
    for one in spec:
        if not re.fullmatch(r"[\w./-]+", one):
            raise Refused("--spec '%s': a spec path or file name only (letters, digits, . / - _)" % one)
    return " ".join([shlex.quote(s) for s in spec] + (["--grep", shlex.quote(grep)] if grep else []))


def e2e_command(slot_dir, suite, narrow=None):
    """The shell line of an e2e suite (D7): the project's own `test:e2e` script with the chosen projects appended, or `playwright test
    --config <its config>`; the desktop projects for e2e-desktop, the mobile ones for e2e-mobile; two workers."""
    lines = pwselect.select(slot_dir)
    error = next((line[6:] for line in lines if line.startswith("error ")), "")
    picked = [line.split(" ", 1)[1] for line in lines if line.startswith(E2E_PROJECTS[suite] + " ")]
    if suite == "e2e-desktop" and error:
        raise Refused(error)
    if suite == "e2e-mobile" and not picked:
        raise Refused("the Playwright config of this project names no mobile project (%s)" % (error or "only desktop ones"))
    cfg = next(line[4:] for line in lines if line.startswith("cfg "))
    flags = " ".join(["--project=%s" % name for name in picked] + ["--workers=%s" % E2E_WORKERS] + ([narrow_args(narrow)] if narrow else []))
    run = "npm run test:e2e -- %s" % flags if "script" in lines else "npx --no-install playwright test --config %s %s" % (shlex.quote(cfg), flags)
    return "npx --no-install playwright install chromium && " + run


def _scripts(root):
    try:
        with open(os.path.join(root, "package.json"), encoding="utf-8") as handle:
            return set((json.load(handle).get("scripts") or {}).keys())
    except (OSError, ValueError, AttributeError):
        return set()


def suite_command(pack, suite, slot_dir, arg=""):
    """(shell line, heavy mode) of a suite on the slot, from the one table (packspec.BUILTIN_SUITES)."""
    if suite in REFUSED_SUITES:
        raise Refused("%s is not a suite name - the mobile e2e suite is `e2e-mobile` (memory-capped container)" % suite)
    try:
        verb, value = packspec.builtin_suite(pack, suite, slot_dir, arg)
    except ValueError as error:
        raise Refused(str(error))
    if suite.startswith("e2e"):
        return "", SUITES[suite]["heavy"]                              # e2e_command, once the seat is held
    if verb == "install":
        return "", SUITES[suite]["heavy"]                              # the slot's node_modules is the deps suite
    if suite == "script" and not (SCRIPT.fullmatch(value or "") and value in _scripts(slot_dir)):
        raise Refused("script takes the name of one of the project's own package.json scripts (--arg <script>)")
    return "npm run %s" % shlex.quote(value), SUITES[suite]["heavy"]


def run_suite(projects, pdir, slot_dir, suite, key, narrow=None, arg=""):
    """(rc, text) of a builtin:node suite on the slot. The caller holds the slot's lock; this takes the heavy lock (and an e2e seat) for
    the suite itself. Raises Refused when it cannot start."""
    if narrow and not suite.startswith("e2e"):
        raise Refused("--spec/--grep narrow an e2e suite only, not '%s'" % suite)
    narrow_args(narrow)                                          # a bad --spec is refused now, not after waiting for an e2e seat
    if not os.path.isfile(os.path.join(pdir, "package.json")):
        raise Refused("'%s' has no package.json: not a node project" % os.path.relpath(pdir, projects))
    pack_name = packspec.runner_pack(slot_dir, pdir) or "node"
    pack = rigpacks.pack_of(pack_name)
    if pack is None or pack["runner"] != RUNNER:
        raise Refused("'%s' runs on %s, not on the node runner" % (os.path.relpath(pdir, projects), pack_name))
    cmd, heavy = suite_command(pack, suite, slot_dir, arg)
    run = Run(projects, pdir, slot_dir, pack["name"])
    head = rigpacks.header(pack["name"], suite, "auto", slot_dir)
    ensure_lockfile(slot_dir, pdir)
    sync_node_modules_in(run)
    if not cmd and not suite.startswith("e2e"):
        publish_node_modules(run)
        return 0, head + "\nnode_modules of the slot: in place\n"
    seat = None
    if suite.startswith("e2e"):
        cmd = e2e_command(slot_dir, suite, narrow)
        # Parallel e2e runs reset a memory over-committed host: at most E2E_SEATS at once, held for the suite.
        seat = slotenv.e2e_seat_acquire(on_wait=lambda n: _say("waiting for an e2e seat (%d busy)" % n))
        _say("e2e seat: %d of %d" % (seat.index + 1, slotenv.e2e_seats()))
    ticket = slotenv.heavy_acquire("proj-test:%s:%s" % (os.path.basename(pdir), suite), mode=heavy)
    try:
        if seat:
            extra = list(E2E_CAPS) + ["-v", "%s:%s" % (PW_BROWSERS_VOLUME, PW_BROWSERS_PATH), "-e", "PLAYWRIGHT_BROWSERS_PATH=" + PW_BROWSERS_PATH]
            started = time.time()
            rc, out = run.docker(cmd, suite, extra)
            out += "e2e: ran %ds\n" % (time.time() - started)
        else:
            rc, out = run.docker(cmd, suite, list(UNIT_CAPS))
    finally:
        slotenv.heavy_release(ticket)
        if seat:
            seat.release()
    publish_node_modules(run)
    return rc, head + "\n" + out
