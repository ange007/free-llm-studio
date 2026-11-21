"""A not-ready draft offers the fix its check asks for (owner, 2026-11-02; docs/TASKS/done/rig-panel-2026-11-02-a-not-ready-draft-offers-the-fix-its-check-asks-for.md).

Measured the same day: the edit door (`POST /api/dash/task-edit`, `rigcore.panel.taskedit`) wrote only title, goal, acceptance, severity and depends_on, so two
agents fixing 45 not-ready drafts could fix 7 (most findings are in `evidence`); and one edit of a kontrl task took about two minutes, 110 s of it the scratch
worktree `split.commit_files` checked out and removed over the NFS projects share (88 s + 22 s for 1878 files; the commit itself 1 s). Here: the commit is made
with no checkout, the door writes `evidence` / `files` / `check` and answers what the readiness check reads in the file as written, and "suggest a fix"
(`POST /api/dash/task-fix-suggest`, `rigcore.panel.taskfix`) drafts an edit with the lead lane (stubbed), checks it again, writes nothing, and its answer goes
through the door unchanged. The buttons are taskctl.js's, walked in node. Tier 1: scratch trees and real git, no host.
"""
import json
import os
import re
import shutil
import subprocess

import pytest

import conftest
import rigcore.common.taskready as ready
from rigcore import split
from rigcore.panel import taskedit, taskfix

PANEL = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "review-panel")
TASK = "demo-7-widget"
DRAFT = ("---\nid: %s\nproject: demo\nseverity: minor\nevidence:\n  - \"src/widget.py:3 counts each item once\"\nacceptance: \"the widget counts every item twice\"\n"
         "---\n\n# The widget counts twice\n\nMake `count` in src/widget.py count each item twice.\n") % TASK
FIXED = {"acceptance": "tests/test_widget.py::test_counts_twice fails before the change and passes after it, and the rest of tests/test_widget.py stays green.",
         "files": "src/widget.py, tests/test_widget.py"}


def _git(root, *args):
    done = subprocess.run(["git", "-c", "safe.directory=" + str(root), "-C", str(root)] + list(args), capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _repo(root, files):
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8", newline="\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "add", "-A")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "init")
    return root


@pytest.fixture
def demo(tmp_path, monkeypatch):
    """The `demo` project under a scratch projects root, bound as the panel sees it: a draft whose only finding is `no_check`, a queued task, the code and a test."""
    root = _repo(tmp_path / "projects" / "demo", {
        "src/widget.py": "def count(items):\n    # one per item\n    return len(items)\n",
        "tests/test_widget.py": "from src.widget import count\n\n\ndef test_counts():\n    assert count([1]) == 1\n",
        "docs/TASKS/proposed/%s.md" % TASK: DRAFT,
        "docs/TASKS/demo-0-queued.md": "---\nid: demo-0-queued\nseverity: minor\nacceptance: \"tests/test_widget.py::test_counts passes\"\n---\n\n# Queued\n",
    })
    monkeypatch.setattr(taskedit._legacy_panel, "_BOUND", {"PROJECTS_ROOT": str(tmp_path / "projects"), "known_projects": lambda: ["demo"], "_CACHE": {}})
    return root


def _draft_text(root, task=TASK):
    return (root / "docs" / "TASKS" / "proposed" / (task + ".md")).read_text(encoding="utf-8")


def _codes(found):
    """The refusing codes of findings: rows (`note` said) or the check's own answer (`taskready.WARNINGS`)."""
    return [item["code"] for item in found if not item.get("note", item["code"] in ready.WARNINGS)]


# ------------------------------------------------------------------ the commit path: no checkout


