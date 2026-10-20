"""A reviewer started and not answered yet is waited for: no second one starts within REVIEW_RESTART_S."""
import rigcore.review.start as start


def test_a_pending_reviewer_blocks_a_second(monkeypatch):
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: {"review_started": 1000.0})
    assert start.pending_reviewer({"review_rounds_history": [{"at": 500.0}]}, ["r1"], now=1000.0 + 600)


def test_after_the_window_or_after_a_verdict_another_may_start(monkeypatch):
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: {"review_started": 1000.0})
    assert start.pending_reviewer({}, ["r1"], now=1000.0 + start.REVIEW_RESTART_S + 1) == ""
    assert start.pending_reviewer({"review_rounds_history": [{"at": 2000.0}]}, ["r1"], now=2100.0) == ""
