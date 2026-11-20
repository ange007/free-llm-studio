"""rig-review-2026-10-04: the three rules of a reviewer room's life (`rigcore.review.lifecycle`).

* The title comes from the task id, never from the canvas conversation title or a message: reviewer 771df0f5 was named
  after a whole fix block.
* A review of a head that already has a verdict is not run again (262ab040 was judged twice on head 528f215): the verdict
  stands and `review_refused` says so, for every caller of `start_reviewer`, the heir's too (`review_head` is carried).
* The watchdog treats `stuck` like `error`/`idle`: after the nudge it retires the room, releases the parent's `review_cid`
  lock, marks the lane used and retries the review ONCE per round on another lane (f2f056fd, 771df0f5: stuck for hours,
  the parent refused every new reviewer).
"""
import conftest  # noqa: F401
import pytest

FIX_BLOCK = ("--- Рев'ю подивилось цю гілку й просить правок. Це не нова задача - те саме, плюс: "
             "🔎 **РЕВ'Ю ГІЛКИ** `task/vicus-e2e-60-771df0f5`")


# ----------------------------------------------------------------------------------------- the title
def test_the_title_is_the_task_id(bridge):
    import rigcore.review.lifecycle as L
    assert L.room_title("771df0f5-aaaa", {"task": "vicus-e2e-60", "title": FIX_BLOCK}) == "рев'ю: vicus-e2e-60"


def test_a_value_that_is_not_a_plain_id_falls_back_to_the_branch_then_to_the_cid(bridge):
    import rigcore.review.lifecycle as L
    assert L.room_title("771df0f5-aaaa", {"task": FIX_BLOCK, "branch": "task/vicus-e2e-60-771df0f5"}) \
        == "рев'ю: vicus-e2e-60"
    assert L.room_title("771df0f5-aaaa", {"title": FIX_BLOCK}) == "рев'ю: 771df0f5"
    assert L.room_title("771df0f5-aaaa", {"task": "---"}, "not-a-task-branch") == "рев'ю: 771df0f5"


def test_start_reviewer_names_the_room_after_the_task_whatever_title_the_caller_passes(bridge, monkeypatch):
    import rigcore.review.start as start
    made = {}
    monkeypatch.setattr(start, "review_refused", lambda *a, **k: "")
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: {"task": "vicus-e2e-60", "branch": "task/x"})
    monkeypatch.setattr(start._records, "save_goal", lambda cid, row: None)
    monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **k: {
        "lane": "review", "reason": "independent", "author_model": "m", "author_source": "spend"})
    monkeypatch.setattr(start._git, "ensure_task_tree", lambda *a: (True, ""))
    monkeypatch.setattr(start._git, "task_home", lambda cid, row=None: "")
    monkeypatch.setattr(start._revtree, "ensure",
                        lambda cid, projects, branch: ("/workspace/.worktrees/rev-771df0f5/x", ""))
    monkeypatch.setattr(start._git, "base_branch_name", lambda p: "master")
    monkeypatch.setattr(start._static, "_bundle_task_file_text", lambda cid, projects: "")
    monkeypatch.setattr(start._brief, "build", lambda *a, **k: "BRIEF")
    monkeypatch.setattr(start._dispatch, "start_conversation",
                        lambda brief, **kw: made.update(kw) or {"id": "r1", "rig_lane": "review"})
    monkeypatch.setattr(start._canvas, "oh_get", lambda *a, **k: {})
    assert start.start_reviewer("771df0f5-aaaa", [], "task/x", FIX_BLOCK) == "r1"
    assert made["title"] == "рев'ю: vicus-e2e-60"


