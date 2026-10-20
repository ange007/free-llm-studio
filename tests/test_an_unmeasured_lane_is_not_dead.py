"""A lane the guard does not measure is unknown, not dead (2026-10-10).

model-guard measures four lanes; rig.conf gives rooms seven. Read as "not in `usable_lanes`", every room on
`strong` was reported as running on a lane that does not answer, held instead of resumed, and - with an empty
branch - deleted by room-outcome-audit. The guard now publishes `dead_lanes` (measured, not answering) and the
followers act on that alone."""


def _room(cid, model):
    return {"id": cid, "execution_status": "running", "tags": {"task": "t-" + cid},
            "agent": {"llm": {"model": "litellm_proxy/" + model}}}


def test_only_a_measured_dead_lane_strands_a_room(canvas_lane_follow):
    module = canvas_lane_follow
    rooms = [_room("aaaaaaaa1", "strong"), _room("bbbbbbbb1", "code-fb2"), _room("cccccccc1", "review")]
    module.req = lambda path, method="GET", body=None: {"items": rooms}
    assert module.rooms_on_dead_lanes(["code"]) == [("bbbbbbbb", "code-fb2", "t-bbbbbbbb1")]
    assert module.rooms_on_dead_lanes([]) == []
