"""2026-10-21 00:29, room bf193345 (pie-js-30-s3): the model (north-mini-code) ended its turn with prose and, inside it, the rendering of the call it meant to make -
`(tool_use) name=Bash id=toolu_... input={...}` - so the harness saw a message with no action and the room finished, 127 calls, 0 commits. That counted as the
scheduler's third bad ending and tripped the failure breaker. It is the model's fault (a lost step): the bridge already nudges such a room (`call_leaked`), but
it knew only the XML shapes, not this one, and the dispatcher had no way to tell. Tier 1, no network."""
import types

import rigcore.common.calltext as calltext
import rigcore.supervise.nudges as nudges
from test_rigcore_dispatcher import _load

# what the canvas returned for bf193345, newest first (the text cut, the shape kept)
LOST = ("`pie-editor.test.ts` has no several-object Style tests. Now let me write the FIRST change.\n\n"
        "(tool_use) name=Bash id=toolu_014X8uosr8dyUuM8D6VuPPHz input={\"command\":\"cd /workspace/.worktrees/x && cat shared-values.ts\",\"is_input\":false}")


def _message(text, source="agent"):
    return {"kind": "MessageEvent", "source": source, "llm_message": {"role": "assistant", "content": [{"type": "text", "text": text}]}}


NOISE = [{"kind": "ConversationStateUpdateEvent", "key": "execution_status", "value": "finished"}, {"kind": "HookExecutionEvent"}]


def test_the_history_rendering_of_a_call_is_a_call_written_as_text():
    assert calltext.call_leaked(LOST) is True
    assert calltext.call_leaked("sure <function_calls><invoke name='x'>") is True, "the shapes the bridge always knew"
    assert calltext.call_leaked("a < b and c > d") is False and calltext.call_leaked("tool_use is a word") is False and calltext.call_leaked(None) is False


def test_the_bridge_and_the_dispatcher_read_it_the_same_way():
    assert nudges.call_leaked(LOST) is True and nudges.CALL_AS_TEXT is calltext.CALL_AS_TEXT


def test_a_room_ended_on_it_only_when_it_was_its_last_meaningful_word():
    assert calltext.ended_on_call_text(NOISE + [_message(LOST)]) is True, "state noise and hooks after it do not count"
    assert calltext.ended_on_call_text([_message("done, merged the branch")]) is False
    assert calltext.ended_on_call_text([_message(LOST, source="user")]) is False, "a person quoting a call is not the model"
    assert calltext.ended_on_call_text([{"kind": "ActionEvent", "source": "agent"}, _message(LOST)]) is False, "it acted after the lost step"
    assert calltext.ended_on_call_text([{"kind": "ConversationStateUpdateEvent", "key": "execution_status", "value": "running"}, _message(LOST)]) is False
    assert calltext.ended_on_call_text([]) is False


def _canvas_with(events):
    return types.SimpleNamespace(infra_fault=lambda cid: (False, ""), recent_events=lambda cid: events)


def _finished(cid="bf193345"):
    return {"cid": cid, "status": "finished", "merged": "", "calls": 127, "branch": "task/x"}


def test_a_finished_room_with_no_commit_that_ended_on_a_lost_call_is_not_a_bad_ending(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    monkeypatch.setattr(mods["branches"], "commits_ahead", lambda project, branch: 0)
    monkeypatch.setattr(mods["optional"], "infra_fault", _canvas_with(NOISE + [_message(LOST)]))
    bad, why = mods["rooms"].room_ended_badly("components/pie-js", _finished())
    assert bad is False and "model's fault" in why


def test_the_same_room_that_ended_on_prose_is_still_a_bad_ending(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    monkeypatch.setattr(mods["branches"], "commits_ahead", lambda project, branch: 0)
    monkeypatch.setattr(mods["optional"], "infra_fault", _canvas_with(NOISE + [_message("I could not find the file.")]))
    assert mods["rooms"].room_ended_badly("components/pie-js", _finished()) == (True, "finished with 0 commits on its branch")


def test_a_canvas_that_cannot_be_read_or_a_host_without_infra_fault_judges_as_before(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    monkeypatch.setattr(mods["branches"], "commits_ahead", lambda project, branch: 0)

    def broken(cid):
        raise OSError("canvas down")
    monkeypatch.setattr(mods["optional"], "infra_fault", types.SimpleNamespace(infra_fault=lambda cid: (False, ""), recent_events=broken))
    assert mods["rooms"].room_ended_badly("p", _finished())[0] is True
    monkeypatch.setattr(mods["optional"], "infra_fault", None)
    assert mods["rooms"].room_ended_badly("p", _finished())[0] is True


def test_a_room_with_commits_never_asks_the_canvas(tmp_path, monkeypatch):
    _ad, mods = _load(tmp_path)
    asked = []
    monkeypatch.setattr(mods["branches"], "commits_ahead", lambda project, branch: 3)
    monkeypatch.setattr(mods["optional"], "infra_fault", types.SimpleNamespace(infra_fault=lambda cid: (False, ""), recent_events=lambda cid: asked.append(cid) or []))
    assert mods["rooms"].room_ended_badly("p", _finished())[0] is False and asked == []
