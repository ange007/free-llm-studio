"""Owner, 2026-11-20 (the first day of per-class budgets): a class's action budget has a floor read from the POOLED merged rooms, and the no-progress stall cut
falls only after the room's move up its ladder was made.

Measured on CT 109 (14 days to 2026-11-20 11:38 UTC): first-level stages p90+10% = 128 (n=46, median 53, p95 130, max 252), every class pooled = 179 (n=96).
All three first-level stage parks after 02:00 UTC were stall cuts (`stalled: True`) at 88, 88 and 105 of 128 actions - under the pooled budget's 60% point
(108) - and each was cut in the SAME second its stuck-room switch "did not stick" (c545625b, 5d73fba7, 505f58bd); 5d73fba7's switch took two minutes later.
`actionbudget.pooled_floor` / `handover.class_floor` (settings `lifecycle.budget_floor_<class>`, rank of the pooled rooms, 0 = off) and
`handover.switch_attempt` (SWITCH_TOOK / SWITCH_NONE / SWITCH_FAILED) with the held cut `stall_switch_wait`."""
import pytest

import rigcore.common.actionbudget as A
from test_split_rules_2026_11_20 import H, _merged  # noqa: F401 - the fixture of the per-class budgets
from test_switch_before_close_2026_11_20 import _budget_of_165, _room, world  # noqa: F401 - the fixture of the stuck-room switch


# ----------------------------------------------------------------------------------------------------------------------- the pooled floor (pure)
def test_the_pooled_floor_is_the_pooled_rank_plus_margin_never_under_the_fixed_floor():
    pooled = list(range(1, 101))                                   # rank 90 of 1..100 is 90
    assert A.pooled_floor(pooled, 90, 100, 8, margin=10) == 100, "90 + 10% = 99: the fixed floor wins"
    assert A.pooled_floor([150] * 10, 90, 100, 8, margin=10) == 165
    assert A.pooled_floor([150] * 10, 0, 100, 8, margin=10) == 100, "0 is the owner's off"
    assert A.pooled_floor([150] * 7, 90, 100, 8, margin=10) == 100, "too few pooled rooms say nothing"
    assert A.pooled_floor([0, -3] + [150] * 8, 90, 100, 8, margin=10) == 165, "a zero or negative count is no sample"


