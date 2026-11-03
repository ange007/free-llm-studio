"""The findings of the independent review of retry-by-cause (2026-10-15): an unknown mark cannot hold a task for ever, `deferred` is enforced, a red gate waits for
its own fix round, a `cleared_on` is usable more than once a day, every room-opening path is stamped and counted once, and the smaller ones.
"""
import json
import os
import time

import pytest

import conftest  # noqa: F401
from rigcore.common import cause, cooloff, editsig, fixbudget, parked, roomburn, taskfile

NOW = 2_000_000_000.0
TEXT = "---\nid: t\nacceptance: x\n---\n# T\n\nDo it.\n"
SIG = taskfile.brief_sig(TEXT)


def _ad(autodispatch, tmp_path, monkeypatch, rooms=()):
    ad = autodispatch
    monkeypatch.setattr(ad, "PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(ad, "GOAL_DIR", str(tmp_path / "goals"))
    (tmp_path / "goals").mkdir(exist_ok=True)
    monkeypatch.setattr(ad, "run_read", lambda what: list(rooms) if what == "rows" else parked.read_parks(str(tmp_path / "goals")))
    task = tmp_path / "projects" / "demo-proj" / "docs" / "TASKS" / "t.md"
    task.parent.mkdir(parents=True, exist_ok=True)
    task.write_text("---\nid: t\nproject: demo-proj\nsource: owner\nseverity: minor\nacceptance: \"it works\"\n---\n# T\n\nDo it.\n", encoding="utf-8")
    monkeypatch.setattr(ad, "check_verdict", lambda *a, **k: ("", "", ""))
    return ad


ROW = {"id": "t", "severity": "minor", "boxes": 0, "todo": 0, "words": 10}


# ---------------------------------------------------------------------------------------------------- 1. an unknown mark cannot hold for ever

def test_an_unknown_mark_stops_holding_once_its_unread_park_was_lifted(autodispatch, tmp_path, monkeypatch):
    ad = _ad(autodispatch, tmp_path, monkeypatch)
    mark = {"t": {"cid": "aaaaaaaa-1", "at": time.time() - 30 * 3600, "kind": "unknown", "paused_s": 0.0, "lane": ""}}
    audit = {"marks": mark, "judged": {}}
    ok, why, category = ad.judge_task("demo-proj", dict(ROW), audit, {}, {})
    assert (ok, category) == (False, "audit") and "cannot be read yet" in why
    folder = str(tmp_path / "goals")
    entry = editsig.observe(folder, "demo-proj", "t", editsig.file_sig(str(tmp_path / "projects"), "demo-proj", "t"), now=1)
    parked.park(folder, "demo-proj", "t", cause.PARK_UNREAD, "unreadable for 24 h", cid="aaaaaaaa", sig=editsig.version_tag(entry))
    ok, why, _category = ad.judge_task("demo-proj", dict(ROW), audit, {}, {})
    assert (ok, "parked for the owner (unread" in why) == (False, True), "while the park stands the park holds"
    task = tmp_path / "projects" / "demo-proj" / "docs" / "TASKS" / "t.md"
    task.write_text(task.read_text(encoding="utf-8") + "\nAn owner note.\n", encoding="utf-8")        # the owner answered: the park is lifted
    ok, why, _category = ad.judge_task("demo-proj", dict(ROW), audit, {}, {})
    assert ok, why


def test_revisit_drops_a_mark_with_no_goal_record_and_dates_a_mark_from_before_marks_were_dated(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    root = tmp_path / "projects" / "kontrl"
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / ".git").mkdir()
    for task in ("t-nogoal", "t-ancient"):
        (root / "docs" / "TASKS" / (task + ".md")).write_text("---\nid: %s\nacceptance: x\n---\n# T\n" % task, encoding="utf-8")
    goals = tmp_path / "goals"
    goals.mkdir()
    m.GOAL_DIR = str(goals)
    (goals / "bbbbbbbb-0.goal.json").write_text(json.dumps({"branch": "task/x", "left_work_state": ""}), encoding="utf-8")
    m.save = lambda data: None
    m.tell = lambda *a, **k: None
    known = {"told": {"t-nogoal": {"cid": "aaaaaaaa-0", "at": 0, "kind": "unknown"}, "t-ancient": {"cid": "bbbbbbbb-0", "at": 0, "kind": "unknown"}}}
    m.revisit_marks(known, now=5000.0)
    assert "t-nogoal" not in known["told"] and known["judged"]["t-nogoal"]["kind"] == "superseded", "nothing to read: dropped, not skipped"
    assert known["told"]["t-ancient"]["at"] == 5000.0, "`at: 0` is dated once, so the 24 h can end"


def test_an_unknown_mark_older_than_the_owners_edit_is_dropped(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    root = tmp_path / "projects" / "kontrl"
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / ".git").mkdir()
    path = root / "docs" / "TASKS" / "t-edit.md"
    path.write_text("---\nid: t-edit\nacceptance: x\n---\n# T\n", encoding="utf-8")
    goals = tmp_path / "goals"
    goals.mkdir()
    m.GOAL_DIR = str(goals)
    (goals / "cccccccc-0.goal.json").write_text(json.dumps({"branch": "task/x"}), encoding="utf-8")
    m.save = lambda data: None
    editsig.observe(str(goals), "kontrl", "t-edit", editsig.file_sig(str(tmp_path / "projects"), "kontrl", "t-edit"), now=10)
    path.write_text(path.read_text(encoding="utf-8") + "\nOwner line.\n", encoding="utf-8")
    known = {"told": {"t-edit": {"cid": "cccccccc-0", "at": 20, "kind": "unknown"}}}
    m.revisit_marks(known, now=time.time())
    assert "t-edit" not in known["told"], "the owner edited the brief after the mark: the mark is answered"


def test_clearing_a_mark_records_the_room_and_the_audit_never_makes_it_again(review_server, tmp_path, room_outcome_audit):
    rs = review_server
    state = tmp_path / "state"
    state.mkdir()
    rs.STATE_DIR = str(state)
    (state / "room-audit.json").write_text(json.dumps({"told": {"t": {"cid": "dddddddd-0", "at": 1, "kind": "unknown"}}}), encoding="utf-8")
    assert rs.clear_audit_mark("", "t")
    data = json.loads((state / "room-audit.json").read_text(encoding="utf-8"))
    assert data["told"] == {} and data["cleared"] == {"t": "dddddddd"}


def test_the_card_says_unread_whichever_room_the_mark_names(tmp_path):
    import rigcore.panel.states as st
    task = {"id": "t", "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "cause": {"kind": "unknown", "next": "", "gate": ""}}
    assert st.task_state(task, {"status": "finished"})["reason"]["code"] == "unread"


# ---------------------------------------------------------------------------------------------------- 2. deferred is enforced

def test_a_task_whose_newest_room_has_ended_unread_waits_for_the_audit_but_only_for_the_grace(autodispatch, tmp_path, monkeypatch):
    ad = _ad(autodispatch, tmp_path, monkeypatch)
    def stamp(seconds):
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - seconds)) + "Z"
    row = dict(ROW, room={"cid": "eeeeeeee", "status": "finished", "updated": stamp(600)})
    ok, why, category = ad.judge_task("demo-proj", dict(row), {"marks": {}, "judged": {}}, {}, {})
    assert (ok, category) == (False, "held") and "has not yet looked at what room eeeeeeee left" in why and ad.hold_code(why) == "look_pending"
    judged = {"t": {"cid": "eeeeeeee-0000", "kind": "committed"}}
    assert ad.judge_task("demo-proj", dict(row), {"marks": {}, "judged": judged}, {}, {})[0] is True
    late = dict(ROW, room={"cid": "eeeeeeee", "status": "finished", "updated": stamp(cause.LOOK_GRACE_S + 600)})
    assert ad.judge_task("demo-proj", dict(late), {"marks": {}, "judged": {}}, {}, {})[0] is True, "bounded: after the grace the audit reads it unknown"
    merged = dict(ROW, room={"cid": "eeeeeeee", "status": "finished", "updated": stamp(600), "merged": True})
    assert ad.judge_task("demo-proj", dict(merged), {"marks": {}, "judged": {}}, {}, {})[0] is True


