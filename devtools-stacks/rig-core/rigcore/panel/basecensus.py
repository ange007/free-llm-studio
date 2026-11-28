"""`rigcore.panel.basecensus` - the room census a base-pin selection reads (design 2026-11-27, project
base branch and sync health).

`rigcore.common.branchapply` refuses a selection while a room of the project still holds work made against
the policy that stands now - a room that runs, or one that finished with its merge (or a conflict apply)
open. It asks that question of a CENSUS, and the census is injected: this module is the one that builds it
from what the rig already knows, so no caller has to re-derive the answer and no reader invents its own.

    from rigcore.panel import basecensus
    rows = basecensus.census_rows(snap_dir, canvas_rows)      # [{cid, project, can_land}, ...]

Two legs, read in one walk and never fused into a guess:

* the CANVAS leg - `rigcore.panel.agentwork.agentwork_rows`, the panel's own strict reader. It raises for a
  census that cannot be read (a canvas that did not answer, a room without an id or a status, lifecycle tags
  that are not strings), and every row carries `live`: the room is in `places.LIVE_ON_PANEL`. A
  created-but-idle room is live - a room that has not taken a step can still take one.
* the RECORD leg - the goal records in `snap_dir` (default: this process's `rigcore.common.config.SNAP_DIR`,
  which on a host is `RUN_SNAP_DIR`, not the bridge's own spelling), walked by the record's own owner,
  `records.goal_records`. Unlike `records.goal_ids` and `records.iter_goals` - which silently skip a
  directory they cannot list and a file they cannot read, and a silent skip is a room the census never saw -
  the owner's walk raises an OSError on both, and it reads every record and its retired twin
  (`<cid>.goal.json.gone`, set aside by `records.retire_gone_record`); a file that vanished between the list
  and the read is simply not there.

One row per (room, project) - a room that names several projects is one row for each - shaped exactly as
`branchapply` attests (`cid`, `project`, `can_land`, a strict bool); nothing here invents a row. `can_land`
is an OR over that room's own facts: it is live, or a record of it is not proven over (the in-flight mark of
a start in flight names its projects and keeps them held, but a mark standing on a record that IS proven
over is the claim of a start that already gave the record back, and proof wins over it). What proves a
record over is narrow and explicit (`over_record`): the merge step's own flag or git's answer
(`common.mergetruth.is_merged`), `closed`, `superseded_by`, `handed_over`, `abandoned`. A record with none
of those keeps its work - a finished room whose merge has not landed, a room whose branch the merge card can
still reach, a conflict apply in hand - and so does a room with no record at all (nothing proves its work
gone); a merge or a conflict apply that HAS landed proves itself in those same fields, so the census does not
read the merge card's own bookkeeping for it. No git runs here, no clock is read and the record leg makes no
canvas call: this is a census of what the rig wrote down, not a second probe.

The IN-FLIGHT RESERVATION a dispatch writes before it makes a room lives in `rigcore.records` (the record's
own owner, reachable from the bridge's dispatcher as well as from the panel): `reserve_start`,
`reserve_room`, `clear_reservation`, `release_reservation`, `reservation_facts`, re-exported here so a panel
caller needs one import for the census it reads and the mark its own dispatch writes. Its rule is
`rigcore.common.policylock`'s: multi-project asks take each project's policy lock, in sorted project order,
and HOLD them through the record write itself - the lock is not released between reading the policy and
writing the mark, so a base pin's move cannot land in that gap - and the record's own lock is taken INSIDE
them, never before (a path never holds `goal_lock` while asking for `policy_held`). With
`config.base_pin_enforce` off (the default) the store is not read at all: the mark records that a room is
in flight, which is true either way. The panel doors over it are `reserve_start_for` (the mark of one
project's start, or the refusal the dispatch answers with) and `settle_start` (the give-back when the
canvas's room will never run); neither raises.
"""
import rigcore.common.agentwork as _work
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.policylock as _policylock
import rigcore.records as _records


CLOSED = "closed"                      # `records.close_unstarted_goal` writes "true" on a room that never ran

# What proves a record's work over. NOT here, on purpose: `retired` (a record the canvas stopped knowing
# keeps its way back to the branch - `records.retire_gone_record` explicitly keeps one whose branch carries
# work) and `task_parked` (a parked task's branch is what the owner may still merge or dispatch). `handed_over`
# IS over: the successor room carries the branch, and that successor is a row of this census on its own.
OVER_MARKS = ("superseded_by", "handed_over", "abandoned")


def over_record(row):
    """True when `row` proves its room's work has landed or was dropped: the merge step's flag or git's
    answer, the close of a room that never ran (or of any room that ended closed), a superseded attempt, a
    hand-over or an abandoned room. Everything else keeps its work - the fail-closed direction: an answer
    `can_land: True` keeps a selection out, an answer `False` is only ever taken for proof."""
    row = row if isinstance(row, dict) else {}
    if str(row.get(CLOSED) or "") == "true":
        return True
    if any(row.get(flag) for flag in OVER_MARKS):
        return True
    return _mergetruth.is_merged(row)


def reservation_of(row):
    """The in-flight mark of a record as `{project: facts | None}`, or `{}` when there is none."""
    mark = row.get(_records.BASE_PIN_RESERVATION) if isinstance(row, dict) else None
    return mark if isinstance(mark, dict) else {}


def _census_canvas(canvas_rows):
    """The canvas leg's rows, or an OSError when the reader could not answer: a caller that hands in a
    non-callable is a broken door, and a broken door is a refusal, never an empty census."""
    read = _agentwork_rows() if canvas_rows is None else canvas_rows
    if not callable(read):
        raise OSError("the room census has no canvas reader")
    rows = read()
    if not isinstance(rows, list):
        raise OSError("the room census is not a list of rooms")
    return rows


