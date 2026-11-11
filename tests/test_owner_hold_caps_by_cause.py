"""`parked.owner_hold` holds every cap of retry-by-cause, for the dispatcher and the bridge alike (design 6.3 and 7, 2026-10-15).

The caps: rooms that left nothing per version of the file, rooms opened per version, rooms opened per task per day (from the `roomburn` ledger).
Parks tied to the file's version are lifted by an owner edit or a once-used `cleared_on`; the per-version cap only by an edit; the per-day cap only
by a once-used `cleared_on`. The dispatcher's read of the audit is `unknown` holds, `empty` does not, and a retried empty is not a breaker failure.

These are the rules with `lifecycle.caps_are_waits` OFF (every opened room counts, the caps are owner parks): the setting's way back. With it on
(the default since 2026-11-03) only rooms that worked count and a cap is the rig's wait: `tests/test_caps_are_waits_2026_11_03.py`.
"""
import time

import pytest

import conftest  # noqa: F401
from rigcore.common import cause, editsig, parked, roomburn, taskfile


@pytest.fixture(autouse=True)
def _caps_are_owner_parks(monkeypatch):
    monkeypatch.setattr(parked, "caps_wait", lambda: False)

NOW = 2_000_000_000.0
TEXT = "---\nid: t\nacceptance: x\n---\n# T\n\nDo it.\n"


def hold(folder, parks=None, cleared=None, sig=None, rows=(), now=NOW):
    return parked.owner_hold_detail(list(rows), parks or {}, "p", "t", cleared, folder=str(folder), sig=sig or taskfile.brief_sig(TEXT), now=now)


def open_rooms(folder, n, at):
    for i in range(n):
        roomburn.note(str(folder), "opened", "room%d" % i, "", "p", "t", now=at + i)


# ------------------------------------------------------------------------------------------------------- the caps

def test_two_empties_for_a_file_version_hold_the_task_and_an_owner_edit_lifts_it(tmp_path):
    editsig.observe(str(tmp_path), "p", "t", taskfile.brief_sig(TEXT), now=1)
    editsig.note_empty(str(tmp_path), "p", "t", "aaaaaaaa", "said x", now=NOW - 100, lane="code")
    assert hold(tmp_path)[0] == ""
    editsig.note_empty(str(tmp_path), "p", "t", "bbbbbbbb", "said x", now=NOW - 50, lane="strong")
    kind, why = hold(tmp_path)
    assert kind == "empty" and "aaaaaaaa, bbbbbbbb" in why and "edit the task file" in why
    kind, _why = hold(tmp_path, sig=taskfile.brief_sig(TEXT + "Another line.\n"))
    assert kind == "", "an owner edit starts the file over: the empties of the old version are gone"


