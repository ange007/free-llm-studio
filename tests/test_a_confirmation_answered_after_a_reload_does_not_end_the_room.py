"""A confirmation answered after the conversation was reloaded from disk ends the room in an SDK KeyError; the rig re-derives the view.

Measured 2026-10-05, room d26bb8f8 (vicus): the ActionEvent waited 10.8 h, a panel confirm loaded the conversation from
disk, the action ran (ObservationEvent 01332) and the next step died with `ConversationErrorEvent code=KeyError
detail='call-fbeec847-...' retryable=false` (SDK 1.49.3, tool_call_matching.py:93). The cold `View.from_events` had dropped
the pending action, the observation was appended to the cached view without enforcement. `POST /navigate` to the newest
event runs `state.rebuild_view()`, and both halves are on disk, so recovery rebuilds the view and resumes.
"""
import sys

import conftest
import rigcore.canvas as canvas

CALL = "call-fbeec847-0aee-4fad-85d2-ffcbea3cc9d0"


def _evs(code="KeyError", detail="'%s'" % CALL, obs_id=CALL):
    return [
        {"id": "a1", "kind": "ActionEvent", "tool_call_id": CALL},
        {"id": "o1", "kind": "ObservationEvent", "tool_call_id": obs_id},
        {"id": "e1", "kind": "ConversationErrorEvent", "code": code, "detail": detail,
         "classification": {"retryable": False}},
    ]


def test_the_orphan_observation_is_recognised():
    assert canvas.orphan_observation_id(_evs()) == CALL
    assert canvas.orphan_observation_id(_evs(code="ValueError")) == ""
    assert canvas.orphan_observation_id(_evs(obs_id="call-other")) == ""         # no observation on disk for that id
    assert canvas.orphan_observation_id(_evs()[:2]) == ""                         # no error


def test_recovery_rebuilds_the_view_and_resumes(tmp_path, monkeypatch):
    bridge, router = conftest.load_bridge(tmp_path)
    calls = []
    cid = "d26bb8fd-3b46-eca0-7dbd-619e00000000"
    monkeypatch.setattr(sys.modules["rigcore.canvas"], "rebuild_view", lambda c, evs: calls.append(("navigate", evs[-1]["id"])) or True)
    monkeypatch.setattr(bridge, "resume_or_push", lambda c, restore=False: calls.append(("resume", c)))
    monkeypatch.setattr(bridge, "recovery_budget", lambda key, c: ("s", 0))
    monkeypatch.setattr(bridge, "_set_stage", lambda *a, **k: None)
    monkeypatch.setattr(bridge, "say2", lambda *a, **k: None)
    assert bridge.recover_conversation("room:x", cid, 1, None, _evs(), "error") is True
    assert calls == [("navigate", "e1"), ("resume", cid)]
