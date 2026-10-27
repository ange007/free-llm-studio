"""rig-review-2026-10-27-a-finding-carries-its-fix.

The reviewer understands the defect; the author room got one line of text and rebuilt it (14 days to 2026-10-27: 60 rounds reset as worse
in 21 rooms, 25 of 69 `changes` rounds followed by another landed round in the same room). Now:

1. a finding may carry its fix as a unified diff against the reviewed head - the v4 tool, the static JSON and the text form all read it, and
   an old finding (no patch) works as before;
2. the author's round carries the patch as a diff to apply, after the numbered items, never a finding the rig already applied;
3. `review.patch_apply`: `shadow` records which patches the rig would apply (clean on the reviewed head, only the task's files - the round
   guard's own rule - and at most `review.patch_max_lines` lines) and applies none; `on` applies them in a commit of its own, marks their
   findings, sends the author only the rest, and the re-check may not be read by the patch's author.
"""
import os
import subprocess

import conftest

import pytest

import rigcore.findings as findings
import rigcore.gate.rounds as rounds
import rigcore.review.brief as brief
import rigcore.review.fixround as fixround
import rigcore.review.patchapply as patchapply
import rigcore.review.recheck as recheck
import rigcore.review.verdict as verdict

MODULES = {"findings": "rigcore.findings", "rounds": "rigcore.gate.rounds", "brief": "rigcore.review.brief", "fixround": "rigcore.review.fixround",
           "patchapply": "rigcore.review.patchapply", "recheck": "rigcore.review.recheck", "verdict": "rigcore.review.verdict"}


def _rebind():
    """The `bridge` fixture imports rigcore afresh: a test that uses it reads (and stubs) the modules it loaded, not the ones collected above."""
    import importlib
    for name, module in MODULES.items():
        globals()[name] = importlib.import_module(module)

PATCH = """--- a/app/a.py
+++ b/app/a.py
@@ -1,3 +1,3 @@
 x = 1
-y = 2
+y = 3
 z = 3
"""
FOUND = {"severity": "major", "where": "app/a.py:2", "what": "y is off by one -> set it to 3"}


# ------------------------------------------------------------------------------------------------- 1. the contract

def test_a_patch_is_cleaned_to_what_git_apply_reads():
    assert findings.clean_patch(PATCH) == PATCH
    bare = PATCH.replace("--- a/app/a.py", "--- app/a.py").replace("+++ b/app/a.py", "+++ app/a.py")
    assert findings.clean_patch(bare) == PATCH, "a path with no a/ b/ is given one: git apply strips one component"
    fenced = "Here is the fix:\n```diff\n" + PATCH + "```\nThat is all."
    assert findings.clean_patch(fenced) == PATCH
    trailing = PATCH + "This keeps the caller working.\n"
    assert findings.clean_patch(trailing) == PATCH, "prose after the diff is not part of it"
    for bad in ("", "just set y to 3", "--- a/x\n+++ b/x\n", "GIT binary patch\n" + PATCH, PATCH + "+" + "x" * findings.PATCH_CHARS):
        assert findings.clean_patch(bad) == "", bad[:30]


def test_a_patch_counts_its_files_and_changed_lines():
    assert findings.patch_stats(PATCH) == {"files": ["app/a.py"], "lines": 2}
    new = "--- /dev/null\n+++ b/app/n.py\n@@ -0,0 +1,2 @@\n+a\n+b\n"
    assert findings.patch_stats(new) == {"files": ["app/n.py"], "lines": 2}


def test_the_v4_tool_carries_a_patch_and_the_older_tools_are_still_read():
    assert verdict.REVIEW_TOOL == brief.REVIEW_TOOL_NAME == "submit_review_v4"
    assert verdict.REVIEW_TOOL_NAMES == ("submit_review_v4", "submit_review_v3", "submit_review_v2", "submit_review_v1")
    item = verdict.REVIEW_TOOL_SPEC["parameters"]["properties"]["findings"]["items"]
    assert "patch" in item["properties"] and "patch" not in item["required"], "optional: a finding without one is valid"
    ev = {"kind": "ActionEvent", "tool_name": "submit_review_v4", "action": {"state": "changes", "findings": [dict(FOUND, patch=PATCH)]}}
    _state, _summary, (one,) = verdict.review_tool_call(ev)
    assert one["patch"] == PATCH and one["where"] == "app/a.py:2"
    old = {"kind": "ActionEvent", "tool_name": "submit_review_v3", "action": {"state": "changes", "findings": [FOUND]}}
    _state, _summary, (two,) = verdict.review_tool_call(old)
    assert "patch" not in two
    junk = {"kind": "ActionEvent", "tool_name": "submit_review_v4", "action": {"state": "changes", "findings": [dict(FOUND, patch="set y to 3")]}}
    assert "patch" not in verdict.review_tool_call(junk)[2][0], "a patch that is not a diff is dropped, the finding stays"


