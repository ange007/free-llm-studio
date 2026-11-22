"""model-autoroute does not judge a proposal against a proxy that is not there.

Measured on gateway LXC 104 (`journalctl -u model-autoroute-apply`): the weekly apply failed on 2026-10-11 and again on
2026-10-18 with the same shape. The planner's write asked for a reload; in-flight requests deferred the restart the full
150 s, the stop drained 20 s, the start took 11 s - and `settle()` gave up at 180 s, 3 s and 11 s before the proxy listened.
`verify_tiers()` then read `Connection refused` on all six tiers as "the proposal is bad", rolled the proposal back, and the
rollback's own reload (deferred another 150 s) timed out the same way: exit 1.

Held here: the wait covers what a restart can take; a proxy that is absent is "not measured" and never a verdict; only a
measured failure rolls a proposal back.
"""
import os
import sys

import conftest

LITELLM = conftest.GATEWAY_DIR
if LITELLM not in sys.path:
    sys.path.append(LITELLM)

REFUSED = "<urlopen error [Errno 111] Connection refused>"


def _load():
    return conftest._load_module_from_path(os.path.join(LITELLM, "model-autoroute"), "model_autoroute", {})


class _Clock:
    """Stands in for `time`: `.sleep(n)` advances the clock instead of blocking."""

    def __init__(self):
        self.now = 0.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_the_settle_wait_covers_a_deferred_restart_and_a_slow_start():
    mod = _load()
    # 150 s in-flight deferral + 20 s stop drain + the start (measured 11 s median, 85 s worst): the old 180 was below it.
    assert mod.SETTLE_WAIT > 180
    assert mod.SETTLE_WAIT >= mod.DEFER_MAX + mod.STOP_WAIT + mod.START_WAIT


def test_a_restart_that_lands_after_the_old_180_s_is_waited_for(monkeypatch):
    mod = _load()
    clock = _Clock()
    monkeypatch.setattr(mod, "time", clock)
    monkeypatch.setattr(mod, "proxy_ready", lambda seconds=5: clock.now >= 195)       # the 2026-10-18 shape: 180 s + 15
    monkeypatch.setattr(mod.gateway_store, "reload_pending", lambda: False)
    assert mod.wait_ready() is True


def test_a_proxy_that_never_comes_is_reported_not_ready(monkeypatch):
    mod = _load()
    clock = _Clock()
    monkeypatch.setattr(mod, "time", clock)
    monkeypatch.setattr(mod, "proxy_ready", lambda seconds=5: False)
    monkeypatch.setattr(mod.gateway_store, "reload_pending", lambda: False)
    assert mod.wait_ready(60) is False
    assert 60 <= clock.now < 70


def test_the_old_proxys_readiness_does_not_count_while_a_reload_is_pending(monkeypatch):
    mod = _load()
    clock = _Clock()
    monkeypatch.setattr(mod, "time", clock)
    monkeypatch.setattr(mod, "proxy_ready", lambda seconds=5: True)
    monkeypatch.setattr(mod.gateway_store, "reload_pending", lambda: clock.now < 100)
    assert mod.wait_ready() is True
    assert clock.now >= 100


def test_proxy_fault_names_an_absent_proxy_and_not_a_bad_tier():
    mod = _load()
    for detail in (REFUSED, "RemoteDisconnected('Remote end closed connection without response')", "HTTP Error 503: Service Unavailable",
                   "HTTP Error 400: Invalid model name"):
        assert mod.proxy_fault(detail) is True, detail
    for detail in ("HTTP Error 429: Too Many Requests", "timed out", "HTTP Error 400: Bad Request"):
        assert mod.proxy_fault(detail) is False, detail


def _asks(mod, monkeypatch, answers):
    asked = []

    def ask(alias, key):
        asked.append(alias)
        return answers.pop(0)
    monkeypatch.setattr(mod, "ask_tier", ask)
    monkeypatch.setattr(mod, "say", lambda *a, **k: None)
    return asked


def test_a_tier_refused_while_the_proxy_restarts_is_asked_again_once_it_is_back(monkeypatch):
    mod = _load()
    asked = _asks(mod, monkeypatch, [(False, REFUSED, 0.0), (True, "plan-route", 1.0)])
    monkeypatch.setattr(mod, "wait_ready", lambda *a, **k: True)
    assert mod.probe_tier("plan", "k") == ("ok", "plan-route", 1.0)
    assert asked == ["plan", "plan"]


def test_a_proxy_still_absent_on_the_second_ask_leaves_the_tier_unmeasured(monkeypatch):
    mod = _load()
    _asks(mod, monkeypatch, [(False, REFUSED, 0.0), (False, REFUSED, 0.0)])
    monkeypatch.setattr(mod, "wait_ready", lambda *a, **k: True)
    assert mod.probe_tier("plan", "k")[0] == "unmeasured"


def test_a_proxy_that_does_not_come_back_is_not_a_second_ask(monkeypatch):
    mod = _load()
    asked = _asks(mod, monkeypatch, [(False, REFUSED, 0.0)])
    monkeypatch.setattr(mod, "wait_ready", lambda *a, **k: False)
    assert mod.probe_tier("plan", "k")[0] == "unmeasured"
    assert asked == ["plan"]


