"""rig-review-2026-10-04-hygiene-and-review-share-one-fix-budget.

One counter, `auto_fix_rounds`, was spent by hygiene, pre-review blockers, a regression reset, a refused `done`, a
build-error hand-off and the review's own fix. 8 of 13 rooms never received a review fix round, and the lane ladder read
every hygiene note as a failure of the model. Now `auto_fix_rounds` counts REVIEW fix rounds only (capped by
`AUTO_FIX_ROUNDS_MAX`) and each other kind has a counter and a small cap of its own (`rigcore.common.fixbudget`). A
record written before the split is read, not rewritten: review rounds = 0 when no review fix round was ever sent (a
review fix leaves an entry in `fix_rounds_history`, the other kinds never did).
"""
import os
import re

import conftest

import rigcore.common.fixbudget as fb
import rigcore.handover as handover

MAX = 2          # AUTO_FIX_ROUNDS_MAX in the test environment


# ----------------------------------------------------------------------------------------- pure rules
def test_a_pre_split_record_with_no_review_fix_round_reads_as_zero_review_rounds():
    """0877cd56 / a8d917b9 / 50ab0d53 / d26bb8f8 / 030c6e08 / 6f0a390a: the counter was spent by hygiene."""
    row = {"auto_fix_rounds": 1}
    assert fb.review_rounds(row) == 0 and not fb.spent(row)
    assert fb.review_rounds({"auto_fix_rounds": 2}) == 0


def test_a_pre_split_record_counts_only_the_rounds_that_left_a_history_entry():
    """92ef9061: a hygiene round and one review round made 2, history holds the one review round."""
    row = {"auto_fix_rounds": 2, "fix_rounds_history": [{"round": 2, "lane": None, "model": "m"}]}
    assert fb.review_rounds(row) == 1 and not fb.spent(row)
    both = {"auto_fix_rounds": 2, "fix_rounds_history": [{"round": 1}, {"round": 2}]}
    assert fb.review_rounds(both) == 2 and fb.spent(both)


def test_a_split_record_is_read_as_it_is_and_its_side_counters_have_their_own_caps():
    row = {"auto_fix_rounds": 1, "rounds_split": 1, "hygiene_rounds": 2, "regression_rounds": 1}
    assert fb.review_rounds(row) == 1
    assert fb.spent(row, "hygiene") and not fb.spent(row, "regression") and not fb.spent(row, "build")
    assert not fb.spent(row), "two spent hygiene rounds say nothing about the review's budget"


def test_the_first_bump_migrates_then_counts_the_kind_it_was_asked_for():
    row = {"auto_fix_rounds": 1}                                   # pre-split: a hygiene round
    assert fb.bump(row, "hygiene") == 1
    assert row["auto_fix_rounds"] == 0 and row["rounds_split"] == 1 and row["hygiene_rounds"] == 1
    assert fb.bump(row) == 1 and fb.review_rounds(row) == 1
    assert fb.total(row) == 2, "`total` is the round index the snapshots use: every kind that went out"


def test_total_of_a_pre_split_record_is_the_old_shared_counter():
    assert fb.total({"auto_fix_rounds": 3}) == 3


def test_every_counter_key_is_carried_to_an_heir_and_so_is_the_head_a_verdict_covered():
    for key in fb.COUNTER_KEYS + ("review_head",):
        assert key in handover.CARRY_KEYS, key


def test_only_the_budget_module_writes_the_review_counter():
    """One source of truth: nobody assigns `auto_fix_rounds` by hand any more."""
    root = os.path.join(conftest.REPO_ROOT, "devtools-stacks")
    writers = []
    for base in ("rig-core/rigcore", "studio-bridge"):
        for folder, _dirs, files in os.walk(os.path.join(root, base)):
            for name in files:
                # taskrows.py copies a room row's value onto the card dict the page renders (`attach_fix_counters`): a display copy, not the
                # counter; it lived in review-server, which this scan never read, until review-server slim 1 moved it.
                if not name.endswith(".py") or name in ("fixbudget.py", "taskrows.py"):
                    continue
                with open(os.path.join(folder, name), encoding="utf-8") as fh:
                    for number, line in enumerate(fh, 1):
                        if re.search(r'\[.auto_fix_rounds.\]\s*=[^=]', line):
                            writers.append("%s:%d" % (name, number))
    assert writers == [], writers


