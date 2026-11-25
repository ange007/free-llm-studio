"""2026-10-18: the fixed prefix of a room (system prompt, workspace skill) is cut by two switches the owner can read and flip.

  - `rooms.lean_prompt_profiles`: the profiles whose NEW rooms launch on `room-system-prompt.j2` (default: one profile);
  - `rooms.repo_context_on_demand`: the `@rig/` sections of the workspace skill are one pointer line, the rest is a file.

The SDK is not importable here: the launch patches run against stand-ins, the real texts and scripts are read from the repo.
"""
import importlib.util
import json
import logging
import os
import re
import subprocess
import sys
import types

import conftest

ROOT = conftest.REPO_ROOT
TOOLS = os.path.join(ROOT, "devtools-stacks", "canvas-workspace", "rig-tools")
TOOL = os.path.join(TOOLS, "canvas_ui_tool.py")
TEMPLATE = os.path.join(ROOT, "devtools-stacks", "oh-skills", "01-workspace.md.tmpl")
sys.path.insert(0, TOOLS)
import on_demand_sections as ods  # noqa: E402
import room_prompt_switch as switch  # noqa: E402


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _store(tmp_path, data):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


# ------------------------------------------------------------------------------------------------ the switches
def test_the_canvas_copy_of_the_defaults_is_the_registrys():
    import rigcore.common.settings as registry

    lean, sections = registry.BY_KEY[switch.LEAN_KEY], registry.BY_KEY[switch.ON_DEMAND_KEY]
    assert (lean.kind, lean.default) == ("text", switch.LEAN_DEFAULT)
    assert (sections.kind, sections.default) == ("bool", switch.ON_DEMAND_DEFAULT)
    assert lean.default == "worker-lib"     # the A/B arm on the profile most rooms run (2026-10-27; worker-app reached 2 of 78 rooms)
    for key in (switch.LEAN_KEY, switch.ON_DEMAND_KEY):
        for language in ("en", "uk"):
            catalogue = _read(os.path.join(ROOT, "devtools-stacks", "rig-core", "rigcore", "i18n", language + ".json"))
            assert '"common.settings.%s.label"' % key in catalogue and '"common.settings.%s.hint"' % key in catalogue


def test_the_default_is_the_ab_arm_worker_lib(tmp_path):
    """Measured 2026-10-26: worker-app as the arm reached 2 of 78 rooms in a week; the others ran worker-lib."""
    none = str(tmp_path / "none.json")
    assert switch.lean_for("worker-lib", none)
    for name in ("worker-app", "worker-site", "reviewer", "default"):
        assert not switch.lean_for(name, none)
    assert not switch.lean_for("", none) and not switch.lean_for(None, none)


def test_a_missing_or_broken_store_means_the_defaults(tmp_path):
    for path in (str(tmp_path / "none.json"), _store(tmp_path, ["not", "a", "dict"])):
        assert switch.lean_profiles(path) == {switch.LEAN_DEFAULT}
        assert switch.on_demand_enabled(path) is True
    (tmp_path / "bad.json").write_text("{half", encoding="utf-8")
    assert switch.lean_for(switch.LEAN_DEFAULT, str(tmp_path / "bad.json"))


def test_the_profile_setting_names_profiles_star_is_all_empty_and_none_are_off(tmp_path):
    def on(value, name):
        return switch.lean_for(name, _store(tmp_path, {switch.LEAN_KEY: value}))

    assert on("worker-app", "worker-app") and not on("worker-app", "worker-lib") and not on("worker-app", "")
    assert on("worker-app, worker-lib", "worker-lib") and on("worker-app,worker-lib", "worker-app")
    assert on("*", "anything") and not on("*", None)
    assert not on("", "worker-app") and not on("none", "worker-app") and not on("   ", "worker-app")
    assert on(["worker-app"], "worker-lib") and not on(["worker-app"], "worker-app")    # a wrong type is the default: worker-lib


