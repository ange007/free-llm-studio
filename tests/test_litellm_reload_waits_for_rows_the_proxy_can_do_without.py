"""A write that only adds fallback-tail rows (or heads nothing urgent hangs on) waits for a restart that happens anyway.

Measured 2026-10-17 on LXC 104 (journal, 7 days): 161 starts of litellm.service, 23 a day; the config diff behind each
restart (`gateway_store.restart_view`) was a `-fbN` row alone in 20, a head of a lane no room runs on in 31, a head of a
lane rooms run on in 83, and 23 came within ten minutes of the one before. A restart costs ~33 s of no gateway and
cuts what outlives the 150 s drain, and rooms are long conversations.

The running proxy keeps serving what it holds (`gateway_store.publish` keeps the old head and prunes every chain link to a
row it lacks), so none of those rows is needed the moment it is written. `litellm-reload` therefore holds a write whose
not-held rows are all lazy (`lazy_rows`), until a restart is needed anyway, or until it has been held RELOAD_LAZY_HOLD_SECONDS
and the gateway has been quiet RELOAD_LAZY_QUIET_SECONDS, or RELOAD_LAZY_MAX_SECONDS whatever the traffic. `--urgent`
(a head a caller measured dead), `--now` and `--force` never wait; a room lane's head waits only while the head the proxy
holds is not in the router's cooldown.
"""
import json
import sys
import time

import yaml


class _Result:
    stdout, stderr, returncode = "", "", 0


def _row(name, model):
    return {"model_name": name, "litellm_params": {"model": model, "api_key": "os.environ/K"}}


RUNNING = [_row("code", "p/head"), _row("code-fb1", "p/one"), _row("arbiter", "p/judge"), _row("plan", "p/planner")]


def _setup(litellm_reload, monkeypatch, tmp_path, wanted, cooling=None, snapshot=True, state_extra=None):
    """config.yaml = `wanted`, the running copy = RUNNING, the last applied hash = the current one (only rows differ)."""
    def dump(rows):
        return yaml.safe_dump({"model_list": rows, "router_settings": {"fallbacks": []}}, sort_keys=False)
    (tmp_path / "config.yaml").write_text(dump(wanted), encoding="utf-8")
    (tmp_path / "config.running.yaml").write_text(dump(RUNNING), encoding="utf-8")
    hard, parts = litellm_reload.digest(), litellm_reload.digest_parts()
    state = {"hash": hard, "parts": parts, "rows": [], "restarted_at": time.time() - 7200}
    state.update(state_extra or {})
    litellm_reload.save(state)
    with open(litellm_reload.STARTED, "w", encoding="utf-8") as fh:  # what `--publish` records before every start
        json.dump({"at": state["restarted_at"], "parts": parts, "hash": hard}, fh)
    cooldowns = tmp_path / "cooldowns.json"
    if snapshot:
        cooldowns.write_text(json.dumps({"written": time.time(), "cooldowns": [
            {"model_name": name, "model": model, "remaining": 100.0} for name, model in (cooling or [])]}), encoding="utf-8")
    monkeypatch.setattr(litellm_reload, "COOLDOWNS", str(cooldowns))
    restarted, asked = [], []

    def run(argv, **kwargs):
        argv = list(argv)
        if argv[:2] == ["systemctl", "restart"]:
            restarted.append(True)
        asked.append(argv)
        return _Result()

    monkeypatch.setattr(litellm_reload.subprocess, "run", run)
    monkeypatch.setattr(litellm_reload, "ready", lambda seconds: True)
    monkeypatch.setattr(litellm_reload, "requests_in_flight", lambda: 0)
    monkeypatch.setattr(litellm_reload, "lanes_missing_from_router", lambda: [])
    monkeypatch.setattr(litellm_reload, "quiet_for", lambda seconds: False)
    monkeypatch.setattr(litellm_reload, "LIVE_ASK_GAP", 0)       # a live apply asks the proxy 3 times, 5 s apart, before it gives up: 10 s of nothing per run, and nothing answers here
    return restarted, asked


def _main(litellm_reload, monkeypatch, *argv):
    monkeypatch.setattr(sys, "argv", ["litellm-reload"] + list(argv))
    return litellm_reload.main()


def test_a_new_fallback_row_alone_does_not_restart(litellm_reload, monkeypatch, tmp_path):
    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, RUNNING + [_row("code-fb2", "p/two")])
    assert _main(litellm_reload, monkeypatch, "--why", "model-plan") == 0
    assert not restarted
    assert litellm_reload.load()["lazy_since"] > 0, "the hold is recorded so the maximum can be counted"


def test_a_head_of_a_lane_no_room_runs_on_waits_too(litellm_reload, monkeypatch, tmp_path):
    wanted = [r for r in RUNNING if r["model_name"] != "arbiter"] + [_row("arbiter", "p/other-judge")]
    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, wanted)
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert not restarted


def test_urgent_force_and_now_never_wait(litellm_reload, monkeypatch, tmp_path):
    for flag in ("--urgent", "--force", "--now"):
        restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, RUNNING + [_row("code-fb2", "p/two")])
        _main(litellm_reload, monkeypatch, flag, "--why", "a dead head")
        assert restarted, "%s must restart at once" % flag


