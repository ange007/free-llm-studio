#!/usr/bin/env python3
"""packrun - the ONE executor of a declarative toolchain pack's suite on the app host, and the validation that allows a pack to run
(docs/design/2026-10-25-toolchain-packs.md, sections 3-5). proj-test (a slot) and sk-run's `suite` verb (a room's tree) both run a
suite through `run_suite`; rig-ship's post-action and the first use of a pack run `validate`. Reached through rigpacks.py:

    rigpacks.py run <tree> <pack> <suite> [--arg A] [--dir D] [--decl DIR] [--overlay-key K]
    rigpacks.py validate <pack>          lint, space, build (size within budget), every suite on fixture/ as root and as uid 10001,
                                         the red suite red on fixture-red/; the record in /var/lib/rig-packs/validated/<pack>.json
    rigpacks.py validated <pack>         the record, exit 1 when the installed manifest has none that passed

A run: the suites named in `after` whose inputs changed (stamp) first, then the suite, each in ONE named container (`rigsuite-<pack>-
<suite>-<pid>`, removed on exit, on a signal and on the timeout - killing the docker client leaves a container running) with the pack's
limits (memory = swap, cpus, pids), `--cap-drop ALL` (+ only the caps the pack names), `no-new-privileges`, the pack's network (none;
bridge for `deps` only), as the TREE'S OWNER (uid 10001 in a room's tree, root in a slot), the tree read-only unless the suite `writes`,
the pack's generated directories (`deps.overlay`) writable on top, its caches in `rigcache_<pack>_<name>` volumes. The first line of the
output names the pack, its manifest md5, the suite and the parser the rig reads it with; the exit code is the verdict.
"""
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.environ.get("SLOTENV_LIB", "/usr/local/lib"))
import filestore as fs  # noqa: E402 - the one way a file of the rig is written
import rigpacks  # noqa: E402 - the packs' owner on this host: which image, built how
from rigpacks import packspec  # noqa: E402 - the manifest reader rigpacks loaded (beside it on the host, the repo's copy in a checkout)

STATE = os.environ.get("RIG_PACKS_STATE", "/var/lib/rig-packs")
RIG_NOTIFY = os.environ.get("RIG_NOTIFY", "/usr/local/bin/rig-notify")
APPHOST_GC = os.environ.get("RIG_APPHOST_GC", "/usr/local/bin/rig-apphost-gc")
ROOM_UID = 10001                      # the owner of a room's tree on this host: a pack is validated as it and as root
HEAVY_FLOOR_MB = int(os.environ.get("HEAVY_FLOOR_MB", "1200"))
DEFAULT_MIN_FREE_GB = 15              # rig-apphost-gc's DISK_GC_MIN_FREE_GB: a pack's image and caches may not take the disk under it
SLUG = re.compile(r"[^a-z0-9_.-]+")


class Refused(Exception):
    """The suite cannot run (not a suite, a bad argument, the pack not validated, no memory): said, never a red result."""


def _say(text):
    print(text, flush=True)


# ---- what to run -----------------------------------------------------------------------------------------------------------------

def suite_order(pack, name):
    """The suites a run of `name` may need, `after` first (depth first, each once), `name` last."""
    out = []

    def visit(suite, seen):
        if suite in seen:
            raise Refused("the suites of %s depend on each other in a circle at %s" % (pack["name"], suite))
        for before in pack["suite"][suite]["after"]:
            visit(before, seen | {suite})
        if suite not in out:
            out.append(suite)
    if name not in pack["suite"]:
        raise Refused("%s has no suite %r (it has: %s)" % (pack["name"], name, ", ".join(sorted(pack["suite"]))))
    visit(name, frozenset())
    return out


