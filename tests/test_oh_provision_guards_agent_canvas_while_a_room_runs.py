"""rig-canvas-2026-09-29-a-canvas-restart-leaves-every-running-room-paused-for-hours.

`oh-provision` step 6 ran `docker compose up -d --build` for every stack whose directory existed,
agent-canvas included, on every run - whether or not `--force` was given and whether or not a room was
running under it. Measured 2026-09-29: agent-canvas was recreated at 04:26:39 UTC mid-provision and left
four running rooms `paused` for up to 6 hours. `--force` only ever gated step 1's file-overwrite
decision; nothing ever asked whether a room was running before recreating the one container every open
room depends on.

This exercises the real script (`bash oh-provision`, no `--apply` - the default dry run, so nothing on
the real host is ever touched) against a scratch mirror, with `docker` and `curl` stubbed on `PATH` so
the test controls whether agent-canvas is "up" and which rooms it reports as `running`. Whether the
`[would do] agent-canvas up -d --build` line itself is suppressed additionally depends on
`/opt/stacks/agent-canvas` existing on the host running the test - true on the live rig (109), false on
a Windows/WSL dev box, per this repo's own rule that only a Linux run counts as evidence
(`rig-change` skill, "Where tests count"). The refusal/force messages themselves do not depend on that
and are asserted unconditionally.
"""
import os
import stat
import subprocess

import conftest

PRE_FIX_SHA = "640a4d26d471bbc7e665628a863d65be9b6d183a"
# A path relative to REPO_ROOT, passed to `bash` with `cwd=REPO_ROOT` below rather than joined into an
# absolute path: MSYS bash (the `bash` this repo's Windows dev boxes actually have) re-parses its own
# argv and drops single backslashes as escapes, which corrupts an absolute Windows/UNC path built with
# `os.path.join` beyond recognition - a relative, forward-slash path sidesteps the whole translation.
OH_PROVISION_REL = os.path.join("devtools-stacks", "host-scripts", "oh-provision").replace(os.sep, "/")

ONE_RUNNING_ROOM = (
    '{"items": [{"id": "aa43442d-full-id", "execution_status": "running", '
    '"tags": {"task": "kontrl-tariff-34"}}]}')
NO_ROOMS = '{"items": []}'


def _executable(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)


def _stub_bin(tmp_path, canvas_up, rooms_json):
    """A `PATH` directory carrying a fake `docker` (`inspect agent-canvas` answers `canvas_up`) and a
    fake `curl` (answers `rooms_json` to anything - the only thing this script asks it for)."""
    stub = tmp_path / "stubbin"
    stub.mkdir()
    _executable(str(stub / "docker"),
                "#!/bin/sh\n" + ("exit 0\n" if canvas_up else "exit 1\n"))
    _executable(str(stub / "curl"), "#!/bin/sh\ncat <<'JSON'\n%s\nJSON\n" % rooms_json)
    return str(stub)


def _run(tmp_path, canvas_up, rooms_json, extra_args=()):
    root = tmp_path / "root"
    (root / "free-llm-studio" / "devtools-stacks").mkdir(parents=True)
    stub = _stub_bin(tmp_path, canvas_up, rooms_json)
    env = dict(os.environ)
    env["PATH"] = stub + os.pathsep + env.get("PATH", "")
    env["PROJECTS_ROOT"] = str(root)
    env.pop("KIT_DIR", None)
    # `cwd=conftest.REPO_ROOT`, not `tmp_path`: the script is found relative to the repo, its own
    # reads/writes are redirected to the scratch mirror through `PROJECTS_ROOT` alone.
    return subprocess.run(["bash", OH_PROVISION_REL, *extra_args], capture_output=True, text=True,
                          timeout=90, env=env, cwd=conftest.REPO_ROOT)


def test_refuses_to_recreate_agent_canvas_with_a_room_running(tmp_path):
    proc = _run(tmp_path, canvas_up=True, rooms_json=ONE_RUNNING_ROOM)
    out = proc.stdout
    assert "agent-canvas has rooms running - refusing to recreate it" in out, out
    assert "aa43442d" in out and "kontrl-tariff-34" in out, out
    assert "would do] agent-canvas up -d --build" not in out, out


def test_force_recreates_it_anyway_and_says_so(tmp_path):
    proc = _run(tmp_path, canvas_up=True, rooms_json=ONE_RUNNING_ROOM, extra_args=["--force"])
    out = proc.stdout
    assert "--force given: recreating agent-canvas with rooms running" in out, out
    assert "aa43442d" in out and "kontrl-tariff-34" in out, out


def test_proceeds_quietly_when_nothing_is_running(tmp_path):
    proc = _run(tmp_path, canvas_up=True, rooms_json=NO_ROOMS)
    out = proc.stdout
    assert "refusing to recreate it" not in out, out
    assert "recreating agent-canvas with rooms running" not in out, out


def test_proceeds_quietly_when_agent_canvas_was_never_up(tmp_path):
    """A fresh host: `docker inspect agent-canvas` fails, so there is nothing to ask curl about at all -
    and the resume-pass step must say it was skipped, not attempt one."""
    proc = _run(tmp_path, canvas_up=False, rooms_json=NO_ROOMS)
    out = proc.stdout
    assert "refusing to recreate it" not in out, out
    assert "agent-canvas was not (re)started this run" in out, out


def test_triggers_the_resume_pass_after_a_forced_recreate(tmp_path):
    proc = _run(tmp_path, canvas_up=True, rooms_json=ONE_RUNNING_ROOM, extra_args=["--force"])
    out = proc.stdout
    assert "canvas-lane-follow (resumes a room this restart left paused)" in out, out


def test_pre_fix_oh_provision_has_no_running_room_guard(tmp_path):
    """Proof (fail-before): the pre-fix file recreates every existing stack unconditionally in step 6 -
    no read of running rooms, no refusal message, no `--force` meaning beyond step 1's overwrite."""
    old_src = conftest.git_show("%s:devtools-stacks/host-scripts/oh-provision" % PRE_FIX_SHA)
    assert "canvas_running_rooms" not in old_src
    assert "refusing to recreate it" not in old_src
    assert "resumes a room this restart left paused" not in old_src, (
        "the pre-fix file never triggered a resume pass after bringing the canvas up - if this fails, "
        "the SHA no longer names the pre-fix commit")
