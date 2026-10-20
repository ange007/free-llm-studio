"""rig-model-2026-09-29-the-gateway-leaks-memory-and-a-deferred-reload-never-fires (the reload half).

Measured 2026-09-29 on LXC 104's live journal: the operator ran `litellm-reload --now --force --why
"operator: rss 2.97G of a 3G cap after 6.5h ..."` at 13:51:10 UTC, found 2 requests in flight, and
deferred - "2 request(s) in flight - deferring the restart 30s, at most 150s" - scheduling
`litellm-reload-pending.timer/service` via `systemd-run`. The timer fired the service at 13:51:51;
`journalctl -u litellm-reload-pending.timer -u litellm-reload-pending.service` shows it "Started" that
same second and "Stopping"/"Stopped ... Deactivated successfully" one second later - and nothing else: no
`litellm-reload-why` log line from that run at all, and `litellm.service` was never restarted (its
`etimes` kept counting; the next restart, at 13:55:15, came from an unrelated `model-plan` change).

Why: the pending run (which *is* `litellm-reload-pending.service`) still saw the same 2 requests in
flight, so it took the same "defer again" branch the first run took and called
`schedule(DEFER_SECONDS, reasons, force=True)` - and because `force=True` skips the "already scheduled"
check, `schedule()` runs `systemctl reset-failed`/`stop` on `timer, UNIT` unconditionally before creating
a replacement. `UNIT` is the pending run's *own* unit: stopping it kills the process before it can log
anything or create the next timer, which is why nothing was logged and no restart ever happened.

Fix: `running_as_pending()` (reads `/proc/self/cgroup`, the same idea `caller()` already uses) tells
`schedule()` and `main()` whether this process *is* the pending callback. `schedule()` now refuses
outright in that case - it must never touch its own unit. `main()`, on finding it is the pending run,
waits out the remaining budget in this same process (a short sleep loop, re-checking
`requests_in_flight()`/`lanes_missing_from_router()`) instead of asking `schedule()` to reschedule it,
then falls through to the real restart.

No unit test can put a process inside its own systemd unit's cgroup and watch the kill happen; what is
proven here is the decision each version makes once told it is running as the pending callback
(`running_as_pending()`, mocked True) - which is exactly the fact the live bug depended on, and exactly
the fact `caller()`'s own `/proc/self/cgroup` read already establishes in production.

`subprocess.run` is a process-wide singleton, so every stub here goes through `monkeypatch.setattr` -
see `test_litellm_reload_unneeded_lane_repair_cuts_the_drain.py` for the same note.
"""
import sys

import conftest

PRE_FIX_SHA = "a25edbf3eb5d6ac24a0422476103821c346b93d5"


