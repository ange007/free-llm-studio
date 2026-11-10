"""2026-10-06, 48 h of rooms: pie-js rooms condensed every 8-15 actions against 36-42 in vicus and php-foundation.

The condenser's `max_tokens` counts the whole prompt (tool schemas and skills too). The settings carry 45000, sized
for a worker profile (15-18k tokens before step one). A room built from the settings starts at 40-43k, so it had
2-5k of working history before the next condensation. Two things changed: an heir of a task room in a library tree
takes the worker profile (`test_bridge_rooms_get_role_profiles.py`), and a settings-built room's trigger is raised
by the measured difference (this file).
"""
import io
import os

import conftest


def _dispatch(tmp_path, monkeypatch, condenser):
    conftest.load_bridge(tmp_path)
    import rigcore.dispatch as D

    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return {"agent_settings": {"condenser": condenser, "agent_context": {}, "schema_version": 2}}

    monkeypatch.setattr(D.requests, "get", lambda *a, **kw: Reply())
    monkeypatch.setattr(D, "starting_instruction", lambda: "")
    monkeypatch.setattr(D._canvas, "oh_headers", lambda: {})
    return D


def test_a_room_built_from_the_settings_gets_the_window_its_prefix_needs(tmp_path, monkeypatch):
    D = _dispatch(tmp_path, monkeypatch, {"max_size": 320, "max_tokens": 45000})
    s = D.canvas_agent_settings("frontend", [])
    assert s["condenser"]["max_tokens"] == 45000 + D.FULL_PREFIX_EXTRA_TOKENS == 70000
    assert s["condenser"]["max_size"] == 320                         # nothing else about it moves


def test_a_two_tool_room_keeps_the_settings_trigger(tmp_path, monkeypatch):
    D = _dispatch(tmp_path, monkeypatch, {"max_size": 320, "max_tokens": 45000})
    assert D.canvas_agent_settings("lite", [])["condenser"]["max_tokens"] == 45000


def test_settings_with_no_token_trigger_are_left_as_they_are(tmp_path, monkeypatch):
    D = _dispatch(tmp_path, monkeypatch, {"max_size": 240})
    assert D.canvas_agent_settings("frontend", [])["condenser"] == {"max_size": 240}


def test_the_host_script_and_rigcore_use_the_same_extra(tmp_path):
    """The extra is canvas.json's `full_prefix_extra_tokens` (the canvas's one settings file), equal to rigcore's own."""
    conftest.load_bridge(tmp_path)                                   # puts rigcore on the path
    import json
    import rigcore.dispatch as D
    conf = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "etc-openhands", "canvas.json")
    with io.open(conf, encoding="utf-8") as handle:
        assert json.load(handle)["full_prefix_extra_tokens"] == D.FULL_PREFIX_EXTRA_TOKENS
    script = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "canvas-agent-profiles")
    text = io.open(script, encoding="utf-8").read()
    assert 'name != "lite"' in text and 'max_tokens"]) + extra' in text and "FULL_PREFIX_EXTRA_TOKENS =" not in text
