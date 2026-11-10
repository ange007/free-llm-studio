"""rigcore.previewgc: a preview stack follows its room - named once, removed when the room is over, capped."""
import rigcore.git as git
import rigcore.previewgc as gc

NOW = 1_800_000_000.0
OPEN = {"state": "open"}


def test_the_stack_name_is_made_in_one_place_and_read_back():
    assert gc.stack_name("pie-js", "9be65e1d-aaaa-bbbb") == "pie-js-pv-9be65e1d"
    assert git.preview_stack_name("components/pie-js", "9be65e1d-aaaa-bbbb") == "pie-js-pv-9be65e1d"
    assert gc.short_of("pie-js-pv-9be65e1d") == "9be65e1d"
    assert gc.short_of("pie-js-demo") == "" and gc.short_of("kontrl") == "" and gc.short_of("") == ""
    assert gc.stack_name("", "9be65e1d") == "" and gc.stack_name("pie-js", "") == ""


def test_a_room_is_over_when_gone_merged_parked_superseded_or_answered():
    live = {"branch": "b"}
    assert gc.finished_reason({}, OPEN, {}, NOW)
    assert gc.finished_reason(dict(live, merged=True), OPEN, {}, NOW) == "merged"
    assert gc.finished_reason(dict(live, parked="b"), OPEN, {}, NOW)
    assert gc.finished_reason(dict(live, superseded_by="x"), OPEN, {}, NOW)
    assert gc.finished_reason({"x": 1}, OPEN, {}, NOW)                      # no branch
    assert gc.finished_reason(live, {"state": "parked"}, {}, NOW)
    assert gc.finished_reason(live, OPEN, {"state": "up"}, NOW) == ""


def test_a_kept_preview_outlives_the_answer_only_for_the_setting():
    live, card = {"branch": "b"}, {"state": "overruled"}
    fresh = {"keep": True, "built_at": "2027-01-15T07:00:00"}
    import calendar
    import time
    now = calendar.timegm(time.strptime("2027-01-15T09:00:00", "%Y-%m-%dT%H:%M:%S"))
    assert gc.finished_reason(live, card, fresh, now, hours=6) == ""
    assert gc.finished_reason(live, card, fresh, now, hours=1)


def test_the_sweep_removes_rooms_not_in_the_canvas_and_does_nothing_when_it_cannot_list():
    stacks = ["pie-js-pv-aaaaaaaa", "pie-js-pv-bbbbbbbb", "pie-js-pv-cccccccc", "pie-js-demo", "kontrl"]
    plan = gc.sweep_plan(stacks, {"aaaaaaaa", "bbbbbbbb"}, lambda short: "merged" if short == "bbbbbbbb" else "")
    assert plan == [("pie-js-pv-bbbbbbbb", "merged"), ("pie-js-pv-cccccccc", "the room is not in the canvas")]
    assert gc.sweep_plan(stacks, None, lambda short: "merged") == []


def _run(stack, at, finished):
    return {"stack": stack, "at": at, "finished": finished}


def test_under_the_cap_nothing_is_evicted():
    running = [_run("a-pv-aaaaaaaa", "1", False), _run("b-pv-bbbbbbbb", "2", True)]
    assert gc.cap_plan(running, 3, own="c-pv-cccccccc") == ([], False)


def test_at_the_cap_the_oldest_finished_goes_first():
    running = [_run("a-pv-aaaaaaaa", "1", False), _run("b-pv-bbbbbbbb", "2", True), _run("c-pv-cccccccc", "3", True)]
    assert gc.cap_plan(running, 3, own="d-pv-dddddddd") == (["b-pv-bbbbbbbb"], False)


def test_when_no_finished_preview_can_make_room_the_new_one_is_refused():
    running = [_run("a-pv-aaaaaaaa", "1", False), _run("b-pv-bbbbbbbb", "2", False)]
    assert gc.cap_plan(running, 2, own="d-pv-dddddddd") == ([], True)
    assert gc.cap_plan(running, 2, own="a-pv-aaaaaaaa") == ([], False)       # a rebuild replaces itself


def test_the_module_is_host_safe_and_sits_just_above_common():
    import rigcore
    # level 1 since dc95f6ba4: it reads common's one "merged" and "superseded" (mergetruth, places) instead of its own copies
    assert "previewgc" in rigcore.HOST_SAFE and rigcore.LAYERS["previewgc"] == rigcore.LAYERS["common"] + 1
