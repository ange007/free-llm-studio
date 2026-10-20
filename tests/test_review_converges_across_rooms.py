"""A task's review state belongs to the TASK, not to one room (measured 2026-10-10, 4 days of goal records on LXC 109: 72 records,
one merge; 28 rooms stopped at "рев'ю просило правки ... і схвалення не давало").

1. A ceiling-handover heir continues the task's record - fix-round budget, lane ladder and failures, review rounds and findings -
   as a clean-round heir already did. pie-js-24-s15: 96a5463c had spent 2 rounds and failed `plan` twice; its heir a00c4ef0 began at
   round 0 on `code`, and four heirs in a row got the same blockers without the ladder ever moving.
2. A NEW room of a task (a dispatch, on a fresh branch or the old one) reads the findings the review gave the task's last rejected
   room. pie-js-24-s18's 0255d9cf was rejected for exactly what 4c29a237 had been told ("cap 4096, the task says 8192",
   "no ResizeObserver").
3. After `MAX_REJECTED` rooms its own reviews rejected (heirs and fresh attempts alike, since the last approval and the owner's
   `cleared_on`) the dispatcher opens no more rooms on the task: s15 had 8, s18 4.
4. One landed verdict per head: three reviewers of a1f3492c landed rounds 3, 4 and 5 on one head within seven minutes.
"""
import conftest  # noqa: F401 - puts rigcore on the path
from rigcore.common import parked
import rigcore.common.handover_note as note
from rigcore.review import lifecycle

from test_owner_turn_not_another_room import FINDING, _handover

LATER = 4102444800.0          # 2100-01-01: a review round that landed after any `created` below


def _room(cid, created, verdict=None, findings=(), task="t-1", project="libs/x", **extra):
    row = {"_cid": cid, "task": task, "project": project, "created": created, "review_findings": list(findings)}
    if verdict:
        row.update(review_verdict=verdict, review_rounds_history=[{"round": 1, "at": LATER, "verdict": verdict}])
    row.update(extra)
    return row


def test_a_tasks_rooms_are_its_own_heirs_and_attempts_oldest_first_and_never_a_reviewer():
    rows = [_room("c", "2026-10-09T00:00:00Z"), _room("a", "2026-10-07T00:00:00Z"), _room("b", "2026-10-08T00:00:00Z"),
            _room("r", "2026-10-08T00:00:00Z", review_of="a"), _room("o", "2026-10-08T00:00:00Z", task="other"),
            _room("p", "2026-10-08T00:00:00Z", project="vicus")]
    assert [r["_cid"] for r in parked.task_rooms(rows, "libs/x", "t-1")] == ["a", "b", "c"]


def test_the_third_room_its_own_review_rejected_holds_the_task_for_the_owner():
    rows = [_room("a", "2026-10-06T00:00:00Z", "changes", [FINDING]),
            _room("b", "2026-10-07T00:00:00Z", "diagnosis", [FINDING]),
            _room("c", "2026-10-08T00:00:00Z")]                                  # no review of its own yet
    assert parked.rejected_hold(rows, "libs/x", "t-1") is None, "two rejections"
    rows.append(_room("d", "2026-10-09T00:00:00Z", "changes", [FINDING]))
    kind, why = parked.rejected_hold(rows, "libs/x", "t-1")
    assert kind == "rejected" and "3" in why and "a, b, d" in why
    assert parked.rejected_hold(rows, "libs/x", "t-1", since=parked._parks_epoch("2026-10-06T12:00:00")) is None, \
        "the owner's cleared_on: only rooms made after it count"
    assert parked.rejected_hold(rows, "vicus", "t-1") is None and parked.rejected_hold(rows, "libs/x", "t-2") is None


def test_an_approval_resets_the_count_and_carried_findings_are_not_a_rejection():
    rows = [_room(c, "2026-10-0%dT00:00:00Z" % (i + 1), "changes", [FINDING]) for i, c in enumerate("abc")]
    assert parked.rejected_hold(rows, "libs/x", "t-1")[0] == "rejected"
    rows.insert(2, _room("ok", "2026-10-02T12:00:00Z", "ok"))
    assert parked.rejected_hold(rows, "libs/x", "t-1") is None, "only c was rejected after the approval"
    carried = _room("h", "2026-10-09T00:00:00Z", review_findings=[FINDING],
                    review_rounds_history=[{"round": 1, "at": 1000.0}])          # an heir's carried, older round
    assert parked.rejected_by_review(carried) is False


