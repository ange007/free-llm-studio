"""A test file a fix round creates is never "outside the task" (2026-10-27).

Room 2c5428a0 (components/pie-js, pie-js-panel-open-keeps-zoom): its review said "no test covers the cap"; round 2 (head beca221) added
packages/element/src/pie-editor/panel-fit.test.ts and packages/element/e2e/panel-zoom.spec.ts and ran green (1211 unit, 50 e2e), and the s1
guard reset the branch to round 0 (ea5d05d) for "files outside the task (1): packages/element/e2e/panel-zoom.spec.ts": the task named no
files and the finding named no path. A new test adds proof and changes nothing else; a modified file outside the scope is still worse."""
import conftest
import pytest


@pytest.fixture
def R(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.gate.rounds as rounds
    return rounds


ROW = {"task": "pie-js-panel-open-keeps-zoom", "objective": "Opening a panel must not re-zoom the picture",
       "review_findings": [{"where": "packages/element/src/pie-editor/phone.ts:210", "what": "No test covers the cap"}]}
BEST = {"failed": None, "files": ["packages/element/src/pie-editor/phone.ts"]}
CURRENT = {"failed": 0, "deleted_tests": [], "emptied_tests": []}


def test_the_round_that_added_the_asked_tests_is_not_worse(R):
    facts = R.parse_diff("A\tpackages/element/e2e/panel-zoom.spec.ts\nA\tpackages/element/src/pie-editor/panel-fit.test.ts\n"
                         "M\tpackages/element/src/pie-editor/phone.ts")
    assert facts["added_tests"] == ["packages/element/e2e/panel-zoom.spec.ts", "packages/element/src/pie-editor/panel-fit.test.ts"]
    assert R.worse_reasons(BEST, CURRENT, facts, ROW, lang="en") == []


def test_a_new_source_file_or_an_edited_test_outside_the_scope_is_still_worse(R):
    facts = R.parse_diff("A\tpackages/core/src/zoom-keeper.ts\nM\tpackages/core/src/__tests__/export.test.ts")
    assert facts["added_tests"] == []
    got = R.worse_reasons(BEST, CURRENT, facts, ROW, lang="en")
    assert got and "packages/core/src/zoom-keeper.ts" in got[0] and "packages/core/src/__tests__/export.test.ts" in got[0]
