"""The install script of the Copilot usability verdicts (rig/.copilot-models-are-verified-by-a-call.py), tier 1.

Run against real copies of the live files as they were at origin/main 8c9f93c (`git show`), `--root` pointing at a
temporary tree; nothing here touches a host. It must: write nothing without `--apply`; turn every file into the
version it carries (md5 against its own declared md5); keep a backup of every file it replaces; patch a file that
changed elsewhere since BASE (another change to model-plan) by context; stop on a file whose context is gone
before writing anything; and say "already installed" the second time.
"""
import hashlib
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

BASE = "8c9f93c"
SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".copilot-models-are-verified-by-a-call.py")


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("t_copilot_verdicts_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tree(tmp_path, script, host):
    for repo, (live, _md5s) in script.HOSTS[host].items():
        shown = subprocess.run(["git", "show", "%s:%s" % (BASE, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
        if shown.returncode != 0:
            pytest.skip("commit %s is not in this checkout" % BASE)
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(shown.stdout)
    return tmp_path


def _run(script, root, host, *flags, capsys):
    old = sys.argv
    sys.argv = ["x", "--host", host, "--root", str(root)] + list(flags)
    try:
        code = script.main()
    finally:
        sys.argv = old
    return code, capsys.readouterr().out


def _md5(path):
    return hashlib.md5(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("host", ["gateway", "devtools"])
def test_the_live_files_declared_as_the_base_are_what_base_holds_and_the_patch_reaches_the_declared_md5(
        script, tmp_path, capsys, host):
    root = _tree(tmp_path, script, host)
    for _repo, (live, md5s) in script.HOSTS[host].items():
        assert _md5(root / live.lstrip("/")) == md5s.split(":")[0]
    code, out = _run(script, root, host, "--apply", capsys=capsys)
    assert code == 0 and "already installed" not in out
    for _repo, (live, md5s) in script.HOSTS[host].items():
        path = root / live.lstrip("/")
        assert _md5(path) == md5s.split(":")[1]
        assert (tmp_path / (live.lstrip("/") + ".bak-" + script.SLUG)).read_bytes() != path.read_bytes()


def test_without_apply_nothing_is_written(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    before = {live: _md5(root / live.lstrip("/")) for live, _m in script.HOSTS["gateway"].values()}
    code, out = _run(script, root, "gateway", capsys=capsys)
    assert code == 0 and "would be patched" in out and "report only" in out
    assert {live: _md5(root / live.lstrip("/")) for live in before} == before
    assert not list(root.rglob("*.bak-*"))


def test_a_second_run_says_already_installed_and_writes_nothing(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    _run(script, root, "gateway", "--apply", capsys=capsys)
    after = {live: _md5(root / live.lstrip("/")) for live, _m in script.HOSTS["gateway"].values()}
    code, out = _run(script, root, "gateway", "--apply", capsys=capsys)
    assert code == 0 and "already installed: nothing to do" in out
    assert {live: _md5(root / live.lstrip("/")) for live in after} == after


def test_a_file_changed_elsewhere_since_base_is_patched_by_context(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    plan = root / "usr/local/bin/model-plan"
    text = plan.read_text(encoding="utf-8")
    plan.write_text(text.replace("LEAD_LANE = \"lead\"\n", "LEAD_LANE = \"lead\"\nSOMEONE_ELSES_SETTING = 1\n"),
                    encoding="utf-8")
    code, out = _run(script, root, "gateway", "--apply", capsys=capsys)
    assert code == 0 and "DIFFERS from origin/main" in out
    patched = plan.read_text(encoding="utf-8")
    assert "SOMEONE_ELSES_SETTING = 1" in patched and "last_hope_verified(tail, pol, LEAD_LANE)" in patched
    assert _run(script, root, "gateway", capsys=capsys)[0] == 0


def test_a_file_whose_context_is_gone_stops_the_install_before_anything_is_written(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    plan = root / "usr/local/bin/model-plan"
    plan.write_text(plan.read_text(encoding="utf-8").replace("hopeful = hopeful[:", "hopeful = hopeful [:"),
                    encoding="utf-8")
    quota = root / "etc/litellm/copilot_quota.py"
    before = _md5(quota)
    with pytest.raises(SystemExit) as stop:
        _run(script, root, "gateway", "--apply", capsys=capsys)
    assert "drifted" in str(stop.value)
    assert _md5(quota) == before and not list(root.rglob("*.bak-*"))
