#!/usr/bin/env python3
"""One `model-plan` run in a closed world: the runner of the golden test (tests/test_model_plan_golden.py).

    python run_plan.py ROOT [--spend NAME] [--cover FILE] -- MODEL-PLAN ARGUMENTS...

ROOT holds `live/` (a copy of the gateway's stores, see tests/golden/fixture) and `run/`. What is stubbed, and why:

  * every path under `/etc/litellm` reads and writes ROOT/live (the paths the planner derives from LITELLM_CONFIG already do; the
    literal ones are redirected here, so this runner works for the planner before and after its constants are unified);
  * `/usr/local/bin/model-probe` and `/usr/local/bin/model-score` are the stubs in tests/golden/stubs (recorded verdicts: a pure
    function of the route, never a live call);
  * `subprocess.run` answers `diff -u` (difflib, no timestamps), `rig-notify` (logged), `litellm-reload` (logged), `psql`
    (the recorded spend-log rows named by --spend) and `su postgres -c psql` (the recorded `served` rows of the same file: lane_served); any other
    command is an error, so a new live call cannot slip in;
  * the clock is frozen (time, datetime), the network is shut, and a write outside ROOT is an error;
  * `rigcore` is the checkout's own, `capability_carry.ask_live` and `copilot_quota.probe_call` (the two live tool-call
    probes) answer from a table.

MODEL_PLAN_LAUNCHER=<path> runs the planner the way the gateway does from the split on: the launcher (core/litellm/model-plan-launcher)
is executed, and it imports the entry of the installed release `MODELPLAN_LIB` names; the case then proves the install, not only the file.

Everything the run says and writes ends in ROOT (stdout and stderr go to the caller; ROOT/calls.log holds the logged calls), so the
caller can compare the whole tree. The exit code is the planner's own.
"""
import builtins
import datetime as _datetime
import difflib
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
LITELLM = os.path.join(REPO, "core", "litellm")                  # the planner is part of the pinned core
CORE_LIB = os.path.join(REPO, "core", "lib")                      # its shared libraries (filestore, tool_probe, budget_gate, ...): beside the tools on a host
STUBS = os.path.join(HERE, "stubs")
NOW = 1788791400.0                       # 2026-09-07 14:30 UTC: a little after the newest verdict in the fixture's probe.json


def parse(argv):
    root, spend, cover, rest = None, "quiet", None, []
    args = list(argv)
    while args:
        a = args.pop(0)
        if a == "--":
            rest = args
            break
        if a == "--spend":
            spend = args.pop(0)
        elif a == "--cover":
            cover = args.pop(0)
        else:
            root = a
    return os.path.realpath(root), spend, cover, rest


ROOT, SPEND, COVER, ARGS = parse(sys.argv[1:])
LIVE = os.path.join(ROOT, "live")
CALLS = os.path.join(ROOT, "calls.log")
PLANNER = os.environ.get("MODEL_PLAN_UNDER_TEST", os.path.join(LITELLM, "model-plan"))

# ---------------------------------------------------------------------------------------------------- the environment
for name in list(os.environ):
    if name.startswith(("LITELLM", "QUOTA", "PROVIDER", "PLAN_", "ANSWER_", "SLOW_", "STEP_", "RIG_")) or name.endswith("_FILE"):
        del os.environ[name]
os.environ.update({
    "LITELLM_CONFIG": os.path.join(LIVE, "config.yaml"),
    "LITELLM_POLICY": os.path.join(LIVE, "providers.yaml"),
    "LITELLM_PLAN_LOCK": os.path.join(ROOT, "run", "model-plan.lock"),
    "LITELLM_PLAN_LOCK_WAIT": "0",
    "LITELLM_REGISTRY": os.path.join(LIVE, "providers-registry.json"),
    "TZ": "UTC",
})
time.tzset()
sys.modules["rigcore"] = None            # the gateway host has no rigcore: gateway_store then reads filestore.py, as on 104
sys.path.insert(0, CORE_LIB)
sys.path.insert(0, LITELLM)


# ---------------------------------------------------------------------------------------------------- paths and writes
def remap(path):
    if isinstance(path, bytes):
        path = os.fsdecode(path)
    if not isinstance(path, str):
        return path
    if path == "/etc/litellm" or path.startswith("/etc/litellm/"):
        return LIVE + path[len("/etc/litellm"):]
    if path.startswith("/usr/local/bin/"):
        stub = os.path.join(STUBS, path[len("/usr/local/bin/"):])
        return stub if os.path.exists(stub) else os.path.join(ROOT, "absent", os.path.basename(path))
    if path.startswith(("/usr/local/lib/free-llm", "/run/")):
        return os.path.join(ROOT, "absent", path.lstrip("/"))
    return path


