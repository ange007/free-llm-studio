"""rig-host-2026-09-29-a-crashing-usage-generator-stops-every-room-without-a-word.

Measured on serv1, 2026-09-29 13:33-15:54: model-usage-json crashed on every run (a TypeError in
allowances()), and litellm-usage-push carried the stale usage.json forward as if nothing had happened
(`>/dev/null 2>&1` on the generator call) - rig-autodispatch then refused every tick for 2h20m on a
139-minute-old snapshot, with no notice anywhere but its own journal.

This drives the REAL script (devtools-stacks/host-scripts/litellm-usage-push) through a fake `pct`
stub on PATH - one process standing in for both the gateway CT (104) and the devtools CT (109), keyed
by vmid so the same script logic that shells out to each is exercised unmodified. Two independent
triggers, per the task's acceptance: the generator exiting non-zero, and usage.json's own `written`
field being 30+ minutes old even when the generator "succeeded" - each must produce exactly one
`rig-notify --severity warning --kind usage-generator-problem` call carrying the generator's last
stderr line, and the script itself must exit non-zero (so its `OnFailure=` unit alarm fires too).
"""
import json
import os
import shlex
import stat
import subprocess
import sys
import time

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts", "litellm-usage-push")

PCT_STUB = r'''#!/bin/bash
set -u
ROOT="$FAKE_PCT_ROOT"
case "$1" in
  pull)
    ct="$2"; remote="$3"; local="$4"
    src="$ROOT/$ct$remote"
    [ -f "$src" ] || exit 1
    cp "$src" "$local"
    exit 0
    ;;
  push)
    ct="$2"; local="$3"; remote="$4"
    dst="$ROOT/$ct$remote"
    mkdir -p "$(dirname "$dst")"
    cp "$local" "$dst"
    exit 0
    ;;
  exec)
    ct="$2"; shift 2
    [ "${1:-}" = "--" ] && shift
    cmd="$*"
    case "$cmd" in
      *model-usage-json*)
        case "$GEN_MODE" in
          fail)
            echo "$GEN_STDERR_LINE" >&2
            exit 1
            ;;
          stale)
            exit 0
            ;;
          *)
            mkdir -p "$ROOT/$ct/etc/litellm"
            # The path travels as its own argv element (sys.argv[1]), never embedded inside the -c
            # code text - that is what lets MSYS's argv path translation reach it on a Windows box
            # whose real python.exe otherwise never sees a `/c/...`-style path correctly.
            python3 -c "import json,sys,time; json.dump({'version':2,'written':int(time.time())}, open(sys.argv[1],'w'))" \
              "$ROOT/$ct/etc/litellm/usage.json"
            exit 0
            ;;
        esac
        ;;
      *rig-notify*)
        echo "$cmd" >> "$RIG_NOTIFY_LOG"
        exit 0
        ;;
      *)
        exit 1
        ;;
    esac
    ;;
  *)
    exit 1
    ;;
esac
'''