def test_a_stage_budget_is_never_under_the_pooled_one_and_a_class_reading_above_it_stands(H, monkeypatch):
    ceiling = H._config.TASK_ITERATIONS
    H._test_goals.update({"w%d" % i: _merged("t-%d" % i, 260) for i in range(9)})                # whole rooms: large
    H._test_goals.update({"s%d" % i: _merged("t-1-s%d-x" % i, 60) for i in range(10)})          # first-level stages: small
    margin = H._config.ACTION_BUDGET_MARGIN
    pooled = H.action_budget()                                     # the pooled reading (no class): the 90th rank of all 19
    assert pooled == min(ceiling, -(-260 * (100 + margin) // 100))
    floors = {"lifecycle.budget_floor_stage": 90, "lifecycle.budget_floor_whole": 90, "lifecycle.budget_floor_deeper": 90}
    import rigcore.handover_limits as handover_limits
    real = handover_limits._setting_int
    monkeypatch.setattr(handover_limits, "_setting_int", lambda key: floors[key] if key in floors else real(key))
    assert H.class_floor("stage") == pooled and H.action_budget("stage") == pooled, "the stage's own 66 is raised to the pooled reading"
    assert H.action_budget("whole") == pooled, "a class whose own reading is the pooled one keeps it"
    floors["lifecycle.budget_floor_stage"] = 0
    assert H.action_budget("stage") == max(H._config.ACTION_BUDGET_FLOOR, -(-60 * (100 + margin) // 100)), "0: the class's own reading over the fixed floor"
    assert H.class_floor(None) == H._config.ACTION_BUDGET_FLOOR, "pooled anyway: the fixed floor"


def test_an_unknown_class_or_an_unread_setting_keeps_the_fixed_floor(H):
    assert H.class_floor("stage") == H._config.ACTION_BUDGET_FLOOR, "the fixture's settings know no floor key: read fails, the fixed floor stands"
    assert H.class_floor("nonsense") == H._config.ACTION_BUDGET_FLOOR


def test_the_three_floor_settings_are_registered_with_an_off():
    import rigcore.common.settings as settings
    for cls in A.CLASSES:
        item = settings.BY_KEY["lifecycle.budget_floor_%s" % cls]
        assert item.kind == "int" and item.default == 90 and 0 in item.also


# ------------------------------------------------------------------------------------------------------- the stall cut waits for the switch
def test_a_switch_that_does_not_take_holds_the_stall_cut_and_is_tried_again(world):
    H, store, notes, said, switched, lane, state, settings = world
    _budget_of_165(H, state)
    _room(store, "r1", progress_at=1)
    state["takes"] = False
    assert H.end_over_action_budget("r1", store["r1"], 100) is False, "the switch did not take: no stall cut in the same second"
    assert "ladder_state" not in store["r1"] and store["r1"][H.STALL_SWITCH_WAIT_KEY]["n"] == 1 and len(switched) == 1
    assert H.end_over_action_budget("r1", store["r1"], 102) is False and len(switched) == 1, "not asked again inside STALL_SWITCH_RETRY_STEPS"
    assert H.end_over_action_budget("r1", store["r1"], 100 + H.STALL_SWITCH_RETRY_STEPS) is False and len(switched) == 2
    assert store["r1"][H.STALL_SWITCH_WAIT_KEY]["n"] == 2
    state["takes"] = True
    assert H.end_over_action_budget("r1", store["r1"], 110) == H.SWITCHED, "it took: the room runs on the next lane"
    assert store["r1"][H.SWITCH_KEY]["steps"] == 110 and store["r1"][H.SWITCH_KEY]["kind"] == "stalled"
    assert H.end_over_action_budget("r1", store["r1"], 149) is False, "inside its fresh budget on the new lane"
    assert H.end_over_action_budget("r1", store["r1"], 150) is True and store["r1"]["action_budget_cut"]["stalled"] is True, "the stall cut, on the next lane"


def test_the_whole_budget_ends_a_room_whose_switch_never_takes(world):
    H, store, notes, said, switched, lane, state, settings = world
    _budget_of_165(H, state)
    _room(store, "r1", progress_at=1)
    state["takes"] = False
    assert H.end_over_action_budget("r1", store["r1"], 100) is False
    assert H.end_over_action_budget("r1", store["r1"], 165) is True and store["r1"]["action_budget_cut"]["stalled"] is False, "the budget itself is no stall"


@pytest.mark.parametrize("case", ["top", "no_gateway_then_top", "off"])
def test_nothing_to_switch_to_cuts_as_before_and_an_unread_gateway_waits(world, case):
    H, store, notes, said, switched, lane, state, settings = world
    _budget_of_165(H, state)
    _room(store, "r1", progress_at=1)
    if case == "top":
        lane["r1"] = "strong"                                       # nothing above it: no rung - the cut stands
        assert H.end_over_action_budget("r1", store["r1"], 100) is True and store["r1"]["ladder_state"]["rung"] == "split"
    elif case == "off":
        settings["lifecycle.switch_fresh_percent"] = 0              # the owner's off: no switch, the cut stands
        assert H.end_over_action_budget("r1", store["r1"], 100) is True
    else:
        rows = state["rows"]
        state["rows"] = []                                         # the gateway's lanes unread: not tried, the cut waits
        assert H.end_over_action_budget("r1", store["r1"], 100) is False and "ladder_state" not in store["r1"]
        state["rows"] = rows
        lane["r1"] = "strong"
        assert H.end_over_action_budget("r1", store["r1"], 105) is True, "read again, and there is no rung: the cut"
    assert switched == []


def test_the_commit_guards_door_still_answers_true_or_false():
    import inspect
    import rigcore.handover as handover
    assert "switch_attempt(cid, row, kind, count, why) == SWITCH_TOOK" in inspect.getsource(handover.switch_before_end)
