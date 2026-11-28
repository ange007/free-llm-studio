"""Shared machinery for the rig's test suite.

Every test here imports the *real* files under `devtools-stacks/` with `importlib` - never a copy,
never a re-implementation - so a change to the live file is what the test actually exercises. Each
import gets a throwaway module name (`bridge_test_<n>`, ...) so module-level state (`STATE`, caches)
never leaks between tests: two tests importing "bridge.py" must not see each other's `STATE` dict.

No test may touch the network or a real host. `oh_get`/`oh_post`/`sk_call`/`tg` (bridge.py) and
`urllib`/`canvas()` (review-server, rig-autodispatch) are stubbed at the module boundary - see
`stub_bridge_network()` / `stub_review_server_network()` below. A test that needs a particular
response wires it through the stub's `.routes` dict; anything not wired raises loudly (a test must
say what it expects, not silently fall through to a real call).
"""
import atexit
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import types

import pytest

import suitehealth
from suitehealth import pytest_collection_modifyitems  # noqa: F401  - --mem-report, --module-order, see tests/suitehealth.py


def pytest_addoption(parser):
    suitehealth.pytest_addoption(parser)
    parser.getgroup("golden").addoption("--golden-update", action="store_true", help="re-record the planner goldens (= MODEL_PLAN_GOLDEN_UPDATE=1; "
                                        "rig/slot-test cannot set an environment variable on the host)")


def pytest_configure(config):
    if config.getoption("--golden-update"):
        os.environ["MODEL_PLAN_GOLDEN_UPDATE"] = "1"      # read when tests/test_model_plan_golden.py is imported, after this runs
    suitehealth.pytest_configure(config)


# quota_gate publishes its holds to a file (default /run/litellm/holds.json); no test writes a real host's.
os.environ.setdefault("QUOTA_GATE_HOLDS_FILE", os.path.join(tempfile.gettempdir(), "quota-gate-holds-test.json"))

# The panel's dispatch nudge (`rigcore.common.dispatchnudge`) starts `rig-autodispatch.service` with the host's real `systemctl` as soon
# as `rig-autodispatch.timer` is active - and the suite runs on CT 109, where it is. Tier 2 runs the real review-server in-process, so a
# test that adds a task or stops a room asked the LIVE dispatcher for a pass: measured 2026-10-20 (sampling /proc during a full run),
# `systemctl start --no-block rig-autodispatch.service` from a pytest worker, 12 times in 40 s, then "Start request repeated too quickly"
# and an `unit-failed:rig-autodispatch.service` alarm to the owner - 79 times in 6 days, every full run. The nudge reads these two
# names when it is imported; a test names units that do not exist, so its nudge is dropped as "the timer is off". (Hard set, not setdefault.)
os.environ["RIG_STATE_DIR"] = os.path.join(tempfile.gettempdir(), "rig-state-tests")      # the panel pokes the state unit's folder on a decision: a test never touches the host's
os.environ["NUDGE_TIMER"] = "rig-tests-no-such-dispatch.timer"
os.environ["NUDGE_SERVICE"] = "rig-tests-no-such-dispatch.service"
os.environ["SK_KEY_FILE"] = "/nonexistent/rig-tests-no-serverkit-key"     # a dispatcher pass under test never prewarms on the real app host (rigcore.dispatcher.warmup)
os.environ["RIG_NEEDED_FILE"] = os.path.join(tempfile.gettempdir(), "rig-tests-needed")    # ... and never publishes the real .worktrees/.needed the host's GC evicts by

# `rigcore.common.config` and `rigconf` read /etc/rig.conf; a test host that has one must not change what a test
# sees (the test that wants a rig.conf names its own).
os.environ.setdefault("RIG_CONF", os.path.join(tempfile.gettempdir(), "no-such-rig.conf"))
# Nor does a test host that has the planner's guard.json (the review lane's published floor, `independence.published_floor`) change what a test sees:
# a test that wants one passes the document or names its own file.
os.environ.setdefault("RIG_GUARD", os.path.join(tempfile.gettempdir(), "no-such-guard.json"))
# Nor does the devtools host's record of its boots and canvas starts (`rigcore.common.hoststop`): no start known and no down time, unless a test names
# its own record.
os.environ.setdefault("RIG_HOST_STOPS", os.path.join(tempfile.gettempdir(), "no-such-host-stops.json"))
# Nor the load governor's state on CT 109 (`rigcore.common.loadgov`): no hold on new rooms, no room it paused, unless a test names its own file.
os.environ.setdefault("RIG_LOAD_GOVERNOR", os.path.join(tempfile.gettempdir(), "no-such-load-governor.json"))
# No test writes a rig's LIVE goal-records folder (parks, brief hashes, `cleared_on` dates, the rooms ledger): every module that resolves it reads
# `RIG_GOAL_DIR` first (`rigcore.common.config.goal_dir`; its old names are aliases, read after it), and `rigcore.common.editsig` refuses a store outside
# the temporary directory while pytest runs. One folder per session, emptied before each test (see `_empty_snapshots`). A test that names its own folder
# sets `RIG_GOAL_DIR`; a test of an old name deletes it first (`tests/test_one_place_per_path_2026_10_22.py`).
SNAPSHOTS = tempfile.mkdtemp(prefix="rig-test-snapshots-")
os.environ.setdefault("RIG_GOAL_DIR", SNAPSHOTS)
# The admission gate's grants live next to the state file (`rigcore.common.config.GATE_DIR`, /data on CT 109): a test that asks `may_start` for a grant
# must not need that folder to exist and be writable (under rig/local-test it is not: the root there is a user-namespace root, and the gate answers "busy")
# nor share it with the host's live gate. The per-test emptied snapshots folder is a place for it; a test that names its own file sets `RIG_ADMISSION_GRANTS`.
os.environ.setdefault("RIG_ADMISSION_GRANTS", os.path.join(SNAPSHOTS, "admission-grants.json"))
# Nor does a test host that carries the canvas stack lend its session key: `rigconf.canvas_session_key` falls back to these two
# files when nothing names `CANVAS_SESSION_KEY`.
os.environ.setdefault("CANVAS_ENV_FILE", os.path.join(tempfile.gettempdir(), "no-such-canvas.env"))
os.environ.setdefault("CANVAS_API_KEY_FILE", os.path.join(tempfile.gettempdir(), "no-such-canvas-api-key.txt"))
# With no rig.conf the room-key client derives a gateway address that answers nothing here; it must fail at once, not
# retry with 2+4+8 s of backoff inside a request a test gives ten seconds (the dispatch-refused test did).
os.environ.setdefault("ROOM_KEY_CALL_ATTEMPTS", "1")
# The suite was written against this rig's Ukrainian text, and a person-facing string is now an id in rigcore/i18n/{en,uk}.json: the
# language in effect for a test is this rig's, not the repo default (en), so every existing assertion reads the same Ukrainian it did
# when the string was in the code. A test of the English side sets `STATE["lang"] = "en"` (or a DEFAULT_LANG of its own).
os.environ.setdefault("DEFAULT_LANG", "uk")

if sys.platform == "win32":
    # A Windows account whose profile directory itself needs an 8.3 short alias (long usernames,
    # embedded dots) gets `%TEMP%` set to that short form by Windows itself - measured here as
    # `C:\Users\SLUGGA~1.DES\AppData\Local\Temp`. `tempfile.gettempdir()` returns exactly that string,
    # and everything downstream (pytest's own `tmp_path`, and `test_hygiene.py`'s direct
    # `tempfile.mkdtemp()`) inherits it. Git for Windows' MSYS `bash` cannot resolve that alias at all -
    # `cd`/`git -C` into a short-named path fails with "No such file or directory" even though the
    # directory plainly exists (confirmed with `os.path.exists()` returning True for the same path) -
    # so every subprocess this suite hands to `bash -c "... git -C <tmp> ..."` silently sees an empty
    # repo. Expand it once, here, before any test or fixture asks for a temp directory, with the same
    # Win32 API `cmd.exe` uses internally to reverse a short name.
    import ctypes

    def _win_long_path(path):
        buf = ctypes.create_unicode_buffer(4096)
        n = ctypes.windll.kernel32.GetLongPathNameW(str(path), buf, len(buf))
        return buf.value if 0 < n < len(buf) else path

    _long_tempdir = _win_long_path(tempfile.gettempdir())
    if _long_tempdir != tempfile.gettempdir():
        tempfile.tempdir = _long_tempdir

_GIT_BASH_EXE = None


def _resolve_git_bash():
    """The real Git-for-Windows `bash.exe` - never the bare name `"bash"`.

    Windows also ships its own `bash.exe` shim at `C:\\Windows\\System32\\bash.exe`, which launches the
    default WSL distribution instead of a shell - measured here: a bare `subprocess.run(["bash", "-c",
    ...])` came back with `uname -a` reporting Ubuntu 22.04 under `6.6.87.2-microsoft-standard-WSL2`,
    not MSYS, and every Windows path (`C:\\Users\\...`) this suite hands it then reads as "No such file
    or directory" - not a git or console-encoding bug, a wrong-interpreter bug: the command ran, just
    inside a different OS than the one that made the path. `test_hygiene.py` and
    `test_ceiling_handover_keeps_one_branch.py` both hit this the same way, because both stand in for
    OpenHands' real bash tool with a bare `["bash", "-c", ...]`. Resolve explicitly, next to `git.exe`
    itself (Git for Windows always ships `bin\\bash.exe` and `usr\\bin\\bash.exe` beside it), which is
    not ambiguous the same way.
    """
    global _GIT_BASH_EXE
    if _GIT_BASH_EXE is not None:
        return _GIT_BASH_EXE
    if sys.platform != "win32":
        _GIT_BASH_EXE = "bash"
        return _GIT_BASH_EXE
    import shutil
    candidates = []
    git_exe = shutil.which("git")
    if git_exe:
        # `git.exe` sits at a different depth under different Git-for-Windows layouts - `cmd\git.exe`
        # or `bin\git.exe` (one level under the install root) versus `mingw64\bin\git.exe` (two levels
        # under it, the layout `shutil.which` actually found here) - so walk up a few ancestors of
        # git.exe's own directory rather than assuming a fixed depth, and try both of Git's own bash
        # locations at each.
        walk = os.path.dirname(os.path.abspath(git_exe))
        for _ in range(4):
            candidates += [os.path.join(walk, "bin", "bash.exe"),
                          os.path.join(walk, "usr", "bin", "bash.exe")]
            parent = os.path.dirname(walk)
            if parent == walk:
                break
            walk = parent
    for candidate in candidates:
        if os.path.isfile(candidate):
            _GIT_BASH_EXE = candidate
            return _GIT_BASH_EXE
    raise RuntimeError(
        "no Git-for-Windows bash.exe found beside git.exe (%r) - the System32 bash.exe (WSL) is not a "
        "substitute; install Git for Windows or set PATH so shutil.which('git') finds it" % git_exe)


