"""A record superseded on its branch keeps no reviewer, and a reviewer never holds the merge as `working` (rig-review-2026-10-24).

efi-a11y-aria-on-wrapper-div-s2: three goal records on ONE branch - 258b48ae, 45ef214d (weak ok, second review asked on aff30e2) and 549ef54e
(created 13:03, strong ok on f36d053). At 19:28 the rig started reviewer def453d8 for 45ef214d, and the panel's merge of 549ef54e was refused "a room
is working on this task" because of it. `gate.tree.superseded_review_why` is the one reading of "this review is moot"; the review door
(`review.start.drop_review_if_subject_over`), the second review and the running-reviewer watch (`gate.tree.fail_closed_child`) ask it, and
`panel.working.KIND_LAND` keeps the merge for the rooms that can still change the branch. Tier 1: git and the canvas are stubbed.
"""
import importlib

import pytest

import conftest  # noqa: F401
from test_panel_no_actions_while_a_room_works_2026_10_15 import _page
from rigcore.panel import working as wk

BRANCH = "task/components-vue-edit-form-efi-a11y-aria-on-wrapper-div-258b48ae"
FIRST, OLD, NEW, REVIEWER = ("258b48ae-2c3f-4719-a330-3fc5dadb4f3d", "45ef214d-02b7-4331-9615-210108a2c84d", "549ef54e-80e0-4420-a057-3fc4bda0d87e",
                             "def453d8-dfdc-43cf-b971-a37a239b6953")
DE3, AFF, F36 = "de350cdfa6805ac3286135b7e6ff2d4327850ea9", "aff30e28211c1b44bc5f8d3748f882f60fe58c60", "f36d053ac663779a7e449263db77d7d215c21573"
ANCESTRY = {(DE3, F36), (AFF, F36), (DE3, AFF)}


def _base(created, **extra):
    return dict({"objective": "x", "projects": ["components/vue-edit-form"], "branch": BRANCH, "task": "efi-a11y-aria-on-wrapper-div-s2",
                 "created": created, "outcome": "done"}, **extra)


@pytest.fixture
def rig(bridge, monkeypatch):
    """The three records as they stood at 19:28 (45ef214d's weak approval of aff30e2 with its second review pending), the reviewer it got,
    and git answering ancestry on the branch."""
    m = bridge.module
    m.save_goal(FIRST, _base("2026-10-24T01:27:32.524386Z", review_ok=False, review_strength="weak", review_second="done",
                             review_second_head=DE3, test_head=DE3, handed_over=OLD))
    m.save_goal(OLD, _base("2026-10-24T09:13:57.985716Z", review_ok=True, review_strength="weak", review_ok_head=AFF, review_second="pending",
                           review_second_head=AFF, review_second_since=1.0, review_second_tried_at=1.0, review_rounds=4, inherit_of=FIRST))
    m.save_goal(NEW, _base("2026-10-24T13:03:37.829877Z", review_ok=True, review_strength="strong", review_ok_head=F36, merge_ok=True, review_rounds=1))
    m.save_goal(REVIEWER, {"review_of": OLD, "branch": BRANCH, "created": "2026-10-24T19:28:03.003521Z", "review_read_head": F36})
    tree = importlib.import_module("rigcore.gate.tree")
    asked = []

    def contains(project, older, newer):
        asked.append((project, older, newer))
        return True if older == newer or (older, newer) in ANCESTRY else False
    monkeypatch.setattr(tree._git, "head_contains", contains)
    return m, tree, asked


def test_the_older_records_of_the_branch_are_superseded_by_the_strong_approval_and_the_newest_is_not(rig):
    m, tree, asked = rig
    why = tree.superseded_review_why(OLD)
    assert NEW[:8] in why and F36[:12] in why and asked[-1] == ("components/vue-edit-form", AFF, F36)
    assert NEW[:8] in tree.superseded_review_why(FIRST)
    assert tree.superseded_review_why(NEW) == "", "the record holding the strong approval is the one that merges"
    assert tree.superseded_review_why(REVIEWER) == "", "a reviewer's own record is never judged"


def test_only_a_newer_strong_approval_of_the_same_or_a_later_head_supersedes(rig, monkeypatch):
    m, tree, _asked = rig
    old = m.recall_goal(OLD)
    for change in ({"review_strength": "weak"}, {"review_ok": False}, {"branch": "task/another"}, {"created": "2026-10-24T09:00:00Z"},
                   {"review_ok_head": "0" * 40}):
        goals = {OLD: old, NEW: dict(m.recall_goal(NEW), **change)}
        assert tree.superseded_review_why(OLD, old, goals) == "", change
    monkeypatch.setattr(tree._git, "head_contains", lambda project, older, newer: None)
    assert tree.superseded_review_why(OLD) == "", "git not answering is no reason to drop a review"
    assert tree.superseded_review_why(OLD, dict(old, created="")) == "", "no creation time: not judged"


