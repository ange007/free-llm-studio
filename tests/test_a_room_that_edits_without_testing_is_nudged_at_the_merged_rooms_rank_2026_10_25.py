"""rig-supervise-2026-10-24-a-room-that-edits-without-testing-is-nudged-at-the-merged-rooms-rank.

Measured on CT 109, 2026-10-24: the longest run of actions after a file edit with no test-tool call was p90 43 for 44 merged rooms and p90 252 for 46 failed ones. The nudge
that existed (`nudge_missing_tests`) was PHP-only, fired after two edits and spoke once. `nudge_test_stretch` replaces it: a task room whose current stretch (actions since its
last check, with an edit in it) reaches N is told once, naming the test tool of its own check, and again only after another N; N is the `ACTION_BUDGET_PERCENT`-th rank of the
`test_stretch` stamp of the merged, not heir-assisted rooms of the last `ACTION_BUDGET_DAYS` days (the step limit while fewer than `ACTION_BUDGET_MIN_ROOMS` say it). Tier 1: events
shaped like the canvas writes them and a stubbed goal store, no host."""
import inspect
import json
import time

import conftest

import rigcore.common.actionbudget as A
import rigcore.common.teststretch as S
from rigcore.supervise import nudges

NOW = 1_800_000_000.0


def stamp(days_ago):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(NOW - days_ago * 86400)) + ".123456Z"


def act(tool="terminal", **action):
    return {"kind": "ActionEvent", "tool_name": tool, "action": dict(action), "source": "agent"}


READ = act("terminal", command="rg foo src")
EDIT = act("file_editor", command="str_replace", path="/w/a.ts")
TEST = act("run_unit_spec", spec="a.test.ts")


# ------------------------------------------------------------------------------------------------------------- the stretch
def test_a_stretch_is_the_actions_since_the_last_check_and_counts_only_once_a_file_was_edited():
    state = S.advance({}, [READ] * 30)
    assert state == {"gap": 30, "edited": 0, "told": 0, "longest": 0}, "thirty reads: exploring, no edit in the stretch"
    state = S.advance(state, [EDIT] + [READ] * 4)
    assert (state["gap"], state["edited"], state["longest"]) == (35, 1, 35), "the stretch counts from the last check, not from the edit"
    state = S.advance(state, [TEST])
    assert state == {"gap": 0, "edited": 0, "told": 0, "longest": 35}, "a check ends the stretch and keeps the longest one"
    state = S.advance(state, [EDIT, READ])
    assert (state["gap"], state["longest"]) == (2, 35)


def test_the_finish_is_not_an_action_and_a_terminal_write_is_an_edit():
    assert S.advance({}, [act("finish"), act("finish_task")]) == {"gap": 0, "edited": 0, "told": 0, "longest": 0}
    state = S.advance({}, [act("terminal", command="sed -i s/a/b/ src/x.ts"), READ])
    assert (state["gap"], state["edited"]) == (2, 1)
    assert S.advance({}, [act("file_editor", command="view", path="/w/a.ts")] * 3)["edited"] == 0, "a view is a read"


def test_any_check_run_starts_a_new_stretch():
    for tool in ("run_tests", "run_phpunit", "run_unit_spec", "run_suite", "run_e2e", "serverkit_run_tests", "serverkit_anything"):
        assert S.advance({}, [EDIT, READ, act(tool)])["gap"] == 0, tool
    assert S.advance({}, [EDIT, act("validate_code")])["gap"] == 2, "a tool that checks nothing the room ran"


def test_a_room_read_in_windows_has_the_stretch_of_the_room_read_whole():
    events = [READ] * 5 + [EDIT] + [READ] * 7 + [TEST] + [READ, EDIT] + [READ] * 9 + [act("finish")]
    state = {}
    for i in range(0, len(events), 4):
        state = S.advance(state, events[i:i + 4])
    whole = S.advance({}, events)
    assert state == whole and whole["longest"] == 13 and S.longest_of(events) == 13
    assert S.advance(None, None) == {"gap": 0, "edited": 0, "told": 0, "longest": 0}


