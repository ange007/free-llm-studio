"""rig-improvement-2026-11-10-the-check-of-an-improvement-task-is-a-test-the-rig-can-run.

Measured 2026-11-09: 26 vue-edit-form-inputs improvement tasks were held `not_ready` (`its check cannot be measured (no_runner)`): the filing wrote
`check: proj-test components/vue-edit-form-inputs unit`, a whole suite (green on the base before any work, so it proves nothing) and a form the plan refused
for a project that is a path. Now the check is the test of the files the improvements name, in the project's own runner form, or a NEW test file listed in
`new_files:`; and `proj-test <path> <suite>` is a form the plan reads.
"""
import conftest  # noqa: F401

import rigcore.common.checkplan as checkplan
import rigcore.common.measure as measure
import rigcore.common.taskfile as taskfile
import rigcore.common.taskready as taskready
import rigcore.panel.improvecheck as improvecheck
import rigcore.review.improvements as improve

ITEMS = [{"kind": "refactor", "where": "src/Foo.vue:5", "what": "the loop builds the list twice -> build it once"}]
NEW = [{"kind": "refactor", "where": "src/Bar.vue:9", "what": "a dead branch -> remove it"}]


def _tree(tmp_path):
    for path, text in {"package.json": '{"devDependencies": {"vitest": "^1.6.0"}}', "tsconfig.json": "{}",
                       "vitest.config.ts": 'export default { test: { include: ["src/**/*.spec.ts"] } }',
                       "src/Foo.vue": "<template/>", "src/Bar.vue": "<template/>", "src/__tests__/Foo.spec.ts": "it('x', () => {})"}.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text, encoding="utf-8")
    return str(tmp_path)


def test_a_project_that_is_a_path_has_a_whole_suite_form_the_plan_reads():
    assert [(s["tool"], s["args"]) for s in checkplan.plan_check("proj-test components/vue-edit-form-inputs unit")[0]] == [("run_suite", {"suite": "unit"})]
    assert not checkplan.plan_check("proj-test ../etc unit")[0]


def test_the_tests_of_a_source_are_the_ones_with_its_name_nearest_first():
    listing = ["src/Foo.vue", "src/__tests__/Foo.spec.ts", "other/foo.test.ts", "e2e/foo.spec.ts", "src/Bar.vue"]
    assert improvecheck.tests_of(listing, ["src/Foo.vue"]) == ["src/__tests__/Foo.spec.ts", "other/foo.test.ts"]
    assert improvecheck.tests_of(listing, ["src/Bar.vue"]) == []


def test_an_existing_test_of_the_named_file_is_the_check_in_the_runner_form(tmp_path):
    root = _tree(tmp_path)
    made = improvecheck.improvement_check_plan(root, "components/demo", "demo-1-x-improvements", ITEMS)
    assert made == {"check": "npx vitest run src/__tests__/Foo.spec.ts", "new_files": [], "tests": ["src/__tests__/Foo.spec.ts"]}
    assert [(s["tool"], s["args"]) for s in checkplan.plan_check(made["check"])[0]] == [("run_unit_spec", {"spec": "src/__tests__/Foo.spec.ts"})]


def test_a_file_with_no_test_gets_a_new_test_path_the_runner_collects_and_the_check_is_red_before(tmp_path):
    root = _tree(tmp_path)
    made = improvecheck.improvement_check_plan(root, "components/demo", "demo-1-x-improvements", NEW)
    assert made["tests"] == [] and len(made["new_files"]) == 1
    spec = made["new_files"][0]
    assert made["check"] == "npx vitest run " + spec and spec.endswith(".spec.ts")
    assert measure.base_class(made["check"], [], lambda path: False) == measure.CLASS_CREATES, "no such file on the base: red before"


def test_a_project_with_no_runner_gets_no_check_and_never_the_whole_suite(tmp_path):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    assert improvecheck.improvement_check_plan(str(tmp_path), "demo", "demo-1-x-improvements", ITEMS) == {}


def test_the_rendered_task_names_its_check_and_passes_the_readiness_check_in_both_forms(tmp_path):
    root = _tree(tmp_path)
    for items, new in ((ITEMS, False), (NEW, True)):
        made = improvecheck.improvement_check_plan(root, "components/demo", "demo-1-x-improvements", items)
        text = improve.render_improvement_task("components/demo", "demo-1-x", items, "2026-11-10", made["check"], (), made["new_files"])
        flat = taskfile.flat(taskfile.parse(text)[0])
        assert flat["check"] == made["check"] and "proj-test" not in text
        assert (made["new_files"] == [] and "new_files" not in flat) or made["new_files"][0] in flat["new_files"]
        assert bool(made["new_files"]) == new and made["check"] in flat["acceptance"]
        assert taskready.refusals(taskready.check_ready_text(root, text)) == [], "the queue's door takes it"


def test_a_task_with_no_check_keeps_the_plain_acceptance():
    text = improve.render_improvement_task("demo", "demo-1-x", ITEMS, "2026-11-10")
    assert taskfile.flat(taskfile.parse(text)[0])["acceptance"] == improve.ACCEPTANCE and "check:" not in text
