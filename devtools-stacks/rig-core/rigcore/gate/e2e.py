"""`rigcore.gate.e2e` - the merge gate's browser half for a component: which e2e specs a branch earns, and what a run of them says.

A component's gate used to be its `npm test` (the unit suite) and nothing else: pie-js's element has no unit coverage to speak of and 444
Playwright tests, and every agent stage of October was merged on jsdom only (task `pie-js-e2e-gate-before-merge`). The runner for it exists
already - `sk-run e2e <component> [spec[,spec...]] --in=<tree>` (serverkit `run_e2e`), the component's own Playwright config, DESKTOP projects
only (a mobile project has killed hosts), in the room's own tree - and `checkplan` maps a task's `proj-test <component> e2e-desktop` onto it.
This module decides WHAT to ask of it and how to read the answer; `rigcore.gate.tests._component_gate_run` runs it as one more part of the
component's run, so its verdict, its line and its record are the gate's own (`test_green`, `test_line`, `test_history`).

What a branch earns, from data and never from a name:

* a project has an e2e gate when its own `package.json` has a `test:e2e` script (`tests.project_runners`, read from the branch);
* a diff that changes no code (documentation by `common.runverdict`'s positive list) earns no run - the same rule as a recorded run's validity;
* the specs the branch touches (changed `*.spec.*` files under an `e2e/` directory), plus the project's smoke set: `.freellm/e2e-smoke`, one spec
  path a line, `#` for a comment. Up to `MAX_SPECS` go in one call; more, or a project that declares no smoke set and a diff that touches no spec,
  run the project's whole desktop suite - slower, never silent: a project narrows its gate by declaring a smoke set.

Red is read against `.freellm/e2e-known-red` (a spec path, or `path > test title` the way Playwright prints it) - the failures the base has
and a branch is not charged for. It is a file of the project and not a base run because the base cannot be measured here: `sk-run e2e` on a
component runs only in a tree ("it builds and writes bundles into the tree it runs in, which the canonical checkout must never get"). The
decision "is this red new" has `onbase.red_only_where_base_is_red` as its owner for suites the base can run; this is the one place for a suite it
cannot, and says so in the line. A run that names fewer failing tests than its own `failed` count is unreadable and stays red.
"""
import re
import shlex

import rigcore.actions.result as _result
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.runverdict as _runverdict
from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.gate.landing as _landing
from rigcore import records as _records

SMOKE_FILE = ".freellm/e2e-smoke"
KNOWN_RED_FILE = ".freellm/e2e-known-red"
MAX_SPECS = 30                  # what `sk-run-e2e.sh` takes in one call (E2E_MAX_SPECS)
STEP_TIMEOUT_S = 1700           # serverkit caps a call at 1800 s; a whole desktop suite is ~8 min, a narrow set a few

_SPEC_PATH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/@-]*$")
_IS_SPEC = re.compile(r"(?:^|/)e2e/(?:.+/)?[^/]+\.(?:spec|test)\.[cm]?[jt]sx?$")
# a failing test as Playwright prints it, in the detail blocks (`  1) [desktop] › file:12:3 › title`) and in the summary list
_FAILING = re.compile(r"^(?:\d+\)\s+)?\[[^\]]+\]\s+›\s+(\S+?):\d+:\d+\s+›\s+(.+)$")


def e2e_spec_paths(names):
    """The e2e spec files among `names` (a diff), in order, once each: under an `e2e/` directory, named `*.spec.*` or `*.test.*`, never in a
    `__tests__` folder (those run under the unit runner) and only a path sk-run's argument check would take."""
    found = []
    for name in names or ():
        name = str(name).strip()
        if _IS_SPEC.search(name) and "/__tests__/" not in name and _SPEC_PATH.match(name) and ".." not in name and name not in found:
            found.append(name)
    return found


def list_file_lines(text):
    """The entries of a `.freellm` list file: one a line, blanks and `#` comments dropped, each trimmed."""
    return [ln.strip() for ln in str(text or "").splitlines() if ln.strip() and not ln.strip().startswith("#")]


def read_branch_file(project, branch, path):
    """The text of `path` on `branch` of `project` (`git show`, read through the canvas's own bash like the manifests), "" when the branch has no
    such file, None when git did not answer at all. The marker keeps "no file" apart from "no answer"."""
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    ref = "%s:%s" % (branch, path) if branch else ""
    cmd = ("git -C %s show %s 2>/dev/null; echo; echo @@@END" % (shlex.quote(root), shlex.quote(ref))) if ref else \
        ("cat %s 2>/dev/null; echo; echo @@@END" % shlex.quote("%s/%s" % (root, path)))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": cmd, "timeout": 30}) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("e2e:", "could not read %s of %s: %s" % (path, project, str(e)[:80]))
        return None
    said = str(out.get("stdout") or out.get("output") or "")
    if "@@@END" not in said:
        return None
    return said.split("@@@END", 1)[0]


def declared_smoke(project, branch):
    """The project's declared smoke set: the valid spec paths of `.freellm/e2e-smoke` on the branch (an unreadable or missing file is no smoke set)."""
    return [p for p in list_file_lines(read_branch_file(project, branch, SMOKE_FILE)) if _SPEC_PATH.match(p) and ".." not in p][:MAX_SPECS]


def declared_known_red(project, branch):
    """The failures the project says its base has: the entries of `.freellm/e2e-known-red`."""
    return set(list_file_lines(read_branch_file(project, branch, KNOWN_RED_FILE)))


