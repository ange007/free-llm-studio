"""`rigcore.panel.improvecheck` - the `check:` of an improvement task: a test the rig can run, never the project's whole suite.

The filing used to write `check: proj-test <project> <suite>` (measured 2026-11-09: 26 vue-edit-form-inputs improvement tasks held `not_ready`, "its check
cannot be measured (no_runner)"; a whole suite is green on the base before any work, so it proves nothing either). An improvement concerns a few source
files; the check is the test of THOSE files, in the project's own runner form, and when the tree has none, a NEW test file at a path the runner collects:

  1. a test file the improvements name themselves (`where` is a test file that exists), then the existing tests of the named source files (a test whose
     file name is the source's: `Foo.vue` -> `Foo.spec.ts`, `__tests__/foo.test.ts`), at most `MAX_TESTS`, the ones nearest the source first;
  2. else a new test file (`collected.collected_spec_path`: where the runner collects it, named after the improvement task), listed in `new_files:`; the room
     writes it first, asserting what the touched code does today, so the check is red before (no file) and green after.

The runner form is the scout's stage 0 (`scout.make_stage0`: `npx vitest run <spec>`, `php artisan test <spec>`), the one place that knows it. A project with
no test runner (stage 0 would set one up) or only `npm test` gets no check: the readiness check says so, and nothing pretends a whole suite is one.
"""
import os
import re

import rigcore.common.collected as _collected
import rigcore.common.taskready as _taskready
import rigcore.review.anchors as _anchors

MAX_TESTS = 3                     # existing test files one check runs
_TEST_NAME = re.compile(r"(?i)\.(?:test|spec)\.[cm]?[jt]sx?$|Tests?\.php$")


def _stem(path):
    """The name of `path` without its test suffix or extension, lower case and letters and digits only: `Foo.spec.ts`, `Foo.vue` and `foo.ts` read `foo`."""
    name = os.path.basename(path)
    name = _TEST_NAME.sub("", name) if _TEST_NAME.search(name) else name.rsplit(".", 1)[0]
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _common(a, b):
    """How many leading folders two paths share: the nearer test is the better one."""
    n = 0
    for x, y in zip(a.split("/")[:-1], b.split("/")[:-1]):
        if x != y:
            break
        n += 1
    return n


def tests_of(listing, sources):
    """The existing test files that are the tests of `sources` (paths): a test whose stem is a source's, out of `listing` (the tree's tracked files), the ones
    nearest the source first, at most `MAX_TESTS`. An e2e test is not one (the unit runner never collects it)."""
    tests = [p for p in listing if _taskready.is_test_file(p) and "e2e" not in p.split("/")[:-1]]
    found = []
    for source in sources:
        if _taskready.is_test_file(source):
            continue
        near = sorted((p for p in tests if _stem(p) == _stem(source) and _stem(source)), key=lambda p: (-_common(p, source), p))
        found += [p for p in near if p not in found]
    return found[:MAX_TESTS]


def improvement_check_plan(root, project, task, items):
    """`{"check", "new_files", "tests"}` for the improvement task `task` of `project` (tree `root`) whose list is `items`; `{}` when no test command can be
    written (no runner in the tree: stage 0 would have to set one up, or the project's only command is the whole suite). `tests` are the existing test files
    the check runs, `new_files` the one new test file when there is none."""
    from rigcore import scout as _scout
    wheres = [_anchors.parse_where(item.get("where"))[0] for item in items or []]
    sources = list(dict.fromkeys(path for path in wheres if path))
    stage = _scout.make_stage0(root, project, task, {"files": [p for p in sources if not _taskready.is_test_file(p)]}, "")
    spec, command = str(stage.get("spec") or ""), str(stage.get("check") or "")
    if not spec or spec not in command or stage.get("setup"):
        return {}
    listing = _collected._listing_at_head(root)["files"]
    named = [p for p in sources if _taskready.is_test_file(p) and p in listing and "e2e" not in p.split("/")[:-1]]
    tests = list(dict.fromkeys(named + tests_of(listing, sources)))[:MAX_TESTS]
    if tests:
        return {"check": command.replace(spec, " ".join(tests)), "new_files": [], "tests": tests}
    return {"check": command, "new_files": [spec], "tests": []}


__all__ = ["MAX_TESTS", "improvement_check_plan", "tests_of"]
