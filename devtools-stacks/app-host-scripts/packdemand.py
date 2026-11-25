#!/usr/bin/env python3
"""packdemand - toolchain packs on demand on the app host (owner, 2026-11-25; docs/design/2026-10-25-toolchain-packs.md, section 14).

A pack's image (and its cache volumes) is here only while active work needs it. WHAT is needed has ONE source: the rig on CT 109 (its
dispatcher reads the active tasks and the live rooms; this host has no route to the canvas). It is published the way the room roster is
(`.worktrees/.live-rooms`, sk-worktree-rooms): a file `.worktrees/.needed` in the trees root both hosts see, written whole by the dispatcher -

    asof=<epoch>
    grace_days=<packs.idle_evict_days>
    toolchain <pack> last=<epoch the last active task needed it> by=<project/task|->

listing every pack the rig knows (a pinned one, `packs.pinned`, with last=asof). This file only ENFORCES it:

  - `plan_evictions()`  rig-apphost-gc's rule (every hourly run): a listed pack whose `last` is older than the grace goes - its image refs and
               its `rigcache_<pack>_*` volumes, under the pack's own build lock (rigpacks.lock_path, the lock `ensure` takes); the folder stays
               and the next need rebuilds it. Never a pack the file does not list, one a container uses (running or stopped, by image id or by
               the name it was created from), one a stack file names (`rig-php-demo:8.3` of the demo stacks), one being warmed - and nothing at
               all when the file is missing or older than NEEDED_FRESH_S (a writer that stopped is not "nothing is needed").
  - `prewarm()`  the rig's call `sk-run warm toolchain <pack,pack|->` (every live dispatcher pass, for the packs its active tasks need): a pack
               whose image is missing is space-checked FIRST (a refusal is said at once, never a hold that waits for nothing), then queued for
               the warm job; the answer is one line per pack, `toolchain <pack> state=ready|warming|failed|unknown started=<epoch>
               typical_s=<n> why=<text>`, which the dispatcher holds a room's start on.
  - `warm_job()` the background job (its own transient unit `rigpack-warm`, so one at a time): the queued packs, one after another, each
               under the host's exclusive heavy lock (sk-run's `heavy_guard -x`, slotenv.heavy_acquire "x") - a declarative pack not yet
               validated is validated (which builds it), any other is built (rigpacks.ensure, under its own flock).
  - `cold_answer()`  what a room's tool call gets when it meets a missing image (sk-run's `ready`): the warm-up is queued and the call is
               told plainly to wait and retry, never to install the toolchain itself.

    rigpacks.py prewarm <pack,pack|->     the rig's prewarm: space check, queue, one line per pack
    rigpacks.py warm-job                  the background job
    rigpacks.py ready <pack|family>       the tag (exit 0) when the image is here, else the warm-up is queued and the sentence said (exit 3)

Readiness is always asked of the CURRENT tag (packspec.tag: the Dockerfile's md5, which a ship changes). Stdlib only. State in
RIG_PACKS_DEMAND (default /var/lib/rig-packs/demand): warm/<pack>.json.
"""
import fcntl
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.environ.get("SLOTENV_LIB", "/usr/local/lib"))
import filestore as fs  # noqa: E402 - the one way a file of the rig is written
import rigpacks  # noqa: E402 - the packs' owner on this host: which image, built how
from rigpacks import packspec  # noqa: E402

