"""`rigcore.gate.tests` - `gate_run` and everything around it (a run's answer is read by
`rigcore.actions.result`): whether a stale run is still valid to reuse (`run_still_valid`, `maybe_regate_stale_run`),
and the component gate for a multi-package repo (`package_roots`, `component_gate_run`, ...)
(design section 4.2 - the first contended module, moved right after `common`)."""
import json
import re
import time
from datetime import datetime

from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.runverdict as _runverdict
import rigcore.common.waits as _waits
import rigcore.actions.result as _result
import rigcore.gate.validate as _validate
import rigcore.gate.check as _check
import rigcore.gate.builds as _builds
import rigcore.gate.followups as _followups
import rigcore.gate.consumers as _consumers
import rigcore.gate.landing as _landing
import rigcore.gate.e2e as _e2e
import rigcore.gate.packs as _packs
import rigcore.common.projectkind as _projectkind
from rigcore import canvas as _canvas
from rigcore import serverkit as _serverkit
from rigcore import records as _records
from rigcore import git as _git
from rigcore import outcome as _outcome
from rigcore import onbase as _onbase
from rigcore import basebroken as _basebroken

MEASURED_BY = "місток"      # the `test_by` value of a run the bridge measured itself (records written before this constant carry the same word)


def run_scope(blob):
    """"full" or "partial" — by the command that produced this result.

    Four tests say nothing about the remaining two hundred, and the gate saw only "green" and opened. When the
    command is not visible we treat the run as full: otherwise the path through serverkit, where a tool rather than
    a shell line starts the run, would be blocked forever.
    """
    low = str(blob or "").lower()
    spot = low.find(chr(34) + "command" + chr(34))
    if spot < 0:
        return "повний"
    line = low[spot:spot + 400]
    for mark in NARROW_MARKS:
        if mark in line:
            return "частковий"
    return "повний"


def prep_brief(cid, projects, home=None):
    """Make sure the project has a memory of itself — and commission one when it has not.

    The skeleton is prepared by a script (the layers with their counts, the local dependencies, what the repository
    already says), and the substance is written only by somebody who has read the code. An invented memory is worse
    than a missing one: a missing one is not believed, an invented one is.
    """
    said = []
    for project in (projects or [])[:3]:
        where = "%s/%s" % (home, project) if home else "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        try:
            got = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": "python3 %s --path %s --check; python3 %s --path %s"
                                      % (_config.BRIEF_TOOL, where, _config.BRIEF_TOOL, where),
                           "timeout": 120}) or {}
        except Exception as e:                                    # noqa: BLE001
            _common.log("brief:", "%s: could not check (%s)" % (project, str(e)[:80]))
            continue
        out = str(got.get("stdout") or "")
        if " fresh" in out:
            continue
        state = "todo" if TODO_MARK in out or "todo" in out else "missing"
        said.append("%s (%s)" % (project, state))
    if not said:
        return False
    # One commission for all of a task's projects: ten separate messages are ten steps.
    _canvas.send_message(cid, _i18n.tr("project_brief_commission", ", ".join(said)))
    _common.log("brief:", "commissioned to fill in: %s" % ", ".join(said))
    return True


def _suite_run(tool, args, label="", timeout=None):
    """`result.interpret` of one suite run of the gate through serverkit - and, when that run is a load storm (`result.load_storm`: no test
    failed, most test files died before their first test), of ONE more run of the same suite, whose answer is the one that counts.

    Bounded: one extra run, never a loop. A storm is not the room's code: the same tree loaded every file and passed under proj-test an hour
    after the gate called it red (46942525, 2026-10-24), and vue-block-builder's `pretest` rebuilds the sibling package's `dist/` in the SHARED
    tree that every concurrent run of the package reads. A storm that repeats is what the room is told, with the reason the excerpt now keeps.
    Base runs (`onbase`) are not measured twice: they run inside the dispatcher's 420 s tick."""
    def once():
        got = _landing.run_in_tree(tool, args, timeout=timeout or 1000)
        return _result.interpret(got, label, tool, _i18n.t("gate.tests.serverkit_no_result"))
    got = once()
    if got["state"] != _result.RED or not _result.load_storm(got["said"]):
        return got
    _common.log("run:", "%s %s: most test files did not load and no test failed - measured once more before it counts (%s)"
                % (tool, args.get("app") or "", _result.shape(got["said"], got["exit"], style="package")["line"][:120]))
    again = once()
    return got if again["state"] == _result.UNREACHABLE else again


def gate_run(cid, project=None):
    """`measure_run` (the run of the room's own project(s)), and - for the room's whole measurement, once that run is green - the consumers of a library
    it changes (`gate.consumers.ensure_consumers`: setting `consumer_checks`, a verdict kept per head, never an error here). Returns `measure_run`'s answer unchanged."""
    green, line = measure_run(cid, project)
    if green is True and project is None:
        _consumers.ensure_consumers(cid)
    return green, line


