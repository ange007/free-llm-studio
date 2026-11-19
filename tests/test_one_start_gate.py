"""One start gate: every path that starts or RESUMES a room asks `rigcore.common.places.admit`.

2026-10-04, 22:20: rig-autodispatch printed "lanes in use: 7 of 2" with `rooms.max_running` = 2. A lane hold had parked
the rooms; when the lane came back canvas-lane-follow's `run` (through the panel) and the bridge's resumes put them all
back to work in one second, none of them asking anyone. Two of the seven (fd00053d and 96a5463c) worked the same task,
pie-js-24-s15-add-image-object. Everything below runs the real rule; only the canvas listing and the settings are stubbed.
"""
import http.client
import json
import os
import re
import threading

import pytest

import conftest


def _places():
    from rigcore.common import places
    return places


def _conv(cid, project, task, status="running", **tags):
    return {"id": cid, "execution_status": status, "updated_at": "2026-10-04T19:00:00Z",
            "tags": dict({"project": project, "projects": project, "task": task}, **tags)}


# The seven rooms of 22:20, as the canvas listed them once the hold had parked them (all `error`).
SEVEN = [
    _conv("b76e8411-0000", "components/poster-gen", "poster-gen-01-warnings-in-the-png", "error"),
    _conv("d26bb8f8-0000", "vicus", "vicus-e2e-60-twenty-eight-red", "error"),
    _conv("d243f1b4-0000", "components/pie-js", "pie-js-24-s13-strokes-become-objects", "error"),
    _conv("96a5463c-0000", "components/pie-js", "pie-js-24-s15-add-image-object", "error"),
    _conv("fd00053d-0000", "components/pie-js", "pie-js-24-s15-add-image-object", "error"),
    _conv("dd910a25-0000", "components/pie-js", "pie-js-24-s18-crisp-rendering", "error"),
    _conv("88ab4049-0000", "libs/@foundation", "foundation-test-14-app-widgets", "error"),
]
PIE_JS_PARALLEL = {"components/pie-js": {"parallel_rooms": 3, "parallel_safe": True}}


@pytest.fixture
def gate(tmp_path, monkeypatch):
    """The real `rigcore.admission`, its canvas listing and settings stubbed. `world["rooms"]` is the listing."""
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.admission as admission
    world = {"rooms": [], "policy": {}, "max": 2, "reviewers": True}
    monkeypatch.setattr(admission._canvas, "conversations", lambda limit=10: [dict(r) for r in world["rooms"]])
    monkeypatch.setattr(admission._canvas, "oh_get", lambda path, **kw: next(
        dict(r) for r in world["rooms"] if r["id"] == path.rsplit("/", 1)[-1]))
    monkeypatch.setattr(admission._records, "project_policy_all", lambda: world["policy"])
    monkeypatch.setattr(admission._records, "recall_goal", lambda cid: {})
    monkeypatch.setattr(admission._canvas, "room_step", lambda cid, created="": None)    # age unknown: a silent room holds
    monkeypatch.setattr(admission._settings, "get", lambda key, project=None: {
        "rooms.max_running": world["max"], "rooms.count_reviewers": world["reviewers"]}[key])
    admission._GRANTS.clear()
    return admission, world


# ------------------------------------------------------------------------------------------ the rule itself

def _row(cid, task="", project="p", status="running", reviewer=False):
    p = _places()
    return p.room_row({"id": cid, "execution_status": status,
                       "tags": {"project": project, "task": task, "reviewof": "x" if reviewer else ""}})


def test_a_start_is_refused_when_the_lanes_are_full_and_allowed_under_the_limit():
    p = _places()
    rooms = [_row("a", "t1", "p1"), _row("b", "t2", "p2")]
    assert p.admit(rooms, ["p3"], "t3", {}, 2)["code"] == "full"
    assert p.admit(rooms, ["p3"], "t3", {}, 3) is None
    assert p.admit(rooms[:1], ["p3"], "t3", {}, 2) is None


def test_only_a_room_spending_a_lane_counts_toward_the_lanes():
    p = _places()
    rooms = [_row("a", "t1", "p1", "paused"), _row("b", "t2", "p2", "waiting_for_confirmation"),
             _row("c", "t3", "p3", "finished")]
    assert p.lanes_of(rooms) == []
    assert p.admit(rooms, ["p9"], "t9", {}, 1) is None