KIND = "toolchain"                  # the resource kind of rigcore.common.ondemand this file answers for
READY, WARMING, FAILED, MISSING, UNKNOWN = "ready", "warming", "failed", "missing", "unknown"
WARM_UNIT = "rigpack-warm"
WARM_LIMIT_S = 3600                 # a warm job (its unit's RuntimeMaxSec) and a `queued`/`building` record older than this is dead
WARM_RETRY_S = 1800                 # a failed warm-up is not queued again sooner: a refused disk floor is not asked every pass
WARM_RETRY_MAX_S = 6 * 3600         # a build that keeps failing waits twice as long each time (the record's `fails`), up to this
JOB_START_GRACE_S = 120             # a queued record younger than this is not yet "no job": systemd-run has just been asked
DEFAULT_TYPICAL_S = 600             # what "typical" says for a pack never measured here
ROSTER_MAX_AGE_S = 3 * 3600         # the room roster's gate (sk-worktree ROSTER_MAX_AGE): an older one names no live room
NEEDED_FRESH_S = 6 * 3600           # a `.needed` file older than this evicts nothing (the roster's gate: sk-worktree ROSTER_MAX_AGE)
DEFAULT_CRIT_FREE_GB = 5            # rig-apphost-gc's DISK_GC_CRIT_FREE_GB: a built-in pack's build may not take the disk under it


def demand_dir():
    return os.environ.get("RIG_PACKS_DEMAND") or os.path.join(os.environ.get("RIG_PACKS_STATE", "/var/lib/rig-packs"), "demand")


def needed_path():
    """The rig's published need: `.needed` in the trees root (sk-worktree's ROOT, the directory both hosts see)."""
    if os.environ.get("SK_NEEDED"):
        return os.environ["SK_NEEDED"]
    root = os.environ.get("SK_ROOT")
    if not root:
        import rigconf
        root = os.path.join(rigconf.app_host_projects_root(), ".worktrees")
    return os.path.join(root, ".needed")


def parse_needed(text):
    """{"asof", "grace_days", "toolchain": {pack: {"last", "by"}}} of a `.needed` text; {} when it has no `asof`. Other kinds are kept by kind."""
    out = {}
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if line.startswith("asof=") and line[5:].isdigit():
            out["asof"] = int(line[5:])
        elif line.startswith("grace_days=") and line[11:].isdigit():
            out["grace_days"] = max(1, int(line[11:]))
        elif line and not line.startswith("#"):
            words = line.split()
            fields = dict(w.split("=", 1) for w in words[2:] if "=" in w)
            if len(words) >= 3 and fields.get("last", "").isdigit():
                out.setdefault(words[0], {})[words[1]] = {"last": int(fields["last"]), "by": fields.get("by", "-")}
    return out if "asof" in out else {}


def read_needed(path=None):
    try:
        with open(path or needed_path(), encoding="utf-8") as handle:
            return parse_needed(handle.read(200000))
    except OSError:
        return {}


def warm_path(name):
    return os.path.join(demand_dir(), "warm", "%s.json" % name)


def warm_record(name):
    try:
        with open(warm_path(name), encoding="utf-8") as handle:
            got = json.load(handle)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def write_warm(name, **fields):
    record = dict(warm_record(name), pack=name, **fields)
    os.makedirs(os.path.dirname(warm_path(name)), exist_ok=True)
    fs.write_json(warm_path(name), record, indent=1, sort_keys=True)
    return record


def image_ready(pack):
    """True when a run of the pack needs no build: its CURRENT tag is here, or it has no Dockerfile (docker pulls a plain base on use)."""
    return not packspec.dockerfile(pack) or rigpacks.has_image(packspec.tag(pack))


def typical_s(record):
    return int(record.get("took_s") or DEFAULT_TYPICAL_S)


def retry_s(record):
    """How long a failed warm-up is not queued again: WARM_RETRY_S, doubled for each failed build in a row (`fails`), up to WARM_RETRY_MAX_S."""
    fails = max(1, int(record.get("fails") or 1))
    return min(WARM_RETRY_MAX_S, WARM_RETRY_S * (2 ** min(fails - 1, 8)))


