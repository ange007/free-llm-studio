"""model-guard stops pausing the rig for a gateway that was only reloading (core/litellm/model-guard).

rig-model-2026-09-28-a-reloading-gateway-is-not-a-lane-verdict: measured in the journal of
model-guard.service on gateway LXC 104, `journalctl -u model-guard --since 19:24 --until 19:35`:

* 19:25 a full sweep timed out on `code` (75s) and got
  `<urlopen error [Errno 111] Connection refused>` on `reasoning` and `plan` - the local gateway itself
  was not accepting connections, not any lane misbehaving.
* 19:28 the guard nonetheless lowered every agent-lane floor 60 -> 55 and asked for a reload
  ("another reload is in the door right now").
* 19:30-19:34, "after lowering the floor", it re-probed *while litellm was still restarting*: `code` got
  HTTP 400, `reasoning`/`plan` refused the connection again - "nothing fit and the floor is spent", and
  the rig went on limit until 09-29 00:00 UTC (~7h), `usable_lanes` empty, autodispatch refusing every
  room.
* 20:01 a manual `systemctl start model-guard` did one cheap check - `code` answered clean in 17.7s -
  and lifted the pause "419 min early". The lanes were fine the whole time; the pause came from probing
  a gateway that was down or mid-restart.

Separately, `guard.json` read live on 104 after that incident still showed `floors` at 55 with
`floor_original` at 60 while `code` answered - because the early pause-lift path replaced the entire
`lanes` dict with the one lane it re-checked, so `usable(rows) == list(LANES)` (required for the
once-a-day floor restore) could never again be true in one pass.

This file tests, against the real functions sliced out of `model-guard`:

* `gateway_fault()` - the same infra-vs-lane classification `model-repair`'s `proxy_fault()` already uses.
* `confirm_gateway()` - the bounded wait for the gateway's own readiness endpoint.
* `measure_guarded()` - a `dead` verdict that is really the gateway must not read as a lane verdict.
* `replan()` - must not report success until the gateway is confirmed live, not merely until `settle()`
  gives up after its own three-minute poll.
* `merge_lane()` - the paused-branch fix that stops the early lift from wiping the other three lanes.
* `schedule_recheck()` - a pause gets an early re-check rather than waiting for the next 45-minute pass.
"""
import os
import time

import conftest

MODEL_GUARD_PATH = os.path.join(conftest.REPO_ROOT, "core", "litellm", "model-guard")


def _load(names, extra_globals=None):
    return conftest.load_symbols_from_script(MODEL_GUARD_PATH, names=names, extra_globals=extra_globals)


# ---------------------------------------------------------------------------------------------------
# gateway_fault()
# ---------------------------------------------------------------------------------------------------

def _gateway_fault():
    return _load(["gateway_fault"])["gateway_fault"]


def test_connection_refused_is_a_gateway_fault():
    gateway_fault = _gateway_fault()
    assert gateway_fault("<urlopen error [Errno 111] Connection refused>") is True


def test_remote_disconnected_is_a_gateway_fault():
    gateway_fault = _gateway_fault()
    assert gateway_fault("RemoteDisconnected('Remote end closed connection without response')") is True


def test_a_provider_429_is_not_a_gateway_fault():
    """A spent allowance is a fact about a lane's model, not about the local proxy."""
    gateway_fault = _gateway_fault()
    assert gateway_fault("HTTP 429") is False


def test_an_ordinary_model_timeout_string_is_not_misclassified():
    gateway_fault = _gateway_fault()
    assert gateway_fault("no tool call in the response") is False


# ---------------------------------------------------------------------------------------------------
# confirm_gateway() - real logic, fake clock/proxy so the test does not actually sleep
# ---------------------------------------------------------------------------------------------------

class _FakeClock:
    """Stands in for the `time` module: `.sleep(n)` advances the clock instead of blocking."""

    def __init__(self, start=0.0):
        self.now = start

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _load_confirm_gateway(proxy_ready, clock):
    ns = _load(["GATEWAY_WAIT_SECONDS", "confirm_gateway"],
              extra_globals={"proxy_ready": proxy_ready, "say": lambda *a, **k: None, "time": clock})
    return ns["confirm_gateway"]


def test_confirm_gateway_returns_true_at_once_when_already_ready():
    calls = {"n": 0}

    def proxy_ready():
        calls["n"] += 1
        return True

    confirm_gateway = _load_confirm_gateway(proxy_ready, _FakeClock())
    assert confirm_gateway("test") is True
    assert calls["n"] == 1, "must not sleep at all when the gateway is already live"


def test_confirm_gateway_waits_then_succeeds_once_the_gateway_answers():
    calls = {"n": 0}

    def proxy_ready():
        calls["n"] += 1
        return calls["n"] >= 3          # ready on the third look

    confirm_gateway = _load_confirm_gateway(proxy_ready, _FakeClock())
    assert confirm_gateway("test") is True
    assert calls["n"] == 3