def fill(pack, name, arg="", params=None):
    """The suite's command with its placeholders filled: the suite's argument (checked against its pattern; `as` says how it is spelled)
    and the pack's params (already checked by packspec.parse_suites), each shell-quoted, an empty one as nothing."""
    suite = pack["suite"][name]
    spec = suite["arg"] or {}
    values = dict(params or {})
    if arg and not spec:
        raise Refused("%s %s takes no argument" % (pack["name"], name))
    if spec:
        value = arg or str(spec.get("default", ""))
        if value and (not re.fullmatch(spec["pattern"], value) or ".." in value.split("/")):
            raise Refused("%s %s: %r is not %s" % (pack["name"], name, value[:80], spec["pattern"]))
        values[spec["name"]] = value
    cmd = suite["cmd"]
    for key, value in values.items():
        if spec and key == spec["name"] and value and spec.get("as"):
            text = spec["as"].replace("@%s@" % key, shlex.quote(value))
        else:
            text = shlex.quote(value) if value else ""
        cmd = cmd.replace("@%s@" % key, text)
    left = packspec.PLACEHOLDER.findall(cmd)
    if left:
        raise Refused("%s %s: no value for %s" % (pack["name"], name, ", ".join(sorted(set(left)))))
    return cmd


def inputs_sha(root, patterns):
    """sha256 over the files the patterns name (`**` globs relative to `root`, `!` excludes), path and bytes, sorted; "" for no patterns."""
    if not patterns:
        return ""
    keep = set()
    for pattern in [p for p in patterns if not p.startswith("!")]:
        keep.update(glob.glob(os.path.join(root, pattern), recursive=True))
    for pattern in [p[1:] for p in patterns if p.startswith("!")]:
        keep.difference_update(glob.glob(os.path.join(root, pattern), recursive=True))
    digest = hashlib.sha256()
    for path in sorted(p for p in keep if os.path.isfile(p)):
        digest.update(os.path.relpath(path, root).encode("utf-8", "surrogateescape") + b"\0")
        with open(path, "rb") as handle:
            digest.update(handle.read() + b"\0")
    return digest.hexdigest()


def stamp_path(root, pack, name, overlay_key=""):
    key = hashlib.sha1(("%s\0%s" % (os.path.realpath(root), overlay_key)).encode("utf-8", "surrogateescape")).hexdigest()[:16]
    return os.path.join(STATE, "stamps", key, "%s-%s" % (pack["name"], name))


def fresh(root, pack, name, overlay_key=""):
    """True when an `after` suite need not run again: its last green run saw these inputs, and the pack's generated directories it made
    are still there (a new slot, or an overlay the GC removed, has none)."""
    try:
        with open(stamp_path(root, pack, name, overlay_key), encoding="utf-8") as handle:
            seen = handle.read().strip()
    except OSError:
        return False
    if seen != inputs_sha(root, pack["suite"][name]["inputs"]):
        return False
    first = (pack["deps"].get("overlay") or [None])[0]
    if first and not overlay_key:
        path = os.path.join(root, first)
        return os.path.isdir(path) and bool(os.listdir(path))
    return True


def drop_stamps(pack_name):
    """Delete every `after` stamp of the pack (`stamps/*/<pack>-*`, a room tree's overlay-key stamps among them): its cache volumes are gone
    (eviction), so a stamp that says `deps` ran would let the next run skip them. Returns how many went."""
    gone = 0
    for path in glob.glob(os.path.join(glob.escape(STATE), "stamps", "*", "%s-*" % glob.escape(pack_name))):
        try:
            os.remove(path)
            gone += 1
        except OSError:
            pass
    return gone


