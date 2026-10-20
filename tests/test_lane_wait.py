"""Tier 1 for the gateway no-stall pieces that do not need litellm (rig-model-2026-10-04-gateway-p2/p3/p4).

`lane_wait.py`'s decisions with a fake router, a fake clock and a fake sleep: who may wait, the bound, the earliest
return, the stagger. `live_timeout.py`'s lookup. `litellm-reload`'s digest ignoring a timeout-only change.
`quota-replan`'s adapt tick. The behaviour against the REAL litellm.Router is tier 1b
(tests/test_gateway_no_stall_router.py); a stand-in Router would not have shown the design's seam bug.
"""
import asyncio
import importlib.util
import os
import sys

import pytest

import conftest

GATEWAY = conftest.GATEWAY_DIR
T0 = 1791100000.0


def _lane_wait(monkeypatch):
    monkeypatch.setitem(sys.modules, "litellm", None)                  # `import litellm` fails: pure helpers only
    spec = importlib.util.spec_from_file_location("t_lane_wait_%d" % next(conftest._counter),
                                                  os.path.join(GATEWAY, "lane_wait.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    clock = {"t": T0, "slept": []}

    async def sleep(seconds, *args):
        clock["slept"].append(round(seconds, 3))
        clock["t"] += seconds

    module._now = lambda: clock["t"]
    module._sleep = sleep
    module.JITTER = 0.0
    module._clock = clock
    return module


class Cooldowns(object):
    def __init__(self, router):
        self.router = router

    def get_active_cooldowns(self, ids, _span):
        return [(i, {"timestamp": self.router.cooling[i][0], "cooldown_time": self.router.cooling[i][1]})
                for i in ids if i in self.router.cooling and
                self.router.cooling[i][0] + self.router.cooling[i][1] > self.router.clock["t"]]


class Router(object):
    cooldown_time = 60

    def __init__(self, clock, groups, fallbacks, cooling=None):
        self.clock, self.groups, self.fallbacks, self.cooling = clock, groups, fallbacks, cooling or {}
        self.cooldown_cache = Cooldowns(self)

    def get_model_list(self, model_name=None):
        return [{"model_name": model_name, "model_info": {"id": i}, "litellm_params": {"model": "nvidia_nim/%s" % i}}
                for i in self.groups.get(model_name, [])]


def _router(module, cooling, groups=None):
    groups = groups or {"lane": ["d0"], "lane-fb1": ["d1"], "lane-fb2": ["d2"]}
    return Router(module._clock, groups, [{"lane": ["lane-fb1", "lane-fb2"]}], cooling)


class Err(Exception):
    def __init__(self, text="x", status_code=None):
        super().__init__(text)
        self.status_code = status_code


class RateLimitError(Err):
    pass


def _state(deadline=240.0, start=T0):
    return {"id": "x", "start": start, "deadline": start + deadline, "attempts": 1}


# --- who waits and the bound ------------------------------------------------------------------------------

def _rig_wait_callers():
    """The value this rig's own hooks.env gives LANE_WAIT_CALLERS (the file that ships to /etc/litellm/hooks.env)."""
    sys.path.insert(0, conftest.GATEWAY_LIB)
    try:
        import env
        with open(os.path.join(conftest.RIG_GATEWAY_DIR, "hooks.env"), encoding="utf-8") as handle:
            return env.parse(handle.read())["LANE_WAIT_CALLERS"]
    finally:
        sys.path.remove(conftest.GATEWAY_LIB)


# The rule the module had before the callers became a setting, kept here to prove the rig's configured value decides the same.
def _the_rule_before_it_was_a_setting(alias):
    import re
    name = str(alias or "")
    return bool(re.match(r"^room-[0-9a-f]{8}-", name)) or name.startswith(("oh-telegram-",))


ALIASES = ("room-0123abcd-task-1", "room-0123abcd-", "room-0123ABCD-task", "room-0123abc-task", "room-0123abcde-task",
           "room-0123abcd", "xroom-0123abcd-t", "oh-telegram-1785886085", "oh-telegram-", "oh-telegram", "Oh-Telegram-1",
           "open-webui", "rig-lead", "", None, "room-xyz", "(no alias)", "last-chance-ladder", "rung-last-chance",
           "room-0123abcg-task", " oh-telegram-1", "ROOM-0123abcd-t")


def test_the_rigs_configured_callers_decide_as_the_rule_it_replaced_did(monkeypatch):
    m = _lane_wait(monkeypatch)
    monkeypatch.setenv("LANE_WAIT_CALLERS", _rig_wait_callers())
    for alias in ALIASES:
        assert m.waits_allowed(alias) == _the_rule_before_it_was_a_setting(alias), repr(alias)
    assert m.waits_allowed("room-0123abcd-task-1") and m.waits_allowed("oh-telegram-1785886085")
    assert not m.waits_allowed("open-webui") and not m.waits_allowed("") and not m.waits_allowed("room-xyz")


def test_the_rig_value_is_read_from_hooks_env_when_the_environment_has_none(monkeypatch, tmp_path, live_lib):
    m = _lane_wait(monkeypatch)
    monkeypatch.delenv("LANE_WAIT_CALLERS", raising=False)
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "hooks.env").write_text('LANE_WAIT_CALLERS="%s"\n' % _rig_wait_callers())
    monkeypatch.setenv("FREE_LLM_ETC", str(etc))
    for alias in ALIASES:
        assert m.waits_allowed(alias) == _the_rule_before_it_was_a_setting(alias), repr(alias)


def test_the_default_lets_every_authenticated_key_wait_and_the_setting_narrows_it(monkeypatch):
    m = _lane_wait(monkeypatch)
    monkeypatch.delenv("LANE_WAIT_CALLERS", raising=False)
    for alias in ("open-webui", "my-script", "room-0123abcd-task-1", "", None):
        assert m.waits_allowed(alias), alias
    monkeypatch.setenv("LANE_WAIT_CALLERS", "my-*, batch")
    assert m.waits_allowed("my-script") and m.waits_allowed("batch")
    assert not m.waits_allowed("batch-2") and not m.waits_allowed("open-webui") and not m.waits_allowed("")
    monkeypatch.setenv("LANE_WAIT_CALLERS", "")
    assert not m.waits_allowed("my-script"), "an empty setting switches waiting off"


def test_the_bound_is_the_smaller_of_the_deadline_and_start_plus_240_minus_the_minimum_link(monkeypatch):
    m = _lane_wait(monkeypatch)
    assert m.bound_of(_state(240)) == T0 + 220
    assert m.bound_of(_state(100)) == T0 + 80, "a short deadline binds"
    assert m.bound_of(_state(900)) == T0 + 220, "the lead budget (900 s) never extends it: a 300 s client"
    assert m.bound_of({"start": "x"}) is None and m.bound_of(None) is None, "no clock, no wait"


def test_the_chain_of_a_lane_follows_its_fallbacks_without_looping(monkeypatch):
    m = _lane_wait(monkeypatch)
    router = _router(m, {})
    assert m.chain_of(router, "lane") == ["lane", "lane-fb1", "lane-fb2"]
    router.fallbacks = [{"a": ["b"]}, {"b": ["a", "c"]}]
    assert m.chain_of(router, "a") == ["a", "b", "c"]


# --- the earliest return ----------------------------------------------------------------------------------

def test_the_earliest_return_is_precise_only_when_every_link_is_cooling(monkeypatch):
    m = _lane_wait(monkeypatch)
    router = _router(m, {"d0": (T0 - 10, 60), "d1": (T0 - 40, 60), "d2": (T0 - 5, 60)})
    rows = m.returns(router, "lane", T0)
    assert dict(rows) == {"d0": T0 + 50, "d1": T0 + 20, "d2": T0 + 55}
    assert m.earliest(rows) == (T0 + 20, True)
    router.cooling.pop("d1")                                           # one link is not cooling: no known return
    assert m.earliest(m.returns(router, "lane", T0)) == (None, False)
    assert m.earliest([]) == (None, False), "an unknown lane has nothing to wait for"


def test_an_expired_cooldown_is_not_a_return_time(monkeypatch):
    m = _lane_wait(monkeypatch)
    router = _router(m, {"d0": (T0 - 100, 60), "d1": (T0 - 10, 60), "d2": (T0 - 10, 60)})
    assert dict(m.returns(router, "lane", T0))["d0"] is None


def test_a_provider_spent_until_its_reset_counts_as_a_return_time(monkeypatch):
    m = _lane_wait(monkeypatch)
    router = _router(m, {"d0": (T0 - 1, 600)})
    gate = importlib.util.spec_from_file_location("quota_gate", os.path.join(GATEWAY, "quota_gate.py"))
    module = importlib.util.module_from_spec(gate)
    gate.loader.exec_module(module)
    monkeypatch.setitem(sys.modules, "quota_gate", module)
    spent = {"nvidia_nim": (T0 + 3000, "spent", False)}
    rows = dict(m.returns(router, "lane", T0, spent))
    assert rows == {"d0": T0 + 599, "d1": T0 + 3000, "d2": T0 + 3000}, "cooldown and quota both count"


# --- what follows a failed walk ---------------------------------------------------------------------------

def _decide(m, router, error, state=None, walked=1):
    return asyncio.run(m._walk_again(router, "lane", error, state or _state(), walked))


def test_a_return_inside_the_bound_is_slept_to_once_and_the_walk_goes_again(monkeypatch):
    m = _lane_wait(monkeypatch)
    router = _router(m, {"d0": (T0, 60), "d1": (T0, 15), "d2": (T0, 60)})
    monkeypatch.setattr(m, "STAGGER", 0.25)
    _decide(m, router, RateLimitError(status_code=429))
    slept = m._clock["slept"]
    assert slept[0] == pytest.approx(15.0) and slept[1:] == [0.25], slept       # one wait, one stagger tick


def test_a_precise_return_past_the_bound_is_one_clear_429_with_the_time(monkeypatch):
    m = _lane_wait(monkeypatch)
    router = _router(m, {"d0": (T0, 300), "d1": (T0, 300), "d2": (T0, 400)})
    with pytest.raises(m.LaneOutOfQuota) as gone:
        _decide(m, router, RateLimitError(status_code=429))
    assert gone.value.until == T0 + 300
    assert "all providers for lane lane are out of quota until 2026-10-04T" in str(gone.value), str(gone.value)
    assert m._clock["slept"] == [], "it did not sleep"


def test_an_unknown_return_backs_off_for_a_rate_limit_and_gives_up_for_anything_else(monkeypatch):
    m = _lane_wait(monkeypatch)
    router = _router(m, {})
    monkeypatch.setattr(m, "STAGGER", 0.0)
    _decide(m, router, RateLimitError(status_code=429), walked=1)
    _decide(m, router, RateLimitError(status_code=429), walked=3)
    assert m._clock["slept"][0] == 2.0 and 8.0 in m._clock["slept"], m._clock["slept"]
    boom = Err("boom", status_code=500)
    with pytest.raises(Err) as raised:
        _decide(m, router, boom)
    assert raised.value is boom, "a real failure with links left is not capacity"
    late = _state(deadline=30)                                          # bound = start + 10
    err = RateLimitError(status_code=429)
    with pytest.raises(RateLimitError) as raised:
        _decide(m, router, err, state=late, walked=4)                   # backoff 15 s does not fit
    assert raised.value is err


def test_no_wait_for_a_client_error_a_chain_stop_or_after_the_walk_limit(monkeypatch):
    m = _lane_wait(monkeypatch)
    router = _router(m, {"d0": (T0, 15), "d1": (T0, 15), "d2": (T0, 15)})
    for error in (Err("bad", status_code=400), Err("auth", status_code=401), Err("big", status_code=413)):
        with pytest.raises(Err) as raised:
            _decide(m, router, error)
        assert raised.value is error
    stopped = RateLimitError(status_code=429)
    stopped._rig_chain_stop = True
    with pytest.raises(RateLimitError):
        _decide(m, router, stopped)
    with pytest.raises(RateLimitError):
        _decide(m, router, RateLimitError(status_code=429), walked=m.MAX_WALKS)
    assert m._clock["slept"] == []
    _decide(m, router, Err("timeout", status_code=408))                 # 408 is retryable capacity-wise


def test_a_head_timeout_does_not_hide_that_every_link_is_cooling(monkeypatch):
    """litellm re-raises the HEAD's own error at the end of a failed chain, so the class says nothing."""
    m = _lane_wait(monkeypatch)
    router = _router(m, {"d0": (T0, 10), "d1": (T0, 10), "d2": (T0, 10)})
    monkeypatch.setattr(m, "STAGGER", 0.0)
    _decide(m, router, Err("Request timed out", status_code=408))
    assert m._clock["slept"][0] == pytest.approx(10.0)


def test_waiters_are_released_one_per_stagger_tick(monkeypatch):
    """Real time on purpose (about half a second): the claim is about concurrent sleepers waking together."""
    import time
    m = _lane_wait(monkeypatch)
    monkeypatch.setattr(m, "_now", time.time)
    monkeypatch.setattr(m, "_sleep", asyncio.sleep)
    monkeypatch.setattr(m, "STAGGER", 0.1)

    class Live(dict):
        def __getitem__(self, key):
            return time.time()

    start = time.time()
    router = _router(m, {"d0": (start, 0.3), "d1": (start, 0.3), "d2": (start, 0.3)})
    router.clock = Live()
    woke = []

    async def waiter(n):
        await m._walk_again(router, "lane", RateLimitError(status_code=429), _state(240, start), 1)
        woke.append(time.time())

    async def run():
        await asyncio.gather(*[waiter(n) for n in range(5)])

    asyncio.run(run())
    woke.sort()
    gaps = [b - a for a, b in zip(woke, woke[1:])]
    assert len(woke) == 5 and min(gaps) >= 0.09, "one waiter per tick: %s" % [round(g, 3) for g in gaps]
    assert woke[0] - start >= 0.3, "none woke before the cooldown ended"


def test_a_long_queue_never_carries_a_waiter_past_its_bound(monkeypatch):
    """Review 2026-10-04 must-fix 2: with N waiters one per tick, the last would return N ticks after the cooldown ended."""
    import time
    m = _lane_wait(monkeypatch)
    monkeypatch.setattr(m, "_now", time.time)
    monkeypatch.setattr(m, "_sleep", asyncio.sleep)
    monkeypatch.setattr(m, "STAGGER", 0.1)

    class Live(dict):
        def __getitem__(self, key):
            return time.time()

    start = time.time()
    router = _router(m, {"d0": (start, 0.2), "d1": (start, 0.2), "d2": (start, 0.2)})
    router.clock = Live()
    state = _state(21.0, start)                                         # bound = start + 21 - 20 = start + 1
    bound = m.bound_of(state)
    assert abs(bound - (start + 1.0)) < 1e-6
    done, refused = [], []

    async def waiter(n):
        try:
            await m._walk_again(router, "lane", RateLimitError(status_code=429), state, 1)
            done.append(time.time())
        except RateLimitError as error:
            refused.append(error)

    async def run():
        await asyncio.gather(*[waiter(n) for n in range(30)])

    asyncio.run(run())
    assert len(done) + len(refused) == 30
    assert done and refused, "some were released inside the bound and the rest were told so: %d / %d" % (len(done), len(refused))
    assert max(done) <= bound + 0.05, "no waiter returned to walk past its bound (%.2f s over)" % (max(done) - bound)


def test_a_waiter_whose_link_was_cooled_again_goes_back_to_sleep_without_walking(monkeypatch):
    m = _lane_wait(monkeypatch)
    monkeypatch.setattr(m, "STAGGER", 0.0)
    router = _router(m, {"d0": (T0, 5), "d1": (T0, 5), "d2": (T0, 5)})
    first = {"done": False}
    real = m._sleep

    async def sleep(seconds, *args):
        await real(seconds)
        if not first["done"] and m._now() >= T0 + 5:
            first["done"] = True
            router.cooling.update({"d0": (m._now(), 20), "d1": (m._now(), 20), "d2": (m._now(), 20)})   # re-cooled

    monkeypatch.setattr(m, "_sleep", sleep)
    _decide(m, router, RateLimitError(status_code=429))
    assert m._now() >= T0 + 25, "it waited the second cooldown out before it walked: %s" % m._clock["slept"]


# --- the live timeout reader ------------------------------------------------------------------------------

def _live(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("t_live_timeout_%d" % next(conftest._counter),
                                                  os.path.join(GATEWAY, "live_timeout.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.CONFIG = str(tmp_path / "config.yaml")
    module.READ_EVERY = 0.0
    return module


def test_a_row_timeout_is_read_from_config_yaml_as_it_changes_and_fails_open(monkeypatch, tmp_path):
    module = _live(monkeypatch, tmp_path)
    config = tmp_path / "config.yaml"
    assert module.row_timeout("code-fb2", "nvidia_nim/z-ai/glm-5.3") is None, "no file: the row's own value stands"
    config.write_text("model_list:\n- model_name: code-fb2\n  litellm_params: {model: nvidia_nim/z-ai/glm-5.3, timeout: 150}\n"
                      "- model_name: code\n  litellm_params: {model: nvidia_nim/z-ai/glm-5.3, timeout: 120}\n"
                      "- model_name: x\n  litellm_params: {model: m}\n")
    assert module.row_timeout("code-fb2", "nvidia_nim/z-ai/glm-5.3") == 150.0
    assert module.row_timeout("code", "nvidia_nim/z-ai/glm-5.3") == 120.0, "per row: the group is part of the key"
    assert module.row_timeout("x", "m") is None and module.row_timeout("nope", "m") is None
    config.write_text("model_list:\n- model_name: code-fb2\n  litellm_params: {model: nvidia_nim/z-ai/glm-5.3, timeout: 200}\n")
    os.utime(str(config), (T0, T0 + 99))
    assert module.row_timeout("code-fb2", "nvidia_nim/z-ai/glm-5.3") == 200.0, "a new mtime is re-read"
    config.write_text("model_list: [this is not valid")
    os.utime(str(config), (T0, T0 + 199))
    assert module.row_timeout("code-fb2", "nvidia_nim/z-ai/glm-5.3") is None, "unreadable: the row's own value stands"
    assert module.index_of({"model_list": [{"model_name": "a", "litellm_params": {"model": "m", "timeout": 5}},
                                           {"model_name": "a", "litellm_params": {"model": "m", "timeout": 9}},
                                           {"model_name": "b", "litellm_params": {"model": "m", "timeout": True}}]}) \
        == {("a", "m"): 9.0}


# --- litellm-reload: a timeout-only write is not a change --------------------------------------------------

def _config(timeout, adapt=None, rpm=10, callbacks=("lane_wait.handler",)):
    row = {"model_name": "code-fb2", "litellm_params": {"model": "nvidia_nim/z-ai/glm-5.3", "timeout": timeout,
                                                        "rpm": rpm}}
    row["model_info"] = {"max_input_tokens": 1000}
    if adapt is not None:
        row["model_info"]["adapt"] = adapt
    return {"model_list": [row], "litellm_settings": {"callbacks": list(callbacks)}}


def test_a_timeout_or_adapt_change_moves_neither_digest_but_a_renamed_row_is_one_the_proxy_does_not_hold(tmp_path):
    import yaml
    reload_ = conftest.load_litellm_reload(tmp_path)
    (tmp_path / ".env").write_text("A=1\n")

    def digests(cfg):
        (tmp_path / "config.yaml").write_text(yaml.safe_dump(cfg))
        return reload_.digest()

    base = digests(_config(120))
    rows = reload_.config_rows(reload_.CONFIG)
    assert digests(_config(150, adapt={"base": 120, "at": 1, "slow": False})) == base, "timeout and adapt: no restart"
    assert reload_.config_rows(reload_.CONFIG) == rows
    hard, soft = digests(_config(120, rpm=20))
    assert hard == base[0] and soft != base[1], "an rpm change is still the soft one"
    other = _config(120)
    other["model_list"][0]["model_name"] = "code-fb3"                    # a renamed row is a new row: a restart
    digests(other)
    assert reload_.rows_not_held({"rows": sorted(rows)}), "the running proxy holds no row of that name"
    assert digests(_config(120, callbacks=("rpm_gate.handler",)))[0] != base[0], "a callback change restarts"


# --- quota-replan: the adapt tick ---------------------------------------------------------------------------

def _timer(tmp_path, monkeypatch):
    monkeypatch.setenv("QUOTA_GATE_DIR", str(tmp_path))
    module = conftest._load_module_from_path(
        os.path.join(GATEWAY, "quota-replan"), "quota_replan",
        {"QUOTA_REPLAN_DIR": str(tmp_path), "QUOTA_REPLAN_LOCK": str(tmp_path / "lock"), "QUOTA_GATE_DIR": str(tmp_path)})
    module.calls = {"plan": 0, "code": 0, "lanes": []}

    def plan(lanes=()):
        module.calls["plan"] += 1
        module.calls["lanes"].append(list(lanes))
        return module.calls["code"]

    module.run_plan = plan
    module.notify = lambda *args: None
    return module


def test_a_moved_slow_mark_runs_the_planner_once_and_a_quiet_tick_runs_nothing(tmp_path, monkeypatch):
    timer = _timer(tmp_path, monkeypatch)
    assert timer.tick(now=T0, adapt=lambda: False) == [] and timer.calls["plan"] == 0
    assert timer.tick(now=T0 + 300, adapt=lambda: True) == [] and timer.calls["plan"] == 1
    assert timer.tick(now=T0 + 600, adapt=lambda: False) == [] and timer.calls["plan"] == 1


def test_a_failed_planner_run_for_a_slow_mark_is_asked_again_after_fifteen_minutes(tmp_path, monkeypatch):
    timer = _timer(tmp_path, monkeypatch)
    timer.calls["code"] = 1
    timer.tick(now=T0, adapt=lambda: True)
    assert timer.calls["plan"] == 1
    timer.tick(now=T0 + 300, adapt=lambda: False)
    assert timer.calls["plan"] == 1, "not before 15 minutes"
    timer.calls["code"] = 0
    timer.tick(now=T0 + 15 * 60 + 1, adapt=lambda: False)
    assert timer.calls["plan"] == 2
    timer.tick(now=T0 + 20 * 60, adapt=lambda: False)
    assert timer.calls["plan"] == 2, "and then it is settled"


def test_a_moved_slow_mark_plans_only_the_lanes_holding_it_and_a_retry_keeps_them(tmp_path, monkeypatch):
    # Measured 2026-10-10 on 104: 7 whole-planner runs with live probes, one per slow mark, moved members of unrelated lanes.
    timer = _timer(tmp_path, monkeypatch)
    timer.calls["code"] = 1
    timer.tick(now=T0, adapt=lambda: ["code", "review"])
    assert timer.calls["lanes"] == [["code", "review"]]
    timer.calls["code"] = 0
    timer.tick(now=T0 + 300, adapt=lambda: ["fast"])                 # a new mark before the retry: one run for all three
    assert timer.calls["lanes"][-1] == ["code", "fast", "review"]
    timer.tick(now=T0 + 15 * 60 + 1, adapt=lambda: None)
    assert timer.calls["plan"] == 2, "settled: nothing is retried"


def test_a_dry_run_never_adapts(tmp_path, monkeypatch):
    timer = _timer(tmp_path, monkeypatch)
    called = []
    timer.tick(now=T0, dry=True, adapt=lambda: called.append(1) or True)
    assert called == [] and timer.calls["plan"] == 0


def test_run_adapt_calls_the_planner_in_its_adapt_mode_and_reads_the_exit_code(tmp_path, monkeypatch):
    timer = _timer(tmp_path, monkeypatch)
    fake = tmp_path / "model-plan"
    fake.write_text("x")
    timer.MODEL_PLAN = str(fake)
    seen = []

    class Done(object):
        def __init__(self, code):
            self.returncode, self.stdout = code, "   adapt: code-fb2 timeout 120 -> 150 s\n"

    monkeypatch.setattr(timer.subprocess, "run", lambda argv, **kw: seen.append(argv) or Done(10))
    assert timer.run_adapt() == [] and seen == [[str(fake), "--adapt"]], "moved, no lane named: every lane"
    named = Done(10)
    named.stdout += "adapt: re-plan lanes code,fast\n"
    monkeypatch.setattr(timer.subprocess, "run", lambda argv, **kw: named)
    assert timer.run_adapt() == ["code", "fast"]
    monkeypatch.setattr(timer.subprocess, "run", lambda argv, **kw: Done(0))
    assert timer.run_adapt() is None
    timer.MODEL_PLAN = str(tmp_path / "absent")
    assert timer.run_adapt() is None, "no planner installed: nothing moved"
