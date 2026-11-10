"""`rigcore.gate.consumers` - a library change is proven on its consumers before it merges (docs/TASKS/done/rig-gate-2026-10-25-a-library-merge-is-held-on-a-red-consumer.md).

A branch in a library (`libs/*`, `components/*`) is measured by the gate in its own project only. This module adds the other half: the consumers' unit and
type suites, run with the library taken from the candidate. Which projects consume the library is read from the generated shared-code map
(`shared-map.json`, `common.sharedmap`), never from a list here. The library comes from the tree the gate already judges (`gate.landing`: the branch as it
would land), mounted by `sk-run suite <app> <suite> --lib=<tree key>:<library>` over the canonical library in the app's container - the host proves the
mount by reading the tree's own `.git` file inside the container (`CONSUMER_PROBE:ok`); a run without that line is not a measurement.

`ensure_consumers(cid)` measures (from `tests.gate_run`, once the library's own run on this head is green) and keeps the verdict on the goal record per head
(`consumer_checks`); `consumer_hold(row, head)` is what `merge.policy.merge_gate` reads. Setting `consumer_checks`: `off` measures nothing, `shadow` measures and
records and holds nothing, `on` holds. States: `green`, `red` (a consumer suite fails with the candidate and not on the canonical library),
`unverified` (no verdict: no map, no suite, the probe failed, the base could not be read - unknown is never green), `exempt` (nothing to prove).
Exempt: a stage-0 room (red on purpose), a docs-only or test-only diff, a library with no runnable consumer in the map."""
import time

import rigcore.actions.result as _result
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.runverdict as _runverdict
import rigcore.common.settings as _settings
import rigcore.common.sharedmap as _sharedmap
import rigcore.common.waits as _waits
import rigcore.gate.check as _check
import rigcore.gate.landing as _landing
import rigcore.gate.rounds as _rounds
import rigcore.gate.validate as _validate
from rigcore import canvas as _canvas
from rigcore import common as _common
from rigcore import git as _git
from rigcore import onbase as _onbase
from rigcore import records as _records
from rigcore import serverkit as _serverkit

RULES = 3                                   # a verdict measured under older rules is measured again (2: an unreadable map is its own state; 3: an unreadable red is read on the base)
OFF, SHADOW, ON = "off", "shadow", "on"
GREEN, RED, UNVERIFIED, EXEMPT = "green", "red", "unverified", "exempt"
NODE_SUITES = ("unit", "typecheck")         # what a node edge is proven by (the pack's own suite names, `sk-run suites <app>`)
PHP_SUITES = ("tests",)                     # what a composer edge is proven by: the app's `php artisan test`
PROBE = "CONSUMER_PROBE:ok"
RUN_TIMEOUT = 1700


def check_mode():
    """The setting `consumer_checks` in force; an unreadable store is `off`."""
    try:
        value = _settings.get("consumer_checks")
    except Exception:                                         # noqa: BLE001
        return OFF
    return value if value in (OFF, SHADOW, ON) else OFF


def read_consumer_map():
    """The shared-code map (`common.sharedmap.parse`) read through the canvas shell, or None: it could not be read - which is not "no consumers" and not
    "the map does not know the library" (`verdict_for` says `map_unread`). An unreadable answer (the shell failed, or the text is not a map) is asked for once more."""
    path = "%s/%s/shared-map.json" % (_config.CANVAS_PROJECT_ROOT, _config.kit_dir())
    for _attempt in range(2):
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": 'cat "%s" 2>/dev/null' % path, "timeout": 60}) or {}
        except Exception as e:                                # noqa: BLE001
            _common.log("consumers:", "the map was not read: %s" % str(e)[:80])
            continue
        data = _sharedmap.parse_map(str(out.get("stdout") or out.get("output") or ""))
        if data is not None:
            return data
    return None


def library_leaf(project):
    """The tree key of the library as sk-run names it: its directory name."""
    return str(project).rsplit("/", 1)[-1]