def test_the_sections_switch_is_on_unless_the_owner_set_it_false(tmp_path):
    assert switch.on_demand_enabled(_store(tmp_path, {})) is True
    assert switch.on_demand_enabled(_store(tmp_path, {switch.ON_DEMAND_KEY: False})) is False
    assert switch.on_demand_enabled(_store(tmp_path, {switch.ON_DEMAND_KEY: "no"})) is True


# ------------------------------------------------------------------------------------------ the launch patches
FAILED = []          # what the patched launch paths reported through `_launch_failed`


def _resolve_patch(monkeypatch, tmp_path, name="worker-app"):
    """_apply_room_system_prompt against a stand-in conversation_service whose resolver returns a recording agent."""
    class Agent:
        system_prompt_filename = "sdk-default"

        def model_copy(self, update):
            other = Agent()
            other.system_prompt_filename = update["system_prompt_filename"]
            return other

    service = types.ModuleType("openhands.agent_server.conversation_service")
    service._resolve_agent_from_profile = lambda profile_id, *a, **k: (Agent(), "launched", "allowed")
    store = types.ModuleType("openhands.agent_server.persistence.store")
    store.get_agent_profile_store = lambda: types.SimpleNamespace(name_for_id=lambda profile_id: name)
    for module_name in ("openhands", "openhands.agent_server", "openhands.agent_server.persistence"):
        monkeypatch.setitem(sys.modules, module_name, types.ModuleType(module_name))
    sys.modules["openhands.agent_server"].conversation_service = service
    monkeypatch.setitem(sys.modules, "openhands.agent_server.conversation_service", service)
    monkeypatch.setitem(sys.modules, "openhands.agent_server.persistence.store", store)
    monkeypatch.setattr(switch, "prompts_dir", lambda: str(tmp_path / "prompts"))
    ns = conftest.load_symbols_from_script(
        TOOL, ["_apply_room_system_prompt"],
        extra_globals={"_logger": logging.getLogger("rig-test"), "os": os, "sys": sys, "__file__": TOOL,
                       "_launch_failed": lambda name, error: FAILED.append((name, type(error).__name__))})
    return ns["_apply_room_system_prompt"], service


def test_a_named_profile_with_the_template_file_launches_on_it_and_no_other_does(monkeypatch, tmp_path):
    apply_patch, service = _resolve_patch(monkeypatch, tmp_path)
    monkeypatch.setattr(switch, "STORE", _store(tmp_path, {switch.LEAN_KEY: "worker-app"}))
    assert apply_patch().startswith("patched") and apply_patch() == "already applied"
    assert service._resolve_agent_from_profile("id")[0].system_prompt_filename == "sdk-default"        # no template file yet
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / switch.TEMPLATE).write_text("x", encoding="utf-8")
    assert service._resolve_agent_from_profile("id")[0].system_prompt_filename == str(tmp_path / "prompts" / switch.TEMPLATE)
    monkeypatch.setattr(switch, "STORE", _store(tmp_path, {switch.LEAN_KEY: "worker-lib"}))
    assert service._resolve_agent_from_profile("id")[0].system_prompt_filename == "sdk-default"        # read at every launch
    monkeypatch.setattr(switch, "STORE", _store(tmp_path, {switch.LEAN_KEY: ""}))
    assert service._resolve_agent_from_profile("id")[0].system_prompt_filename == "sdk-default"


def test_a_failure_in_the_launch_patch_leaves_the_sdk_prompt(monkeypatch, tmp_path):
    apply_patch, service = _resolve_patch(monkeypatch, tmp_path)
    monkeypatch.setattr(switch, "lean_for", lambda name: 1 / 0)
    apply_patch()
    del FAILED[:]
    assert service._resolve_agent_from_profile("id")[0].system_prompt_filename == "sdk-default"
    assert FAILED == [("room_system_prompt", "ZeroDivisionError")]              # reported, not swallowed at debug level


