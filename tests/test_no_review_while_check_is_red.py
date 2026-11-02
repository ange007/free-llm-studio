"""rig-review-2026-10-13: no LLM review round while the task's own check is red at the current head.

16 of 135 rounds ran red; 1e1a45d4 had ten in six hours. `review_refused` is the one door every caller of
`start_reviewer` passes, so the rule lives there (`gate.check.red_at_head`).
"""
import conftest  # noqa: F401

HEAD = "aaaa1111"


def _row(**kw):
    row = {"check_cmd": "npm test", "check_green": False, "check_head": HEAD, "check_line": "2 failed",
           "branch": "task/x", "projects": ["demo"]}
    row.update(kw)
    return row


def test_red_at_head_only_for_a_declared_check_measured_red_on_this_head(bridge):
    import rigcore.gate.check as C
    assert "2 failed" in C.red_at_head(_row(), HEAD)
    assert C.red_at_head(_row(check_green=True), HEAD) == ""
    assert C.red_at_head(_row(check_cmd=""), HEAD) == "", "no check: review starts"
    assert C.red_at_head(_row(), "bbbb2222") == "", "red measured on an older head says nothing about this one"
    assert C.red_at_head(_row(check_green=None), HEAD) == "", "unmeasured is not red"
    assert C.red_at_head(_row(check_expect=C.EXPECT_RUNS), HEAD) == "", "stage 0: red on purpose"
    assert C.red_at_head(_row(), "") == ""


def test_review_refused_names_the_red_check_and_start_reviewer_creates_nothing(bridge, monkeypatch):
    import rigcore.review.start as start
    row = _row()
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(start._git, "branch_is_empty", lambda cid, apps, branch, **k: False)
    monkeypatch.setattr(start._git, "branch_head", lambda cid, project: HEAD)
    monkeypatch.setattr(start, "reviewers_of", lambda cid, branch: [])
    assert "червона" in start.review_refused("cid")

    def boom(*a, **k):
        raise AssertionError("no reviewer may be started over a red check")
    monkeypatch.setattr(start._dispatch, "start_conversation", boom)
    monkeypatch.setattr(start._independence, "pick_for_task", boom)
    assert start.start_reviewer("cid", ["demo"], "task/x", "t") is None
    row["check_green"] = True
    assert start.review_refused("cid") == ""
    row.pop("check_cmd")
    row["check_green"] = False
    assert start.review_refused("cid") == ""


def test_three_red_heads_since_the_last_round_let_a_reviewer_look_anyway():
    from rigcore.gate import check as ck
    base = {"check_cmd": "x", "check_green": False, "check_head": "h4", "review_rounds_history": [{"at": 1000.0}]}
    hist = [{"at": "2026-10-13T00:0%d:00" % i, "head": "h%d" % i, "green": False} for i in (1, 2)]
    assert ck.red_at_head(dict(base, check_history=hist), "h4")          # two red heads: still no review
    hist.append({"at": "2026-10-13T00:03:00", "head": "h3", "green": False})
    assert ck.red_at_head(dict(base, check_history=hist), "h4") == ""    # three: the check or the room is stuck - a reader looks
    old = dict(base, review_rounds_history=[{"at": 9.9e9}], check_history=hist)
    assert ck.red_at_head(old, "h4")                                      # red heads before the last round do not count
