"""projjobs - the rclone jobs of the sync units (design 2026-10-25 project sources and sync, 4.1-4.4; v2 steps s9 and s10). Run by
`rig-projects job ...` (the panel's Sync tab), `rig-projects sync tick` (rig-projsync.timer, every 5 minutes) and, inside each job's own
transient unit, `rig-projects job exec`. Standard library only.

A JOB is one run of a unit's mode, as a transient unit `rig-projsync-<unit>` (`systemd-run`): its runtime, memory, a read-only system with only the
unit's folder, the sync state and rclone's config and cache writable, the credential store, the htpasswd and root's home out of reach, and the
rclone config's password handed in by `LoadCredentialEncrypted=` (never on disk in clear, never in an argument). Every rclone path is explicit:
`--config`, `--cache-dir`, bisync's `--workdir`, so `$HOME` does not matter.

    pull    copy --update far -> here (never deletes)           push    copy --update here -> far (never deletes)
    backup  sync here -> far, what it replaces or deletes kept in `<far>/.versions/<date>`, pruned after BACKUP_DAYS
    bisync  both ways, offered only for a storage whose fsinfo shows modtimes or a hash shared with this disk (projstore.bisync_capable):
            --check-access (RCLONE_TEST on both sides, placed by the first resync), --max-delete <unit's %> (more deletes ABORT the run),
            --resilient --recover, --resync-mode newer, backup dirs on both sides (every overwritten or deleted file kept BACKUP_DAYS),
            --conflict-resolve path1 --conflict-loser num: the server's copy keeps the name, the far side's becomes `<name>.conflictN` on both
            sides, and the owner chooses (a card): keep the server's, keep the far side's, keep both.
A job holds the unit's lease (`projectsource.lease_take`, 4.3) for its whole run; a rig writer's lease makes it wait up to two minutes and then
give the slot back (the tick starts it again). Inbound runs leave every new directory o+rwx, the tree's convention (project-dir-perms-guard).

THE TICK (rig-projsync.timer, enabled by `sync apply` while any rclone unit has a mode, off otherwise): starts the units that are due (`every`:
manual, 15m, 1h, 6h, daily HH:MM in the owner's zone), two at a time; a unit that failed hard (needs a resync, aborted on max-delete) waits for
the owner. It tells the owner (rig-notify) only what needs him: three failed runs in a row, a day without a good run, an abort, a resync due, new
conflicts. A run that went well says nothing.

A PAUSE (an internal seam, no door of its own): a holder that takes a unit by its exact registry key (the rclone guard) may hold it -
`pause(key, holder)` / `resume(key, holder)`. The hold is a state of its own (`jobs/<slug>.hold.json`), never a field of the job record:
a save of the job can neither drop nor overwrite it. It is written under the unit's lock (`jobs/<slug>.lock`, a kernel flock released by
the process's death, so a stopped run cannot leak it) - and so is a start's commit (its look and the systemd-run) and a run's commit
(its lease taken, the record says running): the three are serialized, so a start whose look passed cannot commit its run after the hold,
and a run that was waking meets the hold at its own commit. Conflict resolution also moves files under this lock. A run that is active
or stopping is stopped by its exact unit name. The stop and polling run without the unit lock so the job can wind down. A separate
lock serializes pause attempts with resume. Confirmation and lease cleanup require systemd to verify the unit is stopped or absent.
The resume is by the same name, once the unit it names is stopped or absent, and it starts nothing at once: the unit's schedule (or
the owner's start) brings the next run.
"""
import contextlib
import datetime
import hashlib
import json
import os
import re
import shutil
import time

import filestore as fs
import projectsource
import projlib
import projstore
import rigconf

WORK = os.environ.get("RIG_PROJSYNC_WORK", "/var/lib/rig-projsync")      # runs/<unit>/ logs, bisync/<unit>/ workdirs, filters/<unit>.rules
NOTIFY = os.environ.get("RIG_NOTIFY_BIN", "/usr/local/bin/rig-notify")
SELF = os.environ.get("RIG_PROJECTS_BIN", "/usr/local/bin/rig-projects")
JOBS = "jobs"                                       # projlib.STATE/jobs/<slug>.json: one record per unit (each job writes its own)
AT_ONCE = 2
BACKUP_DAYS = 14                                    # owner Q11: what bisync or a backup overwrote is kept 14 days
DISK_RESERVE_GB = 10                                # a copy into this host must leave this much free (preflight, 4.2)
DEFAULT_TIMEOUT_MIN = 60
STUCK = ("needs_resync", "blocked")                 # the tick does not start these: the owner looks first
STOP_WAIT = 100                                     # how long a pause asks for a stopped unit to confirm itself dead (systemd's stop timeout is 90 s)
STOP_POLL = 2                                       # ... every so often
LOCK_WAIT = 120                                     # how long a caller waits for the unit lock before refusing (a holder's sections are short; the stop is outside it)
LOCK_POLL = 0.2                                     # ... and how often it asks
EVERY_STEP = {"15m": 900, "1h": 3600, "6h": 6 * 3600}
CONFLICT = re.compile(r"\.conflict\d+(?=\.|$)")
SKIP_DIRS = {".git", "node_modules", "vendor", ".debris", ".rig-sync-backup"}
PASSWORD_IN_JOB = "systemd-creds cat " + projstore.CRED     # inside the unit: the credential LoadCredentialEncrypted= handed in
# The variables that move this module's paths (each module's own override), handed to the job's unit by name when the caller has them set.
ENV_PASS = ("RIG_SYNC_COPY", "RIG_SYNC_DATA", "RIG_PROJECTS_STATE", "RIG_CREDSTORE", "RIG_RCLONE_DIR", "RIG_RCLONE_CACHE", "RIG_RCLONE_BIN",
            "RIG_PROJSYNC_WORK", "RIG_PROJSYNC_RUN", "RIG_NOTIFY_BIN", "RIG_PROJECTS_BIN", "APP_HOST_PROJECTS_ROOT", "SLOTENV_LIB")


