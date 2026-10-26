"""Tier 1b: the no-stall invariant against the REAL `litellm.Router` (rig-model-2026-10-04-gateway-p4, with the
review's changes: docs/research/2026-10-04-gateway-no-stall-design-review.md).

The invariant: with every link of a lane cooling or slow, a room request gets an answer inside its bound, or
one clear "out of quota until T" error - never the bare "No deployments available ... try again in 60 s".

Why the real Router and not a stand-in: both seam errors of the design (`async_function_with_fallbacks` is
re-entered on every fallback hop; `_get_fallback_model_group_from_fallbacks` is not on the normal path) are
invisible to a stand-in that does not reproduce litellm's recursion. The provider is a local HTTP stub that the
real `openai/` handler talks to, so the whole call path, cooldown cache, fallbacks and the OpenAI client patch
of chain_deadline.py are real.

Needs `litellm` (1.99.0, what runs on LXC 104): skipped where it is not installed. Run in a 109 slot:
`rig-test-env 1b --slot <name>` (rig/run-tests --tier 1b). Never on the operator's workstation.
"""
import asyncio
import importlib
import importlib.util
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

litellm = pytest.importorskip("litellm")
pytest.importorskip("litellm.router")          # the repo has a core/litellm directory: a namespace package that is not litellm

os.environ.setdefault("QUOTA_GATE_DIR", "/nonexistent-quota-gate")   # the hold tests must not read the host's state files
HERE = os.path.dirname(os.path.abspath(__file__))
GATEWAY = os.path.join(os.path.dirname(HERE), "core", "litellm")
sys.path.insert(0, GATEWAY)

chain_deadline = importlib.import_module("chain_deadline")
lane_wait = importlib.import_module("lane_wait")
caller_classes = importlib.import_module("caller_classes")
live_timeout = importlib.import_module("live_timeout")
from litellm import Router  # noqa: E402

ROOM = {"user_api_key_alias": "room-0123abcd-task"}


