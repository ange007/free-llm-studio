"""`rigcore.handover_edge` - the measurement at the action-budget edge: one run of the task check on an unmeasured head, in a thread per room (moved out of handover.py, statements unchanged)."""
import threading
import time
from rigcore import common as _common
import rigcore.common.waits as _waits
import rigcore.common.places as _places
import rigcore.gate.check as _check
from rigcore import git as _git
from rigcore import outcome as _outcome
from rigcore import records as _records


EDGE_SETTING = "lifecycle.measure_at_budget_edge"


EDGE_MARK = "budget_edge_check"          # goal record: the one measurement the action-budget edge started, `{head, at, done, green, why}`


EDGE_DEADLINE_S = _waits.EDGE_MEASURE_DEADLINE_S      # (30 min) a measurement still pending this long after it started is given up on: the room is cut as before


EDGE_WAIT_STEP_S = _waits.EDGE_MEASURE_POLL_S        # how often the measuring thread looks whether another rig step on the room has ended


EDGE_GREEN, EDGE_PENDING = "green", "pending"


_EDGE_RUNS = {}                          # {cid: the thread measuring it}: one run per room in this process


_EDGE_LOCK = threading.Lock()


def _edge_on():
    try:
        import rigcore.common.settings as _settings
        return bool(_settings.get(EDGE_SETTING))
    except Exception:                                            # noqa: BLE001 - the default is on
        return True


def _edge_measure(cid, head):
    """The measuring thread of `green_at_the_edge`: wait (up to `EDGE_DEADLINE_S`) while another rig step works on this room (`places.step_in_flight`:
    the merge loop's own `check_gate_run` stamps `measurement`), so two runs of one room's check never overlap - this one then reads the other's answer
    cached for the head -, run the task check once, and write the verdict on `EDGE_MARK`."""
    started, green, line, why = time.time(), None, "", ""
    try:
        while _places.step_in_flight(_records.recall_goal(cid) or {}) and time.time() - started < EDGE_DEADLINE_S:
            time.sleep(EDGE_WAIT_STEP_S)
        green, line = _check.check_gate_run(cid)
    except Exception as e:                                       # noqa: BLE001 - not measured: the next poll cuts as before
        why = "the check did not run: %s" % str(e)[:120]
    try:
        fresh = _records.recall_goal(cid) or {}
        ok = green is True and _outcome.gate_green(fresh, _git.row_head(cid, fresh))
        _records.update_goal(cid, lambda rec: rec.update({EDGE_MARK: dict(rec.get(EDGE_MARK) or {}, done=True, green=ok, why=why)}) or rec)
        said = why or str(line or "")
        _common.log("budget:", "%s: at the action-budget edge the check on %s is %s%s" % (
            str(cid)[:8], str(head)[:12], "green - no cut, the room reports" if ok else "not green", (" (%s)" % said[:120]) if said else ""))
    finally:
        with _EDGE_LOCK:
            _EDGE_RUNS.pop(str(cid), None)


def _edge_start(cid, head):
    """Start the one measuring thread of room `cid` (a daemon: it never holds the bridge up). False when one already runs in this process."""
    with _EDGE_LOCK:
        if str(cid) in _EDGE_RUNS:
            return False
        thread = threading.Thread(target=_edge_measure, args=(cid, head), name="budget-edge-%s" % str(cid)[:8], daemon=True)
        _EDGE_RUNS[str(cid)] = thread
    thread.start()
    return True


def green_at_the_edge(cid, row, head):
    """`EDGE_GREEN`, `EDGE_PENDING` or "" (cut) for a room at its action-budget edge whose head the record has not measured green (2026-11-03: 3 of 9 live
    ladder parks had a check measured green on the room's head after the cut - `outcome.gate_green` reads the record and measures nothing).

    The task check (`gate.check.check_gate_run`) runs ONCE per room, in a daemon thread - never in the events loop, which supervises every room, while a
    check may take many minutes (an e2e run, a full suite). `EDGE_MARK` is stamped when it starts. While it is pending the room is not cut (`EDGE_PENDING`);
    measured green on the room's head: no cut (`EDGE_GREEN`); measured not green, or the run failed: cut as before; still pending after `EDGE_DEADLINE_S`
    (a run that hangs, a bridge restarted under it): cut as before, and said. A record that names no check (`check_cmd`), a head it already measured,
    or the setting off (`lifecycle.measure_at_budget_edge`) starts nothing: the record decides, as before."""
    row = row or {}
    if not _edge_on():
        return ""
    mark = row.get(EDGE_MARK) if isinstance(row.get(EDGE_MARK), dict) else None
    if mark:
        if mark.get("done"):
            return EDGE_GREEN if mark.get("green") and _outcome.gate_green(row, head) else ""
        if time.time() - float(mark.get("at") or 0) < EDGE_DEADLINE_S:
            return EDGE_PENDING
        _common.log("budget:", "%s: the check started at the action-budget edge is still not measured after %d min - the room is cut as before"
                    % (str(cid)[:8], EDGE_DEADLINE_S // 60))
        return ""
    if not head or not row.get("check_cmd") or (row.get("check_head") == head and row.get("check_green") in (True, False)):
        return ""
    _records.update_goal(cid, lambda fresh: fresh.update({EDGE_MARK: {"head": head, "at": time.time()}}) or fresh)
    _edge_start(cid, head)
    _common.log("budget:", "%s: at the action-budget edge the check of %s runs once off the events loop; no cut while it runs" % (str(cid)[:8], str(head)[:12]))
    return EDGE_PENDING