# ----------------------------------------------------------------------------------------- the callers
def test_a_hygiene_round_spends_its_own_counter_and_the_review_fix_is_still_round_one_of_two(bridge):
    b = bridge.module
    b.project_policy = lambda projects: "auto-review"
    sent, notes = [], []
    b.deliver_review = lambda cid, branch, note, projects=None: sent.append(note) or True
    b.card_note = lambda cid, text: notes.append(text)
    b.base_branch_name = lambda project: "master"
    cid = "hygiene-then-review"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "hygiene_head": "h1"})
    assert b.hygiene_auto_fix(cid, b.recall_goal(cid), [{"kind": "root_file", "path": "PROJECT-MAP.md"}]) is True
    row = b.recall_goal(cid)
    assert row["hygiene_rounds"] == 1 and row.get("auto_fix_rounds", 0) == 0
    row["review_findings"] = [{"text": "real defect"}]
    b.save_goal(cid, row)
    assert b.auto_fix_round(cid) is True
    row = b.recall_goal(cid)
    assert row["auto_fix_rounds"] == 1 and row["hygiene_rounds"] == 1
    assert any("1/2" in n for n in notes if "автоматичний раунд" in n), notes


def test_hygiene_has_its_own_cap_and_does_not_touch_the_reviews(bridge):
    b = bridge.module
    b.project_policy = lambda projects: "auto-review"
    b.deliver_review = lambda cid, branch, note, projects=None: True
    b.card_note = lambda cid, text: None
    b.base_branch_name = lambda project: "master"
    cid = "hygiene-cap"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "rounds_split": 1, "hygiene_rounds": fb.SIDE_CAP})
    assert b.hygiene_auto_fix(cid, b.recall_goal(cid), [{"kind": "junk", "path": "core.1"}]) is False


def test_the_fix_goal_says_round_n_of_m_by_the_review_count_not_by_every_hand_off(bridge):
    b = bridge.module
    cid = "label"
    import rigcore.review.fixround as fixround
    fixround._check.task_block_for = lambda cid_, row: "TASK BLOCK"
    # two hygiene rounds and a regression reset went out first (`fix_goals` 3); the review's first fix is round 1
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "objective": "do it", "task_text": "do it",
                      "rounds_split": 1, "auto_fix_rounds": 1, "hygiene_rounds": 2, "regression_rounds": 1,
                      "fix_goals": 3})
    assert "Round 1 of 2" in fixround.fix_round_objective(cid, {"note": "x", "comments": []})
    # its second one (counted by `auto_fix_round` when it wrote the file) is round 2
    b.update_goal(cid, lambda row: row.update(auto_fix_rounds=2) or row)
    assert "Round 2 of 2" in fixround.fix_round_objective(cid, {"note": "x", "comments": []})


def test_a_regression_reset_and_a_prereview_hand_off_do_not_touch_the_review_counter():
    import rigcore.gate.rounds as R
    row = {"auto_fix_rounds": 1}
    fb.bump(row, "regression")
    fb.bump(row, "prereview")
    assert row["auto_fix_rounds"] == 0 and row["regression_rounds"] == 1 and row["prereview_rounds"] == 1
    assert hasattr(R, "round_regression_check") and hasattr(R, "pre_review_gate")


def test_the_panel_task_page_reads_the_review_count_from_the_goal_record():
    import rigcore.panel.taskpage as taskpage
    src = open(taskpage.__file__, encoding="utf-8").read()
    assert "_fixbudget.review_rounds(goal)" in src and "side_rounds" in src