def measure_run(cid, project=None):
    """Measure a full run in the task's tree ourselves. Returns (green|None, the line).

    None is not "red" but "not measured": without an exit code we know nothing, and the gate stays shut. We
    deliberately pass no filter: the gate cares about the whole suite, not about the subset the author of the edit
    chose.

    We measure **every** application of the task, not the first. A change in a shared package is proven by its
    consumers: the dependency goes down, the proof goes up. It used to take `projects[0]`, so a shared edit showed
    green for kontrl while vicus was not run at all.

    Each project is measured as its branch would land (`gate.landing`): when the merge target has moved on since the branch was cut, the runs
    go to a scratch tree of the branch merged with the target, so a failure the target no longer has is not charged to the branch (413ca6a2,
    2026-10-24); a branch that already holds the target is measured in the room's own tree, and one that does not merge into it is not measured
    (its conflict goes to the room's reconcile round). A red verdict is measured again once the target moves (`landing.target_moved`).
    """
    row = _records.recall_goal(cid) or {}
    apps = [project] if project else _records.row_projects(row)
    if not apps:
        return None, _i18n.t("gate.tests.no_project")
    key = str(cid)[:8]
    head_now = _git.branch_head(cid, apps[0])
    # a red verdict judged under older gate rules is not trusted from the cache: it is measured again, once
    old_red = not row.get("test_green") and row.get("test_rules") != _config.GATE_RULES
    if head_now and row.get("test_head") == head_now and row.get("test_by") == MEASURED_BY and not old_red:
        if row.get("test_green") is not False or not _landing.target_moved(row, apps[0]):
            return bool(row.get("test_green")), str(row.get("test_line") or "")
    # rig-bridge-2026-10-03: a room whose own tree is gone (or is a git-init skeleton) is not measured at all -
    # sk-run would only refuse ("worktree does not exist" / "declares no toolchain") and the refusal used to be
    # recorded as an unmeasured run of the project. One record, no sk-run; it stays unmeasured, which keeps the
    # merge closed, and the next pass measures normally once a reviewer start has re-added the tree.
    retired = _check.restore_retired_tree(cid, row, head_now)
    if retired:
        if row.get("test_unmeasured") != retired or row.get("test_unmeasured_head") != (head_now or ""):
            def mark(fresh):
                fresh["test_unmeasured"] = retired
                fresh["test_unmeasured_head"] = head_now or ""
                fresh["test_unmeasured_ts"] = time.time()
                return fresh
            _records.update_goal(cid, mark)
            _common.log("run:", "%s: %s" % (key, retired[:120]))
        return None, retired
    lines, verdicts, excerpts, scopes, reds, notes, broke, made, target = [], [], [], [], {}, [], {}, [], ""
    # a-room-ends-with-a-card-the-owner-can-open: a package's "not measured" is kept per head for an
    # hour, so a tree whose runner cannot start is not re-run on every goal-watch pass.
    if (head_now and all(_records.is_library_project(a) for a in apps)
            and row.get("test_unmeasured_head") == head_now
            and time.time() - float(row.get("test_unmeasured_ts") or 0) < _waits.NOT_MEASURED_KEEP_S):
        return None, str(row.get("test_unmeasured") or "")
    # the full suite is the heaviest step the rig runs (up to 1500 s a step, several steps an app): the room carries the stamp
    # `places.step_in_flight` reads, bounded by the steps' own timeouts, not a fixed hour
    with _records.stepping(cid, "gate", len(apps) * 4 * 1600 + 300):
        try:
            for app in apps:
                land = _landing.build_landing(cid, row, app)
                target = target or (land.get("target") if land.get("state") in ("current", "made") else "")
                if land["state"] == "conflict":
                    verdicts.append(None)
                    lines.append("%s: %s" % (app, _landing.note_landing_conflict(cid, app, land)))
                    _common.log("run:", "%s/%s: does not merge into %s (%s) - not measured" % (key, app, land.get("target_name") or "?",
                                                                                               ", ".join(land["files"][:5])))
                    continue
                if land["state"] == "made":
                    made.append(app)
                tree = land["key"] if row.get("worktree") else ""
                _common.log("run:", "measuring myself: %s in tree %s%s" % (app, tree or "-", " (the branch merged with %s)" % land.get("target_name")
                                                                          if land["state"] == "made" else ""))
                standalone = _projectkind.is_standalone(app)
                if standalone or _records.is_library_project(app):
                    # a-project-without-a-test-suite-can-never-merge; a standalone project (no stack: kontrl-mobile) is gated by its
                    # toolchain packs' gate suites (gate.packs), never by run_tests
                    report = {}
                    if standalone:
                        with _records.stepping(cid, "component", 4 * 1600 + 300):
                            ok, said_line, excerpt, scope = _packs.pack_gate_run(app, tree, report=report, full_scope=run_scope(""))
                    else:
                        ok, said_line, excerpt, scope = component_gate_run(app, tree, cid=cid, branch=row.get("branch"), report=report,
                                                                           ref=land["ref"], target=land.get("target") or None)
                    scopes.append(scope)
                    verdicts.append(ok)
                    if report.get("vs_base"):
                        notes.append(report["vs_base"])
                    if report.get("base_broken"):
                        broke[app] = report["base_broken"]
                    lines.append("%s: %s" % (app, said_line))
                    if ok is False:
                        excerpts.append("%s%s%s" % (app, _common.NL, excerpt))
                        reds[app] = report.get("said") or ""
                    _common.log("run:", "%s/%s: %s" % (key, app, said_line[:120]))
                    continue
                args = {"app": app}
                if tree:
                    args["worktree"] = tree
                got = _suite_run("run_tests", args, "run_tests")
                scopes.append("повний")                     # a-project-without-a-test-suite-can-never-merge
                if got["state"] == _result.UNREACHABLE:
                    verdicts.append(None)
                    lines.append("%s: %s" % (app, got["line"]))
                    continue
                code = got["exit"]
                said = got["said"]
                line = _result.shape(said, code)["line"]
                has_summary = ("Tests:" in said) or ("OK (" in said) or ("assertions" in said)
                if got["state"] == _result.UNMEASURED or not has_summary:
                    verdicts.append(None)
                    # a run that died before its first test (exit 255, a parse error) is never green; when the BASE dies of the very same
                    # failure it is not the room's either - said so, and the base is announced once (`basebroken`)
                    broken = _basebroken.for_crashed_run(app, said) if _result.crashed(said, code) else ""
                    if broken:
                        broke[app] = broken
                    lines.append("%s: %s" % (app, _i18n.t("gate.tests.base_broken", why=broken[:200]) if broken
                                              else got["line"] if got["state"] == _result.UNMEASURED
                                              else _i18n.t("gate.tests.run_not_started", line=line[:80])))
                    _common.log("run:", "%s: the suite did not start - treating as unknown" % app)
                    continue
                ok = (got["state"] == _result.GREEN)
                verdicts.append(ok)
                lines.append("%s: %s" % (app, line))
                if not ok:
                    excerpts.append("%s%s%s" % (app, _common.NL, got["excerpt"]))
                    reds[app] = said
                _common.log("run:", "%s/%s: exit %s, %s" % (key, app, code, line[:100]))
        finally:
            for app in made:
                _landing.release_landing(cid, app)
    summary = " | ".join(lines)[:300]
    if any(v is None for v in verdicts):
        # a-room-ends-with-a-card-the-owner-can-open: why it was not measured, for the card to say.
        row = _records.recall_goal(cid) or {}
        # the base's own failure, kept per head: the room is not blamed for it (no failed round, no rejection)
        mark = "; ".join("%s: %s" % kv for kv in sorted(broke.items()))
        if (row.get("test_unmeasured") != summary or row.get("test_unmeasured_head") != head_now
                or row.get("test_base_broken", "") != mark):
            row["test_unmeasured"] = summary
            row["test_unmeasured_head"] = head_now or ""
            row["test_unmeasured_ts"] = time.time()
            if mark:
                row["test_base_broken"], row["test_base_broken_head"] = mark, head_now or ""
            else:
                row.pop("test_base_broken", None)
                row.pop("test_base_broken_head", None)
            _records.save_goal(cid, row)
        return None, summary
    green = all(verdicts)
    # A red run that fails only where the dispatch base fails too is "no new failure": `test_green` True, and
    # `test_vs_base` says so for the card, the panel and the merge text. Stage 0 ("make the check") keeps its own rule.
    # Measured before the record is re-read: a base run can take minutes.
    vs_base = "; ".join(notes)                 # workspace packages forgiven one by one (`component_gate_run`)
    if not green and row.get("check_expect") != _check.EXPECT_RUNS:
        changed = sorted({p for app in reds for p in _validate.changed_file_paths(app, row.get("branch"))})
        whole = base_red_line(reds, changed)
        vs_base = "; ".join(x for x in (vs_base, whole) if x) if whole else ""
        green = bool(whole)
    green = green or bool(vs_base)
    row = _records.recall_goal(cid) or {}
    row["test_green"] = green
    row["test_rules"] = _config.GATE_RULES
    row["test_line"] = summary
    if target:
        row["test_target"] = target              # the merge target head the run was measured against: a red one is measured again when it moves
    else:
        row.pop("test_target", None)
    if vs_base:
        row["test_vs_base"] = vs_base
        _common.log("run:", "%s: %s" % (key, vs_base[:160]))
    else:
        row.pop("test_vs_base", None)
    if not green:
        row["test_fail_excerpt"] = (_common.NL + _common.NL).join(excerpts)[:1500]
    else:
        row.pop("test_fail_excerpt", None)
    row["test_at"] = datetime.utcnow().isoformat()
    # a-project-without-a-test-suite-can-never-merge: a project with no suite at all measures with
    # what it does have - the scope names which, so merge_allowed() and the card can say so honestly
    # instead of reading a build-only or syntax-only pass as the full run it is not.
    distinct_scopes = list(dict.fromkeys(scopes)) if scopes else []
    row["test_scope"] = distinct_scopes[0] if len(distinct_scopes) == 1 else (
        "повний" if not distinct_scopes else "мішаний: " + ", ".join(distinct_scopes))
    # a stage whose spec names a follow-up no task carries (`gate.followups`): kept for the merge card; unknown is silent
    left = [f for app in apps if green and row.get("branch")
            for f in _followups.unfiled_follow_ups(app, row.get("branch"), _validate.changed_file_paths(app, row.get("branch")), row.get("task"))]
    if left:
        row["test_follow_ups"] = left[:10]
    else:
        row.pop("test_follow_ups", None)
    row["test_by"] = MEASURED_BY
    row["test_apps"] = ",".join(apps)
    for stale in ("test_unmeasured", "test_unmeasured_head", "test_unmeasured_ts", "test_base_broken", "test_base_broken_head"):
        row.pop(stale, None)
    row["test_head"] = head_now or _git.branch_head(cid, apps[0])
    hist = row.get("test_history") or []
    if isinstance(hist, list):
        hist.append({"at": row["test_at"], "green": green, "line": summary, "head": str(row.get("test_head") or ""),
                     "by": MEASURED_BY, "apps": ",".join(apps)})   # the head: `check.red_heads_need_review` counts red heads of the suite too
        if vs_base:
            hist[-1]["vs_base"] = vs_base[:300]
        if made:
            hist[-1]["merged_with"] = target[:12]
        row["test_history"] = hist[-12:]
    _records.save_goal(cid, row)
    return green, ("%s - %s" % (summary, vs_base) if vs_base else summary)


