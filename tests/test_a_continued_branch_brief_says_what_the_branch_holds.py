"""rig-panel-2026-10-23-a-room-on-a-branch-that-holds-the-work-is-briefed-to-build-it-again.

Room 3059ae98 (pie-js-30-s4) continued a branch that held three commits, was briefed to build it from scratch with the review's findings at the very end, and
ran 281 actions with no edit. The brief of a dispatch that continues a branch with work on it now says first - right after WORKDIR - what is on the branch (commits ahead of
the base, the files they change), what the review asked and what is left, and introduces the PLAN and STEPS as those of the whole task, part of which the branch already has.
A finding is cut at a word. A fresh branch gets the brief it always got, byte for byte. A real repository, the real brief builder."""
import os
import subprocess

import conftest

import rigcore.common.basebranch as bb
import rigcore.common.handover_note as note

PROJECT, TASK = "demo", "demo-1-a-slice"
SENTENCE = "the panel shows a concrete value for each selected field and not the mixed marker the earlier room left in the shared tool panel "
LONG_FINDING = {"where": "src/tool-panel.ts:427", "what": SENTENCE * 4, "severity": "major"}
TASK_FILE = """---
id: %s
project: demo
files: src/tool-panel.ts, src/tool-panel.test.ts
check: "npx vitest run src/tool-panel.test.ts"
acceptance: "the panel shows one value per field"
steps:
  - Create shared-tool-panel.test.ts first
  - Move the field loop into one private method
---

# A slice

## Plan
1. The test first, then the loop moved into one private method.
""" % TASK


def _git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@x", "-c", "commit.gpgsign=false"] + list(args),
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _commit(repo, name, text, subject):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", subject)


def _repo(tmp_path, files=2):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "master")
    _commit(repo, "README.md", "x\n", "first")
    _git(repo, "checkout", "-b", "task/demo-1")
    for i in range(files):
        _commit(repo, "src/f%d.ts" % i, "a%d\n" % i, "add f%d" % i)
    return repo


def _brief(tmp_path, carried):
    path = tmp_path / "docs" / "TASKS" / (TASK + ".md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(TASK_FILE, encoding="utf-8")
    conftest.load_review_server(tmp_path)
    import importlib
    return importlib.import_module("rigcore.panel.brief").worker_brief(TASK, PROJECT, "", "", str(path), carried=carried)


def test_the_branch_holds_are_the_commits_ahead_and_the_files_they_change_at_most_eight(tmp_path):
    repo = _repo(tmp_path, files=11)
    work = bb.branch_work(bb.subprocess_runner(str(repo)))
    assert work["base"] == "master" and work["ahead"] == 11
    assert len(work["files"]) == 8 and work["more"] == 3 and all(name.startswith("src/") for name in work["files"])
    assert len(work["subjects"]) == 5 and work["subjects"][0].endswith("add f10"), "the newest first, with the short sha"
    _git(repo, "checkout", "master")
    assert bb.branch_work(bb.subprocess_runner(str(repo))) == {"base": "master", "ahead": 0, "subjects": [], "files": [], "more": 0}
    assert bb.branch_work(bb.subprocess_runner(str(tmp_path))) is None, "no repository: nothing is guessed"


def test_a_continued_branch_brief_says_what_the_branch_holds_before_the_plan_and_the_steps(tmp_path):
    repo = _repo(tmp_path)
    work = bb.branch_work(bb.subprocess_runner(str(repo)))
    held = note.branch_holds("task/demo-1", work, [LONG_FINDING], "d92c2ac7-aaaa")
    brief = _brief(tmp_path, held)
    marks = ["WORKDIR", "Branch state: `task/demo-1`, 2 commits ahead of the base.", "Files its commits change: `src/f0.ts`, `src/f1.ts`", "What the review of the earlier room d92c2ac7 asked",
             "src/tool-panel.ts:427", "FILES you may change", "PLAN OF THE WHOLE TASK", "STEPS OF THE WHOLE TASK"]
    where = [brief.find(mark) for mark in marks]
    assert all(i >= 0 for i in where), dict(zip(marks, where))
    assert where == sorted(where), "branch state, files and findings come right after WORKDIR, before the plan and the steps: %s" % dict(zip(marks, where))
    assert "the branch already holds part of it" in brief and "PLAN (written for you" not in brief and "\nSTEPS:\n" not in brief
    assert "add f1" in brief and "Create shared-tool-panel.test.ts first" in brief, "the plan and steps are still there, as those of the whole task"


def test_a_finding_is_cut_at_a_word_with_an_ellipsis_never_inside_one(tmp_path):
    words = set(SENTENCE.split())
    line = note.finding_lines([LONG_FINDING])[0]
    assert line.endswith("…") and len(line) <= len("src/tool-panel.ts:427 - ") + 300
    last = line[:-1].split(" ")[-1]
    assert last in words, "the last word is whole: %r" % last
    assert note.finding_lines([{"where": "a.ts:1", "what": "short and whole"}]) == ["a.ts:1 - short and whole"]
    assert note.cut_words("one two three", 7) == "one…" and note.cut_words("one two three", 13) == "one two three" and note.cut_words("abcdefghij", 5) == "abcd…"
    held = note.branch_holds("task/x", {"ahead": 1, "files": ["a.ts"], "subjects": ["abc1234 s"], "more": 0}, [dict(LONG_FINDING, what=SENTENCE * 40)] * 3, "r1")
    assert all(not part.endswith(("shared-tool-pa", "concre")) for part in held.splitlines()), "the findings budget cuts at a word as well"


def test_a_branch_with_nothing_on_it_and_a_fresh_dispatch_get_the_brief_they_always_got(tmp_path):
    plain = _brief(tmp_path, "")
    assert "PLAN (written for you" in plain and "\nSTEPS:\n" in plain and "Branch state" not in plain and "WHOLE TASK" not in plain
    assert "WORKDIR  `" in plain and plain.count("\nFILES you may change") == 1
    assert _brief(tmp_path, "   \n") == plain, "a blank block is no block"


def test_the_branch_state_sentence_has_one_owner_the_heir_and_the_dispatch_say_it_alike():
    sentence = note.branch_state_line("task/x", 3)
    assert sentence == "Branch state: `task/x`, 3 commits ahead of the base."
    assert sentence in note.heir_sections([], "task/x", 3) and sentence in note.branch_holds("task/x", {"ahead": 3})
    assert "1 commit ahead" in note.branch_state_line("task/x", 1) and "missing in the project" in note.branch_state_line("task/x", -1)
    assert note.branch_holds("", {"ahead": 3}) == ""
