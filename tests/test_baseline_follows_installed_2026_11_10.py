"""The testmon baseline of `slot-test --affected` follows `installed` without a person (2026-11-10: a baseline from 11-08 against ~30 ships made
`--affected` pick 682 modules). The trigger rule, the ship counter and the rig-ship step. No host."""
import importlib.machinery
import importlib.util
import json
import os

import conftest
from test_rig_ship import rs

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "rig-baseline-follow")


def load(on=True):
    loader = importlib.machinery.SourceFileLoader("rig_baseline_follow_t", SCRIPT)
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("rig_baseline_follow_t", loader))
    loader.exec_module(mod)
    mod.follow_enabled = lambda: on                                   # the daytime follow is a setting, off by default (2026-11-20)
    return mod


def test_the_rule_starts_on_ships_or_age_and_never_twice_or_for_a_current_baseline():
    d = load().decide
    assert d("b", "a", 3600, 1, False)[0] is False                    # one ship, an hour: inside the limits
    assert d("b", "a", 3600, 4, False)[0] is True                     # four ships behind
    assert d("b", "a", 13 * 3600, 1, False)[0] is True                # twelve hours old
    assert d("b", "a", 13 * 3600, 9, True) == (False, "a rebuild is already running")
    assert d("b", "b", 99 * 3600, 9, False)[0] is False               # already the installed commit
    assert d("b", "", 0, 0, False) == (True, "no baseline")
    held = d("b", "a", 13 * 3600, 9, False, load_held="the load governor holds new rooms")
    assert held[0] is False and "deferred" in held[1]                 # 2026-11-11: its CPU kept the pressure that held 9 rooms


def test_a_deferred_rebuild_keeps_its_ship_count(monkeypatch, tmp_path):
    mod = load()
    for name, value in (("BASES", str(tmp_path)), ("COUNT", str(tmp_path / "ships.json")), ("LOCK", str(tmp_path / "lock"))):
        monkeypatch.setattr(mod, name, value)
    (tmp_path / "aaa.testmondata").write_text("x")
    monkeypatch.setattr(mod, "installed_sha", lambda: "bbb")
    started, hold = [], ["the load governor holds new rooms"]
    monkeypatch.setattr(mod, "start", lambda sha: started.append(sha) or str(tmp_path / "log"))
    monkeypatch.setattr(mod, "load_hold", lambda: hold[0])
    mod.MAX_SHIPS = 1
    assert mod.main(["--ship"]) == 0 and started == [] and mod.counted("aaa") == 1
    hold[0] = ""
    assert mod.main(["--ship"]) == 0 and started == ["bbb"]


def test_a_ship_is_counted_per_baseline_and_a_rebuild_starts_the_count_over(monkeypatch, tmp_path, capsys):
    mod = load()
    for name, value in (("BASES", str(tmp_path)), ("COUNT", str(tmp_path / "ships.json")), ("LOCK", str(tmp_path / "lock"))):
        monkeypatch.setattr(mod, name, value)
    (tmp_path / "aaa.testmondata").write_text("x")
    monkeypatch.setattr(mod, "installed_sha", lambda: "bbb")
    started = []
    monkeypatch.setattr(mod, "start", lambda sha: started.append(sha) or str(tmp_path / "log"))
    monkeypatch.setattr(mod, "load_hold", lambda: "")
    mod.MAX_SHIPS = 3
    for _ in range(2):
        assert mod.main(["--ship"]) == 0
    assert started == [] and mod.counted("aaa") == 2
    assert mod.main(["--ship"]) == 0                                   # the third ship crosses the limit
    assert started == ["bbb"] and mod.counted("bbb") == 0
    assert "rebuild started" in capsys.readouterr().out
    assert mod.main(["--status"]) == 0 and started == ["bbb"]          # status starts nothing


def test_the_ship_runs_the_follower_after_each_ship_and_ct_109_gets_the_script():
    assert rs.resolve("devtools-stacks/host-scripts/rig-baseline-follow").kind == "files"
    sent = []

    class Tr:
        def run(self, host, script, stdin=None, timeout=600):
            sent.append((host, script))
            return 0, "baseline follow: installed abc, baseline none, 1 ship(s) counted: no baseline -> start\nbaseline follow: rebuild started, log /x\n"
    out = rs.baseline_follow_step(Tr())
    assert sent == [("109", rs.BIN_DIR + "/rig-baseline-follow --ship")] and out.startswith("ok ") and "rebuild started" in out

    class Down:
        def run(self, *a, **k):
            raise OSError("no route")
    assert rs.baseline_follow_step(Down()).startswith("skipped")


def test_the_daytime_follow_is_a_setting_that_is_off_by_default_and_off_it_counts_and_starts_nothing(monkeypatch, tmp_path, capsys):
    import rigcore.common.settings as settings
    assert settings.BY_KEY["tests.baseline_follow"].default is False and settings.BY_KEY["tests.baseline_follow"].en
    mod = load(on=False)
    for name, value in (("BASES", str(tmp_path)), ("COUNT", str(tmp_path / "ships.json")), ("LOCK", str(tmp_path / "lock"))):
        monkeypatch.setattr(mod, name, value)
    (tmp_path / "aaa.testmondata").write_text("x")
    monkeypatch.setattr(mod, "installed_sha", lambda: "bbb")
    started = []
    monkeypatch.setattr(mod, "start", lambda sha: started.append(sha) or str(tmp_path / "log"))
    monkeypatch.setattr(mod, "load_hold", lambda: "")
    mod.MAX_SHIPS = 1
    assert mod.main(["--ship"]) == 0 and started == [] and mod.counted("aaa") == 0                  # not counted, not started
    assert "off (setting tests.baseline_follow" in capsys.readouterr().out
    assert mod.main(["--status"]) == 0 and "is OFF" in capsys.readouterr().out and started == []
    on = load(on=True)
    for name, value in (("BASES", str(tmp_path)), ("COUNT", str(tmp_path / "ships.json")), ("LOCK", str(tmp_path / "lock"))):
        monkeypatch.setattr(on, name, value)
    monkeypatch.setattr(on, "installed_sha", lambda: "bbb")
    monkeypatch.setattr(on, "start", lambda sha: started.append(sha) or str(tmp_path / "log"))
    monkeypatch.setattr(on, "load_hold", lambda: "")
    on.MAX_SHIPS = 1
    assert on.main(["--ship"]) == 0 and started == ["bbb"]                                          # on, it works as before
    assert load().follow_enabled is not None and "tests.baseline_follow" in open(SCRIPT, encoding="utf-8").read()