def _service_1_64(monkeypatch, tmp_path, name="worker-app"):
    """A conversation_service shaped like SDK 1.64: no `_resolve_agent_from_profile`, a launch is launch_source + finalize
    (a frozen LaunchedAgent), and the profile store is behind the `stores` factory the service passes to launch_source."""
    import dataclasses

    class Agent:
        system_prompt_filename = "sdk-default"

        def model_copy(self, update):
            other = Agent()
            other.system_prompt_filename = update["system_prompt_filename"]
            return other

    @dataclasses.dataclass(frozen=True)
    class LaunchedAgent:
        agent: object
        profile: object
        _token: object = None

    profile = types.SimpleNamespace(agent_profile_id="pid-1")
    service = types.ModuleType("openhands.agent_server.conversation_service")
    service.launch_source = lambda request, stores, cipher=None: types.SimpleNamespace(profile=profile)
    service.finalize = lambda source, runtime, **kw: LaunchedAgent(Agent(), source.profile, "token")
    for module_name in ("openhands", "openhands.agent_server"):
        monkeypatch.setitem(sys.modules, module_name, types.ModuleType(module_name))
    sys.modules["openhands.agent_server"].conversation_service = service
    monkeypatch.setitem(sys.modules, "openhands.agent_server.conversation_service", service)
    monkeypatch.setattr(switch, "prompts_dir", lambda: str(tmp_path / "prompts"))
    stores = lambda: types.SimpleNamespace(agent_profiles=types.SimpleNamespace(name_for_id=lambda pid: name))  # noqa: E731
    ns = conftest.load_symbols_from_script(
        TOOL, ["_apply_room_system_prompt"],
        extra_globals={"_logger": logging.getLogger("rig-test"), "os": os, "sys": sys, "__file__": TOOL,
                       "_launch_failed": lambda name, error: FAILED.append((name, type(error).__name__))})
    return ns["_apply_room_system_prompt"], service, stores


def _launch(service, stores):
    return service.finalize(service.launch_source("request", stores, None), "runtime")


def test_on_an_sdk_1_64_style_service_the_prompt_is_set_in_launch_source_and_finalize(monkeypatch, tmp_path):
    apply_patch, service, stores = _service_1_64(monkeypatch, tmp_path)
    monkeypatch.setattr(switch, "STORE", _store(tmp_path, {switch.LEAN_KEY: "worker-app"}))
    assert apply_patch() == "patched openhands.agent_server.conversation_service.launch_source and finalize"
    assert apply_patch() == "already applied"
    assert _launch(service, stores).agent.system_prompt_filename == "sdk-default"          # no template file yet
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / switch.TEMPLATE).write_text("x", encoding="utf-8")
    launched = _launch(service, stores)
    assert launched.agent.system_prompt_filename == str(tmp_path / "prompts" / switch.TEMPLATE)
    assert launched.profile.agent_profile_id == "pid-1" and launched._token == "token"       # the rest of the launch is kept
    monkeypatch.setattr(switch, "STORE", _store(tmp_path, {switch.LEAN_KEY: "worker-lib"}))
    assert _launch(service, stores).agent.system_prompt_filename == "sdk-default"            # read at every launch


def test_on_an_sdk_1_64_style_service_a_failure_leaves_the_sdk_prompt(monkeypatch, tmp_path):
    apply_patch, service, stores = _service_1_64(monkeypatch, tmp_path)
    monkeypatch.setattr(switch, "lean_for", lambda name: 1 / 0)
    apply_patch()
    del FAILED[:]
    assert _launch(service, stores).agent.system_prompt_filename == "sdk-default"
    assert FAILED == [("room_system_prompt", "ZeroDivisionError")]


def test_a_service_with_neither_launch_target_is_reported_missing_not_patched(monkeypatch, tmp_path):
    apply_patch, service, _ = _service_1_64(monkeypatch, tmp_path)
    del service.launch_source, service.finalize
    text = apply_patch()
    assert "missing" in text and not text.startswith("patched")
    shim_state = conftest.load_symbols_from_script(TOOL, ["_shim_state"])["_shim_state"]
    assert shim_state(text) == "failed"                                      # the rig-shims.json report stays honest


class _Loaded:
    def __init__(self, content, trigger=None):
        self.content, self.trigger = content, trigger

    def model_copy(self, update):
        return _Loaded(update.get("content", self.content), self.trigger)