def slug(key):
    """A unit's name in unit names and file names: readable, and unique by its hash."""
    return re.sub(r"[^A-Za-z0-9]+", "-", key).strip("-")[:40] + "-" + hashlib.md5(key.encode("utf-8")).hexdigest()[:6]


def unit_name(key):
    return "rig-projsync-%s" % slug(key)


def record(key):
    return projlib.read_state(os.path.join(JOBS, slug(key) + ".json"))


def save(key, values):
    held = dict(record(key), **values)
    projlib.write_state(os.path.join(JOBS, slug(key) + ".json"), held)
    return held


class UnitLockBusy(Exception):
    """The unit's lock did not free within `wait`: a refusal, never a pass."""


def hold_path(key):
    """The guard hold state of a unit: a file of its own, never a field of the job record - a save of the job (any read-merge, any full
    rewrite) can neither drop nor overwrite it."""
    return os.path.join(JOBS, slug(key) + ".hold.json")


def hold(key):
    """{by, at, confirmed_at} of the unit's guard hold, or {} when there is none."""
    held = projlib.read_state(hold_path(key))
    return held if isinstance(held, dict) else {}


@contextlib.contextmanager
def unit_lock(key, wait=None, sleep=time.sleep, clock=time.time, pause_operation=False):
    """The unit's lock: what it serializes is the guard hold's write against a start's commit (its look and the systemd-run) and a run's
    commit (its lease taken, the record saying running), and the resume's removal - so a start whose look passed cannot commit its run
    after the hold, and a run that was waking meets the hold at its own commit. It is a kernel flock on `jobs/<slug>.lock`, taken in one
    call through filestore (`fs.try_lock(path, strict=True, mode=0o644)`: the one door for a file the rig writes, which also creates the
    file it does not find - 0644 & umask, the mode this module always made it). Its strict mode says None only for a lock another process
    holds or a flock a signal interrupted; a file that cannot be opened or a flock refused for any other reason fails here, with its own
    error, never reading as a wait. The handle holds the lock until it is closed, and the process's death releases it. Conflict resolution
    holds it through its file moves. The stop runs outside it so a waiter the stop is about to end cannot wedge the holder.
    Pause and resume take the separate pause-operation lock before taking this lock; jobs never need that
    outer lock. `wait` (LOCK_WAIT) bounds the asking: a lock nobody hands over inside it is a UnitLockBusy, whoever holds it. Both locks
    are local to the host owning projlib.STATE."""
    wait = LOCK_WAIT if wait is None else wait
    suffix = ".pause.lock" if pause_operation else ".lock"
    path = projlib.state_path(os.path.join(JOBS, slug(key) + suffix))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    deadline = clock() + wait
    while True:
        handle = fs.try_lock(path, strict=True, mode=0o644)   # one call through the one door: it creates the file (0644 & umask)
        if handle is not None:                                # and a None from here is a held lock or a signal at the flock, nothing else
            break
        if clock() >= deadline:
            raise UnitLockBusy("the unit %s is locked: another operation is in progress, try again" % key)
        sleep(LOCK_POLL)
    try:
        yield
    finally:
        handle.close()                                       # closing the handle releases the flock


def rclone_units(reg=None):
    reg = reg or projectsource.registry()
    return {k: u for k, u in reg["units"].items() if u.get("kind") == "rclone"}


# ---------------------------------------------------------------------------------------------------- what one run runs (pure)

def far_keep(unit):
    """`<storage>:<parent>/.rig-sync-backup/<leaf>`: where bisync keeps what it overwrote on the far side - beside the unit's folder, never
    inside it (a backup dir may not overlap its path)."""
    path = str(unit.get("path") or "").rstrip("/")
    parent, _, leaf = path.rpartition("/")
    return "%s:%s%s.rig-sync-backup/%s" % (unit.get("remote", ""), parent, "/" if parent or path.startswith("/") else "", leaf)


def compare_flag(storage):
    """bisync's `--compare` from the storage's fsinfo: modtimes when it keeps them, else the shared hash."""
    return "size,modtime" if storage.get("modtime") else "size,checksum"