def test_a_continuation_takes_over_the_lane_of_the_room_it_replaces():
    """A heir or a fix round of a RUNNING room is net zero; one of a room that holds nothing needs a free lane."""
    p = _places()
    running = [_row("pred", "t1", "p1"), _row("other", "t2", "p2")]
    assert p.admit(running, ["p1"], "t1", {}, 2, replaces="pred") is None
    parked = [_row("pred", "t1", "p1", "finished"), _row("a", "t2", "p2"), _row("b", "t3", "p3")]
    assert p.admit(parked, ["p1"], "t1", {}, 2, replaces="pred")["code"] == "full"
    assert p.admit(parked, ["p1"], "t1", {}, 3, replaces="pred") is None


def test_a_second_room_on_a_held_task_is_refused_unless_the_owner_asks():
    p = _places()
    rooms = [_row("fd00053d", "s15", "pie")]
    policy = {"pie": {"parallel_rooms": 3, "parallel_safe": True}}
    refusal = p.admit(rooms, ["pie"], "s15", policy, 4)
    assert refusal["code"] == "on_it" and p.named(refusal) == "fd00053d"
    assert p.admit(rooms, ["pie"], "s15", policy, 4, owner=True) is None
    assert p.admit(rooms, ["pie"], "s18", policy, 4) is None                      # another task is fine
    assert p.admit(rooms, ["pie"], "s15", policy, 4, replaces="fd00053d") is None  # its own continuation is fine


def test_the_project_limit_still_applies_beside_the_lanes():
    p = _places()
    rooms = [_row("a", "t1", "libs")]
    assert p.admit(rooms, ["libs"], "t2", {}, 4)["code"] == "limit"
    assert p.admit(rooms, ["libs"], "t2", {"libs": {"parallel_rooms": 2}}, 4)["code"] == "unsafe"
    assert p.admit(rooms, ["libs"], "t2", {"libs": {"parallel_rooms": 2, "parallel_safe": True}}, 4) is None


def test_reviewers_count_toward_the_lanes_unless_the_owner_says_not():
    p = _places()
    rooms = [_row("w", "t1", "p1"), _row("r", "", "p2", reviewer=True)]
    assert p.admit(rooms, ["p3"], "t3", {}, 2, count_reviewers=True)["code"] == "full"
    assert p.admit(rooms, ["p3"], "t3", {}, 2, count_reviewers=False) is None
    # a reviewer that wants to start: refused when full and counted, always allowed when not counted
    full = [_row("a", "t1", "p1"), _row("b", "t2", "p2")]
    assert p.admit(full, ["p3"], "", {}, 2, count_reviewers=True, reviewer=True)["code"] == "full"
    assert p.admit(full, ["p3"], "", {}, 2, count_reviewers=False, reviewer=True) is None
    # and a reviewer holds no project place
    assert p.admit([_row("a", "t1", "libs")], ["libs"], "", {}, 4, reviewer=True) is None


def test_the_reviewer_rule_is_a_registry_setting_default_true():
    from rigcore.common import settings
    item = settings.BY_KEY["rooms.count_reviewers"]
    assert item.kind == "bool" and item.default is True and item.group == "work" and item.uk and item.en
    assert settings.check(item, False) == (True, False)


# ------------------------------------------------------------------------------------------ the replay: 7 of 2

def test_replay_seven_parked_rooms_come_back_two_at_a_time(gate):
    """The 22:20 incident: the lane returns and every parked room is resumed in one burst. The canvas still lists them as
    `error` for seconds (a resume shows later), so the gate must remember what it just let in."""
    admission, world = gate
    world["rooms"], world["policy"], world["max"] = [dict(r) for r in SEVEN], dict(PIE_JS_PARALLEL), 2
    answers = {r["id"][:8]: admission.may_resume(r["id"]) for r in SEVEN}
    admitted = [cid for cid, (ok, _why) in answers.items() if ok]
    assert admitted == ["b76e8411", "d26bb8f8"], answers
    assert all("лейни зайняті" in why for cid, (ok, why) in answers.items() if not ok)
    # the printed count is the same function's: if they ARE listed as running, that is two lanes, not seven
    running = [dict(r, execution_status="running") for r in SEVEN if r["id"][:8] in admitted]
    assert len(_places().lanes_of([_places().room_row(c) for c in running])) == 2