def _vs_base_lead():
    """The card's lead for a red run that is red only where its base is red (read at call time: the language can change)."""
    return _i18n.t("gate.tests.vs_base_lead")


def __getattr__(name):
    # `VS_BASE_LEAD` stays importable under its old name, but is resolved when read, not frozen at import
    if name == "VS_BASE_LEAD":
        return _vs_base_lead()
    raise AttributeError(name)


def failures_in_unchanged_files(said, changed):
    """True when every failing test the run `said` names lives in a file the branch did not change: no changed path
    (or its file stem, 4+ characters) appears in any failing identity. An unreadable report is False."""
    ids = _result.failing_ids(said)
    if not ids:
        return False
    marks = []
    for path in changed or []:
        marks.append(path)
        stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        if len(stem) >= 4:
            marks.append(stem)
    return not any(mark in name for name in ids for mark in marks)


def base_for_run(app, head, said, changed=None, package=""):
    """The base's failures to read a red run `said` against (`onbase.failures_on_base`, per `package` of a workspace).
    A base cached GREEN while the run fails only in files the branch did not change is a disagreement between
    environments, not a new failure: the base is measured fresh once (`fresh`), and that answer stands - the cached
    green can be stale (vicus: cached at a head holding an intentionally red stage-0 test)."""
    cached = _onbase.failures_on_base(app, head, _config.BASE_FAILURES, run=False, package=package)
    cached = cached if isinstance(cached, dict) and cached.get("state") in (_onbase.GREEN, _onbase.RED) else None
    base = cached or _onbase.failures_on_base(app, head, _config.BASE_FAILURES, package=package)
    if (cached and base.get("state") == _onbase.GREEN and not base.get("remeasured")
            and failures_in_unchanged_files(said, changed)):
        _common.log("run:", "%s%s: the base is green in the cache, but the run is red only in files outside the branch - measuring the base afresh"
                    % (app, "/" + package if package else ""))
        base = _onbase.failures_on_base(app, head, _config.BASE_FAILURES, package=package, fresh=True) or base
    return base


def base_red_line(reds, changed=None):
    """The card's line when every red app's run fails only where its dispatch base fails too (`{app: the run's
    output}`), else "". Each app's base is measured once per base head (`onbase.failures_on_base`; `base_for_run`
    measures a cached green one again when the run fails only in files the branch did not change - `changed`, the
    branch's changed files) and the verdict is `onbase.red_only_where_base_is_red`'s; an app with no output to read,
    no base head or an unmeasured base keeps the run red."""
    if not reds:
        return ""
    files = []
    for app, said in reds.items():
        # a report that does not name its failures cannot be compared: no base run is spent on it
        head = _git.branch_head(None, app) if _result.failing_ids(said) else None
        if not head:
            return ""
        try:
            base = base_for_run(app, head, said, changed)
        except Exception as e:                                        # noqa: BLE001
            _common.log("run:", "%s: could not measure the base: %s" % (app, str(e)[:120]))
            return ""
        names = _onbase.red_only_where_base_is_red(said, base)
        if not names:
            return ""
        # for a person: the failing files the runner named (`FAIL <path>`), else the identities themselves
        for path in [f["file"] for f in _result.shape(said)["failures"] if f["file"]] or names:
            if path not in files:
                files.append(path)
    shown = ", ".join(files[:4]) + (" (+%d)" % (len(files) - 4) if len(files) > 4 else "")
    return "%s: %s" % (_vs_base_lead(), shown)


