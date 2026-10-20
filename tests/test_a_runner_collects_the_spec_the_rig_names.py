"""The rig names a test path the project's runner COLLECTS (2026-10-15).

Measured: pie-js's vitest config includes `packages/*/src/**/*.test.ts`; the scout's stage 0 (pie-js-30, pie-js-32) and the splitter named
`packages/core/src/__tests__/<name>.spec.ts`, so `sk-run unit` answered `No test files found` and the rooms wrote tests that never ran.
`rigcore.common.collected` derives the convention from the project (the runner config's globs, else the dominant naming of its tests);
the scout, `split.derive_spec`, the split validator and the check gate all use it. Tier 1: temp trees, no runner, no network.
"""
import importlib
import os

import pytest

import conftest

PROJECT = "components/demo"


def _collected():
    conftest._reassert_rigcore_path_priority()
    mod = importlib.import_module("rigcore.common.collected")
    mod.forget()
    return mod


def _tree(base, files):
    for rel, text in files.items():
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return str(base)


VITEST_TEST = """import { defineConfig } from 'vitest/config';
export default defineConfig({
  test: {
    globals: true,
    // a comment with 'quotes' and include: ['nope']
    include: ['packages/*/src/**/*.test.ts', 'packages/element/e2e/__tests__/**/*.spec.ts'],
    coverage: { include: ['packages/core/src/**/*.ts'], exclude: ['packages/*/src/**/*.test.ts'] },
  },
});
"""


# ------------------------------------------------------------------------------------------ vitest include

def test_a_vitest_include_of_dot_test_names_a_dot_test_file(tmp_path):
    c = _collected()
    root = _tree(tmp_path, {
        "package.json": "{}", "vitest.config.ts": VITEST_TEST,
        "packages/core/src/a.ts": "", "packages/core/src/__tests__/old.test.ts": "", "packages/core/src/__tests__/x.test.ts": "",
        "packages/element/src/b.ts": "", "packages/element/src/b.spec.ts": "", "packages/element/src/c.spec.ts": "",
        "packages/element/src/d.spec.ts": "", "packages/element/src/e.spec.ts": ""})
    # the name the old convention gave, `__tests__/<name>.spec.ts`, is not collected; the rule says why
    verdict, why = c.collected_by_runner(root, "packages/core/src/__tests__/pie-js-32-x.spec.ts")
    assert verdict is False and "packages/*/src/**/*.test.ts" in why and "vitest.config.ts" in why
    assert c.collected_by_runner(root, "packages/core/src/__tests__/pie-js-32-x.test.ts")[0] is True
    assert c.collected_by_runner(root, "packages/element/e2e/__tests__/flow.spec.ts")[0] is True      # the config's second glob
    assert c.collected_spec_path(PROJECT, "packages/core/src/a.ts", "pie-js-32-x", root) == "packages/core/src/__tests__/pie-js-32-x.test.ts"
    # the package whose own tests are `.spec` beside the source still gets a name the runner takes (the collected naming of the tree)
    got = c.collected_spec_path(PROJECT, "packages/element/src/b.ts", "b-new", root)          # the collected tests of the tree are `__tests__/*.test.ts`
    assert got == "packages/element/src/__tests__/b-new.test.ts" and c.collected_by_runner(root, got)[0] is True
    # a spec already named wrongly is renamed to the collected name, in its own folder
    assert c.rename_to_collected(PROJECT, "packages/core/src/__tests__/q.spec.ts", root) == "packages/core/src/__tests__/q.test.ts"
    assert c.rename_to_collected(PROJECT, "packages/core/src/__tests__/q.test.ts", root) == "packages/core/src/__tests__/q.test.ts"


def test_a_vitest_config_without_include_uses_the_runners_defaults(tmp_path):
    c = _collected()
    root = _tree(tmp_path, {"vitest.config.js": "export default { test: { globals: true } }\n", "src/a.js": ""})
    assert c.collected_by_runner(root, "src/__tests__/a.spec.js")[0] is True
    assert c.collected_by_runner(root, "src/a.js")[0] is False


def test_vitest_include_globs_cover_braces_stars_and_negation():
    c = _collected()
    assert c.glob_match("**/*.{test,spec}.ts", "a/b/c.spec.ts") and c.glob_match("**/*.{test,spec}.ts", "c.test.ts")
    assert c.glob_match("src/**/*.test.ts", "src/x.test.ts") and not c.glob_match("src/*.test.ts", "src/a/x.test.ts")
    assert c.glob_match("./tests/**/*.js", "tests/a/b.js") and not c.glob_match("tests/*.js", "other/tests/a.js")
    assert c.glob_match("**/?(*.)+(spec|test).[jt]s?(x)", "a/b.spec.tsx") and c.glob_match("**/?(*.)+(spec|test).[jt]s?(x)", "test.js")