def test_the_static_json_and_the_text_form_carry_a_patch_too():
    import json
    got = findings.parse_static_review(json.dumps({"verdict": "changes", "findings": [dict(FOUND, patch=PATCH)]}))
    assert got[1][0]["patch"] == PATCH
    text = "```findings\nmajor | app/a.py:2 | y is off by one -> set it to 3\nmajor | app/b.py:4 | no test\n```\n```patch 1\n" + PATCH + "```\n"
    one, two = findings.parse_findings(text)
    assert one["patch"] == PATCH and "patch" not in two
    assert "+y = 3" not in findings.strip_machine_blocks(text), "a patch block is protocol, not prose for the chat"


def test_one_patch_rule_is_stated_by_the_tool_and_the_static_prompt_and_the_brief_stays_short():
    import rigcore.review.static as static
    assert "unified diff" in brief.PATCH_RULE and brief.PATCH_RULE in static.STATIC_REVIEW_SYSTEM and '"patch"' in static.STATIC_REVIEW_SYSTEM
    item = verdict.REVIEW_TOOL_SPEC["parameters"]["properties"]["findings"]["items"]
    assert item["properties"]["patch"]["description"] == brief.PATCH_RULE, "an agent reviewer reads the rule in the tool's schema"
    text = brief.build("main", "task/x-1", ["demo"], "the page lists three rows", "pytest: 12 passed")
    assert len(text.split()) <= 260, len(text.split())          # the same bar as test_reviewer_independence


def test_the_round_history_keeps_the_size_of_a_patch_not_its_text():
    kept = findings.without_patch(dict(FOUND, patch=PATCH))
    assert "patch" not in kept and kept["patch_lines"] == 2
    assert findings.without_patch(FOUND) is FOUND


# ------------------------------------------------------------------------------------------------- 2. the author's round

def test_the_authors_round_carries_the_patch_as_a_diff_and_skips_an_applied_finding():
    other = {"severity": "blocker", "where": "app/b.py:4", "what": "the import fails -> import os"}
    applied = {"severity": "major", "where": "app/c.py:1", "what": "typo -> fix it", "patch": PATCH, "applied": "abc1234"}
    note = fixround.review_fix_note({"review_findings": [applied, dict(FOUND, patch=PATCH), other], "review_last_head": "bbbbbbb2cc"})
    assert "typo" not in note, "the rig applied that one: not the author's"
    lines = note.splitlines()
    assert lines[0].startswith("1. major app/a.py:2") and "patch P1 below" in lines[0]
    assert lines[1].startswith("2. blocker app/b.py:4") and "patch" not in lines[1]
    assert "P1:\n```diff\n" + PATCH + "```" in note and "(bbbbbbb2)" in note
    assert "`git apply`" not in note, "a backticked git write is a command the room's hook refuses"
    assert fixround.review_fix_note({"review_findings": [FOUND]}).count("```") == 0, "an old finding: the note as before"


def test_a_patch_that_does_not_fit_the_round_is_named_not_cut():
    big = "--- a/app/a.py\n+++ b/app/a.py\n@@ -1,1 +1,1 @@\n-" + "x" * 2000 + "\n+" + "y" * 2000 + "\n"
    note = fixround.patches_block([dict(FOUND, patch=big)], "abc")
    assert "P1: too long" in note and "xxxx" not in note


def test_a_recheck_is_told_which_findings_the_rig_applied():
    text = recheck.prior_text([dict(FOUND, applied="cafe1234cafe")])
    assert "applied the reviewer's patch in cafe1234cafe" in text


# ------------------------------------------------------------------------------------------------- 3. what the rig applies