def test_a_new_room_gets_the_findings_of_the_tasks_newest_rejected_room():
    old = dict(FINDING, what="cap the backing store at 4096")
    new = dict(FINDING, what="the task fixes the cap at 8192")
    rows = [_room("a", "2026-10-06T00:00:00Z", "changes", [old]), _room("b", "2026-10-07T00:00:00Z", "changes", [new]),
            _room("c", "2026-10-08T00:00:00Z")]
    found, source = parked.carried_findings(rows, "libs/x", "t-1")
    assert found == [new] and source["_cid"] == "b"
    rows.append(_room("d", "2026-10-09T00:00:00Z", "ok"))
    assert parked.carried_findings(rows, "libs/x", "t-1") == ([], None), "a later approval: nothing open"
    assert parked.carried_findings([], "libs/x", "t-1") == ([], None)


def test_the_brief_says_whether_the_findings_are_open_work_or_mistakes_not_to_repeat():
    same = note.attempt_sections([FINDING], "0255d9cf-xxxx", continued=True)
    fresh = note.attempt_sections([FINDING], "0255d9cf-xxxx", continued=False)
    assert "0255d9cf" in same and "fix these first" in same and "src/sticker-object.ts:41" in same
    assert "do not repeat" in fresh and FINDING["what"] in fresh
    assert note.attempt_sections([], "x") == ""


def test_a_verdict_on_a_head_another_verdict_already_judged_after_this_reviewer_started_is_not_a_round():
    parent = {"review_last_head": "h1", "review_rounds_history": [{"round": 3, "at": 2000.0}]}
    reviewer = {"review_read_head": "h1", "review_started": 1500.0}
    assert "h1" in lifecycle.duplicate_verdict(reviewer, parent)
    assert lifecycle.duplicate_verdict(dict(reviewer, review_read_head="h2"), parent) == "", "it read a newer head"
    assert lifecycle.duplicate_verdict(dict(reviewer, review_started=2500.0), parent) == "", "started after that landing"
    assert lifecycle.duplicate_verdict({"review_started": 1500.0}, parent) == "", "an older reviewer record: no head, no guess"
    assert lifecycle.duplicate_verdict(reviewer, {}) == ""


def test_a_ceiling_heir_continues_the_tasks_budget_ladder_and_review_record(tmp_path):
    spent = {"auto_fix_rounds": 2, "rounds_split": 1, "model_failures": {"plan": 2}, "model_attributed": 2,
             "model_ladder": {"own": "plan", "lanes": ["plan", "strong", "last-chance"]},
             "fix_rounds_history": [{"round": 1, "model": "plan"}, {"round": 2, "model": "plan"}],
             "review_rounds": 3, "review_findings": [FINDING],
             "review_rounds_history": [{"round": 3, "verdict": "changes", "findings": [FINDING], "at": 1000.0}]}
    module, cid, scratch, asked = _handover(tmp_path, [{"test_line": "Tests 9 failed"}], **spent)
    assert module.maybe_auto_handover(key="", cid=cid, chat_id=None, thread=None, status="running") == "heir-1"
    heir = module.recall_goal("heir-1")
    ladder_keys = ("model_failures", "model_attributed", "model_ladder", "ladder_state")
    for key, value in spent.items():
        if key in ladder_keys:
            assert key not in heir, "the ladder is the heir's own: empty - %s" % key
        else:
            assert heir.get(key) == value, key
    history = heir["ladder_history"]                          # the predecessor's ladder is kept as history, not added to the heir's count
    assert history["model_failures"] == {"plan": 2} and history["model_attributed"] == 2 and history["model_ladder"] == spent["model_ladder"]
    assert heir["inherit_of"] == cid and heir["objective"] == heir["task_block"] and heir["objective"]
    assert "src/sticker-object.ts:41" in asked[0], "the findings are still in the heir's first message"
    assert parked.has_own_review(heir) is False, "carried, not its own review"
