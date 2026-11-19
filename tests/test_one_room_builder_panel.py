"""The panel's half of rig-core-2026-10-07-every-flow-has-one-builder: the endpoints the bridge, `conversation-mcp` and rig-autodispatch
call so that a lane, a key and a switch are decided in one place - and rig-autodispatch's budget gate prices the lane the spec will use."""
import os

import conftest

CID = "11111111-2222-3333-4444-555555555555"
ROWS = [{"alias": a} for a in ("reasoning", "code", "review", "plan", "fast", "bulk", "strong", "last-chance")] + \
       [{"alias": "plan-paid", "costs": True, "budget": 5.0}]


def _lanes_from(monkeypatch, rs, rows=ROWS, lanes="reasoning code review plan fast bulk strong last-chance plan-paid"):
    monkeypatch.setattr(rs.rigconf, "get", lambda name, fallback="": lanes if name == "CANVAS_LANES" else fallback)
    monkeypatch.setattr(rs, "litellm_key", lambda: "shared")
    monkeypatch.setattr(rs._gateway, "litellm_tiers", lambda url=None, key=None: rows)


def test_the_lanes_an_agent_may_pick_come_from_the_rig_and_the_gateway(review_server, monkeypatch):
    rs = review_server
    _lanes_from(monkeypatch, rs)
    lanes, paid = rs.agent_lanes(ROWS)
    assert "strong" in lanes and "last-chance" not in lanes and "plan-paid" not in lanes and paid == ["plan-paid"]
    assert rs.lanes_answer() == {"lanes": lanes, "paid": paid}
    assert rs.agent_lanes([{"alias": "code"}])[0] == ["code"]                 # a lane the gateway does not list is not offered


def test_a_lane_switch_is_the_one_switch_with_the_keys_of_the_panel_and_is_recorded(review_server, monkeypatch):
    rs = review_server
    _lanes_from(monkeypatch, rs)
    seen = {}
    monkeypatch.setattr(rs._rigcore_room, "conversation_model", lambda cid: "code")
    monkeypatch.setattr(rs._lanes, "switch_and_verify", lambda cid, lane, key=None, **kw: seen.update(switch=(cid, lane, key)) or True)
    monkeypatch.setattr(rs._lanes, "record_switch", lambda *a, **kw: seen.update(record=a))
    held = []
    monkeypatch.setattr(rs._lanes, "paid_switch_hold", lambda cid, lane, rows=None: held[0] if held else "")    # the run budget (see test_run_budget_ledger_fails_closed)
    body, status = rs.room_switch_action({"cid": CID, "lane": "strong", "reason": "hard design"})
    assert (status, body["lane"], body["was"]) == (200, "strong", "code")
    assert seen["switch"] == (CID, "strong", "shared")                        # the panel's own gateway key, the room's key first
    assert seen["record"] == (CID, "code", "strong", "hard design", "agent")   # `model_switches`, like the ladder's own
    assert rs.room_switch_action({"cid": CID, "lane": "plan-paid"})[1] == 400  # paid needs allow_paid
    assert rs.room_switch_action({"cid": CID, "lane": "plan-paid", "allow_paid": True})[1] == 200
    assert rs.room_switch_action({"cid": CID, "lane": "last-chance", "allow_paid": True})[1] == 400   # only the ladder spends it
    assert rs.room_switch_action({"cid": CID, "lane": "nope"})[1] == 400
    assert rs.room_switch_action({"cid": "x", "lane": "code"})[1] == 400
    monkeypatch.setattr(rs._lanes, "switch_and_verify", lambda *a, **kw: False)
    assert rs.room_switch_action({"cid": CID, "lane": "strong"})[1] == 502     # a switch that did not take is said, not hidden
    held.append("the run budget is spent")
    monkeypatch.setattr(rs._lanes, "switch_and_verify", lambda *a, **kw: seen.update(switched=True) or True)
    seen.pop("switched", None)
    assert rs.room_switch_action({"cid": CID, "lane": "plan-paid", "allow_paid": True})[1] == 409 and "switched" not in seen   # a paid lane the budget holds is not entered


