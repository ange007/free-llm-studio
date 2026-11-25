"""rig-prompts-2026-10-04-bridge-made-rooms-skip-the-worker-and-reviewer-profiles.

Every room the bridge created started from the canvas's global settings: reviewer f2f056fd got the worker skill
(`01-workspace`: "make the first change within 30 steps"), `00-defaults`, `ws-steps`, five keyword skills (25,877
chars), the ask tool, the outbox hint and 41 tools, under a brief that says "you change nothing".

Now `start_conversation(agent_profile=...)` builds the room from a canvas agent profile (`reviewer`, `resolver`, or
the predecessor's own `worker-*`), created idle, put on its lane with the rig's spend headers, then briefed. The
profile itself is written by `canvas-worker-profiles` from the `roles` section of worker-tool-profiles.json.
"""
import io
import json
import os

import conftest
import pytest

PROFILES = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "etc-openhands", "worker-tool-profiles.json")
WRITER = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "canvas-worker-profiles")
CID = "11111111-2222-3333-4444-555555555555"


@pytest.fixture
def canvas(tmp_path):
    b, router = conftest.load_bridge(tmp_path)
    calls = []
    router.routes["oh_get:/agent-profiles"] = lambda **kw: {"profiles": [
        {"name": "reviewer", "id": "p-rev"}, {"name": "resolver", "id": "p-res"}, {"name": "worker-lib", "id": "p-lib"}]}

    def create(body):
        calls.append(("create", body))
        return {"id": body["conversation_id"]}
    router.routes["oh_post:/conversations"] = create
    b.canvas_agent_settings = lambda *a, **kw: calls.append(("settings",)) or {"llm": {}}
    b.canvas_hooks = lambda: {"pre_tool_use": []}
    b.oh_patch = lambda path, body: calls.append(("patch", path, body))

    def any_get(endpoint, **kw):
        if endpoint.startswith("/conversations/"):
            return {"agent": {"llm": {"model": "litellm_proxy/plan", "usage_id": "agent", "num_retries": 5}},
                    "tags": {}, "workspace": {"working_dir": "/workspace/.worktrees/x/pie-js"}}
        raise AssertionError(endpoint)
    router.default_get = any_get
    original = router.resolve

    def resolve(key, *args, **kwargs):
        if key.startswith("oh_get:/conversations/"):
            return any_get(key[len("oh_get:"):])
        if key.startswith("oh_post:/conversations/") and key.endswith("/switch_llm"):
            calls.append(("switch_llm", args[0]))
            return {}
        if key.startswith("oh_post:/conversations/") and key.endswith("/goal"):
            calls.append(("goal", args[0]))
            return {}
        return original(key, *args, **kwargs)
    router.resolve = resolve
    b.send_message = lambda cid, text: calls.append(("message", text))
    b.push_secrets = lambda cid: None
    b.arm_conversation = lambda cid: None
    b.snapshot_tree = lambda cid, projects: None
    b.room_key_for = lambda cid: "gAAAAAtoken"
    return b, calls


def test_a_reviewer_is_built_from_its_profile_idle_then_put_on_its_lane_then_briefed(canvas):
    b, calls = canvas
    conv = b.start_conversation("REVIEW BRIEF", title="r", projects=["components/pie-js"], tools_profile="review",
                                needs_claim=False, force=True, extra_tools=[{"name": "submit_review_v2"}],
                                work_dir="/workspace/.worktrees/x/pie-js", no_topic=True,
                                agent_profile="reviewer", tier="review")
    kinds = [c[0] for c in calls]
    (body,) = [c[1] for c in calls if c[0] == "create"]
    assert body["agent_profile_id"] == "p-rev" and "agent_settings" not in body
    assert "initial_message" not in body                         # created idle
    assert [t["name"] for t in body["client_tools"]] == ["submit_review_v2"]   # no ask tool, no outcome tool
    assert body["tags"] == {"agentprofile": "reviewer"}
    assert "settings" not in kinds                                # never the global settings
    switch = [c[1] for c in calls if c[0] == "switch_llm"][0]["llm"]
    # the profile's other settings survive the switch; its retries are the rig's fail-fast number (2026-10-06)
    assert switch["model"] == "litellm_proxy/review" and switch["num_retries"] == __import__("rigcore.common.config", fromlist=["x"]).SDK_LLM_RETRIES
    assert switch["api_key"] == "gAAAAAtoken"
    assert switch["extra_headers"]                                # the rig spend metadata rides along
    assert kinds.index("switch_llm") < kinds.index("goal") < kinds.index("message")
    messages = [c[1] for c in calls if c[0] == "message"]
    assert messages == ["REVIEW BRIEF"]                           # no outbox hint
    assert conv["rig_lane"] == "review"