def plan(key, unit, op, root, storage, date, log):
    """[rclone argv] of one run: `op` is run | dry | resync | resync-dry. Pure: the same unit and op give the same commands."""
    local, far, mode = os.path.join(root, key), projectsource.far_spec(unit), unit.get("mode", "none")
    filters = os.path.join(WORK, "filters", slug(key) + ".rules")
    common = ["--config", projstore.CONF, "--password-command", PASSWORD_IN_JOB, "--cache-dir", projstore.CACHE, "--use-json-log",
              "--log-level", "INFO", "--stats", "10s", "--stats-log-level", "NOTICE", "--log-file", log]
    dry = ["--dry-run"] if op.endswith("dry") else []
    if mode in ("pull", "push", "backup") and op in ("run", "dry"):
        if mode == "pull":
            argv = ["copy", "--update", far, local]
        elif mode == "push":
            argv = ["copy", "--update", local, far]
        else:
            argv = ["sync", local, far, "--backup-dir", "%s/.versions/%s" % (far, date)]
        return [[projstore.RCLONE] + argv + ["--filter-from", filters] + common + dry]
    if mode != "bisync":
        return []
    timeout = int(unit.get("timeout_min") or DEFAULT_TIMEOUT_MIN)
    argv = [projstore.RCLONE, "bisync", local, far, "--workdir", os.path.join(WORK, "bisync", slug(key)), "--max-delete",
            str(int(unit.get("max_delete_pct") or 10)), "--resilient", "--recover", "--max-lock", "%dm" % (timeout + 5),
            "--backup-dir1", "%s/.rig-sync-backup/%s/%s" % (root, key, date), "--backup-dir2", "%s/%s" % (far_keep(unit), date),
            "--conflict-resolve", "path1", "--conflict-loser", "num", "--compare", compare_flag(storage), "--filters-file", filters]
    if op.startswith("resync"):
        argv += ["--resync", "--resync-mode", "newer"]
        steps = [] if dry else [[projstore.RCLONE, "touch", far + "/RCLONE_TEST"] + common]
        if not dry or os.path.exists(os.path.join(local, "RCLONE_TEST")):
            argv.append("--check-access")
        return steps + [argv + common + dry]
    return [argv + ["--check-access"] + common + dry]


def filters_text(key, unit, root):
    """The unit's rclone filter (its effective list, hard rules and the secret shapes included); a backup also keeps its own versions out."""
    text = projectsource.render_rclone(projectsource.effective(key, unit, root))
    return ("- /.versions/**\n" + text) if unit.get("mode") == "backup" else text


def last_stats(log):
    """{bytes, transfers, deletes, errors, checks, elapsed, messages} from a run's JSON log: the last stats line, the last three errors."""
    stats, errors = {}, []
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row.get("stats"), dict):
                    stats = row["stats"]
                if row.get("level") in ("error", "critical"):
                    errors.append(str(row.get("msg") or "")[:200])
    except OSError:
        pass
    return {"bytes": int(stats.get("bytes") or 0), "transfers": int(stats.get("transfers") or 0), "deletes": int(stats.get("deletes") or 0),
            "errors": int(stats.get("errors") or 0), "checks": int(stats.get("checks") or 0), "elapsed": float(stats.get("elapsedTime") or 0),
            "messages": errors[-3:]}


def verdict(rc, op, stats):
    """The run's state from rclone's exit and its words: ok | failed | needs_resync (bisync's critical abort, or no listings yet) |
    blocked (max-delete: more deletes than the unit allows - nothing was changed)."""
    said = " ".join(stats["messages"]).lower()
    if rc == 0:
        return "ok"
    if "too many deletes" in said or "max-delete" in said or "max delete" in said:
        return "blocked"
    if rc == 7 or "--resync" in said:
        return "needs_resync"
    return "failed"


def conflicts(local):
    """[relative path] of every `.conflictN` file bisync left in the unit (the dot-dirs and the dependency trees are not walked)."""
    out = []
    for here, dirs, files in os.walk(local):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        out += [os.path.relpath(os.path.join(here, f), local).replace(os.sep, "/") for f in files if CONFLICT.search(f)]
    return sorted(out)


def open_dirs(local):
    """Every directory under the unit o+rwx (the tree's convention: 109 writes over NFS as another uid). The count changed."""
    changed = 0
    for here, dirs, _files in os.walk(local):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        mode = os.stat(here).st_mode & 0o7777
        if mode & 0o007 != 0o007:
            os.chmod(here, mode | 0o007)
            changed += 1
    return changed


def git_exclude(local):
    """bisync's control files out of the project's git (`.git/info/exclude`), once."""
    path = os.path.join(local, ".git", "info", "exclude")
    if not os.path.isdir(os.path.dirname(path)):
        return
    have = open(path, encoding="utf-8").read() if os.path.exists(path) else ""
    missing = [p for p in projectsource.CONTROL_GIT if p not in have.splitlines()]
    if missing:
        fs.atomic_write(path, have + ("" if not have or have.endswith("\n") else "\n") + "# rig-projsync: bisync's control files\n" + "\n".join(missing) + "\n")


# ---------------------------------------------------------------------------------------------------- one run, inside its unit