def test_confirm_gateway_gives_up_after_its_bound_and_returns_false():
    clock = _FakeClock()
    confirm_gateway = _load_confirm_gateway(lambda: False, clock)
    assert confirm_gateway("test", seconds=30) is False
    assert clock.now >= 30, "must actually have waited the full bound before giving up"


# ---------------------------------------------------------------------------------------------------
# replan() - returns whether the gateway is confirmed live, not merely whether settle() gave up
# ---------------------------------------------------------------------------------------------------

def _load_replan(settle, confirm_gateway, request_plan=None):
    fake_store = type("FakeStore", (), {
        "request_plan": staticmethod(request_plan or (lambda *a, **k: type("R", (), {"stdout": "", "stderr": ""})())),
    })
    ns = _load(["replan"], extra_globals={
        "say": lambda *a, **k: None, "settle": settle, "confirm_gateway": confirm_gateway,
        "gateway_store": fake_store,
    })
    return ns["replan"]


def test_replan_hands_the_guards_verdict_to_the_planner_through_the_one_door():
    asked = []
    replan = _load_replan(settle=lambda *a, **k: True, confirm_gateway=lambda *a, **k: True,
                          request_plan=lambda **k: asked.append(k) or type("R", (), {"stdout": "", "stderr": ""})())
    assert replan(False, urgent={"code": "prov/dead-head"}) is True
    assert asked == [{"urgent": {"code": "prov/dead-head"}, "timeout": 1800}]


def test_replan_dry_run_reports_true_without_touching_anything():
    calls = {"settle": 0, "confirm": 0}
    replan = _load_replan(
        settle=lambda *a, **k: calls.__setitem__("settle", calls["settle"] + 1) or True,
        confirm_gateway=lambda *a, **k: calls.__setitem__("confirm", calls["confirm"] + 1) or True)
    assert replan(True) is True
    assert calls == {"settle": 0, "confirm": 0}


def test_replan_true_when_settle_alone_confirms_readiness():
    calls = {"confirm": 0}
    replan = _load_replan(
        settle=lambda *a, **k: True,
        confirm_gateway=lambda *a, **k: calls.__setitem__("confirm", calls["confirm"] + 1) or True)
    assert replan(False) is True
    assert calls["confirm"] == 0, "no need for the longer wait when settle() already saw it ready"


def test_replan_still_true_when_settle_gives_up_but_confirm_gateway_then_sees_it():
    """The exact bug: `settle()`'s 3-minute poll can end before a concurrent reload finishes -
    `confirm_gateway()` is the second, longer look that must be given before giving up."""
    replan = _load_replan(settle=lambda *a, **k: False, confirm_gateway=lambda *a, **k: True)
    assert replan(False) is True


def test_replan_false_when_the_gateway_never_comes_back():
    replan = _load_replan(settle=lambda *a, **k: False, confirm_gateway=lambda *a, **k: False)
    assert replan(False) is False


# ---------------------------------------------------------------------------------------------------
# measure_guarded() - a dead verdict that is the gateway itself must not become a lane verdict
# ---------------------------------------------------------------------------------------------------

LANES = ("code", "review", "reasoning", "plan")


def _load_measure_guarded(measure, proxy_ready, confirm_gateway):
    ns = _load(["measure_guarded", "GATEWAY_WAIT_SECONDS"], extra_globals={
        "measure": measure, "proxy_ready": proxy_ready, "confirm_gateway": confirm_gateway,
        "LANES": LANES, "say": lambda *a, **k: None,
        "gateway_fault": _gateway_fault(),
    })
    return ns["measure_guarded"]


def _row(verdict, detail=""):
    return {"verdict": verdict, "seconds": 1.0, "served": "x", "detail": detail, "checked": 0}


def test_measure_guarded_leaves_a_healthy_sweep_untouched():
    rows = {lane: _row("ok") for lane in LANES}
    measure_guarded = _load_measure_guarded(
        measure=lambda token: rows, proxy_ready=lambda: True, confirm_gateway=lambda *a, **k: True)
    out_rows, gateway_down = measure_guarded("token")
    assert out_rows == rows
    assert gateway_down is False


def test_measure_guarded_reproduces_the_2026_09_28_incident_shape():
    """The measured shape: `code` times out, `reasoning`/`plan` refuse the connection, and the gateway
    never comes back within the bound - this must be reported as `gateway_down`, not as three dead lanes
    ready to be denied or paused on."""
    dead_rows = {
        "code": _row("dead", "timed out"),
        "review": _row("ok"),
        "reasoning": _row("dead", "<urlopen error [Errno 111] Connection refused>"),
        "plan": _row("dead", "<urlopen error [Errno 111] Connection refused>"),
    }
    measure_guarded = _load_measure_guarded(
        measure=lambda token: dead_rows, proxy_ready=lambda: False, confirm_gateway=lambda *a, **k: False)
    out_rows, gateway_down = measure_guarded("token")
    assert gateway_down is True
    assert out_rows == dead_rows, "the caller gets what was measured, but must not act on it"