# ------------------------------------------------------------------------------------------ jest testMatch

def test_a_jest_testmatch_of_spec_names_a_spec_file(tmp_path):
    c = _collected()
    root = _tree(tmp_path, {
        "package.json": '{"devDependencies": {"jest": "^29"}}',
        "jest.config.js": "module.exports = {\n  testMatch: ['**/*.spec.ts'],\n};\n",
        "src/a.ts": "", "src/a.spec.ts": "", "src/b.spec.ts": ""})
    assert c.collected_by_runner(root, "src/a.test.ts")[0] is False
    assert c.collected_by_runner(root, "src/z.spec.ts")[0] is True
    assert c.collected_spec_path(PROJECT, "src/a.ts", "z", root) == "src/z.spec.ts"             # beside the source: where the existing ones sit


def test_a_jest_config_in_package_json_is_read(tmp_path):
    c = _collected()
    root = _tree(tmp_path, {"package.json": '{"jest": {"testMatch": ["<rootDir>/spec/**/*.js"]}}', "src/a.js": ""})
    rule = c.runner_rule(root, "src/a.js")
    assert rule["kind"] == "jest" and rule["source"] == "package.json"


# ------------------------------------------------------------------------------------------ phpunit

PHPUNIT = """<?xml version="1.0"?>
<phpunit bootstrap="vendor/autoload.php">
  <testsuites>
    <testsuite name="Unit"><directory suffix="Test.php">./tests/Unit</directory></testsuite>
    <testsuite name="Feature"><directory suffix="Test.php">./tests/Feature</directory></testsuite>
  </testsuites>
  <source><include><directory>./src</directory></include></source>
</phpunit>
"""


def test_a_phpunit_suite_names_its_directory_and_suffix(tmp_path):
    c = _collected()
    root = _tree(tmp_path, {"composer.json": "{}", "phpunit.xml": PHPUNIT, "src/Poster.php": "", "tests/Unit/OldTest.php": ""})
    assert c.collected_spec_path(PROJECT, "src/Poster.php", "Poster", root) == "tests/Unit/PosterTest.php"
    assert c.collected_spec_path("vicus", "src/Poster.php", "Poster", root) == "tests/Unit/PosterTest.php"
    assert c.collected_by_runner(root, "tests/Unit/PosterTest.php")[0] is True
    verdict, why = c.collected_by_runner(root, "tests/Other/PosterTest.php")
    assert verdict is False and "tests/Unit/*Test.php" in why
    assert c.collected_by_runner(root, "tests/Unit/Poster.php")[0] is False                    # the suffix is part of the rule


def test_a_laravel_app_gets_its_feature_directory(tmp_path):
    c = _collected()
    root = _tree(tmp_path, {"artisan": "", "composer.json": "{}", "phpunit.xml": PHPUNIT, "app/Poster.php": ""})
    assert c.collected_spec_path("vicus", "app/Poster.php", "Poster", root) == "tests/Feature/PosterTest.php"


# ------------------------------------------------------------------------------------------ no config: inferred from files

def test_with_no_config_the_dominant_naming_of_the_packages_tests_decides(tmp_path):
    c = _collected()
    files = {"package.json": "{}", "src/a.ts": "", "src/a.test.ts": "", "src/b.test.ts": "", "src/c.test.ts": "", "src/d.test.ts": ""}
    root = _tree(tmp_path, files)
    assert c.collected_spec_path(PROJECT, "src/a.ts", "z", root) == "src/z.test.ts"          # suffix and place both from the tests that exist
    verdict, why = c.collected_by_runner(root, "src/__tests__/z.spec.ts")
    assert verdict is False and "named *.test.*" in why
    assert c.collected_by_runner(root, "src/__tests__/z.test.ts")[0] is None                 # nothing says it is NOT collected
    # a package in the middle of a monorepo follows its own tests, not the neighbour's
    root2 = _tree(tmp_path / "mono", {
        "packages/a/package.json": "{}", "packages/a/src/x.ts": "", "packages/a/src/__tests__/p.spec.ts": "",
        "packages/a/src/__tests__/q.spec.ts": "", "packages/a/src/__tests__/r.spec.ts": "",
        "packages/b/package.json": "{}", "packages/b/src/y.ts": "", "packages/b/src/y.test.ts": ""})
    assert c.collected_spec_path(PROJECT, "packages/a/src/x.ts", "n", root2) == "packages/a/src/__tests__/n.spec.ts"
    assert c.collected_spec_path(PROJECT, "packages/b/src/y.ts", "n", root2) == "packages/b/src/n.test.ts"


