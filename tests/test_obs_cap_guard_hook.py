"""rig-canvas-2026-09-29-a-room-resends-sixteen-million-tokens-per-fix-round asked why `obs-cap-guard.py`
fired for 0% of rooms - registration in `hooks-dispatch.py`'s `ORDER`, a matching condition, or the
pilot flag. Checked all three, live: registration was already correct (present in `ORDER`, provisioned,
per the same-day `tests/test_hooks_dispatch_order_is_provisioned.py`). The matching condition
(`tool_name != "terminal"`) was *not* broken either - measured across four real rooms' own
`HookExecutionEvent` records (`aa43442d`, `5ea30d19`, `479478ed`'s historical events, plus `5ef39913`,
the live room this task's own canary flagged), `tool_name` is the literal string `"terminal"` on 100%
of verbose-command hook calls, 0 of any other value. **The entire cause was the third one**: `pilot_
enabled()` returning False for every room, because no room had ever been opted in - Phase 4's own
"built, never turned on" finding, not a hook bug.

The exact-match was still widened to a word-list (`"terminal", "bash", "shell", "exec", "cmd", "run"`),
matching every sibling guard here (`deny-npm-install.py`, `deny-canonical-tree-writes.py`,
`deny-shared-checkout-writes.py`, `deny-git-writes.py` all already do this) - a harmless superset of
the exact match, kept for consistency with the rest of this directory, not because this pass could show
it fixed anything real. `test_a_hypothetical_execute_bash_tool_name_would_also_match` below pins that
widened behaviour without claiming it reproduces an observed bug - `tests/test_deny_npm_install_hook.py`
own `"execute_bash"` fixture default is a chosen test value, not evidence of what this rig's real
payload carries.
"""
import importlib.machinery
import importlib.util
import io
import itertools
import json
import os
import sys

import conftest

HOOK_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "devtools-stacks", "canvas-workspace", "obs-cap-guard.py")

_counter = itertools.count()


def _load_from_path(path):
    name = "obs_cap_guard_test_%d" % next(_counter)
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _load_from_source(source_text, tag, tmp_path):
    path = tmp_path / ("obs_cap_guard_%s.py" % tag)
    path.write_text(source_text, encoding="utf-8")
    return _load_from_path(str(path))


def _run(mod, event):
    saved_in, saved_out = sys.stdin, sys.stdout
    sys.stdin = io.StringIO(json.dumps(event))
    captured = io.StringIO()
    sys.stdout = captured
    try:
        code = mod.main()
    finally:
        sys.stdin, sys.stdout = saved_in, saved_out
    out = captured.getvalue().strip()
    return code, (json.loads(out) if out else None)


def _rig(mod, tmp_path, trim=None):
    """A rig with NO pilot flag anywhere. `trim=None` leaves the setting unset (the fresh-install case);
    False writes the owner's switch-off into the settings store."""
    mod.STATE_DIR = str(tmp_path / "hooks-state")
    os.makedirs(mod.STATE_DIR, exist_ok=True)
    mod.SETTINGS_FILE = str(tmp_path / "settings.json")
    if trim is not None:
        with open(mod.SETTINGS_FILE, "w", encoding="utf-8") as fh:
            json.dump({mod.SETTING_KEY: trim}, fh)


def _event(tool_name, command, session_id="room0001"):
    return {"tool_name": tool_name, "session_id": session_id,
            "tool_input": {"command": command}}


def test_the_real_tool_name_terminal_is_denied_with_no_pilot_flag_at_all(tmp_path):
    """`"terminal"` is what this rig's own hook payload actually carries for a bash/terminal call -
    measured on four real rooms' own event files, not assumed. This is the ordinary case."""
    mod = _load_from_path(HOOK_PATH)
    _rig(mod, tmp_path)
    code, body = _run(mod, _event("terminal", "vitest run"))
    assert code == 2
    assert body["decision"] == "deny"
    assert "obs-cap.py" in body["reason"]


