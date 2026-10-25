"""The result parsers the python and rust templates name (`pytest`, `unittest`, `cargo-test`; toolchain packs design section 8): counts,
the failing tests with where they failed, a file that did not import or a crate that did not compile read as `load_site` (never a red test),
nothing collected, and their excerpts (obs_trim's PARSER_KEEP is the registry's KEEP_LINE, held equal by test_result_parsers)."""
import conftest  # noqa: F401
from rigcore.actions import parsers

PYTEST_RED = """F.                                                                       [100%]
=================================== FAILURES ===================================
_______________________ AddTest.test_fixture_red_adds_wrongly _______________________

self = <tests.test_add.AddTest testMethod=test_fixture_red_adds_wrongly>

    def test_fixture_red_adds_wrongly(self):
>       self.assertEqual(add(2, 2), 5)
E       AssertionError: 4 != 5

tests/test_add.py:8: AssertionError
=========================== short test summary info ============================
FAILED tests/test_add.py::AddTest::test_fixture_red_adds_wrongly - AssertionError: 4 != 5
1 failed, 1 passed in 0.03s
"""
PYTEST_UNLOADED = """
==================================== ERRORS ====================================
______________________ ERROR collecting tests/test_x.py _______________________
ImportError while importing test module '/src/p/tests/test_x.py'.
E   ModuleNotFoundError: No module named 'requests'
=========================== short test summary info ============================
ERROR tests/test_x.py - ModuleNotFoundError: No module named 'requests'
1 passed, 1 error in 0.12s
"""
UNITTEST_RED = """test_fixture_red_adds_rightly (tests.test_add.AddTest.test_fixture_red_adds_rightly) ... ok
test_fixture_red_adds_wrongly (tests.test_add.AddTest.test_fixture_red_adds_wrongly) ... FAIL

======================================================================
FAIL: test_fixture_red_adds_wrongly (tests.test_add.AddTest.test_fixture_red_adds_wrongly)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/src/fixture/tests/test_add.py", line 8, in test_fixture_red_adds_wrongly
    self.assertEqual(add(2, 2), 5)
AssertionError: 4 != 5

----------------------------------------------------------------------
Ran 2 tests in 0.001s

FAILED (failures=1)
"""
UNITTEST_UNLOADED = """test_y (unittest.loader._FailedTest.test_y) ... ERROR

======================================================================
ERROR: test_y (unittest.loader._FailedTest.test_y)
----------------------------------------------------------------------
ImportError: Failed to import test module: test_y
Traceback (most recent call last):
ModuleNotFoundError: No module named 'yaml'

----------------------------------------------------------------------
Ran 1 test in 0.000s

FAILED (errors=1)
"""
CARGO_RED = """running 2 tests
test tests::fixture_red_adds_rightly ... ok
test tests::fixture_red_adds_wrongly ... FAILED

failures:

---- tests::fixture_red_adds_wrongly stdout ----

thread 'tests::fixture_red_adds_wrongly' panicked at src/lib.rs:13:9:
assertion `left == right` failed
  left: 4
 right: 5

failures:
    tests::fixture_red_adds_wrongly

test result: FAILED. 1 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s
"""
CARGO_BROKEN = """   Compiling rigfixture v0.1.0 (/src/fixture)
error[E0425]: cannot find value `x` in this scope
 --> src/lib.rs:3:5
  |
3 |     x
  |     ^ not found in this scope

error: could not compile `rigfixture` (lib test) due to 1 previous error
"""


def test_pytest_counts_the_failures_and_reads_a_file_that_did_not_import_apart():
    p = parsers.get("pytest")
    assert p.summary(PYTEST_RED) == {"passed": 1, "failed": 1, "skipped": 0, "files_total": 0, "files_failed": 0, "reported": True}
    found, complete = p.failing(PYTEST_RED)
    assert complete and found == [{"id": "tests/test_add.py::AddTest::test_fixture_red_adds_wrongly", "file": "tests/test_add.py", "line": 8,
                                   "message": "AssertionError: 4 != 5"}]
    assert p.summary(PYTEST_UNLOADED)["failed"] == 0 and p.summary(PYTEST_UNLOADED)["files_failed"] == 1
    assert p.load_site(PYTEST_UNLOADED) == [{"file": "tests/test_x.py", "line": 0, "why": "ModuleNotFoundError: No module named 'requests'"}]
    assert p.failing(PYTEST_UNLOADED) == ([], True)
    assert p.not_collected("no tests ran in 0.01s\n") == "no tests ran" and p.missing("rig: no test files\n") == "rig: no test files"
    assert "FAILED tests/test_add.py::AddTest::test_fixture_red_adds_wrongly" in p.excerpt(PYTEST_RED)


def test_unittest_counts_the_failures_and_reads_a_module_that_did_not_import_apart():
    p = parsers.get("unittest")
    assert p.summary(UNITTEST_RED) == {"passed": 1, "failed": 1, "skipped": 0, "files_total": 0, "files_failed": 0, "reported": True}
    found, complete = p.failing(UNITTEST_RED)
    assert complete and found[0]["id"] == "tests.test_add.AddTest.test_fixture_red_adds_wrongly" and found[0]["line"] == 8
    assert found[0]["file"] == "tests/test_add.py" and found[0]["message"] == "AssertionError: 4 != 5"
    assert p.summary(UNITTEST_UNLOADED)["failed"] == 0 and p.summary(UNITTEST_UNLOADED)["reported"] is False
    assert p.load_site(UNITTEST_UNLOADED)[0]["why"] == "ModuleNotFoundError: No module named 'yaml'"
    assert p.not_collected("Ran 0 tests in 0.000s\n\nOK\n") == "Ran 0 tests"


def test_cargo_test_counts_the_failures_and_reads_a_crate_that_did_not_compile_apart():
    p = parsers.get("cargo-test")
    assert p.summary(CARGO_RED) == {"passed": 1, "failed": 1, "skipped": 0, "files_total": 1, "files_failed": 0, "reported": True}
    found, complete = p.failing(CARGO_RED)
    assert complete and found == [{"id": "tests::fixture_red_adds_wrongly", "file": "src/lib.rs", "line": 13, "message": "assertion `left == right` failed"}]
    assert p.load_site(CARGO_BROKEN) == [{"file": "src/lib.rs", "line": 3, "why": "cannot find value `x` in this scope"}]
    assert p.summary(CARGO_BROKEN)["reported"] is False and p.load_site(CARGO_RED) == []
    assert "test tests::fixture_red_adds_wrongly ... FAILED" in p.excerpt(CARGO_RED)


def test_the_three_are_in_the_registry_and_the_headers_name_them():
    assert {"pytest", "unittest", "cargo-test"} <= set(parsers.names())
    assert parsers.of("---SUITE pack=python313@ab12cd34 suite=unit parser=pytest tree=abc---\n" + PYTEST_RED).NAME == "pytest"
