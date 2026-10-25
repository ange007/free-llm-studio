"""`rigcore.gate.packs` - the gate of a STANDALONE project: the gate suites of its toolchain packs (toolchain packs design 2026-10-25,
sections 1 and 3; B2 is untouched - an application keeps `run_tests`).

The app host says which suites a project's packs have (`list_suites`, read from the canonical checkout there - a branch never chooses its
own gate); the gate runs every `gate=true` one through `run_suite` in the room's tree, and a `gate=fallback` one (flutter344: `build web`)
only when the project has no unit suite (its `unit` run says so). Each run is read by the parser its header names; the exit code is its
verdict. A run whose pack manifest is not this release's copy (`pack@<md5-8>` against `rigcore/packs/<pack>/pack.toml`) is unmeasured:
the two installs of the pack differ, and only a ship makes them one.
"""
from rigcore import common as _common
from rigcore import records as _records
import rigcore.actions.parsers as _parsers
import rigcore.actions.result as _result
import rigcore.common.i18n as _i18n
import rigcore.common.packspec as _packspec
import rigcore.gate.landing as _landing



def parse_suite_lines(text):
    """`list_suites` lines -> [{pack, dir, suite, arg, gate, advisory, parser}]; a line that is not one is skipped."""
    out = []
    for raw in str(text or "").splitlines():
        words = raw.split()
        if len(words) < 2 or "=" in words[0] or "=" in words[1]:
            continue
        fields = dict(w.split("=", 1) for w in words[2:] if "=" in w)
        pack, _at, folder = words[0].partition("@")
        out.append({"pack": pack, "dir": folder, "suite": words[1], "arg": fields.get("arg", "-"), "gate": fields.get("gate", "false"),
                    "advisory": fields.get("advisory") == "yes", "parser": fields.get("parser", "-")})
    return out


def manifest_differs(said):
    """A sentence when the run's pack is not this release's copy of it, else ""."""
    head = _parsers.header(said)
    if not head or not head["pack"]:
        return ""
    here = _packspec.pack_named(head["pack"])
    if here is None or here["md5"] != head["md5"]:
        return _i18n.t("gate.packs.differ", pack=head["pack"], there=head["md5"] or "?", here=(here or {}).get("md5") or "-")
    return ""


def _run_pack_suite(leaf, key, pack, suite):
    got = _landing.run_in_tree("run_suite", {"app": leaf, "suite": "%s:%s" % (pack, suite), "worktree": key, "timeout": 1500},
                               timeout=1600)                 # a suite run's own bound, as the gate's other suites
    return _result.interpret(got, "%s %s" % (pack, suite), "run_suite", _i18n.t("gate.tests.serverkit_no_result"))


def pack_suite_verdict(name, got):
    """(green|None|False, line, excerpt) of one suite run: unmeasured when it did not run, ran on another copy of the pack, or reported
    nothing; else the exit code's verdict with its parser's line."""
    if got["state"] in (_result.UNREACHABLE, _result.UNMEASURED):
        return None, "%s: %s" % (name, got["line"]), ""
    differs = manifest_differs(got["said"])
    if differs:
        return None, "%s: %s" % (name, differs), ""
    shaped = _result.shape(got["said"], got["exit"])
    if not shaped["counts"].get("reported"):
        return None, "%s: %s" % (name, _result.not_collected(got["said"]) or _i18n.t("gate.packs.no_report", code=got["exit"])), shaped["excerpt"]
    green = int(got["exit"]) == 0
    return green, "%s: %s" % (name, shaped["line"]), "" if green else shaped["excerpt"]


def pack_gate_run(project, key, report=None, full_scope="full"):
    """(green|None, line, excerpt, scope) of a standalone project's gate in the room's tree `key` (`scope` is `full_scope`: the gate's own word
    for a whole-suite run, `gate.tests.run_scope`). `report`, a dict, gets `said` of the
    one suite when there is only one (what the base comparison reads)."""
    if not key:
        return None, _i18n.t("gate.tests.no_own_tree"), "", full_scope
    leaf = _records.project_leaf(project)
    listed = _result.interpret(_landing.run_in_tree("list_suites", {"app": leaf, "worktree": key}, timeout=120), "list_suites", "list_suites",
                               _i18n.t("gate.tests.serverkit_no_result"))
    if listed["state"] != _result.GREEN:
        return None, listed["line"] or _i18n.t("gate.packs.no_suites", project=project), "", full_scope
    suites = parse_suite_lines(listed["said"])
    gate = [s for s in suites if s["gate"] == "true"]
    fallback = [s for s in suites if s["gate"] == "fallback"]
    if not gate and not fallback:
        return None, _i18n.t("gate.packs.no_suites", project=project), "", full_scope
    verdicts, lines, excerpts, saids = [], [], [], []
    for spec in gate:
        name = "%s %s" % (spec["pack"], spec["suite"])
        got = _run_pack_suite(leaf, key, spec["pack"], spec["suite"])
        if spec["suite"] == "unit" and got["state"] != _result.UNREACHABLE and _parsers.of(got["said"]) is not None \
                and _parsers.of(got["said"]).missing(got["said"]):
            _common.log("run:", "%s: %s has no unit suite - its fallback suites run instead" % (project, spec["pack"]))
            for extra in [f for f in fallback if f["pack"] == spec["pack"]]:
                gate.append(dict(extra, gate="true"))
            continue
        ok, line, excerpt = pack_suite_verdict(name, got)
        verdicts.append(ok)
        lines.append(line)
        saids.append(got["said"])
        if excerpt:
            excerpts.append("%s%s%s" % (name, _common.NL, excerpt))
    if not verdicts:
        return None, _i18n.t("gate.packs.no_suites", project=project), "", full_scope
    if report is not None and len(saids) == 1 and verdicts[0] is not None:
        report["said"] = saids[0]
    ok = False if False in verdicts else (None if None in verdicts else True)
    return ok, " | ".join(lines)[:300], (_common.NL + _common.NL).join(excerpts), full_scope


__all__ = ["manifest_differs", "pack_gate_run", "parse_suite_lines", "pack_suite_verdict"]
