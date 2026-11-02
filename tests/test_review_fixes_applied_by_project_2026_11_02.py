"""rig-review-2026-11-02-a-project-applies-the-reviewers-own-fixes-by-default.

Owner, 2026-11-02: a project setting, on by default - the reviewer that knows what to do right now should do it at once. The week before:
26 fix rounds (median 91 changed lines) while 12 of 94 agent findings and 0 of 68 static ones carried a patch, and every improvement became a
separate task after the merge. Now:

1. `project.review_fixes` (a project key, on by default, the Projects page's flag) is the one switch; the rig-wide `review.patch_apply` is gone;
2. an improvement carries its patch like a finding (`submit_review_v5`, the static JSON), and the brief asks for a patch with every small exact fix;
3. with the setting on, a round's clean small patches of findings AND improvements go in ONE commit of the rig's; they are marked applied (no author
   round, no improvement task), the gate is published after the commit and the re-check of that commit is not read by the patch's author;
4. with it off nothing is applied (the shadow log still records every round); a patch that is not clean, too big or outside the task's files is
   never applied and goes the old way.
"""
import os
import subprocess

import pytest

import conftest

MODULES = {"findings": "rigcore.findings", "brief": "rigcore.review.brief", "improve": "rigcore.review.improvements",
           "patchapply": "rigcore.review.patchapply", "recheck": "rigcore.review.recheck", "verdict": "rigcore.review.verdict"}


def _rebind():
    """The `bridge` fixture imports rigcore afresh: read (and stub) the modules it loaded."""
    import importlib
    for name, module in MODULES.items():
        globals()[name] = importlib.import_module(module)


_rebind()

PATCH = """--- a/app/a.py
+++ b/app/a.py
@@ -1,3 +1,3 @@
 x = 1
-y = 2
+y = 3
 z = 3
"""
NICER = """--- a/app/a.py
+++ b/app/a.py
@@ -3,1 +3,1 @@
-z = 3
+z = 3  # the third
"""
FOUND = {"severity": "major", "where": "app/a.py:2", "what": "y is off by one -> set it to 3"}
NOTE = {"kind": "readability", "where": "app/a.py:3", "what": "z says nothing -> name what it is"}
DIFF = """diff --git a/app/a.py b/app/a.py
--- a/app/a.py
+++ b/app/a.py
@@ -1,3 +1,3 @@
 x = 1
-y = 2
+y = 3
 z = 3
"""


# ------------------------------------------------------------------------------------------------- 1. the one switch

def test_the_project_setting_is_on_by_default_and_the_rig_wide_mode_is_gone():
    reg = conftest.registry()
    item = reg.BY_KEY["project.review_fixes"]
    assert (item.kind, item.default, item.scope) == ("bool", True, "project")
    assert "review.patch_apply" not in reg.BY_KEY, "a replacement deletes what it replaces"
    assert reg.get("project.review_fixes", "nobody-set-this") is True
    assert reg.project_entry("old", {"old": "auto-merge"}) == ("auto-merge", 1, False), "an old store's entries read as they did"


def test_off_is_stored_in_the_projects_entry_and_on_again_leaves_the_shape_it_had():
    reg = conftest.registry()
    reg.write({"project.level": "auto-merge"}, "panel", "kontrl")
    assert reg.write({"project.review_fixes": False}, "panel", "kontrl") == ({"project.review_fixes": False}, {})
    assert reg.projects()["kontrl"] == {"level": "auto-merge", "parallel_rooms": 1, "parallel_safe": False, "review_fixes": False}
    assert reg.get("project.review_fixes", "kontrl") is False and reg.get("project.level", "kontrl") == "auto-merge"
    reg.write({"project.review_fixes": True}, "panel", "kontrl")
    assert reg.projects()["kontrl"] == "auto-merge", "on is the default: not stored"
    reg.write({"project.review_fixes": False}, "panel", "vicus")
    reg.write({"project.review_fixes": True}, "panel", "vicus")
    assert "vicus" not in reg.projects()


