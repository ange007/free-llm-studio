"""rig-host-2026-09-28-a-gateway-restart-kills-the-rooms-it-was-serving.

Measured 2026-09-28 on LXC 104: `model-repair` asked `litellm-reload` for a restart; with 5 requests in
flight it correctly said "deferring the restart 30s, at most 150s" - then, 20 seconds later, "not
deferring: the running proxy serves no plan - restarting now to apply the repair" and cut the drain.
`plan` is a lane named in the config that nothing has ever dispatched a room onto - `lanes_missing_from_
router()` finding it absent from the router is not evidence that anything was waiting on the fix.

`litellm-reload`'s pre-fix `main()` bypassed the in-flight drain for *any* lane `lanes_missing_from_
router()` reported, with no check on whether the in-flight work (or any room) actually depended on that
lane. The fix adds `lane_needed()` (a real call on the lane in the last `LANE_LIVE_MINUTES`, the same
window/idea `model-repair`'s own `live_traffic()` already uses to call a lane "live") and only lets a
missing lane bypass the drain when it is needed.

`subprocess.run` is a process-wide singleton (`import subprocess` gets the same module object every
time), so every stub here goes through `monkeypatch.setattr` - a bare `module.subprocess.run = ...`
would leak into every other test that runs after this file in the same process.
"""
import io
import os
import sys

import conftest

PRE_FIX_SHA = "b606103111ee28af85a1ee94620a8494a7ec9c32"


class _Result:
    def __init__(self, stdout="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, "", returncode


def _stub_run(calls_in_window, restarted):
    """A fake `subprocess.run` that answers `lane_needed()`'s psql probe with `calls_in_window`, and
    records every real `systemctl restart litellm` it is asked to make - the one thing this test must
    prove did or did not happen."""
    def run(argv, **kwargs):
        if argv[:1] == ["su"]:
            return _Result(stdout="%d\n" % calls_in_window)
        if argv[:2] == ["systemctl", "restart"]:
            restarted.append(True)
            return _Result()
        if argv[:3] == ["systemctl", "show", "-p"]:
            return _Result(stdout="150s")
        if argv[:1] == ["logger"]:
            return _Result()
        if argv and str(argv[0]).endswith("policy-drift"):
            return _Result()
        raise AssertionError("no stub wired for subprocess.run(%r) - a test must name every call it "
                             "expects" % (argv,))
    return run


def _wire(module, monkeypatch, missing_lane, calls_in_window, in_flight, restarted, scheduled):
    monkeypatch.setattr(module, "lanes_missing_from_router", lambda: [missing_lane])
    monkeypatch.setattr(module, "requests_in_flight", lambda: in_flight)
    monkeypatch.setattr(module, "ready", lambda seconds: True)
    monkeypatch.setattr(module.subprocess, "run", _stub_run(calls_in_window, restarted))

    def schedule(seconds, reasons, force=False, urgent=False):
        scheduled.append((seconds, list(reasons), force))
        return True
    monkeypatch.setattr(module, "schedule", schedule)


def test_missing_lane_with_no_recent_traffic_still_defers_for_in_flight_work(litellm_reload, monkeypatch):
    """The exact 2026-09-28 shape: `plan` is missing from the router, nothing has called it recently, and
    5 requests are in flight. The restart must be deferred, not applied immediately."""
    restarted, scheduled = [], []
    _wire(litellm_reload, monkeypatch, "plan", calls_in_window=0, in_flight=5,
          restarted=restarted, scheduled=scheduled)
    monkeypatch.setattr(sys, "argv", ["litellm-reload", "--why", "model-repair: plan was re-planned"])

    rc = litellm_reload.main()

    assert rc == 0
    assert not restarted, "an unneeded missing lane must not bypass the in-flight drain"
    assert scheduled, "the restart should have been deferred (scheduled), not skipped outright"


def test_missing_lane_with_live_traffic_still_bypasses_the_drain(litellm_reload, monkeypatch):
    """A lane that *is* carrying real traffic must still get the old bypass - the fix narrows the rule,
    it does not remove the repair-must-land-now behaviour that motivated it."""
    restarted, scheduled = [], []
    _wire(litellm_reload, monkeypatch, "code", calls_in_window=3, in_flight=5,
          restarted=restarted, scheduled=scheduled)
    monkeypatch.setattr(sys, "argv", ["litellm-reload", "--why", "model-repair: code was re-planned"])

    rc = litellm_reload.main()

    assert rc == 0
    assert restarted, "a lane real traffic depends on must still restart immediately to apply the repair"
    assert not scheduled, "the bypass path must not also schedule a deferred restart"


def test_pre_fix_litellm_reload_cuts_the_drain_for_an_unneeded_lane(tmp_path, monkeypatch):
    """Proof (fail-before): the identical scenario against the pre-fix file at PRE_FIX_SHA restarts
    immediately and never defers - the bug this task measured and fixed."""
    old_src = conftest.git_show("%s:devtools-stacks/litellm/litellm-reload" % PRE_FIX_SHA)
    path = tmp_path / "litellm-reload-prefix"
    path.write_text(old_src, encoding="utf-8")
    module = conftest._load_module_from_path(str(path), "litellm_reload_prefix", {})
    module.CONFIG = str(tmp_path / "config.yaml")
    module.POLICY = str(tmp_path / "providers.yaml")
    module.ENV = str(tmp_path / ".env")
    module.STATE = str(tmp_path / "state.json")
    module.LOCK = str(tmp_path / "litellm-reload.lock")
    module.hold = lambda: io.open(os.devnull, "w")

    restarted, scheduled = [], []
    monkeypatch.setattr(module, "lanes_missing_from_router", lambda: ["plan"])
    monkeypatch.setattr(module, "requests_in_flight", lambda: 5)
    monkeypatch.setattr(module, "ready", lambda seconds: True)
    monkeypatch.setattr(module.subprocess, "run", _stub_run(0, restarted))

    def schedule(seconds, reasons, force=False, urgent=False):
        scheduled.append((seconds, list(reasons), force))
        return True
    monkeypatch.setattr(module, "schedule", schedule)
    monkeypatch.setattr(sys, "argv", ["litellm-reload", "--why", "model-repair: plan was re-planned"])

    module.main()

    assert restarted, (
        "expected the pre-fix litellm-reload to restart immediately and cut the drain for a lane "
        "nothing depends on (the bug this task fixed) - got no restart, so this proof no longer "
        "reproduces it")
    assert not scheduled
