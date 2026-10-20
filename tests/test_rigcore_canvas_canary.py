"""Step 07's own canary (`docs/TASKS/proposed/rig-core-2026-09-29-step-07-the-canvas-serverkit-and-
gateway-clients-move.md`): "a canary test proves a stubbed rigcore.canvas.oh_post reaches
rigcore.merge.policy". `oh_get`/`oh_post`/`sk_call` are exactly the names `tests/conftest.py`'s
`load_bridge()` already stubs by setting them on the loaded bridge module
(`module.oh_post = lambda ...`); the step-00 forwarding shim mirrors that onto whichever `rigcore`
module `moves.json` says now owns the name - `canvas`, since this step moved it there. This test
proves that chain actually reaches a real caller three levels up (canvas L1 -> merge L7), not only
that the attribute got set.
"""
import conftest


def test_stubbing_bridge_oh_post_reaches_merge_policys_own_call(tmp_path):
    module, router = conftest.load_bridge(tmp_path)

    import rigcore.canvas as canvas_pkg
    assert canvas_pkg.oh_post is module.oh_post, (
        "the forwarding shim did not mirror bridge.module.oh_post onto rigcore.canvas - "
        "moves.json may be missing an 'oh_post': 'canvas' entry")

    router.routes["oh_post:/bash/execute_bash_command"] = {"stdout": "RC:0\n", "exit_code": 0}

    import rigcore.merge.policy as policy_pkg
    ok, detail = policy_pkg.merge_tree_clean(["demo-project"], "task/canary")

    assert ok is True, detail
    assert any(key.startswith("oh_post:/bash/execute_bash_command") for key, _a, _kw in router.calls), (
        "rigcore.merge.policy.merge_tree_clean did not reach the stubbed oh_post through "
        "rigcore.canvas - the forwarding shim or the move's own _canvas.oh_post qualification broke")