def test_replay_the_two_rooms_on_one_task_never_run_together(gate):
    """fd00053d and 96a5463c, one task: even with free lanes and a parallel-safe project the second is refused."""
    admission, world = gate
    world["rooms"], world["policy"], world["max"] = [dict(r) for r in SEVEN], dict(PIE_JS_PARALLEL), 4
    assert admission.may_resume("96a5463c-0000")[0] is True
    ok, why = admission.may_resume("fd00053d-0000")
    assert ok is False and "96a5463c" in why and "вже працює над цією задачею" in why
    # the owner can ask for it explicitly
    assert admission.may_resume("fd00053d-0000", owner=True)[0] is True


def test_rooms_already_running_are_not_touched_by_a_lower_limit(gate):
    admission, world = gate
    world["rooms"] = [dict(r, execution_status="running") for r in SEVEN]
    world["policy"], world["max"] = dict(PIE_JS_PARALLEL), 2
    assert admission.may_resume("fd00053d-0000") == (True, "")           # already running: nothing to start
    assert admission.may_start(["vicus"], "a-new-task")[0] is False      # but nothing new gets in


def test_the_stale_changes_sweep_does_not_revive_a_second_room_on_a_held_task(gate):
    """19:13: the sweep started a fix round on 3420c6ab (an older attempt of s15) while 96a5463c held the task."""
    admission, world = gate
    world["rooms"] = [_conv("96a5463c-0000", "components/pie-js", "s15", "running"),
                      _conv("3420c6ab-0000", "components/pie-js", "s15", "finished")]
    world["policy"], world["max"] = dict(PIE_JS_PARALLEL), 4
    ok, why = admission.may_start(["components/pie-js"], "s15", replaces="3420c6ab-0000", grant=False)
    assert ok is False and "96a5463c" in why


def test_a_burst_of_distinct_starts_is_counted_before_the_canvas_shows_them(gate):
    admission, world = gate
    world["max"] = 2
    answers = [admission.may_start(["p%d" % n], "task-%d" % n)[0] for n in range(4)]
    assert answers == [True, True, False, False]
    # the same task asking again (its fix round after its own approval) is not counted against itself
    assert admission.may_start(["p0"], "task-0", replaces="x")[0] is True


def test_a_listing_that_cannot_be_read_is_busy_not_free(gate, monkeypatch):
    admission, _world = gate

    def broken(limit=10):
        raise RuntimeError("canvas down")
    monkeypatch.setattr(admission._canvas, "conversations", broken)
    assert admission.may_start(["p"], "t")[0] is False


# ------------------------------------------------------------------------------------------ every path asks

def test_a_new_room_a_heir_and_a_reviewer_all_ask_and_only_a_task_is_queued(gate, monkeypatch):
    admission, _world = gate
    import rigcore.dispatch as dispatch
    asked, queued = [], []
    monkeypatch.setattr(admission, "may_start", lambda projects, task, **kw: asked.append((task, kw)) or (False, "full"))
    monkeypatch.setattr(dispatch, "queue_task", lambda text, title, projects, tier, why, **kw: queued.append(why))
    monkeypatch.setattr(dispatch._records, "recall_goal", lambda cid: {"task": "t-pred"})
    assert dispatch.start_conversation("x", "a task", projects=["p"], needs_claim=False) is None                 # Telegram /new, /next
    assert dispatch.start_conversation("x", "heir", projects=["p"], inherit_from="pred", needs_claim=False) is None
    assert dispatch.start_conversation("x", "review", projects=["p"], reviewer=True, needs_claim=False) is None
    assert queued == ["full"], "only a task is queued; a heir or a reviewer would be queued as a bogus task"
    assert asked[1][0] == "t-pred" and {k: v for k, v in asked[1][1].items() if k != "cid"} == {"replaces": "pred", "reviewer": False, "owner": False, "lane": "", "budget_task": "t-pred", "serves": "pred"} and asked[1][1]["cid"]
    assert asked[2][1]["reviewer"] is True