def diff_exempt(paths):
    """True when every changed path is a doc or a test (no runtime file can break a consumer). An empty list is unknown, not exempt."""
    return bool(paths) and all(_runverdict.is_docs_path(p) or _rounds.is_test_path(p) for p in paths)


def suites_for(edge, available):
    """The suites to run for one consumer: those its edge calls for that the app has, in order."""
    wanted = PHP_SUITES if _sharedmap.edge_is_php(edge) else NODE_SUITES
    return [s for s in wanted if s in available]


def available_suites(app):
    """Names of the suites `app` has (`list_suites`: `<pack> <suite> ...` per line), or None when serverkit did not answer."""
    got = _serverkit.sk_call("list_suites", {"app": app}, timeout=120)
    if not isinstance(got, dict) or got.get("exit_code") != 0:
        return None
    names = set()
    for line in str(got.get("output") or "").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            names.add(parts[1])
    return names


def run_consumer_suite(app, suite, library="", tree=""):
    """`result.interpret` of one consumer suite through serverkit's `/consumer-suite` route, with the library tree mounted when `tree` is named."""
    form = {"app": app, "suite": suite}
    if tree:
        form.update(library=library, library_tree=tree)
    got = _serverkit.sk_post("/consumer-suite", form, timeout=RUN_TIMEOUT + 100)
    return _result.interpret(got, "%s %s" % (app, suite), "consumer-suite", _i18n.t("gate.consumers.no_answer"))


def same_unreadable_red(got, base):
    """True when the canonical library's run is the candidate's unreadable red: red, no readable failing ids either, the same exit code, and the
    candidate reported no fewer passing and no more failing tests (a candidate that stops earlier than the base is not the base's red)."""
    if base.get("state") != _result.RED or _result.failing_ids(base["said"]) is not None or got.get("exit") != base.get("exit"):
        return False
    mine, theirs = got.get("counts") or {}, base.get("counts") or {}
    return int(mine.get("passed") or 0) >= int(theirs.get("passed") or 0) and int(mine.get("failed") or 0) <= int(theirs.get("failed") or 0)


def judge_suite(app, suite, library, tree):
    """`{state, line, head, base}` of one suite of one consumer with the library at the candidate; `head` and `base` are `{state, exit}` of the run with the
    candidate and of the same suite on the canonical library (`base` is None when it was not needed). A red run with no readable failing ids is not a
    verdict on its own (a crash before any test, a script that stopped), so it is read against the canonical library too, like a readable one: the
    same unreadable red there (`same_unreadable_red`) is not the candidate's; a green or unreadable base leaves it unverified. A readable red: only
    failures the canonical library does not have are the candidate's (`onbase.red_only_where_base_is_red`)."""
    got = run_consumer_suite(app, suite, library, tree)
    head = {"state": got["state"], "exit": got.get("exit")}
    if got["state"] in (_result.UNREACHABLE, _result.UNMEASURED):
        return {"state": UNVERIFIED, "line": "%s: %s" % (suite, got["line"][:160]), "head": head, "base": None}
    if PROBE not in got["said"]:
        return {"state": UNVERIFIED, "line": "%s: %s" % (suite, _i18n.t("gate.consumers.no_probe")), "head": head, "base": None}
    if got["state"] == _result.GREEN:
        return {"state": GREEN, "line": "%s: green" % suite, "head": head, "base": None}
    base = run_consumer_suite(app, suite)
    seen = {"state": base["state"], "exit": base.get("exit")}
    if base["state"] in (_result.UNREACHABLE, _result.UNMEASURED):
        return {"state": UNVERIFIED, "line": "%s: %s" % (suite, _i18n.t("gate.consumers.base_unread", line=got["line"][:100])), "head": head, "base": seen}
    if _result.failing_ids(got["said"]) is None:
        if same_unreadable_red(got, base):
            return {"state": GREEN, "line": "%s: %s" % (suite, _i18n.t("gate.consumers.unreadable_on_base", line=got["line"][:100])), "head": head, "base": seen}
        return {"state": UNVERIFIED, "line": "%s: %s" % (suite, _i18n.t("gate.consumers.red_unreadable", line=got["line"][:100])), "head": head, "base": seen}
    if base["state"] == _result.RED:
        same = _onbase.red_only_where_base_is_red(got["said"], {"state": _result.RED, "ids": _result.failing_ids(base["said"])})
        if same is not None:
            return {"state": GREEN, "line": "%s: %s" % (suite, _i18n.t("gate.consumers.red_on_base", count=len(same))), "head": head, "base": seen}
    line = "%s: %s" % (suite, " ".join((got["line"] + " " + str(got["excerpt"])[:200]).split())[:300])
    return {"state": RED, "line": line, "head": head, "base": seen}