def _skill_patch(monkeypatch, tmp_path, loaded):
    class Skill:
        @classmethod
        def load(cls, path, *args, **kwargs):
            return loaded

    for module_name in ("openhands", "openhands.sdk", "openhands.sdk.skills"):
        monkeypatch.setitem(sys.modules, module_name, types.ModuleType(module_name))
    module = types.ModuleType("openhands.sdk.skills.skill")
    module.Skill = Skill
    monkeypatch.setitem(sys.modules, "openhands.sdk.skills.skill", module)
    monkeypatch.setattr(switch, "prompts_dir", lambda: str(tmp_path / "prompts"))
    ns = conftest.load_symbols_from_script(
        TOOL, ["_project_root", "_apply_on_demand_sections"],
        extra_globals={"_logger": logging.getLogger("rig-test"), "os": os, "sys": sys, "__file__": TOOL})
    ns["_apply_on_demand_sections"]()
    return Skill


def test_the_workspace_skill_goes_through_the_switch_at_every_load(monkeypatch, tmp_path):
    more = tmp_path / "prompts" / "workspace-rules-more.md"
    more.parent.mkdir()
    Skill = _skill_patch(monkeypatch, tmp_path, _Loaded(_read(TEMPLATE)))
    monkeypatch.setattr(switch, "STORE", str(tmp_path / "no-store.json"))
    assert "(more:" not in Skill.load(str(tmp_path / "01-workspace.md")).content, "no file, no pointer"
    more.write_text("x", encoding="utf-8")
    on = Skill.load(str(tmp_path / "01-workspace.md")).content
    assert "(more: %s - read when" % more in on and "outline.py" not in on
    monkeypatch.setattr(switch, "STORE", _store(tmp_path, {switch.ON_DEMAND_KEY: False}))
    off = Skill.load(str(tmp_path / "01-workspace.md")).content
    assert "(more:" not in off and "outline.py" in off and "<!--" not in off


# ------------------------------------------------------------------------------------- the workspace skill itself
def _inline(tmp_path):
    rig = tmp_path / "prompts"
    rig.mkdir(exist_ok=True)
    (rig / "workspace-rules-more.md").write_text("x", encoding="utf-8")
    return ods.apply(_read(TEMPLATE), base_dir=str(tmp_path), rig_dir=str(rig))


def test_the_skill_moves_its_reference_and_keeps_every_safety_rule_inline(tmp_path):
    whole, inline = _read(TEMPLATE), _inline(tmp_path)
    assert len(inline) < len(whole) - 900 and "(more:" in inline and inline.count("(more:") == 1
    # what stays in the prompt: each rule that forbids something, and every rule a room needs before it can see the pointer
    for must in ("Never `grep -r`", "Never open generated or vendored files", "Never run `npm install`",
                 "Never write to git", "Never create files at the project root", "never revert them",
                 "submit_task_outcome_v2", "validate_code", "Do not stop to ask", "PROJECT-MAP.md"):
        assert must in inline, must
    for gone in ("hooks/outline.py", "second identical read", "`undo_edit`", "wrapper refusing shell syntax", "Errno 5"):
        assert gone not in inline and gone in whole, gone
    assert all(word not in "\n".join(ods.extract(whole).values()).lower() for word in ("never", "secret", "credential"))


def test_the_moved_text_is_in_the_file_oh_workspace_skill_writes_and_nowhere_else():
    files = ods.extract(_read(TEMPLATE))
    assert list(files) == ["workspace-rules-more.md"]
    text = files["workspace-rules-more.md"]
    assert text.startswith("## Reference\n") and "<!--" not in text
    for rule in re.findall(r"^(\d+)\. ", text, re.M):
        assert int(rule) > 31, "the reference rules come after every rule that stays inline"
    renderer = _read(os.path.join(ROOT, "devtools-stacks", "host-scripts", "oh-workspace-skill"))
    assert "on_demand_sections.extract(out)" in renderer and "PROMPTS=/root/.openhands-canvas/prompts" in renderer
    assert 'import on_demand_sections' in renderer and "sections stay inline" in renderer      # fails open, says so


def test_the_repo_copy_of_the_skill_is_the_template():
    assert _read(os.path.join(ROOT, "devtools-stacks", "openhands-canvas", "skills", "01-workspace.md")) == _read(TEMPLATE)


