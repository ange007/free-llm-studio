"""Tier 2: `GET /inbox`, `GET /api/inbox`, `POST /api/ask` and `GET /api/answer/result` against the real review-server,
a stub canvas, task files on disk and a scratch bridge state file.

The inbox lists exactly the items whose next actor is the owner (rigcore.panel.states); the number on the badge is the
length of that list (`/api/now` asks the same function). An answer given in the panel is a file the bridge picks up:
the server writes it only for an open question and an option it offered, and refuses everything else without writing.
"""
import json
import os
import time
import urllib.error
import urllib.request

from conftest import add_conversation, get_json, list_project

CID = "aaaaaaaa-1111-2222-3333-444444444444"


def _post(base_url, path, body, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Panel-Token"] = token
    request = urllib.request.Request(base_url + path, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def _iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(epoch)) + ".000000Z"


def _task(tmp_path, project, task_id, front="", body="- [ ] one\n- [ ] two\n"):
    list_project(project)
    root = tmp_path / "projects" / project / "docs" / "TASKS"
    root.mkdir(parents=True, exist_ok=True)
    (root / (task_id + ".md")).write_text("---\nseverity: minor\n%s---\n\n# %s\n\n%s" % (front, task_id, body), encoding="utf-8")


def _bridge_state(rs, tmp_path, cid=CID, options=("Чекати", "Активувати"), multi=False):
    path = tmp_path / "bridge-state.json"
    path.write_text(json.dumps({"bindings": {"-1001:5": {"conversation_id": cid, "ask_open": {
        "msg": 9, "options": list(options), "question": "Активувати тариф одразу?", "multi": multi, "chosen": [],
        "default": options[0], "wait_minutes": 30, "asked_at": time.time() - 600}}}}), encoding="utf-8")
    rs.BRIDGE_STATE = str(path)


def _fixtures(rs, tmp_path):
    _task(tmp_path, "demo", "demo-verdict", body="- [x] one\n- [x] two\n")
    _task(tmp_path, "demo", "demo-split", front="blocked_on: \"wants a split by a person: too big\"\n")
    _task(tmp_path, "demo", "demo-decision", front="kind: decision\n")
    _task(tmp_path, "demo", "demo-asking")
    _task(tmp_path, "demo", "demo-plain")
    now = time.time()
    add_conversation(CID, "running", tags={"task": "demo-asking", "project": "demo"},
                     created_at=_iso(now - 3600), updated_at=_iso(now - 30))
    _bridge_state(rs, tmp_path)


def test_the_inbox_lists_exactly_the_owners_items_and_the_badge_is_its_length(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path)
    status, body = get_json(base_url, "/api/inbox")
    assert status == 200, body
    kinds = {c["task"]: c["kind"] for c in body["cards"]}
    assert kinds == {"demo-asking": "ask", "demo-verdict": "verdict", "demo-split": "split", "demo-decision": "decision"}
    assert "demo-plain" not in kinds, "a queued task is the rig's"
    assert body["count"] == 4 == len(body["cards"]) and body["groups"] == {"ask": 1, "merge": 0, "decide": 3, "gaveup": 0}
    ask = next(c for c in body["cards"] if c["kind"] == "ask")
    assert ask["ask"]["question"] == "Активувати тариф одразу?" and ask["ask"]["options"] == ["Чекати", "Активувати"]
    assert ask["room"] == CID and ask["state"] == "needs"
    _status, now = get_json(base_url, "/api/now")
    assert now["inbox"] == body["count"], "one list, one count"


def test_an_action_that_is_not_built_is_not_offered_and_a_built_one_is_on(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path)
    _task(tmp_path, "demo", "demo-clarify", front="blocked_on: \"needs a person: a vs b\"\n")
    _status, body = get_json(base_url, "/api/inbox")
    split = next(c for c in body["cards"] if c["kind"] == "split")
    assert {a["key"]: a["off"] for a in split["actions"]} == {"resplit": None, "open": None, "whole": None}, "built: the task page's endpoints"
    clarify = next(c for c in body["cards"] if c["kind"] == "contradiction")
    assert {a["key"]: a["off"] for a in clarify["actions"]} == {"open": None}, "the scout's questions are a later slice: no button until then"


def test_an_answer_in_the_panel_leaves_a_file_for_the_bridge_and_only_for_an_open_question(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path)
    status, body = _post(base_url, "/api/ask", {"cid": CID, "choice": [1]}, token)
    assert status == 200 and body["ok"] and body["cid"] == CID and body["pending"]
    written = json.loads(open(os.path.join(rs.REVIEW_DIR, CID + ".ask.json"), encoding="utf-8").read())
    assert written == {"cid": CID, "choice": [1], "id": body["pending"]}
    assert not os.path.exists(os.path.join(rs.REVIEW_DIR, CID + ".ask.json.part"))


def test_an_answer_the_question_did_not_offer_is_refused_and_writes_nothing(review_server_live):
    base_url, token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path)
    for body, why in (({"cid": CID, "choice": [5]}, "no such option"), ({"cid": CID, "choice": [0, 1]}, "one answer"),
                      ({"cid": CID}, "pick an option"), ({"cid": "dddddddd-0000", "choice": [0]}, "no open question")):
        status, answer = _post(base_url, "/api/ask", body, token)
        assert status == 409 and answer["ok"] is False and why in answer["error"], (body, answer)
    assert not os.path.exists(rs.REVIEW_DIR) or not [n for n in os.listdir(rs.REVIEW_DIR) if n.endswith(".ask.json")]


