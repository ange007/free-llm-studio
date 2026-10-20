"""rig-review-2026-10-04-a-failed-lane-switch-cancels-the-fix-round.

0877cd56 and a8d917b9 each logged `раунд не пішов (switch_failed, рівень strong)` and never received a review fix at
all: the ladder asked for `strong`, the switch did not take, and `auto_fix_round` returned False. Now the round is sent
on the lane the room is on, the failed switch is recorded (`model_switches` with `failed`, `fix_rounds_history` with
`switch_failed`) and the card says so. The ladder also stops reading a hygiene note as a failed model round: its
`failed` count is the REVIEW fix rounds only (tests/test_fix_rounds_are_counted_per_kind.py).
"""
import conftest  # noqa: F401

TIERS = [{"alias": "code", "model": "x"}, {"alias": "strong", "model": "y"}]


def _wire(bridge, monkeypatch, switch_ok):
    b = bridge.module
    b.project_policy = lambda projects: "auto-review"
    seen = {"sent": [], "notes": [], "switch": []}
    b.deliver_review = lambda cid, branch, note, projects=None: seen["sent"].append(cid) or True
    b.card_note = lambda cid, text: seen["notes"].append(text)
    import rigcore.lanes as L
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: TIERS)
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: "code")
    monkeypatch.setattr(L, "switch_and_verify", lambda cid, name, tries=2: seen["switch"].append(name) or switch_ok)
    return b, seen


def test_the_round_is_sent_on_the_current_lane_when_the_switch_does_not_take(bridge, monkeypatch):
    b, seen = _wire(bridge, monkeypatch, switch_ok=False)
    cid = "0877cd56-like"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "auto_fix_rounds": 1, "rounds_split": 1,
                      "fix_rounds_history": [{"round": 1, "lane": None, "model": "code"}],
                      "review_findings": [{"text": "still broken"}]})
    assert b.auto_fix_round(cid) is True
    assert seen["switch"] == ["strong"], "the switch was tried"
    assert seen["sent"] == [cid], "and the round went anyway"
    row = b.recall_goal(cid)
    assert row["auto_fix_rounds"] == 2
    assert row["fix_rounds_history"][-1]["switch_failed"] == "strong"
    assert row["fix_rounds_history"][-1]["lane"] is None, "it ran on the room's own lane"
    failed = [s for s in row["model_switches"] if s.get("failed")]
    assert [(s["from"], s["to"]) for s in failed] == [("code", "strong")]
    assert any("strong" in n and "поточному" in n for n in seen["notes"]), "the card says the switch did not take"


def test_a_hygiene_round_is_not_a_failed_model_round(bridge, monkeypatch):
    """The old record of 0877cd56: the hygiene note spent `auto_fix_rounds` (1), and the ladder read it as a failure of the model. Read as
    review rounds = 0 (no history), the first review fix is the FIRST rejection - one failed round, credited once to the lane it ran on."""
    b, seen = _wire(bridge, monkeypatch, switch_ok=False)
    cid = "legacy-hygiene-only"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "auto_fix_rounds": 1,
                      "review_findings": [{"text": "x"}]})
    assert b.auto_fix_round(cid) is True
    assert seen["switch"] == ["strong"], "the first rejection moves the next attempt up a rung"
    row = b.recall_goal(cid)
    assert row["auto_fix_rounds"] == 1 and row["rounds_split"] == 1
    assert row["model_failures"] == {"code": 1}, "the hygiene note was not counted as a failed round"


def test_an_exhausted_ladder_still_sends_no_round(bridge, monkeypatch):
    b, seen = _wire(bridge, monkeypatch, switch_ok=True)
    cid = "ladder-spent"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "auto_fix_rounds": 1, "rounds_split": 1,
                      "fix_rounds_history": [{"round": 1}], "review_findings": [{"text": "x"}],
                      "model_ladder": {"own": "code", "lanes": ["code", "strong"]},
                      "model_failures": {"code": 2, "strong": 2}, "model_attributed": 2})
    assert b.auto_fix_round(cid) is False
    assert seen["sent"] == []


def test_the_escalated_round_also_goes_when_its_switch_does_not_take(bridge, monkeypatch):
    b, seen = _wire(bridge, monkeypatch, switch_ok=False)
    b.preview_build_failed = lambda cid: False
    cid = "escalation-room"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "auto_fix_rounds": 2, "rounds_split": 1,
                      "fix_rounds_history": [{"round": 1}, {"round": 2}],
                      "test_green": False, "test_line": "2 failed of 9"})
    assert b.escalate_implementer(cid) is True
    assert seen["sent"] == [cid]
    assert b.recall_goal(cid)["escalated"] is True
