"""Tier 1b: a room stays on the link of its lane that holds its prompt cache, against the REAL `litellm.Router`
(rig-model-2026-10-03-a-room-talks-to-three-models).

Needs `litellm` 1.99.0 (what runs on LXC 104): skipped where it is not installed. Run in a 109 slot with
`uv run --no-project --with pytest --with pyyaml --with requests --with litellm==1.99.0 -- python -m pytest <this file>`
(rig/run-tests --tier 1b). Never on the operator's workstation.

The provider is a local HTTP stub, so the whole call path is real: the router's cooldowns, the per-request fallbacks, the deployment id
in the answer's hidden params, `lane_wait`'s own wrap outside the sticky one, `chain_deadline`'s clock. The lane has the nested suffix
fallbacks the planner writes (`lane: [fb1, fb2, fb3]`, `lane-fb1: [fb2, fb3]`, ...). Only the clock of the pins is faked, so the idle and
return rules need no sleeping; a router cooldown of one second is slept out where a test needs the head eligible again.
"""
import asyncio
import importlib
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

litellm = pytest.importorskip("litellm")
pytest.importorskip("litellm.router")

import conftest                                                       # noqa: E402,F401  (puts core/litellm on sys.path)

lane_wait = importlib.import_module("lane_wait")
room_sticky = importlib.import_module("room_sticky")
caller_classes = importlib.import_module("caller_classes")
from litellm import Router                                            # noqa: E402

ROOM = "room-0123abcd-task"
COOLDOWN = 1                                                          # seconds a failed link is out of the router's candidate list


