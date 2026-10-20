"""2026-10-20, room e13dab9e: the room called `submit_task_outcome_v2 state=done` at 19:54:07, its goal then ended `interrupted`
(20:51, the SDK judge failed on a 295k-token prompt). A judge failure is not an unfinished room: `rigcore.room.resume_or_push`, the one
door that restarts an interrupted goal (`/goal/resume`, whose RESUME_PROMPT sends the agent over finished work again), does not start a
room whose last word is `done`. Anything after the `done` that makes the room live again (a user message such as a fix round, a newer
`running` mark) keeps the old behaviour. Tier 1, no network."""
import json

import conftest
import pytest


@pytest.fixture
def room(tmp_path):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.room as R
    return R


def done(state="done"):
    return {"kind": "ActionEvent", "tool_name": "submit_task_outcome_v2", "action": {"state": state, "notes": "ok"}}


def goal(status):
    return {"kind": "ConversationStateUpdateEvent", "key": "goal", "value": {"active": status == "running", "status": status}}


def execution(status):
    return {"kind": "ConversationStateUpdateEvent", "key": "execution_status", "value": status}


def user(text="go"):
    return {"kind": "MessageEvent", "source": "user", "llm_message": {"role": "user", "content": [{"type": "text", "text": text}]}}


# the real event order of e13dab9e: the goal pushed, the room works, `done`, its closing message, `finished`, tag writes, `interrupted`
E13DAB9E = [user("TASK pie-js-32"), goal("running"), {"kind": "ActionEvent", "tool_name": "run_unit_spec"}, done(),
            {"kind": "MessageEvent", "source": "agent"}, execution("finished"),
            {"kind": "ConversationStateUpdateEvent", "key": "tags", "value": {}}, goal("interrupted")]


def test_done_then_the_goal_ended_interrupted_reads_as_finished(room):
    assert room.done_then_interrupted(E13DAB9E) is True


def test_a_run_that_ended_in_error_after_done_reads_the_same(room):
    assert room.done_then_interrupted([goal("running"), done(), execution("error")]) is True


def test_the_outcome_call_may_carry_its_arguments_as_a_json_string(room):
    call = {"kind": "ActionEvent", "tool_name": "submit_task_outcome_v2", "tool_call": {"arguments": json.dumps({"state": "done"})}}
    assert room.done_then_interrupted([goal("running"), call, goal("interrupted")]) is True


@pytest.mark.parametrize("state", ["partial", "blocked", "wrong-task"])
def test_a_room_that_did_not_say_done_is_resumed_as_before(room, state):
    assert room.done_then_interrupted([goal("running"), done(state), goal("interrupted")]) is False


def test_no_outcome_call_or_a_goal_still_running_is_not_a_finished_room(room):
    assert room.done_then_interrupted([goal("running"), goal("interrupted")]) is False
    assert room.done_then_interrupted([goal("running"), done(), execution("finished")]) is False
    assert room.done_then_interrupted([goal("running"), done(), goal("complete")]) is False
    assert room.done_then_interrupted([]) is False and room.done_then_interrupted(None) is False


def test_a_fix_round_after_the_done_makes_the_room_live_again(room):
    """The gate refused the `done` and the bridge sent the room back to work: the interrupt after that is a real one."""
    assert room.done_then_interrupted([goal("running"), done(), user("Round 1 of 2. Fix these"), goal("interrupted")]) is False
    assert room.done_then_interrupted([goal("running"), done(), goal("interrupted"), goal("running")]) is False
    assert room.done_then_interrupted([goal("interrupted"), done(), goal("running"), execution("running")]) is False


def test_an_interrupt_from_before_the_done_does_not_count(room):
    assert room.done_then_interrupted([goal("running"), goal("interrupted"), goal("running"), done()]) is False


def test_resume_or_push_does_not_start_a_done_then_interrupted_room(room, monkeypatch):
    sent, asked = [], []
    monkeypatch.setattr(room._canvas, "fetch_events", lambda cid, **kw: list(E13DAB9E))
    monkeypatch.setattr(room._canvas, "agent_control", lambda cid, action: sent.append(action))
    monkeypatch.setattr(room._admission, "may_resume", lambda cid, **kw: asked.append(cid) or (True, ""))
    assert room.resume_or_push("e13dab9e") is False
    assert room.resume_or_push("e13dab9e", restore=True) is False
    assert sent == [] and asked == []


def test_resume_or_push_resumes_every_other_room_as_before(room, monkeypatch):
    sent = []
    monkeypatch.setattr(room._admission, "may_resume", lambda cid, **kw: (True, ""))
    monkeypatch.setattr(room._canvas, "agent_control", lambda cid, action: sent.append(action))
    monkeypatch.setattr(room._hooks, "before_resume", lambda cid, row: None)
    monkeypatch.setattr(room._canvas, "fetch_events", lambda cid, **kw: [goal("running"), done("partial"), goal("interrupted")])
    assert room.resume_or_push("partial-room") is True
    monkeypatch.setattr(room._canvas, "fetch_events", lambda cid, **kw: [goal("running"), done(), user("fix"), goal("interrupted")])
    assert room.resume_or_push("fix-round-room") is True
    assert sent == ["resume", "resume"]


def test_an_unreadable_event_stream_does_not_stop_a_resume(room, monkeypatch):
    sent = []
    monkeypatch.setattr(room._admission, "may_resume", lambda cid, **kw: (True, ""))
    monkeypatch.setattr(room._canvas, "agent_control", lambda cid, action: sent.append(action))
    monkeypatch.setattr(room._hooks, "before_resume", lambda cid, row: None)

    def down(cid, **kw):
        raise RuntimeError("canvas down")

    monkeypatch.setattr(room._canvas, "fetch_events", down)
    assert room.resume_or_push("c") is True and sent == ["resume"]
