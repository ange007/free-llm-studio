"""Panel batch 5 (2026-10-04), tier 1: the pure rules.

1. a decision shows a lasting state while the rig carries it out (`decisions`, `states` `deciding`, and the four pages that read it);
2. a reviewer room's link resolves to the task it reviews (`roomref`, `taskpage`);
3. the `failing` provider rows with no calls: stale marks and the plan refusal (`provider_state`);
4. the small leftovers of live review 3 (the attempts list, the stuck headline, the reviewer title, plurals, I3);
5. the queue hold line counts places, not rooms (`rig-autodispatch` `project_usable`, `holds`).
"""
import calendar
import json
import os
import re
import time

import conftest
from rigcore.panel import decisions as dc
from rigcore.panel import holds
from rigcore.panel import inbox as ib
from rigcore.panel import now as pn
from rigcore.panel import projects as pj
from rigcore.panel import provider_state as ps
from rigcore.panel import roomref as rr
from rigcore.panel import states as st
from rigcore.panel import taskpage as tp

NOW = calendar.timegm(time.strptime("2026-10-04 12:00:00", "%Y-%m-%d %H:%M:%S"))
CID = "aaaaaaaa-1111-2222-3333-444444444444"
OLD = "bbbbbbbb-1111-2222-3333-444444444444"
REV = "f2f056fd-76d9-4ccb-8956-2a00f8e4a5b3"
PANEL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


# ------------------------------------------------------------------ 1. a decision being carried out

def _decision(tmp_path, cid=CID, action="merge", age=45, ident="1-abc"):
    path = tmp_path / (cid + ".decision.json")
    path.write_text(json.dumps({"cid": cid, "action": action, "id": ident}))
    os.utime(path, (NOW - age, NOW - age))
    return path


def test_a_decision_file_that_is_still_there_is_the_decision_being_carried_out(tmp_path):
    _decision(tmp_path, age=45)
    got = dc.pending(str(tmp_path), CID, NOW)
    assert got == {"id": "1-abc", "action": "merge", "since": NOW - 45, "age_s": 45, "slow": False, "taken": False}
    assert dc.pending(str(tmp_path), OLD, NOW) is None
    assert set(dc.pending_all(str(tmp_path), NOW)) == {CID}


def test_five_minutes_without_an_outcome_is_slow_and_still_pending_never_lost(tmp_path):
    _decision(tmp_path, age=301)
    got = dc.answer(str(tmp_path), CID, NOW)
    assert got["pending"]["slow"] is True and got["pending"]["age_s"] == 301 and got["result"] is None


def test_the_outcome_with_the_same_id_ends_the_wait_and_an_old_one_is_history(tmp_path):
    _decision(tmp_path, age=50, ident="1-abc")
    result = tmp_path / (CID + ".decision.result")
    result.write_text(json.dumps({"id": "1-abc", "state": "merged", "text": "злито: abc1234"}))
    os.utime(result, (NOW - 5, NOW - 5))
    got = dc.answer(str(tmp_path), CID, NOW)
    assert got["pending"] is None and got["result"]["state"] == "merged" and got["result"]["fresh"] is True
    os.utime(result, (NOW - 7 * 3600, NOW - 7 * 3600))
    assert dc.answer(str(tmp_path), CID, NOW)["result"]["fresh"] is False


def _task(**room):
    return {"id": "t-1", "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None, "age": 0.5,
            "room": dict({"room_id": CID, "status": "finished", "merge_ok": True, "updated": "2026-10-04T10:00:00Z"}, **room)}


DECIDING = {"id": "1-abc", "action": "merge", "since": NOW - 45, "age_s": 45, "slow": False, "taken": True}


