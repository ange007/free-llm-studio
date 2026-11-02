"""rig-review-2026-10-22-non-blocking-findings-become-improvement-tasks: what a reviewer's minor observations become.

Until now the reviewer could report only blocker and major, and `review.anchors` dropped everything else (`dropped_minor`, `dropped_style`): useful notes were thrown
away. Now:

* a reviewer returns two lists - the findings that gate the merge, exactly as before, and `improvements` (a refactor, a missing test for old behaviour, readability,
  style), which never block and never reach the author as findings (the tool is `submit_review_v3`; v2 and v1 are still read);
* the landing of a round collects the improvements (`review.improvements`), and the task's merge files ONE improvement task per reviewed task in the project's
  docs/TASKS/proposed/ (`panel.improvefile`), deduplicated against what is proposed, rejected or dismissed, updated and not duplicated on a later landing;
* the review packet carries the project's own validate and lint result on this head (`review.packet.checks_section`).
Pure functions and real files; stubs where a canvas would answer.
"""
import json

import conftest  # noqa: F401

import pytest

import rigcore.findings as findings
import rigcore.review.anchors as anchors
import rigcore.review.brief as brief
import rigcore.review.verdict as verdict


@pytest.fixture(autouse=True)
def _this_checkouts_rigcore():
    """Every test reads THIS checkout's rigcore, imported fresh with the checkout first on sys.path. A host script that a test of an earlier module in the
    same worker execs puts the host's installed (older) package at the front while it imports, and what it imported stays cached: a later
    `import rigcore.review.packet` then reads that - found by `--affected` on CT 109, where the installed line lacks what these commits add. The names the
    tests use are bound anew; `bridge` (for the landing tests) purges and loads once more after this."""
    global findings, anchors, brief, verdict, taskfile, improve
    conftest._reassert_rigcore_path_priority()
    conftest._purge_rigcore()
    import rigcore.common.taskfile as taskfile_now
    import rigcore.findings as findings_now
    import rigcore.review.anchors as anchors_now
    import rigcore.review.brief as brief_now
    import rigcore.review.improvements as improve_now
    import rigcore.review.verdict as verdict_now
    findings, anchors, brief, verdict, taskfile, improve = findings_now, anchors_now, brief_now, verdict_now, taskfile_now, improve_now


def _call(**args):
    return {"kind": "ActionEvent", "tool_name": brief.REVIEW_TOOL_NAME, "action": dict({"state": "changes"}, **args)}


MAJOR = {"severity": "major", "where": "src/cart.py:12", "what": "the discount is ignored -> subtract it before tax"}
NOTE = {"kind": "refactor", "where": "src/cart.py:30", "what": "the loop builds the list twice -> build it once"}


# ------------------------------------------------------------------------------------------------- 1. the two lists

def test_the_tool_is_a_new_name_and_the_old_names_are_still_read():
    assert brief.REVIEW_TOOL_NAME == "submit_review_v6" == verdict.REVIEW_TOOL
    assert verdict.REVIEW_TOOL_NAMES == ("submit_review_v6", "submit_review_v5", "submit_review_v4", "submit_review_v3", "submit_review_v2", "submit_review_v1")
    for name in verdict.REVIEW_TOOL_NAMES:
        ev = dict(_call(findings=[MAJOR]), tool_name=name)
        state, _summary, got = verdict.review_tool_call(ev)
        assert state == "changes" and got == [{"severity": "major", "where": "src/cart.py:12", "what": MAJOR["what"]}]


def test_the_tool_schema_has_an_improvements_list_beside_the_findings():
    props = verdict.REVIEW_TOOL_SPEC["parameters"]["properties"]
    assert set(props) == {"state", "summary", "findings", "improvements"}
    assert props["findings"]["items"]["properties"]["severity"]["enum"] == ["blocker", "major"], "the blocking list is as it was"
    item = props["improvements"]["items"]
    assert item["properties"]["kind"]["enum"] == list(findings.IMPROVEMENT_KINDS)
    assert set(item["required"]) == {"kind", "where", "what"}
    assert str(brief.MAX_IMPROVEMENTS) in props["improvements"]["description"] and "never block" in props["improvements"]["description"]