def test_it_is_due_at_the_limit_with_an_edit_and_again_only_after_another_limit():
    due = S.due
    assert not due({"gap": 100, "edited": 0, "told": 0}, 40), "no edit in the stretch"
    assert not due({"gap": 39, "edited": 1, "told": 0}, 40) and due({"gap": 40, "edited": 1, "told": 0}, 40)
    assert not due({"gap": 79, "edited": 1, "told": 1}, 40) and due({"gap": 80, "edited": 1, "told": 1}, 40), "then after another N"
    assert not due({"gap": 500, "edited": 1, "told": 0}, 0), "a limit that was not read says nothing"


# ------------------------------------------------------------------------------------------------------------- the limit is read from the data
def merged(stretch, days_ago=1, **extra):
    return dict({"merged": True, "test_stretch": stretch, "actions": 99, "created": stamp(days_ago)}, **extra)


def test_the_samples_of_the_stamp_are_the_merged_rooms_of_the_window_that_one_room_finished():
    goals = {"a": merged(10), "old": merged(20, days_ago=15), "heir": merged(30, inherit_of="pred"), "pred": merged(40), "r": merged(50, review_of="a"),
             "open": {"test_stretch": 60, "created": stamp(1)}, "none": {"merged": True, "created": stamp(1)}, "zero": merged(0)}
    assert A.samples(list(goals.items()), NOW, 14, S.KEY) == [10], "the heir and its predecessor, a reviewer, an open room, an unstamped one and a zero say nothing"
    assert A.samples(list(goals.items()), NOW, 14) == [99, 99], "the default key is still the actions"


def test_the_limit_is_the_rank_of_the_merged_rooms_with_no_floor_and_the_step_limit_while_the_data_is_thin(monkeypatch):
    import rigcore.handover as H
    store = {}
    monkeypatch.setattr(H._records, "iter_goals", lambda *a, **k: iter([(c, json.loads(json.dumps(r))) for c, r in store.items()]))
    monkeypatch.setattr(H._common, "cached", lambda name, ttl, fn: fn())
    made = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 86400)) + ".123456Z"        # a day old, whenever the test runs
    for i, value in enumerate([3, 5, 6, 8, 8, 10, 12, 20, 43, 87]):
        store["m%d" % i] = dict(merged(value), created=made)
    assert H.stretch_limit() == 43, "ten merged rooms: the 90th rank (the ninth), no floor and no margin on top"
    del store["m9"]
    assert H.stretch_limit() == 43, "nine rooms are enough (ACTION_BUDGET_MIN_ROOMS is 8): the rank of nine is the ninth"
    for cid in ("m0", "m1"):
        del store[cid]
    assert H.stretch_limit() == H._config.TASK_ITERATIONS, "seven rooms: fewer than ACTION_BUDGET_MIN_ROOMS say nothing, the step limit stands"


def test_the_limit_has_no_literal_of_its_own():
    import rigcore.handover as H
    source = inspect.getsource(H.stretch_limit)
    for name in ("ACTION_BUDGET_PERCENT", "ACTION_BUDGET_DAYS", "ACTION_BUDGET_MIN_ROOMS", "TASK_ITERATIONS"):
        assert name in source, name
    assert "43" not in source and "252" not in source


# ------------------------------------------------------------------------------------------------------------- the speaker
class Room:
    """One watched task room: its stage, its goal record, what was sent to it."""

    def __init__(self, monkeypatch, limit=40, can_speak=True, check="tests demo"):
        self.stage, self.goal, self.sent = {}, {}, []
        self.can_speak = can_speak
        monkeypatch.setattr(nudges._records, "_stage", lambda key: self.stage)
        monkeypatch.setattr(nudges._records, "_set_stage", lambda key, **kw: self.stage.update(kw))
        monkeypatch.setattr(nudges._records, "update_goal", lambda cid, fn, light=False: self.goal.update(fn(dict(self.goal))))
        monkeypatch.setattr(nudges._handover, "stretch_limit", lambda cls=None: limit)
        monkeypatch.setattr(nudges._handover, "room_class", lambda cid, row: None)
        monkeypatch.setattr(nudges._check, "declared_check", lambda cid, row=None: check)
        monkeypatch.setattr(nudges._room, "inject", self._inject)

    def _inject(self, key, cid, text, via=None):
        if not self.can_speak:
            return False
        self.sent.append(text)
        return True

    def cycle(self, events):
        return nudges.nudge_test_stretch("room:c", "c", "chat", None, events)