def execute(key, op, runner=projlib.run, now=None, sleep=time.sleep):
    """`rig-projects job exec KEY OP`: the run itself (the unit's ExecStart). Writes the unit's record; returns it."""
    now = time.time() if now is None else now
    reg = projectsource.registry()
    unit, root = reg["units"].get(key) or {}, rigconf.app_host_projects_root()
    kit = os.path.basename(rigconf.kit_path())
    run = os.environ.get("INVOCATION_ID") or str(os.getpid())
    problems = [] if unit.get("kind") == "rclone" else ["%s is not an rclone unit" % key]
    problems += projectsource.rclone_problems(key, unit, kit, {k: u for k, u in reg["units"].items() if k != key})
    storage = projstore.records().get(unit.get("remote", "")) or {}
    if unit.get("mode") == "bisync" and not storage.get("bisync_ok"):
        problems.append("the storage %s has no modtimes and no hash shared with this disk (test it on the Storages page): no bisync" % unit.get("remote"))
    if not problems and unit.get("mode", "none") == "none":
        problems.append("the unit's mode is none: nothing to run")
    if problems:
        return save(key, {"state": "failed", "op": op, "finished": int(now), "error": "; ".join(problems)[:400]})
    timeout = int(unit.get("timeout_min") or DEFAULT_TIMEOUT_MIN)
    date = datetime.datetime.fromtimestamp(now).strftime("%Y-%m-%d")
    log = os.path.join(WORK, "runs", slug(key), "%d-%s.jsonl" % (int(now), op))
    dry, bisync = op.endswith("dry"), unit.get("mode") == "bisync"
    leased = False
    try:
        for attempt in range(13):                                  # a writer's lease: up to 12 waits, outside the unit lock
            if attempt:
                sleep(10)
            try:
                with unit_lock(key):
                    gate = hold(key)
                    if gate.get("by"):
                        return save(key, {"state": "idle", "waited": ("paused (%s): no run started" % pause_holder(gate))[:120],
                                          "waited_at": int(now)})
                    held = projectsource.lease_take(root, key, "rig-projsync", run, timeout + 5, now if not attempt else None)
                    if not held:
                        leased = True
                        before = record(key)
                        save(key, {"state": "running", "op": op, "run": run, "log": log,
                                   ("dry_started" if dry else "started"): int(now)})
                        break
                    if held.startswith("rig-projsync ") or attempt == 12:
                        return save(key, {"state": "idle", "waited": held[:120], "waited_at": int(now)})
            except UnitLockBusy:
                return save(key, {"state": "idle", "waited": "the unit is locked: no run started", "waited_at": int(now)})
        local, rc, err, pruned = os.path.join(root, key), 0, "", False
        os.makedirs(os.path.dirname(log), exist_ok=True)
        os.makedirs(os.path.join(WORK, "bisync", slug(key)), mode=0o700, exist_ok=True)
        projlib.write_atomic(os.path.join(WORK, "filters", slug(key) + ".rules"), filters_text(key, unit, root), 0o644)
        if op.startswith("resync") and not dry:
            if not os.path.exists(os.path.join(local, "RCLONE_TEST")):   # the access check's file, this side (the plan touches the far one)
                fs.atomic_write(os.path.join(local, "RCLONE_TEST"), "")
        for argv in plan(key, unit, op, root, storage, date, log):
            rc, _out, err = runner(argv, timeout=timeout * 60)
            if rc != 0:
                break
        stats = last_stats(log)
        state = verdict(rc, op, stats)
        if rc != 0 and not stats["messages"]:
            stats["messages"] = [err[-200:]]
        if state == "ok" and not dry and unit.get("mode") in ("pull", "bisync"):
            stats["dirs_opened"] = open_dirs(local)
        if bisync:
            git_exclude(local)
        if state == "ok" and not dry and now - float(before.get("pruned_at") or 0) > 86400:
            prune(key, unit, root, runner, now)
            pruned = True
    finally:
        if leased:
            projectsource.lease_drop(root, key, run)
    found = conflicts(local) if bisync else []
    if dry:                                                         # a dry run reports; the unit's own state is what it was
        was = before.get("state") if before.get("state") not in (None, "queued", "running") else "idle"
        return save(key, {"state": was, "finished": int(time.time()), "conflicts": found,
                          "dry_result": {"op": op, "state": state, "stats": stats, "at": int(now)}})
    good = state == "ok"
    return save(key, {"state": state, "finished": int(time.time()), "rc": rc, "stats": stats, "conflicts": found,
                      "error": "" if good else "; ".join(stats["messages"])[:400], "last_ok": int(now) if good else before.get("last_ok", 0),
                      "fails_in_row": 0 if good else int(before.get("fails_in_row") or 0) + 1,
                      "pruned_at": int(now) if pruned else before.get("pruned_at", 0)})