def note_test_result(cid, evs):
    """Find the newest outcome of a test run and remember it beside the goal."""
    verdict = None
    for ev in reversed(evs or []):
        if str(ev.get("kind")) != "ObservationEvent":
            continue
        blob = json.dumps(ev, ensure_ascii=False)
        low = blob.lower()
        if "tests:" not in low and "ok (" not in low:
            continue
        spot = low.find("tests:")
        if spot < 0:
            spot = low.find("ok (")
        line = " ".join(blob[spot:spot + 160].split())
        # The exit code first: ServerKit returns it in the observation, and it depends neither on the language of
        # the test runner nor on the word `error` in JSON's service fields.
        code = None
        spot_code = blob.find('"exit_code"')
        if spot_code >= 0:
            tail = blob[spot_code:spot_code + 40]
            digits = re.findall(r"-?\d+", tail)
            if digits:
                code = int(digits[0])
        red = _result.red_in_line(line) if code is None else (code != 0)
        # A result has numbers in it: "Tests: 61 passed (300 assertions)", "OK (14 tests)", "3 failed".
        # A line without them is not a run, even if it contains the word tests: that is exactly how "tests: command
        # not found" became a recorded green run.
        if not re.search(r"(?i)(tests?:\s*\d|ok\s*\(\s*\d|\d+\s*(passed|failed|assertions))", line):
            continue
        verdict = {"green": not red, "line": line[:160], "at": str(ev.get("timestamp") or ""),
                   "scope": run_scope(blob),
                   # The whole command: it shows both the scope and which tree the measurement was made in.
                   "where": blob[:1200]}
        break
    if verdict is None:
        return None
    row = _records.recall_goal(cid)
    if row is None:
        return verdict
    # A run made by the agent stays a note. Its "green" was taken from the shape of a line in the output and
    # guarded by two watchdogs: "the tree key is in the command" (through the ServerKit tool the key goes as an
    # argument, so no run ever passed and the gate never opened) and a branch check that cannot see which directory
    # the tests actually ran in. The evidence for the gate is measured by `gate_run`: the full suite, the task's
    # tree, the exit code.
    if row.get("agent_test_at") != verdict["at"]:
        row["agent_test_at"] = verdict["at"]
        row["agent_test_line"] = verdict["line"]
        row["agent_test_green"] = verdict["green"]
        _records.save_goal(cid, row)
        _common.log("run:", "%s the agent says: %s (a note, not evidence)"
            % (str(cid)[:8], str(verdict["line"])[:90]))
    return verdict


def run_still_valid(cid, row):
    """Whether the recorded run still concerns this code. Returns (yes, reason).

    A run measures one particular head. Then the branch moves — and without this check a "green" from the previous
    head silently vouches for code that did not exist then. This is the same class as a "done" flag that starts to
    mean "nothing more is needed".

    Edits that are not code — the plan, the description, notes — cannot move the tests, so demanding a new run for
    them would demand a ritual rather than evidence: only a change to a file that is not documentation by the positive list
    (`common.runverdict`: everything else is code) makes a run stale. The rule itself is `runverdict.run_verdict`; this reads
    the head and the diff for it. A record that measured nothing (no result, no head) has nothing to be stale: (True, "");
    a result with no head, or a head that cannot be read, is stale.
    """
    project = ((row.get("projects") or [None]) or [None])[0]
    if not isinstance(row.get("test_green"), bool) and not row.get("test_head"):
        return True, ""
    head_then = row.get("test_head")
    head_now = _git.branch_head(cid, project) if head_then and project else ""
    state, why, _files = _runverdict.suite_verdict(row, head_now)
    if state == _runverdict.STALE and why == _runverdict.MOVED:
        head_now = str(head_now)
        state, why, _files = _runverdict.suite_verdict(row, head_now, _changed_between(project, head_then, head_now))
    if state != _runverdict.STALE:
        return True, ""
    if why == _runverdict.NO_HEAD:
        return False, _i18n.t("gate.tests.no_head")
    if why == _runverdict.HEAD_UNREADABLE:
        # An unreadable head is not "the branch did not move": kontrl-tariff-34 merged on a run measured at another head, with
        # the room's tree gone (2026-09-29) - what cannot be compared is not valid.
        return False, _i18n.t("gate.tests.head_unreadable")
    if why == _runverdict.CODE_CHANGED:
        return False, _i18n.t("gate.tests.run_predates_code", files=", ".join(_files[:3]))
    return False, _i18n.t("gate.tests.diff_failed")


def _changed_between(project, head_then, head_now):
    """The file names that differ between two heads of `project`, or None when git did not say so. From git itself in the canonical
    repository (the branch is shared by every tree of it, so a retired room tree changes nothing): one name a line, and the answer counts
    only with git's own end marker. An empty answer from a failed command ("unknown revision") used to read as "no code changed" -
    always in favour of valid."""
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                              {"command": "git -c core.quotepath=false -C %s/%s diff --name-only %s %s && echo RIG_DIFF_OK"
                                          % (_config.CANON_ROOT, project, head_then, head_now),
                               "timeout": 90}) or {}
        said = str(out.get("stdout") or "")
    except Exception:                                            # noqa: BLE001
        said = ""
    if "RIG_DIFF_OK" not in said:
        return None
    return [n.strip() for n in said.splitlines() if n.strip() and n.strip() != "RIG_DIFF_OK"]


def package_roots(project):
    """Immediate subdirectories of `project` that declare their own package.json or composer.json -
    a workspace's own packages, one level deep (app-kernel, base-state, ... under libs/@foundation).

    Read through the canvas's own bash, the same way `changed_file_paths()` reads the diff: bridge.py's
    own container has no reason to also mount the project tree, and did not.
    """
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    cmd = ('for d in "%s"/*/; do [ -f "$d/package.json" ] || [ -f "$d/composer.json" ] || continue; '
           'basename "$d"; done' % root)
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": cmd, "timeout": 30}) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("packages:", "could not read the package roots of %s: %s" % (project, str(e)[:80]))
        return []
    said = str(out.get("stdout") or out.get("output") or "")
    return [line.strip() for line in said.splitlines() if line.strip()]