def test_a_room_that_edited_and_went_on_is_told_at_the_limit_naming_its_own_check_tool_and_again_only_after_another_limit(monkeypatch):
    room = Room(monkeypatch)
    assert room.cycle([EDIT]) is False
    spoke = [room.cycle([READ] * 10) for _ in range(9)]                 # 91 actions in all
    assert [i for i, s in enumerate(spoke) if s] == [3, 7], "the 41st action and the 81st: the limit, then another limit"
    assert len(room.sent) == 2
    assert room.sent[0] == nudges._i18n.tr("test_stretch", 41, "`run_tests`"), room.sent[0]
    assert "42 actions" not in room.sent[0] and "since your last test run" in room.sent[0]


def test_a_check_run_resets_the_count_and_a_room_that_never_edited_is_never_told(monkeypatch):
    room = Room(monkeypatch)
    assert room.cycle([EDIT] + [READ] * 30 + [TEST] + [READ] * 30) is False and room.sent == [], "a check in between: the stretch restarted"
    reading = Room(monkeypatch)
    assert not any(reading.cycle([READ] * 10) for _ in range(30)) and reading.sent == [], "300 reads and no edit: exploring is not the question"


def test_a_nudge_that_could_not_speak_is_tried_again_and_not_counted_as_told(monkeypatch):
    room = Room(monkeypatch, can_speak=False)
    assert room.cycle([EDIT] + [READ] * 45) is False and room.stage["stretch"]["told"] == 0, "the cool-down refused it"
    room.can_speak = True
    assert room.cycle([READ]) is True and len(room.sent) == 1 and room.stage["stretch"]["told"] == 1


def test_a_room_whose_check_names_no_tool_is_told_to_run_its_done_when_calls(monkeypatch):
    room = Room(monkeypatch, check="")
    room.cycle([EDIT] + [READ] * 40)
    assert room.sent == [nudges._i18n.tr("test_stretch", 41, "the DONE WHEN calls")]


def test_the_longest_stretch_is_stamped_on_the_goal_record_only_when_it_grows(monkeypatch):
    room = Room(monkeypatch, limit=1000)
    room.cycle([EDIT] + [READ] * 9)
    assert room.goal == {"test_stretch": 10}
    room.goal["test_stretch"] = 10
    writes = []
    monkeypatch.setattr(nudges._records, "update_goal", lambda cid, fn, light=False: writes.append(fn({})))
    room.cycle([TEST, EDIT, READ])
    assert writes == [], "a shorter stretch than the longest changes nothing"
    room.cycle([READ] * 20)
    assert writes == [{"test_stretch": 22}]


def test_the_nudge_with_no_data_is_silent_at_the_step_limit(monkeypatch):
    room = Room(monkeypatch, limit=nudges._config.TASK_ITERATIONS)
    assert not any(room.cycle([EDIT] + [READ] * 99) for _ in range(2)) and room.sent == [], "200 actions, the limit is the step limit: the canvas ends the room, not a nudge"


# ------------------------------------------------------------------------------------------------------------- it replaces the old one
def test_it_replaces_the_php_only_nudge_and_runs_while_the_room_runs():
    import rigcore.loop as loop
    assert not hasattr(nudges, "nudge_missing_tests") and "tests_asked" not in inspect.getsource(nudges)
    assert "nudge_missing_tests" not in inspect.getsource(loop) and "missing_tests" not in nudges._i18n.MSG_EN
    watching = inspect.getsource(loop._watch_run)
    assert "_nudges.nudge_test_stretch" in watching and 'status == "running"' in watching
    assert "test_stretch" in nudges._i18n.MODEL_KEYS, "what the rig says to a model in a task room is English whatever the language"


def test_the_stamp_and_the_check_reading_have_one_home_each():
    import rigcore.common.testruns as T
    assert T.ran_a_check(TEST) and T.ran_a_check(act("run_e2e")) and not T.ran_a_check(READ) and not T.ran_a_check(act("finish"))
    assert not T.is_test_call(act("run_e2e")), "the loop evidence (`repeated_run`, `last_run`) keeps its own, narrower reading"
