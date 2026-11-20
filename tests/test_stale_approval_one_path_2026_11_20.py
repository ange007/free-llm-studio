"""An approval that went stale because the head moved is the rig's to re-request, never an owner card (owner 2026-11-20, room f59dbf19).

The reviewer approved head A; the rig applied the reviewer's own patch (head B) and `drop_stale_approval` dropped the approval; a regression
check then reset the branch back to A. Nothing restored the approval, and the gate said `needs_review` + "nobody asked for changes" - an owner card.
Now ONE function keeps the approval bound to its head both ways (`review.landing.drop_stale_approval`), and a dropped approval on a moved head
carries the same code (`review_stale`) as a bound stale one, in the gate and in `common.refusal.refusal_gate`.
"""
import pytest

import conftest  # noqa: F401
import rigcore.common.mergecode as mc
import rigcore.merge.policy as policy
import rigcore.review.landing as landing
from rigcore.common import refusal

A, B = "a" * 40, "b" * 40


def _row(**kw):
    row = {"review_ok": False, "review_ok_dropped": A, "review_verdict": "ok", "review_rounds": 1}
    row.update(kw)
    return row


@pytest.fixture
def store(monkeypatch):
    """One goal record in memory, `update_goal` applying its fn to it, the branch head the test sets."""
    box = {"row": _row(), "head": A}
    monkeypatch.setattr(landing._records, "recall_goal", lambda cid: dict(box["row"]))
    monkeypatch.setattr(landing._records, "row_projects", lambda r: [])

    def update(cid, fn):
        box["row"] = fn(dict(box["row"]))
    monkeypatch.setattr(landing._records, "update_goal", update)

    def head(cid, project=None, **kw):
        if isinstance(box["head"], Exception):
            raise box["head"]
        return box["head"]
    monkeypatch.setattr(landing._git, "branch_head", head)
    monkeypatch.setattr(landing._common, "log", lambda *a, **k: None)
    return box


# ---- restore
def test_a_dropped_approval_comes_back_when_the_branch_is_back_on_its_head(store):
    assert landing.drop_stale_approval("c1") is True
    row = store["row"]
    assert row["review_ok"] is True and row["review_ok_head"] == A and "review_ok_dropped" not in row
    assert landing.drop_stale_approval("c1") is False, "bound and on its head: nothing to do"


@pytest.mark.parametrize("change", [{"head": B}, {"head": ""}, {"head": RuntimeError("no git")}, {"row": {"review_overruled": True}},
                                    {"row": {"review_verdict": "changes"}}, {"row": {"review_verdict": "diagnosis"}}, {"row": {"review_verdict": "none"}}])
def test_no_restore_when_the_head_differs_is_unreadable_or_the_verdict_or_owner_says_otherwise(store, change):
    store["head"] = change.get("head", A)
    store["row"].update(change.get("row", {}))
    before = dict(store["row"])
    assert landing.drop_stale_approval("c1") is False
    assert store["row"] == before


def test_the_restore_rechecks_the_record_under_the_update(store, monkeypatch):
    def update(cid, fn):
        racing = dict(store["row"], review_ok_dropped=B)           # another writer changed it between the read and the lock
        store["row"] = fn(racing)
    monkeypatch.setattr(landing._records, "update_goal", update)
    assert landing.drop_stale_approval("c1") is False
    assert store["row"]["review_ok"] is False


def test_a_bound_approval_on_a_moved_head_is_still_dropped(store):
    store["row"] = {"review_ok": True, "review_ok_head": A, "review_verdict": "ok"}
    store["head"] = B
    assert landing.drop_stale_approval("c1") is True
    assert store["row"]["review_ok"] is False and store["row"]["review_ok_dropped"] == A


# ---- the gate
def _gate(monkeypatch, row, head):
    monkeypatch.setattr(policy._records, "recall_goal", lambda cid: row)
    monkeypatch.setattr(policy._records, "row_projects", lambda r: [])
    monkeypatch.setattr(policy._git, "branch_head", lambda cid, project=None, **kw: head)
    allowed, why = policy._gate_answer("c1")
    return allowed, why, mc.gate_code(allowed, why)


def test_a_dropped_approval_on_a_moved_head_is_review_stale_not_needs_review(monkeypatch):
    allowed, why, code = _gate(monkeypatch, _row(), B)
    assert allowed is False and code == mc.REVIEW_STALE and str(why)
    assert policy.review_approval_stale("c1", _row()).code == mc.REVIEW_STALE


def test_a_dropped_approval_on_its_own_head_or_with_changes_asked_keeps_the_old_answer(monkeypatch):
    assert _gate(monkeypatch, _row(), A)[2] == mc.NEEDS_REVIEW
    assert _gate(monkeypatch, _row(review_verdict="changes"), B)[2] == mc.NEEDS_REVIEW
    assert _gate(monkeypatch, _row(review_overruled=True), B)[2] == mc.NEEDS_REVIEW


# ---- the refusal kind
def test_refusal_gate_calls_a_dropped_approval_on_a_moved_head_review_stale():
    row = _row(merge_ok=False, merge_code="needs_review")        # published before the fix
    assert refusal.refusal_gate(row, head=B) == "review_stale"
    assert refusal.refusal_gate(row, head=A) == "merge_refused_other"
    assert refusal.refusal_gate(row, head="") == "merge_refused_other", "an unknown head changes nothing"
    assert refusal.refusal_gate(dict(row, review_overruled=True), head=B) == "merge_refused_other"
    assert refusal.refusal_gate(dict(row, review_verdict="changes"), head=B) == "merge_refused_other"


def test_an_unrelated_needs_review_record_is_still_the_owners():
    row = {"review_ok": False, "review_verdict": "ok", "merge_ok": False, "merge_code": "needs_review"}
    assert refusal.refusal_gate(row, head=B) == "merge_refused_other"
