"""`rigcore.basebroken` - what the rig does when a project's BASE does not load its own test suite.

Measured 2026-10-12: kontrl's master held a PHP parse error (`tests/Unit/Tariff/BenefitsFieldTest.php:96`) for thirteen days.
PHPUnit exited 255 before any test ran, so every room's run "crashed", four rooms of one task looped (the room may not edit out of
scope, the reviewer demanded exactly that edit) and nobody was told the base was the cause.

The rule, one place:

- The base is measured by the suite run itself (`onbase.failures_on_base` -> `broken`: a non-zero exit with not one test reported).
- A room's run that crashed with the very same failure (`same_cause`) is the base's, not the room's: the gate says so, no failed
  round is charged for it, and it is not a rejection for the ladder.
- The first sighting of a broken base per (project, head) is announced once (`announce`): one rig notice, the project's running rooms
  are told it is not theirs to fix, and the dispatcher holds the project (`parked.read_base_broken`, code `base_broken`) until a
  measurement of a newer base is green again.
"""
import rigcore.actions.result as _result
import rigcore.common.config as _config
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
from rigcore import canvas as _canvas
from rigcore import common as _common
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import onbase as _onbase
from rigcore import records as _records

ROOM_TEXT = (
    "NOTE from the rig: the base branch of %(project)s does not load its test suite - %(line)s. This is not caused by your "
    "change and it is not yours to fix: do NOT edit files outside your task's scope to repair it. A test run that dies with "
    "that error is not a failure of your work and no round is charged for it. The owner has been told and no new rooms are "
    "opened in this project until the base is repaired. Keep working on your own task.")
NOTICE = ("*the base of %(project)s does not load its tests:* %(line)s. Every run there dies before the first test, so no room can "
          "be measured; no new rooms are opened in the project until the base is green again, running rooms were told it is not "
          "theirs to fix.")


def measure(project, runner=""):
    """`(base head, "file:line message")` for the project's current base: "" when it loads (or cannot be measured now). One suite
    run per base head (`onbase.base_broken`), kept in the gate's own store."""
    head = _git.branch_head(None, project)
    if not head:
        return "", ""
    try:
        return head, _onbase.base_broken(project, head, _config.BASE_FAILURES, runner=runner)
    except Exception as e:                                         # noqa: BLE001
        _common.log("base:", "%s: could not measure the base: %s" % (project, str(e)[:120]))
        return head, ""


def same_cause(said, broken):
    """True when the run `said` died with the very failure the base is broken by (`broken`, `result.load_failure`'s text)."""
    return bool(broken) and _result.load_failure(said) == broken


def tell_rooms(project, line):
    """Tell every room still working in `project` that the base is broken. Returns how many were told."""
    told = 0
    text = ROOM_TEXT % {"project": project, "line": line}
    for row in _parked.load_rows(_config.SNAP_DIR):
        projects = _parked._projects_of(row)
        if project not in projects or _mergetruth.is_merged(row) or row.get("parked") or row.get("review_of") or not row.get("branch"):
            continue
        cid = row.get("_cid")
        try:
            if _canvas.conversation_status(cid) not in _config.REGATE_BUSY_STATES:
                continue
            _canvas.send_message(cid, text)
            told += 1
        except Exception as e:                                     # noqa: BLE001
            _common.log("base:", "%s: could not notify the room: %s" % (str(cid)[:8], str(e)[:80]))
    return told


def announce(project, head, line, runner=""):
    """Record the broken base and, the first time per (head, failure), tell the owner once and the running rooms. True when it did."""
    if not _parked.note_base_broken(_config.SNAP_DIR, project, head, line, runner):
        return False
    _common.log("base:", "%s: the base is broken: %s" % (project, line[:160]))
    try:
        _notify.say_all(NOTICE % {"project": project, "line": line})
    except Exception as e:                                         # noqa: BLE001
        _common.log("base:", "%s: the notification did not go: %s" % (project, str(e)[:80]))
    tell_rooms(project, line)
    return True


def for_crashed_run(project, said, runner=""):
    """The base-broken line when the crashed run `said` of `project` died of the base's own failure, else "". Announces it the
    first time (`announce`); measures the base at most once per head."""
    if not _result.load_failure(said):
        return ""                      # nothing names a failure to load: no base run is spent on a crash that cannot be matched
    head, broken = measure(project, runner)
    if not broken or not same_cause(said, broken):
        return ""
    announce(project, head, broken, runner)
    return broken


__all__ = ["NOTICE", "ROOM_TEXT", "announce", "for_crashed_run", "measure", "same_cause", "tell_rooms"]
