"""2026-10-06 independent review of the bridge and canvas, items 1-4 (the parts testable without a canvas).

1. `switch_llm` is first-write-wins per `usage_id` (SDK `LocalConversation.switch_llm`), and the bridge sent one fixed
   id, so the second switch of a room answered 200 and changed nothing: `-> strong не приліпилось (спроба 2/2)` for
   96a5463c, d26bb8f8, f87a8e05. One id per target; and when a switch still cannot stick, the round starts in a
   clean-round heir on the target lane instead of staying on the weak model.
2. `pick_recommended_attempt` never read the test result: a red attempt was recommended over a green one.
3. The condenser gets its own lane (`canvas_ui_tool._apply_condenser_lane`).
4. A revoked key is asked about once (`canvas_ui_tool._RevokedKeyMemory`).
"""
import logging
import os
import sys
import types

import pytest

import conftest

TOOL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace", "rig-tools", "canvas_ui_tool.py")
TIERS = [{"alias": "code", "model": "x"}, {"alias": "strong", "model": "y"}]


# ---------------------------------------------------------------------------------------------- 1. switch ids

def test_every_switch_target_is_a_first_write_in_the_sdk_registry(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as D
    registry, models = {}, []

    def post(path, body=None, *a, **k):          # the SDK's rule: an existing usage_id keeps the cached LLM
        llm = body["llm"]
        registry.setdefault(llm["usage_id"], llm["model"])
        models.append(registry[llm["usage_id"]])
        return {}
    monkeypatch.setattr(D._backend, "is_canvas", lambda: True)
    monkeypatch.setattr(D._config, "LITELLM_URL", "http://gateway:4000")
    monkeypatch.setattr(D._canvas, "oh_post", post)
    monkeypatch.setattr(D, "room_key_for", lambda cid: "K")
    D.switch_profile("cid", "reasoning")
    D.switch_profile("cid", "strong")
    D.switch_profile("cid", "plan")
    assert models == ["litellm_proxy/reasoning", "litellm_proxy/strong", "litellm_proxy/plan"]


def _wire(bridge, monkeypatch, heir):
    b = bridge.module
    b.project_policy = lambda projects: "auto-review"
    seen = {"sent": [], "heir_asked": []}
    b.deliver_review = lambda cid, branch, note, projects=None: seen["sent"].append(cid) or True
    b.card_note = lambda cid, text: None
    import rigcore.lanes as L
    import rigcore.review.fixround as F
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: TIERS)
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: "strong" if cid == "heir-room" else "code")
    monkeypatch.setattr(L, "switch_and_verify", lambda cid, name, tries=2, rung="": False)
    monkeypatch.setattr(F._hooks, "request_clean_round",
                        lambda parent, note, switched, lane: seen["heir_asked"].append((switched, lane)) or heir)
    return b, seen


def test_a_switch_that_cannot_stick_starts_the_round_in_a_heir_on_the_target_lane(bridge, monkeypatch):
    b, seen = _wire(bridge, monkeypatch, heir="heir-room")
    cid = "96a5463c-like"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "auto_fix_rounds": 1, "rounds_split": 1,
                      "fix_rounds_history": [{"round": 1, "lane": None, "model": "code"}],
                      "review_findings": [{"text": "still broken"}]})
    assert b.auto_fix_round(cid) is True
    assert seen["heir_asked"] == [(True, "strong")], "the heir is asked for on the lane the switch could not reach"
    assert seen["sent"] == [], "the findings are not also pushed into the weak room"
    hist = b.recall_goal("heir-room")["fix_rounds_history"][-1]
    assert hist["lane"] == "strong" and "switch_failed" not in hist


def test_no_heir_means_the_old_behaviour_the_round_on_the_current_lane(bridge, monkeypatch):
    b, seen = _wire(bridge, monkeypatch, heir=None)
    cid = "parked-like"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "auto_fix_rounds": 1, "rounds_split": 1,
                      "fix_rounds_history": [{"round": 1, "lane": None, "model": "code"}],
                      "review_findings": [{"text": "still broken"}]})
    assert b.auto_fix_round(cid) is True
    assert seen["sent"] == [cid]
    assert b.recall_goal(cid)["fix_rounds_history"][-1]["switch_failed"] == "strong"


# ---------------------------------------------------------------------------------------------- 2. attempts

