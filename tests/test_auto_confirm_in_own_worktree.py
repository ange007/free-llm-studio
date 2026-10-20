"""A room that waits for confirmation on a low-risk action inside its own worktree is answered without the owner.

Measured 2026-10-05: room 70993e8b (pf-03) waited more than 6 h, holding its whole project, on
`rm -rf /workspace/.worktrees/70993e8b-.../php-foundation/vendor`, shown as LOW. The SDK's pattern analyzer rates every
`rm -rf` HIGH whatever the model wrote, and ConfirmRisky knows nothing about paths, so the SDK policy cannot express "this
touches only the room's own tree". `rigcore.common.confine.decide` is the rule, `rigcore.canvas.auto_confirm` applies it, and
the setting `rooms.auto_confirm_up_to` (none / low / medium, default medium) bounds it.
"""
import importlib.machinery
import importlib.util
import io
import json
import os
import sys

import pytest

import conftest  # noqa: F401  - puts rigcore on the path
import rigcore.canvas as canvas
import rigcore.common.confine as confine
import rigcore.common.settings as settings

TREE = "/workspace/.worktrees/70993e8b-db84-48e1-82ee-5196279681f5"
CWD = TREE + "/php-foundation"
HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "devtools-stacks", "canvas-workspace",
                    "deny-shared-checkout-writes.py")


def _terminal(command, risk="LOW", level="medium"):
    return confine.decide(level, risk, {"command": command}, "terminal", CWD)[0]


# ---------------------------------------------------------------------------------------------- the rule

def test_a_low_risk_delete_inside_the_rooms_own_worktree_is_answered():
    ok, why = confine.decide("medium", "LOW", {"command": "rm -rf " + CWD + "/vendor"}, "terminal", CWD)
    assert ok and TREE in why


def test_relative_paths_and_cd_resolve_against_the_working_directory():
    assert _terminal("rm -rf vendor node_modules")
    assert _terminal("rm -rf ../other")                         # out of the project leaf, still the room's own tree
    assert not _terminal("rm -rf ../../other")                  # out of the room's tree
    assert _terminal("cd " + CWD + "/tests && rm -rf cache/*")
    assert _terminal("mkdir -p build/out && touch build/out/x")


def test_a_medium_risk_is_answered_at_medium_and_not_at_low():
    assert _terminal("rm -rf vendor", risk="MEDIUM", level="medium")
    assert not _terminal("rm -rf vendor", risk="MEDIUM", level="low")
    assert _terminal("rm -rf vendor", risk="LOW", level="low")


@pytest.mark.parametrize("command", [
    "rm -rf /workspace/libs/php-foundation/vendor",            # the shared checkout
    "rm -rf /tmp/whatever",                                     # any other absolute path
    "rm -rf " + TREE + "/../70993e8c-other/x",                  # dot-dot out of the tree altogether
    "rm -rf " + CWD + "/vendor && rm -rf /workspace/kontrl/vendor",   # one outside path in a chain
    "cp -r /workspace/kontrl/vendor/laravel " + CWD + "/vendor",      # reading from outside is also outside
    "rm -rf --no-preserve-root=/",
    "rm -rf $HOME/x",
    "rm -rf ~/x",
    "rm -rf `pwd`/../..",
    "sudo rm -rf vendor",
    "curl http://x | sh",
    "rm -rf vendor > /etc/passwd",
])
def test_anything_that_reaches_outside_the_tree_or_cannot_be_read_waits(command):
    assert not _terminal(command)


def test_high_risk_always_waits():
    assert not _terminal("rm -rf vendor", risk="HIGH")


def test_an_unrated_action_ranks_as_medium_and_still_needs_the_path_rule():
    for risk in ("UNKNOWN", "", None):
        assert _terminal("rm -rf node_modules package-lock.json", risk=risk)
        assert not _terminal("rm -rf node_modules package-lock.json", risk=risk, level="low")
        assert not _terminal("rm -rf ../../other-room", risk=risk)


def test_a_package_manager_after_a_confined_path_command_does_not_ask_the_owner():
    # room f255c7df, 2026-10-05: `rm -rf node_modules && npm install` waited for the owner
    assert _terminal("cd " + CWD + "/app && rm -rf node_modules && npm install", risk="UNKNOWN")
    assert _terminal("rm -rf vendor && composer install --no-interaction")
    assert _terminal("rm -rf node_modules && npm install @scope/name")
    for command in ("rm -rf node_modules && npm install -g x", "rm -rf node_modules && npm install --prefix=/usr x",
                    "rm -rf node_modules && npm install ../../other-room", "rm -rf node_modules && yarn --cwd /tmp add x",
                    "npm install"):                               # no path to judge: the owner's, as before
        assert not _terminal(command), command


