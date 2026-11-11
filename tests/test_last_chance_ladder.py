"""rig-model-2026-09-30-paid-money-is-spent-only-by-an-explicit-last-rung, the rig side: the explicit switch onto the
pay-as-you-go lane, the room's key for it, the panel card's fields and the gateway tool that saves them. The automatic ladder
(code, strong, split, park - docs/research/2026-10-12-rejected-task-ladder.md) no longer reaches that lane.

The ladder decisions are the real `rigcore.common.ladder` / `rigcore.lanes.rotate_worker` (as in
test_worker_ladder.py: gateway, canvas and goal store stubbed); the switch is the real
`rigcore.dispatch.switch_profile` with only the canvas call stubbed; the card's request is the real
`provider_request`; the policy edit is the real `provider-apply.set_last_chance` on a temporary file."""
import importlib.machinery
import importlib.util
import json
import os

import carried_registry_fixture as carried
import sys
import time

import pytest

import conftest

import rigcore.common.ladder as ladder

LITELLM = conftest.GATEWAY_DIR
HOST_SCRIPTS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts")
REGISTRY = os.path.join(conftest.REPO_ROOT, "docs", "providers-registry.json")

FREE = [{"alias": "code", "model": "x"}, {"alias": "strong", "model": "y"}]
QUEUE = [{"alias": "last-chance", "model": "openrouter/z", "costs": True},
         {"alias": "last-chance-fb1", "model": "openrouter/w", "costs": True}]
PAID_RESERVE = [{"alias": "plan-paid", "model": "z", "costs": True, "budget": 5.0}]


# ------------------------------------------------------------------------------------------ pure rules

def test_money_is_not_a_rung_of_the_automatic_ladder():
    # owner, 2026-10-12: code, strong, split, park - the pay-as-you-go lanes are only ever reached by an explicit switch
    assert ladder.build_ladder("code") == ["code", "strong"]
    assert ladder.build_ladder("last-chance") == ["last-chance"]         # a room put there by hand has nothing above it
    assert ladder.next_lane("code") == "strong" and ladder.next_lane("strong") == ""


# ------------------------------------------------------------------------------------------ rotate_worker

@pytest.fixture
def rot(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.lanes as L
    store = {"row": {"branch": "task/x", "projects": ["demo"]}, "model": "code", "switches": [],
             "rungs": [], "tiers": FREE + QUEUE, "switch_ok": True}
    monkeypatch.setattr(L._records, "recall_goal", lambda cid: json.loads(json.dumps(store["row"])))
    monkeypatch.setattr(L._records, "save_goal", lambda cid, row: store.__setitem__("row", row))
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: store["model"])
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: store["tiers"])

    def fake_switch(cid, name, tries=2, rung=""):
        store["switches"].append(name)
        store["rungs"].append(rung)
        if store["switch_ok"]:
            store["model"] = name
        return store["switch_ok"]
    monkeypatch.setattr(L, "switch_and_verify", fake_switch)
    return L, store


def step(L, store, rounds):
    return L.rotate_worker("cid", json.loads(json.dumps(store["row"])), rounds)


def test_the_automatic_ladder_never_spends_money_it_splits_instead(rot):
    L, store = rot
    got = [step(L, store, r) for r in range(0, 5)]
    assert got == [("switched", "strong"), ("split", ""), ("split", ""), ("split", ""), ("split", "")]
    assert store["switches"] == ["strong"] and store["rungs"] == [""]
    assert "last-chance" not in store["row"]["model_ladder"]["lanes"]
    assert store["row"]["model_failures"].get("last-chance", 0) == 0


def test_a_missing_or_dead_strong_lane_waits_and_never_opens_the_money_lane(rot):
    L, store = rot
    store["tiers"] = [FREE[0]] + QUEUE                 # `strong` is not on the gateway
    assert [step(L, store, r)[0] for r in range(0, 4)] == ["wait"] * 4
    store["tiers"] = [FREE[0], dict(FREE[1], state="dead")] + QUEUE
    assert [step(L, store, r)[0] for r in range(0, 4)] == ["wait"] * 4
    assert "last-chance" not in store["switches"] and "plan-paid" not in store["switches"]


def test_a_switch_that_cannot_take_the_lane_is_recorded_as_failed_and_spends_nothing(rot):
    L, store = rot
    store["switch_ok"] = False
    assert step(L, store, 0) == ("switch_failed", "strong")
    switches = store["row"]["model_switches"]
    assert [s["to"] for s in switches if s.get("failed")] == ["strong"], "the attempt, marked failed"
    assert not [s for s in switches if not s.get("failed")]


# ------------------------------------------------------------------------------------------ the switch