def prune(key, unit, root, runner, now):
    """What bisync or a backup kept is dropped after BACKUP_DAYS: the dated folders here, `rclone delete --min-age` on the far side."""
    cut = datetime.datetime.fromtimestamp(now - BACKUP_DAYS * 86400).strftime("%Y-%m-%d")
    here = os.path.join(root, ".rig-sync-backup", key)
    for name in sorted(os.listdir(here)) if os.path.isdir(here) else []:
        if name[:10] < cut:
            shutil.rmtree(os.path.join(here, name), ignore_errors=True)
    far = projectsource.far_spec(unit) + "/.versions" if unit.get("mode") == "backup" else far_keep(unit)
    common = ["--config", projstore.CONF, "--password-command", PASSWORD_IN_JOB, "--cache-dir", projstore.CACHE]
    runner([projstore.RCLONE, "delete", "--min-age", "%dd" % BACKUP_DAYS, "--rmdirs", far] + common, timeout=3600)


# ---------------------------------------------------------------------------------------------------- start, stop, status

def active(key, runner=projlib.run):
    return runner(["systemctl", "is-active", "--quiet", unit_name(key)])[0] == 0


def start(key, op, runner=projlib.run, reg=None):
    """Start one run of the unit as its transient unit. The look and the systemd-run are under the unit's lock: a pause that lands in
    between cannot be missed, because its hold is written under the same lock. {ok, problems, unit}."""
    reg = reg or projectsource.registry()
    unit = reg["units"].get(key) or {}
    if unit.get("kind") != "rclone" or op not in ("run", "dry", "resync", "resync-dry"):
        return {"ok": False, "problems": ["%s is not an rclone unit (or %s is not a run)" % (key, op)]}
    if op.startswith("resync") and unit.get("mode") != "bisync":
        return {"ok": False, "problems": ["a resync is a bisync unit's"]}
    try:
        with unit_lock(key):
            held_hold = hold(key)
            if held_hold.get("by"):
                return {"ok": False, "problems": ["%s is paused by %s: lift the pause before a run" % (key, pause_holder(held_hold))],
                        "unit": unit_name(key)}
            if active(key, runner):
                return {"ok": False, "problems": ["%s runs already" % key], "unit": unit_name(key)}
            root = rigconf.app_host_projects_root()
            local = os.path.join(root, key)
            if not os.path.isdir(local):
                return {"ok": False, "problems": ["no directory %s" % local], "unit": unit_name(key)}
            timeout = int(unit.get("timeout_min") or DEFAULT_TIMEOUT_MIN)
            inbound = unit.get("mode") in ("pull", "bisync") and not op.endswith("dry")
            made = [WORK, os.path.join(root, projectsource.LEASES)] + ([os.path.join(root, ".rig-sync-backup")] if unit.get("mode") == "bisync" else [])
            for path in made:
                os.makedirs(path, exist_ok=True)
            # rclone writes its config back when a token is refreshed, hence its folder; "-": a path that is not there yet is no error
            writable = made + [projlib.STATE, "-" + projstore.CONF_DIR, "-" + projstore.CACHE] + ([local] if inbound or unit.get("mode") == "bisync" else [])
            props = ["RuntimeMaxSec=%d" % ((timeout + 5) * 60), "MemoryMax=1G", "ProtectSystem=strict", "PrivateTmp=yes", "NoNewPrivileges=yes",
                     "ReadWritePaths=" + " ".join(writable),
                     "InaccessiblePaths=-/etc/credstore.encrypted -/etc/rig/files.htpasswd -/root -/var/lib/systemd/credential.secret",
                     "LoadCredentialEncrypted=%s:%s" % (projstore.CRED, projlib.cred_path(projstore.CRED))]
            argv = ["systemd-run", "--unit=" + unit_name(key), "--collect", "--no-block", "--description=rig-projsync %s %s" % (key, op)]
            argv += ["--property=" + p for p in props]
            argv += ["--setenv=" + name for name in ENV_PASS if name in os.environ]       # a caller that moved a path (a scratch proof) moves it there too
            argv += ["/usr/bin/python3", SELF, "job", "exec", key, op]
            save(key, {"state": "queued", "op": op, "queued": int(time.time())})
            rc, _out, err = runner(argv)
            if rc != 0:
                save(key, {"state": "failed", "error": "systemd-run: %s" % err[:200]})
    except UnitLockBusy as busy:
        return {"ok": False, "problems": [str(busy)], "unit": unit_name(key)}
    return {"ok": rc == 0, "problems": [] if rc == 0 else [err[:200]], "unit": unit_name(key)}


def stop(key, runner=projlib.run):
    rc, _out, err = runner(["systemctl", "stop", unit_name(key)])
    save(key, {"state": "failed", "error": "stopped by the owner"})
    return {"ok": rc == 0, "problems": [] if rc == 0 else [err[:200]]}


DEAD_STATES = ("inactive", "failed", "absent")
LIVE_STATES = ("active", "activating", "deactivating", "reloading", "refreshing")


