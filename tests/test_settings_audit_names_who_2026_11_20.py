"""The actions.log line of a settings write names the `who` the request carried (Home Assistant's outage lever sends "hass", rig_ops "mcp"),
so a `dispatch.mode` flip is traceable; the name is sanitized like the one `settings_write` records."""
import os

import conftest

# the settings POST route moved out of review-server into rigcore.panel.routes_settings (2026-11-21)
SERVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "devtools-stacks", "rig-core", "rigcore", "panel", "routes_settings.py")


def _last_line(rs):
    with open(rs.ACTION_LOG, encoding="utf-8") as handle:
        return handle.read().splitlines()[-1]


def test_a_line_with_a_who_names_it_and_a_line_without_one_has_none(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    caller = {"from": "10.0.0.5", "shape": "script", "ua": "curl/8"}
    rs.note_action("settings", "dispatch.mode", {"dispatch.mode": "off"}, caller=dict(caller, who="hass"))
    line = _last_line(rs)
    assert "caller=10.0.0.5 shape=script" in line and line.endswith(" who=hass")
    rs.note_action("settings", "dispatch.mode", {"dispatch.mode": "on"}, caller=caller)
    assert "who=" not in _last_line(rs)


def test_the_who_is_sanitized(tmp_path):
    rs = conftest.load_review_server(tmp_path)
    rs.note_action("settings", "x", {}, caller={"from": "1.1.1.1", "shape": "page", "who": "MCP\nwho=root; DROP"})
    line = _last_line(rs)
    assert line.count("who=") == 1 and line.endswith(" who=mcpwhorootdr")


def test_the_settings_door_hands_the_request_who_to_the_line():
    source = open(SERVER, encoding="utf-8").read()
    assert 'changed, caller=dict(caller, who=who))' in source
