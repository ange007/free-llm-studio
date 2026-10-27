"""rig-host-2026-10-11-the-gateway-restarts-170-times-a-week-and-cuts-what-is-running.

Measured 2026-10-10 on LXC 104 over seven days: 256 stops of litellm.service, 171 of them killed at the stop
timeout, and 197 journal lines "the restart has waited Ns - as long as the 20s drain ... Applying it" with
requests still in flight. `defer_max_seconds()` read the unit's TimeoutStopSec (20s since 2026-10-01), so a
reload gave up waiting for a quiet moment after 20s although room turns run p99 141.6s.
"""
import json
import sys
import time


class _Result:
    def __init__(self, stdout=""):
        self.stdout, self.stderr, self.returncode = stdout, "", 0


def _wire(module, monkeypatch, restarted, scheduled):
    def run(argv, **kwargs):
        if argv[:2] == ["systemctl", "restart"]:
            restarted.append(True)
        return _Result("20s" if argv[:2] == ["systemctl", "show"] else "")
    monkeypatch.setattr(module.subprocess, "run", run)
    monkeypatch.setattr(module, "lanes_missing_from_router", lambda: [])
    monkeypatch.setattr(module, "requests_in_flight", lambda: 3)
    monkeypatch.setattr(module, "ready", lambda seconds: True)
    monkeypatch.setattr(module, "schedule", lambda s, r, force=False, urgent=False: scheduled.append(s) or True)


def test_patience_ignores_the_unit_stop_timeout(litellm_reload, monkeypatch):
    monkeypatch.setattr(litellm_reload.subprocess, "run", lambda *a, **k: _Result("20s"))
    assert litellm_reload.defer_max_seconds() == 150


def test_a_restart_deferred_60s_still_waits_for_in_flight_requests(litellm_reload, monkeypatch):
    """60s is past the old 20s cut and inside the 150s patience: it must defer again, not restart."""
    restarted, scheduled = [], []
    _wire(litellm_reload, monkeypatch, restarted, scheduled)
    with open(litellm_reload.STATE, "w") as handle:
        json.dump({"deferred_since": time.time() - 60}, handle)
    monkeypatch.setattr(sys, "argv", ["litellm-reload", "--now", "--force", "--why", "model-plan"])

    assert litellm_reload.main() == 0
    assert scheduled and not restarted


def test_a_restart_deferred_past_the_patience_is_applied(litellm_reload, monkeypatch):
    restarted, scheduled = [], []
    _wire(litellm_reload, monkeypatch, restarted, scheduled)
    with open(litellm_reload.STATE, "w") as handle:
        json.dump({"deferred_since": time.time() - 200}, handle)
    monkeypatch.setattr(sys, "argv", ["litellm-reload", "--now", "--force", "--why", "model-plan"])

    assert litellm_reload.main() == 0
    assert restarted and not scheduled
