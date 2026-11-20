"""rig-review-2026-11-02-a-reviewers-fix-is-a-find-and-replace-not-a-diff: a reviewer's fix is `edits: [{file, find, replace}]`, the rig builds the unified diff itself
from the reviewed head's files (the `patch` a model wrote had wrong line numbers: "patch does not apply") and the existing judge/apply path takes it from there.
"""
import subprocess

import conftest

import pytest

import rigcore.findings as findings
import rigcore.review.brief as brief
import rigcore.review.patchapply as patchapply
import rigcore.review.verdict as verdict

A_PY = "x = 1\ny = 2\nz = 3\n"
EDIT = {"file": "app/a.py", "find": "y = 2", "replace": "y = 3"}
FOUND = {"severity": "major", "where": "app/a.py:2", "what": "y is off by one -> set it to 3"}


def _rebind():
    """The `bridge` fixture imports rigcore afresh: a test that uses it reads (and stubs) the modules it loaded."""
    import importlib
    global findings, patchapply
    findings = importlib.import_module("rigcore.findings")
    patchapply = importlib.import_module("rigcore.review.patchapply")


def test_edits_are_cleaned_and_ride_with_the_finding_next_to_a_patch():
    assert findings.clean_edits([EDIT, {"file": "", "find": "a", "replace": "b"}, {"file": "f", "find": " ", "replace": "b"}, "junk", {"file": "f", "find": "a"}]) == [EDIT]
    assert findings.clean_edits([{"file": "f", "find": "a" * 7000, "replace": "b"}]) == [], "over the size cap: no edits"
    assert findings.with_patch(dict(FOUND), "", [EDIT])["edits"] == [EDIT]
    assert "edits" not in findings.with_patch(dict(FOUND), "set y to 3", None)
    assert findings.without_patch(findings.with_patch(dict(FOUND), "", [EDIT])) == dict(FOUND, edits_n=1), "the round history keeps the count, not the text"


def test_build_patch_makes_a_diff_git_reads_and_names_a_find_that_is_not_once():
    patch, why = findings.build_patch([EDIT], {"app/a.py": A_PY}.get)
    assert why == "" and patch.startswith("--- a/app/a.py\n+++ b/app/a.py\n@@ -1,3 +1,3 @@\n") and "-y = 2\n+y = 3\n" in patch
    assert findings.patch_stats(patch) == {"files": ["app/a.py"], "lines": 2}
    assert findings.build_patch([dict(EDIT, find="q = 9")], {"app/a.py": A_PY}.get)[1].startswith("find_missing")
    assert findings.build_patch([dict(EDIT, find="= ")], {"app/a.py": A_PY}.get)[1].startswith("find_ambiguous")
    assert findings.build_patch([dict(EDIT, file="app/none.py")], {"app/a.py": A_PY}.get)[1].startswith("file_missing")
    assert findings.build_patch([dict(EDIT, file="../x")], {"../x": A_PY}.get)[1].startswith("file_missing"), "a path out of the tree is refused"
    assert findings.build_patch([dict(EDIT, replace="y = 2")], {"app/a.py": A_PY}.get) == ("", "no_change")
    two = findings.build_patch([EDIT, {"file": "app/a.py", "find": "z = 3", "replace": "z = 4"}], {"app/a.py": A_PY}.get)[0]
    assert two.count("@@ ") == 1 and "+z = 4" in two, "edits of one file make one diff"


def test_a_file_without_a_final_newline_and_a_crlf_file_are_diffed_too():
    patch = findings.build_patch([{"file": "f", "find": "b", "replace": "c"}], {"f": "a\nb"}.get)[0]
    assert "\\ No newline at end of file" in patch and "-b\n" in patch and "+c\n" in patch
    crlf = findings.build_patch([{"file": "f", "find": "a\nb", "replace": "a\nc"}], {"f": "a\r\nb\r\n"}.get)
    assert crlf[1] == "" and "+c\r\n" in crlf[0]


