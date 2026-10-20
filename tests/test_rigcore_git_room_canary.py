"""Step 10's own canary (docs/TASKS/proposed/rig-core-2026-09-29-step-10-git-worktrees-and-room-
helpers-move.md), following steps 07/08/09's own pattern: patching a name now owned by `rigcore.git`
or `rigcore.room` on `bridge.module` must reach a real caller through the step-00 forwarding shim, not
only set an attribute nobody reads.
"""
import conftest


def test_stubbing_bridge_branch_head_reaches_gits_own_call(tmp_path):
    """`branch_head` moved to `rigcore.git`; `rigcore.merge.finish.git_finish_branch` already calls
    it through `_legacy` today (unmoved until this step) - after the move it must resolve to the
    same, real `rigcore.git.branch_head`, and a stub on the bridge module must still reach it."""
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.git as git_pkg

    seen = {}

    def fake_branch_head(cid, project):
        seen["args"] = (cid, project)
        return "deadbeef"

    module.branch_head = fake_branch_head
    assert git_pkg.branch_head is fake_branch_head, (
        "the forwarding shim did not mirror bridge.module.branch_head onto rigcore.git - moves.json "
        "may be missing a 'branch_head': 'git' entry")

    result = git_pkg.branch_head("cid-1", "demo-proj")
    assert result == "deadbeef"
    assert seen["args"] == ("cid-1", "demo-proj")


def test_stubbing_bridge_last_agent_text_reaches_rooms_own_call(tmp_path):
    """`last_agent_text` moved to `rigcore.room`; the same forwarding-shim proof as above."""
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.room as room_pkg

    def fake_last_agent_text(cid):
        return "canary-text-%s" % cid

    module.last_agent_text = fake_last_agent_text
    assert room_pkg.last_agent_text is fake_last_agent_text, (
        "the forwarding shim did not mirror bridge.module.last_agent_text onto rigcore.room - "
        "moves.json may be missing a 'last_agent_text': 'room' entry")

    assert room_pkg.last_agent_text("cid-2") == "canary-text-cid-2"


def test_room_registers_conversation_gone_at_import(tmp_path):
    """Acceptance: room registers the conversation_gone hook. Loading bridge.py (which imports
    rigcore.room) must leave `common.hooks`'s own registration pointed at `rigcore.room`'s
    `conversation_gone`, not require bridge.py to register it itself (that registration line was
    deleted from bridge.py in this step's own commit)."""
    module, _router = conftest.load_bridge(tmp_path)
    import rigcore.common.hooks as hooks_pkg
    import rigcore.room as room_pkg

    assert hooks_pkg._on_conversation_gone is room_pkg.conversation_gone
    bridge_src = open(conftest.BRIDGE_PATH, encoding="utf-8").read()
    assert "set_on_conversation_gone(" not in bridge_src, (
        "bridge.py should no longer register conversation_gone itself - rigcore.room does, at its "
        "own import time")
