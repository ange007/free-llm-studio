"""A lane head leaves for a reason, not for a swing (rig-model-2026-10-03-a-room-talks-to-three-models; independent review
2026-10-06: lane heads changed 48 times in 54 h). Stable lanes S2 (owner, 2026-10-11): a live head that works is replaced only
by a challenger 5 points better AND after it has led 24 h; a head that failed leaves at once. Fixtures only: fixture rows, a
fixture policy, files under tmp_path.
"""
import time

import conftest
from test_model_plan_quality_first import LANE, REASONING, _pol, _row                       # noqa: F401


def _module(tmp_path, live_head, since=None):
    module = conftest.load_model_plan(tmp_path)
    _install(module, live_head, since)
    return module


def _install(module, head, since=None):
    """What a write leaves: `head` leads the live lane, entered at `since` (None: before the record)."""
    module._PREVIOUS.clear()
    module._PREVIOUS["map"] = {LANE: {module._route_of(head): 0}}
    module._PREVIOUS["live"] = {LANE: [(module._route_of(head), since)]}


def _pass(module, picked, pol=None, now=None):
    out = module.hold_head(LANE, REASONING, list(picked), pol or _pol(), set(), now=now)
    if module.previous_position(LANE, out[0]) != 0:
        _install(module, out[0], now or time.time())                    # the write installs a new head: it enters now
    return out


def test_alternating_tiny_swings_do_not_move_the_head(tmp_path):
    a, b = _row("nim", "model-a", agentic=75.0), _row("groq", "model-b", agentic=77.0)
    module = _module(tmp_path, a)
    for turn in range(20):
        order = [b, a] if turn % 2 == 0 else [a, b]          # b wins on a swing every other pass
        assert _pass(module, order)[0]["id"] == "model-a", turn


def test_a_challenger_inside_the_margin_never_replaces_the_head_however_often_it_wins(tmp_path):
    a, b = _row("nim", "model-a", agentic=75.0), _row("groq", "model-b", agentic=77.0)
    module = _module(tmp_path, a)
    assert [_pass(module, [b, a])[0]["id"] for _ in range(12)] == ["model-a"] * 12


def test_the_margin_is_policy_data(tmp_path):
    a, b = _row("nim", "model-a", agentic=75.0), _row("groq", "model-b", agentic=77.0)
    module = _module(tmp_path, a)
    assert _pass(module, [b, a], _pol(stability={"margin": 2}))[0]["id"] == "model-b"


def test_a_real_improvement_waits_for_the_dwell(tmp_path):
    now = 1791100000.0
    a, b = _row("nim", "model-a", agentic=70.0), _row("groq", "model-b", agentic=80.0)
    module = _module(tmp_path, a, since=now - 3600)                                  # led for one hour
    assert _pass(module, [b, a], now=now)[0]["id"] == "model-a"
    assert _pass(module, [b, a], now=now + 23 * 3600 + 1)[0]["id"] == "model-b", "24 h after it entered"
    module = _module(tmp_path, a, since=now - 3600)
    assert _pass(module, [b, a], _pol(stability={"dwell_hours": 1}), now=now)[0]["id"] == "model-b", "the dwell is policy data"


def test_a_real_improvement_replaces_a_head_from_before_the_record_at_once(tmp_path):
    a, b = _row("nim", "model-a", agentic=70.0), _row("groq", "model-b", agentic=80.0)
    module = _module(tmp_path, a)                                                    # no `since`: it has served long enough
    assert _pass(module, [b, a])[0]["id"] == "model-b"


def test_a_head_that_failed_is_replaced_at_once_inside_the_dwell(tmp_path):
    a = _row("nim", "model-a", agentic=75.0, _below_room_floor=True)       # a head that can no longer lead (a day too small for a room)
    b = _row("groq", "model-b", agentic=75.5)
    module = _module(tmp_path, a, since=time.time())
    assert _pass(module, [b, a])[0]["id"] == "model-b"


def test_a_failure_share_over_the_limit_replaces_the_head(tmp_path, monkeypatch):
    a, b = _row("nim", "model-a", agentic=75.0), _row("groq", "model-b", agentic=75.5)
    module = _module(tmp_path, a, since=time.time())
    monkeypatch.setattr(module, "reliability_record", lambda item: {"value": 0.4 if item["id"] == "model-a" else 0.99, "evidence": 3.0})
    assert _pass(module, [b, a])[0]["id"] == "model-b"
    monkeypatch.setattr(module, "reliability_record", lambda item: {"value": 0.8, "evidence": 3.0})
    _install(module, a)
    assert _pass(module, [b, a])[0]["id"] == "model-a", "a 20% failure share is under the default limit"


def test_plan_lane_keeps_the_live_head_through_a_swing(tmp_path):
    a, b = _row("nim", "model-a", agentic=75.0), _row("groq", "model-b", agentic=77.0)
    module = _module(tmp_path, a)
    heads = set()
    for _ in range(3):
        picked, _full = module.plan_lane(LANE, REASONING, [a, b], _pol(), prober=None, heads_taken=set())
        heads.add(picked[0]["id"])
    assert len(heads) == 1


def test_the_pass_counter_and_its_store_are_gone(tmp_path):
    module = conftest.load_model_plan(tmp_path)
    for gone in ("HEAD_HOLD_NEXT", "write_head_hold", "head_hold_state", "HEAD_HOLD_DEFAULTS"):
        assert not hasattr(module, gone), gone
    assert "head-hold" not in module.gateway_store.STORES
