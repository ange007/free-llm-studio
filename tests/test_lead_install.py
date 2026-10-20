"""The two install scripts of rig-model-2026-10-04-a-presiding-service-for-planning-and-review turn the live files
(as they were on origin/main before the change) into the repo files of the change, create the new ones, refuse to
overwrite a different file that is already where a new one goes, stop on a drifted live file before writing
anything, and say "already installed" the second time.

Run against real copies of the pre-change files from git, with `--root` pointing at a temporary tree; nothing here
touches a host. The comparison is with the files AS THEY WERE at the commit that shipped the change (`PRODUCT`),
not the working tree, so a later edit of model-plan is not this script's failure."""
import os
import subprocess
import sys

import pytest

import conftest

BASE = "9d4d98d"          # origin/main right before the change: what the hosts run until the scripts are applied
PRODUCT = "909515a"       # the commit that carries the change

GATEWAY = {
    "/usr/local/bin/model-plan": "devtools-stacks/litellm/model-plan",
    "/usr/local/bin/provider-apply": "devtools-stacks/litellm/provider-apply",
    "/usr/local/bin/model-usage-json": "devtools-stacks/litellm/model-usage-json",
    "/etc/litellm/chain_deadline.py": "devtools-stacks/litellm/chain_deadline.py",
    "/etc/litellm/last_chance.py": "devtools-stacks/litellm/last_chance.py",
    "/etc/litellm/lead_lane.py": "devtools-stacks/litellm/lead_lane.py",
    "/etc/litellm/lead_gate.py": "devtools-stacks/litellm/lead_gate.py",
}
DEVTOOLS = {
    "/usr/local/share/review-panel/pages/providers.html": "devtools-stacks/review-panel/pages/providers.html",
}
HOSTS = {"gateway": (GATEWAY, ".presiding-service-for-planning-and-review-gateway.py"),
         "devtools": (DEVTOOLS, ".presiding-service-for-planning-and-review-devtools.py")}


def _show(ref, repo):
    shown = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    return shown if shown.returncode == 0 else None


def _tree(tmp_path, files):
    """The pre-change host: every file the change patches exists as it was at BASE; new ones do not."""
    for live, repo in files.items():
        before = _show(BASE, repo)
        if _show(PRODUCT, repo) is None:
            pytest.skip("commit %s is not in this checkout" % PRODUCT)
        if before is not None:
            target = tmp_path / live.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(before.stdout)


def _run(script, tmp_path, *extra):
    return subprocess.run([sys.executable, os.path.join(conftest.REPO_ROOT, "rig", script), "--root", str(tmp_path)]
                          + list(extra), capture_output=True, text=True)


@pytest.mark.parametrize("host", sorted(HOSTS))
def test_the_script_produces_the_files_of_the_change_and_is_idempotent(host, tmp_path):
    files, script = HOSTS[host]
    _tree(tmp_path, files)
    checked = _run(script, tmp_path, "--check")
    assert checked.returncode == 0, checked.stderr
    assert checked.stdout.count("would be") == len(files)
    first = _run(script, tmp_path)
    assert first.returncode == 0, first.stderr
    for live, repo in files.items():
        want = _show(PRODUCT, repo).stdout
        got = (tmp_path / live.lstrip("/")).read_bytes()
        assert got.replace(b"\r\n", b"\n") == want.replace(b"\r\n", b"\n"), live
    second = _run(script, tmp_path)
    assert second.returncode == 0, second.stderr
    assert second.stdout.count("already installed") == len(files)
    assert "created" not in second.stdout and "patched" not in second.stdout


@pytest.mark.parametrize("host", sorted(HOSTS))
def test_the_live_md5_is_printed_against_origin_main_and_a_clean_host_matches(host, tmp_path):
    files, script = HOSTS[host]
    _tree(tmp_path, files)
    patched = [live for live, repo in files.items() if _show(BASE, repo) is not None]
    out = _run(script, tmp_path, "--check").stdout
    for live in patched:
        line = next(row for row in out.splitlines() if row.startswith("%s: md5" % (str(tmp_path) + live)))
        assert "= origin/main at %s" % BASE in line, line


@pytest.mark.parametrize("host", sorted(HOSTS))
def test_a_patched_file_gets_a_backup_and_keeps_its_mode_and_a_new_file_is_not_executable(host, tmp_path):
    files, script = HOSTS[host]
    _tree(tmp_path, files)
    patched = [live for live, repo in files.items() if _show(BASE, repo) is not None]
    for live in patched:
        os.chmod(str(tmp_path / live.lstrip("/")), 0o750)
    assert _run(script, tmp_path).returncode == 0
    slug = script[1:-3]
    for live in patched:
        real = str(tmp_path / live.lstrip("/"))
        assert os.path.exists("%s.bak-%s" % (real, slug)), live
        assert os.stat(real).st_mode & 0o777 == 0o750, live
    for live in files:
        if live not in patched:
            assert os.stat(str(tmp_path / live.lstrip("/"))).st_mode & 0o777 == 0o644, live


def test_a_live_file_that_has_drifted_stops_the_install_before_anything_is_written(tmp_path):
    files, script = HOSTS["gateway"]
    _tree(tmp_path, files)
    plan = tmp_path / "usr/local/bin/model-plan"
    old = "    NO_FREE_LANES.clear()\n"
    assert old in plan.read_text(), "the line the change anchors on moved - update this test's anchor"
    plan.write_text(plan.read_text().replace(old, "    NO_FREE_LANES.clear()  # drifted\n"))
    provider_apply = tmp_path / "usr/local/bin/provider-apply"
    before = provider_apply.read_bytes()
    ran = _run(script, tmp_path)
    assert ran.returncode != 0 and "drifted" in (ran.stderr + ran.stdout)
    assert provider_apply.read_bytes() == before, "nothing may be written when any hunk misses"
    assert not (tmp_path / "etc/litellm/lead_lane.py").exists() and not (tmp_path / "etc/litellm/lead_gate.py").exists()


def test_a_different_file_where_a_new_one_goes_is_never_overwritten(tmp_path):
    files, script = HOSTS["gateway"]
    _tree(tmp_path, files)
    other = tmp_path / "etc/litellm/lead_gate.py"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text("# somebody else's\n")
    ran = _run(script, tmp_path)
    assert ran.returncode != 0 and "refusing to overwrite" in ran.stderr + ran.stdout
    assert other.read_text() == "# somebody else's\n"
