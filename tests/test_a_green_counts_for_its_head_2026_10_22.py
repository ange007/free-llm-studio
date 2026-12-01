"""rig-gate-2026-10-22-a-green-counts-for-the-head-it-measured: ONE rule says whether a recorded run still counts (`rigcore.common.runverdict`).

Found by the decisions-without-one-owner audit (F3): `run_still_valid` named the files that ARE code (no `.tsx .jsx .json .css .html .mjs`) and took an
empty `test_head` for valid; `outcome.gate_green` and the reviewer's brief never compared the run's head with the branch's. kontrl-tariff-34 merged on a run
measured at another head (a049dad) the same way. Now a run counts for the exact head it measured, or for a head whose diff since touches documentation only
(a positive list: every other file is code); an empty head is stale; a head that cannot be read is stale.
Pure rules for the verdict; the bridge's merge gate, the task's check gate, `gate_green` and the review brief are read through it.
"""
import importlib

import pytest

import conftest  # noqa: F401

H1, H2 = "a" * 40, "b" * 40


def _rv():
    return importlib.import_module("rigcore.common.runverdict")


# ------------------------------------------------------------------------------------------------- 1. the pure verdict

@pytest.mark.parametrize("name", ["src/App.tsx", "src/Card.jsx", "package.json", "composer.lock", "styles/site.css", "public/index.html", "build/x.mjs",
                                  "app/Http/Foo.php", "Makefile", "bin/tool", "src/odd.XYZ", ".github/workflows/ci.yml", "docs/data.json"])
def test_every_file_that_is_not_documentation_is_code(name):
    rv = _rv()
    assert not rv.is_docs_path(name) and rv.code_files([name]) == [name]
    state, why, files = rv.run_verdict(True, H1, H2, [name])
    assert (state, why, files) == (rv.STALE, rv.CODE_CHANGED, [name])


@pytest.mark.parametrize("name", ["README.md", "docs/TASKS/x.md", "notes.txt", "a/b/spec.rst", "guide.adoc", "LICENSE", "CHANGELOG", "Page.MD"])
def test_documentation_is_a_positive_list(name):
    rv = _rv()
    assert rv.is_docs_path(name)
    assert rv.run_verdict(True, H1, H2, [name]) == (rv.GREEN, "", [])
    assert rv.run_verdict(False, H1, H2, [name]) == (rv.RED, "", [])


def test_a_run_counts_for_its_exact_head_and_a_moved_head_with_no_diff_is_stale():
    rv = _rv()
    assert rv.run_verdict(True, H1, H1) == (rv.GREEN, "", [])
    assert rv.run_verdict(False, H1, H1) == (rv.RED, "", [])
    assert rv.run_verdict(True, H1, H2) == (rv.STALE, rv.MOVED, []), "the head moved and nobody said what changed: the exact-head rule"
    assert rv.run_verdict(True, H1, H2, [])[0] == rv.GREEN, "an empty diff is a diff that says nothing changed"
    assert rv.run_verdict(True, H1, H2, ["a.md", "b.php"]) == (rv.STALE, rv.CODE_CHANGED, ["b.php"])


def test_unknown_is_not_green():
    rv = _rv()
    assert rv.run_verdict(True, "", H1) == (rv.STALE, rv.NO_HEAD, []), "a result that names no head counts for none"
    assert rv.run_verdict(True, None, H1)[0] == rv.STALE
    assert rv.run_verdict(True, H1, "") == (rv.STALE, rv.HEAD_UNREADABLE, [])
    assert rv.run_verdict(True, H1, None)[0] == rv.STALE
    assert rv.run_verdict(None, "", "") == (rv.UNMEASURED, "", []), "a run that measured nothing is not stale, it is not there"


def test_an_abbreviated_sha_is_the_same_head_and_a_short_one_is_not_a_head():
    rv = _rv()
    assert rv.same_head(H1[:12], H1) and rv.same_head(H1, H1[:7])
    assert not rv.same_head(H1[:6], H1), "six characters name too many commits"
    assert not rv.same_head("", "") and not rv.same_head(H1, H2)


def test_the_record_readers_use_the_right_fields():
    rv = _rv()
    row = {"test_green": True, "test_head": H1, "check_green": False, "check_head": H2}
    assert rv.suite_verdict(row, H1)[0] == rv.GREEN and rv.suite_verdict(row, H2)[0] == rv.STALE
    assert rv.task_check_verdict(row, H2)[0] == rv.RED and rv.task_check_verdict(row, H1)[0] == rv.STALE
    assert rv.suite_verdict({}, H1)[0] == rv.UNMEASURED and rv.suite_verdict({"test_green": "yes", "test_head": H1}, H1)[0] == rv.UNMEASURED


# ------------------------------------------------------------------------------------------------- 2. the merge gate's run_still_valid

def _row(**extra):
    row = {"branch": "task/kontrl-t34", "projects": ["kontrl"], "test_green": True, "test_scope": "повний", "test_head": H1,
           "test_line": "Tests: 432 passed", "review_ok": True, "review_rounds": 1, "validate_ok": True}
    row.update(extra)
    return row


def _diff(m, names):
    m.oh_post = lambda path, body: {"stdout": "\n".join(list(names) + ["RIG_DIFF_OK"]) + "\n"}


def test_a_tsx_json_or_css_change_after_the_run_makes_it_stale(bridge):
    m = bridge.module
    m.save_goal("rv1", _row())
    row = m.recall_goal("rv1")
    m.branch_head = lambda cid, project: H2
    for name in ("resources/js/Tariff.tsx", "package.json", "resources/css/app.css", "views/page.html", "src/legacy.mjs"):
        _diff(m, [name])
        fresh, why = m.run_still_valid("rv1", row)
        assert fresh is False and name in why, name
    _diff(m, ["docs/TASKS/x.md", "README.md"])
    assert m.run_still_valid("rv1", row) == (True, ""), "a diff that is documentation only moves nothing the tests measure"