def unit_state(key, runner=projlib.run, timeout=STOP_WAIT):
    """The exact transient unit's state, `absent` when verified missing, or `unknown` if systemd cannot tell."""
    name = unit_name(key)
    deadline = time.monotonic() + timeout
    rc, out, _err = runner(["systemctl", "is-active", name], timeout=timeout)
    state = (out or "").strip()
    if rc in (0, 3) and state in LIVE_STATES + ("inactive", "failed"):
        return state
    if rc == 4 or (rc in (0, 3) and state in ("unknown", "")):
        # `is-active` varies by systemd version for a collected transient unit. An unknown status alone is not evidence of absence.
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "unknown"
        rc, out, _err = runner(["systemctl", "show", "--property=LoadState,ActiveState", name], timeout=remaining)
        props = dict(line.split("=", 1) for line in (out or "").splitlines() if "=" in line)
        if rc == 0 and props.get("LoadState") == "not-found" and props.get("ActiveState") == "inactive":
            return "absent"
    return "unknown"


def pause_holder(state):
    """The name in a hold state ("?" when it names none): the one a refusal tells."""
    return str((state or {}).get("by") or "?")


def _finish_pause(key, holder):
    """Reconcile the stopped job under the unit lock, after systemd has verified it stopped."""
    dead = record(key)
    run = dead.get("run")
    if run:
        root = rigconf.app_host_projects_root()
        lease = projectsource.lease_read(root, key)
        if lease.get("holder") == "rig-projsync" and lease.get("run") == run:
            projectsource.lease_drop(root, key, run)
            if projectsource.lease_read(root, key) == lease:
                return False
    if dead.get("state") in ("queued", "running"):
        save(key, {"state": "failed", "error": "stopped for pause (%s)" % holder})
    return True


def pause(key, holder, runner=projlib.run, now=None, wait=STOP_WAIT, poll=STOP_POLL, sleep=time.sleep, clock=time.time, reg=None):
    """A holder's hold on one unit (an internal seam, no door of its own): the caller takes the unit by its exact registry key and names
    itself. The hold is a state of its own, written under the unit's lock before the stop - serialized against a start's commit and a
    run's commit, so no start passes while it is landing and a run that was waking meets it at its own commit. A run that is active or
    stopping is stopped by its exact unit name (nothing else is ever stopped); the stop and the asking for a dead state run without the
    lock, bounded by `wait`/`poll`. A call stops at its first seeing of the unit live and confirms it only on a dead state: a unit that
    is still waking at the bound leaves the hold unconfirmed, and a retry of the pause confirms it.
    {ok, problems, paused, confirmed, stopped}."""
    now = float(now if now is not None else time.time())
    reg = reg or projectsource.registry()
    unit = reg["units"].get(key) or {}
    if unit.get("kind") != "rclone":
        return {"ok": False, "problems": ["%s is not an rclone unit" % key], "paused": None, "confirmed": False, "stopped": False}
    holder = str(holder or "").strip()
    if not holder or len(holder) > 80:
        return {"ok": False, "problems": ["a pause names its holder: the one name the resume is by (1-80 characters)"],
                "paused": None, "confirmed": False, "stopped": False}
    try:
        with unit_lock(key, pause_operation=True):
            return _pause_locked(key, holder, runner, now, wait, poll, sleep, clock)
    except UnitLockBusy as busy:
        return {"ok": False, "problems": [str(busy)], "paused": hold(key) or None, "confirmed": False, "stopped": False}