def test_measure_guarded_reprobes_once_the_gateway_answers_again():
    """When the gateway comes back inside the bound, the sweep is retaken - not judged on stale rows."""
    first = {lane: _row("dead", "Connection refused") for lane in LANES}
    second = {lane: _row("ok") for lane in LANES}
    calls = {"n": 0}

    def measure(token):
        calls["n"] += 1
        return first if calls["n"] == 1 else second

    measure_guarded = _load_measure_guarded(
        measure=measure, proxy_ready=lambda: False, confirm_gateway=lambda *a, **k: True)
    out_rows, gateway_down = measure_guarded("token")
    assert gateway_down is False
    assert out_rows == second
    assert calls["n"] == 2


def test_measure_guarded_does_not_excuse_a_real_lane_failure():
    """A dead lane whose detail is an ordinary provider complaint, with the gateway itself answering
    fine, must still be judged as a lane failure - this fix must not swallow every dead verdict."""
    rows = {
        "code": _row("ok"),
        "review": _row("ok"),
        "reasoning": _row("dead", "HTTP 402 - no credit"),
        "plan": _row("ok"),
    }
    measure_guarded = _load_measure_guarded(
        measure=lambda token: rows, proxy_ready=lambda: True, confirm_gateway=lambda *a, **k: True)
    out_rows, gateway_down = measure_guarded("token")
    assert gateway_down is False
    assert out_rows == rows


# ---------------------------------------------------------------------------------------------------
# merge_lane() - the paused-branch early lift must not wipe the other lanes' state
# ---------------------------------------------------------------------------------------------------

def _merge_lane():
    return _load(["merge_lane"])["merge_lane"]


def test_merge_lane_keeps_the_other_lanes_state_the_live_bug():
    """The exact live shape read from `guard.json` on 2026-09-28: three lanes' rows already on file,
    an early lift re-checks only `code`."""
    merge_lane = _merge_lane()
    state = {"lanes": {
        "code": {"verdict": "dead", "seconds": 0, "served": "", "detail": "old", "checked": 1},
        "review": {"verdict": "ok", "seconds": 3.5, "served": "m", "detail": "tool call", "checked": 2},
        "reasoning": {"verdict": "ok", "seconds": 4.0, "served": "m", "detail": "tool call", "checked": 3},
        "plan": {"verdict": "ok", "seconds": 4.0, "served": "m", "detail": "tool call", "checked": 3},
    }}
    fresh = {"verdict": "ok", "seconds": 17.7, "served": "nemotron", "detail": "tool call", "checked": 9}

    rows = merge_lane(state, "code", fresh)

    assert rows["code"] == fresh
    assert rows["review"]["verdict"] == "ok"
    assert rows["reasoning"]["verdict"] == "ok"
    assert rows["plan"]["verdict"] == "ok"
    assert set(rows) == {"code", "review", "reasoning", "plan"}, \
        "an early lift must not drop the other lanes' last known verdicts"


def test_merge_lane_with_no_prior_state_holds_only_the_fresh_lane():
    merge_lane = _merge_lane()
    fresh = {"verdict": "ok", "seconds": 1.0, "served": "m", "detail": "tool call", "checked": 1}
    rows = merge_lane({}, "code", fresh)
    assert rows == {"code": fresh}


# ---------------------------------------------------------------------------------------------------
# schedule_recheck() - a pause gets an early re-check, not a 45-minute wait
# ---------------------------------------------------------------------------------------------------

def test_schedule_recheck_asks_systemd_for_a_run_inside_fifteen_minutes():
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return type("R", (), {"returncode": 0})()

    ns = _load(["PAUSE_RECHECK_MIN", "PAUSE_RECHECK_UNIT", "schedule_recheck"],
              extra_globals={"subprocess": type("S", (), {"run": staticmethod(fake_run)}),
                              "say": lambda *a, **k: None})
    schedule_recheck = ns["schedule_recheck"]
    schedule_recheck()

    run_calls = [c for c in calls if c[0] == "systemd-run"]
    assert run_calls, "must ask systemd-run to schedule a callback"
    cmd = run_calls[0]
    assert "--on-active=%ds" % (ns["PAUSE_RECHECK_MIN"] * 60) in cmd
    assert ns["PAUSE_RECHECK_MIN"] * 60 <= 15 * 60, "the recheck must land within ~15 minutes"
    assert "/usr/local/bin/model-guard" in cmd
