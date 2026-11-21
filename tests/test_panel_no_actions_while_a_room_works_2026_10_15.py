"""While a room works on a task, the panel offers no action that changes its work, branch, verdict or task file (2026-10-15).

The owner: "On the task page, review actions are available while the room is working. That is not safe. Remove the buttons that make
changes and could break something. Viewing files is fine." One predicate (`rigcore.panel.working.room_active`), one table
(`INVENTORY` and `PANEL_KEY`): the pages draw the buttons off, and every endpoint refuses with a 409 and the same reason, so a stale
page or a direct POST gets nowhere. Stop and abandon (the brake), the answer to the room's own question, and every read stay on. Tier 1.
"""
import http.client
import json
import os
import re
import threading

import pytest

import conftest  # noqa: F401
from rigcore.panel import inbox as ib
from rigcore.panel import taskpage as tp
from rigcore.panel import working as wk

HERE = os.path.dirname(os.path.abspath(__file__))
PANEL = os.path.join(HERE, "..", "devtools-stacks", "review-panel")
CID = "aaaaaaaa-1111-2222-3333-444444444444"
REVIEWER = "bbbbbbbb-1111-2222-3333-444444444444"
OTHER = "cccccccc-1111-2222-3333-444444444444"


def rows(*pairs):
    return [{"cid": cid, "project": "demo", "task": "demo-1", "status": status, **extra} for cid, status, extra in pairs]


# ------------------------------------------------------------------ the one predicate

def test_a_room_is_active_when_it_runs_starts_or_waits_for_a_yes_no():
    assert [wk.room_active({"status": s}) for s in ("running", "starting", "waiting_for_confirmation", "RUNNING")] == [True] * 4
    assert [wk.room_active({"status": s}) for s in ("finished", "paused", "error", "stuck", "idle", "", None)] == [False] * 7
    assert wk.room_active({}) is False and wk.room_active(None) is False


def test_a_fix_round_or_a_review_round_is_a_room_of_the_task():
    fix = rows((CID, "finished", {}), (OTHER, "running", {}))                                 # the heir that runs the fix round
    assert wk.task_working(fix, "demo", "demo-1")
    review = rows((CID, "finished", {}), (REVIEWER, "running", {"review_of": CID, "task": ""}))   # a reviewer with no task tag of its own
    assert wk.working_tasks(review) == {("demo", "demo-1")}, "the reviewer takes its parent's task"
    assert not wk.task_working(rows((CID, "finished", {}), (OTHER, "paused", {})), "demo", "demo-1")
    assert not wk.task_working(fix, "demo", "another-task")
    assert wk.working_room_task(fix, OTHER[:8]) == ("demo", "demo-1")


# ------------------------------------------------------------------ the table is the action inventory

def test_every_action_the_panel_sends_is_in_the_table_and_the_mutating_ones_are_refused():
    mutating = [(p, a) for p, acts in wk.ACTION_INVENTORY.items() for a, kind in acts.items() if kind == wk.KIND_MUTATE]
    assert {"/api/decide", "/api/dash/room", "/api/dash/task", "/api/dash/task-hold", "/api/send"} <= {p for p, _a in mutating}
    for path, action in mutating:
        assert wk.working_refusal(path, action, True) == wk.WORKING_WHY, (path, action)
        assert wk.working_refusal(path, action, False) == ""
    assert wk.working_refusal("/api/decide", "a-new-action-nobody-listed", True) == wk.WORKING_WHY, "unlisted is changing until said otherwise"


def test_stop_and_abandon_the_answers_and_the_reads_stay_on():
    stays = [("/api/dash/room", "stop"), ("/api/dash/room", "abandon"), ("/api/dash/room", "admit"), ("/api/confirm", ""),
             ("/api/ask", ""), ("/api/comment", ""), ("/api/comment/drop", ""), ("/api/viewed", "")]
    for path, action in stays:
        assert wk.working_refusal(path, action, True) == "", (path, action)
    assert wk.working_action_kind("/api/dash/room", "stop") == wk.KIND_BRAKE and wk.working_action_kind("/api/dash/room", "abandon") == wk.KIND_BRAKE