class Stub(object):
    """One HTTP server speaking /<link>/v1/chat/completions; each link answers per its mode: ok, 429, ctx (a context-window refusal) or
    a float epoch (429 until then)."""

    def __init__(self):
        self.mode, self.calls = {}, {}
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
                if mode == "ctx":
                    code, body = 400, {"error": {"message": "This model's maximum context length is 8192 tokens. However, your messages "
                                                 "resulted in 9000 tokens.", "type": "invalid_request_error", "code": "context_length_exceeded"}}
                elif mode == "429" or (isinstance(mode, float) and now < mode):
                    code, body = 429, {"error": {"message": "rate limited", "type": "rate_limit_error"}}
                else:
                    code, body = 200, {"id": "x", "object": "chat.completion", "created": 1, "model": "stub",
                                       "choices": [{"index": 0, "finish_reason": "stop",
                                                    "message": {"role": "assistant", "content": "ok from " + link}}],
                                       "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
                raw = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def router_for(stub, lane="lane", links=3, cooldown=COOLDOWN, extra=(), fallbacks=None):
    names = [lane] + ["%s-fb%d" % (lane, n) for n in range(1, links + 1)] + list(extra)
    rows = [{"model_name": name, "litellm_params": {
        "model": "openai/stub-%s" % name, "api_base": "http://127.0.0.1:%d/%s/v1" % (stub.port, name), "api_key": "x", "timeout": 20}}
        for name in names]
    chain = names[1:1 + links]
    fallbacks = fallbacks or [{lane: chain}] + [{chain[i]: chain[i + 1:]} for i in range(len(chain) - 1)]
    # the live router has context-window and content-policy lists for other groups, so the lane's own links have no entry of their own
    return Router(model_list=rows, fallbacks=fallbacks, context_window_fallbacks=[{"elsewhere": [lane]}], content_policy_fallbacks=[{"elsewhere": [lane]}],
                  cooldown_time=cooldown, num_retries=0, routing_strategy="simple-shuffle",
                  allowed_fails_policy={"RateLimitErrorAllowedFails": 0, "TimeoutErrorAllowedFails": 0}), names


@pytest.fixture
def stub():
    server = Stub()
    yield server
    server.close()


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Pins live on a clock the test moves. The default callers (room keys are the agent class), the default numbers; no walk waits unless a test says so."""
    monkeypatch.delenv("AGENT_CALLERS", raising=False)
    monkeypatch.setitem(caller_classes.TABLE["agent"], "wait", 0)               # the agent class never waits here (the shipped table says `chain`)
    state = {"t": 1_000_000.0}
    monkeypatch.setattr(room_sticky, "_now", lambda: state["t"])
    room_sticky._PINS.clear()
    yield state
    room_sticky._PINS.clear()


def ask(router, lane="lane", alias=ROOM, **kwargs):
    metadata = {"user_api_key_alias": alias} if alias else {}
    return router.acompletion(model=lane, messages=[{"role": "user", "content": "hi"}], metadata=metadata, **kwargs)


def run(router, lane="lane", alias=ROOM, **kwargs):
    return asyncio.run(ask(router, lane, alias, **kwargs)).choices[0].message.content.replace("ok from ", "")


def pin_of(alias=ROOM, lane="lane"):
    pin = room_sticky._PINS.get((alias, lane))
    return pin["group"] if pin else None


def heal(stub, *names):
    """The links answer again, and the router's cooldown on them is over."""
    for name in names:
        stub.mode[name] = "ok"
    time.sleep(COOLDOWN + 0.3)


def pin_on_the_first_link(stub, router):
    """The head 429s; three answers from the first link move the room's pin there. The head is left failing."""
    stub.mode["lane"] = "429"
    assert [run(router) for _ in range(3)] == ["lane-fb1"] * 3
    assert pin_of() == "lane-fb1"


def test_the_wrap_sits_inside_lane_waits_wrap_and_is_installed_once():
    assert getattr(Router.acompletion, "_rig_lane_wait", False) is True
    inner = Router.acompletion._rig_wraps
    assert getattr(inner, "_rig_room_sticky", False) is True, "lane_wait is the outer wrap: a failed walk is walked again over the whole lane"
    importlib.reload(room_sticky)
    assert Router.acompletion._rig_wraps is inner, "a second load wraps nothing again"


def test_a_room_whose_head_answers_is_pinned_to_it_and_nothing_else_changes(stub):
    router, _names = router_for(stub)
    assert [run(router) for _ in range(4)] == ["lane"] * 4
    assert pin_of() == "lane"


def test_a_pin_moves_to_the_link_after_three_falls_holds_after_the_head_is_back_and_returns_to_the_head_later(stub, clock):
    router, _names = router_for(stub)
    pin_on_the_first_link(stub, router)
    heal(stub, "lane")
    head_calls = len(stub.calls.get("lane", []))
    assert [run(router) for _ in range(5)] == ["lane-fb1"] * 5, "the room stays on the link that holds its prefix"
    assert len(stub.calls.get("lane", [])) == head_calls, "the head was not asked"
    for _ in range(8):                                                # a busy room: a call every 100 s, 800 s in all
        clock["t"] += 100
        assert run(router) == "lane-fb1"
    clock["t"] += 150
    assert run(router) == "lane" and pin_of() == "lane", "past the return interval the head is tried and, answering, pinned"
    assert [run(router) for _ in range(3)] == ["lane"] * 3


def test_the_head_failing_again_at_the_return_puts_the_room_straight_back_on_the_link(stub, clock):
    router, _names = router_for(stub)
    pin_on_the_first_link(stub, router)
    for _ in range(8):
        clock["t"] += 100
        assert run(router) == "lane-fb1"
    clock["t"] += 150
    assert run(router) == "lane-fb1" and pin_of() == "lane-fb1", "one failed attempt at the head, not one per request from now on"
    before = len(stub.calls.get("lane", []))
    assert [run(router) for _ in range(3)] == ["lane-fb1"] * 3
    assert len(stub.calls.get("lane", [])) == before


def test_one_fall_does_not_move_a_pin(stub):
    router, _names = router_for(stub)
    assert run(router) == "lane" and pin_of() == "lane"
    stub.mode["lane"] = "429"
    assert run(router) == "lane-fb1" and pin_of() == "lane", "one fall: the pin is where the cache is"
    heal(stub, "lane")
    before = len(stub.calls.get("lane", []))
    assert run(router) == "lane" and pin_of() == "lane", "the head is back and still the pinned link: the next request is its"
    assert len(stub.calls["lane"]) == before + 1


def test_a_pinned_link_that_fails_hands_the_request_to_the_head_before_the_later_links(stub):
    router, _names = router_for(stub)
    pin_on_the_first_link(stub, router)
    heal(stub, "lane")
    stub.mode["lane-fb1"] = "429"
    stub.calls.clear()
    assert run(router) == "lane", "fb1 is asked first; it fails; the lane's own order puts the head before fb2 and fb3"
    asked = sorted((t, link) for link, times in stub.calls.items() for t in times)
    assert [link for _t, link in asked] == ["lane-fb1", "lane"]


def test_a_request_that_started_at_the_pinned_link_and_failed_altogether_releases_the_pin(stub):
    router, _names = router_for(stub)
    pin_on_the_first_link(stub, router)
    for name in ("lane", "lane-fb1", "lane-fb2", "lane-fb3"):
        stub.mode[name] = "429"
    with pytest.raises(Exception):
        run(router)
    assert pin_of() is None, "the next request goes through the lane"
    heal(stub, "lane", "lane-fb1", "lane-fb2", "lane-fb3")
    assert run(router) == "lane" and pin_of() == "lane"


def test_a_context_window_refusal_by_the_pinned_link_goes_on_to_the_head(stub):
    """A pinned link may have a smaller window than the head: the room must not be told its context is too long."""
    router, _names = router_for(stub)
    pin_on_the_first_link(stub, router)
    heal(stub, "lane")
    stub.mode["lane-fb1"] = "ctx"
    assert run(router) == "lane"


def test_a_lane_whose_fallbacks_reach_another_lane_is_not_pinned(stub):
    router, _names = router_for(stub, lane="critic", links=0, extra=("fast",), fallbacks=[{"critic": ["fast"]}])
    stub.mode["critic"] = "429"
    assert [run(router, lane="critic") for _ in range(4)] == ["fast"] * 4
    assert room_sticky._PINS == {}


def test_each_key_has_its_own_pin(stub):
    router, _names = router_for(stub)
    stub.mode["lane"] = "429"
    assert [run(router, alias="room-aaaaaaaa-one") for _ in range(3)] == ["lane-fb1"] * 3
    heal(stub, "lane")
    assert run(router, alias="room-bbbbbbbb-two") == "lane"
    assert pin_of("room-aaaaaaaa-one") == "lane-fb1" and pin_of("room-bbbbbbbb-two") == "lane"
    assert run(router, alias="room-aaaaaaaa-one") == "lane-fb1"


def test_requests_of_one_key_in_flight_together_leave_one_consistent_pin(stub):
    router, _names = router_for(stub)
    stub.mode["lane"] = "429"

    async def burst():
        return await asyncio.gather(*[ask(router) for _ in range(6)])
    answers = [a.choices[0].message.content for a in asyncio.run(burst())]
    assert set(answers) == {"ok from lane-fb1"}
    assert pin_of() in ("lane", "lane-fb1")
    assert len(room_sticky._PINS) == 1


def test_an_unlisted_caller_the_master_key_and_a_request_with_its_own_fallbacks_are_not_pinned(stub, monkeypatch):
    router, _names = router_for(stub)
    stub.mode["lane"] = "429"
    assert [run(router, alias="open-webui-chat") for _ in range(3)] == ["lane-fb1"] * 3
    assert room_sticky._PINS == {}, "the default lists room keys only"
    monkeypatch.setenv("AGENT_CALLERS", "*")
    assert run(router, alias=None) == "lane-fb1"
    assert room_sticky._PINS == {}, "no alias, no pin"
    assert run(router, fallbacks=[{"lane": ["lane-fb2"]}]) == "lane-fb2"
    assert room_sticky._PINS == {}, "a request that names its own fallbacks is its caller's"
    monkeypatch.setenv("AGENT_CALLERS", "no-such-alias")                    # an empty value is an unset one (core rule 11, 2026-10-23): name a pattern no alias has
    assert run(router) == "lane-fb1"
    assert room_sticky._PINS == {}, "an agent class no alias fits switches it off"


def test_a_pin_idle_past_the_cache_life_is_dropped(stub, clock):
    router, _names = router_for(stub)
    pin_on_the_first_link(stub, router)
    heal(stub, "lane")
    clock["t"] += room_sticky.IDLE_SECONDS + 1
    assert run(router) == "lane", "nothing left to protect: the lane is walked as before"
    assert pin_of() == "lane"


def test_a_pin_on_a_deployment_the_planner_replaced_is_dropped(stub):
    router, _names = router_for(stub)
    pin_on_the_first_link(stub, router)
    heal(stub, "lane")
    room_sticky._PINS[(ROOM, "lane")]["id"] = "an-id-that-is-gone"
    assert run(router) == "lane" and pin_of() == "lane"


def test_with_lane_wait_active_a_lane_out_of_capacity_is_waited_for_and_the_failed_walk_released_the_pin(stub, monkeypatch):
    """lane_wait outside, the pin inside: every link refuses for a second, the request that started at the pinned link fails, its pin is released,
    lane_wait waits and walks again through the lane, and the room is answered."""
    monkeypatch.setitem(caller_classes.TABLE["agent"], "wait", "chain")
    monkeypatch.setattr(lane_wait, "STAGGER", 0.05)
    monkeypatch.setattr(lane_wait, "JITTER", 0.0)
    monkeypatch.setattr(lane_wait, "BACKOFF", (0.3, 0.3, 0.3, 0.3, 0.3))
    router, names = router_for(stub, cooldown=2)
    pin_on_the_first_link(stub, router)
    heal(stub, "lane")
    until = time.time() + 1.0
    for name in names:
        stub.mode[name] = until
    started = time.time()
    answer = run(router)
    assert time.time() - started > 0.8, "the request waited for the lane"
    assert answer in names
