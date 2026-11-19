"""A lint script alone is never a stage's check (a lint-only stage is a regression check the dispatcher does not hold, so it proves nothing), and a test that
already exists is not taken as a stage's own check (whether it is red on the base is not measured here; the dispatcher holds a stage whose test is green there).
"""
from test_split_check_derived_or_run_whole import PROJECT, WHOLE, _full_source_stage, _split, _stage


def test_lint_alone_is_never_a_stages_check():
    s = _split()
    assert "lint" not in s.STAGE_BUILD_SCRIPTS
    assert s.derive_stage_check(_full_source_stage(), WHOLE, PROJECT, lambda p: True, {"lint": "eslint ."}) is None


def test_an_existing_test_is_not_taken_as_the_stages_check():
    s = _split()
    existing = _stage("a-tests", ["src/a.ts", "src/__tests__/a.test.ts"], [], WHOLE)
    assert s.derive_stage_check(existing, WHOLE, PROJECT, lambda p: True, {}) is None