def bash_argv(command):
    """`["bash", "-c", command]`, but resolved to the real Git Bash on Windows - see
    `_resolve_git_bash()`. Every test that stands in for OpenHands' `/bash/execute_bash_command` by
    running a command through a real shell must build its argv with this, not a bare `"bash"`."""
    return [_resolve_git_bash(), "-c", command]


try:
    import fcntl  # noqa: F401  - present on Linux/WSL, where this suite is meant to run
except ImportError:
    # Windows has no `fcntl` at all. bridge.py uses it only for an in-process file lock
    # (`card_update`'s "read, change, write back" under `flock`) - real locking is irrelevant to a
    # single-process test run, on any platform, so a no-op shim here lets the *same* test file verify
    # cleanly on a developer's Windows checkout too, without changing one line of the file under test.
    # This shim is test-only scaffolding, never imported by anything under devtools-stacks/.
    _fake_fcntl = types.ModuleType("fcntl")
    _fake_fcntl.LOCK_EX = 2
    _fake_fcntl.LOCK_UN = 8
    _fake_fcntl.flock = lambda fd, op: None
    sys.modules["fcntl"] = _fake_fcntl

try:
    import litellm  # noqa: F401  - present on the gateway host, where the real package is installed
except ImportError:
    # `strip_thinking.py` is a LiteLLM proxy callback file: `import litellm` and
    # `litellm.integrations.custom_logger.CustomLogger` are module-scope requirements just to define
    # the class, unrelated to whichever hook a test actually exercises. A bare `CustomLogger` base
    # (every hook a no-op, as the real one's is) is enough to import and subclass the file anywhere -
    # this stub is test-only scaffolding, never imported by anything under devtools-stacks/.
    _fake_litellm = types.ModuleType("litellm")
    _fake_integrations = types.ModuleType("litellm.integrations")
    _fake_custom_logger = types.ModuleType("litellm.integrations.custom_logger")

    class _FakeCustomLogger:
        pass

    _fake_custom_logger.CustomLogger = _FakeCustomLogger
    _fake_litellm.integrations = _fake_integrations
    sys.modules["litellm"] = _fake_litellm
    sys.modules["litellm.integrations"] = _fake_integrations
    sys.modules["litellm.integrations.custom_logger"] = _fake_custom_logger

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The history before 2026-10-20 lives under the tag archive/pre-squash (the line was rebuilt as one commit per part of the
# system with the same tree). A test that pins a one-off install script to "the commit that carries it" walks that history:
# on the squashed line that commit is the per-component squash, which holds today's files, not the files the script was
# written against. Without the tag (a clone that never fetched it) the tests walk HEAD as before.
HISTORY_REF = "archive/pre-squash" if subprocess.run(
    ["git", "rev-parse", "-q", "--verify", "refs/tags/archive/pre-squash^{commit}"], cwd=REPO_ROOT,
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0 else "HEAD"

_INSTALL_SOURCES = {}


def install_source(script_rel_path, repo_files, placeholder_marker):
    """The directory a one-off install script (rig/*.py) takes its new files from in a test - cached per script.

    The script pins the md5s of the files it installs ('to'). While `placeholder_marker` is still in the script (its
    constants are not filled in yet) that is this checkout. Once they are filled in, the pins describe the files as of the
    commit that last changed the script, so a later edit of an installed file must not fail a script that was already
    applied: the files are then materialized from that commit (`git log -1 -- <script>`) into a temp dir. `repo_files` are
    the repo-relative paths the script installs. Skips when that commit or a file is not in this checkout."""
    if script_rel_path in _INSTALL_SOURCES:
        return _INSTALL_SOURCES[script_rel_path]
    root = REPO_ROOT
    with open(os.path.join(REPO_ROOT, *script_rel_path.split("/")), encoding="utf-8") as handle:
        filled = placeholder_marker not in handle.read()
    if filled:
        ref = subprocess.run(["git", "log", "-1", "--format=%H", HISTORY_REF, "--", script_rel_path], cwd=REPO_ROOT,
                             capture_output=True, text=True).stdout.strip()
        if not ref:
            pytest.skip("the commit that filled the script's constants is not in this checkout")
        root = tempfile.mkdtemp(prefix="install-src-")
        atexit.register(shutil.rmtree, root, True)
        for repo in repo_files:
            shown = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=REPO_ROOT, capture_output=True)
            if shown.returncode:
                pytest.skip("%s is not at %s" % (repo, ref))
            target = os.path.join(root, *repo.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as handle:
                handle.write(shown.stdout)
    _INSTALL_SOURCES[script_rel_path] = root
    return root


# rig-core step 00: the package root goes first on sys.path, ahead of anything a real host might have
# installed at /usr/local/lib/free-llm - so every test always exercises *this* checkout's rigcore, the
# same precedence bridge.py's own sys.path.append gives a real host's install (see bridge.py's own
# comment beside it).
RIGCORE_PKG_ROOT = os.path.join(REPO_ROOT, "devtools-stacks", "rig-core")
if RIGCORE_PKG_ROOT not in sys.path:
    sys.path.insert(0, RIGCORE_PKG_ROOT)

# `rigconf` is installed beside the host scripts that import it (/usr/local/lib), and so is `envfile` (a core file, core/lib, below); here they
# come from the same checkout, so a script that does a plain `import rigconf` finds this tree's copy. Ahead
# of site-packages: 109 carries an older `rigconf.py` in /usr/local/lib/python3.13/dist-packages, and an
# appended path lost to it (`module 'rigconf' has no attribute 'set_values'`, 2026-10-07).
for _shared in ("host-scripts", "app-host-scripts"):
    _shared_dir = os.path.join(REPO_ROOT, "devtools-stacks", _shared)
    if _shared_dir in sys.path:
        sys.path.remove(_shared_dir)
    sys.path.insert(1, _shared_dir)

# The gateway half of the rig is the pinned copy of free-llm at `core/` (design 2026-10-18, step 2), read-only here: the tools and
# modules of the gateway are in core/litellm, its stdlib helpers and shared libraries (env, notify, envfile, filestore, pkginstall,
# budget_gate, tool_probe, ...) in core/lib, its units in core/systemd. What the rig keeps in devtools-stacks/litellm is its own: the
# live records (config.yaml, providers.yaml, *.json), the rig-* tools, hooks.env and the drop-ins. A test names the core path of a
# core file and RIG_GATEWAY_DIR for a rig one; there is no merged directory.
CORE_ROOT = os.path.join(REPO_ROOT, "core")
GATEWAY_DIR = os.path.join(CORE_ROOT, "litellm")
GATEWAY_LIB = os.path.join(CORE_ROOT, "lib")
CORE_SYSTEMD = os.path.join(CORE_ROOT, "systemd")
RIG_GATEWAY_DIR = os.path.join(REPO_ROOT, "devtools-stacks", "litellm")

# A gateway tool imports its helpers by bare name (`env`, `filestore`, `envfile`, `budget_gate`, ...): beside itself, else in $FREE_LLM_LIB,
# else wherever the host put them. On a host install.sh / rig-ship lays core/lib's files there; a checkout names the directory here, ahead
# of site-packages for the reason the host scripts above are (109 carries older copies of some of these in dist-packages).
for _lib in (GATEWAY_LIB,):
    if _lib in sys.path:
        sys.path.remove(_lib)
    sys.path.insert(1, _lib)
# Loaded now, from this checkout (envfile is in core/lib, just put on the path): a host script that puts /usr/local/lib first (where 109 keeps
# the INSTALLED rigconf) and then imports it must get this tree's copy, the one that has what the script under test calls (projects_root, design
# 2026-10-25 s2).
import rigconf  # noqa: E402,F401

# The shared libraries a gateway tool imports by bare name (`env`, `notify`, `filestore`, `envfile`, `pkginstall`, `budget_gate`, ...) are found
# beside the tool or in $FREE_LLM_LIB (/usr/local/lib/free-llm on a host), and in the core's layout they sit in core/lib, not beside core/litellm
# (the rig's flat layout had a lib/ directory beside the tools). A test host stands in for the live /usr/local/lib/free-llm with one directory
# of this checkout's own copies of core/lib, last on the path, so a module that imports one by name still finds it. `$FREE_LLM_LIB` is NOT set for every
# test: a tool that looks for its helper in a directory (callers, lane_wait, the notify hook) must find it where a host keeps it, so a test that wants that asks
# for the `live_lib` fixture, and a gap in a lookup shows in every other test. The tests of the lookup itself set their own.
HELPERS_DIR = tempfile.mkdtemp(prefix="rig-test-helper-lib-")
atexit.register(shutil.rmtree, HELPERS_DIR, True)
for _helper in sorted(os.listdir(GATEWAY_LIB)):
    if _helper.endswith(".py"):
        shutil.copy(os.path.join(GATEWAY_LIB, _helper), HELPERS_DIR)
# `secretmask` is the rig's own shared copy (one file of rigcore, installed byte for byte beside the host scripts that mask by bare name).
shutil.copy(os.path.join(RIGCORE_PKG_ROOT, "rigcore", "common", "secretmask.py"), HELPERS_DIR)
sys.path.append(HELPERS_DIR)
# The modules of core/lib import their siblings of core/litellm the same way (`provider_map`): on a host both sit in /etc/litellm or beside each other.
# Last on the path, so nothing of site-packages is shadowed; a test that wants the gateway first inserts it itself.
if GATEWAY_DIR not in sys.path:
    sys.path.append(GATEWAY_DIR)

# `provider_map` and `gateway_store` are imported by bare name, and whoever imports one first decides which copy the whole worker uses: `tool_probe`
# (core/lib), finding neither beside itself, puts the HOST's /usr/local/lib/free-llm at sys.path[0] and imports the INSTALLED copies (CT 109 has them;
# a developer's checkout does not). A test module that imports `tool_probe` at collection (test_one_lane_probe_one_verdict) then left every later
# planner test with `provider_map.__file__` under the host, so `last_chance()` / `lead()` looked for their files there and answered None
# (test_marked_lazy_load, test_measured_rating, test_model_prices, ... failed only after that module, only on 109). Import this checkout's two once, here.
for _shared in ("provider_map", "gateway_store"):
    if _shared not in sys.modules:
        sys.path.insert(0, GATEWAY_DIR)
        try:
            importlib.import_module(_shared)
        except ImportError:
            pass
        finally:
            sys.path.remove(GATEWAY_DIR)


# The gateway as one tree, for a guard that scans every file of it (a private writer, a provider name, a stray address): the files the rig had
# in devtools-stacks/litellm before the pin are now in three places - core/litellm, four modules of core/lib (the ones that sat beside the
# tools; the other helpers of core/lib are the shared copies and have tests of their own), and the rig's own tools and records. The relative
# names are the old ones (`model-plan`, `modelplan/state.py`, `budget_gate.py`, `lib/env.py`), so an allow-list keyed by name still reads.
_LIB_BESIDE_TOOLS = ()   # budget_gate, prune_guard, rating_match, tool_probe moved from core/lib to core/litellm (core 2026-11-21): the walk of GATEWAY_DIR holds them
_LIB_HOOKS = ("env.py", "notify.py")
# Core files this rig never installs (rig-ship's CORE_NOT_SHIPPED; tests/test_core_copy_parity.py holds the two lists together): the core's stand-in
# for oh-model-audit, and the local-model watchdog the rig keeps its own copy of. A guard over "the gateway as this rig runs it" does not read them.
_CORE_NOT_INSTALLED = ("model-audit", "ollama-watchdog")


def gateway_tree(skip_dirs=("__pycache__", "node_modules", "requests")):
    """[(relative name, absolute path)] of every file of the gateway (core/litellm + the core/lib modules that sat beside the tools + the rig's
    own devtools-stacks/litellm), sorted by name; directories in `skip_dirs` are not entered."""
    found = []
    for root in (GATEWAY_DIR, RIG_GATEWAY_DIR):
        for base, dirs, names in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in skip_dirs)
            for name in sorted(names):
                path = os.path.join(base, name)
                if root == GATEWAY_DIR and name in _CORE_NOT_INSTALLED:
                    continue
                found.append((os.path.relpath(path, root).replace(os.sep, "/"), path))
    found += [(name, os.path.join(GATEWAY_LIB, name)) for name in _LIB_BESIDE_TOOLS]
    found += [("lib/" + name, os.path.join(GATEWAY_LIB, name)) for name in _LIB_HOOKS]
    return sorted(found)


def gateway_file(name):
    """The path of a gateway file named the way the old flat layout named it (`model-plan`, `tool_probe.py`, `rig-health`): in core/litellm, else
    core/lib, else core/policy, else the rig's own devtools-stacks/litellm. For a test that walks a list of names across the three places."""
    for base in (GATEWAY_DIR, GATEWAY_LIB, os.path.join(CORE_ROOT, "policy"), RIG_GATEWAY_DIR):
        path = os.path.join(base, name)
        if os.path.exists(path):
            return path
    return os.path.join(GATEWAY_DIR, name)


BRIDGE_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "studio-bridge", "bridge.py")
REVIEW_SERVER_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "review-server")
AUTODISPATCH_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "rig-autodispatch")
ROOM_OUTCOME_AUDIT_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "room-outcome-audit")
STALE_HOLDS_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "rig-stale-holds")
WORKTREE_GC_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "rig-worktree-gc")
PANEL_JS_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "review-panel", "panel.js")
MODEL_USAGE_JSON_PATH = os.path.join(REPO_ROOT, "core", "litellm", "model-usage-json")
MODEL_PLAN_PATH = os.path.join(REPO_ROOT, "core", "litellm", "model-plan")
STRIP_THINKING_PATH = os.path.join(REPO_ROOT, "core", "litellm", "strip_thinking.py")
LITELLM_RELOAD_PATH = os.path.join(REPO_ROOT, "core", "litellm", "litellm-reload")
CANVAS_LANE_FOLLOW_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "canvas-lane-follow")
INFRA_FAULT_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "infra_fault.py")
MODEL_OUTCOMES_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "model-outcomes")
RIGCORE_INSTALL_PATH = os.path.join(REPO_ROOT, "devtools-stacks", "rig-core", "install")


