"""2026-10-21, CT 109, components/pie-js (parallel-safe, two places): d362cf9b (`error`, its heir 655f8303 MERGED the task at 02:34) and ef420d6f (`paused` since the
`attempts` park of its task at 00:35, a stop the rig wrote itself) were read as holding both places; the dispatcher counted the paused one for its whole silent window
(6 h) and the panel's admission still counts a paused room until it is silent. A room whose task moved on - merged through a later room, parked for the owner, abandoned -
is nobody's work in progress and holds no place; no room is stopped or deleted for it, only counted differently, in ONE rule (`rigcore.common.places`) both the
dispatcher's project lock and the panel's and bridge's admission read. Tier 1, no network."""
import json
import time

import rigcore.common.places as places
from test_rigcore_dispatcher import _load

PIE = "components/pie-js"
S4 = "pie-js-32-filter-entries-recomposite-the-whole-stack-s4-invalidate-and-export"
S3 = "pie-js-30-a-mixed-selection-has-a-style-panel-s3-shared-tool-fields"
POLICY = {PIE: {"parallel_safe": True, "parallel_rooms": 2}}


def _conv(cid, status, task, created, merged=False, stop=None):
    tags = {"project": PIE, "task": task}
    if merged:
        tags["merged"] = "True"
    return {"id": cid, "execution_status": status, "created_at": created, "tags": tags}


def test_a_rig_stop_for_a_parked_or_abandoned_task_means_the_task_moved_on():
    assert places.task_moved_on({"operator_stopped": {"at": 1, "why": "parked attempts"}}) is True
    assert places.task_moved_on({"operator_stopped": {"at": 1, "why": "abandoned a1b4f27a"}}) is True
    assert places.task_moved_on({"operator_stopped": {"at": 1, "why": "panel stop"}}) is False, "a person pausing this very room keeps its place for the silent window"
    assert places.task_moved_on({"operator_stopped": {"at": 1, "why": "failed closed: tree unreadable"}}) is False
    assert places.task_moved_on({}) is False and places.task_moved_on(None) is False


def test_a_paused_room_of_a_parked_task_is_stale_at_once_not_after_six_hours():
    parked = {"operator_stopped": {"at": 1, "why": "parked attempts"}}
    assert places.stale(parked, time.time() - 600) is True, "its last step ten minutes ago, and still it holds nothing"
    assert places.stale({"operator_stopped": {"at": 1, "why": "panel stop"}}, time.time() - 600) is False


def test_a_not_working_room_whose_task_merged_through_a_later_room_is_superseded():
    rows = [{"cid": "d362cf9b", "task": S4, "status": "error", "merged": "", "created": "2026-10-20T22:53:30.818809Z", "project": PIE},
            {"cid": "655f8303", "task": S4, "status": "finished", "merged": "True", "created": "2026-10-21T01:35:00.000000Z", "project": PIE}]
    assert places.superseded_by_merge(rows) == {"d362cf9b"}
    rows[0]["status"] = "running"
    assert places.superseded_by_merge(rows) == set(), "a room that is working holds its place whatever happened to its siblings"


def test_a_task_reopened_after_its_merge_holds_a_place_again():
    rows = [{"cid": "old", "task": "t", "status": "finished", "merged": True, "created": "2026-10-20T10:00:00Z", "project": PIE},
            {"cid": "new", "task": "t", "status": "paused", "merged": False, "created": "2026-10-21T10:00:00Z", "project": PIE}]
    assert places.superseded_by_merge(rows) == set()


def test_a_room_with_no_creation_time_or_no_task_is_never_released_by_it():
    rows = [{"cid": "a", "task": S4, "status": "paused", "merged": "", "created": "", "project": PIE},
            {"cid": "b", "task": "", "status": "paused", "merged": "", "created": "2026-10-20T10:00:00Z", "project": PIE},
            {"cid": "c", "task": S4, "status": "finished", "merged": "True", "created": "2026-10-21T10:00:00Z", "project": PIE}]
    assert places.superseded_by_merge(rows) == set()


