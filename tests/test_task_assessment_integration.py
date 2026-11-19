"""F1: the Task Assessment integration - the rig-api's `POST /task-assessment` route and the dispatcher's client.

Everything is offline: a fake door (a throwaway ThreadingHTTPServer that records the hop it is given and
answers a scripted status/body) stands in for the gateway's `task-assessment-http`, and the client is driven
against the same fake door. Nothing touches a live gateway or 127.0.0.1:4100.

What is pinned:

  rig-api route (devtools-stacks/litellm/rig-api)
    * the rig-api token gates it: no token or the wrong one is a 401 and the door is NOT called (its bearer
      is read from the gateway's own token file and never reaches the caller)
    * the route's own 16 KiB bound: a 17 000-byte brief is refused at the rig-api (the door is not called);
      a brief over the global MAX_BODY=2048 (2 049 bytes) up to 16 KiB is forwarded - the global cap cannot
      silently truncate a real brief; the global cap still governs every other route
    * the door's answer passes through unmapped (a 200 document, and a stable 429 RATE_LIMITED), and a door
      that does not answer is a 503 ASSESSMENT_UNAVAILABLE (it must never hold the caller)

  the client (rigcore.assessment)
    * the brief is the task's evidence capped at the door's task bound, the Outcome section stripped
    * `route_config` refuses a token another user can read, and derives the URL from the spend route's file
    * `enabled()` is `off` by default (I10)
    * one assessment per brief signature: an unchanged task is not re-asked; a changed one is
    * a door that refuses or is silent backs off and is never retried inside the same tick
    * the door's stable codes and a non-JSON answer degrade to `None` with a reason, never an exception
"""
import importlib
import json
import os
import stat
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import conftest

# The route and the client are tested against a throwaway HTTP server on loopback (the same way the
# rig-api's own spend-window tests are). `enable_socket` lifts pytest-socket's per-test block for a test
# host that has it; on a host without the plugin the mark is an inert warning, never a failure.
pytestmark = pytest.mark.enable_socket()

LITELLM = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "litellm")
DOOR_BEARER = "door-bearer-0123456789abcdef"
API_TOKEN = b"t" * 24
DOC = {"schema_version": 1,
       "analysis": {"complexity": "medium", "risk": "low", "scope": "one file"},
       "recommendation": {"strategy": "direct", "stages": [{"id": "s1"}, {"id": "s2"}]},
       "metadata": {"analysis_mode": "heuristic", "llm_used": False}}
SLIM_DOC = {"schema_version": 1, "analysis": DOC["analysis"], "recommendation": DOC["recommendation"]}   # what the client keeps


def _door_state():
    return {"calls": [], "respond": (200, DOC)}


def _fake_door(state):
    """One throwaway door: records every hop (path, bearer, content-type, body) and answers `state['respond']`."""

    class Door(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            state["calls"].append({"path": self.path, "auth": self.headers.get("Authorization"),
                                   "ctype": (self.headers.get("Content-Type") or "").split(";", 1)[0],
                                   "body": self.rfile.read(length)})
            status, payload = state["respond"]
            raw = payload if isinstance(payload, (bytes, bytearray)) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Door)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _port(server):
    return server.server_address[1]


