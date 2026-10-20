"""A caller that settles after a reload must not take the OLD proxy's readiness for the new one's.

Measured 2026-10-04 05:24:51-05:25:22 on 104: `litellm-reload --now` deferred ("9 request(s) in flight"), model-autoroute
saw `/health/readiness` at once, verified six tiers against a proxy that restarted under it and rolled a good
plan back (exit 1, the unit stayed failed). `gateway_store.reload_pending()` says whether the deferred callback
is still waiting."""
import importlib.util
import os
import subprocess

import conftest

PATH = os.path.join(conftest.REPO_ROOT, "core", "litellm", "gateway_store.py")


def _store():
    spec = importlib.util.spec_from_file_location("gateway_store_pending", PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _systemctl(monkeypatch, active):
    asked = []

    def run(command, **kwargs):
        asked.append(command[-1])
        return subprocess.CompletedProcess(command, 0 if command[-1] in active else 3)
    monkeypatch.setattr(subprocess, "run", run)
    return asked


def test_a_waiting_timer_or_a_running_service_is_pending(monkeypatch):
    store = _store()
    _systemctl(monkeypatch, {"litellm-reload-pending.timer"})
    assert store.reload_pending() is True
    _systemctl(monkeypatch, {"litellm-reload-pending.service"})
    assert store.reload_pending() is True


def test_nothing_scheduled_is_not_pending(monkeypatch):
    store = _store()
    _systemctl(monkeypatch, set())
    assert store.reload_pending() is False


def test_no_systemd_is_not_pending(monkeypatch):
    store = _store()

    def run(command, **kwargs):
        raise FileNotFoundError("systemctl")
    monkeypatch.setattr(subprocess, "run", run)
    assert store.reload_pending() is False
