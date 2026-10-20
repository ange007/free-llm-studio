"""Step 08's own canary (`docs/TASKS/proposed/rig-core-2026-09-29-step-08-goal-records-and-findings-
move.md`, following step 07's own pattern): patching `bridge.module.recall_goal`/`save_goal` - both
now owned by `rigcore.records` - must reach a real caller three levels up
(records L2 -> merge.policy L7), through the step-00 forwarding shim, not only set an attribute
nobody reads. `recall_goal`/`save_goal` are file-backed (not part of `conftest`'s network Router), so
this stubs them directly the way `test_rigcore_common_canary.py` stubbed `log` - `merge_allowed` itself
is patched directly on the already-loaded `rigcore.merge.policy` module (a plain same-module patch,
not through the forwarding shim) purely to keep this canary narrow to what step 08 moved.
"""
import conftest


def test_stubbing_bridge_recall_goal_reaches_merge_policys_own_call(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)

    import rigcore.records as records_pkg
    seen = {}

    def fake_recall_goal(cid):
        seen["recall_goal_cid"] = cid
        return {"merge_ok": None, "merge_why": None}

    module.recall_goal = fake_recall_goal
    assert records_pkg.recall_goal is fake_recall_goal, (
        "the forwarding shim did not mirror bridge.module.recall_goal onto rigcore.records - "
        "moves.json may be missing a 'recall_goal': 'records' entry")

    saved = {}

    def fake_save_goal(cid, row):
        saved["cid"] = cid
        saved["row"] = dict(row)

    module.save_goal = fake_save_goal
    assert records_pkg.save_goal is fake_save_goal

    import rigcore.merge.policy as policy_pkg
    # Narrows the canary to records: publish_merge_gate's own merge_verdict() call (merge_allowed's caller) is step 04's
    # concern, already proven by that step's own tests - patched directly here, not through _legacy.
    policy_pkg.merge_verdict = lambda cid: (True, "canary ok", False)

    result = policy_pkg.publish_merge_gate("canary-cid")

    assert result is True
    assert seen.get("recall_goal_cid") == "canary-cid", (
        "rigcore.merge.policy.publish_merge_gate did not reach the stubbed recall_goal through "
        "rigcore.records - the forwarding shim or the move's own _records.recall_goal "
        "qualification broke")
    assert saved.get("cid") == "canary-cid"
    assert saved.get("row", {}).get("merge_ok") is True
    assert saved.get("row", {}).get("merge_why") == "canary ok"