def test_a_project_with_no_config_and_no_test_keeps_the_rig_default(tmp_path):
    c = _collected()
    root = _tree(tmp_path, {"package.json": "{}", "src/a.ts": "", "src/a.js": ""})
    assert c.collected_spec_path(PROJECT, "src/a.ts", "z", root) == "src/__tests__/z.spec.ts"
    assert c.collected_spec_path(PROJECT, "src/a.js", "z", root) == "src/__tests__/z.spec.js"
    assert c.collected_spec_path(PROJECT, "src/a.ts", "z") == "src/__tests__/z.spec.ts"      # no tree at all
    assert c.collected_spec_path(PROJECT, "src/Poster.php", "Poster") == "tests/Unit/PosterTest.php"
    assert c.collected_spec_path("vicus", "app/Poster.php", "Poster") == "tests/Feature/PosterTest.php"
    assert c.collected_by_runner(root, "src/__tests__/z.spec.ts")[0] is None


def test_the_listing_is_cached_per_head_and_follows_the_head(tmp_path):
    import subprocess
    c = _collected()
    root = _tree(tmp_path, {"package.json": "{}", "src/a.test.ts": "", "src/b.test.ts": "", "src/c.test.ts": ""})

    def git(*args):
        subprocess.run(("git", "-c", "safe.directory=" + root, "-C", root, "-c", "user.email=t@e.x", "-c", "user.name=t") + args,
                       check=True, capture_output=True)
    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "one")
    assert c.collected_spec_path(PROJECT, "src/x.ts", "n", root) == "src/n.test.ts"
    first = c._listing_at_head(root)
    assert c._listing_at_head(root) is first, "the same head reads the tree once"
    for name in ("p", "q", "r", "s", "t", "u", "v", "w"):                                      # the project turns to `.spec` tests, committed
        (tmp_path / "src" / (name + ".spec.ts")).write_text("", encoding="utf-8")
    for name in ("a", "b", "c"):
        os.remove(str(tmp_path / "src" / (name + ".test.ts")))
    git("add", "-A")
    git("commit", "-q", "-m", "two")
    assert c._listing_at_head(root) is not first
    assert c.collected_spec_path(PROJECT, "src/x.ts", "n", root) == "src/n.spec.ts"


# ------------------------------------------------------------------------------------------ the scout and the splitter

def test_the_scouts_stage_0_names_the_collected_spec(tmp_path):
    conftest._reassert_rigcore_path_priority()
    scout = importlib.import_module("rigcore.scout")
    _collected()
    root = _tree(tmp_path, {"package.json": '{"scripts": {"test": "vitest run"}, "devDependencies": {"vitest": "^1"}}',
                            "tsconfig.json": "{}", "vitest.config.ts": VITEST_TEST, "packages/core/src/a.ts": "",
                            "packages/core/src/__tests__/old.test.ts": ""})
    got = scout._stage0_js(root, "pie-js-32-filter-entries-recomposite-the-whole-stack", "it caches", "packages/core/src/a.ts", PROJECT)
    assert got["spec"] == "packages/core/src/__tests__/pie-js-32-filter-entries-recomposite.test.ts"
    assert got["check"] == "npx vitest run " + got["spec"] and got["new_files"] == [got["spec"]]


def _stage(spec, check=None):
    return {"slug": "add-spec", "title": "t", "files": ["packages/core/src/a.ts"], "new_files": [spec],
            "check": check or "npx vitest run " + spec, "acceptance": "it passes",
            "steps": ["Write %s: the test." % spec]}


def _split_tree(tmp_path):
    return _tree(tmp_path, {"package.json": "{}", "vitest.config.ts": VITEST_TEST, "packages/core/src/a.ts": "",
                            "packages/core/src/__tests__/old.test.ts": ""})