def _row(**extra):
    snap = {"round": 0, "head": "bbbbbbb2", "worse": False, "failed": 0, "files": ["app/a.py", "app/b.py"]}
    return dict({"task": "t-1", "branch": "task/t-1", "projects": ["demo"], "worktree": "/tmp/tree", "round_snapshots": [snap]}, **extra)


def test_judge_applies_the_round_guards_scope_and_the_line_limit():
    outside = PATCH.replace("app/a.py", "lib/far.py")
    wide = PATCH + "@@ -9,2 +9,2 @@\n-a\n-b\n+c\n+d\n"
    found = [dict(FOUND, patch=PATCH), dict(FOUND, where="app/b.py:4", patch=outside), dict(FOUND, where="app/a.py:9", patch=wide),
             {"severity": "major", "where": "app/b.py:1", "what": "x"}, {"severity": "minor", "kind": "refactor", "where": "a", "what": "b"}]
    got = {i["index"]: i["verdict"] for i in patchapply.judge(found, _row(), 4)}
    assert got == {0: "candidate", 1: patchapply.OUTSIDE, 2: patchapply.TOO_BIG, 3: patchapply.NO_PATCH}
    assert rounds.outside_task(["lib/far.py", "app/a.py", "docs/plans/PLAN-t-1.md", "package-lock.json"], _row()["round_snapshots"][0], _row()) \
        == ["lib/far.py"], "the one scope rule: the round guard's own"


def test_the_answer_of_the_script_is_read_per_finding():
    out = "RIG_PATCH_ITEM:0:applied\nRIG_PATCH_ITEM:2:not_clean:error: patch failed: app/a.py:9\nRIG_PATCH:committed:abc123\nRIG_PATCH:done\n"
    assert patchapply.read_answer(out) == ("done", "", "abc123", {0: ("applied", ""), 2: ("not_clean", "error: patch failed: app/a.py:9")})
    assert patchapply.read_answer("RIG_PATCH:skipped:the tree has uncommitted edits")[:2] == ("skipped", "the tree has uncommitted edits")


def _stub_tree(monkeypatch, answer, calls=None):
    import rigcore.canvas as canvas
    import rigcore.gate.refresh as refresh
    import rigcore.notify as notify
    import rigcore.records as records
    monkeypatch.setattr(refresh, "working_now", lambda cid, row, own=(): False)
    monkeypatch.setattr(records, "task_root", lambda cid, project: "/tmp/tree")
    monkeypatch.setattr(notify, "card_note", lambda cid, text, keyboard=None: (calls or []).append(text))

    def post(path, body, **kw):
        (calls if calls is not None else []).append(body["command"])
        return {"stdout": answer}
    monkeypatch.setattr(canvas, "oh_post", post)


def test_shadow_records_what_would_be_applied_and_applies_nothing(bridge, monkeypatch):
    _rebind()
    calls = []
    _stub_tree(monkeypatch, "RIG_PATCH_ITEM:0:clean\nRIG_PATCH:done\n", calls)
    assert patchapply.mode() == "shadow", "the registry's default: measure first"
    bridge.module.save_goal("pa1", _row(review_findings=[dict(FOUND, patch=PATCH)]))
    entry = patchapply.apply_round("pa1", bridge.module.recall_goal("pa1"), "bbbbbbb2", ["m/reviewer"], 1)
    assert entry["state"] == "done" and entry["items"][0]["verdict"] == patchapply.CLEAN and entry["author_round_saved"] is True
    assert "mode=shadow;" in calls[0] and "apply --check --recount" in calls[0]
    row = bridge.module.recall_goal("pa1")
    assert row["review_patch_log"][-1]["items"][0]["verdict"] == "clean"
    assert not row["review_findings"][0].get("applied") and findings.patch_authors(row) == [] and not row.get("patch_rounds")


def test_off_judges_nothing_and_a_round_with_no_patch_is_left_alone(bridge, monkeypatch):
    _rebind()
    calls = []
    _stub_tree(monkeypatch, "", calls)
    bridge.module.save_goal("pa2", _row(review_findings=[FOUND]))
    assert patchapply.apply_round("pa2", bridge.module.recall_goal("pa2"), "bbbbbbb2", [], 1) is None
    conftest.registry().write({"review.patch_apply": "off"}, "test")
    bridge.module.save_goal("pa3", _row(review_findings=[dict(FOUND, patch=PATCH)]))
    assert patchapply.apply_round("pa3", bridge.module.recall_goal("pa3"), "bbbbbbb2", [], 1) is None and calls == []


