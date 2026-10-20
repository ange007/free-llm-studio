"""A red gate holds the task for its own fix round only for a while: the bridge sends no round for every red gate
(a red validate under an approved review gets none), so after FIX_FIRST_MAX_H a new room continues the branch."""
import rigcore.common.cooloff as cooloff
import rigcore.common.cause as cause


def _red_room(monkeypatch):
    monkeypatch.setattr(cause, "gate_of", lambda room: cause.RED)
    monkeypatch.setattr(cooloff._fixbudget, "spent", lambda room, kind: False)
    return {"outcome": "done", "review_verdict": "ok"}


def test_a_fresh_red_gate_waits_for_its_fix_round(monkeypatch):
    assert cooloff.cooloff_hold(_red_room(monkeypatch), 0.5) == cooloff.FIX_FIRST


def test_a_red_gate_with_no_round_in_time_releases_the_task(monkeypatch):
    assert cooloff.cooloff_hold(_red_room(monkeypatch), cooloff.FIX_FIRST_MAX_H + 0.1) == ""