# ---------------------------------------------------------------------------------------------------- 3. a red gate waits for its fix round

def test_a_red_or_named_test_missing_gate_holds_until_that_kinds_budget_is_spent():
    red = {"outcome": "done", "review_verdict": "ok", "check_cmd": "pytest t", "check_green": False}
    assert cooloff.cooloff_hold(red, 2.0) == cooloff.FIX_FIRST
    assert cooloff.cooloff_hold(dict(red, auto_fix_rounds=2, rounds_split=1), 2.0) == "", "the review budget is spent: the ladder decides"
    named = {"outcome": "done", "check_cmd": "pytest t", "check_state": "unmeasured", "check_cause": "named_test_missing"}
    assert cooloff.cooloff_hold(named, 2.0) == cooloff.FIX_FIRST
    assert cooloff.cooloff_hold(dict(named, check_fix_rounds=2, rounds_split=1), 2.0) == ""


def test_a_fix_round_is_a_hold_and_only_the_next_rung_or_a_retry_releases(autodispatch, tmp_path, monkeypatch):
    rooms = [{"_cid": "aaaaaaaa-1", "task": "t", "project": "demo-proj", "created": "2026-10-14T10:00:00Z", "check_cmd": "pytest t", "check_green": False}]
    ad = _ad(autodispatch, tmp_path, monkeypatch, rooms=rooms)
    monkeypatch.setattr(ad, "room_ended_badly", lambda project, row: (False, ""))
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, task, row: "")
    judged = {"t": {"cid": "aaaaaaaa-1", "kind": "committed"}}
    assert ad.same_task_cooloff("demo-proj", "t", 2.0, {}, judged) == cooloff.FIX_FIRST
    assert ad.hold_code(cooloff.FIX_FIRST) == "fix_round_pending"
    rooms[0].update(auto_fix_rounds=2, rounds_split=1)
    assert ad.same_task_cooloff("demo-proj", "t", 2.0, {}, judged) == "", "budget spent: next rung"