def _pause_locked(key, holder, runner, now, wait, poll, sleep, clock):
    with unit_lock(key):
        held = hold(key)
        if held.get("by") and held["by"] != holder:
            return {"ok": False, "problems": ["%s is paused by %s: only that holder lifts it" % (key, held["by"])],
                    "paused": held, "confirmed": bool(held.get("confirmed_at")), "stopped": False}
        pending = {"by": holder, "at": int(held.get("at") or now)}
        projlib.write_state(hold_path(key), pending)

    stopped = stop_attempted = False
    deadline = time.monotonic() + wait
    for attempt in range(max(1, int(wait // max(poll, 1)))):
        if attempt and time.monotonic() >= deadline:
            break
        state = unit_state(key, runner, timeout=max(1, deadline - time.monotonic()))
        if state in DEAD_STATES:
            try:
                with unit_lock(key):
                    if _finish_pause(key, holder):
                        stamp = dict(pending, confirmed_at=int(clock()))
                        projlib.write_state(hold_path(key), stamp)
                        return {"ok": True, "problems": [], "paused": stamp, "confirmed": True, "stopped": stopped}
                    problem = "%s stopped but its run lease could not be released: retry the pause" % key
            except UnitLockBusy as busy:
                problem = str(busy)
            return {"ok": True, "problems": [problem], "paused": pending, "confirmed": False, "stopped": stopped}
        if state in LIVE_STATES and not stop_attempted:
            stop_attempted = True
            rc, _out, _err = runner(["systemctl", "stop", unit_name(key)], timeout=max(1, deadline - time.monotonic()))
            stopped = rc == 0
        sleep(max(0, min(poll, deadline - time.monotonic())))
    problem = ("%s stop could not be verified: retry the pause" if state == "unknown"
               else "%s is still stopping: retry the pause once it is a dead unit") % key
    return {"ok": True, "problems": [problem], "paused": pending, "confirmed": False, "stopped": stopped}


def resume(key, holder, runner=projlib.run, reg=None):
    """The holder's lift: the hold comes off and that is all - no run starts at once, the unit's own schedule (or the owner's start)
    brings the next one. Under the unit's lock: a start that commits while it is lifting sees the hold, one that commits after it sees
    it gone. The unit must be a dead one first - asked by its exact unit name, the one the key names now: a stop that is still running
    keeps the hold. The lift is by the same name, and only by it. {ok, problems, paused}."""
    reg = reg or projectsource.registry()
    unit = reg["units"].get(key) or {}
    if unit.get("kind") != "rclone":
        return {"ok": False, "problems": ["%s is not an rclone unit" % key], "paused": None}
    holder = str(holder or "").strip()
    try:
        with unit_lock(key, pause_operation=True), unit_lock(key):
            held = hold(key)
            if not held.get("by"):
                return {"ok": False, "problems": ["%s is not paused" % key], "paused": None}
            if held["by"] != holder:
                return {"ok": False, "problems": ["%s is paused by %s: only that holder lifts it" % (key, held["by"])], "paused": held}
            state = unit_state(key, runner)
            if state == "unknown":
                return {"ok": False, "problems": ["%s stop could not be verified: retry resume" % key], "paused": held}
            if state not in DEAD_STATES:
                return {"ok": False, "problems": ["%s is still stopping: resume once it is a dead unit" % key], "paused": held}
            if not _finish_pause(key, holder):
                return {"ok": False, "problems": ["%s stopped but its run lease could not be released" % key], "paused": held}
            try:
                os.remove(projlib.state_path(hold_path(key)))
            except OSError as error:
                return {"ok": False, "problems": ["%s could not lift the hold: %s" % (key, error)], "paused": held}
    except UnitLockBusy as busy:
        return {"ok": False, "problems": [str(busy)], "paused": hold(key)}
    return {"ok": True, "problems": [], "paused": None}


def status(runner=projlib.run):
    """{unit: record + running + paused} of every rclone unit (the Sync tab and the inbox's conflict cards): the hold, when there is
    one, is the unit's own state, shown beside the record it holds."""
    out = {}
    for key in sorted(rclone_units()):
        held = record(key)
        held_hold = hold(key)
        if held_hold.get("by"):
            held["paused"] = held_hold
        held["running"] = held.get("state") in ("queued", "running") and active(key, runner)
        if held.get("state") in ("queued", "running") and not held["running"]:
            held["state"] = "failed"
            held["error"] = held.get("error") or "the run ended without a record (killed, or out of time)"
        out[key] = held
    return out


# ---------------------------------------------------------------------------------------------------- conflicts

def resolve(key, choice, runner=projlib.run, now=None):
    """The owner's answer for every conflict of the unit: keep the server's copy (the far side's goes to the backup dir), keep the far side's
    (the server's goes there), or keep both (the far side's gets a plain name). The next run carries it to the far side."""
    now = time.time() if now is None else now
    if choice not in ("keep-server", "keep-far", "keep-both"):
        return {"ok": False, "problems": ["keep-server, keep-far or keep-both"]}
    root = rigconf.app_host_projects_root()
    run = str(os.getpid())
    try:
        with unit_lock(key):
            held_hold = hold(key)
            if held_hold.get("by"):
                return {"ok": False, "problems": ["%s is paused by %s: lift the pause first" % (key, pause_holder(held_hold))]}
            if active(key, runner):
                return {"ok": False, "problems": ["%s runs now: answer after the run" % key]}
            held = projectsource.lease_take(root, key, "rig-projsync-resolve", run, 10, now)
            if held:
                return {"ok": False, "problems": ["the unit is held: %s" % held]}
            try:
                return _resolve_locked(root, key, choice, now)
            finally:
                projectsource.lease_drop(root, key, run)
    except UnitLockBusy as busy:
        return {"ok": False, "problems": [str(busy)]}


def _resolve_locked(root, key, choice, now):
    local, stamp = os.path.join(root, key), datetime.datetime.fromtimestamp(now).strftime("%Y-%m-%d-resolved-%H%M")
    keep = os.path.join(root, ".rig-sync-backup", key, stamp)
    done = []
    for rel in conflicts(local):
        path, base = os.path.join(local, rel), os.path.join(local, CONFLICT.sub("", rel, count=1))
        if choice == "keep-both":
            stem, ext = os.path.splitext(base)
            both = "%s.far-%s%s" % (stem, datetime.datetime.fromtimestamp(now).strftime("%Y%m%d-%H%M"), ext)
            fs.move(path, os.path.dirname(both), os.path.basename(both))
        else:
            loser = path if choice == "keep-server" else base
            if os.path.exists(loser):
                os.makedirs(os.path.dirname(os.path.join(keep, rel)), exist_ok=True)
                shutil.move(loser, os.path.join(keep, os.path.relpath(loser, local)))
            if choice == "keep-far":
                fs.move(path, os.path.dirname(base), os.path.basename(base))
        done.append(rel)
    save(key, {"conflicts": conflicts(local), "resolved": {"at": int(now), "choice": choice, "files": len(done)}})
    return {"ok": True, "problems": [], "resolved": done}


# ---------------------------------------------------------------------------------------------------- the schedule and the notices

def due(unit, held, now, zone=""):
    """True when the unit's schedule says a run is owed: `every` after the last start, or a daily HH:MM (the owner's zone) not run since. A
    paused unit is owed nothing: its holder has it, and the resume is what brings the schedule back."""
    if held.get("paused"):
        return False
    every = str(unit.get("every") or "manual")
    last = float(held.get("started") or 0)
    if unit.get("mode", "none") == "none" or every == "manual" or held.get("state") in STUCK + ("queued", "running"):
        return False
    if every in EVERY_STEP:
        return now - last >= EVERY_STEP[every]
    hour, minute = (int(x) for x in every.split()[1].split(":"))
    try:
        import zoneinfo
        tz = zoneinfo.ZoneInfo(zone) if zone else None
    except (ImportError, KeyError, ValueError):
        tz = None
    here = datetime.datetime.fromtimestamp(now, tz)
    slot = here.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if slot > here:
        slot -= datetime.timedelta(days=1)
    return last < slot.timestamp()


def incident(held, now):
    """What about this unit needs the owner now ("" when nothing): an abort on max-delete, a resync due, three failures in a row, a day with no
    good run, new conflicts. The key a notice is told once by."""
    state = held.get("state")
    if state in STUCK:
        return state
    if state == "failed" and int(held.get("fails_in_row") or 0) >= 3:
        return "failed3"
    if state == "failed" and held.get("last_ok") and now - float(held["last_ok"]) > 86400:
        return "stale"
    if held.get("conflicts"):
        return "conflicts-" + hashlib.md5("\n".join(held["conflicts"]).encode("utf-8")).hexdigest()[:8]
    return ""


WORDS = {"blocked": "aborted: more deletions than the unit allows (max-delete). Nothing was changed; look at the Sync tab before a resync.",
         "needs_resync": "bisync needs a resync (its listings are gone or a filter changed). Run the resync dry run on the Sync tab first.",
         "failed3": "failed three times in a row.", "stale": "has had no good run for a day.",
         "conflicts": "has files changed on both sides: decide on the panel (keep the server's, the far side's, or both)."}


def tell(key, held, what, runner=projlib.run):
    text = "rig-projsync: unit %s %s %s" % (key, WORDS[what.split("-")[0]], ("Last error: " + held.get("error", ""))[:300] if held.get("error") else "")
    if not os.path.exists(NOTIFY):
        return False
    return runner(["/usr/bin/python3", NOTIFY, "--quiet", "--source", "rig-projsync", "--category", "infra",
                   "--kind", "projsync-%s-%s" % (what.split("-")[0], slug(key)), text.strip()], timeout=90)[0] == 0


def tick(runner=projlib.run, now=None):
    """The timer's pass: notices for what needs the owner, then the units that are due, at most AT_ONCE running. [line]."""
    now = time.time() if now is None else now
    reg = projectsource.registry()
    zone = str(projlib.read_json(projectsource.COPY).get("zone") or "")
    lines, held = [], status(runner)
    for key, rec in sorted(held.items()):
        if rec.get("paused"):                                                     # the holder has the unit: no notices for it while it is held
            continue
        what = incident(rec, now)
        if what and rec.get("told") != what and tell(key, rec, what, runner):
            save(key, {"told": what})
            lines.append("told  %s %s" % (key, what))
        elif not what and rec.get("told"):
            save(key, {"told": ""})
    running = sum(1 for rec in held.values() if rec.get("running"))
    for key, unit in sorted(rclone_units(reg).items()):
        if running >= AT_ONCE:
            break
        if due(unit, held.get(key) or {}, now, zone):
            answer = start(key, "run", runner, reg)
            lines.append("start %s %s" % (key, "ok" if answer["ok"] else "; ".join(answer["problems"])))
            running += answer["ok"]
    return lines


TIMER = "rig-projsync.timer"


def apply_timer(runner=projlib.run):
    """The timer on while any rclone unit has a mode, off otherwise (`rig-projects sync apply`, after the panel saved a unit)."""
    wanted = any(u.get("mode", "none") != "none" for u in rclone_units().values())
    rc, _out, err = runner(["systemctl", "enable" if wanted else "disable", "--now", TIMER])
    return {"ok": rc == 0, "timer": wanted, "problems": [] if rc == 0 else [err[:200]]}


def preflight(spec, rc_size, root=None):
    """A copy from a storage fits this host: its size (`projstore.size`) against the free space less DISK_RESERVE_GB. {ok, bytes, free, ...}."""
    root = root or rigconf.app_host_projects_root()
    got = rc_size(spec)
    if not got.get("ok"):
        return got
    disk = os.statvfs(root)
    free, reserve = disk.f_bavail * disk.f_frsize, DISK_RESERVE_GB * 1024 ** 3
    fits = got["bytes"] <= free - reserve
    return dict(got, free=free, reserve=reserve, ok=fits,
                problems=[] if fits else ["%s holds %d MB; this host has %d MB free and keeps %d GB in reserve" % (
                    spec, got["bytes"] // 2 ** 20, free // 2 ** 20, DISK_RESERVE_GB)])
