"""`model-plan` lists seven gateway callbacks in litellm_settings.callbacks, and they were seven copies of one body (a module that is
installed, a handler name, sometimes `rpm_gate` it replaces, sometimes a place at the head). It is `ensure_callback` and a table now
(`callback_rows`, `hook_callbacks`); these pin what each of the seven copies did, so the one body does it for all of them.

The files the callbacks name are fixtures under tmp_path: the planner checks that a module exists beside the config before it lists it.
"""
import os
import sys

import conftest


def _plan(tmp_path, monkeypatch):
    module = conftest.load_model_plan(tmp_path)
    here = tmp_path / "installed"
    here.mkdir()
    for name in ("LOCAL_WINDOW_MODULE", "STREAM_DEADLINE_MODULE", "CHAIN_DEADLINE_MODULE", "LANE_WAIT_MODULE", "QUOTA_GATE_MODULE",
                 "LAST_CHANCE_GATE_MODULE", "LEAD_GATE_MODULE", "ROOM_GATE_MODULE", "ROOM_STICKY_MODULE", "SESSION_HEADER_MODULE"):
        path = here / (name.lower()[:-len("_module")] + ".py")
        path.write_text("handler = None\n")
        monkeypatch.setattr(module, name, str(path))
    # the pinned core's modelplan/moves.json does not list the task-analysis names, so the forwarding module cannot patch them: patch the owner
    task_analysis = here / "task_analysis.py"
    task_analysis.write_text("handler = None\n")
    monkeypatch.setattr(sys.modules["modelplan.settings"], "TASK_ANALYSIS_MODULE", str(task_analysis))
    return module


def _callbacks(cfg):
    return cfg["litellm_settings"]["callbacks"]


