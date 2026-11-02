"""Step 13's own canary (docs/TASKS/proposed/rig-core-2026-09-29-step-13-review-moves-to-rigcore-
review.md): a name now owned by `rigcore.review.*`, patched on the bridge module, must reach the
rigcore module through the forwarding shim - and the reviewer tool's spec must stay byte-identical,
because the canvas registers client tools globally by name (memory: canvas-client-tool-versioning).
"""
import hashlib
import json

import conftest

import pytest

# sha256 of json.dumps(REVIEW_TOOL_SPEC, sort_keys=True, ensure_ascii=False) evaluated from bridge.py at
# e4f2f79, the parent of the step 13 move.
# rig-review-2026-11-02: submit_review_v6 (v5 was 3982e60d...; v4 was dcdc8c99..., v3 29343bec..., v2 c5568f76..., v1 bb214be7...)
REVIEW_TOOL_SPEC_SHA256 = "7de00dac2302a0e946f1c17b42bcd0aa43972236075e31d97eda27ef6be31714"


@pytest.mark.parametrize("module_name,name", [
    ("static", "next_review_lane"),
    ("arbiter", "maybe_run_arbiter"),
    ("sweeps", "sweep_stale_runs"),
    ("start", "start_reviewer"),
])
def test_stubbing_a_bridge_name_reaches_the_moved_module(tmp_path, module_name, name):
    module, _router = conftest.load_bridge(tmp_path)
    pkg = __import__("rigcore.review." + module_name, fromlist=["x"])

    def fake(*args, **kwargs):
        return "canary"

    setattr(module, name, fake)
    assert getattr(pkg, name) is fake, (
        "the forwarding shim did not mirror bridge.module.%s onto rigcore.review.%s - moves.json may be "
        "missing a '%s': 'review.%s' entry" % (name, module_name, name, module_name))


def test_the_review_tool_spec_is_byte_identical_after_the_move(tmp_path):
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.review.verdict as verdict

    # rig-prompts-2026-10-04-review-prompts-disagree-on-what-a-finding-is: v2 (one finding rule); v1 still read
    assert verdict.REVIEW_TOOL == "submit_review_v6" and {"submit_review_v5", "submit_review_v4", "submit_review_v3", "submit_review_v2", "submit_review_v1"} <= set(verdict.REVIEW_TOOL_NAMES)
    assert verdict.REVIEW_TOOL_SPEC is module.REVIEW_TOOL_SPEC
    digest = hashlib.sha256(json.dumps(verdict.REVIEW_TOOL_SPEC, sort_keys=True,
                                       ensure_ascii=False).encode("utf-8")).hexdigest()
    assert digest == REVIEW_TOOL_SPEC_SHA256


def test_moved_names_are_gone_from_bridge_source(tmp_path):
    conftest.load_bridge(tmp_path)
    src = open(conftest.BRIDGE_PATH, encoding="utf-8").read()
    for fn in ("start_reviewer", "run_static_review", "maybe_run_arbiter", "sweep_stale_runs"):
        assert "\ndef %s(" % fn not in src, fn