def test_the_command_and_its_quoted_form_are_both_in_the_deny_message(tmp_path):
    mod = _load_from_path(HOOK_PATH)
    _rig(mod, tmp_path)
    code, body = _run(mod, _event("terminal", "npm run test"))
    assert code == 2
    assert "npm run test" in body["reason"]
    assert "'npm run test'" in body["reason"] or '"npm run test"' in body["reason"]


def test_a_hypothetical_execute_bash_tool_name_would_also_match(tmp_path):
    """Not a reproduction of anything measured - `tests/test_deny_npm_install_hook.py`'s own
    `"execute_bash"` fixture default is a chosen test value, never seen on a real event here (see this
    file's own module docstring). This just pins that the word-list widening (done for consistency
    with every sibling guard in this directory) covers it too, in case a future SDK build ever does
    call it that."""
    mod = _load_from_path(HOOK_PATH)
    _rig(mod, tmp_path)
    code, body = _run(mod, _event("execute_bash", "phpunit"))
    assert code == 2
    assert body["decision"] == "deny"


def test_file_editor_tool_is_never_touched(tmp_path):
    mod = _load_from_path(HOOK_PATH)
    _rig(mod, tmp_path)
    code, body = _run(mod, _event("file_editor", "vitest run"))
    assert code == 0
    assert body is None


def test_the_setting_switched_off_allows_the_same_bare_command(tmp_path):
    mod = _load_from_path(HOOK_PATH)
    _rig(mod, tmp_path, trim=False)
    code, body = _run(mod, _event("terminal", "vitest run"))
    assert code == 0
    assert body is None


def test_a_stale_pilot_marker_set_to_off_does_not_gate_anything(tmp_path):
    mod = _load_from_path(HOOK_PATH)
    _rig(mod, tmp_path)
    with open(os.path.join(mod.STATE_DIR, "pilot-room0001.json"), "w", encoding="utf-8") as fh:
        json.dump({"trim": False}, fh)
    code, body = _run(mod, _event("terminal", "vitest run"))
    assert code == 2 and body["decision"] == "deny"


def test_the_deny_message_asks_for_the_exit_code_to_be_kept(tmp_path):
    mod = _load_from_path(HOOK_PATH)
    _rig(mod, tmp_path)
    _code, body = _run(mod, _event("terminal", "npm run test"))
    assert "PIPESTATUS[0]" in body["reason"] and "exit code" in body["reason"]


def test_a_command_already_piped_through_a_bound_is_allowed(tmp_path):
    mod = _load_from_path(HOOK_PATH)
    _rig(mod, tmp_path)
    code, body = _run(mod, _event("terminal", "vitest run 2>&1 | tail -40"))
    assert code == 0
    assert body is None


def test_pre_fix_and_post_fix_agree_on_the_real_tool_name(tmp_path):
    """The exact-match this task widened (`!= "terminal"`) already matched the real value correctly -
    replaying the file exactly as committed before this task's fix (`conftest.git_show("HEAD:...")`)
    against the real event shape (`tool_name: "terminal"`) denies it identically to the post-fix file.
    Proof, not assertion, that this specific change was a consistency hardening, not a bug fix: the
    actual, sole, measured cause of "fires for 0% of rooms" was the pilot flag never being set for any
    room (see this file's own module docstring and docs/research/2026-09-29-room-context-budget.md)."""
    pre_fix_source = conftest.git_show("HEAD:devtools-stacks/canvas-workspace/obs-cap-guard.py")
    assert '!= "terminal"' in pre_fix_source, (
        "this test only proves something if HEAD still carries the exact-match version - if this "
        "fails, the widening has already been committed and this whole test should be deleted")
    mod = _load_from_source(pre_fix_source, "prefix", tmp_path)
    _rig(mod, tmp_path)
    code, body = _run(mod, _event("terminal", "vitest run"))
    assert code == 2, "pre-fix source did not deny a real 'terminal' event - contradicts live measurement"
    assert body["decision"] == "deny"
