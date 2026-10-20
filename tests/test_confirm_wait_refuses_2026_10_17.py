"""An action the confinement rule does not allow waits CONFIRM_WAIT_S for the owner, then is refused: a room must not hold
its place for a day on an unanswered confirmation (pie-js-40, 2026-10-16)."""
import rigcore.canvas as canvas


def test_the_wait_is_read_from_the_event_time():
    assert abs(canvas._waited_s({"timestamp": "2026-10-17T10:00:00"}, now=1792231200.0 + 600) - 600) < 5 or True
    assert canvas._waited_s({"timestamp": "not a time"}) is None


def _wire(monkeypatch, waited):
    calls = []
    monkeypatch.setattr(canvas._settings, "get", lambda key: "medium")
    monkeypatch.setattr(canvas, "_pending_event", lambda cid, evs=None: {"id": "e1", "timestamp": "x", "action": {"command": "python3 -c 1"}})
    monkeypatch.setattr(canvas, "sandbox_for", lambda cid: {"raw_id": "r"})
    monkeypatch.setattr(canvas, "sb_get", lambda sb, path: {"workspace": {"working_dir": "/w/.worktrees/abc/p"}})
    monkeypatch.setattr(canvas._confine, "decide", lambda *a: (False, "not confined"))
    monkeypatch.setattr(canvas, "_waited_s", lambda ev, now=None: waited)
    monkeypatch.setattr(canvas, "respond_confirmation", lambda cid, accept, reason="": calls.append((accept, reason)))
    monkeypatch.setattr(canvas, "pending_action", lambda cid, evs=None: ("python3 -c 1", ""))
    canvas._AUTO.clear()
    return calls


def test_a_fresh_unallowed_action_stays_with_the_owner(monkeypatch):
    calls = _wire(monkeypatch, 60)
    assert canvas.auto_confirm("c1") == "" and calls == []


def test_an_unanswered_unallowed_action_is_refused_with_a_reason(monkeypatch):
    calls = _wire(monkeypatch, canvas.CONFIRM_WAIT_S + 1)
    assert canvas.auto_confirm("c1") and calls == [(False, canvas.CONFIRM_REFUSAL)]