def test_a_red_attempt_never_beats_a_green_one(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    red = {"cid": "a4f8069b", "merge_ok": False, "reviewed": True, "test_green": False, "updated": 900, "ahead": 3}
    green = {"cid": "96a5463c", "merge_ok": False, "reviewed": False, "test_green": True, "updated": 100, "ahead": 2}
    assert rs.pick_recommended_attempt([red, green])["cid"] == "96a5463c"
    assert rs.pick_recommended_attempt([green, red])["cid"] == "96a5463c"


def test_a_green_run_outranks_recency_and_unmeasured_rules_are_unchanged(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    new = {"cid": "new", "test_green": None, "updated": 900}
    old_green = {"cid": "old", "test_green": True, "updated": 100}
    assert rs.pick_recommended_attempt([new, old_green])["cid"] == "old"
    assert rs.pick_recommended_attempt([new, {"cid": "old2", "test_green": None, "updated": 100}])["cid"] == "new"
    mergeable = {"cid": "m", "merge_ok": True, "test_green": None, "updated": 1}
    assert rs.pick_recommended_attempt([old_green, mergeable])["cid"] == "m"
    only_red = [{"cid": "r1", "test_green": False, "updated": 1}, {"cid": "r2", "test_green": False, "updated": 2}]
    assert rs.pick_recommended_attempt(only_red)["cid"] == "r2", "with no green anywhere, red is not penalised"


# ---------------------------------------------------------------------------------------------- 3. condenser

class _Llm:
    def __init__(self, model):
        self.model = model

    def model_copy(self, update):
        return _Llm(update.get("model", self.model))


class _Cond:
    def __init__(self, llm):
        self.llm = llm

    def model_copy(self, update):
        return _Cond(update.get("llm", self.llm))


def _sdk_settings(monkeypatch):
    class Settings:
        def build_condenser(self, llm):
            return _Cond(llm)
    mod = types.ModuleType("openhands.sdk.settings.model")
    mod.LLMSummarizingCondenserSettings = Settings
    parent = types.ModuleType("openhands.sdk.settings")
    parent.model = mod
    for name, module in (("openhands", types.ModuleType("openhands")),
                         ("openhands.sdk", types.ModuleType("openhands.sdk")),
                         ("openhands.sdk.settings", parent),
                         ("openhands.sdk.settings.model", mod)):
        monkeypatch.setitem(sys.modules, name, module)
    return Settings


def _tool(names):
    return conftest.load_symbols_from_script(TOOL, names,
                                             extra_globals={"_logger": logging.getLogger("rig-test"), "os": os})


def test_the_condenser_runs_on_its_own_lane_and_keeps_everything_else(monkeypatch):
    Settings = _sdk_settings(monkeypatch)
    monkeypatch.setenv("RIG_CONDENSER_LANE", "plan")
    ns = _tool(["_apply_condenser_lane"])
    assert ns["_apply_condenser_lane"]().startswith("patched")
    assert Settings().build_condenser(_Llm("litellm_proxy/code")).llm.model == "litellm_proxy/plan"
    assert Settings().build_condenser(_Llm("openai/x")).llm.model == "openai/x", "not a gateway alias: left alone"
    assert ns["_apply_condenser_lane"]() == "already applied"


def test_without_the_setting_the_sdk_is_untouched(monkeypatch):
    Settings = _sdk_settings(monkeypatch)
    monkeypatch.delenv("RIG_CONDENSER_LANE", raising=False)
    ns = _tool(["_apply_condenser_lane"])
    assert "unset" in ns["_apply_condenser_lane"]()
    assert Settings().build_condenser(_Llm("litellm_proxy/code")).llm.model == "litellm_proxy/code"


# ---------------------------------------------------------------------------------------------- 4. revoked keys

# The body the live gateway sends for a revoked key (measured 2026-10-13). The journal says "not found in db";
# the response does not, and a fake body copied from the journal is why the memory matched nothing.
GATEWAY_401 = ('{"error":{"message":"Authentication Error, Invalid proxy server token passed. Received API Key = '
               'sk-..., Key Hash (Token) =05f6f9ef. Unable to find token in cache or `LiteLLM_VerificationTokenTable`",'
               '"type":"token_not_found_in_db","param":"key"}}')


class _Resp:
    def __init__(self, status, text):
        self.status_code, self.text = status, text


def test_a_revoked_key_is_asked_about_once():
    asked = []

    class Real:
        def get(self, url, headers=None, **kw):
            asked.append(headers["Authorization"])
            return _Resp(401, GATEWAY_401)
    ns = _tool(["_RevokedKeyMemory", "_GATEWAY_KEY_GONE"])
    shim = ns["_RevokedKeyMemory"](Real())
    shim.get("http://g/v1/model/info", headers={"Authorization": "Bearer sk-dead"})
    with pytest.raises(RuntimeError):
        shim.get("http://g/v1/model/info", headers={"Authorization": "Bearer sk-dead"})
    shim.get("http://g/v1/model/info", headers={"Authorization": "Bearer sk-other"})
    assert asked == ["Bearer sk-dead", "Bearer sk-other"]


def test_only_a_not_found_401_is_remembered():
    class Real:
        n = 0

        def get(self, url, headers=None, **kw):
            Real.n += 1
            return _Resp(401, "something else") if Real.n < 3 else _Resp(200, "{}")
    ns = _tool(["_RevokedKeyMemory", "_GATEWAY_KEY_GONE"])
    shim = ns["_RevokedKeyMemory"](Real())
    for _ in range(3):
        shim.get("u", headers={"Authorization": "Bearer sk-k"})
    assert Real.n == 3


def test_a_revoked_key_is_remembered_across_workers_and_restarts(tmp_path):
    """Measured 2026-10-10: 26 agent-server workers each asked about every revoked key once (26 asks a key)."""
    path = str(tmp_path / "dead")
    asked = []

    class Real:
        def get(self, url, headers=None, **kw):
            asked.append(headers["Authorization"])
            return _Resp(401, GATEWAY_401)
    ns = _tool(["_RevokedKeyMemory", "_GATEWAY_KEY_GONE"])
    first, second = ns["_RevokedKeyMemory"](Real(), path), ns["_RevokedKeyMemory"](Real(), path)
    first.get("u", headers={"Authorization": "Bearer sk-dead"})
    with pytest.raises(RuntimeError):                    # another worker: learned from the file, never asked
        second.get("u", headers={"Authorization": "Bearer sk-dead"})
    with pytest.raises(RuntimeError):                    # a restart: a new object, the same file
        ns["_RevokedKeyMemory"](Real(), path).get("u", headers={"Authorization": "Bearer sk-dead"})
    assert asked == ["Bearer sk-dead"]
    assert "sk-dead" not in open(path).read()            # hashes only