def nearest_package_root(path, roots):
    """Which of `roots` (immediate children of the project) `path` (relative to the project) falls
    under - the closest ancestor with its own package.json/composer.json - or None (docs, top-level
    config, the workspace root itself: nothing a package's own suite would ever exercise)."""
    for root in roots:
        if path == root or path.startswith(root + "/"):
            return root
    return None


def split_workspace_sections(said):
    """{package name: its own slice of the output} from a `for p in ...; do echo "== $p"; ...; done`
    workspace script - the marker this rig's own multi-package root scripts already print, once per
    package, in the order the loop actually reached them."""
    marks = list(WORKSPACE_SECTION_RE.finditer(said))
    sections = {}
    for i, m in enumerate(marks):
        start, end = m.end(), (marks[i + 1].start() if i + 1 < len(marks) else len(said))
        sections[m.group(1)] = said[start:end]
    return sections


def verdict_for_touched_packages(code, touched, sections):
    """(ok, line, excerpt, scope) - gate on only the packages the diff touched, from their own section
    of the one combined run sk-run can still address.

    The workspace script this was measured against stops at the first failing package (`|| exit 1`):
    exit code 0 means everything the loop reached passed, so every touched package with a section is
    green; a nonzero code means exactly the *last* package the loop printed a marker for is the one
    that failed - a touched package earlier in that order ran and the loop moved on, which only
    happens on a pass. A touched package with no section at all did not get to run before the loop
    stopped on an *untouched* one ahead of it in the loop's own order - "not measured", not "green":
    the diff might still be broken in a package nothing here says anything about yet.
    """
    order = list(sections.keys())
    last = order[-1] if order else None
    lines, verdicts, excerpts = [], [], []
    for pkg in touched:
        chunk = sections.get(pkg)
        if chunk is None:
            verdicts.append(None)
            # Named, not just counted: the workspace script's own order is fixed and sk-run lets no other
            # script name in, so the package the loop stopped on is the thing to fix or report.
            stopped = _i18n.t("gate.tests.stopped_at", last=last, red=_i18n.t("gate.tests.stopped_red") if code else "") if last else ""
            lines.append(_i18n.t("gate.tests.pkg_not_reached", pkg=pkg, not_reached=_outcome.NOT_REACHED, stopped=stopped))
            continue
        shaped = _result.shape(chunk, style="package")
        # A section that printed its own test summary answers for itself: a script that does not stop at the first
        # red package (every section printed, one exit code for all) cannot be read by position, and the position
        # rule below is only the fallback for a section with no summary of its own.
        counts = shaped.get("counts") or {}
        if counts.get("reported"):
            ok = not (int(counts.get("failed") or 0) or int(counts.get("files_failed") or 0))
        else:
            ok = True if code == 0 else (pkg != last)
        verdicts.append(ok)
        lines.append("%s: %s" % (pkg, shaped["line"] or (_i18n.t("gate.tests.pkg_green") if ok else _i18n.t("gate.tests.pkg_red_no_summary"))))
        if not ok:
            excerpts.append("%s%s%s" % (pkg, _common.NL, shaped["excerpt"]))
    scope = ", ".join(touched)
    summary_line = " | ".join(lines)[:300]
    if any(v is None for v in verdicts):
        return None, summary_line, (_common.NL + _common.NL).join(excerpts), scope
    green = all(verdicts)
    return green, summary_line, ((_common.NL + _common.NL).join(excerpts) if not green else ""), scope


def verdict_for_each_package(project, key, touched, changed, report=None):
    """(ok, line, excerpt, scope) from running each touched package of a workspace library BY ITSELF
    (`run_npm_script` with `package`), or None when the runner does not take a package (the caller then reads the one
    combined run). A red package elsewhere in the workspace cannot hide a touched one, and a touched package that is red
    only where the same package on the base is red (`base_for_run`, keyed `project/package|head`) is no new failure;
    one red on the branch and green or absent on the base fails the room. A package that printed no test report is not
    measured (None), never green. `report["vs_base"]` names the forgiven packages for the card.
    """
    head = _git.branch_head(None, project)
    lines, verdicts, excerpts, forgiven = [], [], [], []
    for pkg in touched:
        got = _suite_run("run_npm_script", {"app": _records.project_leaf(project), "script": "test", "worktree": key, "timeout": 1500,
                                            "package": pkg}, timeout=1600)
        if not verdicts and (got["state"] in (_result.UNREACHABLE,) or got["why"] == "error"
                             or "too many arguments" in got["line"]):
            return None
        said = got["said"]
        if got["state"] in (_result.UNREACHABLE, _result.UNMEASURED):
            verdicts.append(None)
            lines.append("%s: %s" % (pkg, got["line"]))
            continue
        shaped = _result.shape(said, got["exit"], style="package")
        if NPM_MISSING_SCRIPT_RE.search(said) or not (shaped["counts"]["reported"] or shaped["line"]):
            verdicts.append(None)
            lines.append("%s: %s" % (pkg, _i18n.t("gate.tests.pkg_unmeasured")))
            continue
        counts = shaped["counts"]
        ok = got["state"] == _result.GREEN and not (int(counts.get("failed") or 0) or int(counts.get("files_failed") or 0))
        text = shaped["line"] or got["line"]
        if not ok and head and _result.failing_ids(said):
            try:
                base = base_for_run(project, head, said, changed, package=pkg)
            except Exception as e:                                    # noqa: BLE001
                _common.log("run:", "%s/%s: could not measure the base: %s" % (project, pkg, str(e)[:120]))
                base = None
            if _onbase.red_only_where_base_is_red(said, base):
                ok = True
                forgiven.append(pkg)
                text += " (%s)" % _vs_base_lead()
        verdicts.append(ok)
        lines.append("%s: %s" % (pkg, text if ok or shaped["line"] else _i18n.t("gate.tests.pkg_red_no_summary")))
        if not ok:
            excerpts.append("%s%s%s" % (pkg, _common.NL, shaped["excerpt"]))
    if forgiven and report is not None:
        report["vs_base"] = "%s: %s" % (_vs_base_lead(), ", ".join(forgiven))
    summary_line = " | ".join(lines)[:300]
    scope = ", ".join(touched)
    if any(v is False for v in verdicts):
        return False, summary_line, (_common.NL + _common.NL).join(excerpts), scope
    if any(v is None for v in verdicts):
        return None, summary_line, "", scope
    return True, summary_line, "", scope