def test_the_missing_test_heads_are_counted_per_task_across_rooms_and_reset_by_an_edit(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", SIG, now=1)
    assert editsig.note_missing_head(folder, "p", "t", "h1") == 1
    assert editsig.note_missing_head(folder, "p", "t", "h1") == 1
    assert editsig.note_missing_head(folder, "p", "t", "h2") == 2, "a second distinct head, whichever room it was measured in"
    assert cause.decide_end(cause.COMMITTED, cause.NAMED_TEST_MISSING, {"check_heads": 2})["action"] == cause.OWNER
    assert cause.decide_end(cause.COMMITTED, cause.NAMED_TEST_MISSING, {"check_heads": 1, "check_spent": True})["action"] == cause.OWNER
    editsig.clear_missing_heads(folder, "p", "t")
    assert editsig.missing_heads_of(folder, "p", "t") == []
    editsig.note_missing_head(folder, "p", "t", "h3")
    editsig.observe(folder, "p", "t", taskfile.brief_sig(TEXT + "Edited.\n"), now=5)
    assert editsig.missing_heads_of(folder, "p", "t") == []


# ---------------------------------------------------------------------------------------------------- 4. cleared_on more than once a day

def test_a_cleared_on_timestamp_is_a_new_value_each_time_and_a_plain_date_still_works(tmp_path):
    folder = str(tmp_path)
    first = editsig.cleared_used(folder, "p", "t", "2026-10-15T14:03Z", now=100)
    second = editsig.cleared_used(folder, "p", "t", "2026-10-15T16:40Z", now=900)
    assert (first, second) == (100, 900), "the second clear of the same day is news"
    assert editsig.cleared_used(folder, "p", "t", "2026-10-15T16:40Z", now=5000) == 900, "the same timestamp is still used once"
    assert editsig.cleared_used(folder, "p", "t", "2026-10-16", now=7000) == 7000
    assert editsig.cleared_used(folder, "p", "t", "cleared_on: 2026-10-16 by me", now=8000) == 7000


# ---------------------------------------------------------------------------------------------------- 5. every room-opening path is counted once

def test_record_new_room_stamps_the_start_head_and_counts_the_room_once(tmp_path, monkeypatch):
    import rigcore.dispatch as dispatch
    import rigcore.common.config as config
    import rigcore.records as records
    folder = tmp_path / "snaps"
    folder.mkdir()
    monkeypatch.setattr(config, "SNAP_DIR", str(folder))
    editsig.observe(str(folder), "demo", "t1", SIG, now=1)
    tips = {"main": "a" * 40}
    monkeypatch.setattr(dispatch, "_tip_in", lambda where, ref="HEAD": ("b" * 40 if ref == "task/x" else "c" * 40) if where else "")
    monkeypatch.setattr(records, "recall_goal", lambda cid: {"branch": "task/x"} if cid == "parent" else {})
    stamped = {}
    monkeypatch.setattr(records, "update_goal", lambda cid, fn, light=False: stamped.setdefault(cid, fn({})))
    dispatch.record_new_room("heir-1", ["demo"], "t1", inherit_from="parent", tree="/tree")
    dispatch.record_new_room("fresh-1", ["demo"], "t1", tree="/tree")
    assert stamped["heir-1"]["start_head"] == "b" * 40, "an heir starts at the tip of the branch it is handed"
    assert stamped["fresh-1"]["start_head"] == "c" * 40
    entry = editsig.read_sig_store(str(folder))["demo/t1"]
    assert entry["rooms"] == 2 and roomburn.opened_since(roomburn.read(str(folder)), "demo", "t1", 0) == 2
    assert tips


def test_start_conversation_records_a_task_tagged_worker_room_and_not_a_reviewer():
    source = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "dispatch.py"), encoding="utf-8").read()
    assert 'if named_task and projects and not reviewer and (role or "") not in ("reviewer", "resolver"):' in source
    handover = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "handover.py"), encoding="utf-8").read()
    assert "_burn(\"opened\"" not in handover and "_tip_of" not in handover, "the per-caller stamps are gone"