def test_a_commit_is_built_with_no_checkout_keeps_a_files_mode_and_lands_by_fast_forward(tmp_path):
    root = _repo(tmp_path / "proj", {"docs/TASKS/t1.md": "---\nid: t1\n---\n\n# T1\n", "run.sh": "#!/bin/sh\necho one\n"})
    _git(root, "update-index", "--chmod=+x", "run.sh")
    _git(root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "exec")
    os.chmod(str(root / "run.sh"), 0o755)
    files = {"docs/TASKS/t1.md": None, "docs/TASKS/done/t1.md": "---\nid: t1\nstatus: done\n---\n\n# T1\n", "run.sh": "#!/bin/sh\necho two\n"}
    sha, why = split.commit_files(str(root), str(tmp_path), "owner-edit-t1", files, "task: t1 moved by the owner", author=("owner", "owner@panel"))
    assert why == "" and sha == _git(root, "rev-parse", "HEAD").strip(), why
    assert _git(root, "log", "-1", "--format=%an|%ae|%cn|%s").strip() == "owner|owner@panel|owner|task: t1 moved by the owner"
    rows = {tuple(line.split("\t")) for line in _git(root, "show", "--no-renames", "--name-status", "--format=", "HEAD").strip().splitlines()}
    assert rows == {("M", "run.sh"), ("D", "docs/TASKS/t1.md"), ("A", "docs/TASKS/done/t1.md")}, rows
    assert _git(root, "ls-files", "-s", "run.sh").split()[0] == "100755", "a file keeps its mode"
    assert (root / "docs" / "TASKS" / "done" / "t1.md").read_text(encoding="utf-8").startswith("---\nid: t1\nstatus: done") and not (root / "docs" / "TASKS" / "t1.md").exists()
    assert _git(root, "status", "--porcelain").strip() == "", "the checkout moved with the branch (ff-only) and is clean"
    assert not (tmp_path / ".worktrees").exists() and _git(root, "worktree", "list").count("\n") == 1, "no scratch worktree was made"
    sha, why = split.commit_files(str(root), str(tmp_path), "again", {"run.sh": "#!/bin/sh\necho two\n"}, "same bytes")
    assert sha == "" and "nothing to commit" in why
    assert _git(root, "log", "-1", "--format=%an").strip() == "owner"


def test_the_default_author_is_the_dispatchers_and_a_dirty_file_is_still_refused(tmp_path):
    root = _repo(tmp_path / "proj", {"docs/TASKS/t1.md": "---\nid: t1\n---\n\n# T1\n"})
    assert split.commit_files(str(root), str(tmp_path), "k", {"docs/TASKS/t1.md": "---\nid: t1\nx: 1\n---\n\n# T1\n"}, "rig write")[1] == ""
    assert _git(root, "log", "-1", "--format=%an|%ae").strip() == "rig-autodispatch|rig-autodispatch@rig"
    (root / "docs" / "TASKS" / "t1.md").write_text("edited by hand\n", encoding="utf-8")
    assert split.commit_files(str(root), str(tmp_path), "k", {"docs/TASKS/t1.md": "x\n"}, "m") == ("", "docs/TASKS/t1.md has uncommitted edits")


# ------------------------------------------------------------------ the edit door: evidence, files, check


