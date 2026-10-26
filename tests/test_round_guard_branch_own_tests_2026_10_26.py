"""rig-bridge-2026-10-26-the-round-guard-reverts-test-files-the-branch-itself-added.

Room 38d600cf (components/vue-block-builder, vbb-tests-schema-roundtrip-fixtures) added tests/fixtures/roundtrip.spec.ts in round 1, its
reviewer asked it to remove that stray never-collected copy, and the s1 guard reset the branch to round 1 twice (2eaf8b5, 2a77fdd -> edd65bc):
the round diff best..current showed `D tests/fixtures/roundtrip.spec.ts`, and any deleted test file counted. A deletion counts only when the
base has the file; a moved test (`git mv`) is not a deletion at all."""
import conftest
import pytest


@pytest.fixture
def R(tmp_path):
    conftest.load_bridge(tmp_path)
    import rigcore.gate.rounds as rounds
    return rounds


ROW = {"task": "vbb-tests-schema-roundtrip-fixtures", "objective": "fixtures/*.json round-trip through src/__tests__/unit/fixtures/roundtrip.spec.ts"}
BEST = {"failed": 0, "files": ["src/__tests__/unit/fixtures/roundtrip.spec.ts", "tests/fixtures/roundtrip.spec.ts"]}


def test_deleting_a_test_the_branch_added_is_not_worse(R):
    current = {"failed": 0, "deleted_tests": [], "emptied_tests": []}           # over the base: nothing of the base is gone
    round_facts = R.parse_diff("M\tsrc/__tests__/unit/fixtures/roundtrip.spec.ts\nD\ttests/fixtures/roundtrip.spec.ts")
    assert round_facts["deleted_tests"] == ["tests/fixtures/roundtrip.spec.ts"]
    assert R.worse_reasons(BEST, current, round_facts, ROW, lang="en") == []


def test_deleting_a_test_the_base_has_is_still_worse(R):
    current = {"failed": 0, "deleted_tests": ["tests/fixtures/roundtrip.spec.ts"], "emptied_tests": []}
    round_facts = R.parse_diff("D\ttests/fixtures/roundtrip.spec.ts")
    got = R.worse_reasons(BEST, current, round_facts, ROW, lang="en")
    assert got == ["test files deleted or emptied: tests/fixtures/roundtrip.spec.ts"]


def test_emptying_a_test_counts_only_when_the_base_has_it(R):
    round_facts = R.parse_diff("M\ttests/a.spec.ts", "0\ttests/a.spec.ts")
    assert R.worse_reasons({"failed": 0, "files": ["tests/a.spec.ts"]}, {"failed": 0}, round_facts, ROW, lang="en") == []
    on_base = {"failed": 0, "emptied_tests": ["tests/a.spec.ts"]}
    assert R.worse_reasons({"failed": 0, "files": ["tests/a.spec.ts"]}, on_base, round_facts, ROW, lang="en")


def test_a_moved_test_is_not_a_deleted_one(R):
    facts = R.parse_diff("R100\ttests/fixtures/roundtrip.spec.ts\tsrc/__tests__/unit/fixtures/roundtrip.spec.ts\nM\tsrc/a.ts")
    assert facts["deleted_tests"] == []
    assert facts["changed"] == ["tests/fixtures/roundtrip.spec.ts", "src/__tests__/unit/fixtures/roundtrip.spec.ts", "src/a.ts"]


def test_the_name_status_is_read_with_renames(R):
    block = R._range_block("/r", "base..br")
    status = block.split("echo ===SIZES===")[0]
    assert " -M --name-status " in status and "--no-renames" not in status


def test_the_snapshot_keeps_what_the_base_lost(R):
    snap = R._snapshot({}, "abc", 1, {"changed": ["x"], "deleted_tests": ["t/a_test.py"], "emptied_tests": ["t/b_test.py"]}, False)
    assert snap["deleted_tests"] == ["t/a_test.py"] and snap["emptied_tests"] == ["t/b_test.py"]