def test_the_projects_page_shows_the_flag_in_both_languages():
    page = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel", "pages", "projects.html"), encoding="utf-8").read()
    assert 'review_fixes: "fixes__"' in page and 'flagHtml("review_fixes"' in page
    assert page.count("pol_fixes:") == 2 and page.count("pol_fixes_hint:") == 2
    assert not page.split("pol_fixes:")[1].split(",")[0].strip().isascii(), "the first block is Ukrainian"
    import rigcore.common.i18n as i18n
    for lang in ("en", "uk"):
        words = i18n.catalogue(lang)
        assert words["common.settings.project.review_fixes.label"] and words["common.settings.project.review_fixes.hint"], lang
        assert not any(key.startswith("common.settings.review.patch_apply") for key in words), lang
        assert "{m}" in words["review.patch.applied"], lang
    import rigcore.panel.settings as panel
    assert ("fixes__", "project.review_fixes") in panel._PROJECT_FIELDS


# ------------------------------------------------------------------------------------------------- 2. the reviewer is asked for the patch

def test_an_improvement_carries_its_patch_in_the_v5_tool_and_the_static_json():
    import json
    assert verdict.REVIEW_TOOL == brief.REVIEW_TOOL_NAME == "submit_review_v6"
    assert verdict.REVIEW_TOOL_NAMES[:2] == ("submit_review_v6", "submit_review_v5"), "the older tools are still read"
    item = verdict.REVIEW_TOOL_SPEC["parameters"]["properties"]["improvements"]["items"]
    assert item["properties"]["edits"]["description"] == brief.EDITS_RULE and "edits" not in item["required"] and "patch" not in item["properties"]
    ev = {"kind": "ActionEvent", "tool_name": "submit_review_v5", "action": {"state": "ok", "improvements": [dict(NOTE, patch=NICER)]}}
    (one,) = verdict.review_tool_call(ev)[2]
    assert one["kind"] == "readability" and one["patch"] == NICER
    got = findings.parse_static_review(json.dumps({"verdict": "ok", "findings": [], "improvements": [dict(NOTE, patch=NICER)]}))
    assert got[1][0]["patch"] == NICER


def test_every_reviewer_is_asked_for_a_patch_with_every_small_exact_fix():
    import rigcore.review.static as static
    assert "Give edits whenever" in brief.EDITS_RULE and "Optional" not in brief.EDITS_RULE
    assert "edits:" in brief.FINDING_RULE and "improvements too" in brief.FINDING_RULE
    text = brief.build("main", "task/x-1", ["demo"], "the page lists three rows", "pytest: 12 passed")
    assert brief.FINDING_RULE in text and len(text.split()) <= 260, len(text.split())
    assert brief.EDITS_RULE in static.STATIC_REVIEW_SYSTEM and static.STATIC_REVIEW_SYSTEM.count('"edits"') == 2, "findings and improvements"


# ------------------------------------------------------------------------------------------------- 3. the landing

def _stub(bridge, monkeypatch, answer, seen):
    """The tree, the card and the gate stubbed; `seen` collects the script, the author's round, the cards and what the gate saw when published."""
    import rigcore.canvas as canvas
    import rigcore.gate.refresh as refresh
    import rigcore.notify as notify
    import rigcore.records as records
    import rigcore.review.fixround as fixround
    import rigcore.review.static as static
    monkeypatch.setattr(refresh, "working_now", lambda cid, row, own=(): False)
    monkeypatch.setattr(records, "task_root", lambda cid, project: "/tmp/tree")
    monkeypatch.setattr(notify, "card_note", lambda cid, text, keyboard=None: seen.setdefault("notes", []).append(text))
    def post(path, body, **kw):
        if "RIG_PATCH" not in str(body.get("command")):
            return {}                                       # the task file read and the like: not the patch script
        seen.setdefault("scripts", []).append(body["command"])
        return {"stdout": answer}
    monkeypatch.setattr(canvas, "oh_post", post)
    monkeypatch.setattr(static, "_branch_diff_and_files", lambda cid, project, branch, cap_chars=0, since=None, info=None: (DIFF, []))
    bridge.module.branch_head = lambda cid, project: "bbbbbbb2"
    bridge.module.publish_merge_gate = lambda cid: seen.setdefault("gate", []).append(
        [f.get("applied") for f in (bridge.module.recall_goal(cid) or {}).get("review_findings") or []])
    bridge.module.say_verdict = lambda *a, **k: seen.setdefault("cards", []).append(a)
    bridge.module.auto_fix_round = lambda parent, prow=None, spoken=None: seen.setdefault("sent", []).append(fixround.review_fix_note(prow)) or True