def rigcore_sources():
    """The source text of every module of the package, for a test that pins a call shape in code that has moved out of
    `bridge.py`: read bridge.py plus this, not bridge.py alone."""
    parts = []
    for folder, dirs, names in os.walk(os.path.join(RIGCORE_PKG_ROOT, "rigcore")):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(names):
            if name.endswith(".py"):
                with open(os.path.join(folder, name), encoding="utf-8") as handle:
                    parts.append(handle.read())
    return "\n".join(parts)


_counter = itertools.count()
_LOADED = []     # names `_load_module_from_path` registered in `sys.modules`, oldest first
_FRESH_NAME = re.compile(r".+_test_\d+$")      # the shape of a name made for one load: `bridge_test_17`


def _purge_rigcore():
    """Drop every `rigcore` / `rigcore.*` module from `sys.modules`. A package is imported *once* per
    process and cached there (unlike bridge.py/review-server, which conftest re-execs under a fresh
    module name every call) - without this, a second `load_bridge()`/`load_review_server()` in the
    same test run would silently reuse the first test's already-imported `rigcore` (and whatever state
    it accumulated), defeating the "no module-level state leaks between tests" rule this file's own
    docstring states. Called before every `load_*` below."""
    for name in list(sys.modules):
        if name == "rigcore" or name.startswith("rigcore."):
            del sys.modules[name]
    _forget_atexit(lambda owner: owner == "rigcore" or owner.startswith("rigcore."))
    # This checkout's package goes first again: a host script a test loaded (`review-unsettle`, `rig-storage-guard`) puts the INSTALLED
    # /usr/local/lib/free-llm at the front of the path, and the next import would take that older release (on CT 109, one that lacks a module
    # added since: `ModuleNotFoundError: rigcore.common.basebranch` in every test that loads review-server, 116 of them).
    if RIGCORE_PKG_ROOT in sys.path:
        sys.path.remove(RIGCORE_PKG_ROOT)
    sys.path.insert(0, RIGCORE_PKG_ROOT)


# `atexit` keeps what a module registers at import (`rigcore.common.dispatchnudge` registers `_drain`) in C, out of the garbage collector's sight, and a
# function there holds its module's whole namespace: every module a test dropped from `sys.modules` and every `rigcore` generation a purge dropped stayed
# alive to the end of the run - ~65 modules (about 10 MB) per bridge load, which is what grew a worker to 2 GB. `atexit.register` is wrapped once per
# process (tests/tier2/conftest.py loads a second copy of this file: it finds the wrapper there) to remember the functions of the modules a test drops, and
# `_forget_atexit` unregisters them when their module goes.
if not hasattr(atexit.register, "tracked"):
    _real_atexit_register = atexit.register

    def _tracked_atexit_register(func, *args, **kwargs):
        owner = getattr(func, "__module__", None) or ""
        if owner.split(".")[0] in ("rigcore", "modelplan") or _FRESH_NAME.match(owner):
            _tracked_atexit_register.tracked.append(func)
        return _real_atexit_register(func, *args, **kwargs)

    _tracked_atexit_register.tracked = []
    atexit.register = _tracked_atexit_register
_ATEXIT = atexit.register.tracked


def _forget_atexit(owned):
    """Unregister the `atexit` callbacks of modules whose name `owned(name)` accepts: their module is being dropped."""
    keep = []
    for func in _ATEXIT:
        if owned(getattr(func, "__module__", None) or ""):
            atexit.unregister(func)
        else:
            keep.append(func)
    _ATEXIT[:] = keep


# The settings registry (rigcore.common.settings) keeps its one store at a fixed host path, and no env var moves it. A test
# never touches that path: the autouse fixture below names a file under the test's own tmp_path in this env var (an env var
# because tests/tier2/conftest.py loads a second copy of this module, and both must agree), and `_point_registry` aims the
# module at it - again every time `_load_module_from_path` re-imports rigcore, since a fresh module object has the host path.
_STORE_ENV = "RIG_TEST_SETTINGS_STORE"