def component_gate_fallback(project, key, branch):
    """A library with no `test` script: its `build` script if it has one, else the validate tool's
    syntax check over the branch's changed files. "Unknown is not green" stays true for a project that
    HAS a suite and did not run all of it (`test_scope == "частковий"` in `merge_allowed()`, unchanged);
    this is the other case - a project with no suite to be partial about, measured with what it does
    have. Returns (green|None, line, excerpt, scope).
    """
    built = _result.interpret(_landing.run_in_tree("run_npm_script", {"app": _records.project_leaf(project), "script": "build",
                                                                     "worktree": key, "timeout": 900}, timeout=1000), "build", "run_npm_script")
    if built["state"] in (_result.GREEN, _result.RED) and not NPM_MISSING_SCRIPT_RE.search(built["said"]):
        green = built["state"] == _result.GREEN
        excerpt = "" if green else built["said"][-800:]
        return (green, (_i18n.t("gate.tests.build_green") if green else _i18n.t("gate.tests.build_red")),
                excerpt, "лише білд")
    # the checkable, still-existing files only (`--diff-filter=d`, a checker extension): a deleted task file or a
    # dotfile in the diff is what the validate tool answered REFUSED "no such file in the tree" for, and that
    # refusal used to turn the whole syntax pass red (measured 2026-10-10 on a pie-js room)
    files = _validate.changed_code_file_paths(project, branch)
    if not files:
        return (None, _i18n.t("gate.tests.no_scripts_no_files"), "", "лише синтаксис")
    # a-project-without-a-test-suite-can-never-merge: sk-run names a library by its bare directory name
    # (project_leaf()), never by "components/<name>" - measured live, "components/jQuery.myData" got
    # DENIED "bad app name" from sk-run's own charset/library-naming check (sk-run:943).
    checked = _serverkit.sk_call("validate_code", {"project": _records.project_leaf(project), "paths": files[:40], "ref": key},
                      timeout=400)
    if not isinstance(checked, dict):
        return None, _i18n.t("gate.tests.syntax_no_result"), "", "лише синтаксис"
    code = checked.get("exit_code")
    said = str(checked.get("output") or checked.get("error") or "")
    if code is None:
        return (None, _i18n.t("gate.tests.syntax_no_exit", said=said[:120]), "",
                "лише синтаксис")
    green = int(code) == 0
    # a checker that could not even try (REFUSED) is "not measured", never a defect; only a real FAIL is red
    if not green and not _validate._validate_fail_lines(said) and _validate._validate_refused_lines(said):
        return (None, _i18n.t("gate.tests.syntax_refused", why="; ".join(_validate._validate_refused_lines(said))[:200]),
                "", "лише синтаксис")
    excerpt = "" if green else said[-800:]
    return (green, (_i18n.t("gate.tests.syntax_clean", said=said[:200]) if green
                    else _i18n.t("gate.tests.syntax_errors", said=said[:200])),
            excerpt, "лише синтаксис")


def component_gate_run(project, key, cid=None, branch=None, report=None, ref=None, target=None):
    """`_component_gate_run` (read it for the rules), with the room carrying a `component` stamp while the suite runs
    (`places.step_in_flight`; up to 1500 s a step). No `cid`, no stamp."""
    with _records.stepping(cid, "component", 4 * 1600 + 300):
        return _component_gate_run(project, key, cid, branch, report, ref, target)


def _component_gate_run(project, key, cid=None, branch=None, report=None, ref=None, target=None):
    """A component's or library's own suite, in the room's tree: sk-run `npm <leaf> test --in=<key>`.

    ServerKit refuses a component for `tests` - it has no compose stack to run against - and the name
    the gate used to pass (`components/pie-js`) is not a name sk-run accepts at all. The package's own
    `npm test` through `tool_run` (run_npm_script) is what a room runs itself: a container chosen by the
    package's toolchain, the room's tree mounted over the canonical one. The exit code decides once the
    runner has printed its summary; without one nothing was measured.

    a-project-without-a-test-suite-can-never-merge: `cid` is unused today (kept for a future per-room
    log line) but `branch` matters - a project whose `npm test` says "Missing script" has no suite at
    all, and `component_gate_fallback()` needs the branch to know which files to check instead. Returns
    (green|None, line, excerpt, scope) - `scope` is "повний" on the ordinary path. `report`, a dict, gets the
    run's whole output (`said`) on the single-package path - the only one the gate compares with the base. `ref` is the commit the project's
    manifests and `.freellm` lists are read from: the merged tree's commit when `key` is the branch as it would land (`gate.landing`), else the
    branch; the branch's own changes (`changed`) stay its diff against its base either way.

    rig-bridge-2026-09-27: `project` can be a *workspace* of packages instead of one - `package_roots()`
    finding two or more is the signal (an ordinary component has none). The branch's changed files are
    mapped to their nearest package root and the gate reads only those packages back out of the one
    combined run sk-run can still address (`verdict_for_touched_packages()`); a diff touching none of
    them (docs, the workspace root's own files) needs no run at all.
    """
    roots = package_roots(project) if branch else []
    changed = _validate.changed_file_paths(project, branch) if branch else []
    # A branch can introduce an npm package the canonical tree does not have yet (measured live on
    # 3fb8ede1: a `template-project/composer.json` in the diff before `package_roots()`'s canonical
    # scan could ever see it) - such a root is still "the closest ancestor with its own package.json".
    # `package.json` only: this gate reads a workspace's own combined run by its `== <pkg>` markers
    # (`split_workspace_sections()`), which only an npm workspace's root script prints one of per
    # package - a composer-toolchain addition (like 3fb8ede1's own `template-project`) is not one of
    # this workspace's own packages in that sense, whatever else it may become; it gates on its own,
    # the way kontrl/vicus (php, not a components/libs workspace at all) already do.
    new_roots = {path.split("/", 1)[0] for path in changed
                 if path.count("/") == 1 and path.split("/", 1)[1] == "package.json"}
    roots = sorted(set(roots) | new_roots)
    if len(roots) >= 2:
        touched = sorted({nearest_package_root(path, roots) for path in changed} - {None})
        if not touched:
            return (True, _i18n.t("gate.tests.diff_no_package"),
                    "", "тільки документація")
        if not key:
            return (None, _i18n.t("gate.tests.no_own_tree"),
                    "", ", ".join(touched))
        each = verdict_for_each_package(project, key, touched, changed, report)
        if each is not None:
            return each
        # the runner does not take a package (an older sk-run / serverkit): the one combined run, read by its sections
        got = _suite_run("run_npm_script", {"app": _records.project_leaf(project), "script": "test", "worktree": key, "timeout": 1500}, timeout=1600)
        if got["state"] in (_result.UNREACHABLE, _result.UNMEASURED):
            return None, got["line"], "", ", ".join(touched)
        return verdict_for_touched_packages(got["exit"], touched, split_workspace_sections(got["said"]))
    if not key:
        return None, _i18n.t("gate.tests.no_own_tree"), "", "повний"
    # The runner comes from the project's own manifests, not from a guess: a package.json `test` script runs `npm test`, a composer
    # `test` script or a phpunit.xml runs phpunit, a project with both runs both. Only a project with neither (or whose manifests
    # cannot be read) keeps the old path - `npm test`, and the build/syntax fallback when it says "Missing script".
    runners = project_runners(project, ref or branch)
    php = bool(runners and runners["php"])
    parts = []
    if not php or runners["npm"]:
        parts.append(("npm", _npm_suite(project, key, branch, report, fallback=not php)))
    if php:
        parts.append(("phpunit", _php_suite(project, key, report)))
    if runners and runners.get("e2e") and not any(got is not None and got[0] is False for _name, got in parts):
        # the browser half (`gate.e2e`): only for a branch whose unit run is not red already - a red head is run again on the next one
        scope = next((got[3] for _name, got in parts if got is not None), "")        # an addition to the unit suite, not a narrowing of it: its scope
        # the declared smoke set and known-red list: the merge target's head (`target`), never the branch's own edit of them
        e2e = _e2e.component_e2e_part(project, key, ref or branch, changed, runners, report, decl=target)
        parts.append(("e2e", e2e and e2e + (scope,)))
    if not any(got is not None and got[0] is False for _name, got in parts):
        # the library must still compile (`gate.builds`): its typecheck (else build), not for a stage 0, a docs/test-only diff or a red unit run
        stage0 = bool(cid) and (_records.recall_goal(cid) or {}).get("check_expect") == _check.EXPECT_RUNS
        scope = next((got[3] for _name, got in parts if got is not None), "")
        built = _builds.library_part(project, key, runners, changed, stage0, report)
        parts.append(("library", built and built + (scope,)))
    parts = [(name, got) for name, got in parts if got is not None]
    if not parts:
        return None, _i18n.t("gate.tests.php_no_suite_ran"), "", "повний"
    if len(parts) == 1:
        return parts[0][1]
    verdicts = [got[0] for _name, got in parts]
    ok = False if any(v is False for v in verdicts) else (None if any(v is None for v in verdicts) else True)
    if report is not None and any(name == "phpunit" and got[0] is not True for name, got in parts):
        report.pop("said", None)       # a red or unmeasured phpunit leaves nothing for the base comparison to forgive
    return (ok, " | ".join("%s: %s" % (name, got[1]) for name, got in parts)[:300],
            (_common.NL + _common.NL).join(got[2] for _name, got in parts if got[2]), "повний")