def test_six_rooms_for_a_file_version_hold_it_until_the_brief_changes_and_a_cleared_on_does_not_lift_it(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", taskfile.brief_sig(TEXT), now=1)
    for _ in range(cause.ATTEMPTS_PER_SIG):
        editsig.note_room(folder, "p", "t")
    kind, why = hold(tmp_path)
    assert kind == cause.PARK_ATTEMPTS and "only a change of what the room is briefed with" in why
    assert hold(tmp_path, cleared=NOW)[0] == cause.PARK_ATTEMPTS, "a cleared_on does not lift the per-version cap"
    assert hold(tmp_path, sig=taskfile.brief_sig(TEXT + "More.\n"))[0] == ""


def test_four_rooms_in_a_day_hold_the_task_an_edit_does_not_lift_it_and_a_once_used_cleared_on_does(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", taskfile.brief_sig(TEXT), now=1)
    open_rooms(tmp_path, cause.ATTEMPTS_PER_DAY, NOW - 3600)
    kind, why = hold(tmp_path)
    assert kind == cause.PARK_ATTEMPTS_DAY and "clear" in why or "cleared_on" in why
    assert hold(tmp_path, sig=taskfile.brief_sig(TEXT + "An owner edit.\n"))[0] == cause.PARK_ATTEMPTS_DAY, "no edit exemption: every room counts"
    first_seen = editsig.cleared_used(folder, "p", "t", "2026-10-15", now=NOW - 60)
    assert hold(tmp_path, cleared=first_seen)[0] == "", "the rooms before the cleared_on was first seen no longer count"
    open_rooms(tmp_path, 1, NOW - 30)
    assert hold(tmp_path, cleared=first_seen)[0] == "", "one room after it: under the cap again"
    same_value = editsig.cleared_used(folder, "p", "t", "2026-10-15", now=NOW)
    assert same_value == first_seen, "the same line written again is the same first sight"


def test_a_room_the_rig_could_not_stand_up_does_not_count_against_the_day(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", taskfile.brief_sig(TEXT), now=1)
    open_rooms(tmp_path, cause.ATTEMPTS_PER_DAY, NOW - 3600)
    roomburn.note(folder, "empty", "room0", "", "p", "t", now=NOW - 3000, infra=True)
    assert hold(tmp_path)[0] == "", "an heir that could not stand on its branch (infra) is not an attempt"


def test_the_ledger_keeps_other_tasks_and_older_days_out_of_the_count(tmp_path):
    editsig.observe(str(tmp_path), "p", "t", taskfile.brief_sig(TEXT), now=1)
    roomburn.note(str(tmp_path), "opened", "x", "", "p", "other", now=NOW - 60)
    for i in range(6):
        roomburn.note(str(tmp_path), "opened", "old%d" % i, "", "p", "t", now=NOW - 2 * 86400 + i)
    assert hold(tmp_path)[0] == ""


# ------------------------------------------------------------------------------------------------------- parks

def park_of(kind, sig, at=NOW - 500):
    return {"p/t": {"kind": kind, "why": "the reason", "cid": "aaaaaaaa", "branch": "task/x", "at": at, "sig": sig}}


def test_a_park_of_a_file_version_is_lifted_by_an_owner_edit(tmp_path):
    entry = editsig.observe(str(tmp_path), "p", "t", taskfile.brief_sig(TEXT), now=1)
    parks = park_of(cause.PARK_CHECK_UNMEASURABLE, editsig.version_tag(entry))
    kind, why = hold(tmp_path, parks)
    assert kind == cause.PARK_CHECK_UNMEASURABLE and "the reason" in why
    assert hold(tmp_path, parks, sig=taskfile.brief_sig(TEXT + "Edited.\n"))[0] == ""


def test_a_park_of_a_file_version_is_lifted_by_a_once_used_cleared_on_and_only_a_park_older_than_it(tmp_path):
    folder = str(tmp_path)
    entry = editsig.observe(folder, "p", "t", taskfile.brief_sig(TEXT), now=1)
    parks = park_of(cause.PARK_CHECK_UNMEASURABLE, editsig.version_tag(entry))
    first_seen = editsig.cleared_used(folder, "p", "t", "2026-10-15", now=NOW - 10)
    assert hold(tmp_path, parks, cleared=first_seen)[0] == ""
    later = park_of(cause.PARK_UNREAD, editsig.version_tag(entry), at=NOW)
    assert hold(tmp_path, later, cleared=first_seen)[0] == cause.PARK_UNREAD, "a park the rig writes AFTER the line was first seen is not lifted by it"


def test_a_plain_park_is_still_lifted_only_by_a_cleared_on(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", taskfile.brief_sig(TEXT), now=1)
    parks = park_of("same_red", "")
    assert hold(tmp_path, parks)[0] == "same_red"
    assert hold(tmp_path, parks, sig=taskfile.brief_sig(TEXT + "Edited.\n"), now=NOW + 10)[0] == "", "2026-11-11: an owner edit after a park of any kind lifts it"
    assert hold(tmp_path, parks, cleared=NOW)[0] == ""


def test_without_a_folder_the_rule_is_what_it_always_was(tmp_path):
    parks = park_of("same_red", "")
    assert parked.owner_hold([], parks, "p", "t", None) .startswith("parked for the owner (same_red")
    assert parked.owner_hold([], parks, "p", "t", NOW) == ""


# ------------------------------------------------------------------------------------------------------- the dispatcher

def _ad(autodispatch, tmp_path, monkeypatch, marks=None, judged=None, rooms=()):
    ad = autodispatch
    monkeypatch.setattr(ad, "PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(ad, "GOAL_DIR", str(tmp_path / "goals"))
    (tmp_path / "goals").mkdir(exist_ok=True)
    monkeypatch.setattr(ad, "run_read", lambda what: list(rooms) if what == "rows" else {})
    task = tmp_path / "projects" / "demo-proj" / "docs" / "TASKS" / "t.md"
    task.parent.mkdir(parents=True, exist_ok=True)
    task.write_text("---\nid: t\nproject: demo-proj\nsource: owner\nseverity: minor\nacceptance: \"it works\"\n---\n# T\n\nDo it.\n", encoding="utf-8")
    return ad, {"marks": marks or {}, "judged": judged or {}}


def test_an_unknown_mark_holds_the_task_and_an_empty_mark_holds_nothing(autodispatch, tmp_path, monkeypatch):
    unknown = {"t": {"cid": "aaaaaaaa-1", "at": time.time(), "kind": "unknown", "paused_s": 0.0, "lane": ""}}
    ad, audit = _ad(autodispatch, tmp_path, monkeypatch, marks=unknown)
    ok, why, category = ad.judge_task("demo-proj", {"id": "t", "severity": "minor"}, audit, {}, {})
    assert (ok, category) == (False, "audit") and "cannot be read yet" in why and "aaaaaaaa" in why
    empty = {"t": {"cid": "aaaaaaaa-1", "at": time.time() - 90 * 3600, "kind": "empty", "paused_s": 0.0, "lane": "code"}}
    ad, audit = _ad(autodispatch, tmp_path, monkeypatch, marks=empty)
    ok, why, _category = ad.judge_task("demo-proj", {"id": "t", "severity": "minor"}, audit, {}, {})
    assert ok or "left the file untouched" not in why, "no 72 h wait: an empty room is retried on the next rung as soon as a lane is free"


def test_the_cause_step_of_an_empty_room_is_a_retry_then_the_owners_turn_written_as_a_park(autodispatch, tmp_path, monkeypatch):
    rooms = [{"_cid": "aaaaaaaa-1", "task": "t", "project": "demo-proj", "created": "2026-10-14T10:00:00Z"}]
    ad, _audit = _ad(autodispatch, tmp_path, monkeypatch, rooms=rooms)
    monkeypatch.setattr(ad, "room_lanes_collapse", lambda: False)
    folder = str(tmp_path / "goals")
    editsig.observe(folder, "demo-proj", "t", editsig.file_sig(str(tmp_path / "projects"), "demo-proj", "t"), now=1)
    editsig.note_empty(folder, "demo-proj", "t", "aaaaaaaa-1", "claimed", now=time.time() - 60, lane="code")
    step = ad.cause_step("demo-proj", "t", rooms[0], {"cid": "aaaaaaaa-1", "kind": "empty"})
    assert step["action"] == cause.RETRY_RUNG and parked.read_parks(folder) == {}
    monkeypatch.setattr(ad, "room_lanes_collapse", lambda: True)
    step = ad.cause_step("demo-proj", "t", rooms[0], {"cid": "aaaaaaaa-1", "kind": "empty"})
    assert step["action"] == cause.OWNER and "same links" in step["why"]
    park = parked.read_parks(folder)["demo-proj/t"]
    assert park["kind"] == cause.PARK_EMPTY and park["sig"] == "v0" and "aaaaaaaa" in park["why"]


def test_the_cooloff_releases_a_retried_empty_and_holds_a_room_the_audit_has_not_read(autodispatch, tmp_path, monkeypatch):
    rooms = [{"_cid": "aaaaaaaa-1", "task": "t", "project": "demo-proj", "created": "2026-10-14T10:00:00Z"}]
    ad, _audit = _ad(autodispatch, tmp_path, monkeypatch, rooms=rooms)
    monkeypatch.setattr(ad, "room_ended_badly", lambda project, row: (True, "finished with 0 commits on its branch"))
    monkeypatch.setattr(ad, "room_lanes_collapse", lambda: False)
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, task, row: "")
    folder = str(tmp_path / "goals")
    editsig.observe(folder, "demo-proj", "t", editsig.file_sig(str(tmp_path / "projects"), "demo-proj", "t"), now=1)
    editsig.note_empty(folder, "demo-proj", "t", "aaaaaaaa-1", "", now=time.time() - 60, lane="code")
    assert "cool-off" in ad.same_task_cooloff("demo-proj", "t", 0.5, {}, {}), "the audit has not read it yet: fail closed, as before"
    judged = {"t": {"cid": "aaaaaaaa-1", "kind": "empty", "next": "retry_rung"}}
    assert ad.same_task_cooloff("demo-proj", "t", 0.5, {}, judged) == "", "read as empty #1: the next rung, no clock"


def test_a_retried_empty_is_not_a_breaker_failure_but_an_empty_that_ends_in_a_park_is(autodispatch, tmp_path, monkeypatch):
    ad = autodispatch
    monkeypatch.setattr(ad, "room_ended_badly", lambda project, row: (True, "finished with 0 commits on its branch"))
    dispatched = [{"cid": "aaaaaaaa-1", "project": "p", "task": "t1", "at": 3}, {"cid": "bbbbbbbb-2", "project": "p", "task": "t2", "at": 2},
                  {"cid": "cccccccc-3", "project": "p", "task": "t3", "at": 1}]
    rooms = {c["cid"]: {"cid": c["cid"], "status": "finished", "project": "p"} for c in dispatched}
    monkeypatch.setattr(ad, "retried_empties", lambda: {"aaaaaaaa", "bbbbbbbb"})
    judged = ad.scheduler_failure_streak(dispatched, rooms)
    assert [bad for _c, _p, _t, bad, _w in judged] == [False, False, True] and not ad.streak_all_bad(judged)
    monkeypatch.setattr(ad, "retried_empties", lambda: set())
    assert ad.streak_all_bad(ad.scheduler_failure_streak(dispatched, rooms))


def test_the_dispatcher_reads_the_audits_marks_and_judged_rooms(autodispatch, tmp_path):
    ad = autodispatch
    import io
    import json
    path = tmp_path / "panel-state"
    path.mkdir()
    ad.ROOM_AUDIT = str(path / "room-audit.json")
    with io.open(ad.ROOM_AUDIT, "w", encoding="utf-8") as fh:
        json.dump({"told": {"a": {"cid": "c1", "at": 5, "kind": "empty", "lane": "code"}, "b": {"cid": "c2", "at": 6, "kind": "committed_no_writeup"}},
                   "retried": {"c": {"cid": "c3", "at": 7, "kind": "empty"}}, "judged": {"a": {"cid": "c1", "kind": "empty", "next": "retry_rung"}}}, fh)
    seen = ad.audit_verdicts()
    assert list(seen["marks"]) == ["a"], "only empty and unknown are marks; a lane-fault retry is not an exclusion"
    assert seen["judged"]["a"]["next"] == "retry_rung"
    assert ad.retried_empties() == set(), "no room was read as a retried empty (the per-room record `retries` is what the breaker reads)"


# ------------------------------------------------------------------------------------------------------- no loop

def test_a_task_whose_rooms_all_leave_nothing_costs_two_rooms_then_the_owner(tmp_path):
    """Replay the loop the dispatcher and the audit make: open a room while nothing holds the task, the room ends empty. It stops by itself."""
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", taskfile.brief_sig(TEXT), now=1)
    opened, clock = 0, NOW - 3600
    while not hold(tmp_path, now=clock)[0] and opened < 20:
        opened += 1
        clock += 60
        cid = "room%04d-xxxx" % opened
        roomburn.note(folder, "opened", cid, "", "p", "t", now=clock)
        editsig.note_room(folder, "p", "t")
        lane = "code" if opened == 1 else "strong"
        editsig.note_empty(folder, "p", "t", cid, "claimed a change", now=clock + 30, lane=lane)
    assert opened == 2 and hold(tmp_path, now=clock)[0] == cause.PARK_EMPTY


def test_a_task_that_keeps_being_edited_and_failing_is_capped_by_the_day_not_by_the_edits(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", taskfile.brief_sig(TEXT), now=1)
    opened, clock, text = 0, NOW - 3600, TEXT
    while not hold(tmp_path, sig=taskfile.brief_sig(text), now=clock)[0] and opened < 30:
        opened += 1
        clock += 60
        roomburn.note(folder, "opened", "room%d" % opened, "", "p", "t", now=clock)
        editsig.note_room(folder, "p", "t")
        text += "An owner edit after every room.\n"                    # every room is followed by an edit: the per-version counters never fill
        editsig.observe(folder, "p", "t", taskfile.brief_sig(text), now=clock + 30)
    assert opened == cause.ATTEMPTS_PER_DAY


def test_an_empty_task_is_dispatchable_at_once_and_held_as_a_park_when_the_lanes_collapse(autodispatch, tmp_path, monkeypatch):
    rooms = [{"_cid": "aaaaaaaa-1", "task": "t", "project": "demo-proj", "created": "2026-10-14T10:00:00Z"}]
    marks = {"t": {"cid": "aaaaaaaa-1", "at": time.time() - 90 * 3600, "kind": "empty", "paused_s": 0.0, "lane": "code"}}
    ad, audit = _ad(autodispatch, tmp_path, monkeypatch, marks=marks, judged={"t": {"cid": "aaaaaaaa-1", "kind": "empty", "next": "retry_rung"}}, rooms=rooms)
    folder = str(tmp_path / "goals")
    editsig.observe(folder, "demo-proj", "t", editsig.file_sig(str(tmp_path / "projects"), "demo-proj", "t"), now=1)
    editsig.note_empty(folder, "demo-proj", "t", "aaaaaaaa-1", "claimed", now=time.time() - 90 * 3600, lane="code")
    monkeypatch.setattr(ad, "room_lanes_collapse", lambda: False)
    monkeypatch.setattr(ad, "check_verdict", lambda *a, **k: ("", "", ""))
    ok, why, _category = ad.judge_task("demo-proj", {"id": "t", "severity": "minor", "boxes": 0, "todo": 0, "words": 10}, audit, {}, {})
    assert ok, why
    monkeypatch.setattr(ad, "room_lanes_collapse", lambda: True)
    ok, why, category = ad.judge_task("demo-proj", {"id": "t", "severity": "minor", "boxes": 0, "todo": 0, "words": 10}, audit, {}, {})
    assert (ok, category) == (False, "other") and "parked for the owner (empty)" in why and "same links" in why
    assert parked.read_parks(folder)["demo-proj/t"]["kind"] == "empty"
    assert ad.hold_code(why) == "task_parked"


def test_a_merge_refused_for_the_owners_reason_holds_the_cooloff_without_a_clock_and_without_a_new_room(autodispatch, tmp_path, monkeypatch):
    rooms = [{"_cid": "aaaaaaaa-1", "task": "t", "project": "demo-proj", "created": "2026-10-14T10:00:00Z", "check_cmd": "pytest t", "check_green": True,
              "review_verdict": "ok", "merge_ok": False, "merge_why": "junk in the diff"}]
    ad, _audit = _ad(autodispatch, tmp_path, monkeypatch, rooms=rooms)
    monkeypatch.setattr(ad, "room_ended_badly", lambda project, row: (False, ""))
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, task, row: "")
    judged = {"t": {"cid": "aaaaaaaa-1", "kind": "committed"}}
    why = ad.same_task_cooloff("demo-proj", "t", 2.0, {}, judged)
    assert "waits for the owner's merge decision" in why and "cool-off" not in why and ad.hold_code(why) == "ready_unmerged"