def test_the_pointer_is_one_stable_line_whatever_the_room(tmp_path):
    """Prompt caching: the same text for every room and every call, so the prefix stays byte-identical."""
    first = _inline(tmp_path)
    assert first == ods.apply(_read(TEMPLATE), base_dir="/elsewhere", rig_dir=str(tmp_path / "prompts"))
    line = [row for row in first.split("\n") if row.startswith("(more:")][0]
    assert line == ("(more: %s - read when a file read is refused, a tool call is rejected, or the application host answers "
                    "DENIED or Input/output error)" % (tmp_path / "prompts" / "workspace-rules-more.md"))


# ---------------------------------------------------------------------------------- the template and the scripts
def test_the_system_prompt_template_is_the_one_file_every_profile_shares():
    assert switch.TEMPLATE == "room-system-prompt.j2"
    assert os.path.isfile(os.path.join(ROOT, "devtools-stacks", "etc-openhands", switch.TEMPLATE))
    install = _read(os.path.join(ROOT, "rig", "room-prompt-ab.sh"))
    assert "$PROMPTS/room-system-prompt.j2" in install and "<profile>.j2" not in install


def test_the_install_script_is_valid_shell_and_a_dry_run_by_default():
    script = os.path.join(ROOT, "rig", "room-prompt-ab.sh")
    assert subprocess.run(["bash", "-n", script], capture_output=True, check=False).returncode == 0
    text = _read(script)
    assert 'apply=0; [ "${!#}" = "--apply" ] && apply=1' in text
    assert "rooms.lean_prompt_profiles" in text and "rooms.repo_context_on_demand" in text


