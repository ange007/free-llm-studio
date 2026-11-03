"""`rigcore.gate.basered` - a red task check that no room edit can turn green: the BASE is why, so the owner is asked, not the room.

Measured 2026-10-12..18 (room 3f81a39d, kontrl-e2e-61 s0): the task's check (`php artisan test <its own file>`) died while PHPUnit loaded the
suite, on a syntax error in `tests/Unit/Tariff/BenefitsFieldTest.php:96` - a file nobody had touched and the rig refuses to let the room edit
(outside the task's FILES). The check stayed red for six days, goal audits and fix rounds answered "NOT complete" eight times.

A red check is `base_red` when the room cannot be the cause, by one of two facts (`classify_base_red`):

 (b) it died LOADING a file (`result.load_site`) that is outside the task's FILES, and the error is a SYNTAX error (the file itself is broken:
     nothing the room changed can have done it). An import / collection error in such a file is the same verdict only with (a) behind it,
     because a room can break another file's import (it deleted what that file imports);
 (a) the same check, run on the canonical tree at the base head, dies with the very same failure (one run per (project, base head, check), kept
     in `base-checks.json` beside the base-failures store); asked when the output names no file (a crash before any test) or an outside file with
     a non-syntax error. A check that fails ASSERTIONS on the base is not this, nor is a load failure in a file the task may change: a task that
     fixes a red or broken test is red on the base by design (`onbase.red_on_base` demands it).

`settle_base_red` is the one effect: the room's record says so (`base_red`, `check_base_broken`, `task_parked`), the task is parked for the owner
(`PARK_BASE_RED`, carrying `file:line` and the base head), the card gets one note, the room - when it is still working - one message naming what
it must not fix. `base_red_lifted` is the way back: the owner's `cleared_on`, or a base head that moved and no longer fails the check that way.
"""
import fnmatch
import hashlib
import os
import shlex
import time

import rigcore.actions.result as _result
import rigcore.common.cause as _cause
import rigcore.common.checkplan as _plan
import rigcore.common.config as _config
import rigcore.common.editsig as _editsig
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.parked as _parked
from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import common as _common
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import onbase as _onbase
from rigcore import records as _records

ROOM_TEXT = ("NOTE from the rig: your task check is red because of the base branch, not your change: %(line)s. That file is outside your task's "
             "FILES and it is not yours to fix - do NOT edit it. No fix round is charged and the task is parked for the owner until the base "
             "is repaired. Stop working on this check.")
BASE_KEEP = 60


def _store():
    return os.path.join(os.path.dirname(_config.BASE_FAILURES), "base-checks.json")


def _norm(path):
    text = str(path or "").replace("\\", "/").strip()
    return text[2:] if text.startswith("./") else text


def path_in_files(path, files):
    """True when `path` is one of the task's FILES (`files`: paths, directories ending in `/`, or globs - in any project-relative spelling)."""
    path = _norm(path)
    for one in files or []:
        one = _norm(one)
        if not one or not path:
            continue
        if path == one or path.endswith("/" + one) or one.endswith("/" + path):
            return True
        if one.endswith("/") and (path.startswith(one) or ("/" + one) in "/" + path):
            return True
        if any(ch in one for ch in "*?[") and (fnmatch.fnmatch(path, one) or fnmatch.fnmatch(path, "*/" + one)):
            return True
    return False


def task_files_of(row):
    """The paths the task may change: its task file's FILES (`task_facts`), the check's own files, the validated ones."""
    row = row or {}
    facts = row.get("task_facts") if isinstance(row.get("task_facts"), dict) else {}
    out = list(facts.get("files") or []) + list(row.get("check_files") or [])
    out += [p for p in str(row.get("validate_files") or "").replace(",", " ").split() if p]
    return list(dict.fromkeys(str(p) for p in out if p))


def _failure(said):
    """The comparable text of a run that did not load: `file:line message`, else the runner's own words; "" when there is none (never "the same")."""
    why = _result.load_failure(said) or _result.load_error(said)
    return "" if why.endswith("failed to run and no test failed") else why         # the runner's counters alone name no failure


def check_run_on_base(project, base_head, cmd, steps, run=True):
    """`{state, failure, reported, at, head}` of the check `cmd` run on the canonical tree (the base) at `base_head`, one run per (project, head,
    command); None when it was never measured and `run` is False or there is no head. A run that gave no verdict (`unmeasured`, `unreachable`) is
    asked again after `onbase.RETRY_S`."""
    if not base_head or not steps:
        return None
    key = "%s|%s|%s" % (project, str(base_head)[:40], hashlib.sha1(str(cmd).encode("utf-8")).hexdigest()[:12])
    seen = (_fs.read_json(_store(), default={}, want=dict) or {}).get(key)
    if seen and (seen.get("state") in (_onbase.GREEN, _onbase.RED) or time.time() - float(seen.get("at") or 0) <= _onbase.RETRY_S):
        return seen
    if not run:
        return seen
    state, line, said = _onbase.run_steps(steps, _onbase.app_of(project))
    entry = {"state": state, "failure": _failure(said)[:240] if state == _onbase.RED else "", "line": str(line)[:160],
             "reported": bool(_result.shape(said)["counts"]["reported"]), "at": time.time(), "head": str(base_head)[:40]}

    def put(data):
        data[key] = entry
        for old in sorted(data, key=lambda k: float((data[k] or {}).get("at") or 0))[:-BASE_KEEP]:
            data.pop(old, None)
    _fs.update_json(_store(), put, default={})
    return entry