def _row(**extra):
    snap = {"round": 0, "head": "bbbbbbb2", "worse": False, "failed": 0, "files": ["app/a.py"]}
    return dict({"task": "t-1", "branch": "task/t-1", "projects": ["demo"], "worktree": "/tmp/tree", "round_snapshots": [snap],
                 "review_started_head": "bbbbbbb2"}, **extra)


def _land(bridge, cid, verdict_word, raw):
    return bridge.module.land_review_round(cid, "review", verdict_word, raw, "t", pick={"model": "m/reviewer", "lane": "review"})


BOTH = "RIG_PATCH_ITEM:0:applied\nRIG_PATCH_ITEM:1:applied\nRIG_PATCH:committed:c0ffee1234\nRIG_PATCH:done\n"


def test_on_a_round_with_a_finding_and_an_improvement_gets_one_commit_and_no_author_round_and_no_improvement_task(bridge, monkeypatch):
    _rebind()
    seen = {}
    _stub(bridge, monkeypatch, BOTH, seen)
    bridge.module.save_goal("rf1", _row())
    got = _land(bridge, "rf1", bridge.module.VERDICT_CHANGES, [dict(FOUND, patch=PATCH), dict(NOTE, severity="minor", patch=NICER)])
    row = bridge.module.recall_goal("rf1")
    assert got == bridge.module.VERDICT_CHANGES
    (script,) = seen["scripts"]
    assert "mode=on;" in script and script.count("\none ") == 2, "ONE round trip, ONE commit, both patches"
    assert row["review_findings"][0]["applied"] == "c0ffee1234" and "sent" not in seen, "no author round: the rig applied the only finding"
    (note,) = row["review_improvements"]
    assert note["applied"] == "c0ffee1234" and "patch" not in note and note["patch_lines"] == 2, "applied; its patch served this round only"
    assert improve.to_file(row["review_improvements"]) == [], "an applied improvement is no improvement task"
    assert seen["gate"][-1] == ["c0ffee1234"], "the gate is published after the commit, never on the head before it"
    assert "m/reviewer" in findings.patch_authors(row) and row["patch_rounds"] == 1, "the reviewer is the patch's author, never the re-check's reader"
    assert row["review_patch_log"][-1]["items"][1].get("improvement") is True
    assert "c0ffee1234" in seen["notes"][0] and "app/a.py:3" in seen["notes"][0], "the card says what the rig did"
    st = recheck.state(row, "c0ffee1234")
    assert st["since"] == "bbbbbbb2" and "applied the reviewer's patch in c0ffee1234" in recheck.prior_text(st["prior"])
    assert any(p.get("kind") == "readability" for p in st["prior"]), "the re-check is told which improvement the rig applied too"


def test_on_an_approval_with_an_improvement_patch_commits_it_and_waits_for_the_recheck(bridge, monkeypatch):
    _rebind()
    seen = {}
    _stub(bridge, monkeypatch, "RIG_PATCH_ITEM:0:applied\nRIG_PATCH:committed:c0ffee1234\nRIG_PATCH:done\n", seen)
    bridge.module.save_goal("rf2", _row())
    got = _land(bridge, "rf2", bridge.module.VERDICT_OK, [dict(NOTE, severity="minor", patch=NICER)])
    row = bridge.module.recall_goal("rf2")
    assert got == bridge.module.VERDICT_OK and row["review_ok_head"] == "bbbbbbb2", "the approval stays bound to the head it judged"
    assert row["review_improvements"][0]["applied"] == "c0ffee1234" and findings.patch_authors(row) == ["m/reviewer"]
    assert "cards" not in seen, "no verdict card for a head the rig has moved: the card note and the re-check speak"