def test_a_handler_is_appended_once_and_only_when_its_module_is_installed(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    present = tmp_path / "quota_gate.py"
    present.write_text("handler = None\n")
    cfg = {"litellm_settings": {"callbacks": ["strip_thinking.handler"]}}
    assert module.ensure_callback(cfg, str(present), "quota_gate.handler") is True
    assert _callbacks(cfg) == ["strip_thinking.handler", "quota_gate.handler"]
    assert module.ensure_callback(cfg, str(present), "quota_gate.handler") is False, "already listed: nothing changes"
    assert _callbacks(cfg) == ["strip_thinking.handler", "quota_gate.handler"]
    untouched = {"litellm_settings": {"callbacks": ["a.handler"]}}
    assert module.ensure_callback(untouched, str(tmp_path / "missing.py"), "quota_gate.handler") is False
    assert untouched == {"litellm_settings": {"callbacks": ["a.handler"]}}
    bare = {}
    assert module.ensure_callback(bare, str(tmp_path / "missing.py"), "quota_gate.handler") is False and bare == {}, "no module: not even a section is made"


def test_a_gate_goes_first_and_a_replacement_takes_the_place_of_what_it_replaces(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    present = tmp_path / "gate.py"
    present.write_text("handler = None\n")
    cfg = {"litellm_settings": {"callbacks": ["a.handler", "b.handler"]}}
    assert module.ensure_callback(cfg, str(present), "gate.handler", first=True) is True
    assert _callbacks(cfg) == ["gate.handler", "a.handler", "b.handler"]
    assert module.ensure_callback(cfg, str(present), "gate.handler", first=True) is False
    swap = {"litellm_settings": {"callbacks": ["a.handler", "rpm_gate.handler", "b.handler"]}}
    assert module.ensure_callback(swap, str(present), "lane_wait.handler", replace="rpm_gate.handler") is True
    assert _callbacks(swap) == ["a.handler", "lane_wait.handler", "b.handler"], "in its place, never both"
    both = {"litellm_settings": {"callbacks": ["lane_wait.handler", "rpm_gate.handler"]}}
    assert module.ensure_callback(both, str(present), "lane_wait.handler", replace="rpm_gate.handler") is True
    assert _callbacks(both) == ["lane_wait.handler"]


def test_one_callback_given_as_a_string_and_an_empty_section_are_lists_like_any_other(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    present = tmp_path / "gate.py"
    present.write_text("handler = None\n")
    single = {"litellm_settings": {"callbacks": "a.handler"}}
    assert module.ensure_callback(single, str(present), "gate.handler") is True and _callbacks(single) == ["a.handler", "gate.handler"]
    empty = {"litellm_settings": None}
    assert module.ensure_callback(empty, str(present), "gate.handler") is True and _callbacks(empty) == ["gate.handler"]


def test_the_table_lists_the_eleven_in_the_order_the_planner_always_did(tmp_path, monkeypatch):
    module = _plan(tmp_path, monkeypatch)
    rows = module.callback_rows()
    assert [handler for _file, handler, _options, _sentence in rows] == [
        module.LOCAL_WINDOW_CALLBACK, module.STREAM_DEADLINE_CALLBACK, module.CHAIN_DEADLINE_CALLBACK, "last_chance_gate.handler",
        "lead_gate.handler", module.ROOM_GATE_CALLBACK, module.LANE_WAIT_CALLBACK, module.ROOM_STICKY_CALLBACK, module.SESSION_HEADER_CALLBACK, module.QUOTA_GATE_CALLBACK,
        "task_analysis.handler"]
    options = {handler: opts for _file, handler, opts, _sentence in rows}
    assert options["last_chance_gate.handler"] == {"first": True} and options["lead_gate.handler"] == {"first": True}
    assert options[module.LANE_WAIT_CALLBACK] == {"replace": module.RPM_GATE_CALLBACK}
    assert options[module.QUOTA_GATE_CALLBACK] == {} and options[module.ROOM_STICKY_CALLBACK] == {} and options[module.LOCAL_WINDOW_CALLBACK] == {}
    assert options[module.SESSION_HEADER_CALLBACK] == {}
    for module_file, _handler, _options, sentence in rows:
        assert module_file.startswith(str(tmp_path)) and sentence.startswith("   ")


def test_hooking_a_config_says_one_sentence_per_change_and_nothing_the_second_time(tmp_path, monkeypatch):
    module = _plan(tmp_path, monkeypatch)
    cfg = {"litellm_settings": {"callbacks": ["rpm_gate.handler", "strip_thinking.handler"]}}
    said = []
    module.hook_callbacks(cfg, say=said.append)
    assert len(said) == 11
    assert set(_callbacks(cfg)[:3]) == {"last_chance_gate.handler", "lead_gate.handler", module.ROOM_GATE_CALLBACK}, \
        "the gates lead: they decide different lanes"
    assert "rpm_gate.handler" not in _callbacks(cfg) and "lane_wait.handler" in _callbacks(cfg)
    assert _callbacks(cfg)[-3:] == [module.LOCAL_WINDOW_CALLBACK, module.STREAM_DEADLINE_CALLBACK, module.CHAIN_DEADLINE_CALLBACK] \
        or all(h in _callbacks(cfg) for h in (module.LOCAL_WINDOW_CALLBACK, module.STREAM_DEADLINE_CALLBACK, module.CHAIN_DEADLINE_CALLBACK))
    again = []
    snapshot = list(_callbacks(cfg))
    module.hook_callbacks(cfg, say=again.append)
    assert again == [] and _callbacks(cfg) == snapshot


def test_a_gate_whose_rules_module_is_not_loaded_is_not_listed(tmp_path, monkeypatch):
    """`last_chance_hooked` and `lead_hooked` answered False without the owner module (`last_chance()` / `lead()` None): so does the table."""
    module = _plan(tmp_path, monkeypatch)
    monkeypatch.setattr(module, "last_chance", lambda: None)
    monkeypatch.setattr(module, "lead", lambda: None)
    handlers = [handler for _file, handler, _options, _sentence in module.callback_rows()]
    assert "last_chance_gate.handler" not in handlers and "lead_gate.handler" not in handlers and len(handlers) == 9
    assert os.path.basename(module.LANE_WAIT_MODULE) == "lane_wait.py"