def test_judge_names_the_edits_and_the_reason_a_diff_could_not_be_built():
    row = {"round_snapshots": [{"round": 0, "head": "h", "worse": False, "failed": 0, "files": ["app/a.py"]}], "task": "t-1", "branch": "task/t-1"}
    patch = findings.build_patch([EDIT], {"app/a.py": A_PY}.get)[0]
    found = [dict(FOUND, edits=[EDIT], patch=patch), dict(FOUND, edits=[EDIT], edit_error="find_missing: app/a.py")]
    one, two = patchapply.judge(found, row, 40)
    assert one["verdict"] == "candidate" and one["edits"] is True
    assert two["verdict"] == patchapply.NOT_CLEAN and two["why"].startswith("find_missing") and two["edits"] is True


def test_the_v6_tool_takes_edits_and_every_older_tool_is_still_read():
    assert verdict.REVIEW_TOOL == brief.REVIEW_TOOL_NAME == "submit_review_v6" and "submit_review_v5" in verdict.REVIEW_TOOL_NAMES
    for part in ("findings", "improvements"):
        props = verdict.REVIEW_TOOL_SPEC["parameters"]["properties"][part]["items"]["properties"]
        assert props["edits"]["description"] == brief.EDITS_RULE and set(props["edits"]["items"]["required"]) == {"file", "find", "replace"}
    ev = {"kind": "ActionEvent", "tool_name": "submit_review_v6",
          "action": {"state": "changes", "findings": [dict(FOUND, edits=[EDIT])], "improvements": [{"kind": "refactor", "where": "app/a.py:1", "what": "w -> c", "edits": [EDIT]}]}}
    _state, _summary, (one, two) = verdict.review_tool_call(ev)
    assert one["edits"] == [EDIT] and two["edits"] == [EDIT] and two["kind"] == "refactor"
    old = dict(ev, tool_name="submit_review_v5", action={"state": "changes", "findings": [dict(FOUND, patch="--- a/app/a.py\n+++ b/app/a.py\n@@ -1 +1 @@\n-x\n+y\n")]})
    assert verdict.review_tool_call(old)[2][0]["patch"], "the old `patch` is still read"
    import rigcore.review.static as static
    import json
    got = findings.parse_static_review(json.dumps({"verdict": "changes", "findings": [dict(FOUND, edits=[EDIT])]}))
    assert got[1][0]["edits"] == [EDIT] and brief.EDITS_RULE in static.STATIC_REVIEW_SYSTEM
    assert len(brief.build("main", "task/x-1", ["demo"], "the page lists three rows", "pytest: 12 passed").split()) <= 260


def _row(**extra):
    snap = {"round": 0, "head": "bbbbbbb2", "worse": False, "failed": 0, "files": ["app/a.py", "app/b.py"]}
    return dict({"task": "t-1", "branch": "task/t-1", "projects": ["demo"], "worktree": "/tmp/tree", "round_snapshots": [snap]}, **extra)


def _stub_tree(monkeypatch, answers, calls):
    import rigcore.canvas as canvas
    import rigcore.gate.refresh as refresh
    import rigcore.notify as notify
    import rigcore.records as records
    monkeypatch.setattr(refresh, "working_now", lambda cid, row, own=(): False)
    monkeypatch.setattr(records, "task_root", lambda cid, project: "/tmp/tree")
    monkeypatch.setattr(notify, "card_note", lambda cid, text, keyboard=None: None)

    def post(path, body, **kw):
        calls.append(body["command"])
        return {"stdout": answers("RIG_FILE" if "RIG_FILE" in body["command"] else "RIG_PATCH")}
    monkeypatch.setattr(canvas, "oh_post", post)


def _answers(kind):
    import base64
    if kind == "RIG_FILE":
        return "RIG_FILE:0:=%s\nRIG_FILE:done\n" % base64.b64encode(A_PY.encode()).decode()
    return "RIG_PATCH_ITEM:0:applied\nRIG_PATCH:committed:c0ffee1234\nRIG_PATCH:done\n"


