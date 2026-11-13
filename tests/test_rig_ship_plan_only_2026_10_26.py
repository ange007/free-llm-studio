"""rig-ship --plan-only: the pure plan `rig-release cut` asks for (design 2026-10-25-self-update-from-release-tags, s2).

No host is asked: `run_main` makes every host call fail the test. The plan reports every refusal and every step a person is told after the
writes (enable a new unit, restart a changed service, recreate agent-canvas, a RUN_ON_WRITE / KEY_PAIRS job), assuming the writes done.
"""
import json

import test_rig_ship as base

rs = base.rs
DS = base.DS
FakeGit = base.FakeGit


def _plan(changes, blobs=None, **kw):
    blobs = dict(blobs or {})
    for _st, path in changes:
        blobs.setdefault((base.NEW_SHA, path), b"x\n")
    return rs.plan_only(FakeGit(changes, blobs, **kw), base.NEW_SHA, base.BASE_SHA)


def test_a_new_unit_needs_to_be_enabled_on_every_host_it_goes_to():
    got = _plan([("A", DS + "host-scripts/rig-backup.timer")])
    assert got["refusals"] == []
    assert ["enable", "devtools", "rig-backup.timer"] in got["needs"] and ["enable", "hypervisor", "rig-backup.timer"] in got["needs"]
    assert len(got["needs"]) == 4


def test_demo_idle_files_have_a_live_destination_and_timer_enable_step():
    got = _plan([
        ("A", DS + "host-scripts/demo-idle"),
        ("A", DS + "systemd/demo-idle.service"),
        ("A", DS + "systemd/demo-idle.timer"),
    ])
    assert got["refusals"] == []
    assert ["enable", "devtools", "demo-idle.timer"] in got["needs"]


def test_a_changed_service_needs_a_restart_and_a_new_template_unit_needs_nothing():
    got = _plan([("M", DS + "systemd/litellm.service")])
    assert got["needs"] == [["restart", "gateway", "litellm.service"]]
    assert _plan([("A", DS + "systemd/rig-notify@.service")])["needs"] == []


def test_a_changed_rig_tool_needs_the_canvas_recreated_once():
    got = _plan([("M", DS + "canvas-workspace/rig-tools/canvas_ui_tool.py"), ("M", DS + "canvas-workspace/rig-tools/other_tool.py")])
    assert got["needs"] == [["recreate", "devtools", "agent-canvas"]]


def test_a_run_on_write_job_and_a_key_pair_are_named_as_side_effects():
    got = _plan([("M", DS + "app-host-scripts/rig-apphost-gc"), ("M", DS + "app-host-scripts/rig-projects")])
    assert got["refusals"] == []
    assert {"rig-apphost-gc-deep", "rig-projects-access", "rig-projects-key"} <= set(got["side_effects"])


def test_a_baked_dockerfile_an_unknown_file_and_a_deletion_are_refusals():
    got = _plan([("M", DS + "serverkit-mcp/Dockerfile"), ("A", DS + "host-scripts/a-brand-new-tool"), ("D", DS + "host-scripts/review-server")])
    why = {r["path"]: r["why"] for r in got["refusals"]}
    assert "COPY'd into its image" in why[DS + "serverkit-mcp/Dockerfile"] and "cannot ask CT 109" in why[DS + "serverkit-mcp/Dockerfile"]
    assert "not in the rig-ship table" in why[DS + "host-scripts/a-brand-new-tool"]
    assert "never removes a live file" in why[DS + "host-scripts/review-server"]


def test_a_crlf_script_is_a_refusal():
    got = _plan([("M", DS + "host-scripts/review-server")], {(base.NEW_SHA, DS + "host-scripts/review-server"): b"#!/bin/sh\r\necho\r\n"})
    assert [r["why"] for r in got["refusals"]] == ["CRLF line endings on the shebang line"], got


def test_a_range_that_is_not_a_descendant_or_holds_a_merge_is_refused_whole():
    got = _plan([("M", DS + "host-scripts/review-server")], ancestor=False)
    assert got["changed"] == 0 and "not an ancestor" in got["refusals"][0]["why"]
    git = FakeGit([("M", DS + "host-scripts/review-server")], {})
    git.merges = ["d" * 40]
    assert "merge commit" in rs.plan_only(git, base.NEW_SHA, base.BASE_SHA)["refusals"][0]["why"]


def test_a_core_pin_that_does_not_match_the_core_tree_is_refused():
    pin = base.PIN_TEXT
    got = _plan([("M", "core.pin")], {(base.NEW_SHA, "core.pin"): pin}, trees={(base.NEW_SHA, "core"): "3" * 40})
    assert any(r["path"] == "core" for r in got["refusals"])


def test_the_mode_asks_no_host_prints_the_json_result_and_exits_by_its_refusals(monkeypatch, capsys):
    git = FakeGit([("A", DS + "host-scripts/rig-backup.timer")], {(base.NEW_SHA, DS + "host-scripts/rig-backup.timer"): b"[Timer]\n"})
    assert base.run_main(monkeypatch, git, ["--plan-only", "NEW", "--json"]) == 0           # run_main fails the test on any host call
    result = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert result["event"] == "plan-only" and result["exit"] == 0 and ["enable", "gateway", "rig-backup.timer"] in result["needs"]
    git = FakeGit([("A", DS + "host-scripts/a-brand-new-tool")], {})
    assert base.run_main(monkeypatch, git, ["--plan-only", "NEW", "--json"]) == 2
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["refusals"][0]["path"] == DS + "host-scripts/a-brand-new-tool"
