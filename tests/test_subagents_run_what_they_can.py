"""2026-10-06, 119 delegations: the bash-runner sub-agent had only `terminal`; the sandbox has no PHP, no `sk-run`, and
`npm install` is refused there, so 0 of 65 install requests succeeded and 35 hit the 30-iteration limit. Two fixes are pinned
here: (a) the definition now carries the ServerKit tools (a sub-agent inherits none of its room's MCP servers, so they must be
in its own definition) and tells it to stop at once on a job none of them runs, and the room-facing text no longer suggests
delegating install/test jobs to it; (b) a sub-agent's LLM calls carry the parent room in the spend metadata.
"""
import json
import logging
import os
import types

import conftest

STACKS = os.path.join(conftest.REPO_ROOT, "devtools-stacks")
DEFS = [os.path.join(STACKS, "oh-subagents", "bash_runner.md"), os.path.join(STACKS, "openhands", "oh-subagents", "bash_runner.md")]
SKILLS = [os.path.join(STACKS, "openhands-canvas", "skills", "side-calls", "SKILL.md"),
          os.path.join(STACKS, "openhands", "skills", "side-calls", "SKILL.md")]
TOOL = os.path.join(STACKS, "canvas-workspace", "rig-tools", "canvas_ui_tool.py")


def _front(path):
    import yaml
    text = open(path, encoding="utf-8").read()
    head, body = text.split("\n---\n", 1)
    return yaml.safe_load(head.lstrip("-\n")), body


def test_the_bash_runner_can_reach_the_serverkit_tools_that_install_test_and_build():
    meta, body = _front(DEFS[0])
    assert meta["mcp_servers"]["serverkit"]["url"].endswith(":8933/mcp")
    assert meta["tools"] == ["terminal"]
    for verb in ("install_deps", "run_tests", "run_npm_script"):
        assert verb in body, verb
    assert "cannot run here" in body, "a job nothing can run is refused up front instead of looped on"
    assert "dependency installation" not in meta["description"], "no longer sells what its terminal cannot do"


def test_both_copies_of_every_changed_file_are_the_same():
    assert open(DEFS[0], encoding="utf-8").read() == open(DEFS[1], encoding="utf-8").read()
    assert open(SKILLS[0], encoding="utf-8").read() == open(SKILLS[1], encoding="utf-8").read()


def test_the_room_skill_no_longer_suggests_delegating_install_or_test_jobs_to_the_bash_runner():
    text = open(SKILLS[0], encoding="utf-8").read()
    line = [chunk for chunk in text.split("- `") if chunk.startswith("bash_runner")][0]
    assert "NOT for installing" in line and "install_deps" in line and "test_runner" in line
    assert "conversation_ai_command" in text


def test_the_install_refusal_names_a_tool_the_room_has_not_a_command_it_lacks():
    source = open(os.path.join(STACKS, "canvas-workspace", "deny-npm-install.py"), encoding="utf-8").read()
    assert "ask for `sk-run install`" not in source and "install_deps(app, worktree)" in source


# --------------------------------------------------------------------------------------- (b) spend metadata

def _ns():
    return conftest.load_symbols_from_script(
        TOOL, ["SPEND_HEADER", "_subagent_spend_headers", "_with_parent_spend_header", "_parent_llm_from_frames"],
        extra_globals={"json": json, "sys": __import__("sys"), "logging": logging})


class FakeLLM:
    def __init__(self, extra_headers=None, api_key=None):
        self.extra_headers = extra_headers
        self.api_key = api_key

    def model_copy(self, update):
        clone = FakeLLM(self.extra_headers, self.api_key)
        for name, value in update.items():
            setattr(clone, name, value)
        return clone


ROOM_HEADER = {"x-litellm-spend-logs-metadata": json.dumps({"caller": "room", "via": "header", "room": "r00m1234", "task": "t-9"})}


def test_a_sub_agent_profile_inherits_the_parent_rooms_metadata():
    ns = _ns()
    got = ns["_with_parent_spend_header"](FakeLLM(None), FakeLLM(dict(ROOM_HEADER)))
    said = json.loads(got.extra_headers["x-litellm-spend-logs-metadata"])
    assert said["room"] == "r00m1234" and said["task"] == "t-9"
    assert said["caller"] == "subagent" and said["parent_caller"] == "room"


def test_nothing_is_invented_for_a_parent_with_no_room_and_other_headers_are_kept():
    ns = _ns()
    profile = FakeLLM({"x-other": "1"})
    assert ns["_with_parent_spend_header"](profile, FakeLLM(None)) is profile
    assert ns["_with_parent_spend_header"](profile, FakeLLM({"x-litellm-spend-logs-metadata": "not json"})) is profile
    no_room = {"x-litellm-spend-logs-metadata": json.dumps({"caller": "mcp-tier"})}
    assert ns["_with_parent_spend_header"](profile, FakeLLM(no_room)) is profile
    kept = ns["_with_parent_spend_header"](profile, FakeLLM(dict(ROOM_HEADER)))
    assert kept.extra_headers["x-other"] == "1" and profile.extra_headers == {"x-other": "1"}, "the stored profile is not mutated"


def test_the_parent_is_found_as_the_factorys_llm_argument_while_the_profile_loads():
    ns = _ns()
    parent = FakeLLM(dict(ROOM_HEADER))

    def load():
        return ns["_parent_llm_from_frames"]()

    def _factory(llm, profile_name="bulk"):
        return load()

    assert _factory(parent) is parent

    def not_a_factory(llm):
        return load()

    assert not_a_factory(parent) is None, "an unrelated caller is not mistaken for the sub-agent factory"


def test_the_profile_store_load_applies_it_after_the_cipher():
    source = open(TOOL, encoding="utf-8").read()
    load_body = source.split("def load(self, name", 1)[1].split("_cipher = cipher", 1)[0]
    assert "_parent_llm_from_frames()" in load_body and "_with_parent_spend_header(loaded, parent)" in load_body
    assert "except Exception" in load_body, "fail open: the profile as stored"


def test_a_sub_agent_bills_the_parent_rooms_key_and_keeps_its_own_lane():
    ns = _ns()
    profile = FakeLLM(None, api_key="shared-bridge-key")
    got = ns["_with_parent_spend_header"](profile, FakeLLM(dict(ROOM_HEADER), api_key="room-key"))
    assert got.api_key == "room-key" and profile.api_key == "shared-bridge-key", "the stored profile is not mutated"
    keyless = ns["_with_parent_spend_header"](profile, FakeLLM(dict(ROOM_HEADER)))
    assert keyless.api_key == "shared-bridge-key", "a parent with no key leaves the profile's own"
    assert ns["_with_parent_spend_header"](profile, FakeLLM(None, api_key="room-key")) is profile, "no room, no key swap"
