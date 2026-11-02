"""docs/research/2026-10-14-role-contracts.md, proposals 3 and 4.

P3: a finding about a file that is neither in the diff nor among the task's `files` never reaches the author (kontrl-e2e-61
rooms 66c898ba and e580220f were ordered to fix a base syntax error in a file they were forbidden to edit), and the
"filtered_all and lost" fallback no longer lets such a finding through.

P4: the arbiter and the repeat counter share one identity (`finding_hash`); a finding the arbiter dismissed stays dismissed for
the task even re-worded (1e1a45d4: dismissed in R17, re-raised in other words in R18); an `ok` on record is not withdrawn
without the arbiter.
"""
import conftest  # noqa: F401
import pytest

import importlib
import sys

import rigcore.review.anchors as anchors
import rigcore.review.brief as brief
import rigcore.review.lifecycle as lifecycle


class _Arbiter:
    """The arbiter module as the loaded bridge sees it (the `bridge` fixture reloads rigcore), looked up at call time. A worker whose last test
    purged rigcore (the old-package contexts of test_reviewer_independence do) holds none: it is imported then, not a KeyError."""
    def __getattr__(self, name):
        return getattr(sys.modules.get("rigcore.review.arbiter") or importlib.import_module("rigcore.review.arbiter"), name)


arbiter = _Arbiter()

FULL = """diff --git a/app/a.py b/app/a.py
--- a/app/a.py
+++ b/app/a.py
@@ -1,3 +1,30 @@
 x = 1
+y = 2
 z = 3
diff --git a/app/b.py b/app/b.py
--- /dev/null
+++ b/app/b.py
@@ -0,0 +1,5 @@
+a
+b
"""
BASE_FILE = "tests/Unit/Tariff/BenefitsFieldTest.php:96"
BASE_FINDING = {"severity": "blocker", "where": BASE_FILE, "what": "syntax error: unexpected token, the test file does not parse"}


def _stub(bridge, monkeypatch, head="ccccccc3"):
    import rigcore.review.static as S
    bridge.module.branch_head = lambda cid, project: head
    bridge.module.publish_merge_gate = lambda cid: None
    bridge.module.say_verdict = lambda *a, **k: None
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: True
    monkeypatch.setattr(S, "_branch_diff_and_files", lambda cid, project, branch, cap_chars=0, since=None, info=None: (FULL, []))
    monkeypatch.setattr(S, "build_review_bundle", lambda cid, prow, recheck=None: ("bundle", False))


def _row(**extra):
    row = {"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2", "task": "t1",
           "task_facts": {"task": "t1", "files": ["app/a.py", "app/b.py"], "acceptance": "it works", "check": "pytest -q"}}
    row.update(extra)
    return row


# ------------------------------------------------------------------------------------------------ P3: scope

def test_a_finding_outside_the_diff_and_the_task_files_is_out_of_scope():
    inside, outside = anchors.split_scope(
        [BASE_FINDING,
         {"severity": "major", "where": "app/a.py:2", "what": "x"},                    # in the diff
         {"severity": "major", "where": "src/extra.py:7", "what": "x"},                # in the task's files
         {"severity": "blocker", "where": "the whole module", "what": "x"},            # names no file
         {"severity": "minor", "where": "other.py:1", "what": "x"}],                   # minor: not this rule's
        FULL, ["src/extra.py"])
    assert outside == [BASE_FINDING] and len(inside) == 4
    assert anchors.split_scope([BASE_FINDING], "", []) == ([BASE_FINDING], []), "an unreadable diff changes nothing"
    assert anchors.in_files("src/x/y.py", ["src/x/"]) and not anchors.in_files("src/z.py", ["src/x/"])


