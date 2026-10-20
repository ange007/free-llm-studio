"""inject() starts a room again when its own message left the room paused (2026-10-01)."""
import conftest  # noqa: F401

import rigcore.room as room


def _patch(monkeypatch, status, ran):
    monkeypatch.setattr(room.time, "sleep", lambda s: None)
    monkeypatch.setattr(room._canvas, "conversation_status", lambda cid: status)
    monkeypatch.setattr(room._canvas, "canvas_run", lambda cid: ran.append(cid))


def test_a_paused_room_is_run_again(monkeypatch):
    ran = []
    _patch(monkeypatch, "paused", ran)
    assert room._rerun_if_interrupted("abcdef12-0000") is True
    assert ran == ["abcdef12-0000"]


def test_a_running_room_is_left_alone(monkeypatch):
    ran = []
    _patch(monkeypatch, "running", ran)
    assert room._rerun_if_interrupted("abcdef12-0000") is False
    assert ran == []
