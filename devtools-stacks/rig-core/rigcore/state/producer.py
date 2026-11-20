"""`rigcore.state.producer` - the unit that builds the snapshot (`rig-state.service`, design B2). It is its own process so that an NFS hang or a slow canvas
can only make IT late: the panel serves the last file and a build that stops answering misses its watchdog ping and is restarted.

One build = `inputs.gather_inputs` -> `model.build_state` -> `invariants.check_state` (tracked across builds) -> `publish.publish_snapshot`. Builds run every
INTERVAL_S, and sooner after a poke (`publish.poke_producer`), never closer than MIN_GAP_S. After each build the unit pings systemd's watchdog.

Step 3 of the migration: the snapshot is published and nothing reads it for a page. Beside it the unit (1) every SHADOW_EVERY_S compares the model with what
the panel's pages say and logs each task that differs (`shadow`), and (2) computes the act and close plans and logs them, dry (`act`), then follows each plan and says whether the live path did the same act
(`compare`: agree / disagree / live_only, a row each in `shadow.jsonl`, a day's count in `dry-summary.jsonl`). The only files it writes
are `state.json`, `shadow.jsonl`, `dry-pending.json` and `dry-summary.jsonl` (it reads `poke`). When the installed rigcore moves to a new release the unit exits, and systemd starts it on the new code.
"""
import hashlib
import json
import os
import socket
import sys
import time

import rigcore
import rigcore.common.filestore as _fs
import rigcore.state.act as _act
import rigcore.state.compare as _compare
import rigcore.state.inputs as _inputs
import rigcore.state.invariants as _invariants
import rigcore.state.model as _model
import rigcore.state.publish as _publish
import rigcore.state.shadow as _shadow

INTERVAL_S = 20.0
MIN_GAP_S = 5.0
ACTED_FILE = "acted.json"             # the ledger of the act phase (`act.plan_acts`); step 7b writes it, until then it is only read
FAILURE_TOLD_S = 300.0
HEARTBEAT_S = 45.0                    # a build that is still moving pings the watchdog when the last ping is older than this: half the unit's WatchdogSec=90, so a normal pass (wait + build, ~35 s) adds none (`run_producer`)


def tell_systemd(text, environ=None):
    """One datagram to systemd's notify socket (`READY=1`, `WATCHDOG=1`, `STATUS=...`); False when this is not run by systemd."""
    path = (os.environ if environ is None else environ).get("NOTIFY_SOCKET")
    if not path:
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect("\0" + path[1:] if path.startswith("@") else path)
            sock.sendall(text.encode("utf-8"))
        return True
    except OSError:
        return False


def rules_sha():
    """A hash of the model's own files: the snapshot says which rules built it."""
    folder, digest = os.path.dirname(os.path.abspath(__file__)), hashlib.sha1()
    for name in _fs.names(folder, ".py"):
        digest.update(name.encode("utf-8"))
        digest.update(_fs.read_bytes(os.path.join(folder, name), b""))
    return digest.hexdigest()[:12]


def release_of():
    """The installed release of rigcore this process runs from (the real path of the package: the `rigcore` symlink moves with each install)."""
    return os.path.realpath(os.path.dirname(rigcore.__file__))


def build_once(env, folder, memory, now=None):
    """One build, published. `memory` carries the last bundle, the last snapshot and the caches from build to build."""
    started = time.time()
    now = env.now() if now is None else now
    bundle = _inputs.gather_inputs(env, memory.get("bundle"), memory.setdefault("cache", {}), now)
    prev = memory.get("snapshot")
    snapshot = _model.build_state(bundle, prev, now)
    build = int((prev or {}).get("build") or 0) + 1
    snapshot["violations"] = _invariants.track_violations(_invariants.check_state(snapshot, bundle), (prev or {}).get("violations"), build)
    snapshot.update(build=build, rules=memory.get("rules") or rules_sha(), gather_s=bundle["gather_s"], built_ms=int((time.time() - started) * 1000))
    _publish.publish_snapshot(snapshot, folder)
    memory.update(bundle=bundle, snapshot=snapshot, prev=prev)
    return snapshot


def log_dry_acts(folder, snapshot, prev, memory, say=print):
    """Compute the act and close plans of a snapshot built from inputs that were all read, and say each one that is new since the last build. Does nothing else."""
    if not snapshot["inputs_ok"]:
        return []
    acted = _fs.read_json(os.path.join(folder, ACTED_FILE), {}, dict)
    plans = _act.plan_acts(snapshot, prev, acted) + _act.plan_closes(snapshot, snapshot["at"])
    keys = {(p["kind"], p["key"]) for p in plans}
    fresh = [p for p in plans if (p["kind"], p["key"]) not in memory.get("plan_keys", set())]
    memory["plan_keys"] = keys
    for plan in fresh:
        _fs.append_jsonl(os.path.join(folder, _shadow.SHADOW_FILE), {"plan": plan, "dry": True, "at": snapshot["at"], "build": snapshot["build"]}, keep=_shadow.KEEP_ROWS)
        say("dry: would %s %s" % (plan["kind"], plan["key"][:80]))
    _compare.track_plans(folder, snapshot, prev, fresh, memory, say)           # did the live path do the same act (agree / disagree / live_only), a row each in shadow.jsonl
    return fresh