# ---------------------------------------------------------------------------------------------------- minors

def test_a_missing_entry_is_version_unknown_never_an_edit(tmp_path):
    folder = str(tmp_path)
    park = {"p/t": {"kind": "empty", "why": "x", "cid": "aaaaaaaa", "branch": "", "at": NOW - 100, "sig": "v3"}}
    held = parked.owner_hold_detail([], park, "p", "t", None, folder=folder, sig=SIG, now=NOW)
    assert held[0] == "empty", "the store lost the entry: the park tied to the old version stays"
    assert editsig.read_sig_store(folder)["p/t"]["version"] == 3
    assert parked.owner_hold_detail([], park, "p", "t", None, folder=folder, sig=taskfile.brief_sig(TEXT + "Real edit.\n"), now=NOW)[0] == ""


WORKED = [{"_cid": "room%d-xxxx" % i, "task": "t", "project": "p", "created": "2033-05-18T0%d:00:00Z" % i, "checkpoint_heads": ["h%d" % i]} for i in range(6)]


def test_the_continued_room_is_not_counted_against_the_caps_it_continues(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", SIG, now=1)
    for i in range(cause.ATTEMPTS_PER_DAY):
        roomburn.note(folder, "opened", "room%d-xxxx" % i, "", "p", "t", now=NOW - 600 + i)
    assert parked.owner_hold_detail(WORKED, {}, "p", "t", None, folder=folder, sig=SIG, now=NOW)[0] == cause.PARK_ATTEMPTS_DAY
    assert parked.owner_hold_detail(WORKED, {}, "p", "t", None, folder=folder, sig=SIG, now=NOW, continuing="room0-xxxx")[0] == "", "its own heir or fix round"


def test_a_dry_run_writes_no_state(autodispatch, tmp_path, monkeypatch):
    rooms = [{"_cid": "aaaaaaaa-1", "task": "t", "project": "demo-proj", "created": "2026-10-14T10:00:00Z"}]
    ad = _ad(autodispatch, tmp_path, monkeypatch, rooms=rooms)
    monkeypatch.setattr(ad, "room_lanes_collapse", lambda: True)
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, task, row: "2026-10-15T10:00Z")
    ad._DRY["on"] = True
    marks = {"t": {"cid": "aaaaaaaa-1", "at": time.time() - 90 * 3600, "kind": "empty", "paused_s": 0.0, "lane": "code"}}
    ok, why, _category = ad.judge_task("demo-proj", dict(ROW), {"marks": marks, "judged": {}}, {}, {})
    assert not ok and "parked for the owner (empty)" in why, "the verdict is read and said"
    assert os.listdir(str(tmp_path / "goals")) == [], "no park, no brief-hash baseline, no first-seen date"