def test_the_door_writes_evidence_files_and_check_the_one_writers_way_and_rechecks(demo):
    text = DRAFT.replace("src/widget.py:3 counts", "docs/gone.md:3 counts")
    (demo / "docs" / "TASKS" / "proposed" / (TASK + ".md")).write_text(text, encoding="utf-8")
    _git(demo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", "gone")
    assert _codes(taskedit.read_form("demo", TASK)[0]["ready"]) == ["evidence_missing", "no_check"]
    edit = {"project": "demo", "task": TASK, "evidence": ["src/widget.py:3 counts each item once", "  ", "tests/test_widget.py:4   asserts one per item"],
            "files": ["src/widget.py", "tests/test_widget_twice.py"], "check": "  npx   vitest run   tests/test_widget_twice.py "}
    body, status = taskedit.apply(edit)
    assert status == 200 and body["ok"] and body["changed"] == ["check", "evidence", "files"], body
    assert _codes(body["ready"]) == [], "the answer says what the readiness check reads in the file as written"
    written = _draft_text(demo)
    assert "evidence:\n  - \"src/widget.py:3 counts each item once\"\n  - \"tests/test_widget.py:4 asserts one per item\"\nacceptance:" in written, written
    assert "\nfiles: src/widget.py, tests/test_widget_twice.py\ncheck: npx vitest run tests/test_widget_twice.py\n---\n" in written, "a new field goes at the end, files in its comma shape"
    assert _git(demo, "log", "-1", "--format=%an|%s").strip() == "owner|task: %s edited by the owner" % TASK
    form = taskedit.read_form("demo", TASK)[0]
    assert (form["evidence"][0], form["files"], form["check"]) == ("src/widget.py:3 counts each item once", ["src/widget.py", "tests/test_widget_twice.py"], "npx vitest run tests/test_widget_twice.py")
    assert taskedit.apply(dict(edit))[0]["code"] == "unchanged", "the same values, normalised, change nothing"
    body, status = taskedit.apply({"project": "demo", "task": TASK, "check": "", "files": "src/widget.py"})
    assert status == 200 and "\ncheck:" not in _draft_text(demo) and "\nfiles: src/widget.py\n" in _draft_text(demo), "an empty value removes the field"


def test_the_door_refuses_a_path_out_of_the_project_too_much_evidence_and_a_held_tree(demo):
    head = _git(demo, "rev-parse", "HEAD")
    for edit, code in (({"files": "src/widget.py, ../other/x.py"}, "bad_files"), ({"files": "/etc/rig.conf"}, "bad_files"),
                       ({"evidence": ["fact %d" % n for n in range(taskedit.MAX_ITEMS + 1)]}, "bad_evidence"), ({"check": "x" * (taskedit.MAX_ITEM + 1)}, "bad_check")):
        body, status = taskedit.apply(dict({"project": "demo", "task": TASK}, **edit))
        assert (status, body["code"]) == (400, code), (edit, body)
        assert body["error"] and "panel.taskedit" not in body["error"], "said in words from the catalogue"
    _git(demo, "checkout", "-q", "--detach")
    body, status = taskedit.apply({"project": "demo", "task": TASK, "evidence": ["src/widget.py:3"]})
    assert (status, body["code"]) == (409, "held")
    assert _git(demo, "rev-parse", "HEAD") == head and _draft_text(demo) == DRAFT


# ------------------------------------------------------------------ suggest a fix: the lead lane drafts, the server checks, nothing is written


def test_a_no_check_draft_gets_a_ready_diff_that_names_a_test_file_and_nothing_is_written(demo):
    assert _codes(ready.check_ready_text(str(demo), DRAFT)) == ["no_check"]
    asked = []

    def lead(system, user, task, deadline):
        asked.append((system, user, task))
        return "Here it is:\n```json\n" + json.dumps(FIXED) + "\n```"

    head = _git(demo, "rev-parse", "HEAD")
    body, status = taskfix.suggest({"project": "demo", "task": TASK}, complete=lead)
    assert status == 200 and body["ok"] and body["ready"] is True and _codes(body["findings"]) == [], body
    assert body["changed"] == ["acceptance", "files"] and "tests/test_widget.py" in body["fields"]["acceptance"]
    assert _codes(body["was"]) == ["no_check"]
    assert "+acceptance: \"tests/test_widget.py::test_counts_twice" in body["diff"] and "-acceptance: \"the widget counts every item twice\"" in body["diff"]
    assert "+files: src/widget.py, tests/test_widget.py" in body["diff"] and body["diff"].startswith("--- a/docs/TASKS/proposed/%s.md" % TASK)
    assert _git(demo, "rev-parse", "HEAD") == head and _draft_text(demo) == DRAFT and _git(demo, "status", "--porcelain") == "", "dry: nothing written"
    [(system, user, task)] = asked
    assert task == TASK and "JSON" in system and "acceptance, evidence, files, check" in system
    assert DRAFT.strip() in user and "no_check:" in user and "tests/test_widget.py" in user, "the draft, its finding and the tree's test files"
    applied, status = taskedit.apply(dict({"project": "demo", "task": TASK}, **body["fields"]))
    assert status == 200 and applied["changed"] == ["acceptance", "files"] and _codes(applied["ready"]) == [], "the owner's apply is the edit door"
    assert _codes(ready.check_ready_text(str(demo), _draft_text(demo))) == [] and _git(demo, "log", "-1", "--format=%an").strip() == "owner"


def test_a_second_round_is_asked_with_what_the_first_answer_still_left(demo):
    answers = [json.dumps({"acceptance": "the widget really counts twice"}), json.dumps(FIXED)]
    asked = []
    body, status = taskfix.suggest({"project": "demo", "task": TASK}, complete=lambda s, u, t, d: asked.append(u) or answers[len(asked) - 1])
    assert status == 200 and body["ready"] is True and len(asked) == 2
    assert "still fails" not in asked[0] and "still fails" in asked[1] and "no_check" in asked[1]


def test_what_cannot_be_suggested_is_said_and_the_lane_is_not_asked(demo):
    asked = []
    lead = lambda s, u, t, d: asked.append(t) or json.dumps(FIXED)          # noqa: E731
    assert taskfix.suggest({"project": "demo", "task": "demo-0-queued"}, complete=lead)[0]["code"] == "not_draft", "a queued task is no draft"
    assert taskfix.suggest({"project": "demo", "task": "nope"}, complete=lead)[0]["code"] == "no_task"
    assert taskfix.suggest({"project": "elsewhere", "task": TASK}, complete=lead)[0]["code"] == "bad_ref"
    (demo / "docs" / "TASKS" / "proposed" / "demo-8-fine.md").write_text(
        "---\nid: demo-8-fine\nseverity: minor\nacceptance: \"tests/test_widget.py::test_counts passes\"\n---\n\n# Fine\n", encoding="utf-8")
    _git(demo, "add", "-A")
    _git(demo, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "fine")
    body, status = taskfix.suggest({"project": "demo", "task": "demo-8-fine"}, complete=lead)
    assert status == 200 and body["already"] and body["fields"] == {}, "a ready draft needs no fix"
    assert asked == []

    def down(*_args):
        raise RuntimeError("lead answered with nothing (3 tries)")
    body, status = taskfix.suggest({"project": "demo", "task": TASK}, complete=down)
    assert (status, body["code"]) == (502, "fix_unavailable") and "lead answered with nothing" in body["error"]
    assert taskfix.suggest({"project": "demo", "task": TASK}, complete=lambda *a: "I would rather not.")[0]["code"] == "fix_unreadable"
    assert taskfix.suggest({"project": "demo", "task": TASK}, complete=lambda *a: json.dumps({"files": "../x.py"}))[0]["code"] == "fix_none"
    assert taskfix.offer("demo", TASK) is True and taskfix.offer("demo", "demo-8-fine") is False and taskfix.offer("demo", "demo-0-queued") is False
    _git(demo, "checkout", "-q", "--detach")
    body, status = taskfix.suggest({"project": "demo", "task": TASK}, complete=lead)
    assert (status, body["code"]) == (409, "held") and asked == [] and taskfix.offer("demo", TASK) is False, "never a draft of the rig's own tree"


def test_the_route_is_a_read_for_the_working_guard_and_the_server_answers_it():
    import rigcore.panel.working as working
    assert working.working_action_kind("/api/dash/task-fix-suggest") == working.KIND_READ
    source = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "panel", "routes_tasks.py"), encoding="utf-8").read()     # the route moved out of do_POST (2026-11-21)
    assert '@routes.post_route("/api/dash/task-fix-suggest")' in source and "_rigcore_taskfix.suggest(data)" in source
    assert not re.search(r"[Ѐ-ӿ]", open(taskfix.__file__, encoding="utf-8").read()), "no Cyrillic in the Python: the words are the catalogue's"
    for lang in ("en", "uk"):
        words = json.load(open(os.path.join(os.path.dirname(taskedit.__file__), "..", "i18n", lang + ".json"), encoding="utf-8"))
        for code in ("bad_evidence", "bad_files", "bad_check", "not_draft", "fix_unavailable", "fix_unreadable", "fix_none"):
            assert words.get("panel.taskedit." + code), (lang, code)


