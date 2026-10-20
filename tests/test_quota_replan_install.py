"""The install script of rig-model-2026-09-30-a-spent-allowance-is-planned-as-a-dead-provider turns the live files (as
they were on origin/main, a606f92) into the repo files of the change, creates the timer's script and units, refuses
to overwrite a different file where a new one goes, stops on a drifted live file before writing anything, and says
"already installed" the second time. Run against real copies of the pre-change files from git under a temporary
`--root`; nothing here touches a host."""
import os
import subprocess
import sys

import pytest

import conftest

BASE = "a606f92"          # origin/main right before the change: what the gateway runs until the script is applied
PRODUCT = "a616936"       # the commit that carries the change
SCRIPT = ".a-spent-allowance-is-planned-as-a-dead-provider.py"
L = "devtools-stacks/litellm/"
EXISTING = {"/usr/local/bin/model-plan": L + "model-plan",
            "/etc/litellm/quota_gate.py": L + "quota_gate.py",
            "/usr/local/lib/free-llm/tool_probe.py": L + "tool_probe.py",
            "/usr/local/bin/model-probe": L + "model-probe",
            "/usr/local/bin/model-score": L + "model-score",
            "/usr/local/bin/model-context-bench": L + "model-context-bench"}
NEW = {"/usr/local/bin/quota-replan": L + "quota-replan",
       "/etc/systemd/system/quota-replan.service": L + "quota-replan.service",
       "/etc/systemd/system/quota-replan.timer": L + "quota-replan.timer"}
FILES = dict(EXISTING, **NEW)


def _show(ref, repo):
    shown = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    return shown if shown.returncode == 0 else None


def _tree(tmp_path):
    for live, repo in FILES.items():
        if _show(PRODUCT, repo) is None:
            pytest.skip("commit %s is not in this checkout" % PRODUCT)
    for live, repo in EXISTING.items():
        before = _show(BASE, repo)
        assert before is not None, repo
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(before.stdout)
        os.chmod(str(target), 0o755)


def _run(tmp_path, *extra):
    return subprocess.run([sys.executable, os.path.join(conftest.REPO_ROOT, "rig", SCRIPT), "--root", str(tmp_path)]
                          + list(extra), capture_output=True, text=True)


def test_the_script_produces_the_files_of_the_change_and_is_idempotent(tmp_path):
    _tree(tmp_path)
    checked = _run(tmp_path, "--check")
    assert checked.returncode == 0, checked.stderr + checked.stdout
    assert checked.stdout.count("would be") == len(FILES)
    first = _run(tmp_path)
    assert first.returncode == 0, first.stderr + first.stdout
    for live, repo in FILES.items():
        want = _show(PRODUCT, repo).stdout
        got = (tmp_path / live.lstrip("/")).read_bytes()
        assert got.replace(b"\r\n", b"\n") == want.replace(b"\r\n", b"\n"), live
    second = _run(tmp_path)
    assert second.returncode == 0, second.stderr
    assert second.stdout.count("already installed") == len(FILES)


def test_a_clean_host_matches_origin_main_and_the_modes_and_backups_are_right(tmp_path):
    _tree(tmp_path)
    out = _run(tmp_path, "--check").stdout
    for live in EXISTING:
        line = next(row for row in out.splitlines() if row.startswith("%s: md5" % (tmp_path / live.lstrip("/"))))
        assert "= origin/main at %s" % BASE in line, line
    assert _run(tmp_path).returncode == 0
    plan = tmp_path / "usr/local/bin/model-plan"
    assert os.path.exists("%s.bak-a-spent-allowance-is-planned-as-a-dead-provider" % plan)
    assert os.stat(str(plan)).st_mode & 0o777 == 0o755
    assert os.stat(str(tmp_path / "usr/local/bin/quota-replan")).st_mode & 0o777 == 0o755
    assert os.stat(str(tmp_path / "etc/systemd/system/quota-replan.timer")).st_mode & 0o777 == 0o644


def test_a_live_file_that_has_drifted_stops_the_install_before_anything_is_written(tmp_path):
    _tree(tmp_path)
    plan = tmp_path / "usr/local/bin/model-plan"
    old = "    data = load_json_cached(PROVIDER_STATE_FILE) or {}\n    for name, row in"
    assert plan.read_text().count(old) == 1, "the lines the change anchors on moved - update this test's anchor"
    plan.write_text(plan.read_text().replace(old, old.replace("{}\n", "{}  # drifted\n")))
    ran = _run(tmp_path)
    assert ran.returncode != 0 and "drifted" in (ran.stderr + ran.stdout)
    assert not (tmp_path / "usr/local/bin/quota-replan").exists(), "nothing may be written when any hunk misses"
    assert not os.path.exists(str(plan) + ".bak-a-spent-allowance-is-planned-as-a-dead-provider")


def test_a_different_file_where_the_timer_script_goes_is_never_overwritten(tmp_path):
    _tree(tmp_path)
    other = tmp_path / "usr/local/bin/quota-replan"
    other.write_text("#!/bin/sh\n# somebody else's\n")
    ran = _run(tmp_path)
    assert ran.returncode != 0 and "refusing to overwrite" in ran.stderr + ran.stdout
    assert other.read_text() == "#!/bin/sh\n# somebody else's\n"