def test_the_admission_gate_does_not_count_a_superseded_room_against_the_limit():
    """Two places: a paused room whose task merged through its heir, and a room that really works. A third task goes in (before: `limit`)."""
    paused = places.room_row(_conv("aaaa1111", "paused", S3, "2026-10-20T22:00:00Z"))
    heir = places.room_row(_conv("bbbb2222", "finished", S3, "2026-10-21T01:00:00Z", merged=True))
    working = places.room_row(_conv("cccc3333", "running", S4, "2026-10-21T02:00:00Z"))
    assert paused["holds"] is True and heir["holds"] is False
    assert places.admit([paused, heir, working], [PIE], "pie-js-40-new", POLICY, None) is None
    still = places.admit([paused, working, places.room_row(_conv("dddd4444", "running", "pie-js-41", "2026-10-21T03:00:00Z"))], [PIE], "pie-js-40-new", POLICY, None)
    assert still and still["code"] == "limit", "without the merged heir the paused room still holds its place"


# ---- the dispatcher's project lock, on the rows the panel sent for the live rooms

def _panel_row(cid, status, task, created, merged="", last_step=None, **extra):
    return dict({"cid": cid, "status": status, "task": task, "project": PIE, "projects": "", "created": created, "merged": merged, "last_step": last_step,
                 "branch": "task/" + cid, "workdir": "", "fail_retryable": False, "held": False}, **extra)


def _goal(folder, cid, **fields):
    (folder / ("%s.goal.json" % cid)).write_text(json.dumps(fields))


def test_the_project_lock_frees_both_places_of_the_incident(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    goals = tmp_path / "goals"
    goals.mkdir()
    monkeypatch.setattr(mods["knobs"], "GOAL_DIR", str(goals))
    now = time.time()
    _goal(goals, "ef420d6f", task=S3, operator_stopped={"at": now - 3000, "why": "parked attempts"})
    _goal(goals, "433bdfc1", task=S3, operator_stopped={"at": now - 3000, "why": "abandoned a1b4f27a"})
    _goal(goals, "5555aaaa", task="other")
    rows = [_panel_row("d362cf9b", "error", S4, "2026-10-20T22:53:30Z", merged="True"),                        # the room itself merged
            _panel_row("ef420d6f", "paused", S3, "2026-10-21T00:30:59Z", last_step=now - 600),                  # paused by the park ten minutes ago
            _panel_row("433bdfc1", "error", S3, "2026-10-20T22:55:32Z", last_step=now - 600, fail_retryable=True, fail_kind="rate_limit"),   # error the rig stopped
            _panel_row("5555aaaa", "paused", "other", "2026-10-21T04:00:00Z", last_step=now - 600)]            # a paused room nobody parked
    busy, troubled, released_pauses, released_errors = mods["rooms"].project_locks(rows)
    assert [h["cid"] for h in busy.get(PIE, [])] == ["5555aaaa"], "only the room nobody moved on from still holds its place"
    assert troubled == {} and "433bdfc1 on %s" % PIE in released_errors and "ef420d6f on %s" % PIE in released_pauses


def test_a_paused_room_whose_task_merged_through_a_later_room_holds_nothing_in_the_dispatcher_either(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    monkeypatch.setattr(mods["knobs"], "GOAL_DIR", str(tmp_path))
    now = time.time()
    rows = [_panel_row("aaaa1111", "paused", S3, "2026-10-20T22:00:00Z", last_step=now - 600),
            _panel_row("bbbb2222", "finished", S3, "2026-10-21T01:00:00Z", merged="True")]
    busy, _troubled, released_pauses, _released_errors = mods["rooms"].project_locks(rows)
    assert busy == {} and released_pauses == [], "released as dead (its task merged), not as a silent pause"
    rows[1]["merged"] = ""
    busy, *_rest = mods["rooms"].project_locks(rows)
    assert [h["cid"] for h in busy[PIE]] == ["aaaa1111"], "the same paused room holds again while nothing merged"