def _point_registry():
    module = sys.modules.get("rigcore.common.settings")
    store = os.environ.get(_STORE_ENV)
    if module is not None and store:
        module.STORE = store
        module.STORE_RO = store + ".ro"
        module._CACHE.update(path=None, stamp=None, data={})


@pytest.fixture
def live_lib(monkeypatch):
    """A host's /usr/local/lib/free-llm for this test: `$FREE_LLM_LIB` names a directory holding core/lib's files, for a tool that looks for
    `env.py`, `notify.py` or `filestore.py` in a directory (beside itself, else there). Only a test that needs a host's library asks for it."""
    monkeypatch.setenv("FREE_LLM_LIB", HELPERS_DIR)
    return HELPERS_DIR


@pytest.fixture(autouse=True)
def _empty_snapshots():
    """The session's snapshot folder (`SNAPSHOTS`, above) starts every test empty: parks, brief hashes and ledgers never leak from one test to the next."""
    for name in os.listdir(SNAPSHOTS):
        path = os.path.join(SNAPSHOTS, name)
        shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else os.remove(path)
    yield


@pytest.fixture(autouse=True)
def _disk_cache_folder(tmp_path, monkeypatch):
    """`rigcore.common.diskcache` keeps what processes share in a folder: a test names its own, empty, so one test's reads never answer the next."""
    folder = str(tmp_path) + "-disk-cache"
    os.makedirs(folder, exist_ok=True)
    monkeypatch.setenv("RIG_CACHE_DIR", folder)


@pytest.fixture(autouse=True)
def _goal_watch_files(tmp_path, monkeypatch):
    """goal-watch.py keeps its run locks and the reviewer-window file at fixed host paths; a test names its own."""
    folder = str(tmp_path) + "-goal-watch"                       # beside tmp_path, so a test that lists tmp_path sees nothing
    os.makedirs(folder, exist_ok=True)
    monkeypatch.setenv("GOAL_WATCH_LOCK_DIR", folder)
    monkeypatch.setenv("GOAL_WATCH_REVIEWS_FILE", os.path.join(folder, "reviews.json"))
    monkeypatch.setenv("GOAL_WATCH_DUE_DIR", os.path.join(folder, "due"))


@pytest.fixture(autouse=True)
def _registry_store(tmp_path):
    os.environ[_STORE_ENV] = str(tmp_path / "rig" / "settings.json")
    _point_registry()
    yield
    os.environ.pop(_STORE_ENV, None)


def registry():
    """`rigcore.common.settings` as this checkout has it, pointed at this test's own store."""
    import rigcore.common.settings as module
    _point_registry()
    return module


def registry_store():
    """The path of this test's own settings store (the file may not exist yet)."""
    return os.environ[_STORE_ENV]


def pin_setting(key, value):
    """Hold the registry setting `key` at `value` for this test: written into the test's own store (`registry_store`), which every settings module
    a test re-imports reads once it is pointed there (`_point_registry`: `_load_module_from_path`, `registry`, `fresh_rigcore`). A test that pins
    the old value of a rule the owner changed keeps holding the old rule's mechanics (2026-11-20: `lifecycle.cut_depth_max`, `tasks.whole_first`)."""
    path = registry_store()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, encoding="utf-8") as fh:
            store = json.load(fh)
    except (OSError, ValueError):
        store = {}
    store[key] = value
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(store, fh)
    import rigcore.common.settings  # noqa: F401 - a purge may have dropped it: the reader that imports it next gets this one, pointed below
    _point_registry()


def fresh_rigcore():
    """This checkout's `rigcore`, imported anew (every module dropped and imported again on demand), its settings registry pointed at the test's own
    store as `_load_module_from_path` points it."""
    _purge_rigcore()
    _reassert_rigcore_path_priority()
    import rigcore.common.settings  # noqa: F401 - imported here so that it is pointed at the test's store before any reader asks it
    _point_registry()


def load_rigcore_at(ref, tmp_path):
    """`rigcore` as it stood at git ref `ref`, imported fresh - the rigcore equivalent of
    `load_bridge_from_source()`: a regression test that must prove a fix fails against the pre-fix
    code extracts the package at the ref *before* the fix, rather than trying to `git show` individual
    files out of a package tree. Uses `git archive` (not `git show` per path) so a ref whose package
    has sub-packages comes back whole in one call."""
    dest = tmp_path / ("rigcore_at_%d" % next(_counter))
    dest.mkdir()
    archive = subprocess.run(
        ["git", "archive", ref, "devtools-stacks/rig-core"],
        cwd=REPO_ROOT, capture_output=True, timeout=60,
    )
    if archive.returncode != 0:
        raise AssertionError("git archive %s devtools-stacks/rig-core failed: %s" %
                             (ref, archive.stderr.decode("utf-8", "replace").strip()))
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tf:
        tf.extractall(str(dest))
    _purge_rigcore()
    pkg_root = str(dest / "devtools-stacks" / "rig-core")
    sys.path.insert(0, pkg_root)
    importlib.invalidate_caches()
    return importlib.import_module("rigcore")


def _reassert_rigcore_path_priority():
    """rig-core-2026-09-29-step-07 (found running tier 1 directly on 109, never on Windows): several
    host scripts (`review-server`, `rig-autodispatch`, `room-outcome-audit`, `canvas-lane-follow`,
    `model-outcomes`, ...) carry their own top-level `sys.path.insert(0, "/usr/local/lib/free-llm")`
    line - real code, which actually runs when `_load_module_from_path` execs one of their sources
    below. On a host that already has a real rigcore release there (109), that insert lands *ahead*
    of `RIGCORE_PKG_ROOT` (this file's own insert, made once at import time) - `insert(0, ...)`
    always wins position 0 for whoever calls it last. A later `import rigcore.<anything>` then
    resolves against the *installed*, possibly older, package instead of this checkout's own, which
    stayed a silent staleness bug (a stub not reaching a callee - see
    `test_rigcore_moves_json_survives_the_install_symlink.py`'s own docstring) until a step first
    added a submodule the last installed release does not have at all: `rigcore.common.hooks`
    (step 07) broke hard, `ImportError: cannot import name 'hooks' from 'rigcore.common'`, in every
    test that loaded a host script and *then* loaded the bridge in the same pytest session - Linux
    only, invisible on Windows because no real package sits at that path there. Called after every
    `_load_module_from_path`, not only once at import time, so this checkout's own path always wins
    the position a later `import rigcore` resolves against, however many scripts already ran."""
    _reassert_path_priority(RIGCORE_PKG_ROOT, always=True)
    _reassert_path_priority(GATEWAY_DIR)                                             # `modelplan` is a package too (the planner's, S3 of its split)
    _reassert_path_priority(GATEWAY_LIB)
    _reassert_path_priority(RIGCORE_PKG_ROOT, always=True)                          # rigcore stays first of the two


def _reassert_path_priority(root, always=False):
    """Put `root` at the front of `sys.path` (only when it is already there, unless `always`): the one thing the helper above does for a
    package root, so it serves every package this checkout owns (`rigcore`, `modelplan`) and not rigcore alone."""
    if root in sys.path or always:
        if root in sys.path:
            sys.path.remove(root)
        sys.path.insert(0, root)


# Where a host keeps what the rig installed. The scripts a test execs put them at the front of `sys.path` (`model-plan`: /etc/litellm and
# /usr/local/lib/free-llm; `review-server`: /usr/local/lib; `rig-autodispatch`, `model-catalog`, `tool_probe`: /usr/local/lib/free-llm). On CT 109, which has
# an installed copy of the gateway and the libraries there, every later bare import (`slotenv`, `lane_served`, `provider_map`, `rigcore`) then resolved to
# the HOST's copy and was cached in `sys.modules` for the rest of the worker: a test passed or failed by which module had run before it. A developer's
# checkout has none of these directories, and that is what a test is written against.
_HOST_DIRS = ("/usr/local/lib/free-llm", "/usr/local/lib", "/etc/litellm")


def _drop_host_paths(before):
    """Take the host directories a load put on `sys.path` off again; those that were already there before it stay where they were."""
    for host in _HOST_DIRS:
        while sys.path.count(host) > before.count(host):
            sys.path.remove(host)


@pytest.fixture(autouse=True)
def _sys_path_is_the_same_after_every_test():
    """What one test puts on `sys.path` (a host script's own insert, a fake library) is gone for the next."""
    saved = list(sys.path)
    yield
    sys.path[:] = saved


def _load_module_from_path(path, stem, env):
    """Import `path` under a fresh, private module name with `env` applied for the duration of the
    exec - so module-level `os.environ.get(...)` reads see it, and restored straight after so it
    cannot bleed into another import in the same process."""
    _purge_rigcore()
    name = "%s_test_%d" % (stem, next(_counter))
    # `review-server` and `rig-autodispatch` carry no `.py` suffix (they are installed straight to
    # `/usr/local/bin`), so `spec_from_file_location` cannot guess a loader for them from the name
    # alone - an explicit `SourceFileLoader` works for any extension.
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    _LOADED.append(name)
    saved = {k: os.environ.get(k) for k in env}
    os.environ.update({k: str(v) for k, v in env.items()})
    path_before = list(sys.path)
    try:
        spec.loader.exec_module(module)
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        _drop_host_paths(path_before)
        _reassert_rigcore_path_priority()
    _point_registry()
    return module


class Router:
    """A tiny call-and-response stub: `.routes[key]` is either a value or a callable(*a, **kw)."""

    def __init__(self):
        self.routes = {}
        self.calls = []

    def resolve(self, key, *args, **kwargs):
        self.calls.append((key, args, kwargs))
        if key not in self.routes:
            raise AssertionError(
                "no stub wired for %r (args=%r kwargs=%r) - a test must name every network call it "
                "expects, never fall through to a real one" % (key, args, kwargs))
        val = self.routes[key]
        return val(*args, **kwargs) if callable(val) else val


