"""The s4 two-version gate's fixtures (docs/design/2026-10-25-self-update-from-release-tags.md, step 4).

The design's requirement: the previous release's state readers run against files the candidate really
wrote, and the candidate's readers against files the previous release really wrote (settings store,
bridge state, gateway policy files, contract files). `cut` runs this suite in its own test slot
(rig/releasecut.py:check_two_version), passing the two IMMUTABLE commit SHAs as pytest arguments; a
first tag, with no previous tag, passes `--two-version-bootstrap` together with the `installed` SHA and
is explicitly labelled a one-version bootstrap, never presented as a two-version pair.

The pair is resolved strictly (tests/two-version/tv2_pair.py, shared with tests/mutation): an invalid
override, a ref that is not in the repository, a ref whose
code is missing, a pair that is not this repository's HEAD against an ancestor, or a mandatory scenario
that did not run are FAILURES (rc 2), never `pytest.skip` - a gate that cannot prove the property must
refuse the cut, not wave it through. The behaviour is exercised by s4_actor.py, which runs one subprocess
per (revision, role) with its environment set before any import, the revision's code extracted from git,
the host's own files, libraries and commands sealed behind tv2_boundary.py, and one empty directory per
(surface, direction) that its writer fills and its reader reads - so no module state, host sys.path, live
store or default hoststop can leak between the two versions, and no writer's receipt can be met by a
leftover. What ran is judged at the end of the session from the run's own reports (tv2_reports), not from
a ledger a previous run may have left behind.
"""
import io
import json
import os
import subprocess
import sys
import tarfile

import pytest

# The root tests/conftest.py is already imported by pytest under the name `conftest`; load it
# explicitly by path under its own name (the tests/tier2/conftest.py pattern) so this file reaches the
# shared loader machinery (git_show, _load_module_from_path) without shadowing it. Its import also puts
# the host's own store paths out of reach of everything in this process, which is one more seal a run on
# a live host gets for free.
import importlib.util
_ROOT_CONFTEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "conftest.py")
_spec = importlib.util.spec_from_file_location("rig_tests_root_conftest", _ROOT_CONFTEST)
root = importlib.util.module_from_spec(_spec)                                                    # noqa: F841  (loaded for its effects)
_spec.loader.exec_module(root)

# The strict pair resolution, shared with tests/mutation (tv2_pair): a rule that lived twice would let one
# suite test a pair the other would refuse. The names stay importable from here for this suite's tests.
from tv2_pair import ACTOR, REPO_ROOT, resolve_pair, verify_pair     # noqa: E402,F401

# The one behavioural scenario each s4 surface must contribute, and no cut without it.
MANDATORY_SCENARIOS = ("settings", "bridge", "policy-providers", "guard", "usage-json",
                       "config-yaml", "health", "watch-report")
_SRC_BASE = None                                     # the session temp dir holding one extraction per SHA
import tv2_reports                                   # noqa: E402  (the session-end ledger, beside this file)

# Every outcome of this session, and the config that carries them. They start empty in `pytest_configure`
# and nowhere else: no earlier run's output is read, so a gate cannot inherit a green one, and no file is
# written, so no file goes stale.
_REPORTS = {"config": None}
_RECEIPTS = {}                                       # case -> the writer's receipt its reader reads from


def pytest_configure(config):
    config.tv2_reports = {}
    _REPORTS["config"] = config


def pytest_runtest_logreport(report):
    """Every outcome of this session - on the xdist controller too, where a worker's report is
    republished. A skipped or failed case is recorded as what it was, not dropped."""
    config = _REPORTS["config"]
    reports = getattr(config, "tv2_reports", None)
    if reports is None:
        return
    reports[report.nodeid] = report.outcome


def pytest_addoption(parser):
    """The two immutable commit SHAs `cut` hands this suite, and the bootstrap marker for a first tag
    (no previous tag: `installed` is passed, labelled a one-version pair)."""
    g = parser.getgroup("two-version")
    g.addoption("--two-version-prev", dest="tv_prev", default=os.environ.get("TWO_VERSION_PREV", ""),
                help="immutable 40-hex commit SHA of the previous release")
    g.addoption("--two-version-cand", dest="tv_cand", default=os.environ.get("TWO_VERSION_CAND", ""),
                help="immutable 40-hex commit SHA of the candidate")
    g.addoption("--two-version-bootstrap", dest="tv_bootstrap", action="store_true",
                default=bool(os.environ.get("TWO_VERSION_BOOTSTRAP")),
                help="there is no previous tag: prev is `installed`'s SHA, a one-version pair")


# resolve_pair, verify_pair (and REPO_ROOT, ACTOR) live in tv2_pair; this file keeps the pytest hooks,
# fixtures and the actor runner that the gate's tests import from here (run_actor, MANDATORY_SCENARIOS).


@pytest.fixture(scope="session")
def pair(request):
    """The resolved strict pair; a bad pair raises here, erroring the suite (a refusal), never a skip."""
    opt = request.config.getoption
    return verify_pair(*resolve_pair(opt("tv_prev"), opt("tv_cand"), opt("tv_bootstrap")))


