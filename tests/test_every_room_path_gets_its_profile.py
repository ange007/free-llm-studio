"""rig-room-2026-10-14-a-clean-round-room-gets-no-test-tools.

Clean-round rooms ba8ed6fb and 391e548c (libs/@foundation) were built from the canvas default tool set - no `run_npm_script` - because the
heir's profile was read from `tags.project`, which an heir does not carry (it carries `projects`), and an application's heir was given "".
Now one choice (`dispatch.profile_for`) never answers "" for a worker room, and `create_room` refuses to create any room that is not a
person's chat room without a profile.
"""
import os

import conftest
import pytest

CID = "11111111-2222-3333-4444-555555555555"
HOOKS = {"pre_tool_use": [{"hooks": [{"command": "guard"}]}]}


@pytest.fixture
def D(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as dispatch
    dispatch.starting_instruction = lambda: ""
    dispatch._canvas.body_unknown_keys = lambda body: None
    import json
    table = json.load(open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "etc-openhands", "worker-tool-profiles.json")))
    dispatch.worker_table = lambda: table
    dispatch.agent_profiles = lambda fresh=False: ({"default": "p-def", "worker-lib": "p-lib", "reviewer": "p-rev", "resolver": "p-res"}, "")
    return dispatch


def _heir_of(D, monkeypatch, tags):
    monkeypatch.setattr(D._canvas, "oh_get", lambda path, **kw: {"tags": tags})
    return D.heir_profile("pred")


def test_an_heir_that_carries_only_projects_is_still_a_library_worker(D, monkeypatch):
    assert _heir_of(D, monkeypatch, {"projects": "libs/@foundation", "task": "t"}) == "worker-lib"       # the shape of ba8ed6fb
    assert _heir_of(D, monkeypatch, {"projects": "libs/@foundation", "agentprofile": "worker-lib"}) == "worker-lib"


def test_an_application_heir_keeps_a_profile_and_only_a_persons_chat_heir_keeps_the_settings(D, monkeypatch):
    assert _heir_of(D, monkeypatch, {"projects": "vicus", "task": "t"}) == "default"        # chosen like the panel's room, never ""
    assert _heir_of(D, monkeypatch, {"projects": "vicus", "agentprofile": "default"}) == "default"
    assert _heir_of(D, monkeypatch, {"projects": "vicus", "source": "panel-dispatch"}) == "default"
    assert _heir_of(D, monkeypatch, {"projects": "vicus"}) == ""                              # a person's chat room
    monkeypatch.setattr(D._canvas, "oh_get", lambda path, **kw: (_ for _ in ()).throw(RuntimeError("down")))
    assert D.heir_profile("pred") is None                                                    # unreadable: not "the settings"


@pytest.mark.parametrize("role", ["task", "heir", "reviewer", "resolver"])
def test_no_room_but_a_persons_chat_is_created_without_a_profile(D, monkeypatch, role):
    posted = []
    monkeypatch.setattr(D, "agent_profiles", lambda fresh=False: ({}, ""))              # the canvas offers nothing
    monkeypatch.setattr(D, "heir_profile", lambda cid: None)
    spec = D.room_spec(role, "b", ["vicus"], inherit_from="pred" if role == "heir" else None, hook_config=HOOKS, room_cid=CID)
    with pytest.raises(D.RoomNotBuilt):
        D.create_room(spec, post=lambda path, body: posted.append(body) or {"id": CID}, settings={"llm": {}})
    assert posted == []


def test_a_chat_room_is_still_built_from_the_settings(D):
    posted = []
    spec = D.room_spec("chat", "b", [], hook_config=HOOKS, room_cid=CID)
    D.create_room(spec, post=lambda path, body: posted.append(body) or {"id": CID}, settings={"llm": {}})
    assert "agent_settings" in posted[0] and "agent_profile_id" not in posted[0]