def test_a_round_whose_edit_finds_its_text_once_is_applied_by_the_existing_path(bridge, monkeypatch):
    _rebind()
    calls = []
    _stub_tree(monkeypatch, _answers, calls)
    bridge.module.save_goal("fr1", _row(review_findings=[dict(FOUND, edits=[EDIT])]))
    entry = patchapply.apply_round("fr1", bridge.module.recall_goal("fr1"), "bbbbbbb2", ["m/reviewer"], 1)
    assert entry["commit"] == "c0ffee1234" and entry["items"][0]["verdict"] == "applied" and entry["items"][0]["edits"] is True
    assert "cat-file" in calls[0] and "apply --check --recount" in calls[1], "the files are read at the reviewed head, then the old judge/apply script runs"
    row = bridge.module.recall_goal("fr1")
    assert row["review_findings"][0]["applied"] == "c0ffee1234" and "edits" not in row["review_findings"][0] and "+y = 3" in row["review_findings"][0]["patch"]


def test_a_round_whose_find_is_missing_or_ambiguous_is_not_clean_and_runs_no_apply(bridge, monkeypatch):
    _rebind()
    calls = []
    _stub_tree(monkeypatch, _answers, calls)
    bridge.module.save_goal("fr2", _row(review_findings=[dict(FOUND, edits=[dict(EDIT, find="q = 9")]), dict(FOUND, where="app/a.py:3", edits=[dict(EDIT, find="= ")])]))
    entry = patchapply.apply_round("fr2", bridge.module.recall_goal("fr2"), "bbbbbbb2", [], 1)
    assert [(i["verdict"], i["why"].split(":")[0]) for i in entry["items"]] == [("not_clean", "find_missing"), ("not_clean", "find_ambiguous")]
    assert len(calls) == 1 and "cat-file" in calls[0] and not entry["commit"], "nothing applied, no `git apply` call"


def test_an_improvement_with_edits_is_judged_like_a_findings(bridge, monkeypatch):
    _rebind()
    calls = []
    _stub_tree(monkeypatch, _answers, calls)
    imp = {"severity": "minor", "kind": "refactor", "where": "app/a.py:2", "what": "w -> c", "round": 1, "edits": [EDIT]}
    bridge.module.save_goal("fr3", _row(review_improvements=[imp]))
    entry = patchapply.apply_round("fr3", bridge.module.recall_goal("fr3"), "bbbbbbb2", [], 1)
    assert entry["items"][0]["improvement"] is True and entry["items"][0]["verdict"] == "applied"
    kept = bridge.module.recall_goal("fr3")["review_improvements"][0]
    assert kept["applied"] == "c0ffee1234" and "edits" not in kept and "patch" not in kept


@pytest.mark.skipif(not __import__("shutil").which("git"), reason="needs git")
def test_the_rig_built_diff_applies_to_a_real_repository(tmp_path, monkeypatch):
    """The shell read of the reviewed head's file, the built diff, and `git apply --check --recount` of the existing script, against real git."""
    canvas = patchapply._canvas    # the canvas THIS patchapply calls: after a `bridge` fixture purged sys.modules, `import rigcore.canvas` gives a different module
    repo = tmp_path / "r"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "a.py").write_text(A_PY)

    def git(*args):
        return subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True, text=True, check=True).stdout.strip()
    git("init", "-q", "-b", "task/t-1")
    git("-c", "user.name=t", "-c", "user.email=t@t", "add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
    head = git("rev-parse", "HEAD")
    monkeypatch.setattr(canvas, "oh_post", lambda path, body, **kw: {"stdout": subprocess.run(conftest.bash_argv(body["command"]), capture_output=True, text=True).stdout})
    got = patchapply.read_files(str(repo), head, ["app/a.py", "app/none.py"])
    assert got == {"app/a.py": A_PY, "app/none.py": None}
    (one,) = patchapply.build_edits(str(repo), head, [dict(FOUND, edits=[EDIT])])
    out = subprocess.run(conftest.bash_argv(patchapply.apply_script(str(repo), "task/t-1", head, "on", [(0, one["patch"])], "review: test")), capture_output=True, text=True).stdout
    assert patchapply.read_answer(out)[3][0] == ("applied", ""), out
    assert (repo / "app" / "a.py").read_text() == "x = 1\ny = 3\nz = 3\n"
