"""tests/mutation: the producer no longer does its job, and the other version's reader must say so.

The two-version gate (tests/two-version) proves that one revision's writer and the other's reader agree
about a shape. This suite proves the half of that agreement a well-behaved run cannot show: when the
writer's own source no longer puts a required contract field into the artifact, or loses the line that
writes the artifact at all, or never runs, the OTHER version's reader must fail closed - report that it
could not read, and never present a value it did not read. That is the property the design's step 4
exists for, and the only place it is visible, because in every other test the producer behaves.

It is release-only for the same reason as the two-version suite (`rig/pt.py:RELEASE_ONLY_DIRS`, run by
`rig/releasecut.py` in the cut's own slot), and it keeps its own conftest because its rules differ:

* a produce whose mutation removed the write legitimately leaves NO artifact - that IS the scenario - so
  the receipt here is "the writer really ran and nothing is on disk", not "the artifact is on disk";
* a read with no writer at all is a mandatory scenario, where the two-version suite would refuse it as a
  harness error;
* every mutation rewrites a source file in the tree it is given, so each case extracts its own tree: the
  two-version suite shares one extraction per SHA, and under xdist one worker's mutation would land in
  another worker's produce.

The frozen pair and its strict resolution are the two-version suite's, imported from `tv2_pair` (a rule
that lived twice would let one suite test a pair the other would refuse). The option names are this
suite's own, because a pytest session refuses two suites that both declare `--two-version-prev`; the
environment defaults are the same pair, since the cut hands both suites one pair by construction.

What ran is judged at the end of the session from the run's own reports (tv2_reports.judge), on the xdist
controller or a solo run: every mandatory case must be reported passed by THIS run, and nothing may be
skipped. A partial mutation suite is a refusal, not a green one.
"""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
_TV2 = os.path.dirname(HERE) + os.sep + "two-version"
if _TV2 not in sys.path:
    sys.path.insert(0, _TV2)
import tv2_pair                                                     # noqa: E402  (the strict frozen pair)
import tv2_reports                                                  # noqa: E402  (the shared session-end ledger)

REPO_ROOT = tv2_pair.REPO_ROOT
ACTOR = tv2_pair.ACTOR

# The artifact each surface's writer lays down, so a produce may only start where its own artifact is not
# yet. It is checked against the actor's own receipt on every produce, so it cannot drift quietly.
ARTIFACT = {"watch-report": "watch-report.json", "usage-json": "usage.json",
            "health": "health.json", "guard": "guard.json"}

# The scenarios a cut may not skip: (surface, what its writer stopped doing). The case id each one gets is
# "<surface>-<scenario>", which is what the session-end ledger counts.
MANDATORY = (
    ("watch-report", "missing-run"),
    ("watch-report", "field-gone"),
    ("watch-report", "write-gone"),
    ("watch-report", "late-write"),
    ("usage-json", "missing-run"),
    ("usage-json", "field-gone"),
    ("usage-json", "write-gone"),
    ("health", "missing-run"),
    ("health", "field-gone"),
    ("health", "write-gone"),
    ("guard", "missing-run"),
    ("guard", "write-gone"),
)
REQUIRED_NODE = "test_the_other_versions_reader_refuses_a_producer_that_no_longer_writes"

# Every outcome of this session, and the config that carries them. They start empty in `pytest_configure`
# and nowhere else: no earlier run's output is read, so a gate cannot inherit a green one.
_REPORTS = {"config": None}
_RECEIPTS = {}                                                      # case -> the writer's receipt its reader reads from


def case_id(surface, scenario):
    """The one name a (surface, scenario) pair is known by, to a reader of the run's log and to the ledger."""
    return "%s-%s" % (surface, scenario)


def pytest_configure(config):
    config.mutation_reports = {}
    _REPORTS["config"] = config


def pytest_runtest_logreport(report):
    """Every outcome of this session - on the xdist controller too, where a worker's report is republished.
    A skipped or failed case is recorded as what it was, not dropped."""
    config = _REPORTS["config"]
    reports = getattr(config, "mutation_reports", None)
    if reports is None:
        return
    reports[report.nodeid] = report.outcome