def test_the_decide_endpoint_actions_the_server_accepts_are_all_in_the_table():
    source = open(os.path.join(HERE, "..", "devtools-stacks", "rig-core", "rigcore", "panel", "routes_review.py"), encoding="utf-8").read()     # moved out of do_POST (2026-11-21)
    accepted = re.search(r'if action not in \(([^)]*)\):\n\s+return ctx\._json\(\{"ok": False, "error": "unknown action"\}\)', source).group(1)
    names = set(re.findall(r'"(\w+)"', accepted))
    assert names and names <= set(wk.ACTION_INVENTORY["/api/decide"]), names - set(wk.ACTION_INVENTORY["/api/decide"])
    routes_room = open(os.path.join(HERE, "..", "devtools-stacks", "rig-core", "rigcore", "panel", "routes_room.py"), encoding="utf-8").read()   # moved out of do_POST (2026-11-21)
    room = set(re.findall(r'if action == "(\w+)"', routes_room)) | set(re.findall(r'^    "(\w+)": _act_', routes_room, re.M))
    assert room - {"admit"} <= set(wk.ACTION_INVENTORY["/api/dash/room"]), room - set(wk.ACTION_INVENTORY["/api/dash/room"])


def test_every_key_a_button_sends_is_in_the_table_and_looking_is_the_only_read():
    cards = open(os.path.join(PANEL, "cards.js"), encoding="utf-8").read()
    send = cards[cards.index("const SEND = {"):cards.index("};", cards.index("const SEND = {"))]
    sent = set(re.findall(r"^\s+(\w+): \(?c(?:, el)?(?:, text)?(?:, index)?\)? =>", send, re.M))
    assert {"merge", "fix", "overrule", "scratch", "close", "note", "override", "allow"} <= sent
    assert sent <= set(wk.PANEL_KEY_ACTION), sent - set(wk.PANEL_KEY_ACTION)
    offered = {key for actions in ib.ACTIONS.values() for key, _style, _needs in actions}
    assert offered <= set(wk.PANEL_KEY_ACTION), offered - set(wk.PANEL_KEY_ACTION)
    assert {k for k in wk.PANEL_KEY_ACTION if wk.working_key_kind(k) == wk.KIND_READ} == {"open"}
    assert {k for k in wk.PANEL_KEY_ACTION if wk.working_key_kind(k) == wk.KIND_BRAKE} == {"stop", "abandon"}
    assert {k for k in wk.PANEL_KEY_ACTION if wk.working_key_kind(k) == wk.KIND_ANSWER} == {"text", "allow", "refuse", "paid_yes", "paid_no"}
    assert wk.working_key_off("fix", True) == "working" and wk.working_key_off("fix", False) is None and wk.working_key_off("open", True) is None


# ------------------------------------------------------------------ the pages draw it off

def _merge_card(working_rooms):
    task = {"id": "demo-1", "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "audit_hold": "", "age": 0.5,
            "room": {"room_id": CID, "status": "finished", "merge_ok": True, "updated": "2026-10-15T10:00:00Z"}}
    out = ib.inbox_answer({"demo": {"open": [task]}}, rooms=[{"cid": CID, "project": "demo", "task": "demo-1", "status": "finished"}] + working_rooms)
    return next(c for c in out["cards"] if c["task"] == "demo-1")


def test_the_inbox_card_of_a_working_task_has_every_changing_action_off_with_the_reason():
    card = _merge_card([{"cid": REVIEWER, "project": "demo", "task": "demo-1", "review_of": CID, "status": "running"}])
    assert card["working"] is True and card["writing"] is False and card["actions"], card
    for action in card["actions"]:
        if action["key"] == "merge":                 # a running reviewer only reads the branch: the merge stays on (2026-10-24)
            assert action["on"] is True and action["off"] is None, action
            continue
        assert (action["on"], action["off"], action["why"]) == (False, "working", wk.WORKING_WHY), action
    assert [a["key"] for a in card["actions"]] == ["merge", "park", "reviewer"]
    held = dict(card, writing=True)                  # a room that can change the branch holds the merge too
    assert all(not a["on"] for a in ib._actions(card["kind"], held, {})), held


def test_the_same_card_without_a_working_room_is_as_it_was():
    card = _merge_card([])
    assert card["working"] is False and [a["key"] for a in card["actions"] if a["on"]] == ["merge", "park", "reviewer"]


