"""rig-canvas-2026-09-22-a-room-cannot-see-how-much-budget-it-has-left.

Room 902c23b8 ran 300 steps and died at the cap with no source change; nothing in its context said where it stood. The bridge now tells a
working room once at each rung of `BUDGET_RUNGS` (50, 75, 90 percent of its step limit; a warning only, the room-ender is the action budget), in
one fixed-wording user message appended through `room.inject` - the end of the history, so the cached prefix is untouched.
"""
import conftest  # noqa: F401
import pytest

import rigcore.common.budget as budget
import rigcore.common.config as config
import rigcore.common.i18n as i18n
from rigcore.supervise import nudges

RUNGS = (0.5, 0.75, 0.9)


def test_the_share_used_is_of_the_step_limit_only():
    assert budget.share_used(30, 300) == pytest.approx(0.1)
    assert budget.share_used(150, 300) == pytest.approx(0.5)
    assert budget.share_used(10, 0) == 0.0, "an unread step limit says nothing"


def test_a_rung_counts_how_many_shares_have_been_passed():
    assert [budget.rung_reached(s, RUNGS) for s in (0.0, 0.49, 0.5, 0.74, 0.75, 0.89, 0.9, 1.4)] == [0, 0, 1, 1, 2, 2, 3, 3]


def test_the_rungs_are_read_from_a_setting_and_a_bad_one_switches_the_warning_off():
    assert budget.parse_rungs("0.5,0.75,0.9") == RUNGS
    assert budget.parse_rungs("0.9, 0.5") == (0.5, 0.9)
    assert budget.parse_rungs("off") == () and budget.parse_rungs("") == () and budget.parse_rungs(None) == ()
    assert budget.parse_rungs(config.BUDGET_RUNGS) == RUNGS


class Room:
    """One watched room: its stage record, what was sent to it, and what the canvas and the panel would say."""

    def __init__(self, monkeypatch, limit=300, rungs="0.5,0.75,0.9", can_speak=True):
        self.stage, self.sent, self.said, self.limit_reads = {}, [], [], 0
        self.can_speak = can_speak
        monkeypatch.setattr(nudges._records, "_stage", lambda key: self.stage)
        monkeypatch.setattr(nudges._records, "_set_stage", lambda key, **kw: self.stage.update(kw))
        monkeypatch.setattr(nudges._records, "recall_goal", lambda cid: {"inherit_of": ""})
        monkeypatch.setattr(nudges._canvas, "conversation_details", self._details)
        monkeypatch.setattr(nudges._room, "inject", self._inject)
        monkeypatch.setattr(nudges._notify, "say", lambda chat, text, **kw: self.said.append(text))
        monkeypatch.setattr(nudges._config, "BUDGET_RUNGS", rungs)
        monkeypatch.setattr(nudges._records, "update_goal", lambda cid, fn, light=False: None)      # the action count is stamped on the goal record; its own test is tests/test_a_room_past_the_merged_rooms_budget_hands_its_stage_back.py
        monkeypatch.setattr(nudges._handover, "end_over_action_budget", lambda cid, row, steps: False)
        self.limit = limit

    def _details(self, cid):
        self.limit_reads += 1
        return {"max_iterations": self.limit}

    def _inject(self, key, cid, text, via=None):
        if not self.can_speak:
            return False
        self.sent.append(text)
        return True

    def steps(self, n, tool="terminal"):
        return nudges.nudge_budget("room:c", "c", "chat", None, [{"kind": "ActionEvent", "tool_name": tool}] * n)


def test_a_room_hears_once_at_each_rung_and_never_in_between(monkeypatch):
    room = Room(monkeypatch)
    spoke = [room.steps(10) for _ in range(30)]                  # 10 steps a cycle, 300 in all
    assert [i for i, s in enumerate(spoke) if s] == [14, 22, 26], "steps 150, 230 and 270 of 300: the first cycle at or past 50, 75 and 90 percent"
    assert len(room.sent) == 3
    assert room.sent[0] == i18n.tr("budget_hint", "150 of 300 steps used, 150 left")
    assert "wrap up" in room.sent[0] and "DONE WHEN" in room.sent[0] and "need not commit" in room.sent[0]


def test_the_wording_is_fixed_so_only_the_numbers_differ(monkeypatch):
    room = Room(monkeypatch)
    for _ in range(30):
        room.steps(10)
    import re
    shapes = {re.sub(r"\d+", "N", text) for text in room.sent}
    assert len(shapes) == 1, "three messages, one text: nothing to re-read, a few dozen tokens each"
    assert all(len(text) < 300 for text in room.sent)


def test_a_room_already_past_several_rungs_hears_one_message_not_three(monkeypatch):
    room = Room(monkeypatch)
    room.stage["budget_steps"] = 270                             # e.g. the bridge was down while the room ran
    assert room.steps(5) is True and len(room.sent) == 1
    assert room.stage["budget_told"] == 3
    assert room.steps(5) is False and len(room.sent) == 1


def test_a_rung_that_could_not_speak_is_tried_again_on_the_next_cycle(monkeypatch):
    room = Room(monkeypatch, can_speak=False)
    room.stage["budget_steps"] = 145
    assert room.steps(10) is False and "budget_told" not in room.stage, "the cool-down refused it: not marked as told"
    room.can_speak = True
    assert room.steps(1) is True and len(room.sent) == 1 and room.stage["budget_told"] == 1


def test_an_unread_step_limit_is_not_guessed(monkeypatch):
    quiet = Room(monkeypatch, limit=0)
    assert quiet.steps(250) is False and quiet.sent == []


def test_the_limit_is_read_once_and_only_after_the_probe(monkeypatch):
    room = Room(monkeypatch)
    room.steps(nudges.BUDGET_PROBE_STEPS - 1)
    assert room.limit_reads == 0
    room.steps(1)
    room.steps(50)
    assert room.limit_reads == 1 and room.stage["budget_limit"] == 300


def test_finish_calls_are_not_steps_and_a_room_off_the_setting_hears_nothing(monkeypatch):
    room = Room(monkeypatch)
    assert room.steps(400, tool="finish") is False and room.stage.get("budget_steps", 0) == 0
    off = Room(monkeypatch, rungs="off")
    assert off.steps(400) is False and off.sent == [], "no rungs: no warning (the action budget is another decision, `common.actionbudget`)"


def test_the_derived_call_ceiling_and_the_calls_in_the_warning_are_gone():
    """Efficiency plan step 4: the action budget is the one meter that ends a room; the warning speaks of the step limit only, the calls
    ceiling is the configured constant (`SECOND_CEILING_CALLS`), never read from the merged tasks."""
    import rigcore.common.callceiling as ceiling
    import rigcore.handover as handover
    assert not hasattr(handover, "calls_ceiling") and not hasattr(handover, "calls_budget")
    assert not any(hasattr(ceiling, name) for name in ("ceiling", "merged_totals", "median", "FACTOR", "FLOOR", "MIN_TASKS"))

def test_the_loop_tells_only_a_running_work_room_with_fresh_events():
    import inspect
    import rigcore.loop as loop
    src = inspect.getsource(loop._watch_run).replace("\r\n", "\n")
    # a work room: one the bridge supervises, or a task room a topic watches (2026-10-24, `actionbudget.works_a_task`)
    assert ('if fresh and status == "running" and (p.room or _actions.works_a_task(_records.peek_goal(p.cid))):\n'
            '        _guard("budget:", 140, _nudges.nudge_budget, *p.ids, fresh)') in src
