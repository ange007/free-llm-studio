"""rig-gateway-watch pages (a critical notice) only once the gateway has failed its readiness for DOWN_AFTER seconds,
and tells the recovery only when the outage had been paged."""
import subprocess
import time

import conftest

PATH = conftest.REPO_ROOT + "/devtools-stacks/host-scripts/rig-gateway-watch"


def _watch(monkeypatch, before, ready):
    mod = conftest._load_module_from_path(PATH, "rig_gateway_watch", {})
    told, saved = [], []

    def fake_run(*command, **kwargs):
        out = "status: running" if command[:2] == ("pct", "status") else (ready if "curl" in command else "")
        return subprocess.CompletedProcess(command, 0, out, "")

    monkeypatch.setattr(mod, "run", fake_run)
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    monkeypatch.setattr(mod, "state", lambda: before)
    monkeypatch.setattr(mod, "remember", lambda data: saved.append(data))
    monkeypatch.setattr(mod, "telegram", lambda text, critical=True: told.append((text, critical)) or True)
    return mod, told, saved


def test_the_first_failing_run_starts_the_clock_and_says_nothing(monkeypatch):
    mod, told, saved = _watch(monkeypatch, {}, "503")
    assert mod.main() == 1
    assert told == [] and saved[-1]["healthy"] is False and saved[-1]["since"] > 0


def test_a_gateway_down_for_more_than_five_minutes_is_critical_and_keeps_its_clock(monkeypatch):
    since = int(time.time()) - 400
    mod, told, saved = _watch(monkeypatch, {"healthy": False, "since": since}, "503")
    mod.main()
    assert len(told) == 1 and told[0][1] is True and "has not answered for" in told[0][0]
    assert saved[-1]["since"] == since


def test_a_gateway_down_for_two_minutes_is_not_yet(monkeypatch):
    mod, told, _saved = _watch(monkeypatch, {"healthy": False, "since": int(time.time()) - 120}, "503")
    mod.main()
    assert told == []


def test_recovery_is_told_only_after_a_paged_outage(monkeypatch):
    mod, told, _s = _watch(monkeypatch, {"healthy": False, "since": int(time.time()) - 900}, "200")
    mod.main()
    assert len(told) == 1 and told[0][1] is False
    mod, told, _s = _watch(monkeypatch, {"healthy": False, "since": int(time.time()) - 60}, "200")
    mod.main()
    assert told == []