def test_on_applies_marks_the_finding_names_the_author_and_counts_a_patch_round(bridge, monkeypatch):
    _rebind()
    calls = []
    _stub_tree(monkeypatch, "RIG_PATCH_ITEM:0:applied\nRIG_PATCH:committed:c0ffee1234\nRIG_PATCH:done\n", calls)
    conftest.registry().write({"review.patch_apply": "on"}, "test")
    other = {"severity": "blocker", "where": "app/b.py:4", "what": "the import fails -> import os"}
    bridge.module.save_goal("pa4", _row(review_findings=[dict(FOUND, patch=PATCH), other]))
    entry = patchapply.apply_round("pa4", bridge.module.recall_goal("pa4"), "bbbbbbb2", ["m/reviewer", "m/reviewer", ""], 2)
    row = bridge.module.recall_goal("pa4")
    assert entry["commit"] == "c0ffee1234" and entry["author_round_saved"] is False
    assert row["review_findings"][0]["applied"] == "c0ffee1234" and findings.unapplied(row["review_findings"]) == [other]
    assert findings.patch_authors(row) == ["m/reviewer"] and row["patch_rounds"] == 1
    assert any("c0ffee1234" in str(c) for c in calls), "the card says what the rig did"
    row["patch_rounds"] = 2
    bridge.module.save_goal("pa4", dict(row, review_findings=[dict(FOUND, patch=PATCH)]))
    spent = patchapply.apply_round("pa4", bridge.module.recall_goal("pa4"), "bbbbbbb2", [], 3)
    assert spent["state"] == "skipped" and "spent" in spent["why"], "at most SIDE_CAP rounds of applied patches a task"


def test_a_working_room_or_a_second_project_gets_no_patch(bridge, monkeypatch):
    _rebind()
    import rigcore.gate.refresh as refresh
    _stub_tree(monkeypatch, "RIG_PATCH_ITEM:0:clean\nRIG_PATCH:done\n")
    bridge.module.save_goal("pa5", _row(review_findings=[dict(FOUND, patch=PATCH)], projects=["a", "b"]))
    assert patchapply.apply_round("pa5", bridge.module.recall_goal("pa5"), "bbbbbbb2", [], 1)["state"] == "skipped"
    monkeypatch.setattr(refresh, "working_now", lambda cid, row, own=(): True)
    bridge.module.save_goal("pa6", _row(review_findings=[dict(FOUND, patch=PATCH)]))
    assert patchapply.apply_round("pa6", bridge.module.recall_goal("pa6"), "bbbbbbb2", [], 1)["why"] == "the room is working"


def test_the_recheck_is_not_read_by_the_patchs_author(bridge, monkeypatch):
    _rebind()
    import rigcore.review.independence as independence
    seen = {}

    def choose(author_model, tiers, index, **kw):
        seen.update(kw)
        return {"lane": "review", "model": "m/other"}
    monkeypatch.setattr(independence, "choose_reviewer_lane", choose)
    monkeypatch.setattr(independence, "author_served", lambda cid, row, tiers, rows_fn=None: {"model": "m/author", "source": "spend", "shares": {}, "calls": 1})
    independence.pick_for_task("pa7", {findings.PATCH_AUTHORS_KEY: {"models": ["m/reviewer"]}}, tiers=[], index={}, guard={})
    assert "m/reviewer" in seen["exclude"]


# ------------------------------------------------------------------------------------------------- the landing, end to end

DIFF = """diff --git a/app/a.py b/app/a.py
--- a/app/a.py
+++ b/app/a.py
@@ -1,3 +1,3 @@
 x = 1
-y = 2
+y = 3
 z = 3
"""


def _stub_landing(bridge, monkeypatch, sent):
    import rigcore.review.static as static
    bridge.module.branch_head = lambda cid, project: "bbbbbbb2"
    bridge.module.publish_merge_gate = lambda cid: None
    bridge.module.say_verdict = lambda *a, **k: None
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: sent.append(fixround.review_fix_note(prow)) or True
    monkeypatch.setattr(static, "_branch_diff_and_files", lambda cid, project, branch, cap_chars=0, since=None, info=None: (DIFF, []))