def base_failures(project, head=""):
    """The base's own failures for `project` at `head` (default: the base head now) as the per-head base-failures store keeps them
    (`config.BASE_FAILURES`, `onbase.failures_on_base`: `{state, ids, line, broken, head, at}`), READ only - never a run; {} when not measured."""
    head = head or _git.branch_head(None, project) or ""
    if not (project and head):
        return {}
    seen = _onbase.failures_on_base(project, head, _config.BASE_FAILURES, run=False)
    return seen if isinstance(seen, dict) else {}


def is_base_red(project, row):
    """True when room `row`'s red run is what the BASE itself fails: every failing test its excerpt names fails on the base too
    (`onbase.red_only_where_base_is_red` against `base_failures` at the target the run was measured against, `test_target`, else the base head), or
    the base does not even load its suite (`broken`) and the run failed to load test files. A room is not blamed for the base (`parked.should_park`)."""
    row = row or {}
    if row.get("test_green") is not False:
        return False
    base = base_failures(project, str(row.get("test_target") or ""))
    if not base or base.get("state") != _onbase.RED:
        return False
    if _onbase.red_only_where_base_is_red(str(row.get("test_fail_excerpt") or ""), base):
        return True
    return bool(base.get("broken")) and _parked.failed_file_count(row.get("test_line")) > 0


def same_on_base(project, branch, base_head, path):
    """True when `path` is byte-identical on the room's `branch` and on the base head (the base has the very file the room died of), False when
    the two differ or the base does not have it - the base moved on after the room branched: a STALE branch, which no owner park fixes - and None
    when git could not answer."""
    if not (project and branch and base_head and path):
        return None
    repo = shlex.quote(_records.project_on_host(project))
    script = "".join('echo "%s:$(git -C %s rev-parse --verify -q %s || echo none)"\n' % (label, repo, shlex.quote("%s:%s" % (ref, path)))
                     for label, ref in (("BASE", base_head), ("BRANCH", branch)))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 60}) or {}
    except Exception as e:                                       # noqa: BLE001
        _common.log("base:", "git did not answer for %s: %s" % (path, str(e)[:100]))
        return None
    seen = dict(ln.split(":", 1) for ln in str(out.get("stdout") or "").split() if ":" in ln)
    if not seen.get("BASE") or not seen.get("BRANCH") or "none" == seen["BRANCH"]:
        return None
    return seen["BASE"] == seen["BRANCH"]


def classify_base_red(project, said, cmd, files, run=True, branch=""):
    """`{why, file, line_no, line, failure, base_head, cmd}` when the red check's output `said` is the base's, else None. `why` is
    `outside_files` (a syntax error in a file the task may not change, still the same file on the base head: `same_on_base`) or `same_on_base`
    (the base dies of the very same failure)."""
    site = _result.load_site(said)
    failure = _failure(said)
    if not site and not (failure and _result.crashed(said, 1)):
        return None                                   # a red assertion is the room's (or the task's by design): never this
    outside = bool(site and files and not path_in_files(site["file"], files))
    if site and not outside:
        return None               # a file the task may change is the room's to fix (a task that repairs a broken test is red on the base by design)
    steps, _why = _plan.plan_check(cmd)
    base_head = _git.branch_head(None, project) or ""
    found = {"file": (site or {}).get("file", ""), "line_no": (site or {}).get("line", 0), "failure": failure[:240], "base_head": base_head, "cmd": str(cmd)[:200]}
    own_failures = int(_result.shape(said)["counts"].get("failed") or 0)         # a run that also failed tests of its own is not only the base's
    if outside and site["syntax"] and not own_failures:
        # only while the base head still has this very file: when the base repaired it after the room branched, the room's branch is STALE
        # (a refresh of the branch fixes it, an owner park would hold a task for nothing)
        if same_on_base(project, branch, base_head, site["file"]) is True:
            return dict(found, why="outside_files", line=_where(site, failure))
        return None
    base = check_run_on_base(project, base_head, cmd, steps, run=run)
    if base and base.get("state") == _onbase.RED and failure and base.get("failure") == failure:
        return dict(found, why="outside_files" if outside else "same_on_base", line=_where(site, failure))
    return None


def _where(site, failure):
    if site and site.get("file"):
        return "%s%s %s" % (site["file"], ":%d" % site["line"] if site.get("line") else "", site.get("message") or "")
    return failure