def test_a_tool_call_returns_the_improvements_after_the_findings_tagged_as_such():
    state, _summary, got = verdict.review_tool_call(_call(findings=[MAJOR], improvements=[NOTE]))
    assert state == "changes"
    assert got[0]["severity"] == "major" and "kind" not in got[0]
    assert got[1] == {"severity": "minor", "kind": "refactor", "where": "src/cart.py:30", "what": NOTE["what"]}
    assert verdict.blocking_findings(got) == [got[0]], "the author is told only the findings"


def test_an_improvement_with_no_text_is_dropped_an_unknown_kind_is_other_and_the_list_is_capped():
    many = [dict(NOTE, what="note %d -> change it" % n) for n in range(30)]
    got = findings.improvement_findings(many)
    assert len(got) == findings.MAX_IMPROVEMENTS == brief.MAX_IMPROVEMENTS
    assert findings.improvement_findings([{"kind": "wild", "where": "a.py:1", "what": "x -> y"}, {"kind": "style", "where": "a.py:2", "what": " "}, "junk", None]) == [
        {"severity": "minor", "kind": "other", "where": "a.py:1", "what": "x -> y"}]
    assert findings.improvement_findings(None) == [] and findings.improvement_findings("x") == []


def test_the_static_reviewers_improvements_ride_the_same_way():
    reply = json.dumps({"verdict": "changes", "findings": [MAJOR], "improvements": [NOTE]})
    state, got, more = findings.parse_static_review(reply)
    assert state == "changes" and more == []
    assert [f["severity"] for f in got] == ["major", "minor"] and got[1]["kind"] == "refactor"
    assert findings.parse_static_review('{"verdict": "ok", "findings": []}')[1] == [], "a v2-shaped answer has none"


def test_the_anchor_rules_keep_the_blocking_list_exactly_as_before_when_improvements_are_present():
    diff = "diff --git a/src/cart.py b/src/cart.py\n--- a/src/cart.py\n+++ b/src/cart.py\n@@ -10,3 +10,4 @@\n a\n+b\n c\n d\n"
    kept_alone, _c = anchors.filter_findings([MAJOR], diff)
    kept_mixed, counts = anchors.filter_findings([MAJOR, dict(NOTE, severity="minor")], diff)
    assert kept_mixed == kept_alone and [f["where"] for f in kept_mixed] == ["src/cart.py:12"]
    assert counts["dropped_minor"] == 1, "an improvement is still counted as the minor it is: the measurement keeps its meaning"
    assert anchors.KEEP_SEVERITIES == findings.BLOCKING == ("blocker", "major")


# ------------------------------------------------------------------------------------------------- 2. what the reviewer is told

def test_the_agent_brief_and_the_static_prompt_state_the_improvement_rule_once_each():
    import rigcore.review.static as static
    text = brief.build("main", "task/x", ["demo"], "the page shows the price", "the suite is green.")
    for said in (text, static.STATIC_REVIEW_SYSTEM):
        assert brief.IMPROVEMENT_RULE in said and brief.FINDING_RULE in said
    assert "no tool call is spent looking for them" in text, "free to give, never worth a call (the packet's call budget is for doubts)"
    assert "they never block" in brief.IMPROVEMENT_RULE and "up to %d `improvements`" % brief.MAX_IMPROVEMENTS in brief.IMPROVEMENT_RULE
    assert brief.REVIEW_TOOL_NAME in text
    assert '"improvements"' in static.STATIC_REVIEW_SYSTEM and '"kind"' in static.STATIC_REVIEW_SYSTEM, "the static answer's shape names the fields"
    assert len(brief.build("main", "task/x", ["demo"], "x", "no run recorded.").split()) <= 260, "the no-packet brief stays short (test_reviewer_independence)"


def test_the_packet_brief_keeps_its_ten_call_budget_and_adds_the_improvement_rule():
    packet = {"text": "# Review packet\n", "path": "", "inline": True, "check_missing": False}
    text = brief.build("main", "task/x", ["demo"], "x", "the suite is green.", packet=packet)
    assert "at most %d more tool calls" % brief.TOOL_BUDGET in text and brief.IMPROVEMENT_RULE in text


# ------------------------------------------------------------------------------------------------- 3. the landing keeps them

