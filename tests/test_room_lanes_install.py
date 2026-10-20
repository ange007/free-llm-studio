"""The install script of rig-model-2026-10-04-room-lanes-collapsed-to-one-deployment turns the live model-plan (as
it was on origin/main, 3da4c7b) into the repo file of the change, creates quota_gate.py, refuses to overwrite a
different file where the new one goes, stops on a drifted live file before writing anything, and says "already
installed" the second time. Run against real copies of the pre-change file from git under a temporary `--root`;
nothing here touches a host."""
import os
import subprocess
import sys

import pytest

import conftest

BASE = "3da4c7b"          # origin/main right before the change: what the gateway runs until the script is applied
PRODUCT = "2d293e0"       # the commit that carries the change
SCRIPT = ".room-lanes-collapsed-to-one-deployment.py"
FILES = {"/usr/local/bin/model-plan": "devtools-stacks/litellm/model-plan",
         "/etc/litellm/quota_gate.py": "devtools-stacks/litellm/quota_gate.py"}


def _show(ref, repo):
    shown = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    return shown if shown.returncode == 0 else None


def _tree(tmp_path):
    for live, repo in FILES.items():
        if _show(PRODUCT, repo) is None:
            pytest.skip("commit %s is not in this checkout" % PRODUCT)
        before = _show(BASE, repo)
        if before is not None:
            target = tmp_path / live.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(before.stdout)


def _run(tmp_path, *extra):
    return subprocess.run([sys.executable, os.path.join(conftest.REPO_ROOT, "rig", SCRIPT), "--root", str(tmp_path)]
                          + list(extra), capture_output=True, text=True)


def test_the_script_produces_the_files_of_the_change_and_is_idempotent(tmp_path):
    _tree(tmp_path)
    checked = _run(tmp_path, "--check")
    assert checked.returncode == 0, checked.stderr
    assert checked.stdout.count("would be") == len(FILES)
    first = _run(tmp_path)
    assert first.returncode == 0, first.stderr
    for live, repo in FILES.items():
        want = _show(PRODUCT, repo).stdout
        got = (tmp_path / live.lstrip("/")).read_bytes()
        assert got.replace(b"\r\n", b"\n") == want.replace(b"\r\n", b"\n"), live
    second = _run(tmp_path)
    assert second.returncode == 0, second.stderr
    assert second.stdout.count("already installed") == len(FILES)


def test_a_clean_host_matches_origin_main_and_the_patched_file_keeps_a_backup_and_its_mode(tmp_path):
    _tree(tmp_path)
    plan = tmp_path / "usr/local/bin/model-plan"
    os.chmod(str(plan), 0o755)
    out = _run(tmp_path, "--check").stdout
    line = next(row for row in out.splitlines() if row.startswith("%s: md5" % plan))
    assert "= origin/main at %s" % BASE in line, line
    assert _run(tmp_path).returncode == 0
    assert os.path.exists("%s.bak-room-lanes-collapsed-to-one-deployment" % plan)
    assert os.stat(str(plan)).st_mode & 0o777 == 0o755
    assert os.stat(str(tmp_path / "etc/litellm/quota_gate.py")).st_mode & 0o777 == 0o644


def test_a_live_file_that_has_drifted_stops_the_install_before_anything_is_written(tmp_path):
    _tree(tmp_path)
    plan = tmp_path / "usr/local/bin/model-plan"
    old = "    mirrored = local_context_fallbacks(cfg)\n"
    assert old in plan.read_text(), "the line the change anchors on moved - update this test's anchor"
    plan.write_text(plan.read_text().replace(old, "    mirrored = local_context_fallbacks(cfg)  # drifted\n"))
    ran = _run(tmp_path)
    assert ran.returncode != 0 and "drifted" in (ran.stderr + ran.stdout)
    assert not (tmp_path / "etc/litellm/quota_gate.py").exists(), "nothing may be written when any hunk misses"


def test_a_different_file_where_the_gate_goes_is_never_overwritten(tmp_path):
    _tree(tmp_path)
    other = tmp_path / "etc/litellm/quota_gate.py"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text("# somebody else's\n")
    ran = _run(tmp_path)
    assert ran.returncode != 0 and "refusing to overwrite" in ran.stderr + ran.stdout
    assert other.read_text() == "# somebody else's\n"