# ------------------------------------------------------------------ the buttons (taskctl.js in node)


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed here")

WALK = r"""
(async () => {
  const out = {};
  out.notReady = T.proposalButtons("demo", "d1", "/task?project=demo&task=d1", false, true);
  out.ready = T.proposalButtons("demo", "d1", "/task?project=demo&task=d1", false, false);
  out.held = T.proposalButtons("rig", "d1", "/task?project=rig&task=d1", true, true);
  out.taskFix = T.taskButtons("demo", "d1", null, {fix: true, open: false});
  out.taskPlain = T.taskButtons("demo", "d1", null, {open: false});
  answers["POST /api/dash/task-fix-suggest"] = {ok: true, path: "docs/TASKS/proposed/d1.md", fields: {acceptance: "tests/test_w.py::test_it passes"}, changed: ["acceptance"],
    diff: "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-acceptance: old\n+acceptance: \"tests/test_w.py::test_it passes\"\n", findings: [], ready: true, was: []};
  await T.suggestFix("demo", "d1", opts);
  let d = last();
  out.asked = calls[calls.length - 1];
  out.shown = {body: body(d), buttons: pair(d)};
  answers["POST /api/dash/task-edit"] = {ok: true, commit: "abc123def456", state: "proposed", ready: []};
  await buttons(d)[1].onclick();
  out.applied = {call: calls[calls.length - 1], closed: !d.open, toast: toasts[toasts.length - 1], reloads: reloads.length};
  answers["POST /api/dash/task-fix-suggest"] = {ok: true, path: "docs/TASKS/proposed/d1.md", fields: {check: "npx vitest run a.spec.ts"}, changed: ["check"], diff: "+check: x\n",
    findings: [{code: "check_on_base", note: false, text: {en: "still on the base", uk: "досі на базі"}}], ready: false, was: []};
  await T.suggestFix("demo", "d1", opts);
  out.left = body(last());
  answers["POST /api/dash/task-fix-suggest"] = {ok: false, code: "fix_unavailable", values: {why: "timed out"}, error: "x"};
  await T.suggestFix("demo", "d1", opts);
  out.refused = {said: said(last()), buttons: pair(last())};
  console.log(JSON.stringify(out));
})().catch(error => { console.error(error && error.stack || String(error)); process.exit(1); });
"""