def test_an_answer_the_room_waits_for_stays_on_while_it_works():
    ask = {"cid": CID, "question": "Go on?", "options": ["yes", "no"], "multi": False, "default": "", "wait_minutes": 0, "asked_at": 0, "chosen": []}
    out = ib.inbox_answer({}, {CID: ask}, [{"cid": CID, "project": "demo", "task": "demo-1", "status": "running"}])
    card = out["cards"][0]
    assert card["kind"] == "ask" and card["working"] is True and card["ask"]["can_answer"] and card["actions"][0]["on"]


def _page(room_rows, **kw):
    one = room_rows[0]
    row = {"id": "demo-1", "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "audit_hold": "", "age": 0.5, "about": "a", "acceptance": "b",
           "assumptions": ["x"], "room": dict(one, room_id=one["cid"])}
    rooms = [dict(r, room_id=r["cid"], created="2026-10-15T10:00:00Z", branch="task/x") for r in room_rows]
    return tp.task_page("demo", "demo-1", row, rooms, {}, kw.pop("card", {}), **kw)


def test_the_task_page_turns_the_four_decisions_and_the_menu_off_while_a_room_works():
    card = {"actions": ["merge", "fix", "reviewer", "preview", "continue", "abandon"]}
    out = _page(rows((CID, "running", {})), card=card)
    assert out["working"] is True and out["working_why"] == wk.WORKING_WHY
    assert out["review"]["decide"] == {k: {"on": False, "off": "working"} for k in ("merge", "fix", "overrule", "park")}
    menu = out["review"]["card"]
    assert menu["actions"][-1] == "stop" and "abandon" in menu["actions"], "the brake is offered"
    for key in ("merge", "fix", "reviewer", "preview", "buildfix", "continue", "requeue", "scratch", "close", "note", "override"):
        assert menu["off"][key] == "working", key
    for key in ("stop", "abandon", "open", "text", "allow", "refuse"):
        assert key not in menu["off"], key


def test_the_task_page_of_a_resting_task_offers_everything_as_before():
    out = _page(rows((CID, "finished", {})), card={"actions": ["merge", "fix"]})
    assert out["working"] is False and out["working_why"] == "" and out["review"]["card"]["off"] == {}
    assert out["review"]["decide"]["fix"]["on"] is True and out["review"]["card"]["actions"] == ["merge", "fix"]


def test_the_pages_draw_the_reason_in_both_languages_and_never_work_it_out_themselves():
    panel = open(os.path.join(PANEL, "panel.js"), encoding="utf-8").read()
    assert 'off_working: "a room is working on this task"' in panel and re.search(r'off_working: "[^"]*[\u0400-\u04ff][^"]*"', panel)
    task = open(os.path.join(PANEL, "pages", "task.html"), encoding="utf-8").read()
    for key in ("split", "scratch", "close", "clear"):
        assert ("data-h=%s\" + offWorking(P.working)" % key) in task, key
    assert "data-assume=\" + i + \"\" + offWorking(P.working)" in task
    dash = open(os.path.join(PANEL, "pages", "dash.html"), encoding="utf-8").read()
    for key in ("run", "del", "continue", "requeue"):
        assert "data-%s='\" + r.cid + \"'\" + offWorking(r.working)" % key in dash, key
    for stays in ("data-stop='\" + r.cid + \"'>", "data-abandon='\" + r.cid + \"'>"):
        assert stays in dash, "the brake has no condition"
    review = open(os.path.join(PANEL, "review.js"), encoding="utf-8").read()
    assert 'd[k].off === "working"' in review and 'offWorking((c.off || {})[a] === "working")' in review
    assert "if(((rv().card || {}).off || {})[key]) return;" in review, "a stale menu sends nothing"


# ------------------------------------------------------------------ every endpoint refuses