DIFF = """diff --git a/app/a.py b/app/a.py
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
BLOCKER = {"severity": "major", "where": "app/a.py:2", "what": "the value is wrong and breaks the caller -> return it"}
TWICE = {"severity": "minor", "kind": "refactor", "where": "app/a.py:5", "what": "the loop builds the list twice and copies it -> build it once"}


def _stub_landing(bridge, monkeypatch, head="ccccccc3"):
    import rigcore.review.static as static
    bridge.module.branch_head = lambda cid, project: head
    bridge.module.publish_merge_gate = lambda cid: None
    bridge.module.say_verdict = lambda *a, **k: None
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: True
    monkeypatch.setattr(static, "_branch_diff_and_files", lambda cid, project, branch, cap_chars=0, since=None, info=None: (DIFF, []))


def _row(**extra):
    return dict({"branch": "task/x", "projects": ["demo"], "review_started_head": "bbbbbbb2"}, **extra)


def _land(bridge, cid, found, model=None):
    return bridge.module.land_review_round(cid, "strong", model or bridge.module.VERDICT_CHANGES, found, "t")


def test_a_round_keeps_the_improvements_the_anchor_rules_drop_and_the_author_is_told_only_the_finding(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("im1", _row())
    verdict = _land(bridge, "im1", [BLOCKER, TWICE])
    row = bridge.module.recall_goal("im1")
    assert verdict == bridge.module.VERDICT_CHANGES
    assert [f["where"] for f in row["review_findings"]] == ["app/a.py:2"], "the blocking list is as it was"
    (pending,) = row["review_improvements"]
    assert pending["where"] == "app/a.py:5" and pending["kind"] == "refactor" and pending["round"] == 1 and pending["hash"]
    filt = row["review_rounds_history"][-1]["filter"]
    assert filt["dropped_minor"] == 1 and filt["improvements_kept"] == 1, "still counted as dropped: the measurement keeps its meaning"
    assert row["review_dropped"]["dropped_minor"] == 1


def test_a_round_with_only_improvements_lands_ok_and_still_keeps_them(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("im2", _row())
    verdict = _land(bridge, "im2", [TWICE], model=bridge.module.VERDICT_OK)
    row = bridge.module.recall_goal("im2")
    assert verdict == bridge.module.VERDICT_OK and row["review_ok"] is True and row["review_findings"] == []
    assert [p["where"] for p in row["review_improvements"]] == ["app/a.py:5"]


def test_a_later_round_updates_an_improvement_by_its_hash_and_adds_the_new_ones(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("im3", _row())
    _land(bridge, "im3", [TWICE], model=bridge.module.VERDICT_OK)
    row = bridge.module.recall_goal("im3")
    row["review_started_head"] = "ddddddd4"
    bridge.module.save_goal("im3", row)
    reworded = dict(TWICE, where="app/a.py:9", what="the loop builds the list twice and copies it -> build it once, with a comprehension")
    other = {"severity": "minor", "kind": "tests", "where": "app/b.py:2", "what": "nothing tests the new file -> add one"}
    _land(bridge, "im3", [reworded, other], model=bridge.module.VERDICT_OK)
    pending = bridge.module.recall_goal("im3")["review_improvements"]
    assert sorted((p["where"], p["round"]) for p in pending) == [("app/a.py:9", 2), ("app/b.py:2", 2)], \
        "one entry for the repeated improvement, with the newest wording and round"


def test_an_improvement_outside_the_diff_or_with_no_line_is_not_kept(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("im4", _row())
    elsewhere = dict(TWICE, where="app/other.py:3", what="a different module could be simpler -> simplify it")
    no_line = dict(TWICE, where="app/a.py", what="this file is long -> split it somewhere")
    _land(bridge, "im4", [BLOCKER, elsewhere, no_line])
    row = bridge.module.recall_goal("im4")
    assert row.get("review_improvements") == []
    assert row["review_rounds_history"][-1]["filter"]["improvements_dropped"] == 2


def test_an_improvement_about_what_the_arbiter_dismissed_or_a_finding_already_says_is_not_kept(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    dismissed = {"hash": "x", "where": "app/a.py:5", "what": "the loop builds the list twice and copies it", "head": "aaaaaaa1"}
    bridge.module.save_goal("im5", _row(review_dismissed=[dismissed]))
    same_as_finding = dict(TWICE, where="app/a.py:2", what="the value is wrong and breaks the caller, rename it -> call it total")
    _land(bridge, "im5", [BLOCKER, TWICE, same_as_finding])
    row = bridge.module.recall_goal("im5")
    assert row.get("review_improvements") == []
    assert row["review_rounds_history"][-1]["filter"]["improvements_dropped"] == 2


def test_a_v2_reviewers_minor_finding_is_an_improvement_too(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    bridge.module.save_goal("im6", _row())
    old_style = {"severity": "minor", "where": "app/a.py:7", "what": "the name y says nothing -> call it total"}
    _land(bridge, "im6", [old_style], model=bridge.module.VERDICT_OK)
    (pending,) = bridge.module.recall_goal("im6")["review_improvements"]
    assert pending["kind"] == "other" and pending["where"] == "app/a.py:7"


# ------------------------------------------------------------------------------------------------- 4. the improvement task's text

import rigcore.common.taskfile as taskfile  # noqa: E402
import rigcore.review.improvements as improve  # noqa: E402

ITEMS = [{"kind": "refactor", "where": "app/a.py:5", "what": "the loop builds the list twice -> build it once"},
         {"kind": "tests", "where": "app/b.py:2", "what": "nothing tests the new file -> add one"}]


def test_the_task_text_carries_the_parent_the_files_and_one_numbered_line_each_and_reads_back():
    text = improve.render_improvement_task("demo", "demo-12-cart-total", ITEMS, "2026-10-22")
    meta, _body = taskfile.parse(text)
    flat = taskfile.flat(meta)
    assert flat["id"] == "demo-12-cart-total-improvements" == improve.improvement_task_id("demo-12-cart-total")
    assert (flat["parent"], flat["source"], flat["severity"], flat["generated_by"], flat["proposed_on"]) == (
        "demo-12-cart-total", "review", "minor", "review-improvements", "2026-10-22")
    assert flat["files"] == "app/a.py, app/b.py" and flat["acceptance"] == improve.ACCEPTANCE
    assert "# Improvements after demo-12-cart-total" in text
    assert "1. `app/a.py:5` (refactor) - the loop builds the list twice -> build it once" in text
    got = improve.parse_improvement_items(text)
    assert [(i["kind"], i["where"], i["what"]) for i in got] == [(i["kind"], i["where"], i["what"]) for i in ITEMS]
    assert all(i["hash"] for i in got)


def test_a_known_improvement_is_not_proposed_again_even_reworded_or_one_line_off():
    known = improve.parse_improvement_items(improve.render_improvement_task("demo", "demo-11", ITEMS[:1], "2026-10-20"))
    again = {"kind": "refactor", "where": "app/a.py:9", "what": "the loop builds the list twice and copies it -> build it once"}
    new = {"kind": "style", "where": "app/c.py:1", "what": "the helper name is unclear -> rename it"}
    assert improve.fresh_improvements([again, new], known) == [new]
    assert improve.fresh_improvements([again, new], []) == [again, new]


def test_a_later_filing_replaces_an_item_by_its_hash_and_never_repeats_it():
    own = improve.parse_improvement_items(improve.render_improvement_task("demo", "demo-12", ITEMS, "2026-10-22"))
    reworded = dict(ITEMS[0], where="app/a.py:8", what="the loop builds the list twice -> build it once, in one pass")
    extra = {"kind": "style", "where": "app/c.py:1", "what": "the helper name is unclear -> rename it"}
    merged = improve.combine_improvement_items(own, [reworded, extra])
    assert [i["where"] for i in merged] == ["app/b.py:2", "app/a.py:8", "app/c.py:1"]


def test_the_pending_list_is_capped_with_the_newest_kept():
    many = [{"kind": "other", "where": "app/a.py:%d" % n, "what": "item number %d needs another look here -> change it" % n} for n in range(1, 40)]
    got = improve.merge_pending_improvements([], many, 3)
    assert len(got) == improve.MAX_PENDING and got[-1]["where"] == "app/a.py:39" and all(p["round"] == 3 for p in got)


# ------------------------------------------------------------------------------------------------- 5. the packet carries the project's own checks

HEAD = "0123456789abcdef"


def _measured(**over):
    row = {"validate_line": "validate: 2 ok", "validate_head": HEAD, "lint_line": "lint: 2 warnings in 1 file(s)", "lint_head": HEAD,
           "lint_findings": [{"path": "app/a.py", "line": 12, "what": "unused variable y  [ruff]"}, {"path": "app/a.py", "what": "... and 3 more"}]}
    row.update(over)
    return row


def test_the_packet_carries_the_projects_validate_and_lint_on_this_head_with_the_notes_named_by_file_and_line():
    import rigcore.review.packet as packet
    text = packet.checks_section(_measured(), HEAD)
    assert "validate: validate: 2 ok" in text and "lint: lint: 2 warnings in 1 file(s)" in text
    assert "- app/a.py:12: unused variable y [ruff]" in text and "- app/a.py: ... and 3 more" in text
    assert "NOT measured" not in text and "never a finding by itself" in text
    fail = packet.checks_section(_measured(validate_line="validate: 0 ok, 1 FAIL (app/a.py)", validate_excerpt="FAIL app/a.py:3:1: Expected identifier  [tsc]"), HEAD)
    assert "FAIL app/a.py:3:1: Expected identifier  [tsc]" in fail, "a failing validate carries its lines verbatim"


def test_a_result_of_another_head_is_no_result_and_a_gate_that_measured_nothing_adds_no_section():
    import rigcore.review.packet as packet
    stale = packet.checks_section(_measured(validate_head="ffff", lint_head="eeee"), HEAD)
    assert stale.count("(NOT measured on this head)") == 2 and "unused variable" not in stale, "a lint of code that has since changed is not shown"
    assert packet.checks_section({}, HEAD) == "" and packet.checks_section({"test_line": "green"}, HEAD) == ""
    assert "NOT measured" in packet.checks_section(_measured(), ""), "no head is known: nothing is measured on it"


def test_only_the_first_lint_notes_are_shown_and_the_section_has_a_cap():
    import rigcore.review.packet as packet
    many = [{"path": "app/a.py", "line": n, "what": "note %d" % n} for n in range(1, 60)]
    text = packet.checks_section(_measured(lint_findings=many), HEAD)
    assert text.count("\n  - app/a.py:") == packet.LINT_SHOWN + 0 and "... and %d more" % (59 - packet.LINT_SHOWN) in text
    assert len(packet.checks_section(_measured(validate_excerpt="x" * 9000), HEAD)) <= packet.CHECKS_MAX_CHARS


def test_the_rendered_packet_has_the_section_after_the_check_and_before_the_files_and_none_when_there_is_none():
    import rigcore.review.packet as packet
    part = {"project": "demo", "diff": "+a = 1\n", "diff_cut": False, "files": []}
    text, _missing = packet.build_text(dict(_measured(), check_state="green"), "task/x", "main", HEAD, "the cart totals", "`pytest -q`", "", ["app/a.py"], parts=[part])
    order = ["## Check", "## The project's own validate and lint on the changed files", "## Files the task allows its author to change", "## Diff"]
    at = [text.index(heading) for heading in order]
    assert at == sorted(at)
    plain, _missing = packet.build_text({"check_state": "green"}, "task/x", "main", HEAD, "the cart totals", "`pytest -q`", "", ["app/a.py"], parts=[part])
    assert "validate and lint" not in plain
    assert "validate and lint notes on the changed files when the rig ran them" in brief.REVIEW_BRIEF_PACKET


def test_the_lint_gate_keeps_the_line_a_checker_named(bridge):
    cid = "gate-lint-line"
    bridge.module.save_goal(cid, {"branch": "task/demo-branch", "projects": ["demo-project"], "worktree": "abcd1234"})
    bridge.module.branch_head = lambda c, project: "deadbeef"
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/a.js"]
    out = "WARN src/a.js:12:3: no-unused-vars  [eslint]\nWARN src/a.js: ... and 3 more\nSUMMARY"
    bridge.module.sk_call = lambda tool, args, timeout=1000: {"exit_code": 0, "output": out}
    _line, found = bridge.module.lint_gate_run(cid)
    assert found == [{"path": "src/a.js", "what": "no-unused-vars  [eslint]", "line": 12}, {"path": "src/a.js", "what": "... and 3 more"}]
