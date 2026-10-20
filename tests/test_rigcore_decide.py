"""`rigcore.decide` owns the owner's decisions (step 16): the auto-merge pass, the merge question, the card buttons, the panel's
review files. Imported directly, not through `bridge.py`; the last test pins that the bridge still reaches the same objects.
Every path to a merge still goes through `merge.policy.merge_allowed`, and `decide` is the only module above `merge` that calls it."""
import os
import sys
import time

import conftest  # noqa: F401
from rigcore import decide


def test_the_merge_question_key_is_the_head_plus_the_state_of_the_gate(monkeypatch):
    monkeypatch.setattr(decide._passfacts, "cached_head", lambda project, branch: "abc1234")
    monkeypatch.setattr(decide._policy, "merge_allowed", lambda cid: (True, ""))
    assert decide.merge_ask_key("cid", ["p1"], "task/x") == "abc1234:ok"
    monkeypatch.setattr(decide._policy, "merge_allowed", lambda cid: (False, "red"))
    assert decide.merge_ask_key("cid", ["p1"], "task/x") == "abc1234:no"
    assert decide.merge_ask_key("cid", [], "task/x") == "?:no"


def test_the_key_reads_the_head_from_the_project_when_the_pass_cache_has_none(monkeypatch):
    monkeypatch.setattr(decide._passfacts, "cached_head", lambda project, branch: None)
    monkeypatch.setattr(decide._policy, "merge_allowed", lambda cid: (True, ""))
    asked = []
    monkeypatch.setattr(decide._canvas, "oh_post", lambda path, body: asked.append(body["command"]) or {"stdout": "def5678\n"})
    assert decide.merge_ask_key("cid", ["p1"], "task/x") == "def5678:ok"
    assert "rev-parse --short task/x" in asked[0]


def test_a_row_is_read_for_its_head_unless_scheduled_and_not_due_or_gated_shut():
    now = time.time()
    assert decide._automerge_needs_head({}) is True
    assert decide._automerge_needs_head({"merge_ok": False}) is False
    assert decide._automerge_needs_head({"automerge_at": now + 600, "automerge_key": "k"}) is False
    assert decide._automerge_needs_head({"automerge_at": now - 5, "automerge_key": "k"}) is True
    assert decide._automerge_needs_head({"automerge_at": now + 600, "automerge_stopped": True, "merge_ok": False}) is False


def test_every_button_that_keeps_a_preview_is_a_button_a_card_can_have():
    assert set(decide.CARD_KEEP) <= set(decide.CARD_ACTIONS)
    assert decide.CARD_KEEP["merge"] is True and decide.CARD_KEEP["park"] is False
    assert decide.AUTOMERGE_PASS_BUDGET > 0 and decide.RERAISE_MERGE_AFTER_S > 0


def _quiet_card_act(monkeypatch, row):
    resolved, outcomes = [], []
    monkeypatch.setattr(decide._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(decide._records, "card_record_outcome", lambda *a: outcomes.append(a))
    monkeypatch.setattr(decide._cards, "card_resolved", lambda *a: resolved.append(a))
    monkeypatch.setattr(decide._notify, "card_note", lambda cid, text, kb=None: True)
    return resolved, outcomes


def test_an_unknown_card_action_is_refused_and_recorded(monkeypatch):
    resolved, outcomes = _quiet_card_act(monkeypatch, {})
    state, text = decide.card_act("cid", "no-such-action", source="panel")
    assert state == "refused" and "no-such-action" in text
    assert resolved == [] and outcomes and outcomes[0][1:3] == ("no-such-action", "refused")


def test_parking_a_task_with_no_branch_is_refused_but_the_card_is_still_answered(monkeypatch):
    resolved, outcomes = _quiet_card_act(monkeypatch, {})
    state, _text = decide.card_act("cid", "park", source="telegram", message_id=5)
    assert state == "refused"
    assert resolved == [("cid", "park", False, 5)]


def test_the_review_wait_backs_off_per_file():
    decide._REVIEW_WAIT.clear("a.json")
    assert decide._REVIEW_WAIT.due("a.json") is True
    decide._REVIEW_WAIT.miss("a.json", "tree not ready")
    assert decide._REVIEW_WAIT.due("a.json") is False
    decide._REVIEW_WAIT.clear("a.json")
    assert decide._REVIEW_WAIT.due("a.json") is True


def test_take_reviews_with_no_review_directory_does_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(decide._config, "REVIEW_DIR", str(tmp_path / "absent"))
    assert not os.path.isdir(decide._config.REVIEW_DIR)
    assert decide.take_reviews() == 0


def test_the_bridge_reaches_the_same_objects(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    owner = sys.modules["rigcore.decide"]                              # the load re-imports the package
    for name in ("take_reviews", "card_act", "card_merge", "auto_merge_pass", "ask_merge", "maybe_offer_merge", "merge_unblock",
                 "merge_ask_key", "maybe_reraise_merge_card"):
        assert getattr(module, name) is getattr(owner, name), name
    assert module._REVIEW_WAIT is owner._REVIEW_WAIT and module.CARD_KEEP is owner.CARD_KEEP
    module._automerge_cursor = 7                                       # a test that sets it on the bridge reaches the owner
    assert owner._automerge_cursor == 7