@pytest.fixture
def dispatch(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as D
    posted = []
    monkeypatch.setattr(D._backend, "is_canvas", lambda: True)
    monkeypatch.setattr(D._config, "LITELLM_URL", "http://gateway:4000")
    monkeypatch.setattr(D._config, "LITELLM_KEY", "shared-key-value")
    monkeypatch.setattr(D._canvas, "oh_post", lambda path, body=None, *a, **k: posted.append((path, body)) or {})
    monkeypatch.setattr(D, "room_key_for", lambda cid: "ROOM-KEY-CIPHER")
    return D, posted


def test_the_room_takes_the_ladders_key_and_a_header_naming_the_rung(dispatch, monkeypatch):
    D, posted = dispatch
    monkeypatch.setattr(D, "rung_key_for", lambda profile=D.RUNG_KEY_PROFILE: "RUNG-KEY-CIPHER")
    D.switch_profile("cafe0123-aaaa", "last-chance", rung="code>strong>last-chance")
    path, body = posted[-1]
    assert path.endswith("/conversations/cafe0123-aaaa/switch_llm")
    assert body["llm"]["model"] == "litellm_proxy/last-chance" and body["llm"]["api_key"] == "RUNG-KEY-CIPHER"
    said = json.loads(body["llm"]["extra_headers"]["x-litellm-spend-logs-metadata"])
    assert said["room"] == "cafe0123-aaaa" and said["rung"] == "code>strong>last-chance"
    assert said["caller"] == "ladder-last-chance"


def test_without_the_rung_key_the_switch_refuses_and_a_link_name_is_the_lane(dispatch, monkeypatch):
    D, posted = dispatch
    monkeypatch.setattr(D, "rung_key_for", lambda profile=D.RUNG_KEY_PROFILE: "")
    with pytest.raises(RuntimeError, match="last-chance"):
        D.switch_profile("cafe0123-aaaa", "last-chance-fb2", rung="x")
    assert posted == [], "no key, no switch, nothing spent"


def test_every_other_lane_keeps_the_rooms_own_key(dispatch, monkeypatch):
    D, posted = dispatch
    monkeypatch.setattr(D, "rung_key_for", lambda profile=D.RUNG_KEY_PROFILE: "RUNG-KEY-CIPHER")
    D.switch_profile("cafe0123-aaaa", "strong")
    assert posted[-1][1]["llm"]["api_key"] == "ROOM-KEY-CIPHER"


def test_the_switch_and_verify_reads_a_missing_key_as_a_switch_that_did_not_take(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.lanes as L

    def refuse(cid, name, rung=""):
        raise RuntimeError("no key")
    monkeypatch.setattr(L._dispatch, "switch_profile", refuse)
    assert L.switch_and_verify("cid", "last-chance", rung="a>b") is False


# ------------------------------------------------------------------------------------------ the panel card

@pytest.fixture
def panel(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    rs.REGISTRY_FILE = carried.write(tmp_path / "registry.merged.json")
    rs.REQUEST_DIR = str(tmp_path / "requests")
    providers = sys.modules["rigcore.panel.providers"]
    providers.provider_key = lambda: ("DER", "")
    providers.provider_key_block = lambda published: 384
    return rs, providers


def _written(rs, answer):
    return json.load(open(os.path.join(rs.REQUEST_DIR, answer["request"]), encoding="utf-8"))


def test_the_card_saves_the_lane_setting_and_the_place_through_the_same_request(panel):
    rs, _providers = panel
    body, status = rs.provider_request({"provider": "openrouter", "action_kind": "apply",
                                        "lanes": {"paid": "last"}, "lanes_order": "2"})
    assert status == 200
    request = _written(rs, body)
    assert request["lanes"] == {"paid": "last"} and request["lanes_order"] == 2
    assert "lanes_owner" not in request, "the gateway's default is: a person chose it"
    assert not {"paid", "last_chance", "lead"} & set(request), "the three old switches are not written any more"


def test_a_recommendation_tap_is_not_the_owners_choice_and_off_is_a_value(panel):
    rs, _providers = panel
    body, status = rs.provider_request({"provider": "openrouter", "action_kind": "apply", "lanes": {"free": "off"}, "lanes_owner": False})
    assert status == 200 and _written(rs, body)["lanes"] == {"free": "off"} and _written(rs, body)["lanes_owner"] is False
    body, _status = rs.provider_request({"provider": "openrouter", "action_kind": "apply", "lanes": {"paid": False, "free": "all"}})
    assert _written(rs, body)["lanes"] == {"paid": "off", "free": "all"}, "YAML's unquoted off is False: it is `off`"
    body, _status = rs.provider_request({"provider": "openrouter", "action_kind": "apply"})
    assert "lanes" not in _written(rs, body), "a save that says nothing about it changes nothing"


def test_the_three_old_switches_are_refused_and_a_bad_setting_or_place_is_too(panel):
    rs, _providers = panel
    for key, value in (("paid", True), ("last_chance", False), ("lead", True), ("last_chance_order", 2), ("lead_order", 1)):
        body, status = rs.provider_request({"provider": "openrouter", key: value})
        assert status == 400 and "lanes" in body["error"], key
    for bad in ({"free": "sometimes"}, {"cheap": "all"}, {}, "all", {"free": "all", "extra": "off"}):
        body, status = rs.provider_request({"provider": "openrouter", "lanes": bad})
        assert status == 400 and "lanes" in body["error"], bad
    for bad in (0, 100, "x", -1):
        body, status = rs.provider_request({"provider": "openrouter", "lanes": {"paid": "last"}, "lanes_order": bad})
        assert status == 400 and "lanes_order" in body["error"], bad


def test_the_cards_state_is_read_from_the_policy_under_either_name(panel):
    _rs, _providers = panel
    lanes = sys.modules["rigcore.panel.lane_setting"]
    policy = {"last_chance": {"openrouter": 2, "groq": True, "nim": False, "x": None, "y": {"on": False}}}
    state = lanes.marks_of(policy, "last_chance")
    assert state == {"openrouter": 2, "groq": None}
    assert lanes.marks_of({}, "last_chance") == {} and lanes.marks_of({"last_chance": []}, "last_chance") == {}


def test_the_card_shows_what_the_queue_spent_per_room_with_the_rung(panel):
    _rs, providers = panel
    item = {"id": "openrouter", "allowance": "openrouter"}
    snapshot = {"last_chance": {
        "day": [{"room": "cafe0123-aaaa", "provider": "openrouter", "rung": "code>strong>last-chance",
                 "calls": 12, "spend": 0.041},
                {"room": "beef4567-bbbb", "provider": "groq", "rung": "x", "calls": 3, "spend": 0.5}],
        "week": [{"room": "cafe0123-aaaa", "provider": "openrouter", "rung": "code>strong>last-chance",
                  "calls": 40, "spend": 0.2}]}}
    got = providers.last_chance_spend(snapshot, item)
    assert got["day_usd"] == 0.041 and got["week_usd"] == 0.2 and got["day_calls"] == 12
    assert got["rooms"] == [{"room": "cafe0123", "rung": "code>strong>last-chance", "calls": 12, "usd": 0.041}]
    assert providers.last_chance_spend({}, item) is None


# ------------------------------------------------------------------------------------------ provider-apply

def _load_file(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    return module


POLICY_TEXT = """# the policy
enabled:
- nim
- openrouter   # free band

paid:
  openrouter: false   # not paid

# tiers
tiers:
  code:
    want: quality
"""


@pytest.fixture
def apply_tool(tmp_path, monkeypatch):
    tool = _load_file(os.path.join(LITELLM, "provider-apply"), "t_provider_apply_lc")
    policy = tmp_path / "providers.yaml"
    policy.write_text(POLICY_TEXT)
    monkeypatch.setattr(tool, "POLICY", str(policy))
    return tool, policy


def _openrouter():
    registry = json.load(open(REGISTRY, encoding="utf-8"))
    return next(p for p in registry["providers"] if p["id"] == "openrouter")


def test_marking_writes_the_basket_with_its_place_and_keeps_every_comment(apply_tool):
    import yaml
    tool, policy = apply_tool
    said = tool.set_last_chance("openrouter", _openrouter(), True, 2)
    assert said == "last chance: ON for openrouter, place 2 in the queue"
    text = policy.read_text()
    assert yaml.safe_load(text)["last_chance"] == {"openrouter": 2}
    assert "# the policy" in text and "# free band" in text and "# not paid" in text
    assert os.path.exists(str(policy) + ".bak-last-chance")


def test_marking_again_replaces_the_line_and_a_missing_place_goes_to_the_back(apply_tool):
    import yaml
    tool, policy = apply_tool
    tool.set_last_chance("openrouter", _openrouter(), True, 3)
    tool.set_last_chance("openrouter", _openrouter(), True, 1)
    assert yaml.safe_load(policy.read_text())["last_chance"] == {"openrouter": 1}
    said = tool.set_last_chance("groq", {"id": "groq", "allowance": "groq"}, True, None)
    assert "place 2" in said
    assert yaml.safe_load(policy.read_text())["last_chance"] == {"openrouter": 1, "groq": 2}


def test_switching_it_off_keeps_the_entry_as_false_and_a_tie_is_said(apply_tool):
    import yaml
    tool, policy = apply_tool
    tool.set_last_chance("openrouter", _openrouter(), True, 1)
    assert tool.set_last_chance("openrouter", _openrouter(), False, None) == "last chance: OFF for openrouter"
    assert yaml.safe_load(policy.read_text())["last_chance"] == {"openrouter": False}
    tool.set_last_chance("groq", {"id": "groq", "allowance": "groq"}, True, 1)
    said = tool.set_last_chance("openrouter", _openrouter(), True, 1)
    assert "same place as groq" in said


def test_a_request_with_the_mark_is_applied_and_answers_with_the_result_line(apply_tool, tmp_path, monkeypatch):
    tool, policy = apply_tool
    monkeypatch.setattr(tool, "route_check", lambda item, unwritten=(): {"state": "unchecked", "detail": ""})
    monkeypatch.setattr(tool, "plan_check", lambda: ({}, 0))
    monkeypatch.setattr(tool, "register", lambda provider, item: "")
    monkeypatch.setattr(tool, "enable", lambda provider, item: "")
    monkeypatch.setattr(tool, "discover", lambda provider: "ok")
    registry = json.load(open(REGISTRY, encoding="utf-8"))
    known = {p["id"]: p for p in registry["providers"]}
    request = tmp_path / "openrouter-1.json"
    request.write_text(json.dumps({"provider": "openrouter", "action": "apply", "written": int(time.time()),
                                   "last_chance": True, "last_chance_order": 1}))
    out = tool.handle(str(request), known, registry.get("caps") or {}, False)
    assert out["ok"] and "last chance: ON for openrouter, place 1 in the queue" in out["did"]
    bad = tmp_path / "openrouter-2.json"
    bad.write_text(json.dumps({"provider": "openrouter", "action": "apply", "written": int(time.time()),
                               "last_chance": True, "last_chance_order": 500}))
    assert tool.handle(str(bad), known, registry.get("caps") or {}, False)["ok"] is False


# ------------------------------------------------------------------------------------------ the rung key script

class _FakeRoomKeys:
    class RoomKeyError(RuntimeError):
        pass

    GATEWAY = "http://gateway:4000"

    def __init__(self):
        self.keys, self.profiles, self.calls = {}, {}, []

    def call(self, path, body=None, method=None, timeout=45):
        self.calls.append(path)
        if path.startswith("/key/list"):
            return {"keys": [dict(v, key_alias=k) for k, v in self.keys.items()]}
        if path == "/key/generate":
            self.keys[body["key_alias"]] = {"max_budget": body["max_budget"]}
            return {"key": "sk-THE-SECRET-VALUE", "key_alias": body["key_alias"]}
        if path == "/key/delete":
            for alias in body["key_aliases"]:
                self.keys.pop(alias, None)
            return {}
        raise AssertionError(path)

    def _canvas(self, path, body=None, method=None, headers=None, timeout=45):
        name = path.rsplit("/", 1)[-1]
        if method == "DELETE":
            self.profiles.pop(name, None)
            return 200, ""
        if body is not None:
            self.profiles[name] = body
            return 200, ""
        return (200, "{}") if name in self.profiles else (404, "")


def test_the_rung_key_is_minted_once_kept_in_the_canvas_and_never_printed(capsys):
    tool = _load_file(os.path.join(HOST_SCRIPTS, "last-chance-key"), "t_last_chance_key")
    rk = _FakeRoomKeys()
    lines = []
    assert tool.make(rk, 1.5, out=lines.append) == 0
    assert "rung-last-chance" in rk.keys and rk.keys["rung-last-chance"]["max_budget"] == 1.5
    assert rk.profiles["rung-last-chance"]["llm"]["api_key"] == "sk-THE-SECRET-VALUE"
    assert "sk-THE-SECRET-VALUE" not in " ".join(lines) + capsys.readouterr().out
    lines.clear()
    assert tool.make(rk, 1.5, out=lines.append) == 0 and "already provisioned" in lines[0]
    assert rk.calls.count("/key/generate") == 1
    assert tool.make(rk, 3.0, out=lines.append) == 0            # a different cap re-issues the key
    assert rk.calls.count("/key/generate") == 2 and rk.keys["rung-last-chance"]["max_budget"] == 3.0


def test_revoking_removes_both_and_a_refused_profile_leaves_no_live_key():
    tool = _load_file(os.path.join(HOST_SCRIPTS, "last-chance-key"), "t_last_chance_key2")
    rk = _FakeRoomKeys()
    tool.make(rk, 1.0, out=lambda line: None)
    tool.revoke(rk, out=lambda line: None)
    assert rk.keys == {} and rk.profiles == {}
    rk2 = _FakeRoomKeys()
    rk2._canvas = lambda path, body=None, method=None, headers=None, timeout=45: (
        (500, "no") if body is not None else (404, ""))
    assert tool.make(rk2, 1.0, out=lambda line: None) == 1 and rk2.keys == {}