def shadow_pass(folder, snapshot, memory, pages, say=print):
    """Read the pages, log the tasks on which the model answers otherwise. `pages()` returns what `shadow.read_pages` does."""
    recent = memory.setdefault("shadow_recent", [])
    if not recent or recent[-1][0] != float(snapshot["at"]):
        _shadow.remember_build(recent, snapshot)
    diffs, timing = _shadow.drop_timing(_shadow.diff_answers(snapshot, _shadow.page_answers(pages())), recent)
    count = _shadow.log_new_differences(folder, diffs, memory.setdefault("shadow_last", {}), snapshot["at"], snapshot["build"], say)
    standing = _shadow.standing_count(diffs, memory.setdefault("shadow_age", {}))
    if (count, standing, len(timing)) != memory.get("shadow_count"):
        say("shadow: %d of %d open tasks differ from the pages, %d standing (the same for %d passes); %d more say what the model said in the last %d s" % (
            count, len(snapshot["tasks"]), standing, _shadow.STANDING_PASSES, len(timing), int(_shadow.WINDOW_S)))
        memory["shadow_count"] = (count, standing, len(timing))
    return count


def run_producer(env=None, folder=_publish.STATE_DIR, interval=INTERVAL_S, gap=MIN_GAP_S, limit=None, clock=time.time, sleep=time.sleep,
                 notify=tell_systemd, say=None, pages=None):
    """Build, publish, ping, wait for the interval or a poke, again. `limit` stops after that many builds (a test); returns 0."""
    say = say or (lambda text: print(text, flush=True))
    env = env or _inputs.host_env()
    pages = pages or _shadow.read_pages
    memory = {"rules": rules_sha(), "snapshot": _publish.load_snapshot(folder), "plan_keys": set()}
    release, told, told_shadow, builds, shadow_at = release_of(), 0.0, 0.0, 0, 0.0
    pinged = [clock()]

    def ping(text="WATCHDOG=1"):
        pinged[0] = clock()
        notify(text)

    def beat():                                                  # the build and the shadow pass call this as each step ends: moving is alive, only silence is a hang
        if clock() - pinged[0] >= HEARTBEAT_S:
            ping()
    env.beat = beat
    notify("READY=1")
    while limit is None or builds < limit:
        started = clock()
        try:
            snapshot = build_once(env, folder, memory)
            builds += 1
            notify("WATCHDOG=1\nSTATUS=build %d, %d ms, %d tasks, %d standing finding(s)" % (snapshot["build"], snapshot["built_ms"], len(snapshot["tasks"]),
                                                                                        len(_invariants.standing(snapshot["violations"]))))
            try:                                                 # what is only watched never fails a build
                _shadow.remember_build(memory.setdefault("shadow_recent", []), snapshot)
                log_dry_acts(folder, snapshot, memory.get("prev"), memory, say)
                _compare.daily(folder, snapshot["at"], memory, say)          # once a day: the finished days counted, shadow.jsonl cut to 14 days
                if clock() - shadow_at >= _shadow.SHADOW_EVERY_S:
                    shadow_at = clock()
                    shadow_pass(folder, snapshot, memory, lambda: beat() or pages(), say)
                    beat()
            except Exception as error:                           # noqa: BLE001
                if clock() - told_shadow >= FAILURE_TOLD_S:
                    told_shadow = clock()
                    say("rig-state: the shadow pass failed (%s: %s)" % (type(error).__name__, str(error)[:200]))
        except Exception as error:                               # noqa: BLE001 - one bad build says so, keeps the last file and tries again; no ping is sent
            builds += 1
            if clock() - told >= FAILURE_TOLD_S:
                told = clock()
                say("rig-state: the build failed (%s: %s); the last snapshot stays published" % (type(error).__name__, str(error)[:200]))
        if release_of() != release:
            say("rig-state: rigcore moved to a new release; exiting so that systemd starts the unit on it")
            return 0
        if limit is not None and builds >= limit:
            break
        while clock() - started < interval and not (_publish.poke_time(folder) > started and clock() - started >= gap):
            sleep(min(1.0, max(0.05, interval - (clock() - started))))
    return 0


def run_unit_cli(argv=None):
    """`rig-state` : run the unit. `--once` builds one snapshot into `--folder` and says what it holds (a trial; the panel is not asked)."""
    args = list(sys.argv[1:] if argv is None else argv)
    folder = args[args.index("--folder") + 1] if "--folder" in args else os.environ.get("RIG_STATE_DIR", _publish.STATE_DIR)
    if "--summary" in args:
        print(_compare.report_days(folder, int(args[args.index("--days") + 1]) if "--days" in args else 7))
        return 0
    if "--once" in args:
        snapshot = build_once(_inputs.host_env(), folder, {"rules": rules_sha()})
        print("build %d: %d ms (gather %.1f s), %d tasks, %d rooms, counts %s, %d finding(s); written to %s" % (
            snapshot["build"], snapshot["built_ms"], snapshot["gather_s"], len(snapshot["tasks"]), len(snapshot["rooms"]), json.dumps(snapshot["counts"], sort_keys=True),
            len(snapshot["violations"]), os.path.join(folder, _publish.SNAPSHOT)))
        return 0 if snapshot["inputs_ok"] else 1
    return run_producer(folder=folder)


