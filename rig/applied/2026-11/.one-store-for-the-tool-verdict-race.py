"""Prove the two writers of `bench-big.json` cannot lose each other's data - and that they used to.

Read-only about the real store: it is copied to /tmp and every write in this script goes to the copy.
What is exercised is the real code - `tool_probe.update_store` and `model-context-bench.merge_record`,
imported from the installed files, not re-implemented here.

Three parts:

  1. the schedules, quoted, that say the two processes can genuinely overlap;
  2. the old pattern - read the whole store, measure for a while, write the snapshot back - losing a
     concurrent writer's record entirely;
  3. the new pattern - both writers through `update_store` - keeping both, with all 184 records intact.

Run: python3 .one-store-for-the-tool-verdict-race.py
"""
import importlib.machinery
import importlib.util
import json
import multiprocessing
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, "/usr/local/lib/free-llm")
import tool_probe                                                # noqa: E402

REAL = "/etc/litellm/bench-big.json"
COPY = "/tmp/race-store.json"
LOCK = "/tmp/race-store.lock"


def bench_module():
    """The installed `model-context-bench`, imported for its real `merge_record`."""
    spec = importlib.util.spec_from_loader(
        "bench", importlib.machinery.SourceFileLoader("bench", "/usr/local/bin/model-context-bench"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def schedules():
    print("== the two timers, as installed")
    for unit in ("model-bench-refresh.timer", "model-guard-sweep.timer", "model-guard.timer"):
        out = subprocess.run(["systemctl", "cat", unit], capture_output=True, text=True).stdout
        keep = [l for l in out.splitlines()
                if l.startswith(("OnCalendar", "RandomizedDelaySec", "OnUnitActiveSec", "Persistent",
                                 "AccuracySec"))]
        print("   %-28s %s" % (unit, "  ".join(keep)))
    for unit in ("model-bench-refresh.service", "model-guard-sweep.service", "model-guard.service"):
        out = subprocess.run(["systemctl", "show", unit, "-p", "TimeoutStartUSec"],
                             capture_output=True, text=True).stdout.strip()
        print("   %-28s %s" % (unit, out))
    print("   -> the bench starts 04:40..04:50 and may run 30 min; the sweep starts 04:55, inside that")
    print("      window; and the rotation fires every 45 min all day. They overlap. A lock is not")
    print("      theoretical here.")
    print()


def old_writer(path, key, delay):
    """What `model-context-bench` did until 2026-09-10: snapshot, measure for a while, write it all back."""
    store = json.load(open(path, encoding="utf-8"))
    time.sleep(delay)                                             # the measurement loop
    store[key] = {"written_by": "bench (old pattern)"}
    open(path, "w", encoding="utf-8").write(json.dumps(store, ensure_ascii=False, indent=1, sort_keys=True))


def new_writer(path, key, delay, hold=0.0):
    """What both tools do now: everything inside the lock, against the file as it is at that moment."""
    time.sleep(delay)

    def mutate(store):
        if hold:
            time.sleep(hold)                                      # a slow writer holding the lock
        store[key] = {"written_by": key}
        return len(store)

    return tool_probe.update_store(mutate, path=path, lock=LOCK)


def run(label, writer_a, writer_b, expect):
    shutil.copyfile(REAL, COPY)
    base = len(json.load(open(COPY, encoding="utf-8")))
    a = multiprocessing.Process(target=writer_a)
    b = multiprocessing.Process(target=writer_b)
    a.start()
    b.start()
    a.join()
    b.join()
    store = json.load(open(COPY, encoding="utf-8"))
    have = [k for k in ("race:bench", "race:guard") if k in store]
    print("== %s" % label)
    print("   records %d -> %d   keys that survived: %s" % (base, len(store), have or "none"))
    ok = sorted(have) == sorted(expect)
    print("   %s (expected %s)" % ("as expected" if ok else "NOT as expected", expect))
    print()
    return ok


def main():
    # Lambdas as process targets: fork, not spawn or forkserver, which would have to pickle them.
    multiprocessing.set_start_method("fork", force=True)
    schedules()

    # 2. the old pattern: the guard's write lands while the bench is "measuring", and disappears.
    lost = run("the old pattern: snapshot, measure 3 s, write back - a concurrent record is lost",
               lambda: old_writer(COPY, "race:bench", 3.0),
               lambda: new_writer(COPY, "race:guard", 0.5),
               ["race:bench"])

    # 3. the new pattern: both through the lock, both survive - and one of them is slow inside the lock,
    #    which is the case a lock exists for.
    kept = run("the new pattern: both writers through update_store - both records survive",
               lambda: new_writer(COPY, "race:bench", 0.0, hold=2.0),
               lambda: new_writer(COPY, "race:guard", 0.2),
               ["race:bench", "race:guard"])

    # 4. and the real bench merge, run against a record another writer has just added a guard verdict to:
    #    the two sets of fields have to sit on one record without touching each other.
    bench = bench_module()
    shutil.copyfile(REAL, COPY)
    key = "nim|poolside/laguna-xs-2.1"
    tool_probe.update_store(lambda s: s[key].update({"tools_ok_guard": True,
                                                     "tools_guard_note": "tool call",
                                                     "tools_guard_path": "proxy:lane:code"}),
                            path=COPY, lock=LOCK)
    fresh = {"tools_ok": True, "tools_note": "3/3", "tools_rate": 1.0, "tools_path": "proxy:code-fb1",
             "tools_ok_direct": True, "tools_direct_note": "3/3", "tools_direct_rate": 1.0,
             "tools_direct_path": "direct:nim", "tools_fixture": tool_probe.fixture_id(),
             "tools_when": tool_probe.stamp(), "when": tool_probe.stamp(), "big_tries": 0}
    tool_probe.update_store(
        lambda s: s.__setitem__(key, bench.merge_record(s.get(key) or {}, fresh)), path=COPY, lock=LOCK)
    after = json.load(open(COPY, encoding="utf-8"))[key]
    print("== the bench's own merge_record over a record carrying a guard verdict")
    print("   tools_ok        %s" % after.get("tools_ok"))
    print("   tools_ok_direct %s" % after.get("tools_ok_direct"))
    print("   tools_ok_guard  %s   (%s via %s)"
          % (after.get("tools_ok_guard"), after.get("tools_guard_note"), after.get("tools_guard_path")))
    survived = after.get("tools_ok_guard") is True
    print("   %s" % ("the guard verdict survived a bench write"
                     if survived else "THE GUARD VERDICT WAS LOST"))
    print()
    os.remove(COPY)
    print("verdict: old pattern loses a record: %s | new pattern keeps both: %s | fields coexist: %s"
          % (lost, kept, survived))
    return 0 if (lost and kept and survived) else 1


if __name__ == "__main__":
    sys.exit(main())