def settle_base_red(cid, row, found, head):
    """Record a `base_red` verdict for the room `cid` (its record `row`, branch head `head`): the record, the park, one card note, one room message.
    Idempotent per (file:line, base head). Returns True the first time."""
    project = (_records.row_projects(row) or [""])[0]
    task = str((row or {}).get("task") or "")
    mark = "%s|%s" % (found["line"], found["base_head"])
    first = (row or {}).get("base_red_told") != mark
    info = {k: found.get(k) for k in ("why", "file", "line_no", "line", "failure", "base_head", "cmd")}
    info["head"] = head or ""

    def put(fresh):
        fresh["base_red"] = info
        fresh["check_base_broken"] = found["line"][:240]
        fresh["check_base_broken_head"] = head or ""
        fresh["check_told"] = head or ""                      # the generic "rig could not measure" notice is not this
        fresh["task_parked"] = _cause.PARK_BASE_RED
        fresh["base_red_told"] = mark
        return fresh
    _records.update_goal(cid, put)
    why = "the base is red (%s @ %s), not the room's: %s" % (found["why"], str(found["base_head"])[:12] or "?", found["line"])
    if task:
        try:
            _parked.park(_config.SNAP_DIR, project, task, _cause.PARK_BASE_RED, why, cid, str((row or {}).get("branch") or ""))
        except Exception as e:                                # noqa: BLE001 - the record above already says it
            _common.log("base:", "%s: the park was not written: %s" % (str(cid)[:8], str(e)[:100]))
    if not first:
        return False
    try:
        _notify.card_note(cid, _i18n.t("gate.basered.card", line=found["line"][:200], head=str(found["base_head"])[:12] or "?"))
    except Exception:                                         # noqa: BLE001
        pass
    try:
        if _canvas.conversation_status(cid) in _config.REGATE_BUSY_STATES:
            _canvas.send_message(cid, ROOM_TEXT % {"line": found["line"][:200]})
    except Exception as e:                                    # noqa: BLE001
        _common.log("base:", "%s: could not tell the room: %s" % (str(cid)[:8], str(e)[:80]))
    _common.log("base:", "%s: the check is red on the base (%s): %s - task parked" % (str(cid)[:8], found["why"], found["line"][:160]))
    return True


def _unpark(project, task, cid):
    def put(store):
        entry = store.get("%s/%s" % (project, task)) or {}
        if entry.get("kind") == _cause.PARK_BASE_RED and entry.get("cid") == str(cid)[:8]:
            store.pop("%s/%s" % (project, task), None)
            return True
        return False
    _editsig.update_store(_config.SNAP_DIR, _parked.FILE, put)


def base_red_lifted(cid, row, run=True):
    """True (record and park entry cleared, the check measured again on the next pass) when the room's `base_red` park no longer holds: its entry
    is gone or replaced, the owner's `cleared_on` is dated on or after it, or the base head moved and the check no longer dies of that failure on
    it. While the new head still fails the same way the park only follows the head (`base_red.base_head`)."""
    row = row or {}
    info = row.get("base_red") if isinstance(row.get("base_red"), dict) else {}
    if row.get("task_parked") != _cause.PARK_BASE_RED or not info:
        return False
    project, task = (_records.row_projects(row) or [""])[0], str(row.get("task") or "")
    park = _parked.read_parks(_config.SNAP_DIR).get("%s/%s" % (project, task)) or {}
    holds = park.get("kind") == _cause.PARK_BASE_RED and park.get("cid") == str(cid)[:8]
    reason = "" if holds else "park_gone"
    if holds:
        fields = _admission.task_file_state(project, task)[0]
        if _parked.lifted(park, _editsig.cleared_used(_config.SNAP_DIR, project, task, (fields or {}).get("cleared_on"))):
            reason = "owner"
    if not reason:
        head = _git.branch_head(None, project) or ""
        if not head or head == info.get("base_head"):
            return False
        steps, _why = _plan.plan_check(str(info.get("cmd") or row.get("check_cmd") or ""))
        base = check_run_on_base(project, head, str(info.get("cmd") or row.get("check_cmd") or ""), steps, run=run)
        if not base or base.get("state") not in (_onbase.GREEN, _onbase.RED):
            return False                                      # not measured now: the park stands
        if base["state"] == _onbase.RED and info.get("failure") and base.get("failure") == info.get("failure"):
            _records.update_goal(cid, lambda fresh: fresh.update(base_red=dict(info, base_head=head)) or fresh)
            return False
        reason = "base_moved"
    _unpark(project, task, cid)

    def clear(fresh):
        for key in ("task_parked", "base_red", "base_red_told", "check_base_broken", "check_base_broken_head", "check_told", "check_crash_head",
                    "check_unmeasured_head", "check_unmeasured_ts"):
            fresh.pop(key, None)
        return fresh
    _records.update_goal(cid, clear)
    try:
        _notify.card_note(cid, _i18n.t("gate.basered.lifted", reason=reason))
    except Exception:                                         # noqa: BLE001
        pass
    _common.log("base:", "%s: the base-red park is lifted (%s)" % (str(cid)[:8], reason))
    return True


__all__ = ["ROOM_TEXT", "settle_base_red", "base_failures", "base_red_lifted", "check_run_on_base", "classify_base_red", "is_base_red", "path_in_files", "task_files_of"]