def test_a_role_profile_the_canvas_does_not_offer_refuses_the_room_never_the_settings(canvas):
    b, calls = canvas
    import rigcore.dispatch as D
    with pytest.raises(D.RoomNotBuilt):
        b.start_conversation("x", title="t", tools_profile="review", needs_claim=False, force=True, no_topic=True,
                             agent_profile="reviewer-gone", role="reviewer")
    assert [c for c in calls if c[0] in ("create", "settings")] == []


def test_only_a_person_room_gets_the_outbox_hint_and_the_ask_tool(canvas):
    b, calls = canvas
    import rigcore.room as RM
    RM.is_panel_room = lambda cid: cid == "panel-parent"
    assert b.chat_room("", None, False, None) is True
    assert b.chat_room("p-lib", None, False, None) is False          # profile-built
    assert b.chat_room("", "review", False, None) is False           # a reviewer
    assert b.chat_room("", None, True, None) is False                # no topic
    assert b.chat_room("", None, False, "panel-parent") is False     # a panel task's lineage


def test_heirs_clean_rounds_and_findings_rooms_take_the_predecessors_worker_profile(canvas):
    b, calls = canvas
    import rigcore.dispatch as D
    import rigcore.handover as H
    import rigcore.review.fixround as F
    import rigcore.review.start as S
    D._canvas.oh_get = lambda endpoint, **kw: {"tags": {"agentprofile": "worker-lib"}}
    assert b.heir_profile("x") == "worker-lib"
    D._canvas.oh_get = lambda endpoint, **kw: {"tags": {"agentprofile": "default"}}
    assert b.heir_profile("x") == "default"                          # a worker room's heir keeps its profile
    D._canvas.oh_get = lambda endpoint, **kw: {"tags": {}}
    assert b.heir_profile("x") == ""                                 # a chat room's heir keeps the settings
    D._canvas.oh_get = lambda endpoint, **kw: {"tags": {"agentprofile": "default"}}
    # 2026-10-06: a panel task's room made before the worker profiles existed (tag `default`, or none) passed
    # its profile on: 13 of 14 recent pie-js rooms were such heirs and paid 40-43k tokens before step one.
    D._canvas.oh_get = lambda endpoint, **kw: {"tags": {"agentprofile": "default", "task": "t", "project": "components/pie-js"}}
    assert b.heir_profile("x") == "worker-lib"
    D._canvas.oh_get = lambda endpoint, **kw: {"tags": {"task": "t", "project": "libs/@foundation"}}
    assert b.heir_profile("x") == "worker-lib"
    D._canvas.oh_get = lambda endpoint, **kw: {"tags": {"agentprofile": "default", "task": "t", "project": "vicus"}}
    assert b.heir_profile("x") == "default"                                 # an application is not guessed at
    D._canvas.oh_get = lambda endpoint, **kw: {"tags": {"agentprofile": "worker-site", "task": "t", "project": "components/pie-js"}}
    assert b.heir_profile("x") == "worker-site"                      # a task that asked for the browser keeps it
    for module, name in ((H, "_hand_over"), (F, "findings_task")):
        src = open(module.__file__, encoding="utf-8").read()
        body = src.split("def %s(" % name, 1)[1].split("\ndef ", 1)[0]
        assert 'role="heir"' in body, name                      # the profile is `profile_for("heir", ...)`, chosen in `room_spec`
    src = open(S.__file__, encoding="utf-8").read().split("def start_reviewer(", 1)[1].split("\ndef ", 1)[0]
    assert 'role="reviewer"' in src and "tier=lane" in src
    import rigcore.merge.conflicts as K
    src = open(K.__file__, encoding="utf-8").read().split("def dispatch_conflict_resolver(", 1)[1]
    assert 'role="resolver"' in src.split("\ndef ", 1)[0]


def test_a_panel_heir_is_tagged_so_panel_only_rules_follow_it(canvas):
    b, calls = canvas
    import rigcore.room as RM
    seen = {}
    RM._canvas.oh_get = lambda endpoint, **kw: {"tags": {"task": "t", "agentprofile": "worker-lib"}}
    RM._canvas.oh_patch = lambda path, body: seen.update(body)
    assert RM.tag_panel_lineage("heir")
    assert seen["tags"] == {"task": "t", "agentprofile": "worker-lib", "lineage": "panel"}


def test_the_role_profiles_are_lean():
    conf = json.load(io.open(PROFILES, encoding="utf-8"))
    reviewer, resolver = conf["roles"]["reviewer"], conf["roles"]["resolver"]
    assert reviewer["tools"] == ["terminal"] and "file_editor" not in reviewer["tools"]
    assert reviewer["serverkit"] == ["run_tests", "run_unit_spec", "validate_code"]
    assert reviewer["keep_skills"] == [] and reviewer["suffix_file"] == ""
    assert resolver["keep_skills"] == [] and "file_editor" in resolver["tools"]
    assert reviewer["canvas_profile"] == "reviewer" and resolver["canvas_profile"] == "resolver"


