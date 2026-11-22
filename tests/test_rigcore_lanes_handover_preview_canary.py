"""Step 12's own canary (docs/TASKS/proposed/rig-core-2026-09-29-step-12-lanes-handover-and-preview-
move.md), same pattern as steps 07-11: a name now owned by `rigcore.lanes`, `rigcore.handover` or
`rigcore.preview`, patched on the bridge module, must be the object the rigcore module resolves.
"""
import conftest

import pytest


@pytest.mark.parametrize("module_name,name", [
    ("lanes", "tier_chain"),
    ("handover_refusal", "looks_like_refusal"),
    ("preview", "preview_line"),
])
def test_stubbing_a_bridge_name_reaches_the_moved_module(tmp_path, module_name, name):
    module, _router = conftest.load_bridge(tmp_path)
    pkg = __import__("rigcore." + module_name, fromlist=["x"])

    def fake(*args, **kwargs):
        return "canary"

    setattr(module, name, fake)
    assert getattr(pkg, name) is fake, (
        "the forwarding shim did not mirror bridge.module.%s onto rigcore.%s - moves.json may be "
        "missing a '%s': '%s' entry" % (name, module_name, name, module_name))


def test_moved_names_live_in_their_modules_and_bridge_reexports_them(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.handover as handover
    import rigcore.lanes as lanes
    import rigcore.preview as preview

    for pkg, names in ((lanes, ("auto_tier", "wait_for_lane", "budget_watch", "PEER_LANES")),
                       (handover, ("maybe_auto_handover", "refusal_streak", "BRANCH_TASK_RE")),
                       (preview, ("card_build_preview", "preview_plan", "BUILD_ERROR"))):
        for name in names:
            assert getattr(pkg, name) is getattr(module, name), name
    src = open(conftest.BRIDGE_PATH, encoding="utf-8").read()
    for fn in ("maybe_auto_handover", "auto_tier", "card_build_preview"):
        assert "\ndef %s(" % fn not in src, fn
