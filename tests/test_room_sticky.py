"""Tier 1 for the room's pin (rig-model-2026-10-03-a-room-talks-to-three-models): `room_sticky.py`'s decisions with a fake router
and a fake answer, no litellm. The behaviour against the REAL `litellm.Router` is tier 1b (tests/test_room_sticky_router.py).

What is pinned down here: who is pinned, what moves a pin and what does not, when a pin is let go, and that the pin never names a
provider or a model - it is a group of the lane's chain and a deployment id.
"""
import importlib.util
import os
import sys

import pytest

import conftest

GATEWAY = conftest.GATEWAY_DIR
T0 = 1_000_000.0
ROOM = "room-0123abcd-task"


@pytest.fixture
def rs(monkeypatch):
    monkeypatch.setitem(sys.modules, "litellm", None)                  # `import litellm` fails: pure helpers only
    for name in ("AGENT_CALLERS", "SERVICE_CALLERS", "CLIENT_CALLERS", "ROOM_STICKY_IDLE_SECONDS", "ROOM_STICKY_RETURN_SECONDS", "ROOM_STICKY_FALLS"):
        monkeypatch.delenv(name, raising=False)
    spec = importlib.util.spec_from_file_location("t_room_sticky_%d" % next(conftest._counter), os.path.join(GATEWAY, "room_sticky.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Router(object):
    """A lane `lane` with three links, one deployment each: d0 (the head), d1, d2, d3, with the nested suffix lists the planner writes."""

    def __init__(self, groups=None):
        self.groups = groups or {"lane": ["d0"], "lane-fb1": ["d1"], "lane-fb2": ["d2"], "lane-fb3": ["d3"]}
        self.fallbacks = [{"lane": ["lane-fb1", "lane-fb2", "lane-fb3"]}, {"lane-fb1": ["lane-fb2", "lane-fb3"]}, {"lane-fb2": ["lane-fb3"]}]

    def get_model_list(self, model_name=None):
        return [{"model_name": model_name, "model_info": {"id": i}, "litellm_params": {"model": "prov/m-" + i}}
                for i in self.groups.get(model_name, [])]


class Answer(object):
    def __init__(self, model_id):
        self._hidden_params = {"model_id": model_id}


def ask(rs, router, now, alias=ROOM, model="lane", stream=False, **kwargs):
    return rs.decide(router, model, stream, dict(kwargs, metadata={"user_api_key_alias": alias} if alias else {}), now)


def answer(rs, router, act, model_id, now):
    key, lane, chain, _start = act
    rs.learn(router, lane, chain, key, Answer(model_id), now)


def pin(rs, alias=ROOM, lane="lane"):
    return rs._PINS[(alias, lane)]["group"]


def feed(rs, router, answers, start=T0, alias=ROOM, step=1):
    """The caller's calls in turn, each answered by the deployment named: the time of the last one."""
    now = start
    for n, model_id in enumerate(answers):
        now = start + n * step
        answer(rs, router, ask(rs, router, now, alias=alias), model_id, now)
    return now


def test_who_is_pinned_and_who_is_passed_through(rs, monkeypatch):
    router = Router()
    assert ask(rs, router, T0) is not None, "a room's key, a lane whose fallbacks are its own links"
    assert ask(rs, router, T0, alias=None) is None, "the master key has no alias"
    assert ask(rs, router, T0, alias="open-webui-chat") is None, "the default agent class is the room keys only"
    assert ask(rs, router, T0, stream=True) is None, "a stream is neither pinned nor read"
    assert ask(rs, router, T0, fallbacks=[{"lane": ["lane-fb2"]}]) is None, "a request naming its own fallbacks is its caller's"
    assert ask(rs, router, T0, specific_deployment=True) is None
    assert ask(rs, router, T0, model="lane-fb2") is None, "a link asked directly is not a lane"
    assert ask(rs, router, T0, model="alone") is None, "a group with no fallbacks has nothing to choose between"
    router.fallbacks = [{"lane": ["lane-fb1", "other-lane"]}]
    assert ask(rs, router, T0) is None, "a chain that reaches another lane is not this lane's own links"
    monkeypatch.setenv("AGENT_CALLERS", "*")
    assert ask(rs, Router(), T0, alias="open-webui-chat") is not None, "a host whose agent class is every key pins every key with an alias"
    monkeypatch.setenv("AGENT_CALLERS", "no-such-alias")                    # an empty value is an unset one (core rule 11, 2026-10-23): name a pattern no alias has
    assert ask(rs, Router(), T0) is None, "an agent class no alias fits pins nothing: no other class is sticky until a client key exists"


def test_the_head_answering_pins_the_head_and_the_lane_is_asked_as_before(rs, capsys):
    router = Router()
    feed(rs, router, ["d0", "d0", "d0"])
    assert pin(rs) == "lane" and ask(rs, router, T0 + 10)[3] is None
    assert capsys.readouterr().err == "", "a pin on the head is the lane as it always was: nothing to say"


def test_a_first_answer_from_a_link_leaves_the_head_pinned_with_one_fall(rs, capsys):
    router = Router()
    feed(rs, router, ["d1"])
    assert pin(rs) == "lane" and len(rs._PINS[(ROOM, "lane")]["answers"]) == 1, "one sample is not a reason to leave the head"
    assert ask(rs, router, T0 + 5)[3] is None
    feed(rs, router, ["d1"], start=T0 + 5)
    assert pin(rs) == "lane", "two falls"
    feed(rs, router, ["d1"], start=T0 + 6)
    assert pin(rs) == "lane-fb1" and ask(rs, router, T0 + 7)[3] == "lane-fb1", "the third moves the pin; the next request starts at the link"
    assert capsys.readouterr().err.strip() == "room_sticky: %s on lane moved from lane to lane-fb1 (prov/m-d1) after 3 falls in 3 answers" % ROOM


def test_the_pin_goes_to_the_fallen_answer_closest_to_the_head(rs):
    router = Router()
    feed(rs, router, ["d0", "d3", "d2", "d3"])
    assert pin(rs) == "lane-fb2", "fb2 is nearer the head than fb3, which answered last"


def test_every_other_answer_a_fall_is_as_good_as_three_in_a_row(rs):
    router = Router()
    feed(rs, router, ["d0", "d1", "d0", "d1", "d0", "d1"])
    assert pin(rs) == "lane-fb1", "a head that fails every other request does not keep the room"


def test_a_fall_that_went_back_is_forgotten_as_the_window_slides(rs):
    router = Router()
    feed(rs, router, ["d0", "d1", "d0", "d0", "d0", "d0", "d0", "d0", "d2"])
    assert pin(rs) == "lane"


def test_the_falls_needed_are_a_setting(rs, monkeypatch):
    router = Router()
    monkeypatch.setenv("ROOM_STICKY_FALLS", "2")
    feed(rs, router, ["d0", "d1"])
    assert pin(rs) == "lane"
    feed(rs, router, ["d1"], start=T0 + 5)
    assert pin(rs) == "lane-fb1", "a host that wants the pin to follow sooner says so"
    monkeypatch.setenv("ROOM_STICKY_FALLS", "nonsense")
    assert rs._number("ROOM_STICKY_FALLS", 3) == 3, "a value that is not a number is the default"
    monkeypatch.setenv("ROOM_STICKY_FALLS", "-2")
    assert rs._number("ROOM_STICKY_FALLS", 3) == 3, "and so is one that is not positive"


def test_a_pin_on_a_link_returns_to_the_head_after_the_interval_and_one_more_fall_sends_it_back(rs, capsys):
    router = Router()
    feed(rs, router, ["d1", "d1", "d1"])
    assert pin(rs) == "lane-fb1"
    capsys.readouterr()
    now = feed(rs, router, ["d1"] * 8, start=T0 + 100, step=100)             # a busy room: a request every 100 s
    assert ask(rs, router, now + 50)[3] == "lane-fb1"
    back = ask(rs, router, T0 + 2 + 900 + 1)
    assert back[3] is None and pin(rs) == "lane", "past the return interval the lane is walked as before"
    assert "released from lane-fb1 (back to the head after 901 s)" in capsys.readouterr().err
    answer(rs, router, back, "d1", T0 + 905)
    assert pin(rs) == "lane-fb1", "the head still failing: one fall puts the room back on the link that answers"

    rs._PINS.clear()
    feed(rs, router, ["d1", "d1", "d1"])
    feed(rs, router, ["d1"] * 8, start=T0 + 100, step=100)
    back = ask(rs, router, T0 + 2 + 901)
    answer(rs, router, back, "d0", T0 + 905)
    assert pin(rs) == "lane", "the head answered"
    answer(rs, router, ask(rs, router, T0 + 906), "d1", T0 + 906)
    assert pin(rs) == "lane", "the falls it inherited were not its own: one fall after a good answer is only a fall"


def test_an_idle_pin_is_let_go_because_the_cache_is_gone(rs):
    router = Router()
    feed(rs, router, ["d1", "d1", "d1"])
    assert ask(rs, router, T0 + 2 + 599)[3] == "lane-fb1"
    assert ask(rs, router, T0 + 2 + 601)[3] is None and (ROOM, "lane") not in rs._PINS


def test_a_pin_whose_deployment_or_group_is_gone_is_dropped(rs):
    router = Router()
    feed(rs, router, ["d1", "d1", "d1"])
    router.groups["lane-fb1"] = ["d9"]                                  # the planner wrote a new route into the same group name
    assert ask(rs, router, T0 + 5)[3] is None and (ROOM, "lane") not in rs._PINS
    feed(rs, router, ["d2", "d2", "d2"], start=T0 + 10)
    router.fallbacks = [{"lane": ["lane-fb1", "lane-fb3"]}]             # and a group that left the chain
    assert ask(rs, router, T0 + 20)[3] is None


def test_an_answer_that_cannot_be_placed_changes_nothing(rs):
    router = Router()
    act = ask(rs, router, T0)
    rs.learn(router, act[1], act[2], act[0], Answer("not-a-deployment-of-this-lane"), T0)
    rs.learn(router, act[1], act[2], act[0], object(), T0)
    rs.learn(router, act[1], act[2], act[0], Answer(None), T0)
    assert rs._PINS == {}, "an unknown answer pins nothing, and an existing pin is not moved by it"


def test_the_pins_are_bounded_and_the_oldest_is_forgotten(rs, monkeypatch):
    monkeypatch.setattr(rs, "MAX_PINS", 3)
    router = Router()
    for n in range(5):
        feed(rs, router, ["d0"], start=T0 + n, alias="room-%08x-t" % n)
    assert [key[0] for key in rs._PINS] == ["room-00000002-t", "room-00000003-t", "room-00000004-t"]


def test_one_pin_per_key_and_lane(rs):
    router = Router({"lane": ["d0"], "lane-fb1": ["d1"], "lane2": ["e0"], "lane2-fb1": ["e1"]})
    router.fallbacks = [{"lane": ["lane-fb1"]}, {"lane2": ["lane2-fb1"]}]
    answer(rs, router, ask(rs, router, T0), "d1", T0)
    answer(rs, router, ask(rs, router, T0, model="lane2"), "e0", T0)
    assert pin(rs) == "lane" and pin(rs, lane="lane2") == "lane2"


def test_group_of_finds_the_group_holding_a_deployment(rs):
    router = Router()
    chain = ["lane", "lane-fb1", "lane-fb2"]
    assert rs.group_of(router, chain, "d2") == "lane-fb2" and rs.group_of(router, chain, "d3") is None
    assert rs.group_of(router, chain, None) is None and rs.group_of(router, chain, "") is None


def test_lane_wait_loads_the_pin_first_so_its_own_wrap_is_the_outer(monkeypatch):
    """lane_wait walks again over the whole lane when a walk fails; each walk must pass through the pin, so the pin's wrap is the inner."""
    text = open(os.path.join(GATEWAY, "lane_wait.py"), encoding="utf-8").read()
    install = text[text.index("def _install():"):]
    assert install.index("import room_sticky") < install.index("original = Router.acompletion"), "sticky wraps first, lane_wait on top"
    assert "acompletion._rig_wraps = original" in install


def test_the_chain_reading_is_shared_and_lane_wait_keeps_its_name_for_it(monkeypatch):
    monkeypatch.setitem(sys.modules, "litellm", None)
    spec = importlib.util.spec_from_file_location("t_lane_wait_chain_%d" % next(conftest._counter), os.path.join(GATEWAY, "lane_wait.py"))
    lane_wait = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lane_wait)
    lane_chain = sys.modules["lane_chain"]
    assert lane_wait.chain_of is lane_chain.chain_of
    assert lane_chain.lane_of("code-fb3") == "code" and lane_chain.lane_of("code") == "code" and lane_chain.lane_of(None) == ""