def test_a_landing_whose_every_finding_the_rig_applied_sends_no_round_and_the_next_landing_frees_the_reader(bridge, monkeypatch):
    _rebind()
    sent = []
    _stub_landing(bridge, monkeypatch, sent)
    _stub_tree(monkeypatch, "RIG_PATCH_ITEM:0:applied\nRIG_PATCH:committed:c0ffee1234\nRIG_PATCH:done\n")
    conftest.registry().write({"review.patch_apply": "on"}, "test")
    bridge.module.save_goal("pl1", _row(review_started_head="bbbbbbb2"))
    got = bridge.module.land_review_round("pl1", "review-static", bridge.module.VERDICT_CHANGES, [dict(FOUND, patch=PATCH)], "t",
                                          pick={"model": "m/reviewer", "lane": "review-static"})
    row = bridge.module.recall_goal("pl1")
    assert got == bridge.module.VERDICT_CHANGES and sent == [], "no author round: the rig applied the only finding"
    assert row["review_findings"][0]["applied"] == "c0ffee1234" and "m/reviewer" in findings.patch_authors(row)
    hist = row["review_rounds_history"][-1]["findings"][0]
    assert "patch" not in hist and hist["patch_lines"] == 2
    row["review_started_head"] = "c0ffee1234"
    bridge.module.save_goal("pl1", row)
    bridge.module.land_review_round("pl1", "review", bridge.module.VERDICT_OK, [], "t", pick={"model": "m/other", "lane": "review"})
    assert findings.patch_authors(bridge.module.recall_goal("pl1")) == []


def test_in_shadow_the_author_gets_the_round_with_the_patch_attached(bridge, monkeypatch):
    _rebind()
    sent = []
    _stub_landing(bridge, monkeypatch, sent)
    _stub_tree(monkeypatch, "RIG_PATCH_ITEM:0:clean\nRIG_PATCH:done\n")
    bridge.module.save_goal("pl2", _row(review_started_head="bbbbbbb2"))
    bridge.module.land_review_round("pl2", "review", bridge.module.VERDICT_CHANGES, [dict(FOUND, patch=PATCH)], "t", pick={"model": "m/reviewer"})
    (note,) = sent
    assert "patch P1 below" in note and "```diff\n" + PATCH in note
    assert bridge.module.recall_goal("pl2")["review_patch_log"][-1]["author_round_saved"] is True


# ------------------------------------------------------------------------------------------------- the script against a real repository

@pytest.mark.skipif(not __import__("shutil").which("git"), reason="needs git")
@pytest.mark.parametrize("run_mode", ["shadow", "on"])
def test_the_script_applies_a_patch_with_wrong_hunk_counts_on_the_reviewed_head_only(tmp_path, run_mode):
    repo = tmp_path / "r"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "a.py").write_text("x = 1\ny = 2\nz = 3\n")

    def git(*args):
        return subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True, text=True, check=True).stdout.strip()
    git("init", "-q", "-b", "task/t-1")
    git("-c", "user.name=t", "-c", "user.email=t@t", "add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
    head = git("rev-parse", "HEAD")
    sloppy = PATCH.replace("@@ -1,3 +1,3 @@", "@@ -1,4 +1,9 @@")          # a model's hunk counts are often wrong: --recount
    run = lambda cmd: subprocess.run(conftest.bash_argv(cmd), capture_output=True, text=True).stdout   # noqa: E731
    out = run(patchapply.apply_script(str(repo), "task/t-1", head, run_mode, [(0, sloppy), (1, PATCH.replace("y = 2", "q = 9"))], "review: test"))
    state, why, commit, items = patchapply.read_answer(out)
    assert items[1][0] == "not_clean", out
    if run_mode == "shadow":
        assert items[0] == ("clean", "") and not commit and git("rev-parse", "HEAD") == head
        assert (repo / "app" / "a.py").read_text() == "x = 1\ny = 2\nz = 3\n"
    else:
        assert items[0] == ("applied", "") and commit == git("rev-parse", "HEAD") != head
        assert (repo / "app" / "a.py").read_text() == "x = 1\ny = 3\nz = 3\n" and git("status", "--porcelain") == ""
        moved = run(patchapply.apply_script(str(repo), "task/t-1", head, run_mode, [(0, PATCH)], "review: again"))
        assert patchapply.read_answer(moved)[:2] == ("skipped", "the branch is no longer at the reviewed head")