def project_runners(project, branch=None):
    """`{"npm": bool, "php": bool, "e2e": bool}` from the project's manifests, or None when they cannot be read: npm when `package.json`
    has a `test` script, php when `composer.json` has a `test` script or the project has a `phpunit.xml(.dist)`, e2e when `package.json`
    has a `test:e2e` script (the browser suite `gate.e2e` runs). Read from the
    branch (`git show <branch>:<file>`) when there is one - the branch may add or remove a suite - else from the checkout."""
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    src = 'git -C "%s" show "%s:$f" 2>/dev/null' % (root, branch) if branch else 'cat "%s/$f" 2>/dev/null' % root
    probe = ('for f in package.json composer.json phpunit.xml phpunit.xml.dist; do if %s >/tmp/.rig_manifest.$$; then '
             'echo "@@@$f"; cat /tmp/.rig_manifest.$$; echo; fi; done; rm -f /tmp/.rig_manifest.$$; echo @@@END' % src)
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": probe, "timeout": 30}) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("packages:", "could not read the manifests of %s: %s" % (project, str(e)[:80]))
        return None
    said = str(out.get("stdout") or out.get("output") or "")
    if "@@@END" not in said:
        return None
    found = {}
    for chunk in said.split("@@@")[1:]:
        name, _sep, body = chunk.partition("\n")
        found[name.strip()] = body
    def scripts(name):
        try:
            data = json.loads(found.get(name) or "{}")
        except ValueError:
            return {}
        return (data.get("scripts") or {}) if isinstance(data, dict) and isinstance(data.get("scripts"), dict) else {}
    return {"npm": bool(str(scripts("package.json").get("test") or "").strip()),
            "php": bool(str(scripts("composer.json").get("test") or "").strip()
                        or "phpunit.xml" in found or "phpunit.xml.dist" in found),
            "e2e": bool(str(scripts("package.json").get("test:e2e") or "").strip()),
            # the library's own compile proof (`gate.builds`): the pack's `typecheck` is the first of `typecheck` / `type-check` the project has
            "typecheck": any(str(scripts("package.json").get(n) or "").strip() for n in ("typecheck", "type-check")),
            "build": bool(str(scripts("package.json").get("build") or "").strip())}


def _npm_suite(project, key, branch, report, fallback=True):
    """The package's own `npm test` in the room's tree: (green|None, line, excerpt, scope), or None when it has no `test` script
    and `fallback` is off (another runner is its suite). With `fallback`, "Missing script" is a project with no suite at all:
    `component_gate_fallback`."""
    got = _suite_run("run_npm_script", {"app": _records.project_leaf(project), "script": "test", "worktree": key, "timeout": 1500}, timeout=1600)
    said, code = got["said"], got["exit"]
    shaped = _result.shape(said, code, style="package")
    summary = shaped["line"]
    if got["state"] in (_result.UNREACHABLE, _result.UNMEASURED):
        return None, got["line"] + ((" (%s)" % summary) if got["why"] == "no_exit" and summary else ""), "", "повний"
    if not summary:
        if NPM_MISSING_SCRIPT_RE.search(said):
            return component_gate_fallback(project, key, branch) if fallback else None
        tail = [line.strip() for line in said.splitlines() if line.strip() and not line.strip().startswith(">")]
        return None, _crashed_line("npm test", project, said, code, tail, report), "", "повний"
    green = int(code) == 0
    if report is not None:
        report["said"] = said          # the whole output, for the gate to read a red run against the base
    return green, summary, "" if green else shaped["excerpt"], "повний"