def test_each_path_passes_a_profile_and_never_the_settings(D, monkeypatch):
    posted = []
    post = lambda path, body: posted.append(body) or {"id": body["conversation_id"]}
    monkeypatch.setattr(D, "provision_room", lambda *a, **kw: {})
    monkeypatch.setattr(D, "request_room_key", lambda *a, **kw: {})
    monkeypatch.setattr(D._canvas, "oh_patch", lambda *a, **kw: None)
    for role, project, want in (("task", "libs/x", "p-lib"), ("heir", "libs/x", "p-lib"), ("reviewer", "libs/x", "p-rev"),
                                ("resolver", "libs/x", "p-res")):
        spec = D.room_spec(role, "b", [project], hook_config=HOOKS, room_cid=CID, key=False)
        D.create_room(spec, post=post, settings={"llm": {}})
        assert posted[-1]["agent_profile_id"] == want and "agent_settings" not in posted[-1], role
    # a heir of a worker-profile room whose profile the canvas has since dropped degrades to `default`, not to the settings
    monkeypatch.setattr(D, "agent_profile_id", lambda name, fresh=False: "")
    spec = D.room_spec("heir", "b", ["vicus"], agent_profile="worker-gone", hook_config=HOOKS, room_cid=CID, key=False)
    D.create_room(spec, post=post, settings={"llm": {}})
    assert posted[-1]["agent_profile_id"] == "p-def"
    # a reviewer never degrades to a profile with more tools
    spec = D.room_spec("reviewer", "b", ["vicus"], agent_profile="reviewer", hook_config=HOOKS, room_cid=CID, key=False)
    with pytest.raises(D.RoomNotBuilt):
        D.create_room(spec, post=post, settings={"llm": {}})


def test_every_creation_path_names_its_role_and_only_the_builder_posts_the_create():
    root = conftest.REPO_ROOT
    stacks = os.path.join(root, "devtools-stacks")
    read = lambda *p: conftest.read_source(os.path.join(stacks, *p))
    body = lambda text, name: text.split("def %s(" % name, 1)[1].split("\ndef ", 1)[0]
    assert 'role="heir"' in body(read("rig-core", "rigcore", "handover.py"), "_hand_over")
    assert 'role="heir"' in body(read("rig-core", "rigcore", "review", "fixround.py"), "findings_task")
    assert 'role="reviewer"' in body(read("rig-core", "rigcore", "review", "start.py"), "start_reviewer")
    assert 'role="resolver"' in body(read("rig-core", "rigcore", "merge", "conflicts.py"), "dispatch_conflict_resolver")
    assert '"task", "", [project]' in read("host-scripts", "review-server") and "agent_settings" not in read("host-scripts", "review-server").split(
        "_dispatch.room_spec(", 1)[1].split("_dispatch.create_room(", 1)[0]
    for path in ("rigcore/handover.py", "rigcore/lanes.py", "rigcore/gate/rounds.py", "rigcore/review/start.py", "rigcore/review/fixround.py", "rigcore/merge/conflicts.py"):
        assert 'post("/conversations"' not in read("rig-core", *path.split("/")) and "oh_post(\"/conversations\"" not in read("rig-core", *path.split("/")), path


# ------------------------------------------------------------------------------------------------ the audit
def test_the_audit_raises_one_urgent_notice_for_a_worker_room_with_no_test_tool(tmp_path):
    audit = conftest.load_room_outcome_audit(tmp_path)
    sent, errors = [], {
        "w1": [{"kind": "AgentErrorEvent", "tool_name": "run_npm_script", "error": "Tool 'run_npm_script' not found. Available tools: terminal, file_editor"}],
        "w2": [{"kind": "AgentErrorEvent", "error": "Tool 'something_else' not found"}], "w3": []}
    audit.call = lambda url, *a, **kw: {"items": errors[url.split("/conversations/")[1].split("/")[0]]}
    audit.rig_notify = lambda text, *a, **kw: sent.append((text, kw))
    audit.save = lambda data: None
    rooms = [{"id": cid, "execution_status": "running", "tags": {"task": "t", "agentprofile": "default"}} for cid in ("w1", "w2", "w3")]
    rooms.append({"id": "r1", "execution_status": "running", "tags": {"reviewof": "w1"}})
    known = {}
    audit.report_rooms_without_test_tools(rooms, known)
    audit.report_rooms_without_test_tools(rooms, known)                       # once per room
    assert len(sent) == 1 and sent[0][1]["urgent"] is True and sent[0][1]["room"] == "w1" and "run_npm_script" in sent[0][0]
