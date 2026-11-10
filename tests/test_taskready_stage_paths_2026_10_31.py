"""rig-split-2026-10-31-stage-paths-must-exist-and-tests-sit-where-the-runner-collects.

Stages named files that are not in the tree (a pie-editor directory file and an editor file inside it: dark-theme s2 burned 263 actions) and e2e specs under a
`test/e2e` the Playwright testDir never reads (pie-js-multi-page s8, s8-s1, s8-s2 passed the door). Now the readiness check (`taskready`, the one door) refuses a
`files:` path the tree lacks unless `new_files:` declares it, and a new e2e spec outside every Playwright testDir; the splitter's `validate_plan` asks the very same
`taskready.path_findings` (no second copy), mends what the tree itself settles (a unique file by name) and gives the planner `git ls-files` of the directories the task names."""
import importlib

from test_task_split import _split

import conftest

PROJECT = "components/pie-js"
CONFIG = "export default { testDir: './e2e', testMatch: '**/*.spec.ts' }\n"


def _tree(tmp_path):
    root = tmp_path / "projects" / "components" / "pie-js"
    for rel, text in {"package.json": "{}", "packages/pie/playwright.config.ts": CONFIG, "packages/pie/e2e/existing.spec.ts": "",
                      "packages/pie/src/pie-editor.ts": "x\n", "packages/pie/src/other.ts": "x\n"}.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return str(root)


def _mods():
    split = _split()                                                       # a fresh rigcore first: the modules the splitter holds
    return importlib.import_module("rigcore.common.taskready"), importlib.import_module("rigcore.common.collected"), split


def _codes(ready, root, **meta):
    found = ready.check_ready(root, dict({"project": PROJECT, "severity": "minor", "acceptance": "the spec passes", "check": "npx vitest run packages/pie/src/x.test.ts"}, **meta), "", split_above_h=6)
    return [(f["code"], f["detail"].get("path")) for f in found]


# ------------------------------------------------------------------------------------------------ the door

def test_a_files_entry_the_tree_lacks_is_refused_unless_declared_new(tmp_path):
    ready, _c, _s = _mods()
    root = _tree(tmp_path)
    assert ("files_missing", "packages/pie/src/pie-editor/editor.ts") in _codes(ready, root, files="packages/pie/src/pie-editor/editor.ts, packages/pie/src/other.ts")
    assert _codes(ready, root, files="packages/pie/src/other.ts, packages/pie/src/pie-editor.ts") == []
    assert _codes(ready, root, files="packages/pie/src/new-helper.ts, packages/pie/src/other.ts", new_files="packages/pie/src/new-helper.ts") == [], "declared new"
    assert _codes(ready, root, files="packages/pie/src/x.test.ts") == [], "the test the check runs is the one it creates"


def test_a_new_e2e_spec_outside_the_playwright_testdir_is_not_collected(tmp_path):
    ready, collected, _s = _mods()
    root = _tree(tmp_path)
    bad, good = "packages/pie/test/e2e/multi-page.spec.ts", "packages/pie/e2e/multi-page.spec.ts"
    verdict, why = collected.collected_by_runner(root, bad)
    assert verdict is False and "packages/pie/e2e" in why
    assert collected.collected_by_runner(root, good)[0] is True
    assert collected.e2e_home(root, bad) == good, "the place the runner reads, the file name kept"
    assert ("check_not_collected", bad) in _codes(ready, root, files=bad, new_files=bad)
    assert _codes(ready, root, files=good, new_files=good) == []
    assert collected.collected_by_runner(root, "packages/pie/src/x.test.ts")[0] is None, "a unit spec of a project with no vitest config is not judged"


def test_files_that_reach_into_another_repository_are_refused(tmp_path):
    ready, _c, _s = _mods()
    root = _tree(tmp_path)
    other = tmp_path / "projects" / "components" / "other-lib"
    (other / ".git").mkdir(parents=True)
    (other / "src").mkdir()
    (other / "src" / "x.php").write_text("x", encoding="utf-8")
    assert ("other_repo", "other-lib/src/x.php") in _codes(ready, root, files="other-lib/src/x.php, packages/pie/src/other.ts")


def test_the_catalogue_words_the_new_finding():
    import json
    import os
    for lang in ("en", "uk"):
        with open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "i18n", lang + ".json"), encoding="utf-8") as fh:
            assert "{path}" in json.load(fh)["panel.taskready.files_missing"]


# ------------------------------------------------------------------------------------------------ the splitter asks the same rule