def git_show(ref_path, timeout=60):
    """`git show <ref>:<path>` from the repo root - e.g. `git_show("cb0f6af^:devtools-stacks/"
    "studio-bridge/bridge.py")` for the version of a file one commit before a named fix. Raises with the
    real stderr on a miss, rather than silently returning an empty (and misleadingly "passing") string.
    """
    import subprocess
    out = subprocess.run(["git", "show", ref_path], cwd=REPO_ROOT,
                         capture_output=True, timeout=timeout)
    if out.returncode != 0:
        raise AssertionError("git show %s failed: %s" % (ref_path, out.stderr.decode("utf-8", "replace").strip()))
    return out.stdout.decode("utf-8")


def load_bridge_from_source(tmp_path, source_text, env=None, tag="prefix"):
    """Like `load_bridge`, but executing `source_text` (e.g. a pre-fix `git show` blob) instead of the
    live file on disk - used only to prove a regression test actually fails against the old code."""
    path = tmp_path / ("bridge_%s.py" % tag)
    path.write_text(source_text, encoding="utf-8")
    state_dir = tmp_path / ("bridge-state-%s" % tag)
    state_dir.mkdir(exist_ok=True)
    full_env = {
        "STATE_PATH": str(state_dir / "state.json"),
        "RIG_GOAL_DIR": str(state_dir / "run-snapshots"),
        "TG_BOT_TOKEN": "test-token",
        "TG_ALLOWED_CHATS": "1",
        "SK_MCP_URL": "",
    }
    full_env.update(env or {})
    module = _load_module_from_path(str(path), "bridge_" + tag, full_env)
    router = Router()
    module.oh_get = lambda endpoint, **params: router.resolve("oh_get:" + endpoint, **params)
    module.oh_post = lambda path_, body: router.resolve("oh_post:" + path_, body)
    module.sk_call = lambda tool, args, timeout=1000: router.resolve("sk_call:" + tool, args, timeout=timeout)
    module.tg = lambda *a, **kw: router.resolve("tg", *a, **kw)
    return module, router


def load_bridge(tmp_path, env=None, free_project=True):
    """A fresh `bridge.py` module, its state files under `tmp_path`, every network call stubbed.

    Returns (module, router). `router.routes["oh_get:<endpoint>"]`, `router.routes["oh_post:<path>"]`,
    `router.routes["sk_call:<tool>"]` and `router.routes["tg"]` answer calls the test wires; anything
    else raises. Tests are free to monkeypatch a single function afterwards (`module.foo = ...`) for a
    scenario the router shape does not fit.
    """
    state_dir = tmp_path / "bridge-state"
    state_dir.mkdir(exist_ok=True)
    full_env = {
        "STATE_PATH": str(state_dir / "state.json"),
        "RIG_GOAL_DIR": str(state_dir / "run-snapshots"),
        "TG_BOT_TOKEN": "test-token",
        "TG_ALLOWED_CHATS": "1",
        "SK_MCP_URL": "",
    }
    full_env.update(env or {})
    module = _load_module_from_path(BRIDGE_PATH, "bridge", full_env)
    router = Router()
    module.oh_get = lambda endpoint, **params: router.resolve("oh_get:" + endpoint, **params)
    module.oh_post = lambda path, body: router.resolve("oh_post:" + path, body)
    module.sk_call = lambda tool, args, timeout=1000: router.resolve("sk_call:" + tool, args, timeout=timeout)
    module.tg = lambda *a, **kw: router.resolve("tg", *a, **kw)
    # `save_goal` always tries to mirror the record onto the conversation's own tags afterwards
    # (`tags_mirror`, wrapped in its own try/except so a test never has to care) - defaulted to a
    # no-op here so an ordinary goal-record test does not have to wire a route for it too; a test
    # that cares about tag mirroring itself overrides this back.
    module.tags_mirror = lambda cid, row: None
    # The project limit reads the live conversation list; a test that is not about it gets a free project,
    # and one that is (tests/test_one_project_limit.py) calls `rigcore.admission.may_start` itself.
    if free_project:
        _BRIDGE_PATCHES.extend((module, name, getattr(module, name)) for name in ("may_start", "may_resume"))
        module.may_start = lambda projects, task, replaces="", reviewer=False, owner=False, grant=True: (True, "")
        module.may_resume = lambda cid, owner=False, grant=True, operator=False: (True, "")
    return module, router


def load_review_server(tmp_path, env=None):
    """A fresh `review-server` module, its data directories under `tmp_path`."""
    snap = tmp_path / "run-snapshots"
    review = tmp_path / "reviews"
    projects = tmp_path / "projects"
    state = tmp_path / "panel-state"
    for d in (snap, review, projects, state):
        d.mkdir(exist_ok=True, parents=True)
    full_env = {
        "RIG_GOAL_DIR": str(snap),
        "REVIEW_DIR": str(review),
        "PROJECTS_ROOT": str(projects),
        "PANEL_STATE": str(state),
        "PANEL_STATIC": str(tmp_path / "static"),
        "CANVAS_URL": "http://127.0.0.1:1",   # never dialled - every test stubs canvas() itself
        "REVIEW_PORT": "0",
        # The host's own state is never read by a test: on 109 the real bridge state, mirror and dispatcher directory exist, and a
        # page built from them lists the live rooms (a room link walk found 94b176d9 in a fixture's inbox).
        "BRIDGE_STATE": str(tmp_path / "bridge-state.json"),
        "AUTODISPATCH_STATE": str(tmp_path / "autodispatch"),
        "LITELLM_MIRROR": str(tmp_path / "mirror"),
        # rig-repo-2026-09-27-rig-code-falls-back-to-this-rigs-addresses: review-server reads
        # `APPHOST` (rigconf.get) with no literal fallback of its own now - a test that needs a demo
        # URL built states its own address, an RFC 5737 documentation one, never this or any other
        # real rig's.
        "APPHOST": "198.51.100.10",
        # A test that makes the panel say something to its owner (the unreadable password file) must not ring this host's real rig-notify.
        "PANEL_NOTIFY_BIN": str(tmp_path / "no-such-rig-notify"),
    }
    full_env.update(env or {})
    module = _load_module_from_path(REVIEW_SERVER_PATH, "review_server", full_env)
    # The panel's IDE-key block asks the gateway on every /providers page (`/api/dash/ide-key`, through `room_keys`). On CT 109 `room_keys` imports
    # for real and would dial this host's own gateway address with the host's real management key: aim it at the discard port with a made-up
    # key instead, so a test that does not stub it fails fast and never leaves the machine. (A test that wants a gateway sets `module.room_keys`.)
    keys = getattr(module, "room_keys", None)
    if keys is not None:
        fake = tmp_path / "room-keys-token-not-real"
        fake.write_text("not-a-real-management-key\n", encoding="utf-8")
        keys.GATEWAY, keys.TOKEN_FILE = "http://127.0.0.1:9", str(fake)
    return module


def load_autodispatch(tmp_path, env=None):
    state_dir = tmp_path / "autodispatch-state"
    state_dir.mkdir(exist_ok=True)
    full_env = {"AUTODISPATCH_STATE": str(state_dir), "AUTODISPATCH_MODE": "dry"}
    full_env.update(env or {})
    return _load_module_from_path(AUTODISPATCH_PATH, "rig_autodispatch", full_env)


def load_room_outcome_audit(tmp_path, env=None):
    """A fresh `room-outcome-audit` module. `STATE` is a hardcoded path in the live file - it names the
    one real state file on 109, never read off an env var - so this patches it (and, for symmetry,
    `PROJECTS`) onto the module directly after import, rather than through `env` the way
    `ROOM_AUDIT_PROJECTS` already can."""
    full_env = {"ROOM_AUDIT_PROJECTS": str(tmp_path / "projects")}
    full_env.update(env or {})
    module = _load_module_from_path(ROOM_OUTCOME_AUDIT_PATH, "room_outcome_audit", full_env)
    module.STATE = str(tmp_path / "room-audit.json")
    module.PROJECTS = full_env["ROOM_AUDIT_PROJECTS"]
    module.CANVAS = "http://127.0.0.1:9"      # a test that does not stub `call` must not reach a canvas (on 109 the default is the live one)
    return module


def load_stale_holds(tmp_path, env=None):
    """A fresh `rig-stale-holds` module, every path it reads pointed at `tmp_path` by default - so a
    test can write exactly the fixture files a scenario needs and nothing else exists to be found."""
    full_env = {
        "RIG_STALE_HOLDS_PROVIDERS_YAML": str(tmp_path / "providers.yaml"),
        "RIG_STALE_HOLDS_LITELLM_ENV": str(tmp_path / "litellm.env"),
        "RIG_STALE_HOLDS_LITELLM_DIR": GATEWAY_DIR,                  # the core's day_window.py, where 104 has it in /etc/litellm
        "RIG_COOLDOWN_SNAPSHOT": str(tmp_path / "cooldowns.json"),
        "RIG_STALE_HOLDS_MODEL_REPAIR_STATE": str(tmp_path / "model-repair-state.json"),
        "RIG_STALE_HOLDS_BRIDGE_STATE": str(tmp_path / "bridge-state.json"),
        "RIG_GOAL_DIR": str(tmp_path / "run-snapshots"),
        "RIG_STALE_HOLDS_AUTODISPATCH_STATE": str(tmp_path / "autodispatch-state.json"),
        "RIG_STALE_HOLDS_PANEL_TOKEN_FILE": str(tmp_path / "panel-token"),
        "RIG_STALE_HOLDS_STATE_DIR": str(tmp_path / "rig-stale-holds-state"),
        "RIG_STALE_HOLDS_NOTIFY_BIN": str(tmp_path / "no-such-rig-notify"),
        "RIG_STALE_HOLDS_MODEL_DAILY_CAP_BIN": str(tmp_path / "no-such-model-daily-cap"),
        "RIG_STALE_HOLDS_MODEL_REPAIR_BIN": str(tmp_path / "no-such-model-repair"),
    }
    full_env.update(env or {})
    return _load_module_from_path(STALE_HOLDS_PATH, "rig_stale_holds", full_env)