def test_a_task_being_decided_is_deciding_and_the_rigs_whatever_else_is_true():
    for extra in ({}, {"status": "waiting_for_confirmation"}, {"ask_open": True}, {"review_verdict": "changes"}):
        got = st.task_state(_task(**extra), dict(_task(**extra)["room"], deciding=DECIDING))
        assert (got["state"], got["next_actor"]) == ("deciding", "rig")
        assert got["reason"] == {"code": "deciding", "vars": {"action": "merge", "age_s": 45, "slow": False, "taken": True}}
    merged = st.task_state(_task(merged=True), dict(_task()["room"], merged=True, deciding=DECIDING))
    assert merged["state"] == "merged", "a merged task is merged, whatever file is left behind"


def test_the_four_pages_agree_a_decided_task_is_not_a_card_and_is_deciding_everywhere():
    tasks = {"demo": {"open": [_task()]}}
    before = ib.inbox_answer(tasks, now=NOW)
    assert [c["kind"] for c in before["cards"]] == ["merge"] and before["count"] == 1
    out = ib.inbox_answer(tasks, now=NOW, deciding={CID: DECIDING})
    assert out["cards"] == [] and out["count"] == 0 and out["open"] == {"deciding": 1}
    assert [(r["task"], r["state"]) for r in out["rig"]] == [("t-1", "deciding")]
    projects = pj.projects_answer(tasks, now=NOW, deciding={CID: DECIDING})
    assert projects["projects"][0]["tasks"][0]["state"] == "deciding" and projects["open"] == {"deciding": 1}
    assert "deciding" in projects["order"], "the page lists the state in its own place"
    rooms = [{"cid": CID, "task": "t-1", "project": "demo", "status": "finished", "updated": "2026-10-04T10:00:00Z", "queue": "reasoning"}]
    answer = pn.now_answer({"rooms": lambda: {"rows": rooms}, "tasks": lambda: tasks, "deciding": lambda: {CID: DECIDING},
                            "health": lambda: {"gateway": {"ok": True}, "canvas": {"ok": True}}},
                           "/nonexistent-mirror", "/nonexistent-state", NOW)
    assert [(r["task"], r["state"]) for r in answer["rooms"]] == [("t-1", "deciding")]
    assert answer["inbox"] == 0