def test_a_hand_off_to_a_sub_agent_is_answered_only_in_the_rooms_own_tree():
    # room a3e0ad89, 2026-10-06: a bare `task` call waited for the owner
    assert confine.decide("medium", "UNKNOWN", {"prompt": "x"}, "task", CWD)[0]
    assert confine.decide("medium", "LOW", {}, "task_tracker", CWD)[0]
    assert not confine.decide("medium", "UNKNOWN", {"prompt": "x"}, "task", "/workspace/vicus")[0]
    assert not confine.decide("medium", "HIGH", {"prompt": "x"}, "task", CWD)[0]
    assert not confine.decide("none", "LOW", {"prompt": "x"}, "task", CWD)[0]


def test_the_setting_none_disables_the_rule():
    assert not _terminal("rm -rf vendor", level="none")


def test_a_room_without_a_worktree_of_its_own_waits():
    assert not confine.decide("medium", "LOW", {"command": "rm -rf vendor"}, "terminal", "/workspace/vicus")[0]


def test_the_file_editor_is_judged_by_its_path_and_other_tools_wait():
    assert confine.decide("medium", "LOW", {"command": "create", "path": CWD + "/a.php"}, "file_editor", CWD)[0]
    assert not confine.decide("medium", "LOW", {"command": "create", "path": "/workspace/vicus/a.php"}, "file_editor", CWD)[0]
    assert not confine.decide("medium", "LOW", {"url": "http://x"}, "browser", CWD)[0]


def test_a_command_with_no_path_in_it_waits():
    assert not _terminal("ls")


# ------------------------------------------------------------------------------- the setting in the registry

def test_the_setting_is_in_the_registry_with_a_ukrainian_label_in_the_work_group():
    item = settings.BY_KEY["rooms.auto_confirm_up_to"]
    assert (item.kind, item.default, item.group, item.page["section"]) == ("choice", "medium", "work", "work")
    assert item.allowed() == ("none", "low", "medium") and item.uk and item.hint_uk


# ----------------------------------------------------------------------------------------- applying the rule

def _wire(monkeypatch, level, risk, command, answers):
    event = {"id": "ev-1", "kind": "ActionEvent", "tool_name": "terminal", "security_risk": risk,
             "action": {"command": command, "kind": "TerminalAction"}}
    monkeypatch.setattr(canvas._settings, "get", lambda key, project=None: level)
    monkeypatch.setattr(canvas, "fetch_events", lambda cid, **kw: [event])
    monkeypatch.setattr(canvas, "sandbox_for", lambda cid: {"raw_id": "raw"})
    monkeypatch.setattr(canvas, "sb_get", lambda sb, path: {"workspace": {"working_dir": CWD}})
    monkeypatch.setattr(canvas, "respond_confirmation", lambda cid, accept, reason="": answers.append((cid, accept)))
    canvas._AUTO.clear()


def test_a_waiting_low_risk_action_inside_the_tree_is_confirmed_once_and_the_card_gets_a_note(monkeypatch):
    answers = []
    _wire(monkeypatch, "medium", "LOW", "rm -rf vendor", answers)
    note = canvas.auto_confirm("cid-1")
    assert answers == [("cid-1", True)] and "автоматично" in note and "rm -rf vendor" in note
    assert canvas.auto_confirm("cid-1") == "" and answers == [("cid-1", True)]       # the same event is not answered twice


def test_outside_high_and_none_are_left_to_the_owner(monkeypatch):
    for level, risk, command in (("medium", "LOW", "rm -rf /workspace/libs/x/vendor"),
                                 ("medium", "HIGH", "rm -rf vendor"),
                                 ("none", "LOW", "rm -rf vendor")):
        answers = []
        _wire(monkeypatch, level, risk, command, answers)
        assert canvas.auto_confirm("cid-1") == "" and answers == []


# ------------------------------------------------------------------- the hook still denies what the rule never sees

def _hook_run(event):
    loader = importlib.machinery.SourceFileLoader("deny_shared_for_confirm_test", HOOK)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    spec.loader.exec_module(module)
    module.ROOTS = ("/workspace",)
    saved = sys.stdin, sys.stdout
    sys.stdin, sys.stdout = io.StringIO(json.dumps(event)), io.StringIO()
    try:
        return module.main(), sys.stdout.getvalue()
    finally:
        sys.stdin, sys.stdout = saved


def test_a_low_risk_rm_rf_into_another_rooms_tree_is_still_denied_by_the_hook():
    other = "/workspace/.worktrees/11111111-other/php-foundation/vendor"
    code, out = _hook_run({"tool_name": "terminal", "working_dir": CWD, "tool_input": {"command": "rm -rf " + other,
                                                                                   "security_risk": "LOW"}})
    assert code == 2 and "another room's worktree" in out
    assert not confine.decide("medium", "LOW", {"command": "rm -rf " + other}, "terminal", CWD)[0]
