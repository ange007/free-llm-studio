"""Step 11's own canary (docs/TASKS/proposed/rig-core-2026-09-29-step-11-room-creation-moves-to-
rigcore-dispatch.md), following the step 07-10 pattern: a name now owned by `rigcore.dispatch`,
patched on the bridge module, must reach a real caller through the step-00 forwarding shim.
"""
import conftest


def test_stubbing_bridge_may_start_reaches_the_gate_every_start_asks(tmp_path):
    """`may_start` lives in `rigcore.admission`; a stub set on the bridge module must be the very object the
    modules that start rooms resolve, not only an attribute nobody reads."""
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.admission as admission_pkg

    def fake_may_start(*args, **kwargs):
        return "canary-slot"

    module.may_start = fake_may_start
    assert admission_pkg.may_start is fake_may_start, (
        "the forwarding shim did not mirror bridge.module.may_start onto rigcore.admission - "
        "moves.json may be missing a 'may_start': 'admission' entry")
    assert admission_pkg.may_start() == "canary-slot"


def test_dispatch_owns_the_room_creation_names_and_bridge_reexports_them(tmp_path):
    """The moved names live in rigcore.dispatch and stay reachable as `bridge.<name>` (the
    re-export line), so every untouched caller in bridge.py keeps working."""
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.dispatch as dispatch_pkg

    for name in ("start_conversation", "canvas_agent_settings", "canvas_hooks", "profiles",
                 "queue_task", "TOOL_PROFILES"):
        assert getattr(dispatch_pkg, name) is getattr(module, name), name
    bridge_src = open(conftest.BRIDGE_PATH, encoding="utf-8").read()
    assert "\ndef start_conversation(" not in bridge_src
    assert "\ndef queue_task(" not in bridge_src