def test_the_bridge_asks_the_panel_for_a_rooms_key_and_the_panel_provisions_it(review_server, monkeypatch):
    rs = review_server
    keys = type("Keys", (), {"by_room": staticmethod(lambda: {})})()
    monkeypatch.setattr(rs, "room_keys", keys)
    calls = []
    monkeypatch.setattr(rs._dispatch, "provision_room", lambda *a, **kw: calls.append((a, kw)) or {"lane": a[1], "keyed": "room-1111", "key_why": ""})
    body, status = rs.room_key_action({"cid": CID, "lane": "strong", "task": "t", "project": "p"})
    assert status == 200 and body["keyed"] == "room-1111" and body["ok"] is True
    (args, kw), = calls
    assert args == (CID, "strong", "t", "p") and kw["keys"].keys is keys and kw["key_required"] and kw["verify_landed"]   # bounded, see below
    assert rs.room_key_action({"cid": CID, "lane": "last-chance"})[1] == 400   # the ladder's own key is not a room's to ask for
    assert rs.room_key_action({"cid": "nope"})[1] == 400
    keys.by_room = lambda: {CID.replace("-", "")[:8]: {}}
    assert rs.room_key_action({"cid": CID})[0]["keyed"] == "already keyed"
    monkeypatch.setattr(rs, "room_keys", None)
    assert rs.room_key_action({"cid": CID})[1] == 503


def test_the_lane_a_task_would_run_on_is_its_first_rung_else_its_profiles(review_server, monkeypatch, tmp_path):
    rs = review_server
    monkeypatch.setattr(rs, "first_rung_lane", lambda path: ("strong", "a large task"))
    assert rs.dispatch_lane_for("vicus", "t") == ("strong", "a large task")
    monkeypatch.setattr(rs, "first_rung_lane", lambda path: ("", "small"))
    monkeypatch.setattr(rs, "serverkit_serves", lambda project: ((), ""))
    monkeypatch.setattr(rs, "published_shape", lambda project: set())
    monkeypatch.setattr(rs, "task_front", lambda path: ({}, "t"))
    monkeypatch.setattr(rs._dispatch, "resolve_agent_profile", lambda name, fresh=True: ("p1", name, ""))
    monkeypatch.setattr(rs, "profile_lane", lambda profile_id: "fast" if profile_id == "p1" else "")
    lane, why = rs.dispatch_lane_for("vicus", "t")
    assert lane == "fast" and "default" in why                                  # `profile_for` chose `default`: its lane
    monkeypatch.setattr(rs, "profile_lane", lambda profile_id: "")
    assert rs.dispatch_lane_for("vicus", "t")[0] == ""                          # unknown is a refusal for whoever asks


def test_the_budget_gate_asks_the_panel_for_the_lane_of_the_task_it_will_dispatch(autodispatch, monkeypatch):
    ra = autodispatch
    asked = []
    monkeypatch.setattr(ra, "LANE_OVERRIDE", "")
    monkeypatch.setattr(ra, "panel_get", lambda path, timeout=90: asked.append(path) or {"lane": "strong", "why": "a large task"})
    assert ra.dispatch_lane("vicus", "t-1") == ("strong", "a large task")
    assert asked == ["/api/dash/lane?project=vicus&task=t-1"]
    assert ra.dispatch_lane()[0] == "strong" and asked[-1] == "/api/dash/lane?project=&task="
    monkeypatch.setattr(ra, "panel_get", lambda path, timeout=90: {"lane": "", "why": "no profile names a lane"})
    assert ra.dispatch_lane("vicus", "t") == ("", "no profile names a lane")

    def down(path, timeout=90):
        raise OSError("connection refused")
    monkeypatch.setattr(ra, "panel_get", down)
    lane, why = ra.dispatch_lane("vicus", "t")
    assert lane == "" and "would not say which lane" in why
    assert "/api/agent-profiles" not in conftest.read_source(conftest.AUTODISPATCH_PATH).split("def dispatch_lane", 1)[1].split("\ndef ", 1)[0]


def test_the_key_reaper_is_handed_the_whole_room_list(tmp_path):
    text = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "audit", "keys.py"), encoding="utf-8").read()
    sweep = text.split("if room_keys is not None:", 1)[1].split("keyless(", 1)[0]
    assert "room_keys.live_rooms()" in sweep and "limit=30" not in sweep


def test_the_mcp_switch_goes_through_the_panel_and_carries_no_lane_list_of_its_own():
    text = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "conversation-mcp", "server.py"), encoding="utf-8").read()
    assert "/api/dash/room-switch" in text and "/api/dash/lanes" in text
    for gone in ("TIERS = (", "PAID = (", "def _room_key_for", "x-litellm-spend-logs-metadata", "/switch_llm", "FERNET_PREFIX"):
        assert gone not in text, gone