def judge_consumer(app, edge, library, tree):
    """`{state, line}` of one consumer: every suite its edge calls for, run with the library tree. The worst state wins (red over unverified over green)."""
    available = available_suites(app)
    if available is None:
        return {"state": UNVERIFIED, "line": _i18n.t("gate.consumers.no_answer")}
    suites = suites_for(edge, available)
    if not suites:
        return {"state": UNVERIFIED, "line": _i18n.t("gate.consumers.no_suite", app=app)}
    results = {s: judge_suite(app, s, library, tree) for s in suites}
    states = [r["state"] for r in results.values()]
    state = RED if RED in states else UNVERIFIED if UNVERIFIED in states else GREEN
    return {"state": state, "line": "; ".join(r["line"] for r in results.values())[:400],
            "suites": {s: {"state": r["state"], "head": r["head"], "base": r["base"]} for s, r in results.items()}}


def measure_consumers(cid, row, project, head, found):
    """The record of library `project` on `head` against its runnable consumers `found` (`{name: edge}`), measured with the branch as it would land."""
    land = _landing.build_landing(cid, row, project)
    made = land.get("state") == "made"
    try:
        if land.get("state") == "conflict":
            return {"state": UNVERIFIED, "line": _i18n.t("gate.consumers.conflict"), "consumers": {}}
        out = {name: judge_consumer(name, edge, library_leaf(project), land["key"]) for name, edge in sorted(found.items())}
    finally:
        if made:
            _landing.release_landing(cid, project)
    state = RED if any(c["state"] == RED for c in out.values()) else UNVERIFIED if any(c["state"] == UNVERIFIED for c in out.values()) else GREEN
    return {"state": state, "consumers": out, "line": ""}


def verdict_for(row, project, head, paths, data, measurer):
    """The `consumer_checks` record of one library project on `head`. `measurer(found)` is called only when there is something to prove."""
    if row.get("check_expect") == _check.EXPECT_RUNS:
        return {"state": EXEMPT, "line": _i18n.t("gate.consumers.stage0")}
    if diff_exempt(paths):
        return {"state": EXEMPT, "line": _i18n.t("gate.consumers.docs_only")}
    if data is None:
        return {"state": UNVERIFIED, "line": _i18n.t("gate.consumers.map_unread"), "consumers": {}}
    if not _sharedmap.known(data, project):
        return {"state": UNVERIFIED, "line": _i18n.t("gate.consumers.no_map", library=project), "consumers": {}}
    found = _sharedmap.checkable(data, project)
    if not found:
        listed = _sharedmap.listed_only(data, project)
        return {"state": EXEMPT, "line": _i18n.t("gate.consumers.none", library=project) + (" (%s)" % ", ".join(listed) if listed else "")}
    return measurer(found)


def ensure_consumers(cid, row=None):
    """Measure the consumers of the room's library projects on its current head when the setting asks and no verdict for this head and these rules is kept.
    Never raises (the gate run that called it is not the consumers' to break). Returns the record or None."""
    try:
        return _ensure_consumers(cid, row)
    except Exception as e:                                    # noqa: BLE001
        _common.log("consumers:", "%s: %s" % (str(cid)[:8], str(e)[:120]))
        return None