def _walk(lang):
    import test_taskctl_dialogs_in_node_2026_10_19 as dialogs
    setup = dialogs.HARNESS[:dialogs.HARNESS.index("(async () => {")]
    script = "const PANEL = %s, CTL = %s, LANG = %s;\n%s%s" % (json.dumps(os.path.join(PANEL, "panel.js")), json.dumps(os.path.join(PANEL, "taskctl.js")), json.dumps(lang),
                                                          setup, WALK)
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, "node failed:\n%s\n%s" % (done.stdout[-1500:], done.stderr[-3000:])
    return json.loads(done.stdout.strip().splitlines()[-1])


@needs_node
@pytest.mark.parametrize("lang", ["uk", "en"])
def test_the_button_is_on_a_not_ready_draft_of_a_tree_the_panel_commits_in_and_apply_goes_through_the_door(lang):
    out = _walk(lang)
    word = "запропонувати виправлення" if lang == "uk" else "suggest a fix"
    assert "data-tc=suggest" in out["notReady"] and word in out["notReady"] and "data-tc=queue" not in out["notReady"] and "data-tc=reject" in out["notReady"]
    assert "data-tc=suggest" not in out["ready"] and "data-tc=queue" in out["ready"], "a ready draft is queued, not fixed"
    assert "data-tc=suggest" not in out["held"] and "data-tc=reject" not in out["held"], "the rig's own drafts: no door on the panel"
    assert "data-tc=suggest" in out["taskFix"] and "data-tc=suggest" not in out["taskPlain"], "the task page shows it when the server offers it"
    assert out["asked"] == {"method": "POST", "url": "/api/dash/task-fix-suggest", "body": {"project": "demo", "task": "d1"}}
    assert "<pre class=diff data-fx-diff>" in out["shown"]["body"] and "<ins>+acceptance:" in out["shown"]["body"] and "<del>-acceptance: old</del>" in out["shown"]["body"]
    assert "data-fx-ready" in out["shown"]["body"] and out["shown"]["buttons"][1] == ["go", "застосувати" if lang == "uk" else "apply"]
    assert out["applied"]["call"] == {"method": "POST", "url": "/api/dash/task-edit", "body": {"project": "demo", "task": "d1", "acceptance": "tests/test_w.py::test_it passes"}}
    assert out["applied"]["closed"] and "abc123def456" in out["applied"]["toast"] and out["applied"]["reloads"] == 1
    assert "data-fx-left" in out["left"] and ("досі на базі" if lang == "uk" else "still on the base") in out["left"]
    assert ("Лінія lead не відповіла: timed out" if lang == "uk" else "The lead lane did not answer: timed out") == out["refused"]["said"]
    assert len(out["refused"]["buttons"]) == 1, "nothing to apply"
    assert not re.search(r"\btc_\w+", json.dumps(out, ensure_ascii=False)), "a raw key reached a person"


def test_the_pages_hand_the_offer_to_the_buttons():
    page = open(os.path.join(PANEL, "pages", "task.html"), encoding="utf-8").read()
    assert "fix: P.fix" in page, "the task page passes the server's offer (`taskfix.offer`)"
    proposed = open(os.path.join(PANEL, "pages", "proposed.html"), encoding="utf-8").read()
    assert "TaskCtl.proposalButtons(row.project, row.id, href, row.held, notReady(row))" in proposed
    actions = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "panel", "pageactions.py"), encoding="utf-8").read()
    assert 'page["fix"] = _taskfix.offer(project, task)' in actions