def test_kontrl_e2e_61_a_base_syntax_error_in_a_forbidden_file_never_reaches_the_room(bridge, monkeypatch):
    _stub(bridge, monkeypatch)
    bridge.module.save_goal("sc1", _row(test_base_broken="syntax error"))
    verdict = bridge.module.land_review_round("sc1", "strong", bridge.module.VERDICT_CHANGES, [dict(BASE_FINDING)], "t")
    row = bridge.module.recall_goal("sc1")
    entry = row["review_rounds_history"][-1]
    assert verdict == bridge.module.VERDICT_OK and row["review_findings"] == []
    assert entry["filter"]["dropped_out_of_scope"] == 1
    assert entry["out_of_scope"][0]["where"] == BASE_FILE and entry["out_of_scope_base_broken"] is True


def test_the_fallback_no_longer_re_admits_an_off_diff_finding_next_to_a_dropped_one(bridge, monkeypatch):
    """`app/a.py:50` is in a diff file but off its hunks (the fallback's own case); the base file is neither."""
    _stub(bridge, monkeypatch)
    bridge.module.save_goal("sc2", _row())
    findings = [dict(BASE_FINDING), {"severity": "major", "where": "app/a.py:50", "what": "the caller is not updated and breaks"}]
    verdict = bridge.module.land_review_round("sc2", "strong", bridge.module.VERDICT_CHANGES, findings, "t")
    row = bridge.module.recall_goal("sc2")
    assert verdict == bridge.module.VERDICT_CHANGES
    assert [f["where"] for f in row["review_findings"]] == ["app/a.py:50"]


def test_a_task_file_outside_the_diff_stays_a_finding(bridge, monkeypatch):
    _stub(bridge, monkeypatch)
    bridge.module.save_goal("sc3", _row(task_facts={"task": "t1", "files": ["app/a.py", "app/c.py"]}))
    findings = [{"severity": "major", "where": "app/c.py:9", "what": "the caller is not updated and breaks"}]
    verdict = bridge.module.land_review_round("sc3", "strong", bridge.module.VERDICT_CHANGES, findings, "t")
    assert verdict == bridge.module.VERDICT_CHANGES


def test_the_reviewer_brief_carries_the_files_the_diff_list_and_the_caller_clause():
    text = brief.build("main", "task/x", ["demo"], "it works", "green", check="pytest -q", files=["app/a.py", "app/b.py"],
                       diff_paths=["app/a.py"])
    assert "may change only these files: app/a.py, app/b.py." in text and "The diff touches: app/a.py." in text
    assert "or of a caller the diff should have changed" in brief.FINDING_RULE
    assert "only these files" not in brief.build("main", "task/x", ["demo"], "it works", "green")


# ------------------------------------------------------------------------------------------------ P4: one identity

def test_the_arbiter_and_the_repeat_counter_share_one_identity():
    prev = {"findings": [{"severity": "major", "where": "app.py:10", "what": "Missing null check -> add a guard"}]}
    cur = {"findings": [{"severity": "major", "where": "app.py:12", "what": "missing null check! -> return early"}]}
    assert arbiter.repeated_disputed_findings(prev, cur) == cur["findings"]       # line moved, tail re-worded: one finding
    assert not hasattr(__import__("rigcore.findings", fromlist=["x"]), "_finding_key")


def test_the_arbiter_is_there_for_a_worker_whose_last_test_purged_rigcore():
    """The 2026-10-19 failure that only a full run showed: a test that reads `sys.modules["rigcore.review.arbiter"]` without loading the bridge
    got a KeyError on a worker whose previous test had purged rigcore (`old_rigcore` of test_reviewer_independence and
    test_author_label_and_route_verdicts do, in their `finally`). The state is made here, so the outcome no longer depends on the order."""
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    assert "rigcore.review.arbiter" not in sys.modules
    assert arbiter.finding_ids([{}, {}]) == ["F1", "F2"]
    assert "rigcore.review.arbiter" in sys.modules