def _php_suite(project, key, report):
    """The library's own `vendor/bin/phpunit` in the room's tree (serverkit `run_phpunit`): (green|None, line, excerpt, scope).
    The exit code decides once phpunit has reported a test; a run that reported none (a parse error, a fatal, `No tests executed`)
    is not measured - never green, and never red for a failure it did not have."""
    got = _result.interpret(_landing.run_in_tree("run_phpunit", {"app": _records.project_leaf(project), "worktree": key,
                                                                "timeout": 1500}, timeout=1600),
                            "", "run_phpunit", _i18n.t("gate.tests.serverkit_no_result"))
    said, code = got["said"], got["exit"]
    if got["state"] in (_result.UNREACHABLE, _result.UNMEASURED):
        return None, got["line"], "", "повний"
    shaped = _result.shape(said, code)
    if not shaped["counts"]["reported"]:
        tail = [line.strip() for line in said.splitlines() if line.strip()]
        return None, _crashed_line("phpunit", project, said, code, tail, report, onbase_runner=_onbase.PHP), "", "повний"
    green = int(code) == 0
    return green, shaped["line"], "" if green else shaped["excerpt"], "повний"


def _crashed_line(runner, project, said, code, tail, report, onbase_runner=""):
    """The line for a run that exited without reporting a test. When the BASE dies with the very same load failure it is the base's
    (`basebroken`): the line says so, `report["base_broken"]` carries it, one notice goes out; the run stays not measured."""
    broken = _basebroken.for_crashed_run(project, said, runner=onbase_runner) if _result.crashed(said, code) else ""
    if broken:
        if report is not None:
            report["base_broken"] = broken
        return _i18n.t("gate.tests.base_broken", why=broken[:200])
    return _i18n.t("gate.tests.runner_exited", runner=runner, code=code,
                   tail=" / ".join(tail[-3:])[:160] or _i18n.t("gate.tests.no_output"))


def maybe_regate_stale_run(cid, row=None):
    """Re-measure a branch's gate (tests, then autofix/validate/lint on the result, the same order
    `goal-watch.py`'s own ending pass already uses) once its recorded run has gone stale - only when
    the room itself is not actively mid-turn (`conversation_status` not running/waiting-for-
    confirmation - never race a room's own work), and only once per head (`regated_head`), so a branch
    that stays red is reported, not re-measured every sweep. Returns True once it actually re-measured.
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    if not row.get("branch") or _mergetruth.is_merged(row) or row.get("parked") or row.get("review_of"):
        return False
    fresh_ok, _why = run_still_valid(cid, row)
    if fresh_ok:
        return False
    project = ((row.get("projects") or [None]) or [None])[0]
    if not project:
        return False
    head_now = _git.branch_head(cid, project)
    if not head_now or row.get("regated_head") == head_now:
        return False
    try:
        status = _canvas.conversation_status(cid)
    except Exception:                                                 # noqa: BLE001
        status = None
    if status in _config.REGATE_BUSY_STATES:
        return False
    try:
        gate_run(cid)
    except Exception as e:                                            # noqa: BLE001
        _common.log("run:", "%s: re-measure did not start: %s" % (str(cid)[:8], str(e)[:120]))
        return False
    for step in (_validate.autofix_gate_run, _validate.validate_gate_run, _validate.lint_gate_run,
                 _check.check_gate_run):
        try:
            step(cid)
        except Exception as e:                                        # noqa: BLE001
            _common.log("run:", "%s: %s failed during the re-measure: %s" % (str(cid)[:8], step.__name__, str(e)[:100]))
    fresh = _records.recall_goal(cid) or row
    fresh["regated_head"] = head_now
    _records.save_goal(cid, fresh)
    _common.log("run:", "%s: the branch moved (%s) - re-measured the gate myself" % (str(cid)[:8], head_now[:8]))
    return True


# The signs that a run was narrowed: these are runner flags rather than words in some language, so the check does
# not depend on which language the agent speaks.
NARROW_MARKS = ("--filter", "--group", "filter=", "--testsuite", "-k ", "::",
                "tests/feature/", "tests/unit/", "--only")
# The mark of an unanswered question in the skeleton — the same one project-brief uses.
TODO_MARK = "TODO(agent)"
# a-project-without-a-test-suite-can-never-merge: npm's own words for "there is no such script" -
# case-insensitive because npm's wording has changed across versions ("npm error Missing script" on
# npm 10, "npm ERR! missing script" on older ones) and this must recognise both.
NPM_MISSING_SCRIPT_RE = re.compile(r"missing script", re.I)
# rig-bridge-2026-09-27: libs/@foundation measured `test_unmeasured` forever - room 3fb8ede1's own
# record: "libs/@foundation: sk-run відмовив: '@foundation' declares no toolchain and has neither
# package.json nor composer.json". `@foundation` is not one package, it is a workspace of them
# (app-kernel, app-widgets, base-state, theme-core, ...), each with its own package.json two levels
# under PROJECTS_ROOT - sk-run has no toolchain for the workspace root itself, and its own app-naming
# (`components/<x>`/`libs/<x>`, one path segment, no nested name) cannot address a package inside it
# either. The gate maps the branch's changed files to their nearest package root instead of asking
# sk-run to run a package it cannot see: a diff under app-kernel/ gates on app-kernel; a diff touching
# only docs needs no run; the workspace's own root script (confirmed on @foundation: `"test": "for p
# in base-state theme-core app-kernel app-widgets; do echo \"== $p\"; (cd $p && ... vitest run) ||
# exit 1; done"`) already prints one `== <name>` marker per package, in the one combined run sk-run can
# still address - so the packages that actually changed are read out of their own section instead of
# guessed at from the combined pass/fail.
WORKSPACE_SECTION_RE = re.compile(r"^==\s*(\S+)\s*$", re.M)
# The extensions in which code signs make sense. In markdown, quoted code is text rather than logic: a vicus
# branch got "a condition removed (2)" from exactly that — a decisions file where code is given as an example. It answers "where do code
# signs make sense" for `review.static` ONLY; whether a run still counts is `common.runverdict` (everything that is not documentation is code there).
CODE_EXT = (".php", ".js", ".ts", ".vue", ".py", ".sh", ".sql", ".yml", ".yaml", ".dart", ".go")

__all__ = ['CODE_EXT', 'NARROW_MARKS', 'NPM_MISSING_SCRIPT_RE', 'TODO_MARK', 'VS_BASE_LEAD', 'WORKSPACE_SECTION_RE', 'base_for_run', 'base_red_line', 'component_gate_fallback', 'component_gate_run', 'failures_in_unchanged_files', 'gate_run', 'maybe_regate_stale_run', 'nearest_package_root', 'note_test_result', 'package_roots', 'prep_brief', 'project_runners', 'run_scope', 'run_still_valid', 'split_workspace_sections', 'verdict_for_each_package', 'verdict_for_touched_packages']