@pytest.fixture(scope="session")
def srcdir(tmp_path_factory):
    """One extracted tree per SHA, reused across this session's actor subprocesses (the same revision's
    bytes, extracted once). pytest owns the temp dir under its own root, so nothing is left behind."""
    return session_srcbase(tmp_path_factory)


def session_srcbase(tmp_path_factory):
    global _SRC_BASE
    if _SRC_BASE is None:
        _SRC_BASE = str(tmp_path_factory.mktemp("tv2-src"))
    return _SRC_BASE


def _extracted(sha):
    if _SRC_BASE is None:
        raise AssertionError("the srcdir fixture did not initialise: a test must depend on it before running an actor")
    dest = os.path.join(_SRC_BASE, sha)
    if not os.path.isdir(os.path.join(dest, "devtools-stacks")):
        os.makedirs(dest, exist_ok=True)
        arch = subprocess.run(["git", "archive", sha, "devtools-stacks/rig-core", "core",
                               "devtools-stacks/host-scripts", "devtools-stacks/litellm"],
                              cwd=REPO_ROOT, capture_output=True, timeout=120)
        if arch.returncode != 0:
            raise AssertionError("cannot extract %s: %s" % (sha, arch.stderr.decode("utf-8", "replace").strip()))
        with tarfile.open(fileobj=io.BytesIO(arch.stdout)) as tf:
            try:
                tf.extractall(dest, filter="data")       # 3.12+: the plain-file filter git archive needs
            except TypeError:                             # older interpreters have no such argument
                tf.extractall(dest)
    return dest


def run_actor(surface, role, sha, tmp_path, case, drop=None, additive=False,
              mutate=None):
    """Run s4_actor.py in its own subprocess and return its JSON. A missing JSON object or a non-zero
    exit is a hard failure (the reader could not run), raised, not swallowed. `mutate` is
    `(relpath, old, new)`: a producer source mutation, applied to the extracted scratch tree.

    `case` names the pair a produce and its reader share: one directory per (surface, direction,
    variant), empty when the writer starts. The writer returns a receipt - the artifact it wrote, that
    the artifact was not there before it ran, and that it is on disk now - and the reader of the same
    case reads that directory. So a reader that answers anything has answered this writer's work: nothing
    from an earlier case, nothing from a previous run and nothing from the host can stand in for it.
    """
    here = os.path.join(str(tmp_path), case)
    if role == "produce":
        if os.path.isdir(here) and os.listdir(here):
            raise AssertionError("%s: the %s writer's directory already holds %s - a produce starts on an "
                                 "empty directory so its receipt proves its own artifact"
                                 % (surface, case, sorted(os.listdir(here))[:4]))
        _RECEIPTS.pop(case, None)
    else:
        receipt = _RECEIPTS.get(case)
        if receipt is None:
            raise AssertionError("%s: the %s reader has no writer's receipt in this case - a read without "
                                 "a write is not a two-version read" % (surface, case))
    cmd = [sys.executable, ACTOR, "--sha", sha, "--role", role, "--surface", surface,
           "--dir", here, "--repo", REPO_ROOT, "--src-dir", _extracted(sha)]
    if drop:
        cmd += ["--drop", drop]
    if additive:
        cmd += ["--additive"]
    if mutate:
        cmd += ["--mutate-src", mutate[0], "--mutate-old", mutate[1], "--mutate-new", mutate[2]]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    try:
        payload = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise AssertionError("actor gave no JSON (%s %s @ %s): rc=%d out=%r err=%r"
                             % (surface, role, sha[:12], done.returncode,
                                done.stdout[-300:], done.stderr[-300:]))
    if role == "produce":
        produced = payload.get("produced") or {}
        for key in ("artifact", "fresh", "on_disk"):
            if key not in produced:
                raise AssertionError("%s @ %s: the produce returned no %r receipt (%r)"
                                     % (surface, sha[:12], key, payload.get("error") or payload))
        if not produced["fresh"]:
            raise AssertionError("%s @ %s: %s already existed before the writer ran, so its receipt is not "
                                 "its own work" % (surface, sha[:12], produced["artifact"]))
        if not produced["on_disk"] or not os.path.exists(os.path.join(here, produced["artifact"])):
            raise AssertionError("%s @ %s: the write of %s is not on disk"
                                 % (surface, sha[:12], produced["artifact"]))
        _RECEIPTS[case] = produced
    return payload


def pytest_sessionfinish(session, exitstatus):
    """The session-end ledger (tv2_reports): every mandatory scenario must be reported PASSED by THIS run,
    and nothing in the suite may have been skipped. A run that cannot say so refuses the cut: the exit
    status is what the release run reads, and the refusal is printed where the run's log will carry it.

    Judged where the whole run is known - the xdist controller, which is republished every worker's
    report, or a solo run - because a worker knows only the slice it ran, so its own verdict would refuse
    a run whose other half passed in the other worker (the bug this replaced).
    """
    tv2_reports.judge(session, dict(getattr(session.config, "tv2_reports", {})), MANDATORY_SCENARIOS)