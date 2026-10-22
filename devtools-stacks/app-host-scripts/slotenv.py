#!/usr/bin/env python3
"""slotenv.py — the one mechanism behind `proj-test` (VM 105) and `rig-test-env` (LXC 109), and the
node_modules cache `sk-run`'s own `npm`/`install` verbs use for a `--in=<key>` component call.

Design: docs/research/2026-09-30-test-slots.md. Read that first; this docstring only orients the code.

A SLOT is `(project, key)`. `key` is a room cid, a task id, or an agent name — the same idea `sk-run`
already uses as `--in=<key>` / `WT_KEY` for PHP apps, generalised to every project type. A slot owns its
own checkout, node_modules (unless served from the shared cache), build output, port and container
names. Everything else — uv/npm cache, Playwright browsers and images, node_modules keyed by lockfile
hash — is shared and safe under concurrent access.

Standard library only, on purpose: this file is copied byte-for-byte to two hosts (105, 109) and
imported the same way from both; a third-party dependency would have to be installed twice and kept in
step by hand.

CLI (also used as `python3 slotenv.py <subcommand> ...` from bash, e.g. sk-run):
  slotenv.py slot-name <project> <key>
  slotenv.py create <project> <key> [--branch REF] [--worktree PATH]   # --worktree wraps, never copies
  slotenv.py load <project> <key> --from-bundle                        # git bundle/tar on stdin
  slotenv.py reset <project> <key> [--full]
  slotenv.py remove <project> <key>                  # delete one slot and everything registered for it
  slotenv.py gc [--days N] [--dry-run]               # idle past the TTL, then least recently used past the cap
  slotenv.py usage [--json]                          # what the slots take against the cap
  slotenv.py reset-all [--yes]
  slotenv.py status [--json]
  slotenv.py port alloc <project> <key>
  slotenv.py port release <project> <key>
  slotenv.py cache nm-get <lockfile>                 # prints a cache dir path, or nothing (miss)
  slotenv.py cache nm-put <node_modules_dir> <lockfile>
  slotenv.py cache playwright-image <project_dir>    # prints the image tag to use, pulling if needed
  slotenv.py deps get <kind> <lockfile> [toolchain]            # a verified keyed entry (node_modules | composer), or nothing
  slotenv.py deps begin <kind> <lockfile> [toolchain]          # room made (free space + LRU cap), prints a temp dir to fill
  slotenv.py deps commit <kind> <lockfile> <toolchain|-> <tmp> # first writer wins, atomic; prints the entry
  slotenv.py deps abort <tmp>                                  # drop a temp dir begin made
  slotenv.py deps gc [--dry-run]                               # the LRU cap on its own
  slotenv.py heavy acquire <label> [--mode s|x] [--timeout SECONDS]     # prints a ticket id
  slotenv.py heavy release <ticket>
  slotenv.py lock <project> <key> -- <command...>    # run command under the slot's own flock
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import uuid

_HERE = os.path.dirname(os.path.abspath(__file__))
_CHECKOUT_LIBS = os.path.join(_HERE, "..", "host-scripts")      # in a checkout rigconf is in host-scripts/, ahead of any older copy a host carries; on a host there is no such directory
if os.path.isdir(_CHECKOUT_LIBS) and _CHECKOUT_LIBS not in sys.path:
    sys.path.insert(0, _CHECKOUT_LIBS)
if _HERE not in sys.path:
    sys.path.append(_HERE)          # on a host rigconf (and the envfile it reads with) sit beside this file, in /usr/local/lib
import rigconf  # noqa: E402 - /etc/rig.conf's one reader, and `first_set`, the rig's one rule for an empty setting

# --------------------------------------------------------------------------------------------------
# Configuration. Same shape as /etc/rig.conf: a plain shell-assignment file, read by both bash and
# python, and an environment variable of the same name always wins over the file (rig.conf's own rule).
CONF_PATH = os.environ.get("SLOTENV_CONF", "/etc/slotenv.conf")

_DEFAULTS = {
    "SLOTENV_ROOT": "/var/lib/rig-slots",
    "SLOTENV_CACHE": "/var/lib/rig-cache",
    "SLOTENV_HEAVY_JOBS": "2",
    # Shared with sk-run's own HEAVY_LOCK on the app host: a heavy slotenv job also takes this file, in
    # the same shared/exclusive mode sk-run uses, so the two can never both hold the host at once. On a
    # host with no sk-run (109) this is just slotenv's own lock, nothing else ever opens it.
    "SLOTENV_SKRUN_HEAVY_LOCK": "/var/lock/sk-heavy.lock",
    "SLOTENV_PORT_LOW": "20000",
    "SLOTENV_PORT_HIGH": "20999",
    # Where the rig's own package lives on a host that has it: the TTL and the cap below are owner settings
    # (`tests.slot_ttl_hours`, `tests.slots_max_gb`) when `rigcore.common.settings` can be imported from here.
    "SLOTENV_RIGCORE": "/usr/local/lib/free-llm",
    # What the keyed dependency caches (node_modules, composer vendor) may take together, least recently used
    # out first, and the free space that must remain on their disk before one more is written. VM 105's root
    # disk is ext4 with a few GB free: an uncapped cache is how a test run fills it.
    "SLOTENV_DEP_CACHE_GB": "3",
    "SLOTENV_DEP_MIN_FREE_GB": "2",
    "SLOTENV_LOCK_TIMEOUT": "900",
    "SLOTENV_QUEUE_TIMEOUT": "900",
}


def _read_conf_file(path):
    out = {}
    try:
        with open(path) as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                m = re.match(r'^([A-Z_]+)=(.*)$', line)
                if not m:
                    continue
                key, val = m.group(1), m.group(2)
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                    val = val[1:-1]
                out[key] = val
    except OSError:
        pass
    return out


def conf(name):
    """One slotenv setting: the environment, then /etc/slotenv.conf, then the default. An empty value is unset (`rigconf.first_set`, the rig's one rule): it used to
    win here, so `SLOTENV_ROOT=` named the slot root "" while every other reader of a rig setting fell through to the default."""
    return rigconf.first_set(os.environ.get(name), _read_conf_file(CONF_PATH).get(name), _DEFAULTS[name])


def slots_root():
    return conf("SLOTENV_ROOT")


def cache_root():
    return conf("SLOTENV_CACHE")


def heavy_jobs():
    return max(1, int(conf("SLOTENV_HEAVY_JOBS")))


# What an idle slot costs is measured: 88 slots left by one day of test runs were 20 GB and filled a 69 GB root disk
# (2026-10-04, every room call on the host failed with ENOSPC). These are the values used when the registry is not
# importable; the registry's default for each key is the same number.
SLOT_TTL_HOURS = 2
SLOTS_MAX_GB = 8
MIN_FREE_GB = 10


# The same two limits as keys of /etc/rig.conf for a host with no settings registry (VM 105 has none): documented in
# rig.conf.example, an environment variable of the same name wins over the file.
_RIG_CONF_KEYS = {"tests.slot_ttl_hours": "SLOT_IDLE_HOURS", "tests.slots_max_gb": "SLOTS_MAX_GB",
                  "tests.e2e_seats": "E2E_SEATS"}


def _rig_conf_number(key, fallback):
    name = _RIG_CONF_KEYS.get(key)
    if not name:
        return fallback
    try:
        raw = rigconf.get(name)     # /etc/rig.conf, environment first
    except Exception:  # noqa: BLE001 - the file is unreadable: the constant
        return fallback
    try:
        value = int(raw)
    except ValueError:
        return fallback
    return value if value >= 1 else fallback


def setting(key, fallback):
    """`key` from the settings registry when it can be imported here, else the rig.conf key of the same meaning,
    else `fallback`: slotenv is copied to hosts that have no rigcore, and a registry that does not know the key yet
    (an older rigcore) is the same case."""
    rigcore = conf("SLOTENV_RIGCORE")
    if rigcore and os.path.isdir(rigcore) and rigcore not in sys.path:
        sys.path.append(rigcore)
    try:
        from rigcore.common import settings
        return settings.get(key)
    except Exception:  # noqa: BLE001 - no package, no key, no store: rig.conf, then the constant
        return _rig_conf_number(key, fallback)


E2E_SEATS = 2   # e2e suites that may run at once on the host (a run is a browser plus a build: memory over-committed hosts reset)


def e2e_seats():
    return setting("tests.e2e_seats", E2E_SEATS)


class E2eSeat:
    """One of N flock seats; the kernel frees it when the holder dies, however it dies."""
    def __init__(self, fd, index):
        self.fd = fd
        self.index = index

    def release(self):
        if self.fd is not None:
            os.close(self.fd)   # closing drops the flock
            self.fd = None


def e2e_seat_acquire(on_wait=None, poll=5, seats=None):
    """Take a free e2e seat, waiting (`poll` s between tries) while all are busy. `on_wait(busy)` is called once."""
    n = max(1, int(seats if seats is not None else e2e_seats()))
    d = _heavy_dir()
    told = False
    while True:
        for i in range(n):
            fd = _try_lock_path(os.path.join(d, "e2e-seat-%d.lock" % i))
            if fd is not None:
                return E2eSeat(fd, i)
        if not told and on_wait:
            on_wait(n)
            told = True
        time.sleep(poll)


def slot_limits():
    """(TTL in hours, cap in GB) in force."""
    return setting("tests.slot_ttl_hours", SLOT_TTL_HOURS), setting("tests.slots_max_gb", SLOTS_MAX_GB)


def lock_timeout():
    return int(conf("SLOTENV_LOCK_TIMEOUT"))


def queue_timeout():
    return int(conf("SLOTENV_QUEUE_TIMEOUT"))


# --------------------------------------------------------------------------------------------------
# Slot naming and paths.

_NAME_BAD = re.compile(r"[^a-zA-Z0-9._-]")


def _sanitize(part):
    part = _NAME_BAD.sub("-", part)
    part = part.strip("-.")
    if part in ("", ".", ".."):
        raise ValueError("empty or unsafe slot name component: %r" % (part,))
    return part[:64]


def slot_name(project, key):
    return "%s__%s" % (_sanitize(project), _sanitize(key))


def slot_dir(project, key):
    return os.path.join(slots_root(), slot_name(project, key))


def slot_meta_path(project, key):
    return os.path.join(slot_dir(project, key), ".slotenv-meta.json")


def slot_lock_path(project, key):
    lockdir = os.path.join(slots_root(), ".locks")
    _ensure_dir(lockdir)
    return os.path.join(lockdir, slot_name(project, key) + ".lock")


def _ensure_dir(path, mode=0o700):
    os.makedirs(path, exist_ok=True)
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _now():
    return int(time.time())


def read_meta(project, key):
    try:
        with open(slot_meta_path(project, key)) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def write_meta(project, key, **fields):
    path = slot_meta_path(project, key)
    meta = read_meta(project, key)
    meta.update(fields)
    meta["project"] = project
    meta["key"] = key
    meta["last_used"] = _now()
    meta.setdefault("created", meta["last_used"])
    tmp = path + ".tmp-%d" % os.getpid()
    with open(tmp, "w") as fh:
        json.dump(meta, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)
    return meta


# --------------------------------------------------------------------------------------------------
# Per-slot flock: one job per slot at a time. A second caller either waits (bounded) or is told plainly
# who it is waiting for.

@contextlib.contextmanager
def slot_lock(project, key, timeout=None, why=""):
    timeout = lock_timeout() if timeout is None else timeout
    path = slot_lock_path(project, key)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    deadline = time.time() + timeout
    acquired = False
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except BlockingIOError:
                if time.time() >= deadline:
                    raise TimeoutError(
                        "busy, waiting for slot %s%s (timeout after %ss)"
                        % (slot_name(project, key), " (%s)" % why if why else "", timeout)
                    )
                time.sleep(1)
        yield
    finally:
        if acquired:
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


# --------------------------------------------------------------------------------------------------
# Heavy-job semaphore: N lock files, first free one taken; a FIFO ticket file when all N are busy, so
# "who is next" is answered honestly instead of a stampede on the lock files. On the app host this also
# takes sk-run's own HEAVY_LOCK, in the same shared/exclusive mode, so a slotenv build and an sk-run
# `npm build` (heavy_guard -x) can never both hold the host — one mechanism, not two.

def _heavy_dir():
    d = os.path.join(slots_root(), ".heavy")
    _ensure_dir(d)
    return d


def _queue_dir():
    d = os.path.join(_heavy_dir(), "queue")
    _ensure_dir(d)
    return d


class HeavyTicket:
    def __init__(self, ticket_id, slot_fd, slot_index, skrun_fd):
        self.id = ticket_id
        self._slot_fd = slot_fd
        self._slot_index = slot_index
        self._skrun_fd = skrun_fd

    def release(self):
        if self._skrun_fd is not None:
            try:
                fcntl.flock(self._skrun_fd, fcntl.LOCK_UN)
            finally:
                os.close(self._skrun_fd)
            self._skrun_fd = None
        if self._slot_fd is not None:
            fcntl.flock(self._slot_fd, fcntl.LOCK_UN)
            os.close(self._slot_fd)
            self._slot_fd = None


def heavy_acquire(label, mode="s", timeout=None, on_wait=None):
    """mode: 's' (shared / test suites, several fine) or 'x' (exclusive / builds), matching sk-run's
    heavy_guard(-s|-x). Returns a HeavyTicket; call .release() (or use heavy_release()) when done."""
    timeout = queue_timeout() if timeout is None else timeout
    n = heavy_jobs()
    deadline = time.time() + timeout
    # The label names a file (the ticket): a project path such as components/pie-js carries a "/" that
    # would turn the ticket into a path under a directory that does not exist.
    label = label.replace("/", "__")
    ticket_id = "%s-%d-%s" % (label, os.getpid(), uuid.uuid4().hex[:8])
    ticket_path = os.path.join(_queue_dir(), ticket_id)
    with open(ticket_path, "w") as fh:
        fh.write("%d %s %s\n" % (_now(), label, mode))
    try:
        announced = False
        while True:
            for i in range(n):
                path = os.path.join(_heavy_dir(), "heavy.%d.lock" % i)
                fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    os.close(fd)
                    continue
                # Got a slot ticket among N. Also take sk-run's own heavy lock, same mode, so the two
                # tools contend for the identical resource rather than two separate ones.
                skrun_fd = None
                skrun_path = conf("SLOTENV_SKRUN_HEAVY_LOCK")
                try:
                    skrun_fd = os.open(skrun_path, os.O_CREAT | os.O_RDWR, 0o600)
                    flag = fcntl.LOCK_SH if mode == "s" else fcntl.LOCK_EX
                    remaining = max(1, int(deadline - time.time()))
                    _flock_with_timeout(skrun_fd, flag, remaining)
                except (OSError, TimeoutError):
                    if skrun_fd is not None:
                        os.close(skrun_fd)
                    skrun_fd = None  # host has no sk-run, or its lock is held past our deadline: proceed
                    # on slotenv's own semaphore alone rather than deadlock two tools against each other.
                try:
                    os.remove(ticket_path)
                except OSError:
                    pass
                return HeavyTicket(ticket_id, fd, i, skrun_fd)
            if time.time() >= deadline:
                try:
                    os.remove(ticket_path)
                except OSError:
                    pass
                raise TimeoutError(
                    "busy, waiting for a heavy-job slot (%d in use) - timeout after %ss" % (n, timeout)
                )
            if not announced:
                print("busy, waiting for a heavy-job slot (%d/%d in use)" % (n, n), file=sys.stderr)
                announced = True
            time.sleep(2)
    except BaseException:
        try:
            os.remove(ticket_path)
        except OSError:
            pass
        raise


def _flock_with_timeout(fd, flag, timeout):
    deadline = time.time() + timeout
    while True:
        try:
            fcntl.flock(fd, flag | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.time() >= deadline:
                raise TimeoutError("lock not acquired within %ss" % timeout)
            time.sleep(1)


def heavy_release(ticket):
    ticket.release()


def queue_status():
    out = []
    qdir = _queue_dir()
    for name in sorted(os.listdir(qdir)) if os.path.isdir(qdir) else []:
        try:
            with open(os.path.join(qdir, name)) as fh:
                ts, label, mode = fh.read().split(None, 2)
            out.append({"ticket": name, "since": int(ts), "label": label, "mode": mode.strip()})
        except (OSError, ValueError):
            continue
    return out


def heavy_busy_count():
    busy = 0
    for i in range(heavy_jobs()):
        path = os.path.join(_heavy_dir(), "heavy.%d.lock" % i)
        if not os.path.exists(path):
            continue
        fd = os.open(path, os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(fd, fcntl.LOCK_UN)
        except BlockingIOError:
            busy += 1
        finally:
            os.close(fd)
    return busy


# --------------------------------------------------------------------------------------------------
# node_modules cache, keyed by lockfile hash. A hit is served by `cp -a --reflink=auto` (copy-on-write
# where the filesystem supports it, a plain recursive copy otherwise) — deliberately never a hardlink,
# so a test that writes inside node_modules cannot mutate another slot's copy or the cache entry.

def _lockfile_hash(lockfile_path):
    h = hashlib.sha256()
    with open(lockfile_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# One layout for every language: <cache>/<kind>/<key>/ holding the dependency directory itself and a `.complete`
# marker whose lines are `<lockfile sha256>`, `<bytes>`, `<created>`. The key is the lockfile's hash, and for a
# kind whose content depends on the runtime (composer: extensions, php version) the toolchain's NAME too - never a
# rig-built image tag, which would change the key whenever the rig rebuilt an image for an unrelated reason.
DEP_KINDS = ("node_modules", "composer")
DEP_BUSY_S = 2400           # sk-run kills a call at 1800 s: an entry read inside that window may be mounted into a running container
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def dep_key(kind, lockfile, toolchain=""):
    """(lockfile sha256, directory name) of the entry `lockfile` asks for."""
    if kind not in DEP_KINDS:
        raise ValueError("unknown dependency kind %r (want one of %s)" % (kind, ", ".join(DEP_KINDS)))
    sha = _lockfile_hash(lockfile)
    if kind == "composer":
        if not toolchain or toolchain == "-":
            raise ValueError("a composer entry is keyed by its toolchain's name as well as the lock")
        return sha, "%s-%s" % (sha, _sanitize(toolchain))
    return sha, sha


def _dep_dir(kind, key):
    return os.path.join(cache_root(), kind, key)


def _marker(d):
    try:
        with open(os.path.join(d, ".complete")) as fh:
            return fh.read().split("\n")
    except OSError:
        return None


def _dep_complete(d, kind, sha):
    """Complete AND for this lock: the marker names the lockfile it was installed from. An entry from before the
    marker carried the hash (a bare timestamp) is trusted for node_modules only, whose directory name is the hash."""
    lines = _marker(d)
    if not lines:
        return False
    first = lines[0].strip()
    if _HEX64.match(first):
        return first == sha
    return kind == "node_modules" and first.isdigit()


def dep_cache_get(kind, lockfile, toolchain=""):
    """The entry's directory, or None on a miss (absent, half-written, or recorded for another lock). A hit is
    stamped as used now: that is what the LRU cap reads."""
    sha, key = dep_key(kind, lockfile, toolchain)
    d = _dep_dir(kind, key)
    if not (os.path.isdir(d) and _dep_complete(d, kind, sha)):
        return None
    with contextlib.suppress(OSError):
        os.utime(os.path.join(d, ".complete"))
    return d


def dep_make_room():
    """Before each put: refuse when the disk is short, and evict the least recently used entries past the cap."""
    ensure_free_space(min_gb=float(conf("SLOTENV_DEP_MIN_FREE_GB")), path=cache_root())
    dep_cache_gc()


def dep_cache_begin(kind, lockfile, toolchain=""):
    """A fresh temp directory beside where the entry will live (same filesystem: the commit is one rename)."""
    _sha, key = dep_key(kind, lockfile, toolchain)
    dep_make_room()
    tmp = "%s.tmp-%d-%s" % (_dep_dir(kind, key), os.getpid(), uuid.uuid4().hex[:6])
    _ensure_dir(os.path.dirname(tmp), 0o755)
    os.makedirs(tmp, mode=0o755)
    return tmp


def dep_cache_commit(kind, lockfile, toolchain, tmp):
    """Publish `tmp` as the entry. First writer wins: an entry that is already complete stays, ours is dropped
    (the same lock and toolchain is equivalent content). Never overwrites, never leaves a half-written entry."""
    sha, key = dep_key(kind, lockfile, toolchain)
    d = _dep_dir(kind, key)
    if _dep_complete(d, kind, sha):
        shutil.rmtree(tmp, ignore_errors=True)
        return d
    with open(os.path.join(tmp, ".complete"), "w") as fh:
        fh.write("%s\n%d\n%d\n" % (sha, _dir_size(tmp), _now()))
    for _attempt in (1, 2):
        try:
            os.rename(tmp, d)
            return d
        except OSError:
            if _dep_complete(d, kind, sha):          # another writer got there between our look and the rename
                shutil.rmtree(tmp, ignore_errors=True)
                return d
            shutil.rmtree(d, ignore_errors=True)     # a leftover that is not complete: clear it, once
    shutil.rmtree(tmp, ignore_errors=True)
    raise RuntimeError("could not publish the %s entry %s" % (kind, key))


def dep_cache_abort(tmp):
    """Remove a temp directory `dep_cache_begin` made - and only that: nothing else under the cache is touched."""
    root = os.path.realpath(cache_root())
    real = os.path.realpath(tmp)
    if ".tmp-" not in os.path.basename(real) or os.path.dirname(os.path.dirname(real)) != root:
        raise ValueError("%s is not a temp entry under %s" % (tmp, root))
    shutil.rmtree(real, ignore_errors=True)


def dep_cache_entries():
    """Every complete entry: {path, label, used, bytes}."""
    out = []
    for kind in DEP_KINDS:
        base = os.path.join(cache_root(), kind)
        if not os.path.isdir(base):
            continue
        for name in os.listdir(base):
            d = os.path.join(base, name)
            marker = os.path.join(d, ".complete")
            if ".tmp-" in name or not os.path.exists(marker):
                continue
            lines = _marker(d) or []
            size = int(lines[1]) if len(lines) > 2 and lines[1].isdigit() else _dir_size(d)
            out.append({"path": d, "label": "%s/%s" % (kind, name), "used": os.path.getmtime(marker), "bytes": size})
    return out


def dep_cache_gc(max_gb=None, dry_run=False, now=None):
    """Temp directories a crashed install left (over an hour old), then the least recently used entries until the
    caches fit in the cap. An entry read in the last DEP_BUSY_S seconds stays: a container may be using it.
    Returns [(label, why)]."""
    cap = float(conf("SLOTENV_DEP_CACHE_GB")) if max_gb is None else max_gb
    now = _now() if now is None else now
    removed = []
    for kind in DEP_KINDS:
        base = os.path.join(cache_root(), kind)
        for name in os.listdir(base) if os.path.isdir(base) else ():
            if ".tmp-" in name and now - os.lstat(os.path.join(base, name)).st_mtime > 3600:
                removed.append(("%s/%s" % (kind, name), "unfinished install"))
                if not dry_run:
                    _rm_any(os.path.join(base, name))
    entries = sorted(dep_cache_entries(), key=lambda e: e["used"])        # least recently used first
    total = sum(e["bytes"] for e in entries)
    for e in entries:
        if total <= cap * 1e9:
            break
        if now - e["used"] < DEP_BUSY_S:
            continue
        removed.append((e["label"], "over the %s GB dependency-cache cap" % cap))
        total -= e["bytes"]
        if not dry_run:
            shutil.rmtree(e["path"], ignore_errors=True)
    return removed


def nm_cache_get(lockfile_path):
    """Returns the cache directory to copy from, or None on a miss. Caller does the copy (nm_cache_copy_in)."""
    return dep_cache_get("node_modules", lockfile_path)


def nm_cache_copy_in(cache_dir, dest_node_modules):
    if os.path.exists(dest_node_modules):
        shutil.rmtree(dest_node_modules)
    _cp_reflink(cache_dir, dest_node_modules, skip={".complete"})


def nm_cache_put(node_modules_dir, lockfile_path):
    """Publish a freshly-installed node_modules into the shared cache under its lockfile's hash. Never
    overwrites an existing complete entry (first writer wins; a same-lock install elsewhere is
    equivalent content by definition, so nothing is lost by skipping)."""
    existing = dep_cache_get("node_modules", lockfile_path)
    if existing:
        return existing
    tmp = dep_cache_begin("node_modules", lockfile_path)
    try:
        shutil.rmtree(tmp)
        _cp_reflink(node_modules_dir, tmp)
        return dep_cache_commit("node_modules", lockfile_path, "", tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _cp_reflink(src, dst, skip=frozenset()):
    _ensure_dir(os.path.dirname(dst) or ".", 0o755)
    rc = subprocess.run(
        ["cp", "-a", "--reflink=auto", src, dst],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    if rc.returncode != 0:
        raise RuntimeError("cp -a --reflink=auto %s -> %s failed: %s" % (src, dst, rc.stderr.decode(errors="replace")))
    for name in skip:
        p = os.path.join(dst, name)
        if os.path.exists(p):
            os.remove(p)


# --------------------------------------------------------------------------------------------------
# Playwright: one shared docker image per @playwright/test version, one shared browsers cache for any
# invocation that runs outside docker (uv/pip playwright, e.g. rig-test-env's tier 3).

def playwright_browsers_path():
    d = os.path.join(cache_root(), "playwright-browsers")
    _ensure_dir(d, 0o755)
    return d


def _playwright_version_from_lockfile(lockfile_path):
    """The resolved version, not the semver range: `^1.48.0` is not a docker tag. npm v3 lockfiles
    (lockfileVersion 2/3) key packages by path; older ones (v1) nest a `dependencies` tree."""
    with open(lockfile_path) as fh:
        lock = json.load(fh)
    packages = lock.get("packages")
    if isinstance(packages, dict):
        for path, entry in packages.items():
            if path.endswith("node_modules/@playwright/test") and isinstance(entry, dict) and entry.get("version"):
                return entry["version"]
    deps = lock.get("dependencies")
    if isinstance(deps, dict):
        stack = list(deps.items())
        while stack:
            name, entry = stack.pop()
            if name == "@playwright/test" and isinstance(entry, dict) and entry.get("version"):
                return entry["version"]
            for child_name, child in (entry.get("dependencies") or {}).items():
                stack.append((child_name, child))
    return None


def _playwright_version_from_package_json(package_json_path):
    with open(package_json_path) as fh:
        pj = json.load(fh)
    for field in ("devDependencies", "dependencies"):
        v = (pj.get(field) or {}).get("@playwright/test")
        if v:
            return re.sub(r"^[^0-9]*", "", v)
    return None


def playwright_image_for(project_dir_or_package_json):
    """Accepts either a project directory (preferred: reads the lockfile for the resolved version) or
    a direct package.json path (falls back to the declared range, for a tree with no lockfile yet)."""
    if os.path.isdir(project_dir_or_package_json):
        project_dir = project_dir_or_package_json
        package_json_path = os.path.join(project_dir, "package.json")
    else:
        package_json_path = project_dir_or_package_json
        project_dir = os.path.dirname(package_json_path)
    version = None
    for lockname in ("package-lock.json", "npm-shrinkwrap.json"):
        lockfile_path = os.path.join(project_dir, lockname)
        if os.path.exists(lockfile_path):
            version = _playwright_version_from_lockfile(lockfile_path)
            if version:
                break
    if not version:
        version = _playwright_version_from_package_json(package_json_path)
    if not version:
        raise RuntimeError("%s declares no @playwright/test dependency" % package_json_path)
    return "mcr.microsoft.com/playwright:v%s-jammy" % version


def ensure_playwright_image(project_dir_or_package_json, log=lambda s: None):
    tag = playwright_image_for(project_dir_or_package_json)
    check = subprocess.run(["docker", "image", "inspect", tag], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if check.returncode == 0:
        return tag
    lockdir = os.path.join(cache_root(), ".locks")
    _ensure_dir(lockdir)
    lock_path = os.path.join(lockdir, "playwright-image-pull.lock")
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        check = subprocess.run(["docker", "image", "inspect", tag], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if check.returncode == 0:
            return tag
        log("pulling %s (first use)" % tag)
        pulled = subprocess.run(["docker", "pull", tag], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if pulled.returncode != 0:
            raise RuntimeError("docker pull %s failed: %s" % (tag, pulled.stdout.decode(errors="replace")[-2000:]))
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    return tag


# --------------------------------------------------------------------------------------------------
# Ports. A fixed range, one file per allocation so `status` can list who holds what and `release` is
# just removing the file (still flocked, so alloc/free never race each other).

def _port_dir():
    d = os.path.join(slots_root(), ".ports")
    _ensure_dir(d)
    return d


def port_alloc(project, key):
    lo, hi = int(conf("SLOTENV_PORT_LOW")), int(conf("SLOTENV_PORT_HIGH"))
    pdir = _port_dir()
    lockpath = os.path.join(pdir, ".alloc.lock")
    fd = os.open(lockpath, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        name = slot_name(project, key)
        existing = os.path.join(pdir, name)
        if os.path.exists(existing):
            with open(existing) as fh:
                return int(fh.read().strip())
        taken = set()
        for fn in os.listdir(pdir):
            if fn.startswith("."):
                continue
            with open(os.path.join(pdir, fn)) as fh:
                try:
                    taken.add(int(fh.read().strip()))
                except ValueError:
                    pass
        for port in range(lo, hi + 1):
            if port in taken:
                continue
            if _port_free(port):
                with open(existing, "w") as fh:
                    fh.write(str(port))
                return port
        raise RuntimeError("no free port in %d-%d" % (lo, hi))
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def port_release(project, key):
    p = os.path.join(_port_dir(), slot_name(project, key))
    if os.path.exists(p):
        os.remove(p)


def _port_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


# --------------------------------------------------------------------------------------------------
# Lifecycle.

def create_from_worktree(project, key, worktree_path):
    """Wrap an existing worktree (a room's tree, or sk-run's own --in=<key> tree) as a slot instead of
    copying it — this is the seam sk-run's npm/e2e verbs use: the slot IS the tree already on disk."""
    d = slot_dir(project, key)
    _ensure_dir(os.path.dirname(d))
    if os.path.islink(d) or os.path.exists(d):
        if os.path.realpath(d) != os.path.realpath(worktree_path):
            raise RuntimeError("%s already names a different slot (%s)" % (d, os.path.realpath(d) if os.path.islink(d) else "a real directory"))
    else:
        os.symlink(os.path.abspath(worktree_path), d)
    write_meta(project, key, kind="worktree-link", source=os.path.abspath(worktree_path))
    return d


def working_branch(tree):
    """The project's base branch by the ONE rule - `freellm_base_branch` of sk-run-base.sh (`.freellm/branch`, the branch the main tree stands on,
    master, main), which is `rigcore.common.basebranch`'s rule in shell form. "" when it cannot be told (the library is not installed, `tree` is no
    repository): the caller says so and asks for `--branch`, it does not guess a branch name of one project for every project."""
    lib = os.path.join(os.environ.get("SK_LIB", "/usr/local/lib"), "sk-run-base.sh")
    try:
        got = subprocess.run(["bash", "-c", '. "$1" && freellm_base_branch "$2"', "base", lib, tree], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return got.stdout.strip() if got.returncode == 0 else ""


def create_from_branch(project, key, canonical_repo, branch):
    d = slot_dir(project, key)
    if os.path.exists(d) or os.path.islink(d):
        write_meta(project, key)
        return d
    _ensure_dir(os.path.dirname(d))
    subprocess.run(["git", "-C", canonical_repo, "fetch", "origin", branch], check=False,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # A branch that exists only on another remote (pie-js agents push to the /srv/git mirror, origin is
    # GitHub) has no local name to start from: start at HEAD, and sync_branch_slot - which every caller runs
    # next - points the slot at the branch's newest copy on any remote. 2026-10-12: three agents had to
    # create the slot with `--branch future` first.
    start = branch if _git_out(canonical_repo, "rev-parse", "--verify", "-q", "%s^{commit}" % branch) else "HEAD"
    got = subprocess.run(["git", "-C", canonical_repo, "worktree", "add", "-B", "slot/%s" % slot_name(project, key), d, start],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if got.returncode != 0:
        raise RuntimeError("git worktree add failed: %s" % got.stdout.decode(errors="replace"))
    # Locked: the canonical repo's .git is shared over NFS, and a `git worktree prune` run from the other
    # host (109 sees /var/lib/rig-slots as missing) or by another agent silently drops the registration of
    # a slot that lives on this host's local disk - measured 2026-09-30 on 105, `.git/worktrees/<slot>`
    # gone under a live slot. reset_slot(full) unlocks by removing with --force twice.
    subprocess.run(["git", "-C", canonical_repo, "worktree", "lock", "--reason", "slotenv slot", d],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    write_meta(project, key, kind="branch-worktree", canonical=canonical_repo, branch=branch)
    return d


def _git_out(repo, *args):
    got = subprocess.run(["git", "-C", repo] + list(args), stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True)
    return got.stdout.strip() if got.returncode == 0 else None


def sync_branch_slot(project, key, branch):
    """Point an existing branch-worktree slot at `branch`'s current tip and return the sha now checked out.
    create_from_branch only builds a slot once; without this a second `--branch B2` (or the same branch
    after it moved) silently tested the old checkout - the wrong code under a green result. The tip is
    the newest copy of <branch> on any of the canonical repo's remotes after a fresh fetch, unless the
    local branch is ahead of it (an unpushed room branch), and the plain local branch when no remote has
    it. Every remote, not only origin: pie-js's origin is GitHub while agents push to the /srv/git mirror,
    and on 2026-10-11 three runs tested a stale local copy of a branch the mirror had moved on from.
    Remote copies that have diverged are refused, naming both - guessing would test one of them under the
    other's name. The slot's worktree lock is left alone, and nothing here prunes."""
    meta = read_meta(project, key)
    real = os.path.realpath(slot_dir(project, key))
    canonical = meta.get("canonical")
    if meta.get("kind") != "branch-worktree" or not canonical:
        return _git_out(real, "rev-parse", "HEAD")  # a linked/loaded tree: the caller owns its content
    tips = {}
    for remote in (_git_out(canonical, "remote") or "").split():
        subprocess.run(["git", "-C", canonical, "fetch", "-q", remote,
                        "+refs/heads/%s:refs/remotes/%s/%s" % (branch, remote, branch)], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        sha = _git_out(canonical, "rev-parse", "--verify", "-q", "refs/remotes/%s/%s^{commit}" % (remote, branch))
        if sha:
            tips.setdefault(sha, remote)
    local = _git_out(canonical, "rev-parse", "--verify", "-q", "refs/heads/%s^{commit}" % branch)

    def contains(newer, older):
        return newer == older or subprocess.run(
            ["git", "-C", canonical, "merge-base", "--is-ancestor", older, newer]).returncode == 0

    remote = next((sha for sha in tips if all(contains(sha, other) for other in tips)), None)
    if tips and not remote:
        raise RuntimeError("branch %r differs between remotes of %s: %s" % (
            branch, canonical, ", ".join("%s %s" % (name, sha[:12]) for sha, name in tips.items())))
    target = local if local and (not remote or contains(local, remote)) else remote
    if not target:
        raise RuntimeError("branch %r not found in %s (no remote and no local copy)" % (branch, canonical))
    got = subprocess.run(["git", "-C", real, "reset", "-q", "--hard", target],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if got.returncode != 0:
        raise RuntimeError("git reset to %s failed: %s" % (target, got.stdout))
    write_meta(project, key, kind="branch-worktree", canonical=canonical, branch=branch)
    return target


def load_from_stdin_bundle(project, key, data):
    """`git bundle create - <ref> | slotenv.py load <project> <key> --from-bundle` — 109 cannot reach
    the git mirror directly, so a caller pipes a bundle (or a plain tar) on stdin instead."""
    d = slot_dir(project, key)
    _ensure_dir(d)
    tmp_bundle = os.path.join(slots_root(), ".tmp-%s.bundle" % uuid.uuid4().hex)
    with open(tmp_bundle, "wb") as fh:
        fh.write(data)
    try:
        # `git bundle verify` needs to run inside *some* repository ("error: need a repository to
        # verify a bundle" otherwise - measured 2026-09-30, a fresh `pct exec` shell has no cwd that is
        # one) - the bundle's own magic line is a format check with no such requirement.
        with open(tmp_bundle, "rb") as fh:
            head = fh.read(16)
        is_bundle = head.startswith(b"# v2 git bundle") or head.startswith(b"# v3 git bundle")
        if is_bundle:
            # Not `git clone`: it trusts the bundle's recorded HEAD, which is only set when the ref
            # bundled was the source repo's own checked-out branch at the time - `git bundle create -
            # origin/main` (the caller's example in the design) leaves HEAD unset and clone fails with
            # "remote HEAD refers to nonexistent ref" (measured 2026-09-30). `list-heads` names whatever
            # ref actually is in the bundle, whatever it was bundled as; fetch-and-checkout it by name
            # works regardless of what the source's own HEAD was pointed at.
            heads = subprocess.run(["git", "bundle", "list-heads", tmp_bundle],
                                    stdout=subprocess.PIPE, text=True, check=True).stdout.splitlines()
            if not heads:
                raise RuntimeError("bundle carries no refs (git bundle list-heads was empty)")
            src_ref = heads[0].split()[1]  # "<sha> <ref>", first head is as good as any for one branch
            if not os.path.isdir(os.path.join(d, ".git")):
                subprocess.run(["git", "init", "-q", d], check=True)
            # FETCH_HEAD + a detached checkout, not a named local branch: a second `load` into the same
            # slot must always move the working tree to the new content, and a named branch already
            # checked out is a no-op for `git checkout <branch>` even after the ref moved underneath it.
            subprocess.run(["git", "-C", d, "fetch", "-q", tmp_bundle, src_ref], check=True)
            subprocess.run(["git", "-C", d, "checkout", "-q", "--detach", "FETCH_HEAD"], check=True)
        else:
            with tarfile.open(tmp_bundle) as tf:
                tf.extractall(d)  # noqa: S202 - operator-controlled input on a trusted host
    finally:
        os.remove(tmp_bundle)
    write_meta(project, key, kind="loaded")
    return d


def _git_worktree_owner(path):
    """The canonical repo a `git worktree add` slot belongs to, or None - so a full reset can retire the
    worktree registration and the branch it created, not just delete the directory and leave both
    behind (a bare `rm -rf` of a worktree's directory leaves `git worktree list` still naming it, and a
    second `create_from_branch` for the same slot then fails with "already used by worktree")."""
    if not os.path.isdir(os.path.join(path, ".git")) and not os.path.isfile(os.path.join(path, ".git")):
        return None
    got = subprocess.run(["git", "-C", path, "rev-parse", "--git-common-dir"],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    if got.returncode != 0:
        return None
    common = got.stdout.strip()
    if not os.path.isabs(common):
        common = os.path.normpath(os.path.join(path, common))
    return os.path.dirname(common)  # the repo root, one level above its .git


class SlotBusy(RuntimeError):
    """A run holds the slot's lock right now."""


def _slot_path(name):
    """The directory of slot `name` under the slots root, or ValueError for anything that is not a slot's own name:
    a path, a parent reference, a hidden bookkeeping directory. Nothing outside the root is ever deleted."""
    root = os.path.realpath(slots_root())
    if not name or name != os.path.basename(name) or name in (".", "..") or name.startswith("."):
        raise ValueError("%r is not a slot name under %s" % (name, root))
    path = os.path.join(root, name)
    if os.path.dirname(os.path.abspath(path)) != root:
        raise ValueError("%r is outside %s" % (name, root))
    return path


def _slot_lock_file(name):
    return os.path.join(os.path.realpath(slots_root()), ".locks", name + ".lock")


def _try_lock(name):
    """An open fd holding the slot's lock, or None when a run has it. The lock file is made when missing."""
    return _try_lock_path(_slot_lock_file(name))


def _try_lock_path(path):
    """An open fd holding an exclusive non-blocking flock on `path` (made when missing), or None when held."""
    _ensure_dir(os.path.dirname(path))
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    return fd


def remove_slot(name):
    """Delete slot `name` and everything registered for it: its git worktree and branch, its port, its lock file,
    and the directory itself (never across a mount). A slot that is a link to somebody's tree loses the link, not
    the tree. Raises SlotBusy, deleting nothing, when a run holds the slot; the lock is held for the whole delete,
    so a run cannot start in a half-deleted slot."""
    path = _slot_path(name)
    fd = _try_lock(name)
    if fd is None:
        raise SlotBusy("slot %s is in use right now" % name)
    try:
        if os.path.islink(path):
            os.unlink(path)
        elif os.path.isdir(path):
            # The recorded canonical repo is the fallback: a slot whose worktree admin entry is already
            # broken cannot answer `rev-parse` itself (measured 2026-09-30), and its branch would stay.
            try:
                with open(os.path.join(path, ".slotenv-meta.json")) as fh:
                    canonical = json.load(fh).get("canonical")
            except (OSError, ValueError):
                canonical = None
            owner = _git_worktree_owner(path) or canonical
            if owner and os.path.isdir(owner):
                subprocess.run(["git", "-C", owner, "worktree", "remove", "--force", "--force", path],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                subprocess.run(["git", "-C", owner, "branch", "-D", "slot/%s" % name],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["rm", "-rf", "--one-file-system", path], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
            if os.path.isdir(path):
                raise RuntimeError("could not remove %s" % path)
        elif os.path.lexists(path):
            os.remove(path)
        for leftover in (os.path.join(_port_dir(), name), _slot_lock_file(name)):
            with contextlib.suppress(OSError):
                os.remove(leftover)
    finally:
        os.close(fd)


def reset_slot(project, key, full=False):
    d = slot_dir(project, key)
    if full:
        # Nothing survives, not even the record of when it was last used.
        remove_slot(slot_name(project, key))
        return
    real = os.path.realpath(d) if os.path.islink(d) else d
    if os.path.isdir(os.path.join(real, ".git")):
        subprocess.run(["git", "-C", real, "checkout", "-q", "--", "."], check=False)
        subprocess.run(["git", "-C", real, "clean", "-fdq", "-e", "node_modules"], check=False)
    write_meta(project, key, kind="reset")


def _lock_held(name):
    if not os.path.exists(_slot_lock_file(name)):
        return False
    fd = _try_lock(name)
    if fd is None:
        return True
    os.close(fd)
    return False


def slot_rows(now=None):
    """One row per slot: when it was last used (the stamp every run touches, else the directory's mtime), what it
    weighs, whether a run holds it right now."""
    root = slots_root()
    if not os.path.isdir(root):
        return []
    now = _now() if now is None else now
    rows = []
    for name in sorted(os.listdir(root)):
        if name.startswith("."):
            continue
        path = os.path.join(root, name)
        used = None
        if not os.path.islink(path):
            try:
                with open(os.path.join(path, ".slotenv-meta.json")) as fh:
                    used = json.load(fh).get("last_used")
            except (OSError, ValueError):
                pass
        if used is None:
            try:
                used = os.lstat(path).st_mtime
            except OSError:
                used = 0
        rows.append({"name": name, "used": used, "idle_s": now - used, "busy": _lock_held(name),
                     "bytes": 0 if os.path.islink(path) else _dir_size(path)})
    return rows


def gc(ttl_hours=None, max_gb=None, dry_run=False, now=None):
    """Remove the slots idle past `ttl_hours`, then the least recently used ones until what is left fits in
    `max_gb`. Returns [(name, why)]. A slot a run holds is never touched, whatever its age or size; the lock is
    taken per slot for the delete itself, so one that starts between the look and the delete is still safe.
    Both limits default to the owner's settings (`slot_limits`)."""
    ttl, cap = slot_limits()
    ttl = ttl if ttl_hours is None else ttl_hours
    cap = cap if max_gb is None else max_gb
    removed = []

    def drop(row, why):
        if row["busy"]:
            return False
        try:
            if not dry_run:
                remove_slot(row["name"])
        except SlotBusy:
            return False
        removed.append((row["name"], why))
        return True

    rows = sorted(slot_rows(now), key=lambda row: row["used"])           # least recently used first
    kept = [row for row in rows if not (row["idle_s"] > ttl * 3600 and drop(row, "idle %dh" % (row["idle_s"] // 3600)))]
    total = sum(row["bytes"] for row in kept)
    for row in kept:
        if total <= cap * 1e9:
            break
        if drop(row, "over the %s GB cap" % cap):
            total -= row["bytes"]
    root = slots_root()
    for name in os.listdir(root) if os.path.isdir(root) and not dry_run else ():
        # a bundle `load` was cut off in the middle of: temp files are slot-registered leftovers too
        if name.startswith(".tmp-") and (now or _now()) - os.lstat(os.path.join(root, name)).st_mtime > 3600:
            _rm_any(os.path.join(root, name))
    removed += dep_cache_gc(dry_run=dry_run, now=now)         # the keyed dependency caches have their own cap
    return removed


def usage():
    """(bytes the slots take, the cap in bytes, how many slots)."""
    rows = slot_rows()
    return sum(row["bytes"] for row in rows), slot_limits()[1] * 1e9, len(rows)


def ensure_free_space(min_gb=MIN_FREE_GB, path=None):
    """Refuse (RuntimeError) when the disk under the slots (or under `path`) has less than `min_gb` free: a full
    root disk stops every room on the host, which costs far more than one refused test."""
    root = path or slots_root()
    os.makedirs(root, exist_ok=True)
    free = shutil.disk_usage(root).free
    if free < min_gb * 1e9:
        raise RuntimeError("only %.1f GB free under %s (need %s GB): not starting a test. "
                           "`rig-test-env gc` frees idle slots, `rig-test-env status` lists them"
                           % (free / 1e9, root, min_gb))


def _rm_any(path):
    if os.path.islink(path):
        os.unlink(path)
    elif os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
    elif os.path.exists(path):
        os.remove(path)


def reset_all(confirm=False):
    if not confirm:
        raise RuntimeError("reset_all requires explicit confirmation")
    root, cache = slots_root(), cache_root()
    if os.path.isdir(root):
        for name in os.listdir(root):
            # A slot goes through remove_slot, not a bare rmtree: a branch-worktree slot leaves a `git
            # worktree` registration and a `slot/<name>` branch behind that a plain delete does not touch,
            # and the next `create_from_branch` for the same name then fails with "already used by worktree"
            # (measured 2026-09-30). A slot a run holds stays, and is said so.
            if not name.startswith("."):
                try:
                    remove_slot(name)
                except SlotBusy as busy:
                    print("kept: %s" % busy, file=sys.stderr)
            elif name.startswith(".tmp-"):
                _rm_any(os.path.join(root, name))
    if os.path.isdir(cache):
        for name in os.listdir(cache):
            _rm_any(os.path.join(cache, name))
    _ensure_dir(root)
    _ensure_dir(cache)


def _dir_size(path):
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for fn in filenames:
            fp = os.path.join(dirpath, fn)
            try:
                if not os.path.islink(fp):
                    total += os.path.getsize(fp)
            except OSError:
                pass
    return total


def status():
    root = slots_root()
    slots = []
    if os.path.isdir(root):
        for name in sorted(os.listdir(root)):
            if name.startswith("."):
                continue
            path = os.path.join(root, name)
            meta = {}
            mp = os.path.join(path, ".slotenv-meta.json")
            if os.path.exists(mp):
                try:
                    with open(mp) as fh:
                        meta = json.load(fh)
                except (OSError, ValueError):
                    pass
            lock_path = os.path.join(root, ".locks", name + ".lock")
            running = False
            if os.path.exists(lock_path):
                fd = os.open(lock_path, os.O_RDWR)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except BlockingIOError:
                    running = True
                finally:
                    os.close(fd)
            slots.append({
                "slot": name,
                "project": meta.get("project"),
                "key": meta.get("key"),
                "created": meta.get("created"),
                "last_used": meta.get("last_used"),
                "kind": meta.get("kind"),
                "disk_bytes": _dir_size(path) if not os.path.islink(path) else None,
                "running": running,
            })
    return {
        "slots": slots,
        "heavy_jobs": heavy_jobs(),
        "heavy_busy": heavy_busy_count(),
        "queue": queue_status(),
        "cache_root": cache_root(),
        "slots_root": root,
    }


# --------------------------------------------------------------------------------------------------
# CLI

LIFECYCLE_VERBS = ("status", "reset", "remove", "gc", "usage", "reset-all")


def cache_versions():
    """What the shared caches hold, for `status`: entry counts and sizes, not contents."""
    out = {}
    for name in ("node_modules", "composer", "uv", "npm", "playwright-browsers"):
        d = os.path.join(cache_root(), name)
        if os.path.isdir(d):
            out[name] = {"entries": len(os.listdir(d)), "mb": round(_dir_size(d) / 1e6, 1)}
    return out


def _gc_cli(days, dry_run):
    ttl, cap = slot_limits()
    removed = gc(ttl_hours=None if days is None else days * 24, dry_run=dry_run)
    for name, why in removed:
        print("%s %s (%s)" % ("would remove" if dry_run else "removed", name, why))
    if not removed:
        print("nothing idle past %s h, and the slots fit in %s GB" % (ttl if days is None else days * 24, cap))
    return 0


def _usage_cli(as_json):
    used, cap, count = usage()
    if as_json:
        print(json.dumps({"used_bytes": int(used), "cap_bytes": int(cap), "slots": count}))
    else:
        print("%d slot(s) take %.1f GB of the %.0f GB cap" % (count, used / 1e9, cap / 1e9))
    return 0


def _remove_cli(project, key):
    try:
        remove_slot(slot_name(project, key))
    except SlotBusy as busy:
        print("slotenv: %s" % busy, file=sys.stderr)
        return 3
    print("removed: " + slot_name(project, key))
    return 0


def lifecycle_main(argv, default_project=None):
    """Shared by proj-test and rig-test-env: `status`, `reset`, `remove`, `gc`, `usage`, `reset-all`.

      status [--project P] [--json]
      reset  [PROJECT] --slot KEY [--full]     (default_project when PROJECT is omitted)
      reset  --all [--yes]                     same as reset-all: every slot AND every cache
      remove [PROJECT] --slot KEY              delete the slot and everything registered for it (refused while a run holds it)
      gc     [--days N] [--dry-run]            idle past the TTL, then least recently used past the cap
      usage  [--json]                          what the slots take against the cap
    """
    p = argparse.ArgumentParser(prog=argv[0])
    p.add_argument("verb", choices=LIFECYCLE_VERBS)
    p.add_argument("project", nargs="?")
    p.add_argument("--slot")
    p.add_argument("--full", action="store_true")
    p.add_argument("--all", action="store_true")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--days", type=int)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--project-filter", dest="pfilter")
    a = p.parse_args(argv[1:])
    if a.verb == "status":
        st = status()
        flt = a.pfilter or a.project or default_project
        if flt:
            st["slots"] = [s for s in st["slots"] if s.get("project") == flt]
        st["caches"] = cache_versions()
        if a.json:
            print(json.dumps(st, indent=2, sort_keys=True))
            return 0
        now = _now()
        print("heavy jobs: %d busy / %d total; queue: %d waiting" % (st["heavy_busy"], st["heavy_jobs"], len(st["queue"])))
        print("%-40s %-15s %6s %9s %s" % ("SLOT", "KIND", "IDLE", "DISK", "RUNNING"))
        for s in st["slots"]:
            disk = "%.0fM" % ((s["disk_bytes"] or 0) / 1e6) if s["disk_bytes"] is not None else "-"
            print("%-40s %-15s %5dm %9s %s" % (s["slot"], s["kind"] or "-", (now - (s["last_used"] or now)) // 60,
                                              disk, "yes" if s["running"] else "no"))
        print("caches: " + ", ".join("%s %d entries %sM" % (k, v["entries"], v["mb"]) for k, v in st["caches"].items()))
        return 0
    if a.verb == "gc":
        return _gc_cli(a.days, a.dry_run)
    if a.verb == "usage":
        return _usage_cli(a.json)
    if a.verb == "reset-all" or (a.verb == "reset" and a.all):
        if not a.yes:
            print("reset --all wipes every slot and every shared cache; pass --yes", file=sys.stderr)
            return 2
        reset_all(confirm=True)
        print("reset --all: done (all slots and caches back to default)")
        return 0
    project = a.project or default_project
    if not project or not a.slot:
        print("reset needs --slot KEY (and a PROJECT unless this front-end has a default), or --all", file=sys.stderr)
        return 2
    if a.verb == "remove":
        return _remove_cli(project, a.slot)
    reset_slot(project, a.slot, full=a.full)
    print("reset%s: %s" % (" --full" if a.full else " (clean head, caches kept)", slot_name(project, a.slot)))
    return 0


def _cmd_slot_name(a):
    print(slot_name(a.project, a.key))


def _cmd_create(a):
    if a.worktree:
        print(create_from_worktree(a.project, a.key, a.worktree))
    elif a.branch:
        canonical = a.canonical or os.getcwd()
        print(create_from_branch(a.project, a.key, canonical, a.branch))
    else:
        d = slot_dir(a.project, a.key)
        _ensure_dir(d)
        write_meta(a.project, a.key, kind="empty")
        print(d)


def _cmd_load(a):
    data = sys.stdin.buffer.read()
    print(load_from_stdin_bundle(a.project, a.key, data))


def _cmd_reset(a):
    reset_slot(a.project, a.key, full=a.full)
    print("reset" + (" --full" if a.full else "") + ": " + slot_name(a.project, a.key))


def _cmd_gc(a):
    _gc_cli(a.days, a.dry_run)


def _cmd_remove(a):
    sys.exit(_remove_cli(a.project, a.key))


def _cmd_usage(a):
    _usage_cli(a.json)


def _cmd_reset_all(a):
    if not a.yes:
        print("reset-all wipes every slot and every shared cache; pass --yes to confirm", file=sys.stderr)
        sys.exit(2)
    reset_all(confirm=True)
    print("reset-all: done")


def _cmd_status(a):
    st = status()
    if a.json:
        print(json.dumps(st, indent=2, sort_keys=True))
        return
    print("heavy jobs: %d busy / %d total; queue: %d waiting" % (st["heavy_busy"], st["heavy_jobs"], len(st["queue"])))
    print("%-40s %-14s %-10s %10s %8s" % ("SLOT", "KIND", "AGE", "DISK", "RUNNING"))
    now = _now()
    for s in st["slots"]:
        age = now - (s["last_used"] or now)
        disk = "%.1fM" % ((s["disk_bytes"] or 0) / 1e6) if s["disk_bytes"] is not None else "-"
        print("%-40s %-14s %-10s %10s %8s" % (s["slot"], s["kind"] or "-", "%dm" % (age // 60), disk, "yes" if s["running"] else "no"))


def _cmd_port(a):
    if a.action == "alloc":
        print(port_alloc(a.project, a.key))
    else:
        port_release(a.project, a.key)
        print("released")


def _cmd_cache(a):
    if a.action == "nm-get":
        got = nm_cache_get(a.arg)
        if got:
            print(got)
    elif a.action == "nm-put":
        node_modules_dir, lockfile = a.arg, a.arg2
        print(nm_cache_put(node_modules_dir, lockfile))
    elif a.action == "playwright-image":
        print(ensure_playwright_image(a.arg, log=lambda s: print(s, file=sys.stderr)))


def _cmd_deps(a):
    args = a.args
    try:
        if a.action == "get" and len(args) in (2, 3):
            got = dep_cache_get(args[0], args[1], args[2] if len(args) == 3 else "")
            if got:
                print(got)
        elif a.action == "begin" and len(args) in (2, 3):
            print(dep_cache_begin(args[0], args[1], args[2] if len(args) == 3 else ""))
        elif a.action == "commit" and len(args) == 4:
            print(dep_cache_commit(args[0], args[1], "" if args[2] == "-" else args[2], args[3]))
        elif a.action == "abort" and len(args) == 1:
            dep_cache_abort(args[0])
        elif a.action == "gc" and not args:
            for label, why in dep_cache_gc(dry_run=a.dry_run):
                print("%s %s (%s)" % ("would remove" if a.dry_run else "removed", label, why))
        else:
            print("slotenv: deps %s: wrong arguments (see the header of this file)" % a.action, file=sys.stderr)
            sys.exit(2)
    except (RuntimeError, ValueError, OSError) as exc:
        print("slotenv: %s" % exc, file=sys.stderr)
        sys.exit(3)


def _cmd_heavy(a):
    if a.action == "acquire":
        t = heavy_acquire(a.label, mode=a.mode, timeout=a.timeout)
        state_dir = os.path.join(_heavy_dir(), "tickets")
        _ensure_dir(state_dir)
        with open(os.path.join(state_dir, t.id), "w") as fh:
            fh.write("%d\n" % t._slot_fd)
        print(t.id)
        # The fd stays open for the lifetime of this process; a caller that wants a long-lived ticket
        # across processes should use `slotenv.py lock` instead, which wraps a whole command.
        os.environ["_SLOTENV_TICKET_FD_%s" % t.id] = str(t._slot_fd)
    elif a.action == "release":
        print("release is only meaningful within the process that acquired the ticket; use "
              "`slotenv.py lock` to wrap a command instead", file=sys.stderr)
        sys.exit(2)


def _cmd_lock(a):
    with slot_lock(a.project, a.key, why=" ".join(a.command)):
        rc = subprocess.run(a.command)
        sys.exit(rc.returncode)


def main(argv=None):
    p = argparse.ArgumentParser(prog="slotenv.py", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("slot-name"); s.add_argument("project"); s.add_argument("key"); s.set_defaults(fn=_cmd_slot_name)

    s = sub.add_parser("create"); s.add_argument("project"); s.add_argument("key")
    s.add_argument("--branch"); s.add_argument("--canonical"); s.add_argument("--worktree")
    s.set_defaults(fn=_cmd_create)

    s = sub.add_parser("load"); s.add_argument("project"); s.add_argument("key")
    s.add_argument("--from-bundle", action="store_true")
    s.set_defaults(fn=_cmd_load)

    s = sub.add_parser("reset"); s.add_argument("project"); s.add_argument("key")
    s.add_argument("--full", action="store_true"); s.set_defaults(fn=_cmd_reset)

    s = sub.add_parser("gc"); s.add_argument("--days", type=int, default=None)
    s.add_argument("--dry-run", action="store_true"); s.set_defaults(fn=_cmd_gc)

    s = sub.add_parser("remove"); s.add_argument("project"); s.add_argument("key"); s.set_defaults(fn=_cmd_remove)

    s = sub.add_parser("usage"); s.add_argument("--json", action="store_true"); s.set_defaults(fn=_cmd_usage)

    s = sub.add_parser("reset-all"); s.add_argument("--yes", action="store_true"); s.set_defaults(fn=_cmd_reset_all)

    s = sub.add_parser("status"); s.add_argument("--json", action="store_true"); s.set_defaults(fn=_cmd_status)

    s = sub.add_parser("port"); s.add_argument("action", choices=["alloc", "release"])
    s.add_argument("project"); s.add_argument("key"); s.set_defaults(fn=_cmd_port)

    s = sub.add_parser("cache"); s.add_argument("action", choices=["nm-get", "nm-put", "playwright-image"])
    s.add_argument("arg"); s.add_argument("arg2", nargs="?"); s.set_defaults(fn=_cmd_cache)

    s = sub.add_parser("deps"); s.add_argument("action", choices=["get", "begin", "commit", "abort", "gc"])
    s.add_argument("args", nargs="*"); s.add_argument("--dry-run", action="store_true"); s.set_defaults(fn=_cmd_deps)

    s = sub.add_parser("heavy"); s.add_argument("action", choices=["acquire", "release"])
    s.add_argument("label", nargs="?", default="job"); s.add_argument("--mode", choices=["s", "x"], default="s")
    s.add_argument("--timeout", type=int, default=None); s.set_defaults(fn=_cmd_heavy)

    s = sub.add_parser("lock"); s.add_argument("project"); s.add_argument("key")
    s.add_argument("command", nargs=argparse.REMAINDER); s.set_defaults(fn=_cmd_lock)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, TimeoutError, ValueError) as exc:
        print("slotenv: %s" % exc, file=sys.stderr)
        sys.exit(1)
