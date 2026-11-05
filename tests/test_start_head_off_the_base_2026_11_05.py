"""2026-11-05, owner cards: pie-js `pie-js-remove-source-text-assertion-tests`, room 06e812e0 recorded `start_head` 6dba33f9, a commit on the TASK
branch (not on the base `future`) where `rail.test.ts` exists. `parked.dispatch_base` returned it, `onbase.dispatch_verdict` read the tracked files
there, took the check's test for an existing one, ran it on the base checkout where the file is missing ("No test files found") and parked the task
as unmeasurable. The base head used for the measurement is the checkout's own, or the room's `start_head` only when it is on that base
(`onbase.base_reachable_head`). Tier 1, no network."""
import conftest  # noqa: F401
from test_check_measurable_before_dispatch import COMPONENT, NO_FILES, _Sk, _component, _mods, _task, _write
from test_gate_load_storm_base_and_conflict_2026_10_24 import _git

import rigcore.common.parked as parked

RAIL = "packages/element/src/__tests__/rail.test.ts"


def _repo(tmp_path):
    """A base with no rail test, and a task branch one commit ahead that has it. Returns (root, base_sha, branch_sha) with the base checked out."""
    root = tmp_path / "projects" / COMPONENT
    _component(root)
    _git(root, "init", "-q", "-b", "future")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    base = _git(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-qb", "rig/task")
    _write(root, RAIL, "a test the task branch added")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "task branch commit")
    branch = _git(root, "rev-parse", "HEAD")
    _git(root, "checkout", "-q", "future")
    return root, base, branch


def test_a_start_head_on_the_task_branch_is_not_the_base_the_check_is_read_on(tmp_path):
    _measure, onbase, _plan = _mods()
    root, base, branch = _repo(tmp_path)
    text = _task("npx vitest run " + RAIL, [RAIL])
    rows = [{"_cid": "06e812e0", "task": "t1", "projects": [COMPONENT], "created": "2026-11-04T10:00:00Z", "start_head": branch[:8]}]
    assert parked.dispatch_base(rows, COMPONENT, "t1") == branch[:8], "the record still says what it says"
    onbase._serverkit.sk_call = sk = _Sk(NO_FILES)
    got = onbase.dispatch_verdict(COMPONENT, str(root), text, {}, True, base=branch[:8])
    assert got == ("", "", "creates"), "the file is not on the base: the task creates it, nothing is parked"
    assert sk.calls == [], "no run of a test that is not there"
    assert onbase.base_reachable_head(str(root), branch) == "" and onbase.base_reachable_head(str(root), "") == ""


def test_a_start_head_on_the_base_is_still_the_base_the_check_is_read_on(tmp_path):
    _measure, onbase, _plan = _mods()
    root, base, branch = _repo(tmp_path)
    assert onbase.base_reachable_head(str(root), base) == base
    _write(root, "later.txt", "x")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "the base moved on")
    assert onbase.base_reachable_head(str(root), base) == base, "an ancestor of the base head stands"