def test_a_tier_the_proxy_answered_badly_is_a_verdict_without_waiting(monkeypatch):
    mod = _load()
    waited = []
    asked = _asks(mod, monkeypatch, [(False, "HTTP Error 429: Too Many Requests", 3.0)])
    monkeypatch.setattr(mod, "wait_ready", lambda *a, **k: waited.append(1) or True)
    assert mod.probe_tier("review", "k")[0] == "bad"
    assert asked == ["review"] and not waited


def test_a_tier_answered_from_the_local_floor_is_bad(monkeypatch):
    mod = _load()
    _asks(mod, monkeypatch, [(True, "floor-model", 1.0)])
    monkeypatch.setattr(mod.provider_map, "is_local", lambda who: True)
    assert mod.probe_tier("code", "k")[0] == "bad"


def test_verify_tiers_separates_measured_failures_from_unmeasured_tiers(monkeypatch):
    mod = _load()
    monkeypatch.setattr(mod.env, "master_key", lambda: "k")             # the one reader of the gateway's .env (lib/env.py), since core e3a85475
    verdicts = {"plan": "ok", "code": "bad", "review": "unmeasured"}
    monkeypatch.setattr(mod, "probe_tier", lambda alias, key: (verdicts.get(alias, "ok"), "x", 0.1))
    monkeypatch.setattr(mod.provider_map, "is_local", lambda who: False)
    rows, bad, unmeasured = mod.verify_tiers()
    assert len(rows) == len(mod.TIERS)
    assert [b.split()[0] for b in bad] == ["code"]
    assert [u.split()[0] for u in unmeasured] == ["review"]


# ---- main(--apply): what is done with the three outcomes ---------------------------------------------------------

class _Done:
    stdout = "Wrote /etc/litellm/plan-membership.json\n"
    stderr = ""


def _apply(mod, monkeypatch, settle, verify):
    """`main(--apply)` with every outside effect stubbed; returns (exit code, notices, restores, settles)."""
    notices, restores, settles = [], [], []
    monkeypatch.setattr(sys, "argv", ["model-autoroute", "--apply"])
    monkeypatch.setattr(mod, "duplicate_routes", lambda *a, **k: {})
    monkeypatch.setattr(mod, "aliases", lambda path: {})
    monkeypatch.setattr(mod, "registry_is_readable", lambda: (True, "17 providers"))
    monkeypatch.setattr(mod, "run", lambda *a, **k: (0, "ok\n"))
    monkeypatch.setattr(mod, "say", lambda *a, **k: None)
    monkeypatch.setattr(mod, "notify", lambda title, body: notices.append(title))
    monkeypatch.setattr(mod.gateway_store, "copy_config", lambda *a, **k: None)
    monkeypatch.setattr(mod.gateway_store, "request_plan", lambda **k: _Done())
    monkeypatch.setattr(mod.gateway_store, "restore_config", lambda *a, **k: restores.append(a) or "")
    monkeypatch.setattr(mod, "settle", lambda why, *a, **k: settles.append(why) or settle(why))
    monkeypatch.setattr(mod, "verify_tiers", verify)
    return mod.main(), notices, restores, settles


def test_a_proxy_that_never_became_ready_is_not_a_verdict_and_nothing_is_rolled_back(monkeypatch):
    mod = _load()
    asked = []
    code, notices, restores, settles = _apply(mod, monkeypatch, lambda why: False,
                                              lambda: asked.append(1) or ([], ["plan did not answer"], []))
    assert code == 1
    assert not asked, "no tier may be asked of a proxy that is not ready"
    assert not restores
    assert notices == ["Autoroute: the weekly proposal was installed but not verified"]


def test_unmeasured_tiers_alone_do_not_roll_a_proposal_back(monkeypatch):
    mod = _load()
    code, notices, restores, settles = _apply(mod, monkeypatch, lambda why: True,
                                              lambda: (["plan"], [], ["plan not measured: " + REFUSED]))
    assert code == 1
    assert not restores
    assert notices == ["Autoroute: the weekly proposal is only partly verified"]


def test_a_measured_failure_still_rolls_back_and_waits_for_the_rollback(monkeypatch):
    mod = _load()
    results = [(["plan"], ["plan did not answer: HTTP Error 429"], []), (["plan"], [], [])]
    code, notices, restores, settles = _apply(mod, monkeypatch, lambda why: True, lambda: results.pop(0))
    assert code == 0
    assert len(restores) == 1
    assert settles == ["applying the weekly proposal", "rolling back the weekly proposal"]
    assert notices == ["Autoroute: the change was rolled back"]


def test_a_rollback_the_proxy_does_not_survive_is_reported_and_not_re_verified(monkeypatch):
    mod = _load()
    verified = []
    answers = iter([True, False])
    code, notices, restores, settles = _apply(
        mod, monkeypatch, lambda why: next(answers),
        lambda: verified.append(1) or (["plan"], ["plan did not answer: HTTP Error 429"], []))
    assert code == 1
    assert len(verified) == 1
    assert notices == ["Autoroute: rolled back, but the proxy is not answering"]


def test_a_clean_verification_keeps_the_proposal(monkeypatch):
    mod = _load()
    code, notices, restores, settles = _apply(mod, monkeypatch, lambda why: True, lambda: (["plan"], [], []))
    assert code == 0
    assert not restores
