"""A room's brief says when the test its check runs is not in its tree yet: writing it is part of the task (rig-tasks-2026-11-09).

2026-11-09: efi-7 and vbb-9 named their size spec only in `check:` and `files:`; the rooms refactored and never wrote it, so the check had nothing to
run. The door reads an absent test as a new one (`taskready.path_findings`, the 2026-10-31 rule "the test the check runs is the one it creates"),
but nothing in the brief said so to the room - and the brief does not read `new_files:` either. Now DONE WHEN carries one line naming the test.
"""
import io
import json
import os
import re
import types

import yaml

import conftest
import rigcore.common.prompts as prompts

NAMES = ["WORKER_TOOL_PROFILES", "CANVAS_SKILLS_DIR", "CONTAINER_SKILLS_DIR", "BRIEF_SKILLS_MAX", "BRIEF_SKILLS_CHARS", "WORKER_BRIEF",
         "WORKER_STEPS_FIRST", "WORKER_STEPS_DEFAULT", "WORKER_STEPS_LAST", "worker_profiles", "task_front", "brief_skills", "_brief_list",
         "worker_brief", "own_checkout", "brief_language"]
SPEC = "src/__tests__/size-budget.spec.ts"
TASK = "efi-7-s1"
CID = "8e3e47c9-aaaa"


def test_the_rule_names_each_test_and_says_nothing_for_none():
    line = prompts.new_test_rule([SPEC, "tests/b.spec.ts"])
    assert "`%s`" % SPEC in line and "`tests/b.spec.ts`" in line and "part of the task" in line
    assert prompts.new_test_rule([]) == "" and prompts.new_test_rule(None) == "" and prompts.new_test_rule([" "]) == ""


def _brief(tmp_path, monkeypatch, front, make=()):
    monkeypatch.setenv("WORKER_TOOL_PROFILES", os.path.join(conftest.REPO_ROOT, "devtools-stacks", "etc-openhands", "worker-tool-profiles.json"))
    monkeypatch.setenv("CANVAS_SKILLS_DIR", str(tmp_path / "skills"))
    monkeypatch.setenv("CODE_INDEX_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("CODE_INDEX_CTAGS", str(tmp_path / "no-ctags"))
    projects = tmp_path / "projects"
    ns = conftest.load_symbols_from_script(
        conftest.REVIEW_SERVER_PATH, NAMES,
        {"os": os, "io": io, "json": json, "re": re, "yaml": yaml, "NEWLINE": "\n", "PROJECTS_ROOT": str(projects),
         "_taskfile": __import__("rigcore.common.taskfile", fromlist=["x"]), "_fs": __import__("rigcore.common.filestore", fromlist=["x"]),
         "rig_conf_get": lambda key: "", "_settings": types.SimpleNamespace(rig_conf_get=lambda key: ""),
         "_prompts": prompts})
    tree = projects / ".worktrees" / CID / "vue-edit-form-inputs"
    (tree / "src").mkdir(parents=True)
    (tree / "package.json").write_text("{}", encoding="utf-8")
    (tree / "src" / "InputFactory.ts").write_text("export const x = 1\n", encoding="utf-8")
    for rel in make:
        (tree / rel).parent.mkdir(parents=True, exist_ok=True)
        (tree / rel).write_text("it('x', () => {})\n", encoding="utf-8")
    text = "---\n" + yaml.safe_dump(front) + "---\n# efi-7 stage 1\n\nSplit InputFactory under 500 lines.\n"
    for base in (projects / "components" / "vue-edit-form-inputs", tree):
        (base / "docs" / "TASKS").mkdir(parents=True, exist_ok=True)
        (base / "docs" / "TASKS" / (TASK + ".md")).write_text(text, encoding="utf-8")
    workdir = "/workspace/.worktrees/%s/vue-edit-form-inputs" % CID
    path = str(projects / "components" / "vue-edit-form-inputs" / "docs" / "TASKS" / (TASK + ".md"))
    return ns["worker_brief"](TASK, "components/vue-edit-form-inputs", workdir, "b", path, "worker-lib", "")


FRONT = {"acceptance": "InputFactory.ts is under 500 lines", "files": ["src/InputFactory.ts", SPEC], "check": "npx vitest run " + SPEC}


def test_a_check_test_the_tree_lacks_is_named_in_done_when(tmp_path, monkeypatch):
    brief = _brief(tmp_path, monkeypatch, FRONT)
    done = brief[brief.index("DONE WHEN"):]
    assert prompts.new_test_rule([SPEC]) in done


def test_a_check_test_the_tree_has_is_not_named(tmp_path, monkeypatch):
    brief = _brief(tmp_path, monkeypatch, FRONT, make=[SPEC])
    assert "Not in your tree yet" not in brief


def test_steps_that_already_say_to_write_the_test_are_not_repeated(tmp_path, monkeypatch):
    brief = _brief(tmp_path, monkeypatch, dict(FRONT, steps=["Write size-budget.spec.ts: InputFactory.ts has fewer than 500 lines."]))
    assert "Not in your tree yet" not in brief, "the brief stays short: the step already names the test"


def test_a_task_with_no_check_says_nothing_of_it(tmp_path, monkeypatch):
    brief = _brief(tmp_path, monkeypatch, {"acceptance": "InputFactory.ts is under 500 lines", "files": ["src/InputFactory.ts"]})
    assert "Not in your tree yet" not in brief


def test_a_measuring_stage_and_a_carried_stage_are_not_told_to_write_the_test(tmp_path, monkeypatch):
    brief = _brief(tmp_path, monkeypatch, dict(FRONT, check_expect="measures"))
    assert "Not in your tree yet" not in brief, "a measuring stage writes no test"


def test_a_stage_the_stage0_test_is_carried_to_is_not_told_to_write_it(tmp_path, monkeypatch):
    brief = _brief(tmp_path, monkeypatch, dict(FRONT, carried_from="efi-7-s0-make-the-check"))
    assert "Not in your tree yet" not in brief, "the stage-0 room wrote it; it is merged into this branch"