@pytest.mark.parametrize("legacy", [True, False])
def test_the_profile_writer_disables_every_skill_for_a_role_and_keeps_the_workers(tmp_path, monkeypatch, legacy):
    conf_path = tmp_path / "profiles.json"
    conf = json.load(io.open(PROFILES, encoding="utf-8"))
    suffix = tmp_path / "suffix.md"
    suffix.write_text("## Operator rules\n", encoding="utf-8")
    conf["suffix_file"] = str(suffix)
    conf_path.write_text(json.dumps(conf), encoding="utf-8")
    posted = {}
    skills = ["00-defaults", "01-workspace", "agents", "claude", "ws-steps", "ws-tests"]

    def req(path, method="GET", body=None, tolerate=()):
        if path == "/settings":
            return {"agent_settings": {"agent_context": {}, "mcp_config": {"serverkit": {"url": "http://sk/mcp"}}}}
        if path.startswith("/settings/mcp/"):
            return {}
        if path == "/agent-profiles/default":
            return {"profile": dict({"llm_profile_ref": "plan", "disabled_skills": []},
                                    **({"enable_sub_agents": True, "enable_switch_llm_tool": True} if legacy else {}))}
        if path == "/skills":
            return {"skills": [{"name": s} for s in skills]}
        if path == "/agent-profiles/default/materialize":
            return {"resolved_skills": []}
        if path.endswith("/materialize"):
            name = path.split("/")[2]
            keep = [s for s in skills if s not in posted.get(name, {}).get("disabled_skills", skills)]
            return {"valid": True, "resolved_mcp_config_keys": [posted[name]["mcp_server_refs"][0]],
                    "resolved_skills": keep}
        if path.startswith("/agent-profiles/") and method == "POST":
            posted[path.split("/")[2]] = body
            return {}
        if path.startswith("/agent-profiles/"):
            return {}
        raise AssertionError(path)
    ns = conftest.load_symbols_from_script(
        WRITER, ["BASE", "CANVAS_CONF", "canvas_file", "CONF", "SUFFIX_PATCH", "SUFFIX_MARK", "PROJECTS_ROOT", "render",
                 "project_dirs", "skill_names", "ensure_mcp", "suffix_text", "mcp_url", "RETIRED", "schema_is_legacy", "main"],
        {"re": __import__("re"), "io": io, "json": json, "os": os, "sys": __import__("sys"), "urllib": __import__("urllib.parse"), "rigconf": __import__("rigconf"),
         "_projectlist": __import__("rigcore.common.projectlist", fromlist=["list_projects"])})
    ns["req"] = req
    ns["get_url"] = lambda url, tolerate=(): {"sdk_version": "1.49.3" if legacy else "1.64.1"} if url.endswith("/server_info") else {}
    ns["CONF"] = str(conf_path)
    ns["PROJECTS_ROOT"] = str(tmp_path / "none")
    assert ns["main"]([]) == 0
    assert set(posted) == {"worker-lib", "worker-lib-site", "worker-app", "worker-site", "reviewer", "resolver"}
    assert set(posted["reviewer"]["disabled_skills"]) == set(skills)            # not even 01-workspace
    assert posted["reviewer"]["system_message_suffix"] == ""
    assert posted["reviewer"]["mcp_server_refs"] == ["serverkit-review"]
    if legacy:                                  # SDK 1.49: the old pair is written
        assert posted["reviewer"]["enable_sub_agents"] is False and posted["reviewer"]["enable_switch_llm_tool"] is False
        assert "enable_classify_and_switch_llm_tool" not in posted["reviewer"]
    else:                                       # SDK 1.64: extra="forbid", the old pair must not be sent
        assert not {"enable_sub_agents", "enable_switch_llm_tool"} & set(posted["reviewer"])
        assert posted["reviewer"]["enable_classify_and_switch_llm_tool"] is False
        assert not {"enable_sub_agents", "enable_switch_llm_tool"} & set(posted["worker-lib"])
        assert "task_tool_set" in [t["name"] for t in posted["worker-lib"]["tools"]]
    assert [t["name"] for t in posted["reviewer"]["tools"]] == ["terminal"]
    assert "01-workspace" not in posted["worker-lib"]["disabled_skills"]
    assert posted["worker-lib"]["system_message_suffix"] == "## Operator rules"


def test_with_no_key_to_switch_with_the_room_keeps_its_profiles_llm_and_is_still_briefed(canvas):
    b, calls = canvas
    import rigcore.dispatch as D
    D.room_key_for = lambda cid: ""
    D._config.LITELLM_KEY = ""
    b.start_conversation("BRIEF", title="r", tools_profile="review", needs_claim=False, force=True,
                         work_dir="/workspace/.worktrees/x/pie-js", no_topic=True, agent_profile="reviewer",
                         tier="review")
    kinds = [c[0] for c in calls]
    assert "switch_llm" not in kinds and ("message", "BRIEF") in calls