def earned_specs(project, branch, changed, runners, decl=None):
    """What the branch earns: `{"specs": [paths], "touched": n, "smoke": n}` (`specs` empty = the whole desktop suite), or None when no e2e
    gate applies - the project has no `test:e2e` script (`runners["e2e"]`; unreadable manifests are no suite), or the diff changes no code.
    `decl`: where the project's declared smoke set is read - the merge target's head (toolchain packs design 2026-10-25, M1), never the
    branch: a branch's own edit of `.freellm/e2e-smoke` must not choose its own gate. Without one, `branch` as before."""
    if not runners or not runners.get("e2e"):
        return None
    if not changed or not _runverdict.code_files(changed):
        return None
    touched = e2e_spec_paths(changed)
    smoke = declared_smoke(project, decl or branch)
    specs = list(dict.fromkeys(touched + [s for s in smoke if s not in touched]))
    if not specs or len(specs) > MAX_SPECS:
        return {"specs": [], "touched": len(touched), "smoke": len(smoke)}
    return {"specs": specs, "touched": len(touched), "smoke": len(smoke)}


def playwright_failures(said):
    """`{identity: count}` of the failing tests a Playwright report names, the identity being `file > title` without the line and column (they move
    with every edit), or None when the report cannot account for the run: fewer names than its own `failed` count."""
    text = _result.shape(said)
    ids = {}
    for raw in str(said or "").splitlines():
        found = _FAILING.match(" ".join(raw.split()))
        if found:
            key = "%s > %s" % (found.group(1), found.group(2).strip())
            ids[key] = ids.get(key, 0) + 1
    if not ids or len(ids) < int(text["counts"].get("failed") or 0):
        return None
    return ids


def is_known_red(identity, known):
    """Whether a failing identity (`file > title`) is one the project declared red on the base: the whole identity or its spec file."""
    return identity in known or identity.split(" > ", 1)[0] in known


def run_planned(project, key, plan_, known=frozenset()):
    """(green|None, line, excerpt) of the planned specs run in the tree `key` (the room's, or its branch as it would land: `gate.landing`): serverkit
    `run_e2e`, the desktop projects of the project's own Playwright config. None is "not measured" (serverkit refused or did not answer, no exit code, or no test reported): never green.
    A red run whose every failing test is in `known` is green and says how many it forgave."""
    if not key:
        return None, _i18n.t("gate.tests.no_own_tree"), ""
    specs = plan_["specs"]
    args = {"app": _records.project_leaf(project), "spec": ",".join(specs), "worktree": key, "timeout": STEP_TIMEOUT_S}
    got = _result.interpret(_landing.run_in_tree("run_e2e", args, timeout=STEP_TIMEOUT_S + 100), "e2e", "run_e2e",
                            _i18n.t("gate.tests.serverkit_no_result"))
    if got["state"] in (_result.UNREACHABLE, _result.UNMEASURED):
        return None, got["line"], ""
    said, code = got["said"], got["exit"]
    shaped = _result.shape(said, code)
    counts = shaped["counts"]
    what = _i18n.t("gate.e2e.set", n=len(specs), touched=plan_["touched"], smoke=plan_["smoke"]) if specs else _i18n.t("gate.e2e.whole")
    if not counts["reported"]:
        tail = [ln.strip() for ln in said.splitlines() if ln.strip()]
        return None, _i18n.t("gate.e2e.no_report", what=what, code=code, tail=" / ".join(tail[-3:])[:160] or _i18n.t("gate.tests.no_output")), ""
    summary = " ".join(x for x in ("%s passed" % counts["passed"] if "passed" in counts else "",
                                   "%s failed" % counts["failed"] if "failed" in counts else "",
                                   "%s skipped" % counts["skipped"] if "skipped" in counts else "") if x) or shaped["line"]
    if int(code) == 0:
        return True, _i18n.t("gate.e2e.green", what=what, summary=summary), ""
    ids = playwright_failures(said)
    fresh = sorted(name for name in (ids or {}) if not is_known_red(name, known))
    if ids is not None and not fresh:
        return True, _i18n.t("gate.e2e.known", what=what, summary=summary, n=len(ids)), ""
    shown = "; ".join(fresh[:3]) + (" (+%d)" % (len(fresh) - 3) if len(fresh) > 3 else "") if fresh else _i18n.t("gate.e2e.unreadable")
    return False, _i18n.t("gate.e2e.red", what=what, summary=summary, shown=shown), "\n".join(fresh[:10]) or shaped["excerpt"]


def component_e2e_part(project, key, branch, changed, runners, report=None, decl=None):
    """The e2e part of a component's gate run - (green|None, line, excerpt), or None when the branch earns none (`earned_specs`). The one entry
    `gate.tests._component_gate_run` calls. A part that is not green takes `report["said"]` away: the unit run's output is what the base comparison
    forgives red by, and it must never forgive a red this part found. `decl`: the merge target's head, where `.freellm/e2e-smoke` and
    `.freellm/e2e-known-red` are read (a branch's own edit of its known-red list does not count); without one, `branch`."""
    wanted = earned_specs(project, branch, changed, runners, decl)
    if not wanted:
        return None
    got = run_planned(project, key, wanted, declared_known_red(project, decl or branch))
    if got[0] is not True and report is not None:
        report.pop("said", None)
    return got


__all__ = ['KNOWN_RED_FILE', 'MAX_SPECS', 'SMOKE_FILE', 'component_e2e_part', 'declared_known_red', 'declared_smoke', 'e2e_spec_paths', 'earned_specs',
           'is_known_red', 'list_file_lines', 'playwright_failures', 'read_branch_file', 'run_planned']
