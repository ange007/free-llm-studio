"""rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round, Phase 4 canary: the
observation-trim + read-cache pilot needs a `pilot-room-flag <cid> on --trim --cache` call the moment a
new `components/pie-js` room's cid is known, and nowhere else - `bridge.py` and `review-server` are out
of bounds (owned by another agent), so the attach point is `rig-autodispatch` itself, right after its
own `dispatch()` call succeeds (it already runs on the same host `pilot-room-flag` is installed on).

`maybe_enable_pilot_canary(project, cid)` is the whole of that attach point: scoped by
`PILOT_CANARY_PROJECTS` (default `{"components/pie-js"}`, env-overridable, empty string disables it),
best-effort (a broken or missing flag binary must never turn a successful dispatch into a failed run).
`subprocess.run` is a process-wide singleton, so every stub here goes through `monkeypatch.setattr` on
the *loaded module's* reference to it, the same discipline
`tests/test_litellm_reload_unneeded_lane_repair_cuts_the_drain.py` already uses, not a bare
reassignment that would leak into whatever test runs next in this process.
"""
import conftest


class _Result:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


def _autodispatch(tmp_path, env=None):
    return conftest.load_autodispatch(tmp_path, env=env)


def test_a_project_outside_the_canary_set_is_never_touched(tmp_path, monkeypatch):
    mod = _autodispatch(tmp_path)
    calls = []
    monkeypatch.setattr(mod.subprocess, "run", lambda *a, **kw: calls.append((a, kw)) or _Result())
    note = mod.maybe_enable_pilot_canary("kontrl", "abcd1234-0000-0000-0000-000000000000")
    assert note == ""
    assert calls == []


def test_the_default_canary_project_is_components_pie_js(tmp_path, monkeypatch):
    mod = _autodispatch(tmp_path)
    assert mod.PILOT_CANARY_PROJECTS == {"components/pie-js"}
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return _Result()

    monkeypatch.setattr(mod.subprocess, "run", fake_run)
    note = mod.maybe_enable_pilot_canary("components/pie-js", "abcd1234-0000-0000-0000-000000000000")
    assert len(calls) == 1
    assert calls[0] == [mod.PILOT_ROOM_FLAG_BIN, "abcd1234-0000-0000-0000-000000000000",
                        "on", "--trim", "--cache"]
    assert "pie-js" in note
    assert "abcd1234" in note


def test_a_missing_cid_is_never_flagged(tmp_path, monkeypatch):
    mod = _autodispatch(tmp_path)
    calls = []
    monkeypatch.setattr(mod.subprocess, "run", lambda *a, **kw: calls.append((a, kw)) or _Result())
    note = mod.maybe_enable_pilot_canary("components/pie-js", "")
    assert note == ""
    assert calls == []


def test_pilot_canary_projects_env_widens_the_scope(tmp_path, monkeypatch):
    mod = _autodispatch(tmp_path, env={"PILOT_CANARY_PROJECTS": "components/pie-js,libs/@foundation"})
    assert mod.PILOT_CANARY_PROJECTS == {"components/pie-js", "libs/@foundation"}
    calls = []
    monkeypatch.setattr(mod.subprocess, "run", lambda argv, **kw: calls.append(argv) or _Result())
    note = mod.maybe_enable_pilot_canary("libs/@foundation", "cid-2")
    assert calls and calls[0][1] == "cid-2"
    assert note != ""


def test_empty_pilot_canary_projects_env_is_the_one_command_rollback(tmp_path, monkeypatch):
    """`PILOT_CANARY_PROJECTS=` (empty) is the lighter-weight rollback named in this function's own
    docstring - it must disable the canary for every project, including the default one, with no file
    restore."""
    mod = _autodispatch(tmp_path, env={"PILOT_CANARY_PROJECTS": ""})
    assert mod.PILOT_CANARY_PROJECTS == set()
    calls = []
    monkeypatch.setattr(mod.subprocess, "run", lambda *a, **kw: calls.append((a, kw)) or _Result())
    note = mod.maybe_enable_pilot_canary("components/pie-js", "cid-3")
    assert note == ""
    assert calls == []


def test_a_nonzero_exit_is_reported_but_does_not_raise(tmp_path, monkeypatch):
    mod = _autodispatch(tmp_path)
    monkeypatch.setattr(mod.subprocess, "run",
                        lambda *a, **kw: _Result(returncode=1, stderr="no such state dir"))
    note = mod.maybe_enable_pilot_canary("components/pie-js", "cid-4")
    assert "exited 1" in note
    assert "no such state dir" in note


def test_a_missing_binary_is_caught_not_raised(tmp_path, monkeypatch):
    def boom(*a, **kw):
        raise FileNotFoundError("no such file: pilot-room-flag")

    mod = _autodispatch(tmp_path)
    monkeypatch.setattr(mod.subprocess, "run", boom)
    note = mod.maybe_enable_pilot_canary("components/pie-js", "cid-5")
    assert "could not run" in note
    assert "pilot-room-flag" in note