def test_1e1a45d4_a_dismissed_finding_re_worded_stays_dismissed():
    asked = {"severity": "major", "where": "app/a.py:2", "what": "the test expects 404 but the endpoint gets 200 for a missing id"}
    record = arbiter.remember_dismissed([], arbiter.dismissed_findings([asked], [{"id": "F1", "upheld": False}]), "bbbbbbb2")
    again = {"severity": "major", "where": "app/a.py:6", "what": "the endpoint answers 200 for a missing id while the test expects a 404"}
    other_place = dict(again, where="app/z.py:6")
    other_defect = {"severity": "major", "where": "app/a.py:2", "what": "the cart total ignores the discount"}
    kept, dropped = arbiter.drop_dismissed([again, other_place, other_defect], record, "bbbbbbb2")
    assert dropped == [again] and kept == [other_place, other_defect]
    assert arbiter.dismissed_findings([asked], [{"id": "F1", "upheld": True}]) == []


def test_1e1a45d4_the_re_worded_finding_is_dropped_at_landing(bridge, monkeypatch):
    _stub(bridge, monkeypatch)
    old = {"hash": "x", "where": "app/a.py:2", "what": "the test expects 404 but the endpoint gets 200 for a missing id", "head": "bbbbbbb2"}
    bridge.module.save_goal("v1", _row(review_dismissed=[old]))
    again = [{"severity": "major", "where": "app/a.py:2", "what": "the endpoint answers 200 for a missing id while the test expects a 404"}]
    verdict = bridge.module.land_review_round("v1", "strong", bridge.module.VERDICT_CHANGES, again, "t")
    row = bridge.module.recall_goal("v1")
    assert verdict == bridge.module.VERDICT_OK and row["review_findings"] == []
    assert row["review_rounds_history"][-1]["filter"]["dropped_dismissed"] == 1


# ------------------------------------------------------------------------------------------------ P4: one verdict per head

def _approved(**extra):
    row = _row(review_rounds=1, review_verdict="ok", review_ok=True, review_last_head="aaaaaaa1", review_ok_head="aaaaaaa1",
               review_rounds_history=[{"round": 1, "verdict": "ok", "findings": []}])
    row.update(extra)
    return row


WITHDRAW = [{"severity": "major", "where": "app/a.py:2", "what": "the value is wrong and breaks the caller"}]


def _arbiter_says(monkeypatch, rulings):
    seen = []

    def fake(cid, prow, disputed, bundle=None, contract=""):
        seen.append((list(disputed), contract))
        return rulings
    monkeypatch.setattr(sys.modules["rigcore.review.arbiter"], "maybe_run_arbiter", fake)
    return seen


def test_a_second_reading_of_an_approved_head_cannot_withdraw_the_approval_without_the_arbiter(bridge, monkeypatch):
    _stub(bridge, monkeypatch)
    seen = _arbiter_says(monkeypatch, None)                                     # no arbiter available
    bridge.module.save_goal("h1", _approved(review_started_head="aaaaaaa1"))
    verdict = bridge.module.land_review_round("h1", "other", bridge.module.VERDICT_CHANGES, [dict(f) for f in WITHDRAW], "t")
    row = bridge.module.recall_goal("h1")
    assert seen and verdict == bridge.module.VERDICT_OK and row["review_ok"] is True
    assert row["review_rounds_history"][-1]["flip_held"][0]["where"] == "app/a.py:2"
    assert "files: app/a.py, app/b.py" in seen[0][1], "the arbiter is given the task contract"


def test_the_arbiter_upholding_a_withdrawal_on_the_same_head_lets_it_land(bridge, monkeypatch):
    _stub(bridge, monkeypatch)
    _arbiter_says(monkeypatch, [{"id": "F1", "upheld": True, "why": "still there"}])
    bridge.module.save_goal("h2", _approved(review_started_head="aaaaaaa1"))
    verdict = bridge.module.land_review_round("h2", "other", bridge.module.VERDICT_CHANGES, [dict(f) for f in WITHDRAW], "t")
    assert verdict == bridge.module.VERDICT_CHANGES


