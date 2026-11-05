"""A validate verdict is reused for the same head only under the same rules.

2026-11-05, room 06e812e0 (pie-js remove-source-text): the validator stopped calling an unreadable tsconfig and TS2307
on an incomplete room tree a FAIL, but the merge was still refused with "validate: 0 ok, 3 FAIL" - the result was cached
per branch head alone, so a head measured under the old rules kept its old verdict for ever.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conftest  # noqa: E402,F401

HEAD = "deadbeef"


def _setup(bridge, cid, **row):
    base = {"branch": "task/demo-branch", "projects": ["demo-project"], "worktree": "abcd1234"}
    base.update(row)
    bridge.module.save_goal(cid, base)
    bridge.module.branch_head = lambda cid, project, fresh=False: HEAD
    bridge.module.changed_code_file_paths = lambda project, branch: ["src/a.ts"]
    calls = []

    def sk_call(tool, args, timeout=1000):
        calls.append(tool)
        return {"exit_code": 0, "output": "OK src/a.ts  [tsc]"}
    bridge.module.sk_call = sk_call
    return calls


def test_a_fail_from_older_rules_is_measured_again(bridge):
    cid = "validate-old-rules"
    calls = _setup(bridge, cid, validate_ok=False, validate_line="validate: 0 ok, 1 FAIL (src/a.ts)", validate_head=HEAD)
    ok, line = bridge.module.validate_gate_run(cid)
    assert calls, "a head measured under older rules must be validated again"
    assert ok is True, line
    row = bridge.module.recall_goal(cid)
    assert row["validate_rules"] == bridge.module.VALIDATE_RULES and row["validate_head"] == HEAD


def test_the_same_head_under_the_same_rules_is_reused(bridge):
    cid = "validate-same-rules"
    calls = _setup(bridge, cid, validate_ok=False, validate_line="validate: 0 ok, 1 FAIL (src/a.ts)", validate_head=HEAD,
                   validate_rules=bridge.module.VALIDATE_RULES)
    ok, line = bridge.module.validate_gate_run(cid)
    assert not calls and ok is False and "FAIL" in line


def test_only_an_unoverruled_fail_under_old_rules_is_stale(bridge):
    stale = bridge.module.fail_under_old_rules
    assert stale({"validate_ok": False}) is True
    assert stale({"validate_ok": False, "validate_rules": bridge.module.VALIDATE_RULES}) is False
    assert stale({"validate_ok": False, "validate_overruled": True}) is False
    assert stale({"validate_ok": True}) is False
    assert stale({}) is False