def _ensure_consumers(cid, row):
    how = check_mode()
    row = row if row is not None else (_records.recall_goal(cid) or {})
    if how == OFF or not row.get("branch") or _mergetruth.is_merged(row) or row.get("parked") or row.get("review_of"):
        return None
    libs = [p for p in _records.row_projects(row) if _records.is_library_project(p)]
    head = str(_git.branch_head(cid, libs[0]) if libs else "")
    if not libs:
        return None
    seen = row.get("consumer_checks") or {}
    if seen.get("head") == head and seen.get("rules") == RULES and seen.get("mode") == how and (
            seen.get("state") != UNVERIFIED or time.time() - float(seen.get("at") or 0) < _waits.NOT_MEASURED_KEEP_S):
        return seen
    data = read_consumer_map()
    parts = {}
    with _records.stepping(cid, "consumers", len(libs) * 4 * RUN_TIMEOUT):
        for project in libs:
            paths = _validate.changed_file_paths(project, row.get("branch"))
            parts[project] = verdict_for(row, project, head, paths, data, lambda found, p=project: measure_consumers(cid, row, p, head, found))
    state = RED if any(v["state"] == RED for v in parts.values()) else UNVERIFIED if any(v["state"] == UNVERIFIED for v in parts.values()) else (
        GREEN if any(v["state"] == GREEN for v in parts.values()) else EXEMPT)
    record = {"head": head, "rules": RULES, "mode": how, "state": state, "at": time.time(), "libraries": parts}

    def put(fresh):
        fresh["consumer_checks"] = record
        return fresh
    _records.update_goal(cid, put)
    _common.log("consumers:", "%s: %s on %s (%s)" % (str(cid)[:8], state, head[:8], how))
    return record


def describe_consumers(record):
    """The refusal sentence for a record that is not green or exempt: the consumers by name, with what each said."""
    bits = []
    for project, part in sorted((record.get("libraries") or {}).items()):
        if part.get("state") in (GREEN, EXEMPT):
            continue
        for name, one in sorted((part.get("consumers") or {}).items()):
            if one.get("state") == RED:
                bits.append(_i18n.t("gate.consumers.red", consumer=name, library=project, line=one.get("line", "")))
            elif one.get("state") == UNVERIFIED:
                bits.append(_i18n.t("gate.consumers.unverified", consumer=name, library=project, line=one.get("line", "")))
        if not part.get("consumers"):
            bits.append(_i18n.t("gate.consumers.unverified", consumer="-", library=project, line=part.get("line", "")))
    return "; ".join(bits)[:600]


def consumer_hold(row, head):
    """`(ok, why)` for `merge_gate`: with the setting `on` a library change merges only on a green or exempt verdict kept for this head; red, unverified
    and not measured yet all hold. `off` and `shadow` hold nothing. A room with no library project is not asked."""
    if check_mode() != ON or not any(_records.is_library_project(p) for p in _records.row_projects(row)):
        return True, ""
    rec = row.get("consumer_checks") or {}
    if rec.get("head") != head or rec.get("rules") != RULES or rec.get("mode") != ON:
        return False, _i18n.t("gate.consumers.pending", head=str(head)[:8])
    if rec.get("state") in (GREEN, EXEMPT):
        return True, ""
    return False, describe_consumers(rec) or _i18n.t("gate.consumers.pending", head=str(head)[:8])


__all__ = ["EXEMPT", "GREEN", "OFF", "ON", "RED", "RULES", "SHADOW", "UNVERIFIED", "describe_consumers", "diff_exempt", "ensure_consumers", "consumer_hold", "check_mode", "read_consumer_map",
           "same_unreadable_red", "suites_for", "verdict_for"]