def test_a_later_head_withdrawing_an_approval_goes_to_the_arbiter_first_and_its_dismissal_is_remembered(bridge, monkeypatch):
    _stub(bridge, monkeypatch)
    seen = _arbiter_says(monkeypatch, [{"id": "F1", "upheld": False, "why": "not a defect"}])
    bridge.module.save_goal("h3", _approved())                                  # judged aaaaaaa1, now reading bbbbbbb2
    verdict = bridge.module.land_review_round("h3", "other", bridge.module.VERDICT_CHANGES, [dict(f) for f in WITHDRAW], "t")
    row = bridge.module.recall_goal("h3")
    assert len(seen) == 1 and verdict == bridge.module.VERDICT_OK
    assert row["review_dismissed"][0]["where"] == "app/a.py:2"


def test_without_an_arbiter_a_later_head_keeps_todays_behaviour(bridge, monkeypatch):
    _stub(bridge, monkeypatch)
    _arbiter_says(monkeypatch, None)
    bridge.module.save_goal("h4", _approved())
    verdict = bridge.module.land_review_round("h4", "other", bridge.module.VERDICT_CHANGES, [dict(f) for f in WITHDRAW], "t")
    assert verdict == bridge.module.VERDICT_CHANGES


@pytest.mark.parametrize("key", ["review_head", "review_ok_head", "review_last_head"])
def test_a_new_review_of_an_unchanged_head_is_refused(key):
    row = {"review_rounds": 1, key: "abcdef123456"}
    assert lifecycle.unchanged_head(row, "abcdef123456")
    assert not lifecycle.unchanged_head(row, "0000000")


def test_the_arbiter_prompt_carries_the_contract_after_its_findings():
    contract = brief.contract_block("it works", "pytest -q", ["app/a.py"])
    prompt = arbiter.build_arbiter_prompt("BUNDLE", WITHDRAW, "claim", contract)
    assert prompt.endswith("files: app/a.py") and prompt.index("F1 [major]") < prompt.index("TASK CONTRACT")
    assert "TASK CONTRACT" not in arbiter.build_arbiter_prompt("BUNDLE", WITHDRAW, "claim")


# ------------------------------------------------------------------------------------------------ a dismissal is narrow

def test_a_finding_with_no_line_is_not_the_same_place_as_a_ruling_about_a_line():
    assert not arbiter.same_place("app/a.py", "app/a.py:2") and not arbiter.same_place("app/a.py:2", "app/a.py")
    assert arbiter.same_place("app/a.py:2", "app/a.py:9")


def test_function_words_do_not_make_two_findings_alike():
    a = {"severity": "major", "where": "app/a.py:2", "what": "this value should be checked when that happens with the other one"}
    b = {"severity": "major", "where": "app/a.py:3", "what": "the cart total ignores that discount when this happens with another one"}
    record = arbiter.remember_dismissed([], [a], "h1")
    assert arbiter.drop_dismissed([b], record, "h1") == ([b], [])
    assert arbiter.DISMISS_WORD_SHARE == 0.5


def test_a_dismissal_holds_only_while_the_region_is_unchanged_since_the_ruled_head():
    asked = {"severity": "major", "where": "app/a.py:20", "what": "the endpoint answers 200 for a missing id"}
    record = arbiter.remember_dismissed([], [asked], "old")
    again = dict(asked)
    near = {"app/a.py": {30}}
    far = {"app/a.py": {200}}
    other = {"app/b.py": {20}}
    assert arbiter.drop_dismissed([again], record, "new", lambda h: near)[1] == []          # code beside it changed
    assert arbiter.drop_dismissed([again], record, "new", lambda h: far)[1] == [again]
    assert arbiter.drop_dismissed([again], record, "new", lambda h: other)[1] == [again]    # another file
    assert arbiter.drop_dismissed([again], record, "new", lambda h: None)[1] == []          # unreadable: not shown unchanged
    assert arbiter.drop_dismissed([again], record, "old", lambda h: near)[1] == [again]     # the head it was ruled on
    assert arbiter.drop_dismissed([again], [dict(record[0], head="")], "old")[1] == []      # no head recorded: not applied