SWAPPED = [_row("code", "p/one"), _row("code-fb1", "p/head")] + [r for r in RUNNING if r["model_name"] not in ("code", "code-fb1")]
REPLACED = [_row("code", "p/better")] + [r for r in RUNNING if r["model_name"] != "code"]


def test_a_room_lane_head_never_waits_by_default(litellm_reload, monkeypatch, tmp_path):
    """RELOAD_LAZY_ROOM_HEADS is off: nothing proves a held head is still good, and a room pays for a wrong one."""
    assert litellm_reload.LAZY_ROOM_HEADS is False
    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, SWAPPED)
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert restarted


def _room_heads_on(litellm_reload, monkeypatch, trouble=False):
    monkeypatch.setattr(litellm_reload, "LAZY_ROOM_HEADS", True)
    monkeypatch.setattr(litellm_reload, "quota_trouble", lambda rows: trouble)


def test_with_the_setting_on_a_pure_reorder_waits_while_the_held_head_is_fine(litellm_reload, monkeypatch, tmp_path):
    _room_heads_on(litellm_reload, monkeypatch)
    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, SWAPPED, cooling=[("plan", "p/other")])
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert not restarted


def test_with_the_setting_on_a_head_that_leaves_the_chain_restarts(litellm_reload, monkeypatch, tmp_path):
    _room_heads_on(litellm_reload, monkeypatch)
    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, REPLACED, cooling=[])
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert restarted, "the held head is not in the new chain: it is being replaced, not reordered"


def test_with_the_setting_on_a_head_in_cooldown_restarts_at_once(litellm_reload, monkeypatch, tmp_path):
    _room_heads_on(litellm_reload, monkeypatch)
    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, SWAPPED, cooling=[("code", "p/head")])
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert restarted, "the head the proxy holds is dead: that is the urgent path"


def test_with_the_setting_on_a_spent_or_held_head_restarts(litellm_reload, monkeypatch, tmp_path):
    _room_heads_on(litellm_reload, monkeypatch, trouble=True)
    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, SWAPPED, cooling=[])
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert restarted, "quota_gate holds the head the proxy serves"


def test_with_the_setting_on_no_cooldown_snapshot_restarts(litellm_reload, monkeypatch, tmp_path):
    _room_heads_on(litellm_reload, monkeypatch)
    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, SWAPPED, snapshot=False)
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert restarted, "an unknown head is not a head that may be left"


def test_quota_trouble_reads_the_quota_gates_spent_and_holds(litellm_reload, monkeypatch, tmp_path):
    import types
    seen = {}
    gate = types.SimpleNamespace(
        HOLDS_FILE=str(tmp_path / "holds.json"), spent_now=lambda now: {"prov": (now + 60, "spent", False)},
        deployment_links=lambda rows, now, holds, spent: seen.update(holds=holds, spent=spent) or
        {"code": [{"kind": "spent"}]})
    (tmp_path / "holds.json").write_text('{"holds": [{"key": "K", "model": "m", "until": 1}]}', encoding="utf-8")
    monkeypatch.setitem(sys.modules, "quota_gate", gate)
    assert litellm_reload.quota_trouble([_row("code", "p/head")]) is True
    assert seen["holds"] == [{"key": "K", "model": "m", "until": 1}] and "prov" in seen["spent"]
    gate.deployment_links = lambda rows, now, holds, spent: {"code": [{"kind": ""}]}
    assert litellm_reload.quota_trouble([_row("code", "p/head")]) is False
    gate.spent_now = lambda now: 1 / 0                                  # cannot say: that is trouble
    assert litellm_reload.quota_trouble([_row("code", "p/head")]) is True


def test_a_lane_the_running_proxy_does_not_serve_restarts(litellm_reload, monkeypatch, tmp_path):
    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, RUNNING + [_row("brand-new-lane", "p/x")])
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert restarted


def test_the_hold_ends_after_its_hour_when_quiet_and_after_its_maximum_whatever_the_traffic(litellm_reload, monkeypatch,
                                                                                            tmp_path):
    wanted = RUNNING + [_row("code-fb2", "p/two")]
    held = {"lazy_since": time.time() - litellm_reload.LAZY_HOLD - 5}
    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, wanted, state_extra=held)
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert not restarted, "held long enough but the gateway is not quiet"

    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, wanted, state_extra=held)
    monkeypatch.setattr(litellm_reload, "quiet_for", lambda seconds: True)
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert restarted and litellm_reload.load()["lazy_since"] == 0

    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, wanted,
                          state_extra={"lazy_since": time.time() - litellm_reload.LAZY_MAX - 5})
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert restarted, "the maximum does not wait for a quiet moment"


def test_a_change_that_needs_a_restart_carries_the_held_rows_with_it(litellm_reload, monkeypatch, tmp_path):
    """A callback or .env change is a restart anyway; the lazy rows ride it (the unit's ExecStartPre copies the file)."""
    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, RUNNING + [_row("code-fb2", "p/two")])
    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")
    _main(litellm_reload, monkeypatch, "--why", "key-health")
    assert restarted