def _page(**kw):
    room = {"room_id": CID, "cid": CID, "status": "finished", "created": "2026-10-03T21:00:00Z", "merge_ok": True, "branch": "task/x"}
    kw.setdefault("rooms", [room])
    row = {"id": "demo-1", "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None, "age": 0.5, "room": room}
    return tp.task_page("demo", "demo-1", row, kw.pop("rooms"), {}, {}, **kw)


def test_the_task_page_carries_the_pending_decision_and_every_decision_is_off_while_it_runs():
    plain = _page(current=CID)
    assert plain["state"] == "mergeable" and plain["review"]["decide"]["merge"]["on"] is True and plain["review"]["pending"] is None
    busy = _page(current=CID, deciding=DECIDING)
    assert busy["state"] == "deciding" and busy["next_actor"] == "rig" and busy["next"] is None
    assert busy["review"]["pending"] == DECIDING
    assert {k: v["off"] for k, v in busy["review"]["decide"].items()} == {k: "deciding" for k in tp.DECISIONS}
    assert not any(v["on"] for v in busy["review"]["decide"].values())


# ------------------------------------------------------------------ 2. a reviewer room's link

def _goal_of(goals):
    return lambda cid: goals.get(cid) or {}


def test_a_reviewer_room_resolves_to_the_task_it_reviews_and_says_which_reviewer_it_came_from():
    goals = {CID: {"task": "pie-js-24", "projects": ["components/pie-js"]}, REV: {"review_of": CID}}
    rooms = [{"cid": CID, "task": "pie-js-24", "project": "components/pie-js"},
             {"cid": REV, "task": "рев'ю: pie-js-24", "project": "", "review_of": CID}]
    for asked in (REV, REV[:8], REV[:5].upper()):
        got = rr.resolve(asked, [CID, REV], rooms, _goal_of(goals))
        assert got == {"project": "components/pie-js", "task": "pie-js-24", "cid": CID, "reviewer": REV, "code": ""}, asked
    # the reviewer's own record may be missing: the canvas's row names what it reviews (its first characters are enough)
    got = rr.resolve(REV, [CID, REV], [dict(rooms[0]), dict(rooms[1], review_of=CID[:8])], _goal_of({CID: goals[CID]}))
    assert (got["task"], got["reviewer"], got["code"]) == ("pie-js-24", REV, "")


def test_a_task_room_resolves_to_itself_and_a_unique_prefix_is_enough():
    goals = {CID: {"task": "demo-1", "projects": ["demo"]}}
    got = rr.resolve("aaaaaaaa", [CID], [], _goal_of(goals))
    assert (got["project"], got["task"], got["cid"], got["reviewer"], got["code"]) == ("demo", "demo-1", CID, "", "")
    rows = [{"cid": CID, "task": "demo-1", "project": "demo"}]
    assert rr.resolve("aaaa", [], rows, _goal_of({}))["task"] == "demo-1", "no goal record: the canvas's row"


def test_what_cannot_be_resolved_is_a_code_never_a_sentence():
    goals = {CID: {"task": "demo-1", "projects": ["demo"]}, "aaaa9999-0": {"task": "demo-2", "projects": ["demo"]}}
    cids = [CID, "aaaa9999-0", REV]
    assert rr.resolve("aaaa", cids, [], _goal_of(goals))["code"] == "ambiguous"
    assert rr.resolve("dead", cids, [], _goal_of(goals))["code"] == "unknown"
    assert rr.resolve("not a room", cids, [], _goal_of(goals))["code"] == "bad_ref"
    assert rr.resolve("f2f0", cids, [], _goal_of({REV: {"review_of": "99999999"}}))["code"] == "no_task", "reviews a room nobody knows"
    lone = rr.resolve("f2f0", cids, [{"cid": REV, "task": "рев'ю: x", "project": "", "review_of": ""}], _goal_of({}))
    assert lone["code"] == "no_task" and lone["cid"] == REV


def test_the_page_says_the_reviewer_it_came_from_and_the_attempts_list_agrees_with_current():
    out = _page(current=CID, reviewer=REV)
    assert out["from_reviewer"] == REV[:8] and _page(current=CID)["from_reviewer"] == ""
    rooms = [{"room_id": OLD, "cid": OLD, "status": "finished", "created": "2026-10-03T10:00:00Z"},
             {"room_id": CID, "cid": CID, "status": "finished", "created": "2026-10-03T21:00:00Z"}]
    # 2026-10-31: the page is about the task's current attempt (the row's `recommended_cid`), the room the card names and the door acts on
    assert tp.default_room({"room": rooms[0], "recommended_cid": CID[:8]}, rooms) == CID
    running = rooms + [{"room_id": "cccccccc-0", "cid": "cccccccc-0", "status": "running", "created": "2026-10-03T12:00:00Z"}]
    assert tp.default_room({"room": rooms[0], "recommended_cid": OLD[:8]}, running) == OLD, "a running room that is not the current attempt"
    assert tp.default_room({"room": rooms[0]}, rooms) == OLD, "nothing ranked: the room the row names"
    assert tp.default_room({}, rooms) == CID, "no row room either: the newest attempt"
    assert tp.default_room({"room": {"room_id": OLD}}, [{"room_id": REV, "review_of": CID}]) == OLD, "a reviewer's room is not an attempt"
    shown = _page(rooms=rooms, current=tp.default_room({"room": rooms[1], "recommended_cid": CID[:8]}, rooms))
    assert [a["current"] for a in shown["attempts"]] == [True, False], "newest on top is the current one"


# ------------------------------------------------------------------ 3. failing providers with no calls

def view(**row):
    return ps.provider_view(dict({"state": "failing", "calls": 0, "failed": 0, "key_present": True}, **row), now=NOW)


def test_cloudflare_really_refuses_with_403_and_it_says_so_plainly_not_as_stale():
    got = view(last_error="HTTP 403 - not available on this plan")
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("gaveup", "plan_refused", True)
    assert got["reason"]["vars"]["error"] == "HTTP 403 - not available on this plan"


def test_a_trial_key_spent_for_the_month_is_the_spent_state_and_its_words_stay():
    # it used to read "failing for real"; the allowance is spent until the month turns, which asks nothing of the owner
    got = view(last_error="HTTP 429 - You are using a Trial key, which is limited to 1000 API calls / month.")
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("waiting", "quota_spent_estimated", False)
    assert "Trial key" in got["reason"]["vars"]["error"]


def test_a_failing_mark_with_no_call_behind_it_is_a_probe_not_the_rig_giving_up():
    # measured 2026-10-05: a probe's HTTP 503 with 0 calls sat under "needs you"; providers-state.json carries no time per provider, so the
    # age of the FILE (rewritten every cycle) cannot tell a fresh failure from an old probe - the absence of calls is what can
    got = view(last_error="HTTP 503")
    assert (got["chip"], got["reason"]["code"], got["needs_you"]) == ("waiting", "probe_only", False)
    assert got["reason"]["vars"] == {"error": "HTTP 503"}
    with_calls = view(last_error="HTTP 503", calls=5, failed=5)
    assert with_calls["reason"]["code"] == "failing", "a mark with calls behind it is not about nothing"
    assert view(last_error="HTTP 401")["reason"]["code"] == "failing", "a refused key is the owner's step, probe or not"
    assert view(last_error="HTTP 503", klass="local")["reason"]["code"] == "failing", "a local port is read live, not probed"
    assert view(last_error="no active plan", signin={"state": "no-plan"})["reason"]["code"] == "failing", "a sign-in is read live too"


# ------------------------------------------------------------------ 4. leftovers of live review 3

def _room(cid, status="running", **fields):
    return dict({"cid": cid * 8, "task": "t-" + cid, "project": "demo", "status": status, "updated": "2026-10-04T11:59:30Z",
                 "queue": "reasoning", "model": "m", "kind": "task", "events": 1, "calls": 1}, **fields)


def test_a_reviewer_room_is_named_by_the_task_it_reviews_never_by_the_message_its_title_was():
    rooms = [_room("a", task="pie-js-24-s15"), _room("r", status="stuck", task="--- Рев'ю подивилось цю гілку й просить правок. Це не",
                                                       project="", review_of="aaaaaaaa", kind="review", updated="2026-10-04T04:00:00Z"),
             _room("s", status="stuck", task="# **bold** title", project="", review_of="zzzzzzzz", kind="review", updated="2026-10-04T04:00:00Z")]
    out = pn.now_answer({"rooms": lambda: {"rows": rooms}, "tasks": lambda: {}, "health": lambda: {"gateway": {"ok": True}, "canvas": {"ok": True}}},
                        "/nonexistent-mirror", "/nonexistent-state", NOW)
    named = {r["cid"]: r["task"] for r in out["rooms"]}
    assert named["rrrrrrrr"] == "pie-js-24-s15"
    assert "**" not in named["ssssssss"] and "#" not in named["ssssssss"] and named["ssssssss"].startswith("bold")
    assert all(s["review"] for s in out["weather"]["stuck_rooms"])


def test_the_headline_counts_every_stuck_room_the_fold_counts():
    rooms = [_room("a"), _room("b", status="stuck", updated="2026-10-04T02:00:00Z"), _room("c", status="stuck", updated="2026-10-04T02:00:00Z"),
             _room("d", status="stuck", updated="2026-10-04T02:00:00Z"), _room("e", status="stuck", updated="2026-10-04T02:00:00Z")]
    tasks = {"demo": {"open": [{"id": "t-" + c, "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None,
                                 "room": {"room_id": c * 8, "status": "stuck", "held": True}} for c in "bcde"]}}
    out = pn.now_answer({"rooms": lambda: {"rows": rooms}, "tasks": lambda: tasks, "health": lambda: {"gateway": {"ok": True}, "canvas": {"ok": True}}},
                        "/nonexistent-mirror", "/nonexistent-state", NOW)
    folded = sum(1 for r in out["rooms"] if r["status"] == "stuck" and not r["live"])
    assert out["weather"]["stuck"] >= folded == 4, "a headline that says fewer than its own fold contradicts it"


def test_the_two_counts_of_the_changes_card_are_not_called_the_same_thing():
    words = read(PANEL, "cards.js")
    assert "Кіл автофіксу" not in words and "Fix rounds:" not in words
    assert "вже {rounds} {rounds|раз|рази|разів}" in words or "Їх уже {rounds} {rounds|раз|рази|разів}" in words


def test_the_about_line_is_cut_at_a_word_by_the_pages_not_mid_word_at_the_source():
    source = read(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "review-server")
    assert '[0] if words else "")[:220]' not in source, "pie-js-04's about was cut at 220 characters, mid-word"


def test_every_state_the_rule_can_answer_has_a_chip_a_word_in_both_languages_and_a_list_place():
    css, panel_js = read(PANEL, "panel.css"), read(PANEL, "panel.js")
    for state in st.STATES:
        assert (".st." + state + "{") in css, state
        assert len(re.findall(r"\bst_%s:" % state, panel_js)) == 2, state
        assert ("--st-%s:" % state) in css, state
    assert "deciding" in pj.ORDER


# ------------------------------------------------------------------ 5. the queue hold line

def test_two_rooms_of_one_task_hold_one_place_and_the_line_says_places(autodispatch):
    """vicus on 2026-10-04: a8aba80b and 7d1ab530 are two paused attempts of one task, and the line said 2 of 1."""
    busy = {"vicus": [{"cid": "a8aba80b-1", "branch": "", "workdir": "", "task": "vicus-prod-47-s1"},
                      {"cid": "7d1ab530-2", "branch": "", "workdir": "", "task": "vicus-prod-47-s1"}]}
    ok, why, category = autodispatch.project_usable("vicus", busy, {}, {}, policy={})
    assert (ok, category) == (False, "held") and why == "room(s) a8aba80b working there (limit 1)"
    line = holds.line(autodispatch.hold_code(why), why)
    assert "зайнято місць: 1 при ліміті 1" in line and "працює" not in line, "the line says places, and 1 of 1 is true"


def test_two_places_over_a_limit_of_one_are_really_over_and_the_line_says_so(autodispatch):
    """libs/@foundation: two running rooms on two tasks, limit 1: the limit really is exceeded (a person started the second)."""
    busy = {"libs/@foundation": [{"cid": "b803a76e-1", "branch": "", "workdir": "", "task": "foundation-i18n-15"},
                                 {"cid": "79ddb4f4-2", "branch": "", "workdir": "", "task": "foundation-test-14"}]}
    ok, why, _category = autodispatch.project_usable("libs/@foundation", busy, {}, {}, policy={})
    assert not ok and why == "room(s) b803a76e, 79ddb4f4 working there (limit 1)"
    assert "зайнято місць: 2 при ліміті 1" in holds.line(autodispatch.hold_code(why), why)


def test_a_reviewer_room_has_no_project_so_it_never_holds_a_place():
    rows = [{"cid": REV, "project": "", "status": "running", "task": "рев'ю: x"}]
    assert all(not r["project"] for r in rows), "rig-autodispatch counts `project and status in BUSY_STATES`: no project, no place"
    source = conftest.read_source(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-autodispatch"))
    assert "elif status in _knobs.BUSY_STATES:" in source and "room_projects(room.get(\"project\")" in source