# ----------------------------------------------------------------------------------------- the same head
def test_a_head_that_already_has_a_verdict_is_not_reviewed_again(bridge):
    import rigcore.review.lifecycle as L
    row = {"review_rounds": 1, "review_head": "528f215aaaa", "review_verdict": "changes"}
    said = L.unchanged_head(row, "528f215aaaa")
    assert "528f215a" in said and "changes" in said
    assert L.unchanged_head(row, "ffff0000") == "", "a moved head is new work"
    assert L.unchanged_head(dict(row, review_rounds=0), "528f215aaaa") == "", "no verdict yet: nothing to reuse"
    assert L.unchanged_head({"review_rounds": 1, "review_ok_head": "abc123def"}, "abc123def") != ""
    assert L.unchanged_head(row, "") == ""


def test_review_refused_says_the_verdict_stands_and_start_reviewer_creates_nothing(bridge, monkeypatch):
    import rigcore.review.start as start
    row = {"review_rounds": 1, "review_head": "528f215aaaa", "review_verdict": "changes", "branch": "task/x",
           "projects": ["demo"]}
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(start._git, "branch_is_empty", lambda cid, apps, branch, **k: False)
    monkeypatch.setattr(start._git, "branch_head", lambda cid, project: "528f215aaaa")
    monkeypatch.setattr(start, "reviewers_of", lambda cid, branch: [])
    assert "тій самій голові" in start.review_refused("cid")

    def boom(*a, **k):
        raise AssertionError("no reviewer may be created for a head that has a verdict")
    monkeypatch.setattr(start._dispatch, "start_conversation", boom)
    monkeypatch.setattr(start._independence, "pick_for_task", boom)
    assert start.start_reviewer("cid", ["demo"], "task/x", "t") is None
    monkeypatch.setattr(start._git, "branch_head", lambda cid, project: "new-head")
    assert start.review_refused("cid") == ""


# ----------------------------------------------------------------------------------------- the watchdog
@pytest.fixture
def dog(bridge, monkeypatch):
    import rigcore.review.start as start
    import rigcore.review.watch as watch
    import rigcore.review.watchdog as watchdog
    b = bridge.module
    seen = {"retired": [], "started": [], "notes": [], "nudges": [], "status": "stuck"}
    bridge.router.routes["oh_get:/conversations/rev-1"] = lambda **kw: {"execution_status": seen["status"]}
    monkeypatch.setattr(watch, "retire_reviewer", lambda rcid: seen["retired"].append(rcid) or True)
    monkeypatch.setattr(start, "start_reviewer",
                        lambda cid, projects, branch, title=None: seen["started"].append((cid, branch)) or "rev-2")
    monkeypatch.setattr(watchdog._notify, "card_note", lambda cid, text, keyboard=None: seen["notes"].append(text))
    monkeypatch.setattr(watchdog._canvas, "send_message", lambda cid, text: seen["nudges"].append(cid))
    b.save_goal("parent", {"branch": "task/x", "projects": ["demo"], "review_cid": "rev-1", "review_rounds": 1,
                           "review_models": ["review-static"]})
    b.save_goal("rev-1", {"review_of": "parent", "review_lane": "review", "branch": "task/x"})

    def age(cid="rev-1"):
        row = b.recall_goal(cid)
        row["reviewer_stuck_since"] = row["reviewer_stuck_since"] - (watchdog._config.REVIEWER_STUCK_GRACE_MINUTES + 1) * 60
        b.save_goal(cid, row)
    return watchdog, b, seen, age


def test_a_stuck_reviewer_is_nudged_once_then_retired_unlinked_and_retried_on_another_lane(dog):
    watchdog, b, seen, age = dog
    assert watchdog.reviewer_watchdog() == 0                     # first sight: the clock starts, as for `error`
    assert b.recall_goal("rev-1")["reviewer_stuck_since"]
    age()
    assert watchdog.reviewer_watchdog() == 1 and seen["nudges"] == ["rev-1"] and seen["retired"] == []
    age()
    assert watchdog.reviewer_watchdog() == 1
    assert seen["retired"] == ["rev-1"], "retired"
    parent = b.recall_goal("parent")
    assert parent["review_cid"] == "rev-2", "the lock moved to the retry, it is not left on the dead room"
    assert parent["review_models"] == ["review-static", "review"], "the stuck lane is marked used"
    assert seen["started"] == [("parent", "task/x")] and any("rev-2"[:8] in n for n in seen["notes"])