def load_litellm_reload(tmp_path, env=None):
    """A fresh `litellm-reload` module. `CONFIG`/`ENV`/`STATE`/`LOCK` are hardcoded paths in the
    live file (the one real gateway host's files, never read off an env var) - patched onto the module
    directly after import, the same way `load_room_outcome_audit()` patches `STATE`/`PROJECTS`."""
    module = _load_module_from_path(LITELLM_RELOAD_PATH, "litellm_reload", env or {})
    module.CONFIG = str(tmp_path / "config.yaml")
    module.ENV = str(tmp_path / ".env")
    module.STATE = str(tmp_path / "state.json")
    module.LOCK = str(tmp_path / "litellm-reload.lock")
    # Real locking (fcntl) is not what any of these tests exercise, and `fcntl` does not exist on
    # Windows - a bare handle stands in for "nobody else is in the door right now".
    module.hold = lambda: io.open(os.devnull, "w")
    return module


def load_canvas_lane_follow(tmp_path, env=None):
    """A fresh `canvas-lane-follow` module. `GUARD`/`PAUSE`/`STATE`/`PANEL_TOKEN_FILE` are hardcoded
    paths in the live file - patched onto the module directly after import, same shape as
    `load_litellm_reload()`/`load_room_outcome_audit()`."""
    module = _load_module_from_path(CANVAS_LANE_FOLLOW_PATH, "canvas_lane_follow", env or {})
    module.GUARD = str(tmp_path / "guard.json")
    module.PAUSE = str(tmp_path / "lane-pause.json")
    module.STATE = str(tmp_path / "lane-follow.json")
    module.PANEL_TOKEN_FILE = str(tmp_path / "panel-token")
    return module


def load_worktree_gc(tmp_path, env=None):
    """A fresh `rig-worktree-gc` module, its worktrees root and canvas address pointed at `tmp_path`
    / an unreachable default by default - so a test's own scratch `.worktrees` tree is the only
    thing this run ever sees, and a canvas call a test does not stub raises loudly instead of
    reaching a real host."""
    full_env = {
        "PROJECTS_ROOT": str(tmp_path / "projects"),
        "RIG_WORKTREE_GC_ROOT": str(tmp_path / "projects" / ".worktrees"),
        "CANVAS_WORKTREE_ROOT": str(tmp_path / "workspace-worktrees"),
        "CANVAS_API": "http://127.0.0.1:1",             # nothing listens here - tests stub conversation_status
        "RIG_WORKTREE_GC_SALVAGE_DIR": str(tmp_path / "salvage"),
        "RIG_WORKTREE_GC_RESTORED_GRACE_S": "0",        # a test tree was made a moment ago: the grace for a re-added tree is its own test
    }
    full_env.update(env or {})
    os.makedirs(full_env["RIG_WORKTREE_GC_SALVAGE_DIR"], exist_ok=True)
    return _load_module_from_path(WORKTREE_GC_PATH, "rig_worktree_gc", full_env)


def load_model_plan(tmp_path, env=None):
    """A fresh `model-plan` module, every `/etc/litellm/*` path constant redirected under `tmp_path`
    (mostly to files that do not exist there - `load_json_cached`/`_big_bench`/etc. all fail safe to
    `{}`/`None` on a missing file, which is exactly "nothing measured yet", the state a fixture-built
    test wants unless it writes one of these paths itself).

    The planner has no `POLICY`, `CONFIG` or lock path of its own: it reads the gateway store's (`gateway_store.POLICY`, `.CONFIG`,
    `.PLAN_LOCK`, which honour LITELLM_POLICY / LITELLM_CONFIG / LITELLM_PLAN_LOCK at the store's first import). That module is one object
    every test shares (`sys.modules`), so its three paths are pointed under `tmp_path` here and put back when the test ends
    (`_the_store_paths_come_back`), never assigned for good. `env` exists only for symmetry with the other `load_*` helpers.

    The module it returns is the forwarding `_PlannerModule`: a patch reaches the launcher and the `modelplan` module that owns the name, and
    an assignment to a name the planner dropped (`REMOVED_FROM_THE_PLANNER`) or never had raises AttributeError, where a plain assignment
    would stay a silent no-op and the stub it meant to install would never be reached.
    """
    _purge_modelplan()
    module = _load_module_from_path(MODEL_PLAN_PATH, "model_plan", env or {})
    module.__class__ = _PlannerModule                       # from here a patch reaches the launcher and the module that owns the name
    live = tmp_path / "not-etc-litellm"
    live.mkdir(exist_ok=True)
    _redirect_store(module.gateway_store, CONFIG=str(live / "config.yaml"), POLICY=str(live / "providers.yaml"),
                    PLAN_LOCK=str(live / "model-plan.lock"))
    module.CATALOG = str(live / "model-catalog.json")
    module.plan_limits.FILE = str(live / "model-limits.json")      # one shared module: never the real /etc/litellm file
    module.RELIABILITY = str(live / "reliability.json")
    module.TOKENS = str(live / "tokens.json")
    module.HEALTH_FILE = str(live / "health.json")
    module.PROVIDER_STATE_FILE = str(live / "providers-state.json")
    module.USAGE = str(live / "usage.json")
    module.BIG_BENCH = str(live / "bench-big.json")
    module.PROBE_STORE_FILE = str(live / "probe.json")
    module.ENV_FILE = str(live / ".env")
    module.STEPPED_OFF = str(live / "stepped-off.json")
    module.QUALITY_INDEX = str(live / "quality-index.json")
    module.OUTCOMES_FILE = str(live / "model-outcomes.json")
    module.ROOM_WINDOW_FILE = str(live / "room-window.json")
    return module


MODELPLAN_DIR = os.path.join(REPO_ROOT, "core", "litellm", "modelplan")


def _purge_modelplan():
    """Drop every `modelplan` / `modelplan.*` module from `sys.modules`: the planner's package keeps its state (`settings` paths, `state`
    singletons) in the modules themselves, so a planner loaded for the next test must import them fresh (design 4.3, the test shim)."""
    for name in list(sys.modules):
        if name == "modelplan" or name.startswith("modelplan."):
            del sys.modules[name]
    _forget_atexit(lambda owner: owner == "modelplan" or owner.startswith("modelplan."))


def model_plan_source():
    """The planner's whole text: the launcher (`model-plan`, what is left of it) and every module of `modelplan/`, for a test that reads
    the source for a rule rather than running it. The package files follow the launcher in name order."""
    parts = []
    with open(MODEL_PLAN_PATH, encoding="utf-8") as fh:
        parts.append(fh.read())
    if os.path.isdir(MODELPLAN_DIR):
        for base, dirs, names in os.walk(MODELPLAN_DIR):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(names):
                if name.endswith(".py"):
                    with open(os.path.join(base, name), encoding="utf-8") as fh:
                        parts.append(fh.read())
    return "\n".join(parts)