def mark(root, pack, name, overlay_key=""):
    path = stamp_path(root, pack, name, overlay_key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fs.atomic_write(path, inputs_sha(root, pack["suite"][name]["inputs"]) + "\n")


# ---- the container ----------------------------------------------------------------------------------------------------------------

def _docker(*args, timeout=300):
    try:
        return subprocess.run(["docker"] + list(args), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as error:
        return subprocess.CompletedProcess(args, 1, "", str(error))


def owned_volume(name, image, uid, gid):
    """A docker volume of the tree's owner: made on first use and handed to uid:gid (a new volume is root's), else used as it is."""
    if _docker("volume", "inspect", name).returncode == 0:
        return name
    _docker("volume", "create", name)
    if uid:
        _docker("run", "--rm", "--network", "none", "--user", "0:0", "-v", "%s:/v" % name, image, "chown", "%d:%d" % (uid, gid), "/v")
    return name


def cache_name(pack, volume, uid):
    return "rigcache_%s_%s%s" % (pack["name"], volume, "" if not uid else "_u%d" % uid)


def overlay_name(key, folder):
    return "rigtree_%s_%s" % (SLUG.sub("-", key.lower())[:40], SLUG.sub("-", folder.lower().strip("./"))[:40])


def docker_argv(pack, name, root, leaf, image, owner, cmd, container, overlay_key="", subdir=""):
    """The `docker run` of one suite. Pure but for the volumes it may create (owned_volume)."""
    suite = pack["suite"][name]
    limits = dict(pack["run"]["limits"], **suite["limits"])
    uid, gid = owner
    network = suite["network"] or pack["run"]["network"]
    work = "/src/" + leaf
    argv = ["docker", "run", "--rm", "--name", container, "--network", network,
            "--security-opt", "no-new-privileges", "--cap-drop", "ALL", "--user", "%d:%d" % (uid, gid)]
    for cap in pack["run"]["cap_add"]:
        argv += ["--cap-add", cap]
    if "memory" in limits:
        argv += ["--memory", "%dm" % limits["memory"], "--memory-swap", "%dm" % limits.get("swap", limits["memory"])]
    if "cpus" in limits:
        argv += ["--cpus", str(limits["cpus"])]
    if "pids" in limits:
        argv += ["--pids-limit", str(limits["pids"])]
    env = dict({"HOME": "/tmp"}, **pack["run"]["env"])
    env.update(suite["env"])
    for key in sorted(env):
        argv += ["-e", "%s=%s" % (key, env[key])]
    argv += ["-v", "%s:%s%s" % (root, work, "" if suite["writes"] else ":ro")]
    base = os.path.join(root, subdir) if subdir else root
    for folder in pack["deps"].get("overlay") or []:
        target = "%s/%s" % (work + ("/" + subdir if subdir else ""), folder)
        if overlay_key:
            argv += ["-v", "%s:%s" % (owned_volume(overlay_name(overlay_key, (subdir + "/" if subdir else "") + folder), image, uid, gid), target)]
        else:
            path = os.path.join(base, folder)
            if not os.path.isdir(path):
                os.makedirs(path, exist_ok=True)
                os.chown(path, uid, gid)
            argv += ["-v", "%s:%s" % (path, target)]
    for folder in pack["deps"].get("read_only") or []:             # what a prepare_from step made: in a room tree, its volume
        if overlay_key:
            argv += ["-v", "%s:%s/%s:ro" % (owned_volume(overlay_name(overlay_key, folder), image, uid, gid), work, folder)]
    for volume in pack["deps"].get("volumes") or []:
        argv += ["-v", "%s:%s" % (owned_volume(cache_name(pack, volume["name"], uid), image, uid, gid), volume["path"])]
    return argv + ["-w", work + ("/" + subdir if subdir else ""), image, "sh", "-c", cmd]


def _memory_mb():
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            found = re.search(r"^MemAvailable:\s+(\d+)", handle.read(), re.M)
        return int(found.group(1)) // 1024 if found else 1 << 30
    except OSError:
        return 1 << 30


def run_container(argv, container, timeout):
    """(rc, output) of one container, removed whatever happens: on a timeout, a signal or an error the container is `docker rm -f`'d."""
    def stop(signum, _frame):
        raise KeyboardInterrupt("signal %d" % signum)
    old = {sig: signal.signal(sig, stop) for sig in (signal.SIGTERM, signal.SIGHUP)}
    try:
        done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=timeout)
        return done.returncode, done.stdout
    except subprocess.TimeoutExpired as expired:
        out = expired.stdout.decode("utf-8", "replace") if isinstance(expired.stdout, bytes) else (expired.stdout or "")
        return 124, out + "\nrig: the suite ran past its %d s and was stopped\n" % timeout
    except KeyboardInterrupt as why:
        return 130, "rig: stopped (%s)\n" % why
    finally:
        _docker("rm", "-f", container, timeout=60)
        for sig, handler in old.items():
            signal.signal(sig, handler)


def header(pack, name, root):
    return packspec.header_line(pack, name, pack["suite"][name]["parser"], rigpacks.tree_sha(root))


def _one(pack, name, root, leaf, image, owner, cmd, overlay_key, subdir):
    import slotenv
    suite = pack["suite"][name]
    container = "rigsuite-%s-%s-%d" % (pack["name"], name, os.getpid())
    argv = docker_argv(pack, name, root, leaf, image, owner, cmd, container, overlay_key, subdir)
    ticket = slotenv.heavy_acquire("rigsuite:%s:%s" % (pack["name"], name), mode=suite["heavy"])
    try:
        return run_container(argv, container, suite["timeout_s"])
    finally:
        slotenv.heavy_release(ticket)


def run_suite(root, pack_name, name, arg="", decl_root=None, overlay_key="", subdir="", validating=False):
    """(rc, text) of `name` of the pack on the tree at `root`. Raises Refused when it cannot start. `decl_root`: where `.freellm/suites`
    is read (the base the rig trusts; default the tree). `overlay_key`: a room tree's key, whose generated directories live in volumes."""
    pack = packspec.pack_named(pack_name)
    if pack is None or pack["runner"]:
        raise Refused("%r is not a declarative pack of this host" % pack_name)
    return run_pack_suite(pack, root, name, arg, decl_root, overlay_key, subdir, validating)


def fixture_view(pack):
    """A built-in pack's `[fixture] cmd` as a declarative pack of one suite, `unit`: what validation runs on its fixtures, in its image, with
    the declarative defaults (no network, the tree read-only, no capabilities, 2 GB) - the built-in runners themselves are not run."""
    suite = dict(packspec.SUITE_DEFAULTS, cmd=pack["fixture"]["cmd"], timeout_s=600)
    run = dict(pack["run"], network="none", limits=pack["run"]["limits"] or {"memory": 2048, "swap": 2048, "cpus": 2, "pids": 1024})
    return dict(pack, runner="", suite={"unit": suite}, run=run, deps={}, fixture=dict(pack["fixture"], red_suite="unit"))


# `prepare_from` (a pack's param, `.freellm/suites`: go127.prepare_from: node22@frontend:build): a built-in node pack's suite in a sub-folder,
# run before any suite of the pack that names it - a Wails app's `//go:embed all:frontend/dist` needs dist even to vet (design 2.6).
PREPARE = re.compile(r"^(?P<pack>[a-z][a-z0-9]{1,15})@(?P<dir>[a-z0-9][a-z0-9_-]{0,31}):(?P<suite>build)$")
PREPARE_INPUTS = ["package.json", "package-lock.json", "index.html", "*.config.*", "tsconfig*.json", "src/**", "public/**", "wailsjs/**"]
PREPARE_MADE = ("node_modules", "dist")              # what the step writes in the folder: in place in a slot, volumes of a room tree's key


def prepare_view(node_pack, suite):
    """The node pack's `suite` as a one-suite declarative view the executor runs in the project's sub-folder: the folder's dependencies
    (`npm ci` from its lock, `npm install` without one: the one step here that reaches the network), then the node runner's own command for
    the suite (packspec.BUILTIN_SUITES: build is `npm run build`), as the tree's owner, with the node runner's env (packnode.NODE_ENV)."""
    import packnode                                  # the node runner (it imports this file: imported here, when a step needs it)
    _verb, script = packspec.builtin_suite(node_pack, suite)
    step = dict(packspec.SUITE_DEFAULTS, cmd="%s && npm run %s" % (packnode.INSTALL, shlex.quote(script)), writes=True, network="bridge",
                heavy="x", timeout_s=1200, inputs=list(PREPARE_INPUTS))
    env = dict(pair.split("=", 1) for pair in packnode.NODE_ENV)
    return dict(node_pack, runner="", suite={"prepare": step}, deps={"overlay": list(PREPARE_MADE)},
                run={"network": "none", "limits": {"memory": 3072, "swap": 3072, "cpus": 2, "pids": 4096}, "env": env, "params": {}, "cap_add": []})


def prepare(spec, root, leaf, owner, overlay_key=""):
    """(exit code, output, [folder/dist ...]) of a `prepare_from` step on the tree; the exit code is None when its stamp says the folder's
    inputs did not change since its last green run (and what it made is still there). Refused when the value is not a built-in node pack's
    build in a real folder of the project."""
    found = PREPARE.fullmatch(spec or "")
    node = packspec.pack_named(found.group("pack")) if found else None
    if node is None or node["runner"] != "builtin:node":
        raise Refused("prepare_from %r: the build of a built-in node pack in a folder of the project (node22@frontend:build)" % spec)
    folder = found.group("dir")
    path = os.path.join(root, folder)
    if os.path.islink(path) or not os.path.isdir(path) or not os.path.realpath(path).startswith(os.path.realpath(root) + os.sep):
        raise Refused("prepare_from: @%s is not a directory of the project" % folder)
    view, made = prepare_view(node, found.group("suite")), ["%s/dist" % folder]
    if fresh(path, view, "prepare", overlay_key):
        return None, "", made
    image = rigpacks.ensure(node["name"], log=lambda text: print("rigpacks: " + text, file=sys.stderr))
    rc, out = _one(view, "prepare", root, leaf, image, owner, view["suite"]["prepare"]["cmd"], overlay_key, folder)
    if rc == 0:
        mark(path, view, "prepare", overlay_key)
    return rc, out, made


def run_pack_suite(pack, root, name, arg="", decl_root=None, overlay_key="", subdir="", validating=False):
    """run_suite on a pack already read (a built-in pack's fixture_view among them)."""
    pack_name = pack["name"]
    order = suite_order(pack, name)
    params, problems = packspec.parse_suites(packspec.declaration(decl_root or root, "suites"), pack)
    if problems:
        raise Refused(".freellm/suites: " + "; ".join(problems))
    if subdir and (not packspec.DIR_RE.fullmatch(subdir) or not os.path.isdir(os.path.join(root, subdir))):
        raise Refused("@%s is not a directory of the project" % subdir)
    cmds = {suite: fill(pack, suite, arg if suite == name else "", params) for suite in order}
    if not validating:
        record = validated(pack)
        if record is None:
            ok, why = validate(pack_name)
            if not ok:
                raise Refused("the pack %s is not validated: %s" % (pack_name, why))
    if _memory_mb() < HEAVY_FLOOR_MB:
        raise Refused("host memory low: %d MB available, need %d MB" % (_memory_mb(), HEAVY_FLOOR_MB))
    image = rigpacks.ensure(pack_name, log=lambda text: print("rigpacks: " + text, file=sys.stderr))
    info = os.stat(root)
    owner, leaf = (info.st_uid, info.st_gid), os.path.basename(os.path.normpath(root))
    base = os.path.join(root, subdir) if subdir else root
    lines = [header(pack, name, root)]
    if params.get("prepare_from"):
        rc, out, made = prepare(params["prepare_from"], root, leaf, owner, overlay_key)
        if rc is not None:
            lines.append("rig: %s ran first (exit %d)" % (params["prepare_from"], rc))
            if rc != 0:
                lines += ["rig: %s needs %s, which failed - its output:" % (name, params["prepare_from"]), out.rstrip()]
                return rc, "\n".join(lines) + "\n"
        pack = dict(pack, deps=dict(pack["deps"], read_only=made))      # what it made, read-only in every suite of the pack
    for suite in order[:-1]:
        if fresh(base, pack, suite, overlay_key):
            continue
        started = time.time()
        rc, out = _one(pack, suite, root, leaf, image, owner, cmds[suite], overlay_key, subdir)
        lines.append("rig: %s ran first (exit %d, %.0f s)" % (suite, rc, time.time() - started))
        if rc != 0:
            lines += ["rig: %s needs %s, which failed - its output:" % (name, suite), out.rstrip()]
            return rc, "\n".join(lines) + "\n"
        mark(base, pack, suite, overlay_key)
    rc, out = _one(pack, name, root, leaf, image, owner, cmds[name], overlay_key, subdir)
    if rc == 0 and pack["suite"][name]["inputs"]:
        mark(base, pack, name, overlay_key)
    return rc, "\n".join(lines) + "\n" + out


# ---- validation ---------------------------------------------------------------------------------------------------------------------

def record_path(name):
    return os.path.join(STATE, "validated", "%s.json" % name)


def validated(pack):
    """The passing record of THIS manifest (its md5) and image tag, or None."""
    try:
        with open(record_path(pack["name"]), encoding="utf-8") as handle:
            got = json.load(handle)
    except (OSError, ValueError):
        return None
    return got if got.get("ok") and got.get("md5") == pack["md5"] and got.get("tag") == packspec.tag(pack) else None


def _min_free_gb():
    try:
        import rigconf
        return max(1, int(rigconf.get("DISK_GC_MIN_FREE_GB") or DEFAULT_MIN_FREE_GB))
    except Exception:  # noqa: BLE001 - no rigconf, or a nonsense value: the default floor
        return DEFAULT_MIN_FREE_GB


def space_need_gb(pack):
    return (pack["budget_mb"] + sum(int(v.get("cap_mb", 0)) for v in pack["deps"].get("volumes") or [])) / 1024.0


def space_ok(pack, free_gb=None, floor=None):
    free = shutil.disk_usage("/").free / 1e9 if free_gb is None else free_gb
    floor = _min_free_gb() if floor is None else floor
    return free - space_need_gb(pack) >= floor, free


def _image_mb(image):
    got = _docker("image", "inspect", "-f", "{{.Size}}", image)
    try:
        return int(got.stdout.strip()) // (1024 * 1024)
    except ValueError:
        return -1


def _fixture_copy(pack, which, owner, work):
    target = os.path.join(work, "%s-%d" % (which, owner[0]), "fixture")
    shutil.copytree(os.path.join(pack["dir"], which), target)
    for folder, dirs, files in os.walk(os.path.dirname(target)):
        for entry in [folder] + [os.path.join(folder, n) for n in dirs + files]:
            os.chown(entry, *owner)
    return target


def fixture_runs(pack, work, run=None):
    """[(owner, suite, rc, ok, why)] of every suite on fixture/ as root and as uid 10001, then the red suite on fixture-red/. A suite is
    ok green (advisory ones are only reported); the red one is ok when it is red AND names the test the manifest says must fail."""
    run = run or (lambda root, suite: run_pack_suite(pack, root, suite, validating=True))
    out = []
    for owner in ((0, 0), (ROOM_UID, ROOM_UID)):
        root = _fixture_copy(pack, "fixture", owner, work)
        for suite in sorted(pack["suite"], key=lambda s: (bool(pack["suite"][s]["after"]), s)):
            rc, text = run(root, suite)
            ok = rc == 0 or pack["suite"][suite]["advisory"]
            out.append((owner[0], suite, rc, ok, "" if rc == 0 else text.strip().splitlines()[-1][:200] if text.strip() else "no output"))
    red = pack["fixture"].get("red_suite", "unit")
    root = _fixture_copy(pack, "fixture-red", (ROOM_UID, ROOM_UID), work)
    rc, text = run(root, red)
    named = str(pack["fixture"].get("red_fails", "")) in text
    out.append((ROOM_UID, red + " (fixture-red)", rc, rc != 0 and named,
                "" if rc != 0 and named else "the red fixture was %s" % ("green" if rc == 0 else "red without naming its failing test")))
    return out


def notify(text, pack_name):
    try:
        subprocess.run([sys.executable, RIG_NOTIFY, "--severity", "warning", "--category", "infra", "--source", "rigpacks",
                        "--kind", "rigpack-validate-%s" % pack_name, text], timeout=120)
    except (OSError, subprocess.SubprocessError):
        pass


def write_record(pack, ok, why, **extra):
    path = record_path(pack["name"])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    body = dict({"pack": pack["name"], "md5": pack["md5"], "tag": packspec.tag(pack), "ok": ok, "why": why, "at": int(time.time())}, **extra)
    fs.write_json(path, body, indent=1, sort_keys=True)
    return body


def validate(pack_name, notify_fail=True, gc=True):
    """(ok, why): may this pack run here? Recorded either way; a failure is said once to rig-notify. A built-in pack is lint and its image;
    one that carries a `[fixture]` is held to what a declarative pack is (space, size, its fixture green as both owners, red named).
    The sandbox (packsandbox.py: a candidate made from a template) passes notify_fail=False - its result goes to the panel, not to a
    notice - and gc=False: the disk GC reads the INSTALLED packs, and a sandbox's environment names only its candidate."""
    pack = packspec.pack_named(pack_name) or packspec.read_pack(os.path.join(packspec.packs_dir(), pack_name))

    def fail(why, **extra):
        if pack and not pack.get("broken"):
            write_record(pack, False, why, **extra)
        if notify_fail:
            notify("The toolchain pack %s is not allowed to run on the app host: %s" % (pack_name, why), pack_name)
        _say("rigpacks: %s NOT validated: %s" % (pack_name, why))
        return False, why
    problems = packspec.lint(pack)
    if problems:
        return fail("lint: " + "; ".join(problems))
    if pack["runner"] and not pack["fixture"]:
        rigpacks.ensure(pack_name)
        write_record(pack, True, "built-in pack: lint and image")
        return True, ""
    ok, free = space_ok(pack)
    if not ok and gc:
        _say("rigpacks: %.1f GB free is short for %s (%.1f GB with its caches): rig-apphost-gc --deep first" % (free, pack_name, space_need_gb(pack)))
        subprocess.run([APPHOST_GC, "--deep"], timeout=1800)
        ok, free = space_ok(pack)
    if not ok:
        return fail("%.1f GB free, the pack needs %.1f GB and %d GB must stay free" % (free, space_need_gb(pack), _min_free_gb()))
    try:
        image = rigpacks.ensure(pack_name, log=_say)
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        return fail("the image did not build: %s" % error)
    size = _image_mb(image)
    if size > pack["budget_mb"]:
        _docker("rmi", image)
        return fail("the image is %d MB, over its budget of %d MB (removed)" % (size, pack["budget_mb"]), size_mb=size)
    work = os.path.join(STATE, "validate", "%s-%d" % (pack_name, os.getpid()))
    try:
        runs = fixture_runs(fixture_view(pack) if pack["runner"] else pack, work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    rows = [{"uid": uid, "suite": suite, "exit": rc, "ok": good, "why": why} for uid, suite, rc, good, why in runs]
    bad = [r for r in rows if not r["ok"]]
    if bad:
        return fail("; ".join("%s as uid %d: exit %d (%s)" % (r["suite"], r["uid"], r["exit"], r["why"]) for r in bad), size_mb=size, runs=rows)
    write_record(pack, True, "", size_mb=size, runs=rows)
    _say("rigpacks: %s validated (%s, %d MB, %d fixture runs)" % (pack_name, image, size, len(rows)))
    return True, ""


def main(argv):
    """`run`, `validate`, `validated` (rigpacks.py hands these three over)."""
    verb, rest = argv[0], argv[1:]
    try:
        if verb == "validate":
            return 0 if validate(rest[0])[0] else 1
        if verb == "validated":
            pack = packspec.pack_named(rest[0])
            record = validated(pack) if pack else None
            print(json.dumps(record or {"pack": rest[0], "ok": False}, indent=1, sort_keys=True))
            return 0 if record else 1
        opts = {"--arg": "", "--dir": "", "--decl": None, "--overlay-key": ""}
        words = list(rest[3:])
        while words:
            flag = words.pop(0)
            if flag not in opts or not words:
                raise Refused("run <tree> <pack> <suite> [--arg A] [--dir D] [--decl DIR] [--overlay-key K]")
            opts[flag] = words.pop(0)
        rc, text = run_suite(rest[0], rest[1], rest[2], arg=opts["--arg"], decl_root=opts["--decl"], overlay_key=opts["--overlay-key"],
                             subdir=opts["--dir"])
        sys.stdout.write(text)
        return rc
    except Refused as why:
        print("DENIED: %s" % why)
        return 2
    except IndexError:
        print(__doc__, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
