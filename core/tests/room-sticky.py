# -*- coding: utf-8 -*-
"""`litellm/room_sticky.py`: a caller stays on the link of its lane that answered last, until that link fails.

Plain assertions, no pytest, no litellm: `python3 tests/room-sticky.py` runs it directly, with a fake router and a fake answer. What it
cannot show - that the pin survives the real router's cooldowns and per-request fallbacks - is shown on a gateway host by sending a
caller's requests while the head of a lane answers 429 and reading which model answered (`room_switches.py` is the query).
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LITELLM = os.path.join(HERE, "..", "litellm")
sys.modules["litellm"] = None                                # `import litellm` fails: the pure parts only, whatever the host has
sys.path.insert(0, LITELLM)
for name in ("ROOM_STICKY_CALLERS", "ROOM_STICKY_IDLE_SECONDS", "ROOM_STICKY_RETURN_SECONDS", "ROOM_STICKY_FALLS"):
    os.environ.pop(name, None)
spec = importlib.util.spec_from_file_location("room_sticky_under_test", os.path.join(LITELLM, "room_sticky.py"))
rs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rs)

T0 = 1_000_000.0


class Router(object):
    groups = {"lane": ["d0"], "lane-fb1": ["d1"], "lane-fb2": ["d2"]}
    fallbacks = [{"lane": ["lane-fb1", "lane-fb2"]}]

    def get_model_list(self, model_name=None):
        return [{"model_info": {"id": i}} for i in self.groups.get(model_name, [])]


class Answer(object):
    def __init__(self, model_id):
        self._hidden_params = {"model_id": model_id}


def ask(now, alias="room-a", model="lane", **kwargs):
    return rs.decide(Router(), model, False, dict(kwargs, metadata={"user_api_key_alias": alias}), now)


def served(act, model_id, now):
    rs.learn(Router(), act[1], act[2], act[0], Answer(model_id), now)


def pinned(alias="room-a"):
    return rs._PINS[(alias, "lane")]["group"]


# the head answering pins the head; a request with a head pin goes through the lane as it always did
first = ask(T0)
assert first is not None and first[3] is None
served(first, "d0", T0)
assert pinned() == "lane" and ask(T0 + 5)[3] is None

# who is not pinned: no alias, a key the host did not list, a stream, a caller's own fallbacks, a link asked directly, a lane that reaches another
assert rs.decide(Router(), "lane", False, {"metadata": {}}, T0) is None
assert ask(T0, alias="open-webui-chat") is None, "the default lists room keys only"
assert rs.decide(Router(), "lane", True, {"metadata": {"user_api_key_alias": "room-a"}}, T0) is None
assert ask(T0, fallbacks=[{"lane": ["lane-fb2"]}]) is None
assert ask(T0, model="lane-fb1") is None
Router.fallbacks = [{"lane": ["lane-fb1", "other"]}]
assert ask(T0) is None, "a chain that reaches another lane is not a lane's own links"
Router.fallbacks = [{"lane": ["lane-fb1", "lane-fb2"]}]

# a first answer from a link leaves the head pinned with that one fall counted; two more falls move the pin to the link
rs._PINS.clear()
served(ask(T0), "d1", T0)
assert pinned() == "lane" and len(rs._PINS[("room-a", "lane")]["answers"]) == 1
served(ask(T0 + 1), "d1", T0 + 1)
assert pinned() == "lane"
served(ask(T0 + 2), "d1", T0 + 2)
assert pinned() == "lane-fb1" and ask(T0 + 3)[3] == "lane-fb1", "the next request starts at the link that answers"

# the pin goes to the fallen answer closest to the head, not the last one
rs._PINS.clear()
served(ask(T0, alias="room-b"), "d0", T0)
for n, model_id in enumerate(["d2", "d1", "d2"], start=1):
    served(ask(T0 + n, alias="room-b"), model_id, T0 + n)
assert pinned("room-b") == "lane-fb1"

# every other answer a fall is as good as three in a row
rs._PINS.clear()
served(ask(T0, alias="room-c"), "d0", T0)
for n, model_id in enumerate(["d1", "d0", "d1", "d0", "d1"], start=1):
    served(ask(T0 + n, alias="room-c"), model_id, T0 + n)
assert pinned("room-c") == "lane-fb1"

# a pin on a link is released after the return interval into a head pin that needs one more fall to go back; an idle pin is let go
rs._PINS.clear()
served(ask(T0, alias="room-d"), "d1", T0)
for n in range(1, 4):
    served(ask(T0 + n, alias="room-d"), "d1", T0 + n)
assert pinned("room-d") == "lane-fb1"
for n in range(1, 10):
    served(ask(T0 + 100 * n, alias="room-d"), "d1", T0 + 100 * n)
back = ask(T0 + 1000, alias="room-d")
assert back[3] is None and pinned("room-d") == "lane", "past 900 s on a link the lane is asked as before"
served(back, "d0", T0 + 1000)
assert pinned("room-d") == "lane", "the head answered: it stays the pin"
served(ask(T0 + 1001, alias="room-d"), "d1", T0 + 1001)
assert pinned("room-d") == "lane", "one fall after a good answer is only a fall"
rs._PINS.clear()
for n in range(3):
    served(ask(T0 + n, alias="room-e"), "d1", T0 + n)
for n in range(10):
    served(ask(T0 + 100 + 100 * n, alias="room-e"), "d1", T0 + 100 + 100 * n)
back = ask(T0 + 1100, alias="room-e")
served(back, "d1", T0 + 1100)
assert pinned("room-e") == "lane-fb1", "the head still failing: one fall puts the room back on the link that answers"
assert ask(T0 + 1100 + 601, alias="room-e")[3] is None and ("room-e", "lane") not in rs._PINS, "idle for more than ten minutes: nothing to protect"

# a head cut at its time-box (`latency_plan` box, `chain_deadline` `box-cut:`) hands the request to the link behind it, and the answer comes from that link: that is
# a fall like any other. The router raises nothing the pin could read - the cut is the head's own timeout - so the answer's deployment is all there is.
# A room whose steps are cut now and then stays on the head (one in six is only a fall: the cache of the head is still warm); one whose steps are cut
# three times in six goes to the link that answers, and the head is tried again after the return interval.
rs._PINS.clear()
served(ask(T0, alias="room-f"), "d0", T0)
for n, model_id in enumerate(["d0", "d1", "d0", "d0", "d0", "d1"], start=1):          # two cuts in six answers
    served(ask(T0 + n, alias="room-f"), model_id, T0 + n)
assert pinned("room-f") == "lane" and ask(T0 + 7, alias="room-f")[3] is None, "a room cut now and then keeps the head the cache is on"
served(ask(T0 + 7, alias="room-f"), "d1", T0 + 7)                                      # the third cut among the last six answers
assert pinned("room-f") == "lane-fb1" and ask(T0 + 8, alias="room-f")[3] == "lane-fb1", "a room cut again and again follows the link that answers"

print("room-sticky: ok")