def _write_stub(bin_dir):
    path = os.path.join(bin_dir, "pct")
    with open(path, "w", newline="\n") as handle:
        handle.write(PCT_STUB)
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    # On this Windows dev machine, `python3` on PATH resolves to a Microsoft Store app-execution-alias
    # stub that prints an install nag and does nothing - real Linux hosts (104, 109, serv1) have a real
    # python3. A same-named shim ahead of it on PATH, forwarding to this process's own interpreter, is
    # what the real host has and the alias is not; this is test-only scaffolding.
    py_shim = os.path.join(bin_dir, "python3")
    with open(py_shim, "w", newline="\n") as handle:
        handle.write("#!/bin/bash\nexec \"%s\" \"$@\"\n" % sys.executable.replace("\\", "/"))
    os.chmod(py_shim, os.stat(py_shim).st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _run(tmp_path, script_text, gen_mode, seed_written_minutes_ago=None,
          gen_stderr_line="TypeError: unsupported operand type(s) for /: 'float' and 'dict'"):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_stub(str(bin_dir))
    fake_root = tmp_path / "fake_root"
    fake_root.mkdir()
    if seed_written_minutes_ago is not None:
        gw_dir = fake_root / "104" / "etc" / "litellm"
        gw_dir.mkdir(parents=True)
        written = int(time.time() - seed_written_minutes_ago * 60)
        (gw_dir / "usage.json").write_text(json.dumps({"version": 2, "written": written}))
    notify_log = tmp_path / "notify.log"
    notify_log.write_text("")
    script_path = tmp_path / "litellm-usage-push"
    script_path.write_text(script_text)

    env = dict(os.environ)
    env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")
    env["FAKE_PCT_ROOT"] = str(fake_root)
    env["RIG_NOTIFY_LOG"] = str(notify_log)
    env["GEN_MODE"] = gen_mode
    env["GEN_STDERR_LINE"] = gen_stderr_line
    # Both hosts this script carries files to/from are the same fake `pct` stub keyed by vmid, so the
    # script's own DST_CT (109) mkdir/pull/push calls all resolve under fake_root/109/... too.
    argv = conftest.bash_argv("bash %s" % shlex.quote(str(script_path)))
    result = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=60)
    notified = notify_log.read_text().splitlines() if notify_log.exists() else []
    problem_lines = [line for line in notified if "usage-generator-problem" in line]
    return result, problem_lines


def _new_source():
    return open(SCRIPT, encoding="utf-8").read()


def _old_source():
    return conftest.git_show("b7c08cb:devtools-stacks/host-scripts/litellm-usage-push")


def test_healthy_run_exits_zero_and_sends_no_notice(tmp_path):
    result, problem_lines = _run(tmp_path, _new_source(), gen_mode="ok")
    assert result.returncode == 0, result.stdout + result.stderr
    assert problem_lines == []


def test_generator_crash_sends_one_warn_notice_and_fails_the_unit(tmp_path):
    # A crash on 104 with no pre-existing snapshot at all still has to be carried (the earlier, still
    # older, file) - seed a FRESH one so this test isolates the crash trigger from the staleness one.
    result, problem_lines = _run(tmp_path, _new_source(), gen_mode="fail",
                                  seed_written_minutes_ago=1,
                                  gen_stderr_line="TypeError: unsupported operand type(s) for /: "
                                                  "'float' and 'dict'")
    assert result.returncode != 0, "the unit must end non-zero so OnFailure= fires: " + result.stdout
    assert len(problem_lines) == 1, problem_lines
    assert "--severity warning" in problem_lines[0]
    assert "TypeError" in problem_lines[0]


def test_stale_snapshot_sends_one_warn_notice_even_without_a_crash(tmp_path):
    # The generator "succeeds" (rc 0) but usage.json was not actually refreshed - the second,
    # independent trigger the task's acceptance names ("... or leaves usage.json older than 30 min").
    result, problem_lines = _run(tmp_path, _new_source(), gen_mode="stale",
                                  seed_written_minutes_ago=45)
    assert result.returncode != 0, result.stdout
    assert len(problem_lines) == 1, problem_lines
    assert "--severity warning" in problem_lines[0]
    assert "min old" in problem_lines[0]


def test_fresh_snapshot_and_no_crash_never_notifies(tmp_path):
    result, problem_lines = _run(tmp_path, _new_source(), gen_mode="stale",
                                  seed_written_minutes_ago=5)
    assert result.returncode == 0, result.stdout + result.stderr
    assert problem_lines == []


def test_pre_fix_script_hides_the_crash_and_exits_zero(tmp_path):
    """Proves the regression: run the SAME scenario against the pre-fix (HEAD) script text - it must
    swallow the crash and exit 0, which is exactly the silent failure this task fixes."""
    result, problem_lines = _run(tmp_path, _old_source(), gen_mode="fail",
                                  seed_written_minutes_ago=1)
    assert result.returncode == 0, "pre-fix script was expected to hide the failure: " + result.stdout
    assert problem_lines == []
