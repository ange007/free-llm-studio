"""`rigcore.gate.builds` - a library's gate also proves it compiles (task rig-gate-2026-11-02-a-library-merges-with-a-build-that-does-not-build).

A library's gate was its unit suite and nothing else, so a merge that left `src/utils/index.ts` importing what `helpers.ts` no longer exported
landed (efi 67abcd3: unit 661 passed) and every project that builds the library stopped. A library (`records.is_library_project`: components/*, libs/*)
whose `package.json` has a `typecheck` / `type-check` script now runs it as one more part of `gate.tests._component_gate_run`; a library with no such script
but a `build` runs that instead, the only proof it compiles. The consumer check proves a node edge by `unit` + `typecheck` (`consumers.NODE_SUITES`) the same way.

Why typecheck and not both: measured on the app host (efi, 2026-11-03) unit 495 s, typecheck 46 s, build 147 s - and `build` takes the host's exclusive
heavy lock (`BUILTIN_SUITES` heavy `x`), typecheck the shared one. The break that stopped 47 vbb tasks is a TS2305, which typecheck reports.

What is not run: a stage-0 room (its red is the point, `check_expect: runs`), a docs-only or test-only diff (`consumers.diff_exempt`, the consumer
check's own exemption) and a branch whose unit run is red already. A red typecheck that is red on the canonical base with the same errors is forgiven
(`forgiven_by_base`): the branch adds none. `build` writes into the tree it runs in, so it is never run on the base and never forgiven.
"""
import re

import rigcore.actions.result as _result
import rigcore.common.i18n as _i18n
import rigcore.gate.consumers as _consumers
import rigcore.gate.landing as _landing
from rigcore import records as _records
from rigcore import serverkit as _serverkit

_ERROR_LINE = re.compile(r"\berror\b|\bTS\d{4}\b|is not exported", re.I)
_POSITION = re.compile(r"\(\d+[,:]\d+\)|:\d+:\d+")


def library_suite(runners):
    """The suite a library's gate adds to its unit run (`typecheck`, else `build`), or "" when its scripts name neither / are unread."""
    if not runners:
        return ""
    return "typecheck" if runners.get("typecheck") else "build" if runners.get("build") else ""


def earns(project, runners, changed, stage0=False):
    """The suite this branch earns (see `library_suite`) - "" for an application, a stage 0, a docs/test-only or unknown diff."""
    if stage0 or not _records.is_library_project(project) or not changed or _consumers.diff_exempt(changed):
        return ""
    return library_suite(runners)


def error_keys(said):
    """The error lines of a typecheck/build output with their line and column dropped (they move with every edit): the identities a base is compared by."""
    return {" ".join(_POSITION.sub("", ln).split()) for ln in str(said or "").splitlines() if _ERROR_LINE.search(ln)}


def forgiven_by_base(suite, said, base_said):
    """True when a red `typecheck` names errors and every one of them is on the canonical base too. Never for `build`; never without a readable error."""
    if suite != "typecheck":
        return False
    mine = error_keys(said)
    return bool(mine) and mine <= error_keys(base_said)


def run_part(project, key, suite):
    """(green|None, line, excerpt) of `suite` in the tree `key` (serverkit `run_suite`), read by its exit code; None when it was not measured."""
    if not key:
        return None, _i18n.t("gate.tests.no_own_tree"), ""
    leaf = _records.project_leaf(project)
    got = _result.interpret(_landing.run_in_tree("run_suite", {"app": leaf, "suite": suite, "worktree": key, "timeout": 1500}, timeout=1600),
                            suite, "run_suite", _i18n.t("gate.tests.serverkit_no_result"))
    if got["state"] in (_result.UNREACHABLE, _result.UNMEASURED):
        return None, "%s: %s" % (suite, got["line"]), ""
    if got["state"] == _result.GREEN:
        return True, _i18n.t("gate.builds.green", suite=suite), ""
    if suite == "typecheck":
        base = _result.interpret(_serverkit.sk_call("run_suite", {"app": leaf, "suite": suite, "timeout": 900}, timeout=1000),
                                 suite, "run_suite", _i18n.t("gate.tests.serverkit_no_result"))
        if base["state"] == _result.RED and forgiven_by_base(suite, got["said"], base["said"]):
            return True, _i18n.t("gate.builds.on_base", suite=suite, n=len(error_keys(got["said"]))), ""
    return False, _i18n.t("gate.builds.red", suite=suite, shown=" ".join(str(got["excerpt"]).split())[:200]), got["excerpt"]


def library_part(project, key, runners, changed, stage0=False, report=None):
    """The suite part of a library's gate run - (green|None, line, excerpt), or None when the branch earns none. A part that is not green takes
    `report["said"]` away, as `gate.e2e.component_e2e_part` does: the unit run's output must never forgive a red this part found."""
    suite = earns(project, runners, changed, stage0)
    if not suite:
        return None
    got = run_part(project, key, suite)
    if got[0] is not True and report is not None:
        report.pop("said", None)
    return got


__all__ = ["earns", "error_keys", "forgiven_by_base", "library_part", "library_suite", "run_part"]