def _plan_stage(**changes):
    stage = {"slug": "the-editor", "title": "t", "files": ["packages/pie/src/other.ts"], "new_files": ["packages/pie/e2e/new.spec.ts"],
             "check": "npx playwright test packages/pie/e2e/new.spec.ts", "acceptance": "the spec passes",
             "steps": ["Write packages/pie/e2e/new.spec.ts and make it pass"]}
    stage.update(changes)
    return {"stages": [stage, dict(stage, slug="the-second")]}


def _validate(split, root, plan, **more):
    exists = lambda p: __import__("os").path.isfile(__import__("os").path.join(root, *p.split("/")))          # noqa: E731
    isdir = lambda p: __import__("os").path.isdir(__import__("os").path.join(root, *p.split("/")))             # noqa: E731
    return split.validate_plan(plan, PROJECT, [], exists, isdir, root=root, min_stages=1, **more)


def test_the_splitter_asks_the_door_s_rule_and_keeps_no_copy_of_it(tmp_path, monkeypatch):
    _ready, _c, split = _mods()
    root = _tree(tmp_path)
    asked = []
    real = split._taskready.path_findings
    monkeypatch.setattr(split._taskready, "path_findings", lambda *a, **k: asked.append(a) or real(*a, **k))
    problems = _validate(split, root, _plan_stage(files=["packages/pie/src/pie-editor/editor.ts"]))
    assert asked and "stage 1: packages/pie/src/pie-editor/editor.ts does not exist" in problems
    problems = _validate(split, root, _plan_stage(new_files=["packages/pie/test/e2e/new.spec.ts"], check="npx playwright test packages/pie/test/e2e/new.spec.ts",
                                                  steps=["Write packages/pie/test/e2e/new.spec.ts and make it pass"]))
    assert any("never collected" in p and "packages/pie/e2e/new.spec.ts" in p for p in problems), problems
    assert not [p for p in _validate(split, root, _plan_stage()) if "does not exist" in p or "never collected" in p]


def test_a_file_the_tree_holds_once_under_another_directory_is_mended_by_name(tmp_path):
    _ready, _c, split = _mods()
    root = _tree(tmp_path)
    exists = lambda p: __import__("os").path.isfile(__import__("os").path.join(root, *p.split("/")))          # noqa: E731
    stage = {"slug": "the-editor", "files": ["packages/pie/src/pie-editor/pie-editor.ts", "packages/pie/src/other.ts"], "new_files": [],
             "check": "npx playwright test packages/pie/e2e/existing.spec.ts", "acceptance": "a", "steps": ["Edit packages/pie/src/pie-editor/pie-editor.ts"]}
    mended = split._repair_stage(stage, False, PROJECT, exists, root)
    assert mended["files"] == ["packages/pie/src/pie-editor.ts", "packages/pie/src/other.ts"]
    assert "pie-editor/pie-editor.ts" not in " ".join(mended["steps"])
    stage = dict(stage, files=["packages/pie/src/nowhere/gone.ts"], steps=["Edit packages/pie/src/nowhere/gone.ts"])
    assert split._repair_stage(stage, False, PROJECT, exists, root)["files"] == ["packages/pie/src/nowhere/gone.ts"], "no file by that name: refused, not guessed"


def test_the_planner_is_given_the_files_of_the_directories_the_task_names(tmp_path):
    _ready, _c, split = _mods()
    root = _tree(tmp_path)
    ctx = split.gather_context(root, "Change `packages/pie/src/` and the e2e.", ["packages/pie/src/other.ts"])
    assert ctx["listing"]["packages/pie/src"] == ["other.ts", "pie-editor.ts"]
    assert ctx["listing"]["packages/pie/e2e"] == ["existing.spec.ts"], "the testDir of the Playwright config is listed"
    _system, user = split.build_messages("t-1", PROJECT, ctx)
    assert "FILES THAT EXIST" in user and "packages/pie/src/: other.ts, pie-editor.ts" in user


def test_a_stage_file_declares_its_new_files(tmp_path):
    _ready, _c, split = _mods()
    stage = {"slug": "the-editor", "title": "t", "files": ["src/a.ts"], "new_files": ["src/__tests__/a.test.ts"], "check": "npx vitest run src/__tests__/a.test.ts",
             "acceptance": "a", "steps": ["Write src/__tests__/a.test.ts"]}
    text = split.render_stage("t-1", PROJECT, "major", 2, stage, "t-1-s1-x", [], "2026-11-04", carried={"id": "t-1-s0-x", "files": ["tests/zero.spec.ts"]})
    line = next(row for row in text.splitlines() if row.startswith("new_files:"))
    assert "src/__tests__/a.test.ts" in line and "tests/zero.spec.ts" in line, "the carried stage-0 file is not on the base either"