def test_an_answer_needs_the_panel_token_like_every_other_write(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path)
    status, _body = _post(base_url, "/api/ask", {"cid": CID, "choice": [0]})
    assert status == 403
    assert not os.path.exists(os.path.join(rs.REVIEW_DIR, CID + ".ask.json"))


def test_what_the_bridge_did_with_an_answer_is_readable_by_room(review_server_live):
    base_url, _token, rs, _tmp = review_server_live
    os.makedirs(rs.REVIEW_DIR, exist_ok=True)
    assert get_json(base_url, "/api/answer/result?cid=" + CID)[1] == {"ok": True, "result": None}
    with open(os.path.join(rs.REVIEW_DIR, CID + ".decision.result"), "w", encoding="utf-8") as handle:
        json.dump({"cid": CID, "id": "1-abc", "state": "answered", "text": "ok"}, handle)
    assert get_json(base_url, "/api/answer/result?cid=" + CID)[1]["result"]["state"] == "answered"
    assert get_json(base_url, "/api/answer/result?cid=../x")[0] == 400, "a room id and nothing else names a file"


PANEL = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                     "devtools-stacks", "review-panel")


def test_inbox_is_a_page_and_the_old_review_list_is_gone(review_server_live):
    base_url, _token, _rs, _tmp = review_server_live
    with urllib.request.urlopen(base_url + "/inbox", timeout=10) as answer:
        page = answer.read().decode("utf-8")
        assert answer.status == 200
    assert "<title>потребує мене</title>" in page and "/api/inbox" in page
    script = open(os.path.join(PANEL, "panel.js"), encoding="utf-8").read()
    assert '["/inbox", "navInbox"]' in script and 'BADGE_OF = {"/": "live", "/inbox": "inbox", "/proposed": "proposed"}' in script
    assert "filt_needsYou" not in script and "filt_worksAlone" not in script
    with urllib.request.urlopen(base_url + "/review", timeout=10) as answer:       # redirected to the inbox
        assert "<title>потребує мене</title>" in answer.read().decode("utf-8")
    assert not os.path.exists(os.path.join(PANEL, "pages", "review.html")), "the page it replaces is deleted"


# ------------------------------------------------------------------ the 2026-10-04 live review 2

CID2 = "bbbbbbbb-1111-2222-3333-444444444444"
CID3 = "cccccccc-1111-2222-3333-444444444444"


def test_a_finished_room_that_gave_up_is_continued_and_a_running_one_is_refused(review_server_live, monkeypatch):
    """continue was greyed out with 'the room is working now' on rooms that had finished; the endpoint refused them too."""
    base_url, token, rs, tmp_path = review_server_live
    # a resume looks for the room's gateway key (`rekey_before_resume`): no gateway is in this test, and without the stand-in the request dies on the
    # connection refused (see docs/TASKS/proposed/rig-panel-2026-10-27-a-resume-with-the-gateway-down-drops-the-connection.md)
    monkeypatch.setattr(rs.room_keys, "by_room", lambda: {CID2.replace("-", "")[:8]: {}, CID3.replace("-", "")[:8]: {}})
    _task(tmp_path, "demo", "demo-gone")
    now = time.time()
    add_conversation(CID2, "finished", tags={"task": "demo-gone", "project": "demo"}, created_at=_iso(now - 7200), updated_at=_iso(now - 3600))
    add_conversation(CID3, "running", tags={"task": "demo-busy", "project": "other"}, created_at=_iso(now - 600), updated_at=_iso(now - 20))
    os.makedirs(str(tmp_path / "panel-state"), exist_ok=True)
    (tmp_path / "panel-state" / "room-audit.json").write_text(json.dumps({"told": {"demo-gone": {"cid": CID2, "at": now - 3600}}}), encoding="utf-8")
    # One told mark on a finished room no longer makes a given-up card with `ended: empty` (`ending.ended` has no such code any more, and
    # `states.task_state` gives up on empty rooms only past `roomburn.EMPTY_MAX` in a day): the task reads `queued`, a line of `rig`, not a card.
    # What stays is the endpoint's answer.
    _status, body = get_json(base_url, "/api/inbox")
    assert not [c for c in body["cards"] if c["task"] == "demo-gone"], body["cards"]
    assert [r["state"] for r in body["rig"] if r["task"] == "demo-gone"] == ["queued"] and body["gaveup"] == 0
    status, answer = _post(base_url, "/api/dash/room", {"action": "continue", "cid": CID2, "steps": 20}, token)
    assert status == 200 and answer["ok"] is True, answer
    status, answer = _post(base_url, "/api/dash/room", {"action": "continue", "cid": CID3, "steps": 20}, token)
    assert status == 409 and answer["code"] == "working", answer      # a running room is refused (the refusal was worded "not continued" before the working-room check)


