"""rig-core-2026-10-07-every-flow-has-one-builder, steps 2-5: one create body, one profile choice, one lane owner, one key and header.

The live bug that started it: a panel dispatch with a standing instruction set dropped `agent_profile_id` and built the room from the
global settings ("agent profile NOT applied", 4 times, the last on 2026-10-06; room 4e08d1e3 ran with the full 40-43k prefix instead of
`worker-lib`). The bridge sent both through `agent_launch_additions`, so the canvas accepts them together - and now there is one builder.
"""
import json

import conftest
import pytest

CID = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def D(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as dispatch
    dispatch.starting_instruction = lambda: "STAND BY THE OWNER"
    return dispatch


def _spec(D, role="task", **kw):
    kw.setdefault("hook_config", {"pre_tool_use": [{"hooks": [{"command": "guard"}]}]})
    kw.setdefault("room_cid", CID)
    return D.room_spec(role, "the brief", kw.pop("projects", ["vicus"]), **kw)


# ------------------------------------------------------------------------------------------------ the standing instruction
def test_a_room_built_from_a_profile_carries_the_standing_instruction_beside_it_never_instead(D):
    D.worker_table = lambda: {}          # the host's live table must not decide this test: no `need_tools` offered here (see below)
    spec = _spec(D, agent_profile="worker-lib", profile_id="p-lib", native_tree=True, tags={"source": "panel-dispatch", "task": "t"})
    body = D.create_body(spec, "p-lib", spec.hook_config)
    assert body["agent_profile_id"] == "p-lib"
    assert body["agent_launch_additions"] == {"system_message_suffix_append": "STAND BY THE OWNER"}
    assert "agent_settings" not in body and "initial_message" not in body          # created idle, the brief goes separately
    assert body["tags"] == {"source": "panel-dispatch", "task": "t", "agentprofile": "worker-lib"}
    assert body["max_iterations"] == D._config.TASK_ITERATIONS and body["worktree"] is True
    assert [t["name"] for t in body["client_tools"]] == [D._outcome.OUTCOME_TOOL_SPEC["name"]]
    assert body["hook_config"] == spec.hook_config and body["conversation_id"] == CID


def test_a_profile_the_table_offers_need_tools_to_gets_it_beside_the_outcome_tool(D):
    D.worker_table = lambda: {"need_tools": {"offered_to": ["worker-lib"], "sets": {"browser": {"worker-lib": "worker-lib-site"}}}}
    spec = _spec(D, agent_profile="worker-lib", profile_id="p-lib", native_tree=True, tags={"source": "panel-dispatch", "task": "t"})
    names = [t["name"] for t in D.create_body(spec, "p-lib", spec.hook_config)["client_tools"]]
    assert names == [D._outcome.OUTCOME_TOOL_SPEC["name"], D._needtools.NEED_TOOLS_SPEC["name"]]


def test_no_standing_instruction_means_no_launch_additions(D):
    D.starting_instruction = lambda: ""
    spec = _spec(D, agent_profile="worker-lib", profile_id="p")
    assert "agent_launch_additions" not in D.create_body(spec, "p", spec.hook_config)


def test_the_panel_no_longer_has_a_builder_of_its_own():
    text = conftest.read_source(conftest.REVIEW_SERVER_PATH)
    for gone in ("def dispatch_agent_settings", "def agent_profile_for", "def dispatch_agent_profile", "def worker_tool_profile",
                 "def dispatch_hook_config", '"max_iterations": 300', "agent profile NOT applied"):
        assert gone not in text, gone
    assert "_dispatch.create_room(" in text and "_dispatch.profile_for(" in text


# ------------------------------------------------------------------------------------------------ the spec
def test_a_role_decides_its_profile_its_step_limit_and_the_name_its_spend_rows_carry(D):
    reviewer = D.room_spec("reviewer", "b", ["vicus"], title="review", task="t-slug", room_cid=CID)
    assert reviewer.agent_profile == "reviewer" and reviewer.iterations == D._config.REVIEW_ITERATIONS and reviewer.task == "t-slug"
    resolver = D.room_spec("resolver", "b", ["vicus"], room_cid=CID)
    assert resolver.agent_profile == "resolver" and resolver.iterations == D._config.CONFLICT_ITERATIONS
    chat = D.room_spec("chat", "hello  there\nworld", [], room_cid=CID)
    assert chat.agent_profile == "" and chat.iterations is None and chat.task == "hello there world"     # no task file: the title or text
    assert D.room_spec("chat", "b", [], max_iterations=7, room_cid=CID).iterations == 7


def test_an_heir_keeps_its_predecessors_lane_and_profile_and_task_name(D, monkeypatch):
    monkeypatch.setattr(D._room, "conversation_model", lambda cid: "litellm_proxy/strong-fb1")
    monkeypatch.setattr(D._canvas, "oh_get", lambda path, **kw: {"tags": {"agentprofile": "worker-app", "task": "t", "project": "kontrl"}})
    rows = [{"alias": a} for a in ("code", "strong", "last-chance")] + [{"alias": "plan-paid", "costs": True}, {"alias": "mistral-big", "costs": True}]
    monkeypatch.setattr(D._gateway, "litellm_tiers", lambda *a, **kw: rows)
    heir = D.room_spec("heir", "b", ["kontrl"], inherit_from="pred", task="t-slug", room_cid=CID)
    assert (heir.lane, heir.agent_profile, heir.task) == ("strong", "worker-app", "t-slug")
    pay = D.room_spec("heir", "b", ["kontrl"], inherit_from="pred", room_cid=CID)
    monkeypatch.setattr(D._room, "conversation_model", lambda cid: "litellm_proxy/last-chance")
    assert D.room_spec("heir", "b", ["kontrl"], inherit_from="pred", room_cid=CID).lane == "code"    # money is never inherited: the heir starts on the first rung
    monkeypatch.setattr(D._room, "conversation_model", lambda cid: "litellm_proxy/mistral-big")
    assert D.room_spec("heir", "b", ["kontrl"], inherit_from="pred", room_cid=CID).lane == "code"    # nor a lane the gateway marks paid
    monkeypatch.setattr(D._room, "conversation_model", lambda cid: "litellm_proxy/gone-lane")
    assert D.room_spec("heir", "b", ["kontrl"], inherit_from="pred", room_cid=CID).lane == "code"    # nor one the gateway does not list
    monkeypatch.setattr(D._room, "conversation_model", lambda cid: "litellm_proxy/strong")
    monkeypatch.setattr(D._gateway, "litellm_tiers", lambda *a, **kw: [])
    assert D.room_spec("heir", "b", ["kontrl"], inherit_from="pred", room_cid=CID).lane == ""        # gateway unreadable: the profile's own lane
    monkeypatch.setattr(D._gateway, "litellm_tiers", lambda *a, **kw: rows)
    assert pay.lane == "strong"
    assert D.room_spec("heir", "b", ["kontrl"], inherit_from="pred", lane="code", room_cid=CID).lane == "code"   # an explicit lane wins


def test_one_function_chooses_the_profile_for_every_role(D):
    table = json.load(open(conftest.os.path.join(conftest.REPO_ROOT, "devtools-stacks", "etc-openhands", "worker-tool-profiles.json")))
    pick = lambda *a, **kw: D.profile_for(*a, table=table, **kw)[0]
    assert pick("heir", "libs/x", {"task": True}, "worker-site") == "worker-site"       # its predecessor's own
    assert pick("heir", "components/y", {"task": True}, "default") == "worker-lib"       # a library task, whatever its tag
    assert pick("heir", "vicus", {"task": True}, "default") == "default"                  # an application's heir keeps its predecessor's profile
    assert pick("heir", "libs/x", {"task": True}, "") == "worker-lib"                    # an heir with no tag is still a library worker
    assert pick("heir", "vicus", {"task": False}, "") == ""                               # only a person's chat room's heir keeps the settings
    assert pick("chat", "libs/x") == ""
    assert pick("task", "vicus", {}, "", ("php",), ("vicus",)) == "worker-app"
    assert pick("task", "vicus", {"tools": "default"}, "", ("php",), ("vicus",)) == "default"


# ------------------------------------------------------------------------------------------------ the lane owner
def test_the_lane_owner_has_one_ladder_one_model_string_and_one_heir_rule():
    import rigcore.common.ladder as L
    assert L.lane_model("litellm_proxy/code", "strong") == "litellm_proxy/strong"
    assert L.lane_model("", "reasoning-fb2") == "litellm_proxy/reasoning"                 # a fallback link is never a place to live
    assert L.lane_model("openai/glm", "fast") == "openai/fast"
    assert L.next_lane("code") == "strong" and L.next_lane("strong") == "" and L.next_lane("plan-paid") == ""      # money is never "next"
    assert L.next_lane("code", "reasoning") == "reasoning"
    served = ["review", "code", "strong", "plan-paid", "last-chance"]
    assert L.heir_lane("litellm_proxy/review-fb1", served) == "review" and L.heir_lane("litellm_proxy/last-chance", served) == "code"
    assert L.heir_lane("litellm_proxy/plan-paid", served) == "code"                                                 # money is never inherited
    assert L.heir_lane("litellm_proxy/mistral-big", served + ["mistral-big"], paid=["mistral-big"]) == "code"       # nor any lane the gateway marks paid
    assert L.heir_lane("litellm_proxy/gone", served) == "code" and L.heir_lane("litellm_proxy/code", None) == ""  # not listed: the first rung; gateway unreadable: the profile
    big = "Rework app/A.php app/B.php app/C.php app/D.php."
    assert L.heir_lane("litellm_proxy/last-chance", served, text=big) == "code"                                      # else what a new task would get
    assert L.heir_lane("litellm_proxy/last-chance", served, text="---\nlane: review\n---\nx") == "review"          # a routed task keeps its routing
    assert L.first_lane(big, ["code", "strong"]) == ("code", L.first_rung(big)[1])                                  # a large task is split, not started on strong
    assert L.first_lane(big, ["strong"])[0] == "" and L.first_lane(big, None)[0] == ""
    assert L.first_lane("fix a label", ["code", "strong"])[0] == "code"


def test_every_escalation_asks_the_same_ladder(tmp_path):
    b, _router = conftest.load_bridge(tmp_path)
    import rigcore.lanes as lanes
    rows = [{"alias": "code"}, {"alias": "strong"}, {"alias": "plan-paid", "costs": True, "budget": 5.0}]
    assert lanes.next_rung("litellm_proxy/code", rows) == "strong"
    assert lanes.next_rung("strong", rows) is None                                          # the paid reserve opens only through rotate_worker
    assert lanes.next_rung("plan-paid", rows) is None
    both = rows + [{"alias": "last-chance", "costs": True, "budget": 5.0}]
    assert lanes.next_rung("strong", both) is None and lanes.next_rung("litellm_proxy/code", both) == "strong"
    assert lanes.next_rung("strong", [{"alias": "last-chance", "costs": True}]) is None
    assert lanes.next_rung("code", [{"alias": "code"}]) is None                            # a rung the gateway does not list
    import rigcore.review.escalate as escalate
    assert escalate.escalation_lane(rows) == "strong"
    assert escalate.escalation_lane([{"alias": "code"}, {"alias": "last-chance", "costs": True, "budget": 5.0}]) == "reasoning"   # no `strong`: never the last rung
    assert not hasattr(lanes, "stronger_tier") and not hasattr(escalate, "ESCALATION_LANES")
    import rigcore.dispatch as D
    assert not hasattr(D, "LAST_CHANCE_LANE")                                              # defined once, in the ladder


# ------------------------------------------------------------------------------------------------ the key and the header
class Keys:
    def __init__(self, fail=False):
        self.fail, self.calls = fail, []

    def mint(self, cid, task="", project=""):
        self.calls.append(("mint", cid, task, project))
        if self.fail:
            raise RuntimeError("gateway down")
        return "sk-room", "room-11111111-" + task

    def remember(self, cid, value, model="", base_url=""):
        self.calls.append(("remember", cid, model))

    def revoke(self, cid):
        self.calls.append(("revoke", cid))


def _canvas(landed=True):
    log = []

    def get(path):
        log.append(("get", path))
        switched = [c[2]["llm"] for c in log if c[0] == "post" and c[1].endswith("/switch_llm")]
        usage = switched[-1]["usage_id"] if (landed and switched) else "default"
        return {"agent": {"llm": {"model": "litellm_proxy/code", "usage_id": usage, "num_retries": 5,
                                  "extra_headers": ({"x-litellm-spend-logs-metadata": "{}"} if landed and any(c[0] == "post" for c in log) else {})}}}

    def post(path, body):
        log.append(("post", path, body))
        return {}
    return get, post, log


def test_a_room_gets_its_own_key_its_lane_and_the_one_spend_header(D):
    keys, (get, post, log) = Keys(), _canvas()
    done = D.provision_room(CID, "strong", "the-task", "vicus", keys=keys, key_required=True, get=get, post=post, verify_landed=True)
    (switch,) = [c[2]["llm"] for c in log if c[:2] == ("post", "/conversations/%s/switch_llm" % CID)]
    assert switch["model"] == "litellm_proxy/strong" and switch["api_key"] == "sk-room"
    assert switch["num_retries"] == D._config.SDK_LLM_RETRIES and switch["usage_id"] == D.switch_usage_id("strong", rung="room-11111111-the-task")   # a fresh registry id per key
    said = json.loads(switch["extra_headers"]["x-litellm-spend-logs-metadata"])
    assert said == {"caller": "room", "via": "header", "room": CID, "task": "the-task", "project": "vicus"}
    assert done == {"lane": "strong", "keyed": "room-11111111-the-task", "key_why": ""}
    assert ("remember", CID, "litellm_proxy/strong") in keys.calls
    assert any(c[:2] == ("post", "/conversations/%s/secrets" % CID) for c in log)


def test_a_failed_mint_refuses_a_room_that_must_be_keyed_and_lets_another_run_on_the_shared_key(D, monkeypatch):
    get, post, _log = _canvas()
    with pytest.raises(D.RoomRefused) as refused:
        D.provision_room(CID, "", "t", "vicus", keys=Keys(fail=True), key_required=True, get=get, post=post)
    assert refused.value.kind == "key" and refused.value.cid == CID
    monkeypatch.setattr(D, "room_key_for", lambda cid: "")
    monkeypatch.setattr(D._config, "LITELLM_KEY", "shared")
    done = D.provision_room(CID, "", "t", "vicus", keys=Keys(fail=True), key_required=False, get=get, post=post)
    assert done["keyed"] == "" and "gateway down" in done["key_why"]


def test_a_switch_that_answers_200_and_does_nothing_revokes_the_key(D):
    keys, (get, post, _log) = Keys(), _canvas(landed=False)
    with pytest.raises(RuntimeError, match="first-write-wins"):
        D.provision_room(CID, "", "t", "vicus", keys=keys, key_required=True, get=get, post=post, verify_landed=True)
    assert ("revoke", CID) in keys.calls


def test_the_create_is_retried_on_a_5xx_only(D, monkeypatch):
    monkeypatch.setattr(D._config, "CREATE_BACKOFF", 0)
    spec = _spec(D, agent_profile="worker-lib", profile_id="p", native_tree=True)
    monkeypatch.setattr(D, "provision_room", lambda *a, **kw: {"lane": "", "keyed": "", "key_why": ""})
    monkeypatch.setattr(D, "request_room_key", lambda *a, **kw: None)

    class Err(Exception):
        def __init__(self, code):
            self.code = code

    calls, swept = [], []

    def post(path, body):
        calls.append(path)
        if len(calls) < 3:
            raise Err(500)
        return {"id": CID}
    assert D.create_room(spec, post=post, on_retry=swept.append)["id"] == CID
    assert len(calls) == 3 and swept == [1, 2, 3]
    calls.clear()

    def refuse(path, body):
        calls.append(path)
        raise Err(422)
    with pytest.raises(Err):
        D.create_room(spec, post=refuse)
    assert len(calls) == 1


def test_a_retried_native_tree_create_uses_a_new_conversation_id_each_attempt(D, monkeypatch):
    monkeypatch.setattr(D._config, "CREATE_BACKOFF", 0)
    monkeypatch.setattr(D, "provision_room", lambda *a, **kw: {"lane": "", "keyed": "", "key_why": ""})
    monkeypatch.setattr(D, "request_room_key", lambda *a, **kw: None)

    class Err(Exception):
        code = 500
    for native in (True, False):
        spec = _spec(D, agent_profile="worker-lib", profile_id="p", native_tree=native)
        ids, swept = [], []

        def post(path, body):
            ids.append(body["conversation_id"])
            if len(ids) < 3:
                raise Err()
            return {"id": body["conversation_id"]}
        created = D.create_room(spec, post=post, on_retry=swept.append)
        assert swept == [1, 2, 3]
        if native:
            assert len(set(ids)) == 3 and ids[0] == CID and created["id"] == ids[-1] == spec.room_cid     # a half-made tree is under the old id
        else:
            assert set(ids) == {CID}                                                                       # no tree, nothing leaked: same id


def test_a_guard_the_canvas_did_not_store_refuses_the_room(D, monkeypatch):
    monkeypatch.setattr(D, "provision_room", lambda *a, **kw: {"lane": "", "keyed": "", "key_why": ""})
    monkeypatch.setattr(D, "request_room_key", lambda *a, **kw: None)
    spec = _spec(D, agent_profile="worker-lib", profile_id="p", native_tree=True)
    with pytest.raises(D.RoomRefused) as refused:
        D.create_room(spec, post=lambda path, body: {"id": CID}, verify=lambda cid: "its meta.json cannot be read")
    assert refused.value.kind == "guard"


def test_the_one_header_builder_names_the_parent_of_a_sub_agent(D):
    said = json.loads(D._gateway.spend_metadata("subagent", room="r", task="t", project="p", parent="room-1")["x-litellm-spend-logs-metadata"])
    assert said["parent"] == "room-1" and said["task"] == "t" and said["project"] == "p" and said["caller"] == "subagent"


def test_a_bridge_room_gets_its_key_from_the_panel_and_runs_on_the_shared_key_when_there_is_none(D, monkeypatch):
    spec = _spec(D, agent_profile="worker-lib", profile_id="p", native_tree=True, lane="strong", task="t")
    asked = []
    monkeypatch.setattr(D, "request_room_key", lambda cid, lane, task, project: asked.append((cid, lane, task, project)) or
                        {"ok": True, "lane": "strong", "keyed": "room-1", "key_why": ""})
    monkeypatch.setattr(D, "provision_room", lambda *a, **kw: pytest.fail("the panel already did it"))
    created = D.create_room(spec, post=lambda path, body: {"id": CID})
    assert asked == [(CID, "strong", "t", "vicus")]
    assert (created["keyed"], created["rig_lane"], D.key_state(created)) == ("room-1", "strong", "room-1")
    monkeypatch.setattr(D, "request_room_key", lambda *a: None)
    monkeypatch.setattr(D, "provision_room", lambda *a, **kw: {"lane": "strong", "keyed": "", "key_why": "no key of its own"})
    created = D.create_room(spec, post=lambda path, body: {"id": CID})
    assert D.key_state(created) == "no: no key of its own" and created["rig_lane"] == "strong"