def test_a_resume_asks_and_is_refused_by_the_one_gate(monkeypatch, tmp_path):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.room as room
    calls = []
    monkeypatch.setattr(room._admission, "may_resume", lambda cid, **kw: (False, "лейни зайняті"))
    monkeypatch.setattr(room._canvas, "agent_control", lambda cid, action: calls.append(action))
    with pytest.raises(room.NoPlace):
        room.resume_or_push("cid-1")                                       # lane retry, error-hold retry, recovery
    assert calls == []
    room.resume_or_push("cid-1", restore=True)                             # undoing our own pause: not asked again
    assert calls == ["resume"]


def test_a_plain_message_to_a_stopped_room_is_a_resume_but_an_answer_is_not(monkeypatch, tmp_path):
    """Telegram's `/task` is `inject`: `run: true` wakes a stopped room."""
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.room as room
    sent = []
    monkeypatch.setattr(room._admission, "may_resume", lambda cid, **kw: (False, "лейни зайняті"))
    monkeypatch.setattr(room._canvas, "send_message", lambda cid, text: sent.append(text))
    monkeypatch.setattr(room, "spoke_recently", lambda *a, **k: False)
    assert room.inject("k", "cid-1", "hi") is False and sent == []
    answered = []
    assert room.inject("k", "cid-1", "yes", via=lambda cid, text: answered.append(text) or True) is True
    assert answered == ["yes"]


def test_a_fix_round_and_a_heir_name_the_room_they_continue(monkeypatch, tmp_path):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.review.fixround as fixround
    seen = []
    monkeypatch.setattr(fixround._admission, "may_start",
                        lambda projects, task, **kw: seen.append((list(projects), task, kw)) or (True, ""))
    assert fixround.has_place("parent-1", {"projects": ["libs/@foundation"], "task": "foundation-test-14"}) is True
    assert seen == [(["libs/@foundation"], "foundation-test-14", {"replaces": "parent-1"})]


def test_a_hand_over_is_not_forced_and_its_resumes_are_not_asked_twice(monkeypatch, tmp_path):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.handover as handover
    calls = []
    monkeypatch.setattr(handover._room, "resume_or_push", lambda cid, restore=False: calls.append(restore))
    handover._resume_quietly("heir")
    assert calls == [True]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    core = os.path.join(root, "devtools-stacks", "rig-core", "rigcore")
    for rel in ("handover.py", "review/start.py", "review/fixround.py", "review/redgate.py", "review/escalate.py", "merge/conflicts.py", "dispatch.py"):
        text = open(os.path.join(core, rel), encoding="utf-8").read()
        assert "force=True" not in text, "%s starts a room past the gate" % rel
    assert "reviewer=True" in open(os.path.join(core, "review", "start.py"), encoding="utf-8").read()
    assert "reviewer=True" in open(os.path.join(core, "merge", "conflicts.py"), encoding="utf-8").read()


def test_the_bridge_and_goal_watch_ask_on_every_resume_they_make():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    bridge = open(os.path.join(root, "devtools-stacks", "studio-bridge", "bridge.py"), encoding="utf-8").read()
    watch = open(os.path.join(root, "devtools-stacks", "studio-bridge", "goal-watch.py"), encoding="utf-8").read()
    # /resume, the resume button, retry (twice), the goal redrive and a delivered fix round
    assert len(re.findall(r"\bmay_resume\(", bridge + conftest.rigcore_sources())) >= 6
    assert "b.may_resume(cid)" in watch and "b.may_start(task.get(\"projects\")" in watch
    for text in (bridge, watch):
        assert "slot_free" not in text and "project_place" not in text


def test_no_second_count_of_the_lanes_or_the_limit_survives():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    stacks = os.path.join(root, "devtools-stacks")
    for rel in ("host-scripts/rig-autodispatch", "host-scripts/review-server"):
        text = conftest.read_source(os.path.join(stacks, rel))
        assert "_places.admit(" in text and "_places.verdict(" not in text, rel
    ad = open(os.path.join(stacks, "host-scripts", "rig-autodispatch"), encoding="utf-8").read()
    assert "active >= max_active" not in ad and "_places.lanes_of(" in ad
    core = os.path.join(stacks, "rig-core", "rigcore")
    for base, _dirs, files in os.walk(core):
        for name in files:
            if name.endswith(".py"):
                assert "def slot_free" not in open(os.path.join(base, name), encoding="utf-8").read()


# ------------------------------------------------------------------------------------------ the panel's run / continue