# ------------------------------------------------------------------------------------------------ a mint the caller stopped waiting for
def test_a_mint_that_outlives_the_callers_wait_is_given_up_revoked_and_never_switches_the_room(review_server, monkeypatch):
    import threading
    import time
    rs = review_server
    release, events, posted = threading.Event(), [], []

    class SlowKeys:
        def by_room(self):
            return {}

        def mint(self, cid, task="", project=""):
            release.wait(5)                                     # the gateway is slow: longer than the route's own bound
            events.append("minted")
            return "sk-late", "room-late"

        def remember(self, *a, **kw):
            events.append("remembered")

        def revoke(self, cid):
            events.append("revoked")
    monkeypatch.setattr(rs, "room_keys", SlowKeys())
    monkeypatch.setattr(rs, "ROOM_KEY_MINT_SECONDS", 0.2)
    monkeypatch.setattr(rs, "canvas", lambda path, timeout=60: {"agent": {"llm": {"model": "litellm_proxy/code"}}})
    monkeypatch.setattr(rs, "post_json", lambda url, body, method="POST", timeout=60: posted.append(url) or {})
    started = time.monotonic()
    body, status = rs.room_key_action({"cid": CID, "lane": "code", "task": "t", "project": "p"})
    assert status == 502 and "key" in body["error"] and time.monotonic() - started < 3
    assert not [u for u in posted if u.endswith("/switch_llm")], "a room whose caller left must not be switched"
    release.set()
    for _ in range(50):
        if "revoked" in events:
            break
        time.sleep(0.05)
    assert events == ["minted", "revoked"], "the late key belongs to nobody: it is revoked, never remembered"


def test_a_late_switch_is_refused_after_the_route_deadline(review_server, monkeypatch):
    rs = review_server
    events, posted = [], []

    class Keys:
        def by_room(self):
            return {}

        def mint(self, cid, task="", project=""):
            return "sk-x", "room-x"

        def remember(self, *a, **kw):
            pass

        def revoke(self, cid):
            events.append("revoked")
    monkeypatch.setattr(rs, "room_keys", Keys())
    monkeypatch.setattr(rs, "ROOM_KEY_DEADLINE", -1.0)           # the caller has already given up
    monkeypatch.setattr(rs, "canvas", lambda path, timeout=60: {"agent": {"llm": {"model": "litellm_proxy/code"}}})
    monkeypatch.setattr(rs, "post_json", lambda url, body, method="POST", timeout=60: posted.append(url) or {})
    body, status = rs.room_key_action({"cid": CID, "lane": "code"})
    assert status == 502 and not [u for u in posted if u.endswith("/switch_llm")] and events == ["revoked"]


def test_the_bridge_waits_twenty_seconds_for_the_panel_not_four_minutes(monkeypatch, tmp_path):
    import rigcore.dispatch as D
    token = tmp_path / "token"
    token.write_text("t", encoding="utf-8")
    monkeypatch.setattr(D._config, "PANEL_BASE_URL", "http://panel.invalid")
    monkeypatch.setattr(D._config, "PANEL_TOKEN_FILE", str(token))
    seen = {}

    def post(url, **kw):
        seen.update(kw)
        raise OSError("timed out")
    monkeypatch.setattr(D.requests, "post", post)
    assert D.request_room_key(CID, "code") is None and seen["timeout"] == D.ROOM_KEY_WAIT == 20


def test_a_per_key_rate_limit_leaves_headroom_over_the_busiest_measured_minute():
    import room_keys
    assert room_keys.ROOM_RPM_LIMIT >= 2 * 58 and room_keys.ROOM_MAX_BUDGET == 2.00      # 52-58 rpm measured per key; the $2/24h budget stays


# ------------------------------------------------------------------------------------------------ the next candidate when the top one's lane fails
def test_a_candidate_whose_lane_fails_the_gate_does_not_stop_the_candidates_behind_it(autodispatch, monkeypatch):
    ra = autodispatch
    first, second, third = ("k1", "vicus", {"id": "a"}), ("k2", "vicus", {"id": "b"}), ("k3", "kontrl", {"id": "c"})
    lanes = {"a": ("strong", "large"), "b": ("", "the panel would not say"), "c": ("fast", "small")}
    monkeypatch.setattr(ra, "pick_after_split", lambda cands, state, live, called=False: cands[0] if cands else None)
    monkeypatch.setattr(ra, "dispatch_lane", lambda project, task: lanes[task])
    monkeypatch.setattr(ra, "lane_chain", lambda lane: ([(lane, "svc")], ""))
    monkeypatch.setattr(ra, "budget_ok", lambda lane, links: (lane != "strong", "%s is out of allowance" % lane))
    monkeypatch.setattr(ra, "say_line", lambda *a, **k: None)
    picked, refused = ra.pick_with_lane_gate([first, second, third], {}, True, "code")
    assert picked == third                                                     # `a` was over its allowance, `b` had no lane: `c` goes
    assert [kind for kind, _why in refused] == ["budget", "lane"]
    assert ra.pick_with_lane_gate([first], {}, True, "code") == (None, [("budget", "strong is out of allowance")])
    assert ra.pick_with_lane_gate([first, second, third], {}, True, "strong")[0] == first   # on the lane already priced there is nothing more to price