def test_the_breaker_exemption_is_per_room_not_per_judged_task(autodispatch, tmp_path, monkeypatch):
    ad = autodispatch
    ad.ROOM_AUDIT = str(tmp_path / "room-audit.json")
    (tmp_path / "room-audit.json").write_text(json.dumps({"retries": {"aaaaaaaa": 1, "bbbbbbbb": 2},
                                                          "judged": {"t": {"cid": "bbbbbbbb-0", "kind": "empty", "next": "owner"}}}), encoding="utf-8")
    assert ad.retried_empties() == {"aaaaaaaa", "bbbbbbbb"}


def test_the_store_code_refuses_a_live_folder_under_pytest(monkeypatch):
    with pytest.raises(PermissionError):
        editsig.update_store("/opt/stacks/studio-bridge/data/run-snapshots", editsig.SIGS_FILE, lambda store: True)
    monkeypatch.setenv("RIG_STORES_ANYWHERE", "1")
    # lifted on purpose: it would try to write the live path, so only the guard itself is checked, not a write
    editsig._refuse_live_under_test("/opt/stacks/studio-bridge/data/run-snapshots/x.json")


# ---------------------------------------------------------------------------------------------------- second verification

def test_a_fix_round_that_will_never_start_does_not_hold_the_task(autodispatch, tmp_path, monkeypatch):
    rooms = [{"_cid": "aaaaaaaa-1", "task": "t", "project": "demo-proj", "created": "2026-10-14T10:00:00Z", "check_cmd": "pytest t", "check_green": False}]
    ad = _ad(autodispatch, tmp_path, monkeypatch, rooms=rooms)
    monkeypatch.setattr(ad, "room_ended_badly", lambda project, row: (False, ""))
    monkeypatch.setattr(ad, "cleared_on_of", lambda project, task, row: "")
    monkeypatch.setattr(ad, "recommended_attempts", lambda: {"t": "bbbbbbbb-2"})          # the panel recommends ANOTHER attempt: this room's round is skipped
    monkeypatch.setattr(ad._admission, "task_done_refusal", lambda *a, **k: "")
    judged = {"t": {"cid": "aaaaaaaa-1", "kind": "committed"}}
    assert ad.same_task_cooloff("demo-proj", "t", 2.0, {}, judged) == "", "a hold on a round that never starts is a dead hold"
    ad._RUN_READ.clear()
    monkeypatch.setattr(ad, "recommended_attempts", lambda: {"t": "aaaaaaaa-1"})
    assert ad.same_task_cooloff("demo-proj", "t", 2.0, {}, judged) == cooloff.FIX_FIRST
    red = {"outcome": "done", "check_cmd": "pytest t", "check_green": False}
    assert cooloff.cooloff_hold(red, 2.0, fix_startable=False) == "" and cooloff.cooloff_hold(red, 2.0) == cooloff.FIX_FIRST


def test_a_dropped_mark_is_recorded_so_the_main_loop_does_not_make_it_again(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    m.save = lambda data: None
    known = {"told": {"t": {"cid": "abcdef12-0", "at": 5, "kind": "unknown"}}}
    m.drop_mark(known, "t", "superseded", "no goal record")
    assert known["cleared"] == {"t": "abcdef12"} and "t" not in known["told"]


def test_the_look_pending_clock_runs_from_the_last_agent_step_not_from_a_tag_write(autodispatch, tmp_path, monkeypatch):
    ad = _ad(autodispatch, tmp_path, monkeypatch)
    def stamp(seconds):
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - seconds)) + "Z"
    old_step = time.time() - cause.LOOK_GRACE_S - 600                       # the agent stopped long ago ...
    row = dict(ROW, room={"cid": "eeeeeeee", "status": "finished", "updated": stamp(30), "last_step": old_step})     # ... but a tag write just bumped `updated`
    assert ad.judge_task("demo-proj", dict(row), {"marks": {}, "judged": {}}, {}, {})[0] is True
    fresh = dict(ROW, room={"cid": "eeeeeeee", "status": "finished", "updated": stamp(30), "last_step": time.time() - 60})
    assert ad.judge_task("demo-proj", dict(fresh), {"marks": {}, "judged": {}}, {}, {})[0] is False
    nostep = dict(ROW, room={"cid": "eeeeeeee", "status": "finished", "updated": stamp(60), "last_step": None})
    assert ad.judge_task("demo-proj", dict(nostep), {"marks": {}, "judged": {}}, {}, {})[0] is False, "no last_step: `updated` stands"


