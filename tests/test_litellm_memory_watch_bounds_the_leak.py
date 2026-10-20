"""rig-model-2026-09-29-the-gateway-leaks-memory-and-a-deferred-reload-never-fires (the bound half).

The leak's exact source was not isolated in the time available (see the module docstring in
`litellm-memory-watch` for what was measured and ruled out); the task allows bounding it instead: a
watcher that asks for a drained `litellm-reload --force` once the unit's own cgroup memory crosses a
fraction of `MemoryMax`, with a cooldown so one slow drain does not trigger a pile of overlapping
requests.

This module is not imported anywhere else in the test suite (no `load_*` helper in `conftest.py` for it -
it is new), so these tests load it the same way `test_litellm_reload_a_deferred_reload_cancels_itself.py`
loads a historic revision: via `conftest._load_module_from_path` directly.
"""
import os
import sys

import conftest

PATH = os.path.join(conftest.REPO_ROOT, "core", "litellm", "litellm-memory-watch")


def _load():
    return conftest._load_module_from_path(PATH, "litellm_memory_watch", {})


def test_below_threshold_does_not_reload(monkeypatch, tmp_path):
    module = _load()
    cgroup = tmp_path / "cgroup"
    cgroup.mkdir()
    (cgroup / "memory.current").write_text(str(1_000_000_000), encoding="utf-8")     # ~1.0 GB
    (cgroup / "memory.max").write_text(str(4_608_000_000), encoding="utf-8")          # 4608M cap
    module.CGROUP = str(cgroup)
    calls = []
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: calls.append(a) or None)
    monkeypatch.setattr(sys, "argv", ["litellm-memory-watch", "--once", "--no-notify"])

    rc = module.main()

    assert rc == 0
    assert not calls, "well under the threshold - litellm-reload must not be asked for anything"


def test_at_or_above_threshold_asks_litellm_reload_to_restart(monkeypatch, tmp_path):
    module = _load()
    cgroup = tmp_path / "cgroup"
    cgroup.mkdir()
    (cgroup / "memory.current").write_text(str(3_300_000_000), encoding="utf-8")     # ~71.6% of 4608M
    (cgroup / "memory.max").write_text(str(4_608_000_000), encoding="utf-8")
    module.CGROUP = str(cgroup)

    class _Result:
        stdout, stderr, returncode = "restarted and ready", "", 0

    calls = []

    def run(argv, **kwargs):
        calls.append(list(argv))
        return _Result()

    monkeypatch.setattr(module.subprocess, "run", run)
    monkeypatch.setattr(sys, "argv", ["litellm-memory-watch", "--once", "--no-notify"])

    rc = module.main()

    assert rc == 0
    assert calls, "at/over the threshold - litellm-reload must be asked to restart"
    assert calls[0][0] == module.RELOAD_BIN
    assert "--force" in calls[0]


def test_cooldown_blocks_a_second_ask_soon_after_the_first(monkeypatch, tmp_path):
    """The loop form (not `--once`) is what the cooldown actually protects - two ticks inside
    `COOLDOWN_SECONDS` of each other must produce exactly one `litellm-reload` call."""
    module = _load()
    cgroup = tmp_path / "cgroup"
    cgroup.mkdir()
    (cgroup / "memory.current").write_text(str(3_300_000_000), encoding="utf-8")
    (cgroup / "memory.max").write_text(str(4_608_000_000), encoding="utf-8")
    module.CGROUP = str(cgroup)
    module.COOLDOWN_SECONDS = 600.0

    calls = []
    monkeypatch.setattr(module.subprocess, "run",
                        lambda argv, **k: calls.append(list(argv)) or type(
                            "R", (), {"returncode": 0, "stdout": "", "stderr": ""})())
    monkeypatch.setattr(module.time, "sleep", lambda seconds: None)

    ticks = {"n": 0}

    def fake_time():
        # Iteration 1 triggers (`since` = call 1 minus `last_trigger` 0.0 = 1000, past the 600 s
        # cooldown) and stamps `last_trigger` from call 2 (also 1000.0). Iteration 2's single call
        # (3) is only 5 s past that - still inside the cooldown, so it must not trigger again.
        ticks["n"] += 1
        return 1000.0 if ticks["n"] <= 2 else 1005.0

    monkeypatch.setattr(module.time, "time", fake_time)
    monkeypatch.setattr(sys, "argv", ["litellm-memory-watch", "--no-notify"])

    # The loop never exits on its own outside --once - stop it after two iterations by making the
    # second `time.sleep` raise, the same "escape hatch" shape other rig loop tests use.
    state = {"n": 0}
    real_sleep = module.time.sleep

    def sleep_then_stop(seconds):
        state["n"] += 1
        if state["n"] >= 2:
            raise KeyboardInterrupt()
        return real_sleep(seconds)

    monkeypatch.setattr(module.time, "sleep", sleep_then_stop)

    try:
        module.main()
    except KeyboardInterrupt:
        pass

    assert len(calls) == 1, "a second tick inside the cooldown must not ask litellm-reload again"
