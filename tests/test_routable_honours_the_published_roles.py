"""C: `ladder.routable` reads the planner's published role fields (guard.json `lane_roles.lanes`, through the one owner `laneroles.not_routable`),
not only a name denylist: a lane published with `rooms: false` or `paid_by_design: true` is never a first-attempt route, whatever it is called
(a `vision` lane has no hyphen and passes the name pattern). With guard.json unreadable the old name denylist still answers."""
import json

import conftest  # noqa: F401  - puts this checkout's rigcore on the path

import rigcore.common.ladder as ladder
import rigcore.common.laneroles as laneroles


def _publish(tmp_path, monkeypatch, lanes):
    path = tmp_path / "guard.json"
    path.write_text(json.dumps({"lane_roles": {"lanes": lanes, "pools": {}}}), encoding="utf-8")
    monkeypatch.setenv("RIG_GUARD", str(path))


def test_a_published_lane_with_rooms_false_is_not_routable(tmp_path, monkeypatch):
    _publish(tmp_path, monkeypatch, {"vision": {"rooms": False, "client": "agent"}, "fast": {"rooms": True},
                                     "spender": {"paid_by_design": True}, "bare": {}})
    assert laneroles.not_routable("vision") and laneroles.not_routable("spender")
    assert ladder.routable("vision") == "", "rooms: false"
    assert ladder.routable("spender") == "", "paid_by_design: true"
    assert ladder.routable("fast") == "fast" and ladder.routable("bare") == "bare" and ladder.routable("code") == "code"
    assert ladder.routed_lane("---\nid: t\nlane: vision\n---\n\nbody\n") == "", "a scout's `lane: vision` is not a route"


def test_without_a_readable_guard_the_name_denylist_still_answers(tmp_path, monkeypatch):
    monkeypatch.setenv("RIG_GUARD", str(tmp_path / "absent.json"))
    assert not laneroles.not_routable("vision")
    assert ladder.routable("vision") == "vision", "nothing is published, so only the denylist speaks"
    for name in (ladder.PAID_LANE, ladder.LAST_CHANCE_LANE, "lead", "Not A Lane"):
        assert ladder.routable(name) == "", name
    assert ladder.routable("fast") == "fast"