def _ab():
    spec = importlib.util.spec_from_file_location("prompt_prefix_ab", os.path.join(ROOT, "rig", "prompt-prefix-ab.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _room(tmp_path, cid, created, system, context, profile="worker-app", project="kontrl"):
    path = tmp_path / "conv" / cid.replace("-", "")
    (path / "events").mkdir(parents=True)
    (path / "meta.json").write_text(json.dumps({"conversation_id": cid, "created_at": created, "tags": {
        "agentprofile": profile, "projects": project}}), encoding="utf-8")
    (path / "events" / "event-00000-a.json").write_text(json.dumps({
        "kind": "SystemPromptEvent", "system_prompt": {"type": "text", "text": system},
        "dynamic_context": {"type": "text", "text": context}}), encoding="utf-8")


def test_the_arm_of_a_room_is_read_from_its_own_system_prompt_event(tmp_path):
    ab = _ab()
    sdk, lean = "x <PULL_REQUESTS> y", "x y"
    _room(tmp_path, "a" * 8 + "-0000-0000-0000-" + "0" * 12, "2026-10-19T08:00:00Z", sdk, "ctx")
    _room(tmp_path, "b" * 8 + "-0000-0000-0000-" + "0" * 12, "2026-10-19T09:00:00Z", lean, "ctx (more: /x.md - read when y)", "worker-lib")
    _room(tmp_path, "c" * 8 + "-0000-0000-0000-" + "0" * 12, "2026-10-18T09:00:00Z", lean, "ctx")      # before --since
    rooms = ab.room_arms("2026-10-19", conversations=str(tmp_path / "conv"), profiles_dir=str(tmp_path / "none"))
    assert [(room["profile"], room["arm"]) for room in rooms] == [("worker-app", "sdk/full"), ("worker-lib", "lean/ptr")]
    assert ab.arm_of(True, False) == "lean/full" and ab.arm_of(False, True) == "sdk/ptr"


def test_the_report_compares_arms_on_the_first_call_the_first_ten_and_all_calls():
    ab = _ab()
    old, new = "0" * 8 + "-0000-0000-0000-" + "0" * 12, "1" * 8 + "-0000-0000-0000-" + "0" * 12
    rooms = {old: {"profile": "worker-app", "project": "kontrl", "arm": "sdk/full"},
             new: {"profile": "worker-app", "project": "kontrl", "arm": "lean/ptr"}}
    calls = [(old, "2026-10-19 08:00:0%d" % i, 15000 + i * 100) for i in range(9)] + [(old, "2026-10-19 08:01:00", 40000)]
    calls += [(new, "2026-10-19 09:00:0%d" % i, 13500 + i * 100) for i in range(9)] + [(new, "2026-10-19 09:01:00", 38500)]
    calls += [("2" * 8 + "-0000-0000-0000-" + "0" * 12, "2026-10-19 10:00:00", 99999), (old, "2026-10-19 08:02:00", 0)]   # not ours; empty
    rows = ab.summarize(calls, rooms)
    by = {(row["profile"], row["arm"]): row for row in rows}
    assert by[("*", "sdk/full")]["first_call"] == 15000 and by[("*", "lean/ptr")]["first_call"] == 13500
    assert by[("worker-app", "lean/ptr")]["rooms"] == 1 and by[("worker-app", "sdk/full")]["calls"] == 10
    assert by[("*", "sdk/full")]["first_n"] == 15450 and by[("*", "lean/ptr")]["first_n"] == 13950     # median of the first ten
    assert by[("*", "sdk/full")]["all"] == 15450 and by[("*", "lean/ptr")]["all"] == 13950
    text = ab.report(rows)
    assert "worker-app" in text and "lean/ptr vs sdk/full: first call -1500 tokens (-10.0%)" in text


def test_the_spend_query_asks_only_for_the_agent_lanes_of_these_rooms_and_survives_noise():
    ab = _ab()
    seen = []

    def run(sql):
        seen.append(sql)
        return ("Provided by community-scripts\n" + "a" * 8 + "-0000-0000-0000-" + "0" * 12 + "|2026-10-19 08:00:00.1|15000\nnoise|x|y\n"
                "a" * 8 + "-0000-0000-0000-" + "0" * 12 + "|2026-10-19 08:00:09|abc\n")

    cid = "a" * 8 + "-0000-0000-0000-" + "0" * 12
    rows = ab.spend_rows([cid, "x'; drop table t; --"], "2026-10-19 00:00:00", ab.LANES.split(","), run=run)
    assert rows == [(cid, "2026-10-19 08:00:00.1", 15000)]
    assert "drop table" not in seen[0] and "status = 'success'" in seen[0] and "'code','strong','bulk','reasoning'" in seen[0]
    assert "prompt_tokens >= 5000" in seen[0]          # a title call in the room's session is not its first call
    assert ab.spend_rows([cid], "2026'; --", ["code"], run=run) == [] and len(seen) == 1


def test_the_report_counts_uncached_tokens_and_leaves_out_routes_that_do_not_report_a_cache():
    """The cache before any trim (OPERATOR, "Prompt cache before context trims"): a call is cold when under half of its prompt was cached."""
    ab = _ab()
    cid = "3" * 8 + "-0000-0000-0000-" + "0" * 12
    rooms = {cid: {"profile": "worker-lib", "project": "p", "arm": "lean/ptr"}}
    calls = [(cid, "2026-10-26 08:00:00", 20000, 0), (cid, "2026-10-26 08:00:05", 21000, 19000), (cid, "2026-10-26 08:00:09", 22000, 20000),
             (cid, "2026-10-26 08:00:12", 23000, None), (cid, "2026-10-26 08:00:15", 24000)]            # unreported, and an old three-field row
    row = {(r["profile"], r["arm"]): r for r in ab.summarize(calls, rooms)}[("*", "lean/ptr")]
    assert (row["calls"], row["reported"], row["cold"], row["uncached"], row["uncached_sum"]) == (5, 3, 1, 2000, 24000)
    assert "reported      3 calls, p50 uncached   2000, cold  33.3%" in ab.report([row])
    got = ab.spend_rows([cid], "2026-10-19 00:00:00", ["code"],
                        run=lambda sql: "%s|2026-10-26 08:00:00|20000|0\n%s|2026-10-26 08:00:01|20000|\n" % (cid, cid))
    assert got == [(cid, "2026-10-26 08:00:00", 20000, 0), (cid, "2026-10-26 08:00:01", 20000, None)]