def test_a_remembered_dismissal_never_turns_a_blocker_into_ok_by_itself(bridge, monkeypatch):
    _stub(bridge, monkeypatch)
    old = {"hash": "x", "where": "app/a.py:2", "what": "the test expects 404 but the endpoint gets 200 for a missing id", "head": "bbbbbbb2"}
    again = [{"severity": "blocker", "where": "app/a.py:2", "what": "the endpoint answers 200 for a missing id while the test expects a 404"}]
    seen = _arbiter_says(monkeypatch, None)                                      # the arbiter cannot rule
    bridge.module.save_goal("d1", _row(review_dismissed=[old]))
    verdict = bridge.module.land_review_round("d1", "strong", bridge.module.VERDICT_CHANGES, [dict(f) for f in again], "t")
    row = bridge.module.recall_goal("d1")
    assert seen and verdict == bridge.module.VERDICT_CHANGES and row["review_findings"][0]["where"] == "app/a.py:2"
    assert row["review_rounds_history"][-1]["filter"]["dismissed_blockers_to_arbiter"] == 1
    _arbiter_says(monkeypatch, [{"id": "F1", "upheld": False, "why": "still fine"}])    # the arbiter dismisses it again
    bridge.module.save_goal("d2", _row(review_dismissed=[old]))
    verdict = bridge.module.land_review_round("d2", "strong", bridge.module.VERDICT_CHANGES, [dict(f) for f in again], "t")
    assert verdict == bridge.module.VERDICT_OK
    bridge.module.save_goal("d3", _row(review_dismissed=[old]))                         # a major stays dropped without the arbiter
    seen = _arbiter_says(monkeypatch, None)
    major = [dict(again[0], severity="major")]
    assert bridge.module.land_review_round("d3", "strong", bridge.module.VERDICT_CHANGES, major, "t") == bridge.module.VERDICT_OK
    assert not seen


# ------------------------------------------------------------------------------------------------ P3: a broken caller is kept

RENAME_DIFF = """diff --git a/app/a.py b/app/a.py
--- a/app/a.py
+++ b/app/a.py
@@ -1,3 +1,3 @@
-def compute_total(cart):
+def compute_cart_total(cart, tax):
     pass
diff --git a/app/x/util.py b/app/x/util.py
--- a/app/x/util.py
+++ b/app/x/util.py
@@ -1,2 +1,2 @@
 pass
+x = 1
diff --git a/app/y/util.py b/app/y/util.py
--- a/app/y/util.py
+++ b/app/y/util.py
@@ -1,2 +1,2 @@
 pass
+y = 1
"""


def test_a_caller_of_a_symbol_the_diff_changed_is_kept_even_outside_the_files():
    caller = {"severity": "blocker", "where": "app/report.py:12", "what": "this still calls `compute_total(cart)`, which the diff renamed"}
    plain = {"severity": "blocker", "where": "app/report.py:12", "what": "the report is ugly and slow"}
    unrelated = {"severity": "major", "where": "app/report.py:12", "what": "this code calls compute_discount(cart) wrongly"}
    no_relation = {"severity": "major", "where": "app/report.py:12", "what": "compute_total is mentioned here"}
    inside, outside = anchors.split_scope([caller, plain, unrelated, no_relation], RENAME_DIFF, ["app/a.py"])
    assert inside == [caller] and outside == [plain, unrelated, no_relation]


def test_a_backslash_path_and_an_ambiguous_basename_stay_in_scope():
    assert anchors.parse_where("app\\a.py:2")[0] == "app/a.py"
    inside, outside = anchors.split_scope([{"severity": "major", "where": "app\\a.py:2", "what": "x"},
                                           {"severity": "major", "where": "util.py:2", "what": "x"},
                                           {"severity": "major", "where": "other.py:2", "what": "x"}], RENAME_DIFF, [])
    assert len(inside) == 2 and [f["where"] for f in outside] == ["other.py:2"]