def test_the_retry_is_once_per_review_round(dog):
    watchdog, b, seen, age = dog
    row = b.recall_goal("rev-1")
    row["reviewer_stuck_since"] = 1.0
    row["reviewer_retried"] = 1.0
    b.save_goal("rev-1", row)
    parent = b.recall_goal("parent")
    parent["reviewer_retry_round"] = 1                           # this round already had its retry
    b.save_goal("parent", parent)
    assert watchdog.reviewer_watchdog() == 1
    assert seen["retired"] == ["rev-1"] and seen["started"] == []
    assert "review_cid" not in b.recall_goal("parent"), "the lock is released even when no retry is allowed"
    assert any("ще раз" in n for n in seen["notes"]), "the card tells the owner what to press"


def test_a_reviewer_that_moves_again_is_left_alone(dog):
    watchdog, b, seen, age = dog
    watchdog.reviewer_watchdog()
    seen["status"] = "running"
    assert watchdog.reviewer_watchdog() == 0
    assert "reviewer_stuck_since" not in b.recall_goal("rev-1") and seen["retired"] == []


def test_a_reviewer_waiting_for_confirmation_goes_through_auto_confirm(dog, monkeypatch):
    """d6005d4e (2026-10-17): a reviewer is not in the bridge's per-room loop, so its prompt never reached auto_confirm
    and it held the project's one place for 3 h. The watchdog answers it by the same rule, and never retires it for it."""
    watchdog, b, seen, age = dog
    asked = []
    seen["status"] = "waiting_for_confirmation"
    monkeypatch.setattr(watchdog._canvas, "auto_confirm", lambda cid, evs=None: asked.append(cid) or "refused after 15 min")
    assert watchdog.reviewer_watchdog() == 1 and asked == ["rev-1"]
    monkeypatch.setattr(watchdog._canvas, "auto_confirm", lambda cid, evs=None: "")
    assert watchdog.reviewer_watchdog() == 0, "not yet due: the owner's for now"
    assert seen["retired"] == [] and seen["nudges"] == [] and "reviewer_stuck_since" not in b.recall_goal("rev-1")


def test_an_heir_with_no_verdict_of_its_own_gets_its_own_review_round(bridge):
    """2026-11-20, room 9f67880b: a fix round's heir left the head where its parent's `changes` verdict judged it; the gate asked for a new review and
    `unchanged_head` refused it for 22 h because `review_head` was copied into the heir's record while the verdict was not."""
    import rigcore.review.lifecycle as L
    heir = {"review_rounds": 1, "review_head": "bfc29ce6971c", "inherit_of": "cc56172c-0000"}
    assert L.unchanged_head(heir, "bfc29ce6971c") == ""
    assert L.unchanged_head(dict(heir, review_verdict="changes"), "bfc29ce6971c") != "", "an heir that holds a verdict is still not reviewed twice on one head"
    assert L.unchanged_head({"review_rounds": 1, "review_head": "bfc29ce6971c"}, "bfc29ce6971c") != "", "a room with no parent: as before"


def test_a_round_that_ended_with_no_verdict_does_not_cover_the_head(bridge):
    """2026-11-20, room 9f67880b: reviewer 1667c91a hit its step limit (80) with no verdict; the landing asked for a retry on another lane and
    `review_refused` answered "same head as the last verdict, the previous one stands (no_verdict)" - a void round covered the head, nobody read it."""
    import rigcore.review.lifecycle as L
    row = {"review_rounds": 1, "review_head": "bfc29ce6971c", "review_last_head": "bfc29ce6971c", "review_verdict": "no_verdict"}
    assert L.unchanged_head(row, "bfc29ce6971c") == ""
    assert L.unchanged_head(dict(row, review_verdict="changes"), "bfc29ce6971c") != "", "a real verdict still covers its head"
    assert L.unchanged_head(dict(row, review_ok=True), "bfc29ce6971c") != "", "an approval too"