def test_two_requests_inside_the_gap_share_one_restart(litellm_reload, monkeypatch, tmp_path):
    assert litellm_reload.MIN_GAP == 600
    wanted = RUNNING + [_row("code-fb2", "p/two")]
    restarted, asked = _setup(litellm_reload, monkeypatch, tmp_path, wanted, state_extra={"restarted_at": time.time() - 300})
    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")
    _main(litellm_reload, monkeypatch, "--why", "key-health")
    assert not restarted, "five minutes after the last restart a non-urgent request is coalesced, not restarted"


def test_the_recheck_timer_applies_a_hold_that_reached_its_maximum_and_is_silent_otherwise(litellm_reload, monkeypatch,
                                                                                         tmp_path):
    """The maximum is only checked when `litellm-reload` is called; the timer's `--recheck` is the call that always comes."""
    assert litellm_reload.LAZY_MAX == 7200
    wanted = RUNNING + [_row("code-fb2", "p/two")]
    restarted, asked = _setup(litellm_reload, monkeypatch, tmp_path, wanted)
    _main(litellm_reload, monkeypatch, "--recheck", "--why", "lazy-recheck")
    assert not restarted and not any(a[:1] == ["logger"] for a in asked), "nothing is held: no restart, no journal line"

    restarted, _ = _setup(litellm_reload, monkeypatch, tmp_path, wanted,
                          state_extra={"lazy_since": time.time() - litellm_reload.LAZY_MAX - 5})
    _main(litellm_reload, monkeypatch, "--recheck", "--why", "lazy-recheck")
    assert restarted and litellm_reload.load()["lazy_since"] == 0

    # a hold already under way: its live-apply refusal was said once when it began (`declined` keeps the reason)
    said = "the proxy did not answer /model/info %d times in a row" % litellm_reload.LIVE_ASKS
    monkeypatch.setattr(litellm_reload, "LIVE_ASK_GAP", 0)
    restarted, asked = _setup(litellm_reload, monkeypatch, tmp_path, wanted,
                              state_extra={"lazy_since": time.time() - 60, "declined": said})
    _main(litellm_reload, monkeypatch, "--recheck", "--why", "lazy-recheck")
    assert not restarted and not any(a[:1] == ["logger"] for a in asked), ("still held: the timer says nothing",
                                                                          [a for a in asked if a[:1] == ["logger"]])


def test_the_recheck_units_call_the_tool_every_five_minutes():
    import os
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core", "litellm",
                        "litellm-reload-recheck")
    service, timer = open(base + ".service", encoding="utf-8").read(), open(base + ".timer", encoding="utf-8").read()
    assert "ExecStart=/usr/local/bin/litellm-reload --recheck --why lazy-recheck" in service and "OnFailure=" not in service
    dropin = os.path.join(os.path.dirname(base), "..", "..", "devtools-stacks", "systemd", "rig-dropins", "litellm-reload-recheck.service.d",
                          "10-rig-onfailure.conf")                 # the rig tells who to notify: W6 of the core design
    assert "OnFailure=rig-notify@%n.service" in open(dropin, encoding="utf-8").read()
    assert "OnUnitActiveSec=5min" in timer and "WantedBy=timers.target" in timer


def test_the_lock_comes_before_the_state_is_read(litellm_reload, monkeypatch, tmp_path):
    """Read before the lock, the state and digests could be a holder's old ones (the 12:13:25 race)."""
    import io
    import os
    order = []
    real_load = litellm_reload.load
    monkeypatch.setattr(litellm_reload, "hold", lambda: order.append("hold") or io.open(os.devnull, "w"))
    monkeypatch.setattr(litellm_reload, "load", lambda: order.append("load") or real_load())
    _setup(litellm_reload, monkeypatch, tmp_path, RUNNING)
    order.clear()
    _main(litellm_reload, monkeypatch, "--why", "model-plan")
    assert order[:2] == ["hold", "load"], order


def test_an_urgent_caller_waits_for_the_reload_holding_the_door_and_a_routine_one_leaves(litellm_reload, monkeypatch):
    import argparse
    import io
    import os
    handle = io.open(os.devnull, "w")
    busy = {"n": 0}

    def hold():
        busy["n"] += 1
        return None if busy["n"] < 4 else handle

    monkeypatch.setattr(litellm_reload, "hold", hold)
    monkeypatch.setattr(litellm_reload.time, "sleep", lambda seconds: None)
    urgent = argparse.Namespace(urgent=True, now=False, force=False)
    assert litellm_reload.acquire(urgent) is handle and busy["n"] == 4

    busy["n"] = 0
    routine = argparse.Namespace(urgent=False, now=False, force=False)
    assert litellm_reload.acquire(routine) is None and busy["n"] == 1

    busy["n"] = -10 ** 6                                    # never free: the wait is bounded
    clock = {"t": 0.0}
    monkeypatch.setattr(litellm_reload.time, "time", lambda: clock.__setitem__("t", clock["t"] + 50) or clock["t"])
    assert litellm_reload.acquire(urgent) is None