def test_off_applies_nothing_records_the_round_and_the_old_way_stands(bridge, monkeypatch):
    _rebind()
    seen = {}
    _stub(bridge, monkeypatch, "RIG_PATCH_ITEM:0:clean\nRIG_PATCH_ITEM:1:clean\nRIG_PATCH:done\n", seen)
    conftest.registry().write({"project.review_fixes": False}, "test", "demo")
    bridge.module.save_goal("rf3", _row())
    _land(bridge, "rf3", bridge.module.VERDICT_CHANGES, [dict(FOUND, patch=PATCH), dict(NOTE, severity="minor", patch=NICER)])
    row = bridge.module.recall_goal("rf3")
    assert "mode=shadow;" in seen["scripts"][0]
    (sent,) = seen["sent"]
    assert "patch P1 below" in sent, "the finding goes to the author with its patch"
    assert not row["review_findings"][0].get("applied") and findings.patch_authors(row) == [] and not row.get("patch_rounds")
    (note,) = improve.to_file(row["review_improvements"])
    assert note["where"] == "app/a.py:3" and "patch" not in note, "the improvement waits for its task, as before"
    entry = row["review_patch_log"][-1]
    assert entry["mode"] == "shadow" and [i["verdict"] for i in entry["items"]] == ["clean", "clean"]


@pytest.mark.parametrize("case", ["not_clean", "too_big", "outside"])
def test_a_patch_not_clean_too_big_or_outside_the_task_is_never_applied(bridge, monkeypatch, case):
    _rebind()
    seen = {}
    _stub(bridge, monkeypatch, "RIG_PATCH_ITEM:0:not_clean:error: patch failed\nRIG_PATCH_ITEM:1:not_clean:error: patch failed\nRIG_PATCH:done\n", seen)
    finding, note = dict(FOUND, patch=PATCH), dict(NOTE, severity="minor", patch=NICER)
    if case == "too_big":
        wide = "".join("-a%d\n+b%d\n" % (n, n) for n in range(20))
        finding = dict(FOUND, patch=PATCH + "@@ -9,20 +9,20 @@\n" + wide)
        note = dict(note, patch=NICER + "@@ -9,20 +9,20 @@\n" + wide)
    elif case == "outside":
        finding = dict(FOUND, patch=PATCH.replace("app/a.py", "lib/far.py"))
        note = dict(note, patch=NICER.replace("app/a.py", "lib/far.py"))
    bridge.module.save_goal("rf4", _row())
    _land(bridge, "rf4", bridge.module.VERDICT_CHANGES, [finding, note])
    row = bridge.module.recall_goal("rf4")
    verdicts = [i["verdict"] for i in row["review_patch_log"][-1]["items"]]
    assert verdicts == [case, case], verdicts
    assert len(seen["sent"]) == 1 and not row["review_findings"][0].get("applied"), "the finding goes to the author"
    assert len(improve.to_file(row["review_improvements"])) == 1, "the improvement is filed after the merge"
    assert ("scripts" in seen) == (case == "not_clean"), "only a candidate is tried in the tree"


# ------------------------------------------------------------------------------------------------- the script against a real repository

@pytest.mark.skipif(not __import__("shutil").which("git"), reason="needs git")
def test_the_finding_and_the_improvement_land_in_one_commit_of_the_rig(tmp_path):
    repo = tmp_path / "r"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "a.py").write_text("x = 1\ny = 2\nz = 3\n")

    def git(*args):
        return subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True, text=True, check=True).stdout.strip()
    git("init", "-q", "-b", "task/t-1")
    git("-c", "user.name=t", "-c", "user.email=t@t", "add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
    head = git("rev-parse", "HEAD")
    out = subprocess.run(conftest.bash_argv(patchapply.apply_script(str(repo), "task/t-1", head, "on", [(0, PATCH), (1, NICER)], "review: test")),
                         capture_output=True, text=True).stdout
    state, _why, commit, items = patchapply.read_answer(out)
    assert state == "done" and items == {0: ("applied", ""), 1: ("applied", "")}, out
    assert commit == git("rev-parse", "HEAD") and git("rev-list", "--count", head + "..HEAD") == "1"
    assert (repo / "app" / "a.py").read_text() == "x = 1\ny = 3\nz = 3  # the third\n"
    assert git("log", "-1", "--format=%an") == "rig-review"
