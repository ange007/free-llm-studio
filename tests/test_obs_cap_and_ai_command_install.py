"""The install script for the 2026-10-06 wave copies the repo's files byte for byte, dry by default, and rolls back. Run against a
scratch root (INSTALL_ROOT), never the host.
"""
import hashlib
import os
import subprocess
import sys

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "obs-cap-for-every-room-and-ai-command-devtools.py")


def _md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def _run(root, *args):
    env = dict(os.environ, INSTALL_ROOT=str(root), REPO_ROOT=conftest.REPO_ROOT)
    return subprocess.run([sys.executable, SCRIPT, *args], env=env, capture_output=True, text=True, timeout=120)


def _host(tmp_path):
    for directory in ("/root/.openhands-canvas/hooks", "/root/canvas-workspace/rig-tools", "/usr/local/bin", "/opt/stacks/serverkit-mcp",
                      "/opt/stacks/conversation-mcp", "/opt/stacks/agent-canvas", "/root/oh-subagents",
                      "/root/.openhands-canvas/agents", "/root/.openhands-canvas/skills/side-calls", "/var/lib/rig"):
        os.makedirs(str(tmp_path) + directory)
    old = tmp_path / "root" / ".openhands-canvas" / "hooks" / "obs-cap-guard.py"
    old.write_text("the old guard\n")
    return old


def test_dry_run_writes_nothing_and_apply_installs_byte_for_byte(tmp_path):
    old = _host(tmp_path)
    dry = _run(tmp_path)
    assert dry.returncode == 0 and "dry run" in dry.stdout and old.read_text() == "the old guard\n"
    assert not (tmp_path / "usr" / "local" / "bin" / "ai").exists()

    done = _run(tmp_path, "--apply")
    assert done.returncode == 0, done.stderr
    hooks = tmp_path / "root" / ".openhands-canvas" / "hooks"
    cw = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace")
    for name in ("obs_trim.py", "obs-cap.py", "obs-cap-guard.py", "deny-npm-install.py"):
        assert _md5(str(hooks / name)) == _md5(os.path.join(cw, name)), name
    assert (hooks / "obs-cap-guard.py.bak-aic2").read_text() == "the old guard\n"
    assert os.access(str(tmp_path / "usr/local/bin/ai"), os.X_OK) and os.access(str(hooks / "obs_trim.py"), os.X_OK)
    assert _md5(str(tmp_path / "root/canvas-workspace/ai_command.py")) == _md5(os.path.join(cw, "ai_command.py"))
    assert _md5(str(tmp_path / "root/oh-subagents/bash_runner.md")) == _md5(str(tmp_path / "root/.openhands-canvas/agents/bash_runner.md"))
    assert (tmp_path / "var/lib/rig/sk-raw").is_dir() and (tmp_path / "var/lib/rig/ai-usage").is_dir()
    assert "oh-hooks-apply" in done.stdout and "agent-canvas" in done.stdout


def test_a_second_apply_changes_nothing_and_rollback_puts_back_what_was_there(tmp_path):
    old = _host(tmp_path)
    _run(tmp_path, "--apply")
    again = _run(tmp_path, "--apply")
    assert "installed 0 file(s)" in again.stdout
    back = _run(tmp_path, "--rollback")
    assert back.returncode == 0 and old.read_text() == "the old guard\n"
    assert not (tmp_path / "usr/local/bin/ai").exists() and not (tmp_path / "root/canvas-workspace/ai_command.py").exists()


def test_the_files_the_script_names_are_all_in_the_repo():
    ns = conftest.load_symbols_from_script(SCRIPT, ["PLAN"], extra_globals={"DS": os.path.join(conftest.REPO_ROOT, "devtools-stacks"),
                                                                           "HOOKS": "/h", "CW": "/c"})
    for source, _target, _mode in ns["PLAN"]:
        assert os.path.isfile(source), source
