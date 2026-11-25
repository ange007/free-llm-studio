"""2026-10-26: ten canvas shims "continue unpatched" when the image moves under them, and the only evidence was a log line
that rotates away. `canvas_ui_tool._run_shim` now records each shim's verdict in `rig-shims.json` (`{started_at, shims:
{name: {state, why}}}`), which `rig-update` verify and status read. The SDK is not importable here, so each shim is a
function returning the verdict line a real `_apply_*` returns; the recording is the real source text.
"""
import json
import logging
import os
import time

import conftest

TOOL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace", "rig-tools", "canvas_ui_tool.py")
NAMES = ["SHIMS_FILE", "_shims", "_shims_started", "_shim_state", "_write_shims", "_launch_failed", "_run_shim"]


def _tool(monkeypatch, tmp_path):
    monkeypatch.setenv("RIG_SHIMS_FILE", str(tmp_path / "state" / "rig-shims.json"))
    return conftest.load_symbols_from_script(
        TOOL, NAMES, extra_globals={"os": os, "json": json, "time": time, "_logger": logging.getLogger("rig-test")})


def _read(ns):
    with open(ns["SHIMS_FILE"], encoding="utf-8") as handle:
        return json.load(handle)


def test_each_verdict_is_recorded_and_a_failure_does_not_stop_the_next(monkeypatch, tmp_path):
    ns = _tool(monkeypatch, tmp_path)

    def broken():
        raise ImportError("no module named openhands.sdk.gone")

    ns["_run_shim"]("a", "shim a", lambda: "patched openhands.x.y")
    ns["_run_shim"]("b", "shim b", lambda: "OH_SECRET_KEY is unset - left as they were")
    ns["_run_shim"]("c", "shim c", broken)
    ns["_run_shim"]("d", "shim d", lambda: "goal judge not importable (x) - left unpatched")
    ns["_run_shim"]("e", "shim e", lambda: "already applied")
    state = _read(ns)
    shims = state["shims"]
    assert state["started_at"] > 0
    assert [shims[k]["state"] for k in "abcde"] == ["applied", "inert", "failed", "failed", "applied"]
    assert "ImportError" in shims["c"]["why"] and "gone" in shims["c"]["why"]
    assert os.listdir(os.path.dirname(ns["SHIMS_FILE"])) == ["rig-shims.json"]      # no temporary file left


def test_a_failed_launch_is_a_warning_and_a_count_on_the_shims_record(monkeypatch, tmp_path, caplog):
    ns = _tool(monkeypatch, tmp_path)
    ns["_run_shim"]("room_system_prompt", "room prompt", lambda: "patched x.launch_source and finalize")
    with caplog.at_level(logging.WARNING, logger="rig-test"):
        ns["_launch_failed"]("room_system_prompt", KeyError("pid"))
        ns["_launch_failed"]("room_system_prompt", ValueError("again"))
    row = _read(ns)["shims"]["room_system_prompt"]
    assert row["state"] == "applied" and row["launch_failures"] == 2 and "ValueError: again" in row["last_launch_error"]
    assert [r.levelname for r in caplog.records if "fell back to the SDK" in r.getMessage()] == ["WARNING", "WARNING"]


def test_an_unwritable_file_never_stops_the_server(monkeypatch, tmp_path):
    ns = _tool(monkeypatch, tmp_path)
    blocker = tmp_path / "file"
    blocker.write_text("x")
    ns["SHIMS_FILE"] = str(blocker / "no" / "rig-shims.json")
    ns["_run_shim"]("a", "shim a", lambda: "patched x")                              # must not raise
    assert ns["_shims"]["a"]["state"] == "applied"


def test_every_shim_the_module_runs_is_listed_under_its_own_name():
    """A new `_apply_*` that is called without `_run_shim` would leave no record: eleven run today, each through the helper."""
    with open(TOOL, encoding="utf-8") as handle:
        text = handle.read()
    assert text.count("\n_run_shim(") == 11