def inside(path):
    real = os.path.realpath(path)
    return real == ROOT or real.startswith(ROOT + os.sep) or real == os.devnull


_open, _exists, _isfile, _isdir = builtins.open, os.path.exists, os.path.isfile, os.path.isdir
_replace, _rename, _os_open = os.replace, os.rename, os.open


def guarded_open(file, mode="r", *a, **k):
    if isinstance(file, (str, bytes, os.PathLike)):
        file = remap(os.fspath(file))
        if any(c in str(mode) for c in "wax+") and not inside(file):
            raise AssertionError("golden: a write outside the root: %s" % file)
    return _open(file, mode, *a, **k)


def guarded_os_open(path, flags, *a, **k):
    path = remap(os.fspath(path))
    if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC) and not inside(path):
        raise AssertionError("golden: a write outside the root: %s" % path)
    return _os_open(path, flags, *a, **k)


def guarded_move(real):
    def move(src, dst, *a, **k):
        for path in (src, dst):
            if not inside(remap(os.fspath(path))):
                raise AssertionError("golden: a rename outside the root: %s" % path)
        return real(remap(os.fspath(src)), remap(os.fspath(dst)), *a, **k)
    return move


def remapped(real, writes=False):
    def call(path, *a, **k):
        if isinstance(path, (str, bytes, os.PathLike)):
            path = remap(os.fspath(path))
            if writes and not inside(path):
                raise AssertionError("golden: a change outside the root: %s" % path)
        return real(path, *a, **k)
    return call


builtins.open = io.open = guarded_open
os.path.exists = remapped(_exists)
os.path.isfile = remapped(_isfile)
os.path.isdir = remapped(_isdir)
os.replace, os.rename, os.open = guarded_move(_replace), guarded_move(_rename), guarded_os_open
for _name in ("stat", "lstat", "listdir", "scandir", "access"):
    setattr(os, _name, remapped(getattr(os, _name)))
for _name in ("makedirs", "mkdir", "remove", "unlink", "chmod", "utime", "rmdir"):
    setattr(os, _name, remapped(getattr(os, _name), writes=True))


class Loader(importlib.machinery.SourceFileLoader):
    def __init__(self, fullname, path):
        super().__init__(fullname, remap(path))


importlib.machinery.SourceFileLoader = Loader

# ---------------------------------------------------------------------------------------------------- the clock, the network
time.time = lambda: NOW