@pytest.fixture
def live_server(review_server):
    from http.server import ThreadingHTTPServer
    rs = review_server
    os.makedirs(rs.REVIEW_DIR, exist_ok=True)
    rs.rooms_present = lambda: True
    rs.task_by_cid = lambda cid: {"cid": cid, "branch": "task/x", "title": "demo-1"}
    server = ThreadingHTTPServer(("127.0.0.1", 0), rs.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, rs
    finally:
        server.shutdown()
        thread.join(timeout=5)


def _post(server, path, payload, token):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    conn.request("POST", path, body=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json", "X-Panel-Token": token})
    resp = conn.getresponse()
    data = json.loads(resp.read().decode("utf-8"))
    conn.close()
    return resp.status, data


def _canvas(statuses):
    items = [{"id": cid, "execution_status": status, "title": "demo-1", "tags": {"project": "demo", "task": "demo-1"}} for cid, status in statuses]

    def canvas(path, timeout=60):
        if path.startswith("/api/conversations/search"):
            return {"items": items}
        return next((i for i in items if path.endswith(i["id"])), {})
    return canvas


def _requests(path, action):
    """The body each endpoint takes for this action."""
    base = {"cid": CID, "project": "demo", "task": "demo-1"}
    return dict(base, action=action) if action else dict(base, note="x", accept=True, choice=[0])


def test_every_changing_endpoint_answers_409_working_for_a_task_a_room_works_on(live_server):
    server, rs = live_server
    rs.canvas = _canvas([(CID, "finished"), (OTHER, "running")])
    token = rs.panel_token()
    walked = []
    for path, actions in wk.ACTION_INVENTORY.items():
        for action, kind in actions.items():
            if kind not in (wk.KIND_MUTATE, wk.KIND_LAND):           # a running task room (it can change the branch) holds the merge too
                continue
            status, body = _post(server, path, _requests(path, action), token)
            walked.append((path, action))
            assert (status, body.get("ok"), body.get("code"), body.get("error")) == (409, False, "working", wk.WORKING_WHY), (path, action, status, body)
    assert ("/api/decide", "fix") in walked and ("/api/dash/room", "delete") in walked and ("/api/dash/task", "dispatch") in walked
    assert ("/api/dash/task-hold", "close") in walked and ("/api/send", "") in walked and len(walked) >= 20


def test_a_review_round_in_progress_refuses_too_and_the_refusal_is_logged(live_server):
    server, rs = live_server
    items = [{"id": CID, "execution_status": "finished", "title": "demo-1", "tags": {"project": "demo", "task": "demo-1"}},
             {"id": REVIEWER, "execution_status": "running", "title": "review", "tags": {"reviewof": CID}}]
    rs.canvas = lambda path, timeout=60: {"items": items} if path.startswith("/api/conversations/search") else items[0]
    noted = []
    rs.note_action = lambda *a, **k: noted.append(a)
    status, body = _post(server, "/api/decide", {"cid": CID, "action": "fix"}, rs.panel_token())
    assert (status, body["code"]) == (409, "working") and any("REFUSED" in str(a[0]) for a in noted)
    # the reviewer only reads the branch: the merge is not refused as `working` (2026-10-24, def453d8 held 549ef54e's merge)
    assert rs.working_refusal("/api/decide", "merge", cid=CID) is None


def test_the_brake_and_the_reads_are_not_refused_for_a_working_task(live_server):
    server, rs = live_server
    rs.canvas = _canvas([(CID, "running")])
    for path, actions in wk.ACTION_INVENTORY.items():
        for action, kind in actions.items():
            if kind not in (wk.KIND_MUTATE, wk.KIND_LAND):
                assert rs.working_refusal(path, action, "demo", "demo-1", CID) is None, (path, action)


def test_nothing_is_refused_when_no_room_works_or_the_canvas_cannot_say(live_server):
    server, rs = live_server
    rs.canvas = _canvas([(CID, "finished"), (OTHER, "paused")])
    assert rs.working_refusal("/api/dash/task", "dispatch", "demo", "demo-1") is None
    assert rs.working_refusal("/api/decide", "merge", cid=CID) is None

    def down(path, timeout=60):
        raise OSError("canvas down")
    rs.canvas = down
    assert rs.working_refusal("/api/dash/task", "dispatch", "demo", "demo-1") is None


def test_the_dash_rooms_rows_carry_working_for_the_pages():
    source = open(os.path.join(HERE, "..", "devtools-stacks", "rig-core", "rigcore", "panel", "dash_rooms.py"), encoding="utf-8").read()
    assert 'row["working"] = (row["project"], row["task"]) in busy' in source


def test_the_paid_consent_buttons_are_answers_and_stay_on_while_a_room_works():
    for action in ("paid_yes", "paid_no"):
        assert wk.working_action_kind("/api/decide", action) == wk.KIND_ANSWER
        assert wk.working_refusal("/api/decide", action, True) == ""
        assert wk.working_key_off(action, True) is None
    assert not [a for a in ("paid_yes", "paid_no") if a in {x for p, x in [(p, a) for p, acts in wk.ACTION_INVENTORY.items()
                                                                          for a, k in acts.items() if k == wk.KIND_MUTATE]}]