def _post(url, path, body, token="t" * 24, timeout=20):
    data = body if isinstance(body, (bytes, bytearray)) else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Rig-Api-Token"] = token
    request = urllib.request.Request("http://127.0.0.1:%d%s" % (url, path), data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            raw = answer.read()
            return getattr(answer, "status", None) or answer.getcode(), json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


# ------------------------------------------------------------------------------------------------------------------ the rig-api route
def _rig_api(monkeypatch, state, bearer_path):
    module = conftest._load_module_from_path(os.path.join(LITELLM, "rig-api"), "rig_api_assess", {})
    monkeypatch.setenv("ASSESSMENT_DOOR_URL", "http://127.0.0.1:%d" % _port(state["server"]))
    monkeypatch.setattr(module, "ASSESSMENT_TOKEN_FILE", bearer_path)
    module.TOKEN.value = API_TOKEN
    server = ThreadingHTTPServer(("127.0.0.1", 0), module.Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, module


def _bearer_file(tmp_path):
    path = str(tmp_path / "assessment-token")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(DOOR_BEARER + "\n")
    os.chmod(path, 0o600)
    return path


def test_the_route_forwards_the_brief_and_never_the_bearer(tmp_path, monkeypatch):
    state = _door_state()
    state["server"] = _fake_door(state)
    rig, _module = _rig_api(monkeypatch, state, _bearer_file(tmp_path))
    try:
        brief = {"task": "make the check pass", "mode": "heuristic"}
        status, answer = _post(_port(rig), "/task-assessment", brief)
        assert status == 200 and answer == DOC
        assert len(state["calls"]) == 1, "the door is called exactly once"
        hop = state["calls"][0]
        assert hop["path"] == "/v1/task-assessment" and hop["ctype"] == "application/json"
        assert hop["auth"] == "Bearer " + DOOR_BEARER, "the door's bearer rides the loopback hop"
        assert json.loads(hop["body"]) == brief
        # the caller's token is not the door's bearer, and the bearer never reaches the caller
        assert DOOR_BEARER not in json.dumps(answer)
    finally:
        rig.shutdown()
        state["server"].shutdown()


def test_the_route_is_behind_the_rig_api_token_and_the_door_is_not_called(tmp_path, monkeypatch):
    state = _door_state()
    state["server"] = _fake_door(state)
    rig, _module = _rig_api(monkeypatch, state, _bearer_file(tmp_path))
    try:
        brief = {"task": "make the check pass", "mode": "heuristic"}
        assert _post(_port(rig), "/task-assessment", brief, token=None)[0] == 401
        assert _post(_port(rig), "/task-assessment", brief, token="wrong" * 5)[0] == 401
        assert state["calls"] == [], "no token, no hop to the door"
    finally:
        rig.shutdown()
        state["server"].shutdown()


def test_the_routes_own_sixteen_kib_bound(tmp_path, monkeypatch):
    state = _door_state()
    state["server"] = _fake_door(state)
    rig, _module = _rig_api(monkeypatch, state, _bearer_file(tmp_path))
    try:
        over = b'{"task": "' + b"x" * (17000 - 12) + b'"}'                      # 17 000 bytes, over 16 KiB
        status, _answer = _post(_port(rig), "/task-assessment", over)
        assert status == 400 and state["calls"] == [], "an over-bound brief is refused at the rig-api, the door is not called"

        # exactly the cap AS FORWARDED: the route sets `"mode": "heuristic"` (+ 21 bytes), so a body with no mode is 21 bytes under
        at_cap = json.dumps({"task": "x" * (16384 - len(json.dumps({"task": "", "mode": "heuristic"})))}).encode("utf-8")
        assert len(at_cap) < 16384
        assert _post(_port(rig), "/task-assessment", at_cap)[0] == 200
        assert len(state["calls"][-1]["body"]) == 16384
        one_over = json.dumps({"task": "x" * (16384 - len(json.dumps({"task": "", "mode": "heuristic"})) + 1)}).encode("utf-8")
        status, answer = _post(_port(rig), "/task-assessment", one_over)        # under the cap as it came, over it once the mode is set
        assert status == 400 and answer["error"]["code"] == "INVALID_REQUEST" and len(state["calls"]) == 1
        assert _post(_port(rig), "/task-assessment", {"task": "x" * 16000, "mode": "heuristic"})[0] == 200   # an explicit mode is forwarded as it came
        state["calls"].pop()                                                      # the two probes above are not the two counted below
        over_global = b'{"task": "' + b"x" * (2049 - 12) + b'"}'                # 2 049 bytes, over the global 2048
        assert _post(_port(rig), "/task-assessment", over_global)[0] == 200, "the global cap does not govern this route"
        assert len(state["calls"]) == 2, "the two under-bound briefs reached the door"

        # the global cap still governs every other route
        assert _post(_port(rig), "/signin", over_global)[0] == 400, "/signin still refuses 2 049 bytes"
        assert len(state["calls"]) == 2, "the over-global /signin never reached the door"
    finally:
        rig.shutdown()
        state["server"].shutdown()


def test_the_door_answer_passes_through_unmapped_and_a_dead_door_is_a_503(tmp_path, monkeypatch):
    state = _door_state()
    state["server"] = _fake_door(state)
    rig, _module = _rig_api(monkeypatch, state, _bearer_file(tmp_path))
    try:
        state["respond"] = (429, {"error": {"code": "RATE_LIMITED", "message": "too many analyses are in flight",
                                            "request_id": "abc"}})
        status, answer = _post(_port(rig), "/task-assessment", {"task": "make the check pass"})
        assert status == 429 and answer["error"]["code"] == "RATE_LIMITED", "the door's stable code is unmapped"
    finally:
        rig.shutdown()
        state["server"].shutdown()

    # a door that does not answer: point the forward at a closed port
    probe = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    dead_port = _port(probe)
    probe.server_close()
    dead = _door_state()
    dead["server"] = _fake_door(dead)
    rig2, _module2 = _rig_api(monkeypatch, dead, _bearer_file(tmp_path))
    monkeypatch.setenv("ASSESSMENT_DOOR_URL", "http://127.0.0.1:%d" % dead_port)   # nothing listens there
    try:
        status, answer = _post(_port(rig2), "/task-assessment", {"task": "make the check pass"})
        assert status == 503 and answer["error"]["code"] == "ASSESSMENT_UNAVAILABLE"
        assert dead["calls"] == []
    finally:
        rig2.shutdown()
        dead["server"].shutdown()


def test_a_route_without_a_bearer_is_a_503_not_an_open_door(tmp_path, monkeypatch):
    state = _door_state()
    state["server"] = _fake_door(state)
    rig, _module = _rig_api(monkeypatch, state, str(tmp_path / "does-not-exist"))   # no token file
    try:
        status, answer = _post(_port(rig), "/task-assessment", {"task": "make the check pass"})
        assert status == 503 and answer["error"]["code"] == "ASSESSMENT_UNAVAILABLE"
        assert state["calls"] == [], "without a credential the door is not opened"
    finally:
        rig.shutdown()
        state["server"].shutdown()


# ------------------------------------------------------------------------------------------------------------------ the client: the pure parts
def _mods():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    importlib.import_module("rigcore.dispatcher.scouting")      # the dispatcher registers its knobs and say_line with the assessment (common.hooks)
    return (importlib.import_module("rigcore.assessment"), importlib.import_module("rigcore.dispatcher.knobs"))


def test_the_brief_is_the_evidence_capped_and_the_outcome_is_stripped():
    a, _k = _mods()
    body = ("---\nid: t-1\nproject: p\ntitle: make the check pass\nfiles: src/a.ts\ncheck: \"make it pass\"\n"
            "acceptance: \"it works\"\ncomplexity: high\n---\n\n# t-1\n\n"
            + "work " * 4000 + "\n\n## Outcome (rig, 2026-11-18)\n\nthe rig's own result should not be re-asked\n")
    brief = a.build_brief(body)
    assert len(brief) <= a.MAX_TASK_CHARS, "the brief is capped at the door's task bound"
    assert "files: src/a.ts" in brief and "check: make it pass" in brief
    assert "title: make the check pass" in brief, "the evidence keys are sent"
    assert "complexity: high" not in brief, "only the task's evidence keys (BRIEF_KEYS) are the brief, not any field"
    assert "the rig's own result should not be re-asked" not in brief, "the Outcome section is not sent back"
    assert len(a.build_brief(body + "\n" + "filler " * 5000)) == a.MAX_TASK_CHARS, "over-long bodies are cut, not dropped"


def test_enabled_is_off_by_default_and_the_note_is_evidence_not_a_decision(monkeypatch):
    a, k = _mods()
    monkeypatch.setattr(k, "ASSESS_MODE", "on", raising=False)
    assert a.enabled() is True
    monkeypatch.setattr(k, "ASSESS_MODE", "off", raising=False)
    assert a.enabled() is False

    note = a.note_for(DOC)
    assert "complexity medium" in note and "risk low" in note and "2 planned stage(s)" in note
    assert "no lane" in note, "the note says it names no lane (I3)"
    assert a.note_for({}) == "" and a.note_for(None) == ""
    assert a.brief_read(DOC) == "complexity=medium, risk=low, scope=one file, stages=2"


# ------------------------------------------------------------------------------------------------------------------ the client: the route and the call
def test_route_config_refuses_a_world_readable_token_and_derives_the_url(tmp_path, monkeypatch):
    a, _k = _mods()
    url_file = tmp_path / "spend-window.url"
    url_file.write_text("http://192.168.1.162:4010/spend-window\n", encoding="utf-8")
    # point the module's file constants at the tmp files (they are module globals read at call time)
    import rigcore.common.spendroute as spendroute
    monkeypatch.setattr(spendroute, "SPEND_URL_FILE", str(url_file), raising=False)
    token = tmp_path / "assessment.token"
    token.write_text("secret-token-0123456789abcdef\n", encoding="utf-8")
    os.chmod(str(token), 0o600)
    monkeypatch.setattr(a, "ASSESS_TOKEN_FILE", str(token), raising=False)
    monkeypatch.setattr(spendroute, "SPEND_TOKEN_FILE",str(tmp_path / "no-spend.token"), raising=False)   # the fallback must not read this host's real file

    url, got = a.route_config()
    assert url == "http://192.168.1.162:4010/task-assessment", "the spend route's host:port, the assessment path"
    assert got == "secret-token-0123456789abcdef"

    os.chmod(str(token), 0o644)                       # a token another user can read is not used
    assert a.route_config() == (None, None)


def _client(monkeypatch, knobs_mode="on", respond=(200, DOC)):
    a, k = _mods()
    monkeypatch.setattr(k, "ASSESS_MODE", knobs_mode, raising=False)
    state = _door_state()
    state["respond"] = respond
    state["server"] = _fake_door(state)
    monkeypatch.setattr(a, "route_config", lambda: ("http://127.0.0.1:%d/task-assessment" % _port(state["server"]), "secret-token-0123456789abcdef"))
    return a, state, state["server"]


def test_one_assessment_per_brief_signature(monkeypatch):
    a, state, server = _client(monkeypatch)
    try:
        text = "---\nid: t-1\nfiles: src/a.ts\ncheck: \"make it pass\"\n---\n\n# t-1\n\nmake it pass\n"
        state_ = {}
        got, why = a.assess_task("t-1", text, state_, 5)
        assert got == SLIM_DOC and why == "" and len(state["calls"]) == 1
        again, why = a.assess_task("t-1", text, state_, 5)
        assert again == SLIM_DOC and why == "cached" and len(state["calls"]) == 1, "an unchanged task is not re-asked"
        changed = text + "\nmore work\n"
        a.assess_task("t-1", changed, state_, 5)
        assert len(state["calls"]) == 2, "a changed task (a new brief signature) is re-asked"
    finally:
        server.shutdown()


def test_a_door_that_is_out_backs_off_and_is_not_retried_in_the_tick(monkeypatch):
    a, state, server = _client(monkeypatch, respond=(503, {"error": {"code": "ASSESSMENT_UNAVAILABLE", "message": "down"}}))
    try:
        text = "---\nid: t-1\nfiles: src/a.ts\n---\n\n# t-1\n\nmake it pass\n"
        state_ = {}
        got, why = a.assess_task("t-1", text, state_, 5)
        assert got is None and len(state["calls"]) == 1 and "ASSESSMENT_UNAVAILABLE" in why
        entry = next(iter(state_["assess"].values()))
        assert entry.get("unavailable_until") and not entry.get("result"), "no result is recorded, only the backoff"
        again, why = a.assess_task("t-1", text, state_, 5)
        assert again is None and "backoff" in why and len(state["calls"]) == 1, "never retried inside the same tick"
    finally:
        server.shutdown()


def test_disabled_makes_no_call_and_a_schema_it_does_not_recognize_is_none(monkeypatch):
    a, state, server = _client(monkeypatch)
    try:
        text = "---\nid: t-1\nfiles: src/a.ts\n---\n\n# t-1\n\nmake it pass\n"
        monkeypatch.setattr(a, "route_config", lambda: (None, None))            # no route at all
        got, why = a.assess_task("t-1", text, {}, 5)
        assert got is None and "no route" in why and state["calls"] == []
    finally:
        server.shutdown()

    a2, state2, server2 = _client(monkeypatch, respond=(200, b"not json"))
    try:
        got, why = a2.assess_task("t-1", "---\nid: t-1\nfiles: src/a.ts\n---\n\n# t-1\n\nmake it pass\n", {}, 5)
        assert got is None and "JSON" in why, "a non-JSON door answer degrades to None with a reason"
    finally:
        server2.shutdown()


def test_the_call_sends_the_brief_in_heuristic_mode_with_the_route_token(monkeypatch):
    a, state, server = _client(monkeypatch)
    try:
        text = "---\nid: t-1\nfiles: src/a.ts\ncheck: \"make it pass\"\n---\n\n# t-1\n\nmake it pass\n"
        a.assess_task("t-1", text, {}, 5)
        assert len(state["calls"]) == 1
        hop = state["calls"][0]
        # the client hits the rig-api's ROUTE path; the rig-api is what appends the door's own /v1/... path
        assert hop["path"] == "/task-assessment" and hop["ctype"] == "application/json"
        body = json.loads(hop["body"])
        assert body["mode"] == "heuristic" and body["task"] == a.build_brief(text)
        assert len(hop["body"]) <= a.MAX_REQUEST_BYTES, "the request fits the route's byte bound"
    finally:
        server.shutdown()


def test_a_cyrillic_brief_is_capped_by_the_bytes_it_sends_and_is_not_refused(monkeypatch):
    # B5: 8 000 characters of Cyrillic is 6 bytes each as \uXXXX (48 KB) - over the route's 16 KiB, refused and backed off for good
    a, state, server = _client(monkeypatch)
    try:
        text = "---\nid: t-1\nfiles: src/a.ts\n---\n\n# t-1\n\n" + ("Зробити перевірку проходження. " * 400) + "\n"
        brief = a.build_brief(text)
        assert 0 < len(brief) <= a.MAX_TASK_CHARS
        assert len(a._request_body(brief)) <= a.MAX_REQUEST_BYTES - a.REQUEST_MARGIN_BYTES
        state_ = {}
        got, why = a.assess_task("t-1", text, state_, 5)
        assert got is not None and why == "", "the Cyrillic task reaches the door instead of being refused locally"
        assert len(state["calls"]) == 1 and len(state["calls"][0]["body"]) <= a.MAX_REQUEST_BYTES
        assert json.loads(state["calls"][0]["body"])["task"] == brief
        assert "unavailable_until" not in json.dumps(state_), "no backoff was recorded"
    finally:
        server.shutdown()


def test_four_byte_characters_and_plain_ascii_are_both_capped_by_the_wire_size(monkeypatch):
    a, _state, server = _client(monkeypatch)
    try:
        emoji = a.build_brief("---\nid: t-1\nfiles: a\n---\n\n# t-1\n\n" + "\U0001F600" * 7000)
        assert len(a._request_body(emoji)) <= a.MAX_REQUEST_BYTES - a.REQUEST_MARGIN_BYTES
        ascii_ = a.build_brief("---\nid: t-1\nfiles: a\n---\n\n# t-1\n\n" + "word " * 5000)
        assert len(ascii_) == a.MAX_TASK_CHARS, "plain text is still cut at the door's character bound, not shorter"
    finally:
        server.shutdown()


def test_the_route_serves_only_the_heuristic_mode(tmp_path, monkeypatch):
    # B6 (I4): `auto` and `llm` make the door call a model; the route must refuse them, never forward them
    state = _door_state()
    state["server"] = _fake_door(state)
    rig, _module = _rig_api(monkeypatch, state, _bearer_file(tmp_path))
    try:
        for mode in ("auto", "llm", "LLM", "", 3, ["heuristic"]):
            status, answer = _post(_port(rig), "/task-assessment", {"task": "make the check pass", "mode": mode})
            assert status == 400 and answer["error"]["code"] == "INVALID_REQUEST" and "mode" in answer["error"]["message"], mode
        assert state["calls"] == [], "a refused mode never reaches the door"
        status, answer = _post(_port(rig), "/task-assessment", b"[1, 2]")
        assert status == 400 and answer["error"]["code"] == "INVALID_REQUEST"
        status, answer = _post(_port(rig), "/task-assessment", b"not json")
        assert status == 400 and answer["error"]["code"] == "INVALID_REQUEST"
        assert state["calls"] == []

        # an absent mode is the heuristic one - set on the forward, so the door's own default never applies
        status, answer = _post(_port(rig), "/task-assessment", {"task": "make the check pass"})
        assert status == 200 and len(state["calls"]) == 1
        assert json.loads(state["calls"][0]["body"]) == {"task": "make the check pass", "mode": "heuristic"}
        # an explicit heuristic is forwarded as it came
        status, answer = _post(_port(rig), "/task-assessment", {"task": "t", "mode": "heuristic"})
        assert status == 200 and json.loads(state["calls"][1]["body"]) == {"task": "t", "mode": "heuristic"}
    finally:
        rig.shutdown()
        state["server"].shutdown()


def _silent_door(delay_s=3.0):
    """A door that accepts the request and then says nothing for `delay_s` (a hung service, not a refused port)."""

    class Silent(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            time.sleep(delay_s)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Silent)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_a_door_answer_that_is_not_json_is_a_503_never_a_success(tmp_path, monkeypatch):
    # B7: a 200 with a non-JSON body used to become a 200 error document, which the client then cached
    state = _door_state()
    state["server"] = _fake_door(state)
    rig, _module = _rig_api(monkeypatch, state, _bearer_file(tmp_path))
    try:
        for status_in, raw in ((200, b"<html>proxy</html>"), (200, b"[1, 2]"), (200, b""), (502, b"Bad Gateway")):
            state["respond"] = (status_in, raw)
            status, answer = _post(_port(rig), "/task-assessment", {"task": "make the check pass"})
            assert status == 503 and answer["error"]["code"] == "ASSESSMENT_UNAVAILABLE", (status_in, raw)
        state["respond"] = (200, DOC)
        assert _post(_port(rig), "/task-assessment", {"task": "make the check pass"}) == (200, DOC)
    finally:
        rig.shutdown()
        state["server"].shutdown()


def test_a_silent_door_is_a_503_after_the_routes_timeout(tmp_path, monkeypatch):
    state = _door_state()
    state["server"] = _silent_door()
    rig, module = _rig_api(monkeypatch, state, _bearer_file(tmp_path))
    monkeypatch.setattr(module, "ASSESSMENT_TIMEOUT_S", 0.5)
    try:
        status, answer = _post(_port(rig), "/task-assessment", {"task": "make the check pass"}, timeout=10)
        assert status == 503 and answer["error"]["code"] == "ASSESSMENT_UNAVAILABLE"
    finally:
        rig.shutdown()
        state["server"].shutdown()


def test_the_client_caches_only_a_document_it_can_read(monkeypatch):
    # B7: any 200 dict used to be cached as the task's assessment (an error body included)
    text = "---\nid: t-1\nfiles: src/a.ts\n---\n\n# t-1\n\nmake it pass\n"
    bad_docs = [{"ok": False, "error": {"code": "ASSESSMENT_UNAVAILABLE"}},
                {},
                {"schema_version": 1, "analysis": {"complexity": "low"}},                          # no recommendation
                {"schema_version": 1, "analysis": "x", "recommendation": {"stages": []}},
                {"schema_version": 1, "analysis": {}, "recommendation": {"stages": "none"}},
                {"analysis": {}, "recommendation": {"stages": []}}]                                # no schema_version
    for bad in bad_docs:
        a, state, server = _client(monkeypatch, respond=(200, bad))
        try:
            state_ = {}
            got, why = a.assess_task("t-1", text, state_, 5)
            assert got is None and "recognise" in why, bad
            entry = next(iter(state_["assess"].values()))
            assert entry.get("unavailable_until") and not entry.get("result"), "backoff, no cached result"
            again, why = a.assess_task("t-1", text, state_, 5)
            assert again is None and "backoff" in why and len(state["calls"]) == 1
        finally:
            server.shutdown()


def test_a_silent_door_makes_the_client_back_off_not_hang(monkeypatch):
    a, k = _mods()
    monkeypatch.setattr(k, "ASSESS_MODE", "on", raising=False)
    server = _silent_door(delay_s=3.0)
    monkeypatch.setattr(a, "route_config", lambda: ("http://127.0.0.1:%d/task-assessment" % _port(server), "secret-token-0123456789abcdef"))
    try:
        state_ = {}
        started = time.time()
        got, why = a.assess_task("t-1", "---\nid: t-1\nfiles: src/a.ts\n---\n\n# t-1\n\nmake it pass\n", state_, 0.5)
        assert got is None and "did not answer" in why and time.time() - started < 2.5
        assert any(entry.get("unavailable_until") for entry in state_["assess"].values())
    finally:
        server.shutdown()


def test_the_cache_keeps_only_what_the_scout_reads_and_is_keyed_by_project_task_and_brief(monkeypatch):
    # B10: whole door documents (up to 128 KiB) were kept under the bare task name, so two projects' same-named tasks overwrote each other
    big = json.loads(json.dumps(DOC))
    big["metadata"]["blob"] = "x" * 100000
    big["analysis"]["evidence"] = ["y" * 1000] * 50
    a, state, server = _client(monkeypatch, respond=(200, big))
    try:
        text_a = "---\nid: t-1\nfiles: src/a.ts\n---\n\n# t-1\n\nmake it pass\n"
        text_b = "---\nid: t-1\nfiles: src/b.ts\n---\n\n# t-1\n\nmake it pass elsewhere\n"
        state_ = {}
        got, _why = a.assess_task("t-1", text_a, state_, 5, project="alpha")
        assert got == SLIM_DOC
        assert len(json.dumps(state_)) < 2000, "the 100 KB blob is not carried in the state"
        a.assess_task("t-1", text_b, state_, 5, project="beta")
        assert len(state["calls"]) == 2 and len(state_["assess"]) == 2, "two projects, one task name: two entries"
        again, why = a.assess_task("t-1", text_a, state_, 5, project="alpha")
        assert why == "cached" and len(state["calls"]) == 2, "alpha's entry was not overwritten by beta's"
        # a changed brief of the same project+task replaces its own old version, not a second entry
        a.assess_task("t-1", text_a + "\nmore\n", state_, 5, project="alpha")
        assert len(state_["assess"]) == 2
    finally:
        server.shutdown()


def test_the_cache_is_bounded_in_entries_and_in_bytes_and_drops_the_old_key_shape(monkeypatch):
    a, _k = _mods()
    state_ = {"assess": {"legacy-task": {"brief_sig": "s", "at": 1.0, "result": {"big": "z" * 5000}}}}
    for index in range(30):
        state_["assess"]["v2:p/t-%d@sig" % index] = {"brief_sig": "sig", "at": 100.0 + index,
                                                      "result": {"schema_version": 1, "pad": "q" * 1000}}
    a._trim(state_, keep=200, max_bytes=10 * 1024)
    assert "legacy-task" not in state_["assess"]
    assert len(json.dumps(state_["assess"])) <= 10 * 1024
    assert "v2:p/t-29@sig" in state_["assess"] and "v2:p/t-0@sig" not in state_["assess"], "the oldest go first"
    a._trim(state_, keep=3, max_bytes=a.MAX_CACHE_BYTES)
    assert len(state_["assess"]) <= 3


def test_the_request_carries_the_measured_numbers_in_context_and_nothing_else_of_the_task_file(monkeypatch):
    # E-18: affected_files and changed_lines are NUMBERS the studio measured; no file name or content rides in `context`
    a, state, server = _client(monkeypatch)
    try:
        text = ("---\nid: t-1\nfiles: src/secret_name.ts, src/other/deep.ts, lib/x.py\n"
                "acceptance: \"(1) it parses; (2) it reports; (3) it logs\"\n---\n\n# t-1\n\nBODY-MARKER-9 do it\n")
        a.assess_task("t-1", text, {}, 5)
        body = json.loads(state["calls"][0]["body"])
        assert set(body) == {"task", "mode", "context"}
        assert body["context"]["affected_files"] == 3
        assert isinstance(body["context"]["changed_lines"], int) and body["context"]["changed_lines"] > 0
        assert set(body["context"]) == {"affected_files", "changed_lines"}
        assert all(type(value) is int for value in body["context"].values())
        assert "secret_name" not in json.dumps(body["context"]) and "BODY-MARKER" not in json.dumps(body["context"])
        assert len(state["calls"][0]["body"]) <= a.MAX_REQUEST_BYTES, "the byte cap still holds with the context"
        # a task with nothing to measure sends no context at all
        a.assess_task("t-2", "---\nid: t-2\ntitle: x\n---\n\n# t-2\n\nplain\n", {}, 5)
        assert "context" not in json.loads(state["calls"][1]["body"])
        # the cap still holds for a long Cyrillic brief that has a context
        long_text = text + "Зробити перевірку проходження. " * 600
        assert len(a._request_body(a.build_brief(long_text), a.context_numbers(long_text))) <= a.MAX_REQUEST_BYTES
    finally:
        server.shutdown()


def test_a_missing_information_question_is_logged_once_and_laid_in_the_note_but_blocks_nothing(monkeypatch):
    # 1e: the door's `missing_information` was ignored; it is evidence (a log line + a line of the note), never a park or a block (I3)
    said = []
    asked_doc = dict(DOC, missing_information=[{"question": "Which   database?", "blocking": False},
                                               {"question": "Is the API public?", "blocking": True}, "junk"])
    a, state, server = _client(monkeypatch, respond=(200, asked_doc))
    import rigcore.dispatcher.explain as explain          # after _client: it purges rigcore, so this is the module the client will use
    monkeypatch.setattr(explain, "say_line", lambda text: said.append(text))
    try:
        text = "---\nid: t-1\nfiles: src/a.ts\n---\n\n# t-1\n\nmake it pass\n"
        state_ = {}
        got, why = a.assess_task("t-1", text, state_, 5)
        assert got is not None and why == ""
        assert [m["question"] for m in got["missing_information"]] == ["Which database?", "Is the API public?"]
        assert len(said) == 1 and "Is the API public?" in said[0] and "blocking" in said[0]
        a.assess_task("t-1", text, state_, 5)                                  # cached: not said again
        assert len(said) == 1
        note = a.note_for(got)
        assert "assessment asks: Is the API public?" in note and "no lane" in note
        assert "assessment asks" not in a.note_for(DOC)
    finally:
        server.shutdown()