class _DateTime(_datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(NOW, tz)

    @classmethod
    def utcnow(cls):
        return cls.utcfromtimestamp(NOW)

    @classmethod
    def today(cls):
        return cls.fromtimestamp(NOW)


class _Date(_datetime.date):
    @classmethod
    def today(cls):
        return cls.fromtimestamp(NOW)


_datetime.datetime, _datetime.date = _DateTime, _Date


def _no_network(*a, **k):
    raise AssertionError("golden: a network call")


import socket  # noqa: E402
socket.socket.connect = _no_network
socket.create_connection = _no_network
socket.getaddrinfo = _no_network


# ---------------------------------------------------------------------------------------------------- subprocess
def log(line):
    with _open(CALLS, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def spend_rows():
    path = os.path.join(STUBS, "spend-%s.json" % SPEND)
    with _open(path, encoding="utf-8") as fh:
        return json.load(fh)


def fake_run(argv, *a, **k):
    if isinstance(argv, str):
        raise AssertionError("golden: a shell command: %s" % argv)
    argv = [str(x) for x in argv]
    head = os.path.basename(argv[0])
    done = subprocess.CompletedProcess(argv, 0, "", "")
    if head == "diff":
        old, new = remap(argv[-2]), remap(argv[-1])
        with _open(old, encoding="utf-8") as fh:
            before = fh.read().splitlines()
        with _open(new, encoding="utf-8") as fh:
            after = fh.read().splitlines()
        lines = difflib.unified_diff(before, after, argv[-2], argv[-1], lineterm="")
        done.stdout = "\n".join(lines) + "\n"
        done.returncode = 1 if before != after else 0
    elif head == "rig-notify":
        log("notify: " + " ".join(argv[1:]))
    elif head == "litellm-reload":
        log("reload: " + " ".join(argv[1:]))
    elif head == "psql":
        sql = argv[argv.index("-c") + 1]
        rows = spend_rows()
        if "-- per-lane" in sql:
            done.stdout = json.dumps(rows.get("lanes", {}))
        else:
            done.stdout = json.dumps(rows["recent"] if "json_agg" in sql else rows["median"])
    elif head == "su" and argv[1:3] == ["postgres", "-c"] and "LiteLLM_SpendLogs" in argv[3]:
        # `lane_served`'s one query (who answered each lane): rows `lane|model|ok|total`, the recorded `served` rows of --spend (none: the log
        # was read and holds nothing for the room lanes)
        done.stdout = "".join("%s|%s|%d|%d\n" % tuple(row) for row in (spend_rows().get("served") or []))
    else:
        raise AssertionError("golden: an unstubbed command: %s" % argv)
    return done


subprocess.run = fake_run


# ---------------------------------------------------------------------------------------------------- live probes
def verdict_of(provider, model):
    return zlib.crc32(("%s|%s" % (provider, model)).encode("utf-8")) % 10


def ask_live(provider, model, timeout=60):
    """capability_carry.ask_live: (ok, note). Mostly a tool call came back; some answered text only; some were not asked."""
    n = verdict_of(provider, model)
    if n == 0:
        return False, "text only"
    if n == 1:
        return None, "HTTP 429 slow down"
    if n == 2:
        return None, "no key"
    return True, ""


def probe_call(model, timeout=45):
    """copilot_quota.probe_call: (ok, error)."""
    n = verdict_of("copilot", model)
    if n < 3:
        return False, "BadRequestError: The requested model is not supported."
    if n == 3:
        return False, "Timeout"
    return True, ""


import capability_carry  # noqa: E402
import copilot_quota  # noqa: E402
capability_carry.ask_live = ask_live
copilot_quota.probe_call = probe_call

RECORDED = "latency_plan"


def recorded_exec(self, module):
    """Every way the planner loads `latency_plan` (its loader, a release's own copy of it) ends in `Loader.exec_module`: after it ran, `load_stats` is answered from
    the recorded --spend rows. Since core 69f70e1 it reads the day through `spend_window` and counts in Python; the recorded rows are the old statements'
    answers, so they go to `build_stats` as the psql stub fed them (the same figures)."""
    super(Loader, self).exec_module(module)
    if self.name == RECORDED and hasattr(module, "build_stats"):
        def recorded_stats(now=None, window=0, read=None, lp=module):
            rows = spend_rows()
            return lp.build_stats(rows["recent"], rows["median"], rows.get("lanes"))
        module.load_stats = recorded_stats


Loader.exec_module = recorded_exec

# ---------------------------------------------------------------------------------------------------- run
HITS = {}
WATCH = (os.path.realpath(PLANNER), os.path.join(os.path.realpath(LITELLM), "modelplan") + os.sep)


def _line_tracer(hits):
    def local(frame, event, arg):
        if event == "line":
            hits.add(frame.f_lineno)
        return local
    return local


def _global_tracer(frame, event, arg):
    name = frame.f_code.co_filename
    if name.startswith(WATCH):
        hits = HITS.setdefault(os.path.relpath(name, os.path.realpath(LITELLM)), set())
        hits.add(frame.f_lineno)
        return _line_tracer(hits)
    return None


if COVER:                                           # which lines of the planner this run executed (stdlib only: no `coverage` on the hosts)
    sys.settrace(_global_tracer)

LAUNCHER = os.environ.get("MODEL_PLAN_LAUNCHER")      # run the planner the way the gateway does: through the launcher, into an installed release

if not LAUNCHER:
    loader = importlib.machinery.SourceFileLoader("model_plan", PLANNER)
    spec = importlib.util.spec_from_loader("model_plan", loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["model_plan"] = module
    spec.loader.exec_module(module)
    for attr, value in (("CONFIG", os.environ["LITELLM_CONFIG"]), ("PLAN_LOCK", os.environ["LITELLM_PLAN_LOCK"])):
        if hasattr(module, attr):
            setattr(module, attr, value)            # a planner that still has its own constants (before they were unified)

sys.argv = [LAUNCHER or "model-plan"] + ARGS
code = 0
try:
    if LAUNCHER:
        import runpy
        runpy.run_path(LAUNCHER, run_name="__main__")
    else:
        result = module.main()
        code = 0 if result is None else result
except SystemExit as stop:
    code = stop.code if isinstance(stop.code, int) else (0 if stop.code is None else 1)
finally:
    sys.stdout.flush()
    if COVER:
        sys.settrace(None)
        with _open(COVER, "w", encoding="utf-8") as fh:
            json.dump({name: sorted(lines) for name, lines in HITS.items()}, fh)
sys.exit(code)