def test_the_continued_room_is_subtracted_only_when_it_was_counted_under_this_version(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", SIG, now=1)
    for i in range(cause.ATTEMPTS_PER_SIG):
        editsig.note_room(folder, "p", "t")
        roomburn.note(folder, "opened", "room%d-xxxx" % i, "", "p", "t", now=NOW - 90000 + i)       # a day+ ago: the per-day cap is not in play
    assert parked.owner_hold_detail(WORKED, {}, "p", "t", None, folder=folder, sig=SIG, now=NOW)[0] == cause.PARK_ATTEMPTS
    assert parked.owner_hold_detail(WORKED, {}, "p", "t", None, folder=folder, sig=SIG, now=NOW, continuing="room0-xxxx")[0] == "", "counted under this version: subtracted"
    # an owner edit resets the count; the continued room opened BEFORE it is not in the new count, so nothing is subtracted for it
    edited = taskfile.brief_sig(TEXT + "Edited.\n")
    editsig.observe(folder, "p", "t", edited, now=NOW - 50)
    for _ in range(cause.ATTEMPTS_PER_SIG):
        editsig.note_room(folder, "p", "t")
    after = [dict(r, _cid="new%d-xxxx" % i, created=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - 10))) for i, r in enumerate(WORKED)]
    assert parked.owner_hold_detail(after, {}, "p", "t", None, folder=folder, sig=edited, now=NOW, continuing="room0-xxxx")[0] == cause.PARK_ATTEMPTS


def test_record_new_room_looks_at_the_brief_before_it_counts(tmp_path, monkeypatch):
    import rigcore.dispatch as dispatch
    import rigcore.common.config as config
    import rigcore.records as records
    folder = tmp_path / "snaps"
    folder.mkdir()
    monkeypatch.setattr(config, "SNAP_DIR", str(folder))
    monkeypatch.setattr(config, "CANVAS_PROJECT_ROOT", str(tmp_path / "projects"))
    task = tmp_path / "projects" / "demo" / "docs" / "TASKS" / "t1.md"
    task.parent.mkdir(parents=True)
    task.write_text(TEXT, encoding="utf-8")
    monkeypatch.setattr(dispatch, "_tip_in", lambda where, ref="HEAD": "")
    monkeypatch.setattr(records, "update_goal", lambda cid, fn, light=False: None)
    dispatch.record_new_room("room-1", ["demo"], "t1", tree="/tree")
    entry = editsig.read_sig_store(str(folder))["demo/t1"]
    assert entry["rooms"] == 1 and entry["known"] == [SIG], "the entry exists (baseline) BEFORE the room is counted"


def test_the_card_shows_a_marks_kind_only_for_the_newest_room(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    rs.SNAP_DIR = str(snaps)
    rs.PROJECTS_ROOT = str(tmp_path / "projects")
    root = tmp_path / "projects" / "demo" / "docs" / "TASKS"
    root.mkdir(parents=True)
    (root / "t.md").write_text(TEXT, encoding="utf-8")
    (snaps / "newest00-0.goal.json").write_text(json.dumps({"task": "t", "projects": ["demo"], "created": "2026-10-14T12:00:00Z"}), encoding="utf-8")
    audit = {"told": {"t": {"cid": "older000-0", "kind": "unknown"}}}
    rs._stores.room_audit = lambda: audit
    rs._CACHE.clear()
    assert rs.task_cause_fields("demo", "t", "", {})[1]["kind"] == "", "a mark of an older room says nothing of the task now"
    audit["told"]["t"]["cid"] = "newest00-0"
    rs._CACHE.clear()
    assert rs.task_cause_fields("demo", "t", "", {})[1]["kind"] == "unknown"


def test_the_heirs_ref_and_directory_are_quoted_in_the_shell_command(monkeypatch):
    import rigcore.dispatch as dispatch
    sent = []
    monkeypatch.setattr(dispatch._canvas, "oh_post", lambda path, body: sent.append(body["command"]) or {"stdout": ""})
    dispatch._tip_in("/projects/de mo", "task/x; rm -rf /")
    assert sent == ["git -C '/projects/de mo' rev-parse 'task/x; rm -rf /'"]
