"""Step 02's own canary (`docs/TASKS/proposed/rig-core-2026-09-29-step-02-config-state-and-text-
helpers-move-to-rigcore-common.md`): "patch `bridge.module.log` and assert that a caller in
`rigcore.common` sees it." `log` itself now lives in `rigcore.common`; `wake_watcher` deliberately
stays behind in bridge.py (it is the only reader of `WATCH_DEBOUNCE`, a pre-existing duplicate
top-level assignment left alone rather than silently fixed inside this move - see the module's own
docstring) and calls `log(...)` internally, so it is the real caller this canary needs: unmoved
code, calling into a name that moved, through the star re-export and the `_legacy` forwarding shim
alike.
"""
import conftest


def test_patching_bridge_log_reaches_the_unmoved_caller_through_rigcore_common(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    seen = []
    module.log = lambda *a: seen.append(a)

    # the forwarding shim (bridge.py's __setattr__ override, design 4.1) mirrors the same value
    # onto the module moves.json now says owns the name
    import rigcore.common as common_pkg
    assert common_pkg.log is module.log

    # the real, unmoved caller: wake_watcher's own debounce guard is real, so call it far enough in
    # the future that the guard passes, then let its background thread finish before asserting
    import time
    module._WATCH_WOKE.clear()
    started = module.wake_watcher("canary")
    assert started is True
    for _ in range(200):
        if seen:
            break
        time.sleep(0.02)
    assert seen, "wake_watcher's own log(...) call never reached the patched bridge.module.log"
