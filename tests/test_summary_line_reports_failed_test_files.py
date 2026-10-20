"""summary_line() / component_summary() (bridge.py) name a test file that failed to even load,
instead of reading all-green (rig-bridge-2026-09-28-the-test-summary-hides-failed-test-files).

Task: docs/TASKS/rig-bridge-2026-09-28-the-test-summary-hides-failed-test-files.md

Measured: pie-js-12's gate recorded `test_line: "Tests: 111 passed (111)"` (`component_summary()`,
the JS/vitest path `component_gate_run()` uses for a library package) as RED - the exit code had
already, correctly, called the run red, but the line a person actually reads said nothing failed. The
cause sat only in `test_fail_excerpt`: `FAIL packages/core/src/index.test.ts` and six more, whole
files vitest never even ran, which never move the "N passed" count either function's own marker
search reads. Both functions must say so on the summary line itself, e.g. "Tests: 111 passed (111)
· 7 test files failed to load" - `summary_line()` (the PHPUnit-shaped app path, `gate_run()`) and
`component_summary()` (the vitest/jest/mocha/node path) share one counter, `failed_test_file_count()`,
tested directly at the bottom.
"""


import importlib

import conftest


def _result():
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module("rigcore.actions.result")


def _app(text):
    """The summary line of an application's suite (what `gate_run` records)."""
    return _result().shape(text)["line"]


def _pkg(text):
    """The summary line of a package's own runner (what `component_gate_run` records)."""
    return _result().shape(text, style="package")["line"]


def _files(text):
    return _result().shape(text)["counts"]["files_failed"]


def _vitest_output(passed=111, failed_files=None):
    """The raw shape vitest's own default reporter prints: a `FAIL <path>` line per file that failed
    to even load, then its own summary line with no colon after "Tests" - `component_summary()`'s
    regex accepts that (`^Tests:? ...`) and always re-prefixes with "Tests: " on the way out, which is
    exactly why pie-js-12's own recorded field reads "Tests: 111 passed (111)" with a colon it never
    had in vitest's own output."""
    failed_files = failed_files or []
    lines = []
    for path in failed_files:
        lines.append("FAIL  %s [ %s ]" % (path, path))
        lines.append("Error: Cannot find module './missing-dep'")
    lines.append("")
    lines.append(" Tests  %d passed (%d)" % (passed, passed))
    return "\n".join(lines)


def _phpunit_output(tests=111, assertions=300, failures=0, errors=0, extra_fail_files=None):
    """The shape PHPUnit's own summary line takes - `summary_line()`'s own marks ("Tests:", "OK (",
    "FAILURES", "ERRORS") are literally PHPUnit's words. `extra_fail_files` is not a real PHPUnit
    shape - it stands in for whatever upstream marker a runner behind `sk-run` prints when a whole
    test file could not even be collected, proving the shared `failed_test_file_count()` plumbing
    `summary_line()` now also runs over its own text works the same way regardless of which runner's
    output it is reading."""
    lines = []
    for path in (extra_fail_files or []):
        lines.append("FAIL  %s" % path)
    if failures or errors:
        lines.append("FAILURES!")
        lines.append("Tests: %d, Assertions: %d, Failures: %d, Errors: %d."
                     % (tests, assertions, failures, errors))
    else:
        lines.append("OK (%d tests, %d assertions)" % (tests, assertions))
    return "\n".join(lines)


# --------------------------------------------------------------------------------------------------
# summary_line() - the PHPUnit-shaped app path (gate_run's own sk-run "run_tests" call)
# --------------------------------------------------------------------------------------------------

def test_summary_line_unchanged_on_an_ordinary_green_phpunit_run():
    text = _phpunit_output(tests=111, assertions=300)
    assert _app(text) == "OK (111 tests, 300 assertions)"


def test_summary_line_unchanged_on_an_ordinary_red_phpunit_run():
    """Ordinary PHPUnit failures already say so on their own summary line - nothing to add."""
    text = _phpunit_output(tests=111, assertions=300, failures=5)
    line = _app(text)
    assert "Failures: 5" in line
    assert "failed to load" not in line


def test_summary_line_names_the_failed_file_count_when_present():
    """Whatever runner sits behind `sk-run` for an app, a `FAIL <path>` marker for a file that never
    ran must not be swallowed the way pie-js-12's own PHPUnit-unrelated case was."""
    text = _phpunit_output(tests=111, assertions=300,
                           extra_fail_files=["tests/Feature/TariffTest.php",
                                             "tests/Feature/CheckoutTest.php"])
    line = _app(text)
    assert "OK (111 tests, 300 assertions)" in line
    assert "2 test files failed to load" in line


def test_summary_line_singular_for_one_failed_file():
    text = _phpunit_output(tests=40, assertions=80, extra_fail_files=["tests/OneTest.php"])
    line = _app(text)
    assert "1 test file failed to load" in line
    assert "1 test files" not in line


# --------------------------------------------------------------------------------------------------
# component_summary() - the library/component path (component_gate_run, vitest/jest/mocha/node)
# --------------------------------------------------------------------------------------------------

def test_component_summary_unchanged_when_nothing_failed_to_load():
    text = _vitest_output(passed=25, failed_files=[])
    assert _pkg(text) == "Tests: 25 passed (25)"


def test_component_summary_names_the_failed_file_count_pie_js_12():
    """The exact shape measured on pie-js-12: 111 passed, 7 files that never ran."""
    failed = ["packages/core/src/index.test.ts"] + [
        "packages/core/src/mod%d.test.ts" % i for i in range(6)]
    assert len(failed) == 7
    text = _vitest_output(passed=111, failed_files=failed)
    line = _pkg(text)
    assert line.startswith("Tests: 111 passed (111)")
    assert "7 test files failed to load" in line


def test_component_summary_does_not_double_count_the_same_file():
    """A file that prints its own FAIL marker twice (a retry, a second reporter section) is one
    file, not two."""
    text = ("FAIL  packages/core/src/index.test.ts [ packages/core/src/index.test.ts ]\n"
           "some noise\n"
           "FAIL  packages/core/src/index.test.ts [ packages/core/src/index.test.ts ]\n"
           " Tests  10 passed (10)\n")
    line = _pkg(text)
    assert "1 test file failed to load" in line


def test_component_summary_ignores_fail_as_a_mere_substring():
    """Only a line that *opens* with the `FAIL` marker counts - a passing assertion whose own message
    happens to contain the word must not."""
    text = "assertion message: this must not FAIL silently\n Tests  5 passed (5)\n"
    line = _pkg(text)
    assert "failed to load" not in line


def test_component_summary_empty_when_no_summary_line_found_at_all():
    """No `Tests:`/mocha/node summary at all still means "" - the failed-file note only ever rides
    alongside a real summary line, it never invents one of its own."""
    text = "FAIL  packages/core/src/index.test.ts [ packages/core/src/index.test.ts ]\nsome crash\n"
    assert _pkg(text) == ""


# --------------------------------------------------------------------------------------------------
# failed_test_file_count() directly - the counter the two functions above share
# --------------------------------------------------------------------------------------------------

def test_failed_test_file_count_zero_on_clean_output():
    assert _files(" Tests  10 passed (10)\n") == 0


def test_failed_test_file_count_strips_ansi_colour_codes():
    esc = "\x1b[31m"
    text = "%sFAIL\x1b[0m  packages/core/src/index.test.ts\n" % esc
    assert _files(text) == 1