def test_the_split_validator_refuses_a_check_the_runner_would_not_collect_and_repair_renames_it(tmp_path):
    conftest._reassert_rigcore_path_priority()
    split = importlib.import_module("rigcore.split")
    _collected()
    root = _split_tree(tmp_path)
    exists = lambda p: os.path.isfile(os.path.join(root, *p.split("/")))                    # noqa: E731
    isdir = lambda p: os.path.isdir(os.path.join(root, *p.split("/")))                      # noqa: E731
    bad = "packages/core/src/__tests__/x.spec.ts"
    plan = {"stages": [_stage(bad)]}
    problems = split.validate_plan(plan, PROJECT, [], exists, isdir, min_stages=1, root=root)
    assert any("never collected" in p and "does not collect" in p and "x.test.ts" in p for p in problems), problems
    assert split.validate_plan(plan, PROJECT, [], exists, isdir, min_stages=1) == [], "without a tree the rule stays silent"
    fixed = split.repair_plan(plan, problems, PROJECT, exists, root)
    good = "packages/core/src/__tests__/x.test.ts"
    stage = fixed["stages"][0]
    assert stage["new_files"] == [good] and stage["check"] == "npx vitest run " + good and good in stage["steps"][0]
    assert split.validate_plan(fixed, PROJECT, [], exists, isdir, min_stages=1, root=root) == []


def test_a_playwright_spec_is_not_judged_by_the_unit_runners_include(tmp_path):
    conftest._reassert_rigcore_path_priority()
    split = importlib.import_module("rigcore.split")
    _collected()
    root = _split_tree(tmp_path)
    (tmp_path / "e2e").mkdir()
    exists = lambda p: os.path.isfile(os.path.join(root, *p.split("/")))                    # noqa: E731
    isdir = lambda p: os.path.isdir(os.path.join(root, *p.split("/")))                      # noqa: E731
    stage = _stage("e2e/flow.spec.ts", "npx playwright test e2e/flow.spec.ts")
    assert split.validate_plan({"stages": [stage]}, "vicus", [], exists, isdir, min_stages=1, root=root) == []


def test_derive_spec_follows_the_project(tmp_path):
    conftest._reassert_rigcore_path_priority()
    split = importlib.import_module("rigcore.split")
    _collected()
    root = _split_tree(tmp_path)
    no = lambda p: False                                                                     # noqa: E731
    assert split.derive_spec("packages/core/src/a.ts", PROJECT, no, root) == "packages/core/src/__tests__/a.test.ts"
    assert split.derive_spec("packages/core/src/a.ts", PROJECT, no) == "packages/core/src/__tests__/a.spec.ts"   # no tree: the rig default
    assert split.derive_spec("README.md", PROJECT, no, root) == ""


# ------------------------------------------------------------------------------------------ the gate

@pytest.mark.parametrize("said", [
    "No test files found, exiting with code 1",                       # vitest
    "No tests found, exiting with code 1",                            # jest
    "PHPUnit 10\n\nNo tests executed!",                               # phpunit
    "============ no tests ran in 0.02s ============",               # pytest
])
def test_a_run_that_selected_no_test_is_not_collected(said):
    conftest._reassert_rigcore_path_priority()
    result = importlib.import_module("rigcore.actions.result")
    assert result.not_collected(said)
    assert result.not_collected("") == "" and result.not_collected("Tests  2 passed (2)") == ""


def test_a_stage_0_whose_spec_is_not_collected_is_red_with_that_reason_and_a_plain_check_is_unmeasured(bridge):
    from test_stage_check_gate import NO_TEST_FILES, PIE_STAGE, STAGE0, _room, _Sk
    m = bridge.module
    _room(bridge, "nc-s0", STAGE0, task="poster-gen-01-s0-make-the-check")
    m.sk_call = _Sk(NO_TEST_FILES)
    green, line = m.check_gate_run("nc-s0")
    assert green is False and "раннером" in line and line.endswith("src/__tests__/poster-gen-01.spec.js")
    assert m.recall_goal("nc-s0")["check_state"] == "red"
    _room(bridge, "nc-plain", PIE_STAGE)
    m.sk_call = _Sk(NO_TEST_FILES)
    green, line = m.check_gate_run("nc-plain")
    assert green is None and "раннером" in line and line.endswith("packages/core/src/__tests__/assets.test.ts")
    row = m.recall_goal("nc-plain")
    assert row["check_state"] == "unmeasured" and not row.get("check_green")


def test_with_no_source_file_named_the_test_goes_where_the_projects_tests_live(tmp_path):
    c = _collected()
    root = _tree(tmp_path, {"package.json": "{}", "vitest.config.ts": VITEST_TEST, "packages/core/src/__tests__/a.test.ts": "",
                            "packages/core/src/__tests__/b.test.ts": ""})
    got = c.collected_spec_path(PROJECT, "", "pie-js-32-x", root, kind="js", ext="ts")
    assert got == "packages/core/src/__tests__/pie-js-32-x.test.ts" and c.collected_by_runner(root, got)[0] is True
