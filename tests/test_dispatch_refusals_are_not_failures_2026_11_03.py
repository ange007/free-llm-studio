"""Wasted dispatcher refusals (CT 109 journal, 48 h to 2026-11-03): 13 POSTs in one hour on Nov 01 refused with "the free lane is needed by the fix round(s)
waiting for it" (some logged as "HTTP 409: {...", the code lost), then the failure cool-off made the next ticks refuse again; a POST that timed out after a
ship restarted the panel may have made the room.

  * the panel's own gate (`GET /api/dash/dispatch-gate`) is asked before the POST: a "no place right now" it knows is never sent, and starts no cool-off;
  * a refusal body longer than 400 characters keeps its `code` (it used to be cut before it was parsed, so it read as a fault of the project);
  * a POST that got no answer looks for the room before it counts as a failure (no second room);
  * a real failure (a 5xx, no room after a timeout) still keeps `last_attempt`.
"""
import io
import json
import time

import conftest  # noqa: F401
from test_rigcore_dispatcher import _load


def _http_error(panelio, status, body):
    return panelio.urllib.error.HTTPError("http://panel/api/dash/task", status, "x", {}, io.BytesIO(json.dumps(body).encode("utf-8")))


def test_a_long_refusal_body_keeps_its_code_and_is_no_fault_of_the_project(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    panelio = mods["panelio"]
    body = {"ok": False, "code": "fix_first", "error": "the free lane is needed by the fix round(s) waiting for it (" + ", ".join("room-%02d" % n for n in range(80)) + ")",
            "blocked_by": {"project": "p", "task": "t"}}
    assert len(json.dumps(body)) > 400

    def urlopen(request, timeout=None):
        raise _http_error(panelio, 409, body)
    monkeypatch.setattr(panelio.urllib.request, "urlopen", urlopen)
    ok, reason, status = panelio.dispatch("p", "t", "token")
    assert not ok and status == 409 and reason.code == "fix_first"
    state = {"last_attempt": time.time()}
    assert panelio.apply_dispatch_refusal(state, "p", status, reason)[0] == "occupied"
    assert "last_attempt" not in state and not state.get("project_backoff")


def test_the_panels_gate_refusal_stops_the_post_and_starts_no_cool_off(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    panelio = mods["panelio"]
    monkeypatch.setattr(panelio, "panel_get", lambda path, timeout=90: {"ok": False, "code": "fix_first", "error": "the free lane is needed by the fix round(s) waiting for it (a)"})
    monkeypatch.setattr(panelio, "dispatch", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a refusal the panel already knows was POSTed")))
    state, said, written = {"last_attempt": time.time()}, [], []
    assert panelio.attempt_dispatch(state, "p", "t", "token", lambda s: written.append(dict(s)), said.append) == (False, None, "gate")
    assert "last_attempt" not in state and written and "last_attempt" not in written[-1]
    assert "no place right now (fix_first)" in said[0]


def test_a_gate_that_is_open_or_does_not_answer_leaves_the_post_to_decide(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    panelio = mods["panelio"]
    posted = []
    monkeypatch.setattr(panelio, "dispatch", lambda project, task, token: posted.append(task) or (True, {"ok": True, "cid": "c" * 36}, 200))
    for answer in ({"ok": True}, {"ok": False, "code": "", "error": "names no evidence file path"}):
        monkeypatch.setattr(panelio, "panel_get", lambda path, timeout=90, answer=answer: answer)
        state = {}
        assert panelio.attempt_dispatch(state, "p", "t", "token", lambda s: None, lambda t: None)[0] is True
        assert "last_attempt" in state, "written before the POST"

    def down(path, timeout=90):
        raise OSError("panel down / an older panel with no such route")
    monkeypatch.setattr(panelio, "panel_get", down)
    assert panelio.attempt_dispatch({}, "p", "t", "token", lambda s: None, lambda t: None)[0] is True
    assert posted == ["t", "t", "t"]


def test_the_gate_names_only_the_places_codes(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    panelio = mods["panelio"]
    for code in panelio.OCCUPIED_CODES:
        monkeypatch.setattr(panelio, "panel_get", lambda path, timeout=90, code=code: {"ok": False, "code": code, "error": "x"})
        assert panelio.ask_dispatch_gate("p", "t")[0] == code
    for said in ({"ok": False, "code": "task_done", "error": "x"}, {"ok": True}, [], None):
        monkeypatch.setattr(panelio, "panel_get", lambda path, timeout=90, said=said: said)
        assert panelio.ask_dispatch_gate("p", "t") == ("", "")


def test_a_post_that_timed_out_but_made_the_room_is_a_dispatch_not_a_failure(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    panelio = mods["panelio"]
    cid = "9" * 8 + "-0000-4000-8000-000000000001"
    created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 60))
    rows = [{"cid": "old-room", "task": "t", "project": "p", "created": "2026-10-01T10:00:00Z"},
            {"cid": cid, "task": "t", "project": "p", "created": created},
            {"cid": "other", "task": "t", "project": "q", "created": created}]
    monkeypatch.setattr(panelio, "panel_get", lambda path, timeout=90: {"rows": rows} if "rooms" in path else {"ok": True})
    monkeypatch.setattr(panelio, "dispatch", lambda *a, **k: (False, "timed out", None))
    state, said = {}, []
    ok, answer, status = panelio.attempt_dispatch(state, "p", "t", "token", lambda s: None, said.append)
    assert ok and answer["cid"] == cid and status == 200
    assert "exists: counted as dispatched" in said[0]


def test_a_post_that_timed_out_with_no_room_stays_a_failure_and_keeps_the_cool_off(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    panelio = mods["panelio"]
    rows = [{"cid": "old-room", "task": "t", "project": "p", "created": "2026-10-01T10:00:00Z"}]
    monkeypatch.setattr(panelio, "panel_get", lambda path, timeout=90: {"rows": rows} if "rooms" in path else {"ok": True})
    monkeypatch.setattr(panelio, "dispatch", lambda *a, **k: (False, "timed out", None))
    state = {}
    ok, answer, status = panelio.attempt_dispatch(state, "p", "t", "token", lambda s: None, lambda t: None)
    assert (ok, answer, status) == (False, "timed out", None)
    assert panelio.apply_dispatch_refusal(state, "p", status, answer)[0] == "infra" and "last_attempt" in state, "a real failure keeps its cool-off"
    monkeypatch.setattr(panelio, "panel_get", lambda path, timeout=90: (_ for _ in ()).throw(OSError("rooms not readable")) if "rooms" in path else {"ok": True})
    assert panelio.room_made_since("p", "t", time.time()) == "", "a list that cannot be read finds no room: the failure stands"


def test_a_5xx_and_a_key_failure_still_start_the_cool_off(tmp_path):
    _ad, mods = _load(tmp_path)
    panelio = mods["panelio"]
    state = {"last_attempt": time.time()}
    assert panelio.apply_dispatch_refusal(state, "p", 502, "no key could be minted for this room (POST /key/generate)")[0] == "infra"
    assert "last_attempt" in state


def test_the_panel_side_gate_is_the_guard_the_dispatch_asks(monkeypatch):
    import rigcore.panel.dispatching as dispatching
    asked = []
    monkeypatch.setattr(dispatching._dash_tables, "dash_tasks", lambda: {"p": {"open": [{"id": "t", "recommended_cid": "abcd1234"}]}})

    def guard(project, task, recommended="", owner=False):
        asked.append((project, task, recommended, owner))
        return {"ok": False, "error": "the rig's lanes are full: 4 of 4 are working (a)", "code": "full", "blocked_by": {"cid": "a"}}
    monkeypatch.setattr(dispatching._roomguard, "dispatch_project_guard", guard)
    body, status = dispatching.dispatch_gate("p", "t")
    assert status == 200 and body["ok"] is False and body["code"] == "full" and asked == [("p", "t", "abcd1234", False)]
    monkeypatch.setattr(dispatching._roomguard, "dispatch_project_guard", lambda *a, **k: None)
    assert dispatching.dispatch_gate("p", "unlisted") == ({"ok": True}, 200)