def test_a_run_with_no_recorded_head_is_stale_not_valid(bridge):
    m = bridge.module
    m.branch_head = lambda cid, project: H1
    m.save_goal("rv2", _row(test_head=""))                     # the shape gate.rounds leaves after a regression reset: green kept, head cleared
    fresh, why = m.run_still_valid("rv2", m.recall_goal("rv2"))
    assert fresh is False and why
    m.save_goal("rv3", _row(test_head=None))
    assert m.run_still_valid("rv3", m.recall_goal("rv3"))[0] is False
    m.save_goal("rv4", {"branch": "task/x", "projects": ["kontrl"]})            # nothing measured at all: nothing to be stale
    assert m.run_still_valid("rv4", m.recall_goal("rv4")) == (True, "")


def test_the_merge_gate_refuses_a_green_of_another_head_for_every_kind_of_code(bridge):
    m = bridge.module
    m.review_approval_stale = lambda cid, row=None: ""
    m.branch_without_source_change = lambda *a, **k: (False, "")
    m.hygiene_gate = lambda cid, row=None: (True, "")
    m.owner_merge_overlap = lambda projects, branch: (True, "")
    m.validate_gate = lambda cid, row=None: (True, "")
    m.save_goal("rv5", _row())
    m.branch_head = lambda cid, project: H2
    _diff(m, ["resources/js/Tariff.tsx"])
    allowed, why = m.merge_allowed("rv5")
    assert allowed is False and "Tariff.tsx" in why
    m.save_goal("rv6", _row(test_head=""))
    allowed, why = m.merge_allowed("rv6")
    assert allowed is False and why


# ------------------------------------------------------------------------------------------------- 3. the task's own check

def test_a_green_check_with_no_head_or_an_unreadable_branch_is_stale(bridge):
    m = bridge.module
    row = {"branch": "task/x", "projects": ["kontrl"], "check_cmd": "npm test", "check_green": True, "check_state": "green", "check_head": H1}
    m.save_goal("ck1", row)
    m.branch_head = lambda cid, project: H1
    assert m.check_gate("ck1", m.recall_goal("ck1")) == (True, "")
    m.branch_head = lambda cid, project: H2
    ok, why = m.check_gate("ck1", m.recall_goal("ck1"))
    assert ok is False and why
    m.branch_head = lambda cid, project: None
    ok, why = m.check_gate("ck1", m.recall_goal("ck1"))
    assert ok is False and why, "a head that cannot be read used to read as 'the branch did not move'"
    m.branch_head = lambda cid, project: H1
    m.save_goal("ck2", dict(row, check_head=""))
    assert m.check_gate("ck2", m.recall_goal("ck2"))[0] is False


# ------------------------------------------------------------------------------------------------- 4. gate_green and the done claim

def test_gate_green_is_green_for_one_head_only():
    outcome = importlib.import_module("rigcore.outcome")
    suite = {"test_green": True, "test_head": H1}
    assert outcome.gate_green(suite, H1) is True
    assert outcome.gate_green(suite, H2) is False, "the green of another head vouches for nothing"
    assert outcome.gate_green(suite) is False and outcome.gate_green(suite, "") is False, "nobody named the head: it cannot be compared"
    assert outcome.gate_green(dict(suite, test_head=""), H1) is False
    assert outcome.gate_green(dict(suite, test_green=False), H1) is False
    own = {"check_cmd": "npm test", "check_green": True, "check_head": H1, "test_green": True, "test_head": H2}
    assert outcome.gate_green(own, H1) is True and outcome.gate_green(own, H2) is False, "a task with a check is judged by the check"


def test_a_done_whose_quote_is_no_result_stands_only_over_a_green_of_the_current_head():
    outcome = importlib.import_module("rigcore.outcome")
    row = {"outcome": "done", "outcome_quote_problem": "not in any output", "check_cmd": "npm test",
           "check_green": True, "check_head": H1,
           "check_evidence": {"command": "npm test", "requested_head": H1, "verdict": "green",
                              "steps": [{"command": "npm test", "tested_head": H1, "exit": 0, "verdict": "green"}]}}
    assert outcome.done_claim_problem(row, H1) == ""
    assert outcome.done_claim_problem(row, H2) == "not in any output"
    assert outcome.attempt_ended_badly(row, None, H1) == ""
    assert outcome.attempt_ended_badly(row, None, H2), "an earlier attempt whose green is for an older tip is not continued as a good one"


# ------------------------------------------------------------------------------------------------- 5. the reviewer's brief

def test_the_brief_and_the_packet_say_when_a_suite_run_is_not_for_this_head():
    brief = importlib.import_module("rigcore.review.brief")
    row = {"test_green": True, "test_head": H1, "test_line": "212 passed"}
    assert brief.check_measured(row, "", H1) and "the suite is green" in brief.check_result(row, "", "", head=H1)
    assert not brief.check_measured(row, "", H2) and "NOT measured on this head" in brief.check_result(row, "", "", head=H2)
    assert not brief.check_measured(dict(row, test_head=""), "", H1)
    assert brief.check_measured(row, ""), "no head asked (a caller outside a review): the state stands"
    assert not brief.check_measured({"check_state": "green", "check_head": ""}, "npm test", H1)
    assert brief.check_measured({"check_state": "red", "check_head": H1}, "npm test", H1)