def _unit_state():
    """systemd's ActiveState of the warm job's unit ("inactive" when it does not exist), or None when systemd cannot be asked."""
    try:
        done = subprocess.run(["systemctl", "show", "-p", "ActiveState", "--value", WARM_UNIT], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def job_running():
    return _unit_state() in ("active", "activating", "deactivating", "reloading")


def job_alive():
    """False only when the warm job's unit is known to be gone; True when it runs or when systemd cannot be asked (then a record is trusted
    for WARM_LIMIT_S, as before)."""
    state = _unit_state()
    return state is None or state in ("active", "activating", "deactivating", "reloading")


def pack_state(pack, now=None, ready=None):
    """{"state", "started", "typical_s", "why"}: ready; warming (queued or building, not older than WARM_LIMIT_S, and a job is there to do it);
    failed (its last warm-up failed less than retry_s() ago, or was refused for space); missing (nothing is preparing it - which is also a
    queued record whose job is gone: it is queued again at once, not after WARM_LIMIT_S)."""
    now = time.time() if now is None else now
    record = warm_record(pack["name"])
    out = {"state": MISSING, "started": int(record.get("started") or 0), "typical_s": typical_s(record), "why": str(record.get("why") or "")}
    if (image_ready(pack) if ready is None else ready):
        out["state"] = READY
    elif record.get("state") in ("queued", "building") and now - float(record.get("started") or 0) < WARM_LIMIT_S and (
            now - float(record.get("started") or 0) < JOB_START_GRACE_S or job_alive()):
        out["state"] = WARMING
    elif record.get("state") == FAILED and now - float(record.get("finished") or 0) < retry_s(record):
        out["state"] = FAILED
    return out


def _crit_free_gb():
    try:
        import rigconf
        return max(1, int(rigconf.get("DISK_GC_CRIT_FREE_GB") or DEFAULT_CRIT_FREE_GB))
    except Exception:  # noqa: BLE001 - no rigconf, or a nonsense value: the default floor
        return DEFAULT_CRIT_FREE_GB


def space_refusal(pack, free_gb=None):
    """"" when the build may take the disk, else why not. A declarative pack keeps validation's rule (packrun.space_ok: DISK_GC_MIN_FREE_GB, 15,
    stays free after its image and caches); a built-in pack (node, php) may not take the disk under the critical floor (DISK_GC_CRIT_FREE_GB, 5) -
    the rule its first-use build never had, kept low so that a node or php room is not refused where it ran before."""
    import packrun
    free = shutil.disk_usage("/").free / 1e9 if free_gb is None else free_gb
    floor = _crit_free_gb() if pack["runner"] else packrun._min_free_gb()
    if free - packrun.space_need_gb(pack) >= floor:
        return ""
    return "the disk floor refuses it: %.1f GB free, the pack needs %.1f GB and %d GB must stay free" % (free, packrun.space_need_gb(pack), floor)


def _spawn():
    """The warm job, detached from the caller (sk-run's ssh call returns at once): one transient unit, so one job at a time. A unit already
    running answers an error here, which is right: that job reads the queue again before it ends and takes the new pack. Any other refusal
    raises (the queued records then end `failed` with the reason)."""
    done = subprocess.run(["systemd-run", "--no-block", "--collect", "--unit", WARM_UNIT, "--property", "RuntimeMaxSec=%d" % WARM_LIMIT_S,
                           "/usr/bin/python3", os.path.join(HERE, "rigpacks.py"), "warm-job"], capture_output=True, text=True, timeout=60)
    if done.returncode != 0 and not job_running():
        raise RuntimeError("systemd-run exited %d: %s" % (done.returncode, " ".join((done.stderr or done.stdout or "").split())[:120]))



def queue_warm(packs, now=None, spawn=None, free_gb=None):
    """Space-check each pack, then queue it (its `started` is now) and start the job once. A pack the disk floor refuses is recorded failed at
    once, with the reason - the hold says it now, not after a job that could only fail."""
    now = int(time.time() if now is None else now)
    queued = []
    for pack in packs:
        why = space_refusal(pack, free_gb)
        if why:
            write_warm(pack["name"], state=FAILED, finished=now, why=why)
        else:
            write_warm(pack["name"], state="queued", started=now, why="")
            queued.append(pack["name"])
    if queued:
        try:
            (spawn or _spawn)()
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            for name in queued:
                write_warm(name, state=FAILED, finished=now, why="the warm-up did not start: %s" % str(error)[:160])
    return queued


def answer_line(name, said):
    return "%s %s state=%s started=%d typical_s=%d why=%s" % (KIND, name, said["state"], said["started"], said["typical_s"],
                                                              " ".join(str(said.get("why") or "-").split())[:200] or "-")


def prewarm(names, now=None, spawn=None, packs=None, free_gb=None):
    """The rig's prewarm: [answer line] for each named pack (`unknown` for a name no pack of this host has); a missing image is queued."""
    now = int(time.time() if now is None else now)
    packs = packspec.installed() if packs is None else packs
    known = [n for n in names if packs.get(n) and not packs[n].get("broken")]
    said = {n: pack_state(packs[n], now) for n in known}
    queue_warm([packs[n] for n in known if said[n]["state"] == MISSING], now, spawn, free_gb)
    for name in known:
        if said[name]["state"] == MISSING:
            said[name] = pack_state(packs[name], now, ready=False)
    unknown = {"state": UNKNOWN, "started": 0, "typical_s": 0, "why": "no pack of this name is installed here"}
    return [answer_line(name, said.get(name, unknown)) for name in names]


def _utc(epoch):
    return time.strftime("%H:%M UTC", time.gmtime(epoch)) if epoch else "just now"


def cold_answer(name, now=None, spawn=None):
    """None when the pack's image is here (or `name` is no pack: the caller's own refusal says that); else the warm-up is queued when nothing
    is preparing it, and the sentence a room's tool call answers with."""
    now = int(time.time() if now is None else now)
    pack = rigpacks.pack_of(name)
    if pack is None:
        return None
    said = pack_state(pack, now)
    if said["state"] == READY:
        return None
    if said["state"] == MISSING:
        queue_warm([pack], now, spawn)
        said = pack_state(pack, now, ready=False)
    if said["state"] == FAILED:
        return ("toolchain %s could not be prepared (%s; at %s) and the rig retries it; wait and retry later, do not install it yourself or work "
                "around it" % (pack["name"], said["why"] or "no reason recorded", _utc(int(warm_record(pack["name"]).get("finished") or 0))))
    return ("toolchain %s is being prepared (started %s, typical %d min); wait and retry, do not install it yourself or work around it"
            % (pack["name"], _utc(said["started"]), max(1, round(said["typical_s"] / 60.0))))


# ---- the warm job ------------------------------------------------------------------------------------------------------------------

def build_one(pack):
    """(ok, why) of one warm-up. The image build runs under the host's exclusive heavy lock (a build is the heaviest thing here; sk-run's
    heavy_guard -x), released before the fixtures run: validation runs each suite through its own heavy_acquire (packrun._one), on a new fd of
    the same lock file, which would wait for this job's own hold. A declarative pack with no passing record is then validated (the image is
    here, so that is its fixtures), any other is only ensured."""
    import packrun
    import slotenv
    why = space_refusal(pack)
    if why:
        return False, why
    try:
        ticket = slotenv.heavy_acquire("rigpack-warm:%s" % pack["name"], mode="x")
        try:
            rigpacks.ensure(pack["name"])
        finally:
            slotenv.heavy_release(ticket)
        if not pack["runner"] and packrun.validated(pack) is None:
            return packrun.validate(pack["name"], notify_fail=True, gc=False)
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:        # a TimeoutError of the heavy queue is an OSError
        return False, str(error)[:300]
    return True, ""


def queued(now=None, packs=None):
    """The packs to warm now: queued (or a building one whose job died), image missing; the longest-waiting first."""
    now = time.time() if now is None else now
    packs = packspec.installed() if packs is None else packs
    out = []
    for name, pack in packs.items():
        if pack.get("broken"):
            continue
        record = warm_record(name)
        if record.get("state") in ("queued", "building") and not image_ready(pack) and now - float(record.get("started") or 0) < WARM_LIMIT_S:
            out.append((int(record.get("started") or 0), name))
    return [name for _at, name in sorted(out)]


def warm_job(now_fn=time.time, build=None, packs=None):
    """The job: build what `queued` names, one at a time, re-reading the queue after each so a pack queued meanwhile is built by this same job."""
    done = set()
    packs = packspec.installed() if packs is None else packs
    build = build or build_one
    for _round in range(2 * max(1, len(packs))):
        todo = [n for n in queued(now_fn(), packs) if n not in done]
        if not todo:
            return 0
        name = todo[0]
        started = int(now_fn())
        write_warm(name, state="building", started=started, why="")
        print("rigpacks: warming %s (%s)" % (name, packspec.tag(packs[name])), flush=True)
        try:
            ok, why = build(packs[name])
        except Exception as error:  # noqa: BLE001 - whatever stops one build: the record ends `failed`, never stuck at `building`
            ok, why = False, "%s: %s" % (type(error).__name__, str(error)[:200])
        took = int(now_fn()) - started
        if ok:
            write_warm(name, state=READY, finished=int(now_fn()), took_s=max(1, took), why="", tag=packspec.tag(packs[name]), fails=0)
        else:
            write_warm(name, state=FAILED, finished=int(now_fn()), why=why, fails=int(warm_record(name).get("fails") or 0) + 1)
        print("rigpacks: %s %s in %d s%s" % (name, "ready" if ok else "FAILED", took, "" if ok else ": " + why), flush=True)
        done.add(name)
    return 0


# ---- eviction (rig-apphost-gc) -----------------------------------------------------------------------------------------------------

def pack_refs(pack):
    """The image names that ARE the pack: its current tag and its stable names."""
    return {r for r in [packspec.tag(pack)] + list(pack["image"]["aliases"]) if r}


def _named(ref, named):
    repo = ref.rsplit(":", 1)[0] if ":" in ref.rsplit("/", 1)[-1] else ref
    return ref in named or (ref.endswith(":latest") and repo in named)


def roster_path():
    """The room roster sk-worktree-rooms publishes beside `.needed`: `asof=<epoch>`, then one conversation id a line."""
    return os.environ.get("SK_ROSTER") or os.path.join(os.path.dirname(needed_path()), ".live-rooms")


def live_room_packs(packs, now, roster=None, trees=None):
    """{pack: "a live room's project (<project>) needs it"} for every pack the projects of the live rooms resolve to (their trees are
    `<trees>/<conversation id>/<project>`), or None when the roster is missing or older than ROSTER_MAX_AGE_S: a writer that stopped says nothing
    of which rooms exist, so the caller evicts nothing then."""
    roster = roster or roster_path()
    trees = trees or os.path.dirname(roster)
    try:
        with open(roster, encoding="utf-8") as handle:
            lines = [w.strip() for w in handle.read(2000000).splitlines()]
    except OSError:
        return None
    asof = next((int(w[5:]) for w in lines if w.startswith("asof=") and w[5:].isdigit()), 0)
    if not asof or now - asof > ROSTER_MAX_AGE_S:
        return None
    out = {}
    for room in sorted({w for w in lines if w and not w.startswith("asof=") and "/" not in w and not w.startswith(".")}):
        try:
            projects = sorted(os.listdir(os.path.join(trees, room)))
        except OSError:
            continue
        for project in projects:
            tree = os.path.join(trees, room, project)
            if project.startswith(".") or not os.path.isdir(tree):
                continue
            try:
                resolved, _refused = packspec.resolve_project(tree, packs=packs)
            except Exception:  # noqa: BLE001 - a tree that cannot be read keeps nothing: its pack is judged by `.needed` alone
                continue
            for name, _folder in resolved:
                out.setdefault(name, "a live room's project (%s) needs it" % project)
    return out


def plan_evictions(packs, needed, now, used_refs, named_refs, warming=(), live=None):
    """([(pack, why)] to evict, {pack: why kept}). Pure. `needed`: read_needed(); `used_refs`: every image name a container (running or
    stopped) uses or was created from; `named_refs`: what the stack files name; `warming`: packs being prepared; `live`: {pack: why} of the
    packs the projects of the live rooms need (live_room_packs) - kept whatever `.needed` says (a stale or off-pass `.needed` must not take a
    working room's toolchain)."""
    live = live or {}
    asof = float(needed.get("asof") or 0)
    if not asof or now - asof > NEEDED_FRESH_S:
        return [], {"*": "the rig's .needed is %s: nothing is evicted" % ("missing" if not asof else "%.1f h old" % ((now - asof) / 3600.0))}
    grace = int(needed.get("grace_days") or 1) * 86400
    listed = needed.get(KIND) or {}
    evict, kept = [], {}
    for name, pack in sorted(packs.items()):
        if pack.get("broken"):
            continue
        refs = pack_refs(pack)
        if name not in listed:
            kept[name] = "the rig does not list it"
        elif refs & set(used_refs):
            kept[name] = "a container uses it (%s)" % ", ".join(sorted(refs & set(used_refs)))
        elif any(_named(r, named_refs) for r in refs):
            kept[name] = "a stack file names it"
        elif name in live:
            kept[name] = live[name]
        elif name in warming:
            kept[name] = "it is being prepared"
        elif now - listed[name]["last"] < grace:
            kept[name] = "needed %.1f h ago (kept %d days)" % ((now - listed[name]["last"]) / 3600.0, grace // 86400)
        else:
            evict.append((name, "no active task needed it for %.1f days (kept %d days)" % ((now - listed[name]["last"]) / 86400.0, grace // 86400)))
    return evict, kept


def evict_refs(evicted, packs):
    """The image refs that go with the evicted packs: their tags, stable names, bases and build stages - less every ref a kept pack names."""
    gone = set(evicted)
    kept = packspec.keep_refs({n: p for n, p in packs.items() if n not in gone})
    return packspec.keep_refs({n: p for n, p in packs.items() if n in gone}) - kept


def cache_volumes(evicted, volumes):
    """The `rigcache_<pack>_*` volumes of the evicted packs among `volumes` (a pack name has no `_`, so the prefix is exact)."""
    return sorted(v for v in volumes for n in evicted if v.startswith("rigcache_%s_" % n))


def warming_now(packs, now=None):
    return {n for n, p in packs.items() if not p.get("broken") and pack_state(p, now)["state"] == WARMING}


def try_pack_lock(name):
    """The pack's build lock (rigpacks.lock_path: the flock `ensure` builds under), taken without waiting: a handle to close when done, or None
    when a build holds it - the GC then leaves that pack for its next run."""
    path = rigpacks.lock_path(name)
    handle = open(path, "a+")                                         # kernel-interface: the image build lock file, a flock target
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)            # kernel-interface: the image build lock
    except OSError:
        handle.close()
        return None
    return handle


# ---- the command line (rigpacks.py hands these verbs over) -------------------------------------------------------------------------

def main(argv):
    verb, rest = argv[0], argv[1:]
    if verb == "prewarm":
        names = [] if not rest or rest[0] == "-" else [n for n in rest[0].split(",") if n]
        if any(not packspec.NAME.fullmatch(n) for n in names):
            print("rigpacks: prewarm takes pack names (a-z, 0-9), comma-separated, or -", file=sys.stderr)
            return 2
        lines = prewarm(names)
        if lines:
            print("\n".join(lines))
        return 0
    if verb == "warm-job":
        return warm_job()
    if verb == "ready":
        if not rest:
            print("rigpacks: ready <pack|family>", file=sys.stderr)
            return 2
        said = cold_answer(rest[0])
        if said:
            print(said)
            return 3
        try:
            print(rigpacks.ensure(rest[0], log=lambda text: print("rigpacks: " + text, file=sys.stderr)))
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            print("rigpacks: %s" % error, file=sys.stderr)
            return 1
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