def _modelplan_moves():
    """{name: module} of what has left `model-plan` for the package (`modelplan/moves.json`, written by `rig/rigcore-move --package modelplan`)."""
    try:
        with open(os.path.join(MODELPLAN_DIR, "moves.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except OSError:
        return {}


def _package_modules():
    return [mod for key, mod in list(sys.modules.items()) if key.startswith("modelplan.") and mod is not None]


# What the planner no longer defines, and where it went. An assignment to one of these names is the silent kind: `module.X = stub` on a
# name nothing reads any more does nothing, and the test that meant to stub it stays green while testing the real thing. A step that
# deletes or moves a name adds it here in the same commit (S1: the constants and accessors it folded into the gateway store and `load_module`).
REMOVED_FROM_THE_PLANNER = {
    "CONFIG": "gateway_store.CONFIG (monkeypatch it)", "POLICY": "gateway_store.POLICY (monkeypatch it)",
    "PLAN_LOCK": "gateway_store.PLAN_LOCK (monkeypatch it)",
    "quota_gate_module": "load_module('quota_gate', ...) - use conftest.fake_modules",
    "latency_plan_module": "load_module('latency_plan', ...) - use conftest.fake_modules",
    "_load_last_chance": "load_module('last_chance', ...)", "_load_lead_lane": "load_module('lead_lane', ...)",
    "local_window_hooked": "ensure_callback / callback_rows", "stream_deadline_hooked": "ensure_callback / callback_rows",
    "chain_deadline_hooked": "ensure_callback / callback_rows", "lane_wait_hooked": "ensure_callback / callback_rows",
    "quota_gate_hooked": "ensure_callback / callback_rows", "last_chance_hooked": "ensure_callback / callback_rows",
    "lead_hooked": "ensure_callback / callback_rows",
    "ADAPT_REPLAN": "nothing: `--adapt` always exits 0 (a mark is a gateway hold, it asks for no plan)",
    "ADAPT_LANES_LINE": "nothing: `--adapt` prints no lanes line", "ADAPT_FAILING": "latency_plan.failing / live_timeout.failing_links (a hold at call time)",
    # S3: read when asked, not once at import (an import reads no environment and no registry)
    "SLOW_ROUTES_FILE": "gateway_store.store_path('slow-routes', ...) (set the SLOW_ROUTES_FILE variable)",
    "PLAN_MEMBERSHIP_FILE": "plan_membership_path() (set the PLAN_MEMBERSHIP_FILE variable)",
    "ANSWER_SEEN_FILE": "answer_seen_path() (set the ANSWER_SEEN_FILE variable)",
    "LOCAL_NUM_CTX": "local_window()[0]", "LOCAL_OUTPUT_RESERVE": "local_window()[1]", "_local_window": "local_window()",
}


class _PlannerModule(types.ModuleType):
    """The planner a test gets from `load_model_plan`: the launcher module (`model-plan`, what is left of the planner) as a forwarding module,
    the way `bridge.py` forwards to rigcore (design 4.3, "test shim"; `bridge.py` `_RigcoreForwardingModule`).

    Code that has moved into `modelplan/` is re-exported into the launcher (`from modelplan.x import *`), and the code still in the launcher
    calls a moved name by that re-exported binding while the moved code calls it through its owner module. A patch has to reach both, or one
    kind of caller keeps the real function:

      * `setattr(name)` writes the launcher global AND the module that owns the name (`modelplan/moves.json`); a name that is an import
        binding of the package (`plan_limits`, `time`, ...) is written into every package module that holds it;
      * a name in neither the launcher nor the package raises: `module.X = stub` on a name nothing reads is a silent no-op (the dead patches
        of the review, item 3), and so is an assignment to a name the planner dropped (REMOVED_FROM_THE_PLANNER);
      * `getattr` finds the launcher's name, else the package's.

    `modelplan/state.py` has a `reset()` as a second fence for the run singletons; a fresh import per load (`_purge_modelplan`) is the first.
    Every `setattr` that goes through the owner is a site the shim-exit ratchet counts (tests/test_model_plan_shim.py)."""

    def __setattr__(self, name, value):
        if name in REMOVED_FROM_THE_PLANNER and name not in self.__dict__:
            raise AttributeError("model-plan no longer has %r - an assignment would be a silent no-op, a stub that reaches nothing. "
                                 "It is now: %s" % (name, REMOVED_FROM_THE_PLANNER[name]))
        owner = _modelplan_moves().get(name)
        holders = [mod for mod in _package_modules() if name in vars(mod)] if owner is None else []
        if name not in self.__dict__ and owner is None and not holders:
            raise AttributeError("model-plan and the modelplan package have no %r - an assignment to a name nothing reads is a silent no-op "
                                 "(a stub that reaches nothing). Patch the module that owns it, or monkeypatch an attribute that exists." % name)
        super().__setattr__(name, value)
        if owner is not None:
            target = sys.modules.get("modelplan." + owner)
            if target is not None:
                target.__dict__[name] = value
        for mod in holders:
            mod.__dict__[name] = value

    def __delattr__(self, name):
        owner = _modelplan_moves().get(name)
        super().__delattr__(name)
        if owner is not None and sys.modules.get("modelplan." + owner) is not None:
            sys.modules["modelplan." + owner].__dict__.pop(name, None)

    def __getattr__(self, name):
        owner = _modelplan_moves().get(name)
        target = sys.modules.get("modelplan." + owner) if owner else None
        if target is not None and name in vars(target):
            return vars(target)[name]
        raise AttributeError("module 'model-plan' has no attribute %r" % name)


_STORE_PATHS = []      # (module, name, value) of what `_redirect_store` replaced, newest last
_BRIDGE_PATCHES = []   # (module, name, original) of what `load_bridge(free_project=True)` replaced on `rigcore.admission`, which every test shares


@pytest.fixture(autouse=True)
def _the_admission_comes_back():
    yield
    while _BRIDGE_PATCHES:
        module, name, original = _BRIDGE_PATCHES.pop()
        setattr(module, name, original)


def _redirect_store(store, **names):
    """Point constants of the shared `gateway_store` module somewhere else for the rest of this test."""
    for name, value in names.items():
        _STORE_PATHS.append((store, name, getattr(store, name)))
        setattr(store, name, value)


@pytest.fixture(autouse=True)
def _the_store_paths_come_back():
    yield
    while _STORE_PATHS:
        store, name, value = _STORE_PATHS.pop()
        setattr(store, name, value)


def fake_modules(monkeypatch, module, fakes):
    """The planner loads every sibling module it consults (`quota_gate`, `latency_plan`, `last_chance`, the prober, ...) through its one
    `load_module(name, paths)`. This makes that answer `fakes[name]` for the names given and load every other as ever. Raises when the
    planner has no `load_module`, so a stub is never installed on nothing."""
    real = module.load_module

    def load_module(name, *args, **kwargs):
        return fakes[name] if name in fakes else real(name, *args, **kwargs)

    monkeypatch.setattr(module, "load_module", load_module)


def load_model_outcomes(tmp_path, env=None):
    """A fresh `model-outcomes` module (109), every path constant redirected under `tmp_path` and
    `infra_fault` replaced with `None` (its real form dials the live canvas API, `localhost:8000` -
    never reachable, or wanted, from a test) - a test that wants to exercise the infra-fault exclusion
    injects its own stub with a `.infra_fault(cid)` callable instead.

    `model-outcomes` has no module-level side effect (its own top-level code is guarded by
    `if __name__ == "__main__":`), so this imports it whole rather than slicing definitions out with
    `ast`, the way `load_symbols_from_script` has to for a script that dials out at import time.
    """
    module = _load_module_from_path(MODEL_OUTCOMES_PATH, "model_outcomes", env or {})
    goal_dir = tmp_path / "run-snapshots"
    goal_dir.mkdir(exist_ok=True)
    module.GOAL_DIR = str(goal_dir)
    module.OUT = str(tmp_path / "model-outcomes.json")
    module.PROJECTS_ROOT = str(tmp_path / "projects")
    module.MIRROR = str(tmp_path / "mirror")
    module.ROOM_MODEL_USAGE = str(tmp_path / "mirror" / "room-model-usage.json")
    module.infra_fault = None
    return module


def load_provider_map(env=None):
    """A fresh `provider_map` (the one reader of the provider registry), reading the registry `conftest` names."""
    return _load_module_from_path(os.path.join(REPO_ROOT, "core", "litellm", "provider_map.py"),
                                  "provider_map", env or {})


def load_plan_limits(env=None):
    """A fresh `plan_limits` (the one learned-limits / plan-availability store); its pure rules need no file."""
    return _load_module_from_path(os.path.join(REPO_ROOT, "core", "litellm", "plan_limits.py"),
                                  "plan_limits_fresh", env or {})


def load_rigcore_install(env=None):
    """A fresh import of `devtools-stacks/rig-core/install` (no `.py` suffix - it is installed straight
    to `/usr/local/bin`, but this repo also runs it in place). It has no module-level side effect
    (guarded by `if __name__ == "__main__":`), so importing it whole is enough to reach its internal
    functions (`manifest_of`, `precheck`, `touches_host_safe`, ...) and to call `main(argv)` directly,
    the same way a test drives `model-plan`/`rig-autodispatch`."""
    return _load_module_from_path(RIGCORE_INSTALL_PATH, "rigcore_install", env or {})


def load_strip_thinking(tmp_path, env=None):
    """A fresh `strip_thinking.py` module (the LiteLLM callback file), imported without a running
    `litellm` proxy - it only needs the `litellm` package importable (`import litellm` at module
    scope, for callback registration) and `litellm.integrations.custom_logger.CustomLogger` to
    subclass; neither dials out or reads `/etc/litellm/*`."""
    return _load_module_from_path(STRIP_THINKING_PATH, "strip_thinking", env or {})


def function_family_source(path, entry, stop=()):
    """The text of `entry` plus every function of the same module it reaches by name (a call, or a name handed on as a callback),
    found from the module's AST, transitively. A source-text test that scans one phase of a function cut into phases would miss an
    edit in another phase; scanning the family does not. `stop` names functions that are reached but not entered (a sink the test
    pins by name, e.g. the one helper that is allowed to hold the call the test forbids elsewhere)."""
    import ast
    with io.open(path, encoding="utf-8") as fh:
        text = fh.read()
    tree = ast.parse(text)
    defs = {node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    assert entry in defs, "%s is not a top-level function of %s" % (entry, path)
    seen, todo = [], [entry]
    while todo:
        name = todo.pop(0)
        if name in seen:
            continue
        seen.append(name)
        for node in ast.walk(defs[name]):
            if isinstance(node, ast.Name) and node.id in defs and node.id not in seen and node.id not in stop:
                todo.append(node.id)
    return (chr(10)).join(ast.get_source_segment(text, defs[name]) for name in seen), seen


def read_source(path):
    """The text of a source file. For `review-server` it is the file plus every `rigcore/panel/*.py`, for `rig-autodispatch` the file plus every
    `rigcore/dispatcher/*.py`: that code is one body of text to a test that greps it for a line or an order of calls, wherever slimming has put
    that line."""
    with io.open(path, encoding="utf-8") as fh:
        text = fh.read()
    package = {"review-server": "panel", "rig-autodispatch": "dispatcher"}.get(os.path.basename(path))
    if package:
        folder = os.path.join(REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", package)
        for name in sorted(os.listdir(folder)):
            if name.endswith(".py"):
                with io.open(os.path.join(folder, name), encoding="utf-8") as fh:
                    text += "\n" + fh.read()
    return text


class _NamespaceAsLegacyPanel:
    """`rigcore._legacy_panel` for code sliced out of a rigcore module into a plain namespace: `_legacy_panel.x` is `namespace["x"]`."""

    def __init__(self, namespace):
        self._namespace = namespace

    def __getattr__(self, name):
        try:
            return self._namespace[name]
        except KeyError:
            raise AttributeError("the namespace has no %r (the test lists what the sliced code reads from review-server)" % name) from None


def _slice_moved_names(missing, namespace):
    """exec the top-level definitions of `missing` (names review-server no longer holds) from the rigcore modules they moved to."""
    import ast
    with io.open(os.path.join(REPO_ROOT, "devtools-stacks", "rig-core", "moves.json"), encoding="utf-8") as fh:
        moves = json.load(fh)
    by_module = {}
    for name in missing:
        if name in moves:
            by_module.setdefault(moves[name], set()).add(name)
    found = set()
    for dotted, wanted in by_module.items():
        module_path = os.path.join(REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", *dotted.split(".")) + ".py"
        with io.open(module_path, encoding="utf-8") as fh:
            src = fh.read()
        tree = ast.parse(src, filename=module_path)
        for node in tree.body:           # the module's own imports first: the sliced code uses them under the module's own aliases
            if isinstance(node, (ast.Import, ast.ImportFrom)) and "_legacy_panel" not in ast.get_source_segment(src, node):
                bound = {}
                try:
                    exec(compile(ast.get_source_segment(src, node), module_path, "exec"), bound)
                except ImportError:
                    continue
                for key, value in bound.items():          # only what the test did not already supply
                    if key != "__builtins__":
                        namespace.setdefault(key, value)
        for node in tree.body:
            names = set()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names = {node.name}
            elif isinstance(node, ast.Assign):
                names = {t.id for t in node.targets if isinstance(t, ast.Name)}
            if names & wanted:
                exec(compile(ast.get_source_segment(src, node), "<%s:%s>" % (dotted, sorted(names)[0]), "exec"), namespace)
                found |= names & wanted
    namespace.setdefault("_legacy_panel", _NamespaceAsLegacyPanel(namespace))
    return found


def load_symbols_from_script(path, names, extra_globals=None):
    """Execute only the named top-level definitions from a script that cannot be imported whole (it
    runs top-to-bottom at module scope with no `__main__` guard - `model-usage-json` dials Postgres
    and reads `/etc/litellm/*` the moment it is imported). This is still the *real* source text - each
    definition is sliced out of the actual file with `ast`, in the file's own order, and `exec`'d into
    one namespace - so a change to `allowances()` (or anything it references) is what the test
    exercises, without ever running the script's own top-level side effects.

    Returns the namespace dict; `names` may include function/class defs and plain assignments
    (`AS_POLICY_BY_HOST = {...}`).
    """
    import ast
    with io.open(path, encoding="utf-8") as fh:
        src = fh.read()
    tree = ast.parse(src, filename=path)
    wanted = set(names)
    found = set()
    namespace = dict(extra_globals or {})
    for node in tree.body:
        target_names = set()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            target_names = {node.name}
        elif isinstance(node, ast.Assign):
            target_names = {t.id for t in node.targets if isinstance(t, ast.Name)}
        if target_names & wanted:
            segment = ast.get_source_segment(src, node)
            exec(compile(segment, "<%s:%s>" % (os.path.basename(path), sorted(target_names)[0]), "exec"),
                 namespace)
            found |= (target_names & wanted)
    missing = wanted - found
    if missing and os.path.basename(path) == "review-server":
        # A name that moved out of review-server is sliced out of the rigcore module `moves.json` names, the same way. That module reads
        # review-server's remaining globals as `_legacy_panel.<name>`; here the namespace is the stand-in for review-server, so the
        # stub resolves them there (a test lists what it needs and stubs the rest, exactly as it did when everything was in the file).
        found |= _slice_moved_names(missing, namespace)
        missing = wanted - found
    if missing:
        raise AssertionError("could not find top-level definitions %r in %s - the file's shape "
                             "changed; update the extraction list" % (sorted(missing), path))
    return namespace


def find_function_by_marker(module, marker):
    """The name of the top-level function in `module`'s own source whose body contains the literal
    string `marker` - used to locate a function by the log text it prints (a docstring/log-line quote
    survives a rename far better than a guessed function name), for a feature this test suite was
    briefed on before it landed on origin/main. Returns None if no such function exists yet."""
    import ast
    import inspect
    try:
        src = inspect.getsource(module)
    except (OSError, TypeError):
        with io.open(module.__file__, encoding="utf-8") as fh:
            src = fh.read()
    if marker not in src:
        return None
    tree = ast.parse(src)
    lines = src.splitlines()
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        start, end = node.lineno - 1, (node.end_lineno or node.lineno)
        body = "\n".join(lines[start:end])
        if marker in body:
            return node.name
    return None


@pytest.fixture(autouse=True)
def _a_loaded_module_leaves_with_its_test():
    """Every `_load_module_from_path` registers a fresh module (bridge.py is ~10k lines, with its caches) under its own name,
    and nothing ever dropped it: a full run held every one of them and was killed by the slot's 4 GB cap at 99%. What a
    test loaded goes with it; what a module-scoped fixture loaded came before this fixture's mark and stays. The same for a module a test
    registered under a fresh `<name>_test_<n>` itself (a hook script loaded by the test file's own helper): 176 of them stayed in `sys.modules`."""
    mark = len(_LOADED)
    known = set(sys.modules)
    yield
    gone = set(_LOADED[mark:]) | {name for name in set(sys.modules) - known if _FRESH_NAME.match(name)}
    for name in gone:
        sys.modules.pop(name, None)
    _forget_atexit(lambda owner: owner in gone)
    loaded_here = len(_LOADED) > mark
    del _LOADED[mark:]
    if loaded_here:
        # A loaded bridge / review-server forwards what a test assigns on it (`module.start_conversation = lambda ...`) to the `rigcore` module that owns
        # the name, and that module is the one every later bare `import rigcore.x` in the process gets: the next test that loads purges it first, but a
        # test that only imports it (`tests/test_a_reviewer_checkout_in_the_main_tree_is_refused.py`) ran on the stub, whenever the same xdist worker had
        # run such a loading test before it (2026-11-22: `--affected` only, where the tests that would have purged in between were deselected).
        # The generation a test made dirty leaves with that test.
        _purge_rigcore()


@pytest.fixture
def bridge(tmp_path):
    module, router = load_bridge(tmp_path)
    return types.SimpleNamespace(module=module, router=router, tmp_path=tmp_path)


@pytest.fixture
def review_server(tmp_path):
    return load_review_server(tmp_path)


@pytest.fixture
def autodispatch(tmp_path):
    return load_autodispatch(tmp_path)


@pytest.fixture
def room_outcome_audit(tmp_path):
    return load_room_outcome_audit(tmp_path)


@pytest.fixture
def stale_holds(tmp_path):
    return load_stale_holds(tmp_path)


@pytest.fixture
def litellm_reload(tmp_path, monkeypatch):
    monkeypatch.setenv("GATEWAY_RESTARTS_FILE", str(tmp_path / "gateway-restarts.json"))     # not the host's
    return load_litellm_reload(tmp_path)


@pytest.fixture
def canvas_lane_follow(tmp_path):
    return load_canvas_lane_follow(tmp_path)


@pytest.fixture(autouse=True)
def _no_quota_hold_outlives_its_test():
    """quota_gate's holds live in one module every copy of the file shares (sys.modules), so a 429 one test fed to its
    callback would otherwise be a spent provider in the next."""
    yield
    held = sys.modules.get("rig_quota_holds")
    if held is not None:
        held.__dict__.get("rows", {}).clear()


@pytest.fixture(autouse=True)
def _a_test_never_notifies_or_records_on_the_host(monkeypatch, tmp_path):
    """The gateway tools tell a human through `lib/notify.py` (the hook `FREE_LLM_NOTIFY` names, else a local notices
    file). A test that reaches such a notice must not run the host's real hook or append to the host's notices file: no
    hook, a notices file and an etc directory of the test's own. A test about the hook sets what it needs itself."""
    monkeypatch.setenv("FREE_LLM_NOTIFY", "")
    monkeypatch.setenv("FREE_LLM_NOTICES", str(tmp_path / "free-llm-notices.jsonl"))
    monkeypatch.setenv("FREE_LLM_ETC", str(tmp_path / "free-llm-etc"))
    monkeypatch.setenv("RIG_HOST_STOPS", str(tmp_path / "host-stops.json"))      # `hoststop.refresh` in a tool's main writes the test's own record


@pytest.fixture(autouse=True)
def _the_registry_is_the_repos(monkeypatch):
    """`provider_map` reads the provider registry for every name a tool resolves; a test names the repo's own copy (a
    synthetic registry is `monkeypatch.setenv("LITELLM_REGISTRY", ...)` in the test), never whatever /etc/litellm holds."""
    monkeypatch.setenv("LITELLM_REGISTRY", os.path.join(REPO_ROOT, "core", "litellm", "providers-registry.json"))
    provider = sys.modules.get("provider_map")
    if provider is not None:
        provider.reset()


def host_lib(tmp_path):
    """A stand-in for a host's /usr/local/lib with this checkout's rigconf, envfile, filestore, secretmask and projectsource (the bare-name libraries a host
    script imports from there): a script run as a subprocess is pointed at it with SLOTENV_LIB, so it never loads a host's older install."""
    lib = os.path.join(str(tmp_path), "host-lib")
    os.makedirs(lib, exist_ok=True)
    for source in (os.path.join(REPO_ROOT, "devtools-stacks", "host-scripts", "rigconf.py"), os.path.join(GATEWAY_LIB, "envfile.py"),
                   os.path.join(GATEWAY_LIB, "filestore.py"), os.path.join(RIGCORE_PKG_ROOT, "rigcore", "common", "secretmask.py"),
                   os.path.join(RIGCORE_PKG_ROOT, "rigcore", "common", "projectsource.py")) + tuple(
                       os.path.join(REPO_ROOT, "devtools-stacks", "app-host-scripts", name)
                       for name in ("projlib.py", "projaccess.py", "projbackup.py", "projstore.py", "projjobs.py", "projwebdav.py",
                                    "projbranch.py")):
        shutil.copyfile(source, os.path.join(lib, os.path.basename(source)))
    return lib