def _agentwork_rows():
    import rigcore.panel.agentwork as agentwork            # the panel's own strict reader (lazy: the host door)
    return agentwork.agentwork_rows


def _canvas_of(row):
    """`(cid, live)` of one canvas row. A row that does not name its room is a room the census cannot decide
    on, so the census is refused."""
    if not isinstance(row, dict):
        raise OSError("the room census holds a row that is not a room")
    cid = row.get("cid")
    if not isinstance(cid, str) or not cid:
        raise OSError("the room census holds a room with no name")
    return cid, row.get("live") is True


def _census_projects(row):
    """The projects a record works in, in either spelling a record holds them (a list, or the text of one),
    plus every project its in-flight mark names. A canvas row is read through its own tags above
    (`rigcore.common.agentwork.projects_of`), whose `projects` is a comma-joined string: a record's is a list,
    and the two readings are not interchangeable."""
    found = set(_records.row_projects(row))
    project = row.get("project")
    if isinstance(project, str) and project.strip():
        found.add(project.strip())
    found.update(str(name) for name in reservation_of(row) if name)
    return sorted(p for p in found if p)


def census_rows(snap_dir=None, canvas_rows=None):
    """`[{cid, project, can_land}, ...]` - one row per (room, project), `can_land` a strict bool: the answer
    a base-pin selection reads before it writes the pin.

    `snap_dir` names the records directory (`None`: this process's own `config.SNAP_DIR`); `canvas_rows` is
    the canvas leg (`None`: the panel's `agentwork.agentwork_rows`). A census that cannot be read raises:
    the caller refuses the selection on it rather than empty-passing it."""
    canvas = {}
    for row in _census_canvas(canvas_rows):
        cid, _live = _canvas_of(row)
        canvas[cid] = row
    records = _records.goal_records(snap_dir)              # the owner's strict walk: an unreadable record raises
    rows = []
    for cid in sorted(set(canvas) | set(records)):
        room = records.get(cid) or []
        projects = set(_work.projects_of(canvas[cid])) if cid in canvas else set()
        for row in room:
            projects.update(_census_projects(row))
        for project in sorted(p for p in projects if p):
            rows.append({"cid": cid, "project": project,
                         "can_land": _can_land(canvas.get(cid), room, project)})
    return rows


def _can_land(canvas, room, project):
    """Whether the work `project` holds in this room can still land: the room is live, or any of its records
    is not proven over - with or without an in-flight mark standing on it. The mark names the projects a
    start is held for (the room's rows, `_census_projects`), but it is a claim, not a proof: a record that IS
    proven over (merged, closed, superseded, handed over, abandoned) is over even with a mark on it - the mark
    of a start that already gave the record back - and only proof lands the answer `False`."""
    if canvas is not None and canvas.get("live") is True:
        return True
    for row in room:
        if not over_record(row):
            return True                   # not proven over: the work can still land, mark or no mark
    return not room                       # no record at all: nothing proves the work gone


# The in-flight reservation, owned by the record's own module (the bridge's dispatcher writes it too).
reservation_facts = _records.base_pin_reservation_facts
reserve_start = _records.base_pin_reserve_start
reserve_room = _records.base_pin_reserve_room
clear_reservation = _records.base_pin_clear_reservation
release_reservation = _records.base_pin_release_reservation
move_reservation = _records.move_unstarted_goal


def reserve_start_for(project, cid, read_pin=None):
    """`(facts, why)` - the in-flight mark a panel dispatch writes on its room's record before it asks the
    canvas to make the room, or the refusal the dispatch answers with (its gate is `basepin`).

    `why` is non-empty when the start must not go ahead: the project's policy lock is held by another path,
    the project name cannot key a pin record, the pin gate is on and the pin cannot be read, or the gate is on
    and the mark could not be written - a record that would not take the mark leaves the room invisible to
    the census for the whole gap the mark exists to close. `facts` is `records.base_pin_reserve_start`'s
    answer, and the caller need not keep it. Never raises: a refusal is an answer, and with the gate off a
    mark that could not be written is covered by the canvas leg."""
    try:
        held = reserve_start([project], cid, read_pin=read_pin)
    except _policylock.PolicyBusy as error:
        return {}, ("the base pin policy of %s is locked (%s) - the dispatch is held, not started on a policy nobody can read"
                    % (str(project)[:60], str(error.holder)[:40]))
    except ValueError as error:
        return {}, "the project name %s cannot key a base pin record - the dispatch is held, not started on a policy nobody read" % str(error)[:120]
    if held is None:
        # None answers the two questions no store could - an unreadable pin, or (enforcement on) a mark the
        # record would not take. Either way the start is held: it is the gap the mark exists to close.
        return {}, ("the base pin of %s could not be reserved (the store is missing, corrupt or unreadable, "
                    "or the room's record would not take the mark) - the dispatch is held, not started on a "
                    "guessed base" % project)
    return held, ""


def settle_start(known_cid, other_cid, why, gone=False):
    """The give-back of a start whose canvas room will never run: `known_cid` is the id the canvas really
    made (its record is discarded when the canvas confirmed the delete, `gone`, else closed) and
    `other_cid` the id the start reserved. Never raises: a refusal answers itself, and a mark that could
    not be moved is a bookkeeping failure, not a start."""
    release_reservation(known_cid, why, gone=gone)
    if other_cid and other_cid != known_cid:
        release_reservation(other_cid, "the canvas made this room under another id (%s)" % str(known_cid)[:8])


__all__ = ["CLOSED", "OVER_MARKS", "over_record", "reservation_of", "census_rows", "reserve_start_for", "settle_start",
           "reservation_facts", "reserve_start", "reserve_room", "clear_reservation", "release_reservation",
           "move_reservation"]