class Stub(object):
    """One HTTP server speaking /<link>/v1/chat/completions; each link answers per `mode`."""

    def __init__(self):
        self.mode = {}                  # link -> "ok" | "429" | float epoch (429 until then) | ("sleep", seconds)
        self.calls = {}                 # link -> [epoch, ...]
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                link = self.path.split("/")[1]
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                now = time.time()
                stub.calls.setdefault(link, []).append(now)
                mode = stub.mode.get(link, "ok")
                if isinstance(mode, tuple) and mode[0] == "sleep":
                    time.sleep(mode[1])
                    mode = "ok"
                retry_after, says = None, "rate limited"
                if isinstance(mode, tuple) and mode[0] == "retry-after":     # a 429 that says when it lifts
                    retry_after, mode = mode[1], "429"
                if isinstance(mode, tuple) and mode[0] == "says":            # a 429 whose message names its limit
                    says, mode = mode[1], "429"
                if mode == "429" or (isinstance(mode, float) and now < mode):
                    body = json.dumps({"error": {"message": says, "type": "rate_limit_error"}}).encode()
                    self.send_response(429)
                    if retry_after is not None:
                        self.send_header("Retry-After", str(retry_after))
                else:
                    body = json.dumps({"id": "x", "object": "chat.completion", "created": 1, "model": "stub",
                                       "choices": [{"index": 0, "finish_reason": "stop",
                                                    "message": {"role": "assistant", "content": "ok from " + link}}],
                                       "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
                                      ).encode()
                    self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stub():
    server = Stub()
    yield server
    server.close()


@pytest.fixture(autouse=True)
def fast_clock(monkeypatch):
    """Seconds, not minutes: the stagger and jitter are shrunk, the sleeps are recorded."""
    sleeps = []
    real = asyncio.sleep

    async def spy(seconds, *args, **kwargs):
        sleeps.append(seconds)
        return await real(seconds, *args, **kwargs)

    monkeypatch.setattr(lane_wait, "_sleep", spy)
    monkeypatch.setattr(lane_wait, "STAGGER", 0.05)
    monkeypatch.setattr(lane_wait, "JITTER", 0.0)
    monkeypatch.setattr(lane_wait, "BACKOFF", (0.3, 0.3, 0.3, 0.3, 0.3))
    lane_wait._LANES.clear()
    # live_timeout keeps module state (the parsed index): no test may inherit another's config.yaml
    monkeypatch.setattr(live_timeout, "CONFIG", "/nonexistent/config.yaml")
    monkeypatch.setattr(live_timeout, "_index", {})
    monkeypatch.setattr(live_timeout, "_stamp", None)
    monkeypatch.setattr(live_timeout, "_checked", 0.0)
    return sleeps


def router_for(stub, lane="lane", links=2, cooldown=2, timeout=20, **options):
    names = [lane] + ["%s-fb%d" % (lane, n) for n in range(1, links + 1)]
    rows = [{"model_name": name, "litellm_params": {
        "model": "openai/stub-%s" % name, "api_base": "http://127.0.0.1:%d/%s/v1" % (stub.port, name),
        "api_key": "x", "timeout": timeout}} for name in names]
    settings = dict(model_list=rows, fallbacks=[{lane: names[1:]}], cooldown_time=cooldown, num_retries=0,
                    allowed_fails_policy={"RateLimitErrorAllowedFails": 0, "TimeoutErrorAllowedFails": 0},
                    routing_strategy="simple-shuffle")
    settings.update(options)
    return Router(**settings), names


def ask(router, lane="lane", alias="room-0123abcd-task", **kwargs):
    metadata = {"user_api_key_alias": alias} if alias else {}
    return router.acompletion(model=lane, messages=[{"role": "user", "content": "hi"}], metadata=metadata,
                              **kwargs)


def long_sleeps(sleeps):
    return [s for s in sleeps if s > 0.5]


def test_the_wrap_is_on_acompletion_alone_and_installed_once():
    assert getattr(Router.acompletion, "_rig_lane_wait", False) is True
    importlib.reload(lane_wait)
    assert Router.acompletion._rig_lane_wait is True
    assert lane_wait.Router.acompletion is Router.acompletion
    assert not getattr(Router.async_function_with_fallbacks, "_rig_lane_wait", False)


def test_every_link_cooling_one_wait_then_the_room_is_answered(stub, fast_clock):
    """P2 acceptance 1: three-link lane, every link cooled, the earliest return seconds away: exactly one wait
    (counted), inner levels do not sleep, the request is answered."""
    router, names = router_for(stub, links=2, cooldown=2)
    for name in names:
        stub.mode[name] = time.time() + 1.0          # 429 for one second, then healthy
    started = time.time()
    answer = asyncio.run(ask(router))
    elapsed = time.time() - started
    assert answer.choices[0].message.content.startswith("ok from")
    assert 1.5 < elapsed < 6, elapsed
    assert len(long_sleeps(fast_clock)) == 1, "exactly one wait, not one per fallback level: %s" % fast_clock
    first_walk = sum(len([t for t in stub.calls.get(n, []) if t < started + 1.0]) for n in names)
    assert first_walk == 3, "the first walk tried each of the three links once"


def test_a_walk_that_waited_leaves_no_extra_failure_counts(stub):
    """P2 risk 1: re-entering the walk re-runs router bookkeeping. One failed attempt per link was counted once."""
    router, names = router_for(stub, links=2, cooldown=2)
    for name in names:
        stub.mode[name] = time.time() + 0.5
    asyncio.run(ask(router))
    ids = [d["model_info"]["id"] for name in names for d in router.get_model_list(model_name=name)]
    counts = [router.failed_calls.get_cache(key=i) or 0 for i in ids]
    assert max(counts) <= 1, counts
    time.sleep(2.2)
    assert not router.cooldown_cache.get_active_cooldowns(ids, None)


def test_earliest_return_past_the_bound_is_one_clear_429_with_the_time(stub, fast_clock, monkeypatch):
    """P2 acceptance 2: out of quota until T, at once, without sleeping."""
    monkeypatch.setattr(chain_deadline, "CHAIN_SECONDS", 20.0)
    monkeypatch.setattr(lane_wait, "CHAIN_SECONDS", 20.0)
    monkeypatch.setattr(chain_deadline, "MIN_LINK_SECONDS", 5.0)
    monkeypatch.setattr(lane_wait, "MIN_LINK_SECONDS", 5.0)
    router, names = router_for(stub, links=2, cooldown=60)
    for name in names:
        stub.mode[name] = "429"
    started = time.time()
    with pytest.raises(lane_wait.LaneOutOfQuota) as gone:
        asyncio.run(ask(router))
    assert time.time() - started < 5
    assert "out of quota until 20" in str(gone.value) and "lane lane" in str(gone.value)
    assert getattr(gone.value, "status_code", None) == 429
    assert abs(gone.value.until - (started + 60)) < 3
    assert not long_sleeps(fast_clock)


def test_the_bound_never_follows_the_lead_budget(stub):
    """P2 acceptance 3: an `oh-telegram-*` request to `lead` has a 900 s deadline but never waits past 220 s."""
    kwargs = {"metadata": {}, "model": "lead"}
    state = chain_deadline.chain_clock(kwargs, create=True)
    assert state["deadline"] - state["start"] == chain_deadline.LEAD_SECONDS
    assert lane_wait.bound_of(state) - state["start"] == chain_deadline.CHAIN_SECONDS - chain_deadline.MIN_LINK_SECONDS == 220
    router, names = router_for(stub, lane="lead", links=1, cooldown=300)
    for name in names:
        stub.mode[name] = "429"
    with pytest.raises(lane_wait.LaneOutOfQuota):                       # a 300 s return does not fit in 220 s
        asyncio.run(ask(router, lane="lead", alias="oh-telegram-1"))


def test_a_stream_a_non_room_caller_and_the_master_key_never_wait(stub, fast_clock, monkeypatch):
    """P2 acceptance 4: they get the instant answer they got before - on a host whose policy says `callers: {other: {wait: 0}}` (this rig; the shipped
    table lets `other` wait the chain): room keys are agents and the bridge key a service, both wait; every other key and the master key do not."""
    monkeypatch.setenv("AGENT_CALLERS", "room-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-*")
    monkeypatch.setenv("SERVICE_CALLERS", "oh-telegram-*")
    monkeypatch.setitem(caller_classes.TABLE["other"], "wait", 0)       # what the policy block `callers: {other: {wait: 0}}` lays over the table
    router, names = router_for(stub, links=1, cooldown=30)
    for name in names:
        stub.mode[name] = "429"
    with pytest.raises(Exception):                                      # cools both links
        asyncio.run(ask(router, alias="room-0123abcd-task", stream=True))
    for alias in ("open-webui-chat", None, "rig-lead"):
        started = time.time()
        with pytest.raises(Exception) as error:
            asyncio.run(ask(router, alias=alias))
        assert time.time() - started < 2
        assert not isinstance(error.value, lane_wait.LaneOutOfQuota)
    assert not long_sleeps(fast_clock)


def test_a_client_hang_up_cancels_the_wait_and_frees_the_lane(stub, fast_clock):
    """P2 acceptance 4: CancelledError propagates; the lane's queue is not left held."""
    router, names = router_for(stub, links=1, cooldown=20)
    for name in names:
        stub.mode[name] = time.time() + 3

    async def scenario():
        task = asyncio.ensure_future(ask(router))
        await asyncio.sleep(1.0)                                        # first walk done, now sleeping
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        lock = lane_wait._LANES.get("lane")
        assert lock is None or not lock.locked()
        return True

    assert asyncio.run(scenario())


def test_twenty_waiters_on_one_lane_are_released_one_per_stagger_tick(stub, monkeypatch):
    """P2 acceptance 4b: after one cooldown end, at most one waiter re-walks per wake-up."""
    monkeypatch.setattr(lane_wait, "STAGGER", 0.25)
    router, names = router_for(stub, links=1, cooldown=4)
    for name in names:
        stub.mode[name] = "429"
    flipped = {}

    async def heal():
        await asyncio.sleep(2.5)                     # every first walk is done and cooling; the cooldown ends at ~4 s
        for name in names:
            stub.mode[name] = "ok"
        flipped["at"] = time.time()

    async def scenario():
        healer = asyncio.ensure_future(heal())
        found = await asyncio.gather(*[ask(router, alias="room-0123abcd-w%02d" % n) for n in range(20)],
                                     return_exceptions=True)
        await healer
        return found

    results = asyncio.run(scenario())
    ready_at = flipped["at"]
    answered = [r for r in results if not isinstance(r, Exception)]
    assert len(answered) >= 18, [r for r in results if isinstance(r, Exception)][:2]
    rewalks = sorted(t for n in names for t in stub.calls.get(n, []) if t >= ready_at)
    assert len(rewalks) >= 18
    gaps = [b - a for a, b in zip(rewalks, rewalks[1:])]
    assert sum(1 for g in gaps if g >= 0.2) >= len(gaps) - 2, "released one per tick: %s" % [round(g, 2) for g in gaps]


def test_a_link_at_its_rpm_is_not_offered_and_when_every_link_is_the_lane_waits_for_the_window(stub, fast_clock):
    """Owner decision C: a model at its limit is not offered by the router, and lane_wait does the waiting."""
    rows = []
    for name in ("lane", "lane-fb1"):
        rows.append({"model_name": name, "litellm_params": {
            "model": "openai/stub-%s" % name, "api_base": "http://127.0.0.1:%d/%s/v1" % (stub.port, name),
            "api_key": "x", "timeout": 20, "rpm": 1}})
    router = Router(model_list=rows, fallbacks=[{"lane": ["lane-fb1"]}], cooldown_time=30, num_retries=0,
                    enable_pre_call_checks=True, routing_strategy="simple-shuffle")
    first = asyncio.run(ask(router))
    second = asyncio.run(ask(router))
    assert {first.choices[0].message.content, second.choices[0].message.content} == {"ok from lane", "ok from lane-fb1"}

    async def window_frees():
        await asyncio.sleep(1.0)
        for name in ("lane", "lane-fb1"):
            for d in router.get_model_list(model_name=name):
                router.cache.delete_cache(d["model_info"]["id"])

    async def scenario():
        free = asyncio.ensure_future(window_frees())
        answer = await ask(router)
        await free
        return answer

    started = time.time()
    third = asyncio.run(scenario())
    assert third.choices[0].message.content.startswith("ok from")
    assert 0.8 < time.time() - started < 6
    assert fast_clock, "the all-at-limit request waited (backoff) instead of failing"


def test_the_rows_timeout_is_read_from_config_yaml_and_still_capped_by_the_chain_budget(tmp_path, monkeypatch):
    """Part D, the in-place path: a timeout changed in config.yaml applies to the next attempt with no restart,
    and the chain budget is the last cap."""
    config = tmp_path / "config.yaml"
    config.write_text("model_list:\n- model_name: lane\n  litellm_params: {model: openai/stub-lane, timeout: 7}\n")
    monkeypatch.setattr(live_timeout, "CONFIG", str(config))
    monkeypatch.setattr(live_timeout, "READ_EVERY", 0.0)
    monkeypatch.setattr(live_timeout, "_stamp", None)
    router = Router(model_list=[{"model_name": "lane", "litellm_params": {
        "model": "openai/stub-lane", "api_base": "http://127.0.0.1:9/v1", "api_key": "x", "timeout": 20}}])
    now = time.time()
    meta = {"deployment_model_name": "lane", "deployment": "openai/stub-lane",
            "rig_chain": {"id": "t", "start": now, "deadline": now + 240.0, "attempts": 0}}
    assert router._get_timeout({"metadata": meta}, {"timeout": 20}) == 7, "config.yaml has the row at 7 s"
    config.write_text("model_list:\n- model_name: lane\n  litellm_params: {model: openai/stub-lane, timeout: 500}\n")
    os.utime(str(config), (now + 5, now + 5))
    assert router._get_timeout({"metadata": meta}, {"timeout": 20}) <= 240.0, "capped at what the chain has left"
    meta["rig_chain"]["deadline"] = now + 30.0
    assert router._get_timeout({"metadata": meta}, {"timeout": 20}) <= 30.0
    assert router._get_timeout({"metadata": meta, "timeout": 3}, {"timeout": 20}) == 3, "a caller's own timeout wins"


def test_every_link_slow_ends_inside_the_chain_budget_with_a_clear_error_not_after_it(stub, monkeypatch):
    """P4 invariant, the slow half: three links that all answer after their timeout. The request is over inside
    the chain budget (plus one attempt), with an error that says when - never a hang, never the bare 60 s text."""
    for module in (chain_deadline, lane_wait):
        monkeypatch.setattr(module, "CHAIN_SECONDS", 4.0)
        monkeypatch.setattr(module, "MIN_LINK_SECONDS", 1.0)
    router, names = router_for(stub, links=2, cooldown=2, timeout=1)
    for name in names:
        stub.mode[name] = ("sleep", 3)
    started = time.time()
    with pytest.raises(Exception) as error:
        asyncio.run(ask(router))
    elapsed = time.time() - started
    assert elapsed < 4.0 + 1.5, "budget 4 s plus one attempt, got %.1f s" % elapsed
    text = str(error.value)
    assert "Try again in 60 seconds" not in text
    assert isinstance(error.value, lane_wait.LaneOutOfQuota) or "timed out" in text.lower() or "chain_deadline" in text, text


def test_a_slow_head_and_a_fast_later_link_is_answered_inside_the_budget(stub, monkeypatch):
    """P4 scenario (c): the slow head costs its timeout, the next link answers."""
    for module in (chain_deadline, lane_wait):
        monkeypatch.setattr(module, "CHAIN_SECONDS", 8.0)
        monkeypatch.setattr(module, "MIN_LINK_SECONDS", 1.0)
    router, names = router_for(stub, links=2, cooldown=2, timeout=1)
    stub.mode["lane"] = ("sleep", 3)
    started = time.time()
    answer = asyncio.run(ask(router))
    assert answer.choices[0].message.content == "ok from lane-fb1"
    assert time.time() - started < 4.0


def test_the_lanes_the_bridge_calls_directly_with_a_short_client_timeout_never_wait(stub, fast_clock):
    """Review 2026-10-04 should-fix 3: review-static and arbiter are called on the shared studio-bridge key with a 150 s
    client; they keep the instant answer they got before."""
    for lane in ("review-static", "arbiter"):
        router, names = router_for(stub, lane=lane, links=1, cooldown=30)
        for name in names:
            stub.mode[name] = "429"
        with pytest.raises(Exception):                                  # cools both links
            asyncio.run(ask(router, lane=lane, alias="oh-telegram-1"))
        started = time.time()
        with pytest.raises(Exception) as error:
            asyncio.run(ask(router, lane=lane, alias="oh-telegram-1"))
        assert time.time() - started < 2 and not isinstance(error.value, lane_wait.LaneOutOfQuota)
    assert not long_sleeps(fast_clock)


# ---- quota_gate's hold of a model that answered 429, against the real Router and the real lane_wait ----

def _gate_as_litellm_loads_it():
    """The callback's own copy of quota_gate.py, loaded by file path as litellm does (it is NOT the module `lane_wait`
    imports); the holds are shared through sys.modules, which is what this proves."""
    spec = importlib.util.spec_from_file_location("quota_gate", os.path.join(GATEWAY, "quota_gate.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def held(monkeypatch):
    monkeypatch.setenv("GATE_TEST_KEY", "k-1b-test")
    gate = _gate_as_litellm_loads_it()
    gate.HOLDS.clear()
    monkeypatch.setattr(litellm, "callbacks", [gate.handler])
    yield gate
    gate.HOLDS.clear()


def nim_router(stub, lane="lane", links=2):
    names = [lane] + ["%s-fb%d" % (lane, n) for n in range(1, links + 1)]
    rows = [{"model_name": name, "litellm_params": {
        "model": "nvidia_nim/stub-%s" % name, "api_base": "http://127.0.0.1:%d/%s/v1" % (stub.port, name),
        "api_key": "os.environ/GATE_TEST_KEY", "timeout": 20}} for name in names]
    router = Router(model_list=rows, fallbacks=[{lane: names[1:]}], cooldown_time=30, num_retries=0,
                    allowed_fails_policy={"RateLimitErrorAllowedFails": 100}, routing_strategy="simple-shuffle")
    return router, names


def test_a_429_from_one_model_holds_it_and_the_next_request_starts_at_the_next_link(stub, held):
    """Real 429 -> the failure event names (key env var, model) -> the filter skips that model's deployments."""
    router, names = nim_router(stub, links=2)
    stub.mode["lane"] = "429"
    async def scenario():
        first = await ask(router)
        await asyncio.sleep(0.5)                       # the failure event is logged in the background
        await ask(router)
        await ask(router)
        return first

    answer = asyncio.run(scenario())
    assert answer.choices[0].message.content == "ok from lane-fb1"
    assert list(held.HOLDS) == [("GATE_TEST_KEY", "stub-lane")], "the key's name and the upstream model, not the provider"
    assert len(stub.calls["lane"]) == 1, "at most one wasted 429 per hold: the head was not asked again"
    assert len(stub.calls["lane-fb1"]) == 3, "the chain started at the next link"


def test_a_429_that_says_when_it_lifts_holds_for_that_long_through_the_real_router(stub, held):
    """The real failure event carries the real response headers: `Retry-After: 300` is a 300 s hold, not 60 s."""
    router, names = nim_router(stub, links=1)
    stub.mode["lane"] = ("retry-after", 300)
    async def scenario():
        await ask(router)
        await asyncio.sleep(0.5)

    asyncio.run(scenario())
    until = held.HOLDS[("GATE_TEST_KEY", "stub-lane")][0]
    assert 295 < until - time.time() < 301, "the hold is the header's 300 s, got %.0f" % (until - time.time())


def test_one_link_held_the_chain_starts_at_the_next_and_nobody_waits(stub, held, fast_clock):
    router, names = nim_router(stub, links=2)
    held.HOLDS[("GATE_TEST_KEY", "stub-lane")] = (time.time() + 60, 60.0)
    answer = asyncio.run(ask(router))
    assert answer.choices[0].message.content.startswith("ok from lane-fb")
    assert not stub.calls.get("lane"), "the held head was never asked"
    assert not long_sleeps(fast_clock)


def test_every_link_held_lane_wait_waits_for_the_earliest_hold_end(stub, held, fast_clock):
    router, names = nim_router(stub, links=2)
    now = time.time()
    held.HOLDS[("GATE_TEST_KEY", "stub-lane")] = (now + 1.5, 60.0)               # the earliest
    held.HOLDS[("GATE_TEST_KEY", "stub-lane-fb1")] = (now + 3.5, 60.0)
    held.HOLDS[("GATE_TEST_KEY", "stub-lane-fb2")] = (now + 30.0, 60.0)
    answer = asyncio.run(ask(router))
    elapsed = time.time() - now
    assert answer.choices[0].message.content == "ok from lane", "the earliest hold's link answered"
    assert 1.2 < elapsed < 3.0, "waited for the earliest end (1.5 s), not the latest: %.2f s" % elapsed
    assert len(long_sleeps(fast_clock)) == 1, "exactly one wait: %s" % fast_clock
    assert not stub.calls.get("lane-fb1") and not stub.calls.get("lane-fb2")


def test_a_real_429_that_names_its_limit_is_learned_per_key_and_model(stub, held, tmp_path, monkeypatch):
    """The real failure event carries the real body: a limit named in the message is written to the one limits file, under the key
    variable's NAME and the upstream model, and no key value reaches it (rig-model-2026-10-04-learn-each-models-real-limit)."""
    monkeypatch.setattr(held.plan_limits, "FILE", str(tmp_path / "model-limits.json"))
    router, names = nim_router(stub, links=1)
    stub.mode["lane"] = ("says", "Rate limit reached for model `x` on requests per day (RPD): Limit 1000, Used 1000, Requested 1.")

    async def scenario():
        await ask(router)
        await asyncio.sleep(0.5)

    asyncio.run(scenario())
    store = held.plan_limits.load()
    assert store["models"]["GATE_TEST_KEY|stub-lane"]["limits"] == {"requests": {"day": 1000}}, store
    assert "k-1b-test" not in json.dumps(store), "the key's value is never written"
