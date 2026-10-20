"""Step 03's own risk note (`docs/TASKS/done/rig-core-2026-09-29-step-03-the-gate-moves-to-rigcore-
gate.md`): `goal-watch.py` calls `b.gate_run`, `b.validate_gate_run`, `b.lint_gate_run`,
`b.autofix_gate_run`, `b.hygiene_check` and `b.hygiene_auto_fix` by attribute on the loaded bridge
module (`b`) - none of them qualified, all six now living in `rigcore.gate.*` instead of bridge.py
itself. The re-export block (`from rigcore.gate.* import *`) is what keeps every one of them
reachable the old way; this asserts all six by name rather than trusting the general test suite to
happen to exercise every one of them.
"""
import conftest


SIX_NAMES = ["gate_run", "validate_gate_run", "lint_gate_run", "autofix_gate_run",
             "hygiene_check", "hygiene_auto_fix"]


def test_goal_watch_names_all_resolve_on_the_loaded_bridge(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    missing = [n for n in SIX_NAMES if not callable(getattr(module, n, None))]
    assert not missing, "goal-watch's own b.<name> calls would fail on: %s" % missing