def pytest_addoption(parser):
    """The same immutable pair of commit SHAs the two-version suite is handed, under this suite's own
    option names (a pytest session refuses two suites that declare the same one). The environment
    defaults are the pair's, so one `export` serves both suites."""
    g = parser.getgroup("producer-mutation")
    g.addoption("--mutation-prev", dest="mut_prev", default=os.environ.get("TWO_VERSION_PREV", ""),
                help="immutable 40-hex commit SHA of the previous release")
    g.addoption("--mutation-cand", dest="mut_cand", default=os.environ.get("TWO_VERSION_CAND", ""),
                help="immutable 40-hex commit SHA of the candidate")
    g.addoption("--mutation-bootstrap", dest="mut_bootstrap", action="store_true",
                default=bool(os.environ.get("TWO_VERSION_BOOTSTRAP")),
                help="there is no previous tag: prev is `installed`'s SHA, a one-version pair")


@pytest.fixture(scope="session")
def pair(request):
    """The resolved strict pair; a bad pair raises here, erroring the suite (a refusal), never a skip."""
    opt = request.config.getoption
    return tv2_pair.verify_pair(*tv2_pair.resolve_pair(opt("mut_prev"), opt("mut_cand"), opt("mut_bootstrap")))


def run_case(surface, role, sha, tmp_path, case, mutate=None, no_writer=False):
    """Run s4_actor.py in its own subprocess for one mutation case and return its JSON. A missing JSON
    object, a non-zero exit or an `ok: false` is a hard failure (the reader could not run), raised, not
    swallowed.

    `case` names the directory one produce and its reader share, empty of the surface's own artifact when
    a writer starts (the late-write scenario aside, and there the actor's own receipt proves the artifact
    was not there before it ran). No `--src-dir` is passed, so the actor extracts the revision itself into
    the case directory: a mutation rewrites a source file in the tree it is given, and a tree shared with
    another case would let one case's mutation land in another's produce.

    `mutate` is `(relpath, the producer's own line, what it becomes)`; a produce asked to mutate must
    report the mutation as applied, or this case tested nothing. `no_writer` allows the missing-run
    scenario: a read with no writer at all, which every other scenario in this suite is gated against.
    """
    here = os.path.join(str(tmp_path), case)
    cmd = [sys.executable, ACTOR, "--sha", sha, "--role", role, "--surface", surface,
           "--dir", here, "--repo", REPO_ROOT]
    if role == "produce":
        own = os.path.join(here, ARTIFACT[surface])
        if os.path.exists(own):
            raise AssertionError("%s: %s is already in %s, so a produce here could not prove its own work"
                                 % (surface, ARTIFACT[surface], case))
        _RECEIPTS.pop(case, None)
    elif not no_writer and case not in _RECEIPTS:
        raise AssertionError("%s: the %s reader has no writer's receipt in this case - a read without a "
                             "write is not a two-version read (the missing-run scenario passes "
                             "no_writer=True)" % (surface, role))
    if mutate:
        cmd += ["--mutate-src", mutate[0], "--mutate-old", mutate[1], "--mutate-new", mutate[2]]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    try:
        payload = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise AssertionError("actor gave no JSON (%s %s @ %s): rc=%d out=%r err=%r"
                             % (surface, role, sha[:12], done.returncode,
                                done.stdout[-300:], done.stderr[-300:]))
    if not payload.get("ok"):
        raise AssertionError("the %s %s @ %s did not run cleanly: %s"
                             % (surface, role, sha[:12], payload.get("error")))
    if role == "produce":
        produced = payload["produced"]
        for key in ("artifact", "fresh", "on_disk"):
            if key not in produced:
                raise AssertionError("%s @ %s: the produce returned no %r receipt (%r)"
                                     % (surface, sha[:12], key, produced))
        if produced["artifact"] != ARTIFACT[surface]:
            raise AssertionError("%s: the writer wrote %r and this suite names %r - one of the two is wrong"
                                 % (surface, produced["artifact"], ARTIFACT[surface]))
        if not produced["fresh"]:
            raise AssertionError("%s @ %s: %s already existed before the writer ran, so its receipt is not "
                                 "its own work" % (surface, sha[:12], produced["artifact"]))
        if mutate and not payload.get("source_mutated"):
            raise AssertionError("%s: the mutation of %s was not applied, so this case tested nothing"
                                 % (surface, mutate[0]))
        _RECEIPTS[case] = produced
    return payload


def pytest_sessionfinish(session, exitstatus):
    """Every mandatory scenario must be reported passed by THIS run, and nothing may be skipped: a
    mutation suite that ran half of its cases would look green while the other half of the property is
    unproven, which is exactly what this suite is here to prevent."""
    tv2_reports.judge(session, dict(getattr(session.config, "mutation_reports", {})),
                      [case_id(*one) for one in MANDATORY], required_node=REQUIRED_NODE)