@pytest.fixture
def panel(review_server, monkeypatch):
    from http.server import ThreadingHTTPServer
    rs = review_server
    rs.rooms_present = lambda: True
    world = {"items": [], "settings": {"rooms.max_running": 2, "rooms.count_reviewers": True}}

    def canvas(path, timeout=60):
        if "/search" in path:
            return {"items": [dict(r) for r in world["items"]]}
        cid = path.rsplit("/", 1)[-1]
        return next(dict(r) for r in world["items"] if r["id"] == cid)
    rs.canvas = canvas
    monkeypatch.setattr(rs.rig_settings, "get", lambda key, project=None: world["settings"][key])
    monkeypatch.setattr(rs.rig_settings, "projects", lambda: dict(PIE_JS_PARALLEL))
    server = ThreadingHTTPServer(("127.0.0.1", 0), rs.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, rs, world
    finally:
        server.shutdown()
        thread.join(timeout=5)


def _post(server, payload, token, ua="rig-autodispatch/1"):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    conn.request("POST", "/api/dash/room", body=json.dumps(payload).encode("utf-8"),
                 headers={"Content-Type": "application/json", "X-Panel-Token": token, "User-Agent": ua})
    resp = conn.getresponse()
    data = json.loads(resp.read().decode("utf-8"))
    conn.close()
    return resp.status, data


def test_the_panels_run_and_continue_are_refused_to_the_rigs_timers_when_the_lanes_are_full(panel):
    """The rig's own timers still hear "full"; a person's run or continue is queued instead (tests/tier2/test_owner_starts_queue_2026_10_31.py)."""
    server, rs, world = panel
    token = rs.panel_token()
    world["items"] = ([_conv("aaaaaaaa-0000", "vicus", "t1", "running"), _conv("bbbbbbbb-0000", "libs/@foundation", "t2", "running")]
                      + [dict(r) for r in SEVEN[:1]])
    for action in ("run", "continue", "admit"):
        status, body = _post(server, {"action": action, "cid": "b76e8411-0000"}, token)
        assert status == 409 and body["code"] == "full" and "lanes are full" in body["error"], (action, body)
    status, body = _post(server, {"action": "admit", "cid": "b76e8411-0000"}, token, ua="Mozilla/5.0")
    assert status == 409 and body["code"] == "full", "`admit` only asks: it is never queued"


def test_the_panel_refuses_a_second_room_on_a_task_that_is_held(panel):
    server, rs, world = panel
    token = rs.panel_token()
    world["items"] = [_conv("96a5463c-0000", "components/pie-js", "pie-js-24-s15-add-image-object", "running"),
                      dict(SEVEN[4])]
    status, body = _post(server, {"action": "run", "cid": "fd00053d-0000"}, token)
    # 2026-10-15: a room that works on the task refuses every changing action before the places gate is asked (rigcore.panel.working)
    assert status == 409 and body["code"] == "working" and body["error"] == "a room is working on this task"


def test_the_panel_admits_a_room_when_there_is_a_lane_and_remembers_a_burst(panel):
    server, rs, world = panel
    token = rs.panel_token()
    world["items"] = [dict(r) for r in SEVEN[:3]]
    assert _post(server, {"action": "admit", "cid": "b76e8411-0000"}, token)[0] == 200
    rs._ADMIT_GRANTS["b76e8411-0000"] = rs.time.time() + 60            # what a successful `run` leaves behind
    rs._ADMIT_GRANTS["d26bb8f8-0000"] = rs.time.time() + 60
    status, body = _post(server, {"action": "admit", "cid": "d243f1b4-0000"}, token)
    assert status == 409 and body["code"] == "full", "the canvas still lists the two as `error`; the grants count"
    world["settings"]["rooms.max_running"] = 3
    assert _post(server, {"action": "admit", "cid": "d243f1b4-0000"}, token)[0] == 200


def test_the_dispatch_guard_asks_the_same_gate(panel):
    server, rs, world = panel
    world["items"] = [_conv("aaaaaaaa-0000", "vicus", "t1", "running"), _conv("bbbbbbbb-0000", "libs/@foundation", "t2", "running")]
    refusal = rs.dispatch_project_guard("components/pie-js", "pie-js-new")
    assert refusal and "lanes are full" in refusal["error"] and refusal["blocked_by"]["cid"] == "aaaaaaaa"