def test_no_reviewer_is_started_for_the_superseded_record(rig, monkeypatch):
    m, tree, _asked = rig
    start = importlib.import_module("rigcore.review.start")
    assert NEW[:8] in start.drop_review_if_subject_over(OLD)
    monkeypatch.setattr(start._dispatch, "start_conversation", lambda *a, **k: pytest.fail("no conversation may be created"))
    assert start.start_reviewer(OLD, ["components/vue-edit-form"], BRANCH) is None
    assert start.drop_review_if_subject_over(NEW) == "", "the newest record is reviewed as before"


def test_its_pending_second_review_asks_nobody_and_never_becomes_the_owners_card(rig, monkeypatch):
    m, tree, _asked = rig
    start = importlib.import_module("rigcore.review.start")
    monkeypatch.setattr(start, "start_reviewer", lambda *a, **k: pytest.fail("no reviewer may be started"))
    monkeypatch.setattr(start._notify, "card_note", lambda *a, **k: pytest.fail("the owner is not told about a moot review"))
    now = 1e10                                                    # far past `SECOND_PENDING_MAX_S` since the ask: would be carded `none` if it were asked
    assert start.sweep_second_review(OLD, m.recall_goal(OLD), now) == 1
    row = m.recall_goal(OLD)
    assert row["review_second"] == "pending" and row["review_second_tried_at"] == now and "review_min_rating" not in row
    assert start.sweep_second_review(OLD, row, now + 10) == 0, "asked again only after the retry wait"
    assert start.second_review(OLD, row, now, retry=True) is None


def test_its_running_reviewer_is_ended_quietly_and_may_not_be_resumed(rig, monkeypatch):
    m, tree, _asked = rig
    stopped, notices = [], []
    monkeypatch.setattr(tree._canvas, "oh_get", lambda endpoint, **p: {"workspace": {"working_dir": ""}, "tags": {}})
    monkeypatch.setattr(tree._canvas, "stop_before_removal", lambda cid, wait_s=10.0, children=True, who="": stopped.append((cid, children)) or True)
    monkeypatch.setattr(tree._notify, "say_all", lambda text: pytest.fail("not an urgent notice: nothing failed"))
    monkeypatch.setattr(tree._notify, "say_conv", lambda cid, text, keyboard=None: pytest.fail("not an urgent notice: nothing failed"))
    monkeypatch.setattr(tree._notify, "room_notice", lambda cid, text, outcome, detail: notices.append((cid, text)))
    assert tree.fail_closed_child(REVIEWER, OLD) is True
    assert stopped == [(REVIEWER, False)] and notices and notices[0][0] == REVIEWER and REVIEWER[:8] in notices[0][1]
    assert m.recall_goal(REVIEWER).get("operator_stopped"), "nothing automatic wakes it"
    ok, why = tree.room_may_run(REVIEWER, m.recall_goal(REVIEWER))
    assert ok is False and NEW[:8] in why


def test_a_reviewer_does_not_hold_the_merge_a_room_that_can_change_the_branch_does():
    reviewer = {"cid": REVIEWER, "project": "demo", "task": "", "review_of": "aaaaaaaa", "status": "running"}
    parent = {"cid": "aaaaaaaa", "project": "demo", "task": "demo-1", "status": "finished"}
    rows = [parent, reviewer]
    assert wk.task_working(rows, "demo", "demo-1") and not wk.task_working(rows, "demo", "demo-1", writers_only=True)
    working, writing = wk.task_working(rows, "demo", "demo-1"), wk.task_working(rows, "demo", "demo-1", writers_only=True)
    assert wk.working_refusal("/api/decide", "merge", working, writing) == "", "the merge of 549ef54e"
    assert wk.working_refusal("/api/decide", "fix", working, writing) == wk.WORKING_WHY, "what changes the work still waits for the reviewer"
    assert wk.working_refusal("/api/decide", "merge", True) == wk.WORKING_WHY, "a caller that does not say who works: as before"
    task_room = dict(parent, status="running")
    assert wk.working_refusal("/api/decide", "merge", True, wk.task_working([task_room], "demo", "demo-1", writers_only=True)) == wk.WORKING_WHY
    assert wk.working_action_kind("/api/decide", "merge") == wk.KIND_LAND and wk.working_key_off("merge", True, False) is None


def test_the_task_page_offers_the_merge_while_only_a_reviewer_reads_the_branch():
    rooms = [{"cid": "aaaaaaaa-1111", "project": "demo", "task": "demo-1", "status": "finished"},
             {"cid": REVIEWER, "project": "demo", "task": "demo-1", "status": "running", "review_of": "aaaaaaaa-1111"}]
    out = _page(rooms, card={"actions": ["merge", "fix"]})
    assert out["working"] is True
    assert out["review"]["decide"]["merge"]["off"] != "working" and out["review"]["decide"]["fix"] == {"on": False, "off": "working"}
    assert "merge" not in out["review"]["card"]["off"] and out["review"]["card"]["off"]["fix"] == "working"