def test_a_resume_with_the_gateway_down_is_refused_with_the_reason_not_dropped(review_server_live, monkeypatch):
    """`rekey_before_resume` asked the gateway for the key list unguarded: while the gateway restarted, run/continue closed the connection."""
    base_url, token, rs, tmp_path = review_server_live

    def down():
        raise rs.room_keys.RoomKeyError("GET /key/list: Connection refused")

    monkeypatch.setattr(rs.room_keys, "by_room", down)
    _task(tmp_path, "demo", "demo-down")
    now = time.time()
    add_conversation(CID2, "finished", tags={"task": "demo-down", "project": "demo"}, created_at=_iso(now - 7200), updated_at=_iso(now - 3600))
    for action in ("continue", "run"):
        status, answer = _post(base_url, "/api/dash/room", {"action": action, "cid": CID2, "steps": 20}, token)
        assert status == 409 and answer["code"] == "key" and "gateway is not answering" in answer["error"], (action, status, answer)


def test_a_question_with_no_text_from_a_finished_room_is_closed_and_left_to_the_info_fold(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _task(tmp_path, "demo", "demo-stale")
    now = time.time()
    add_conversation(CID, "finished", tags={"task": "demo-stale", "project": "demo"}, created_at=_iso(now - 3600), updated_at=_iso(now - 1800))
    _bridge_state(rs, tmp_path)
    state = json.loads(open(rs.BRIDGE_STATE, encoding="utf-8").read())
    state["bindings"]["-1001:5"]["ask_open"]["question"] = ""
    open(rs.BRIDGE_STATE, "w", encoding="utf-8").write(json.dumps(state))
    _status, body = get_json(base_url, "/api/inbox")
    assert not [c for c in body["cards"] if c["kind"] == "ask"] and body["groups"]["ask"] == 0
    assert [(i["kind"], i["task"]) for i in body["info"]] == [("ask_stale", "demo-stale")]
    _status, now_answer = get_json(base_url, "/api/now")
    assert now_answer["inbox"] == body["count"] and now_answer["inbox_gaveup"] == body["gaveup"], "the two pages count the same"
    assert now_answer["queue"]["open"] == body["open"], "and split the open tasks the same way"


# ------------------------------------------------------------------ 2026-10-14: no dead cards, no silent answers

def test_a_question_on_a_finished_room_whose_tree_is_gone_cannot_be_answered_and_says_why(review_server_live):
    """The answer was taken, logged and went nowhere: the room's tree was gone, so nothing could resume it."""
    base_url, token, rs, tmp_path = review_server_live
    _task(tmp_path, "demo", "demo-asking")
    now = time.time()
    add_conversation(CID, "finished", tags={"task": "demo-asking", "project": "demo"}, created_at=_iso(now - 3600), updated_at=_iso(now - 1800))
    _bridge_state(rs, tmp_path)
    os.makedirs(os.path.join(rs.PROJECTS_ROOT, ".worktrees"), exist_ok=True)          # the host sees the trees, and this room's is not there
    os.makedirs(rs.SNAP_DIR, exist_ok=True)
    with open(os.path.join(rs.SNAP_DIR, CID + ".goal.json"), "w", encoding="utf-8") as handle:
        json.dump({"worktree": "/workspace/.worktrees/" + CID, "projects": ["demo"], "task": "demo-asking"}, handle)
    _status, body = get_json(base_url, "/api/inbox")
    card = next(c for c in body["cards"] if c["kind"] == "ask")
    assert card["ask"]["can_answer"] is False and card["ask"]["off"] == "no_tree" and "is gone" in card["ask"]["why"]
    assert [a["key"] for a in card["actions"]] == ["close", "newroom"]
    status, answer = _post(base_url, "/api/ask", {"cid": CID, "choice": [0]}, token)
    assert status == 409 and answer["ok"] is False and "is gone" in answer["error"], answer
    assert not os.path.exists(os.path.join(rs.REVIEW_DIR, CID + ".ask.json")), "nothing is left for the bridge"


def test_a_decision_card_offers_note_and_close_and_never_dispatch(review_server_live):
    base_url, _token, rs, tmp_path = review_server_live
    _fixtures(rs, tmp_path)
    _status, body = get_json(base_url, "/api/inbox")
    decision = next(c for c in body["cards"] if c["kind"] == "decision")
    assert [a["key"] for a in decision["actions"]] == ["note", "close"]