class _Result:
    def __init__(self, stdout="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, "", returncode


def _stub_run(restarted, touches):
    """Records every `systemctl restart litellm` (the one thing a correct pending run must eventually
    do) and every call that touches the pending unit itself - `systemctl stop`/`reset-failed` on
    `timer, UNIT`, or `systemd-run` making a replacement - the self-referential touch the fix must
    never make once it knows it *is* that unit."""
    def run(argv, **kwargs):
        argv = list(argv)
        if argv[:2] == ["systemctl", "restart"]:
            restarted.append(True)
            return _Result()
        if argv[:1] == ["systemctl"] and len(argv) > 1 and argv[1] in ("stop", "reset-failed"):
            touches.append(tuple(argv))
            return _Result()
        if argv[:1] == ["systemd-run"]:
            touches.append(tuple(argv))
            return _Result(returncode=0)
        if argv[:3] == ["systemctl", "show", "-p"]:
            return _Result(stdout="150s")
        if argv[:1] == ["logger"]:
            return _Result()
        if argv and str(argv[0]).endswith("policy-drift"):
            return _Result()
        raise AssertionError("no stub wired for subprocess.run(%r) - a test must name every call it "
                             "expects" % (argv,))
    return run


def test_schedule_refuses_to_touch_its_own_unit(litellm_reload, monkeypatch):
    """The fix's first half: `schedule()` must return False, untouched, when it is asked to reschedule
    from inside the very unit it would otherwise stop - see the module docstring's measurement."""
    monkeypatch.setattr(litellm_reload, "running_as_pending", lambda: True)
    touches = []
    monkeypatch.setattr(litellm_reload.subprocess, "run", _stub_run([], touches))

    result = litellm_reload.schedule(30, ["why"], force=True)

    assert result is False
    assert not touches, "schedule() must not touch systemd at all when it is the unit it would stop"


def test_pending_run_waits_in_place_and_restarts_once_drained(litellm_reload, monkeypatch):
    """The fix's second half: when `main()` is itself the pending callback, it must not ask `schedule()`
    to reschedule it (which now refuses - see above) - it waits in place and still restarts once the
    in-flight work clears, rather than vanishing the way the live bug did."""
    monkeypatch.setattr(litellm_reload, "running_as_pending", lambda: True)
    monkeypatch.setattr(litellm_reload, "ready", lambda seconds: True)
    monkeypatch.setattr(litellm_reload, "lanes_missing_from_router", lambda: [])
    monkeypatch.setattr(litellm_reload.time, "sleep", lambda seconds: None)

    calls = {"n": 0}

    def in_flight():
        calls["n"] += 1
        return 2 if calls["n"] <= 2 else 0          # still busy twice, drained on the third check

    monkeypatch.setattr(litellm_reload, "requests_in_flight", in_flight)
    restarted, touches = [], []
    monkeypatch.setattr(litellm_reload.subprocess, "run", _stub_run(restarted, touches))
    monkeypatch.setattr(sys, "argv", ["litellm-reload", "--now", "--force", "--why", "operator"])

    state = litellm_reload.load()
    state["deferred_since"] = litellm_reload.time.time()   # this is a follow-up call, not the first
    litellm_reload.save(state)

    rc = litellm_reload.main()

    assert rc == 0
    assert restarted, "the pending run must still restart once the drain clears, not vanish"
    assert not touches, "it must never call schedule()/systemd on its own unit while waiting in place"


def test_pre_fix_pending_run_never_restarts_it_just_redefers(monkeypatch, tmp_path):
    """Proof (fail-before): the identical scenario against the pre-fix file at PRE_FIX_SHA (this repo's
    HEAD before the fix) re-enters the defer branch and calls `schedule()` again instead of ever
    restarting. In production that `schedule()` call is what kills the pending unit's own process (see
    the module docstring); here, with no systemd cgroup to die in, the observable defect is still
    exactly the measured symptom: no `systemctl restart litellm`, ever, while the pending run keeps
    finding requests in flight - and the call that would have killed it (`systemctl stop`/`reset-failed`
    or `systemd-run` on its own unit) is made anyway.
    """
    old_src = conftest.git_show("%s:devtools-stacks/litellm/litellm-reload" % PRE_FIX_SHA)
    path = tmp_path / "litellm-reload-prefix"
    path.write_text(old_src, encoding="utf-8")
    module = conftest._load_module_from_path(str(path), "litellm_reload_prefix", {})
    module.CONFIG = str(tmp_path / "config.yaml")
    module.POLICY = str(tmp_path / "providers.yaml")
    module.ENV = str(tmp_path / ".env")
    module.STATE = str(tmp_path / "state.json")
    module.LOCK = str(tmp_path / "litellm-reload.lock")

    import io
    import os
    monkeypatch.setattr(module, "hold", lambda: io.open(os.devnull, "w"))
    monkeypatch.setattr(module, "ready", lambda seconds: True)
    monkeypatch.setattr(module, "lanes_missing_from_router", lambda: [])
    monkeypatch.setattr(module, "requests_in_flight", lambda: 2)   # never drains, as the operator saw
    restarted, touches = [], []
    monkeypatch.setattr(module.subprocess, "run", _stub_run(restarted, touches))
    monkeypatch.setattr(sys, "argv", ["litellm-reload", "--now", "--force", "--why", "operator"])

    state = module.load()
    state["deferred_since"] = module.time.time()
    module.save(state)

    rc = module.main()

    assert rc == 0
    assert not restarted, (
        "expected the pre-fix litellm-reload to never restart here (the bug this task fixed) - got a "
        "restart, so this proof no longer reproduces it")
    assert touches, "the pre-fix code re-enters schedule() on its own unit - the call that kills it live"
