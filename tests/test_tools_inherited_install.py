"""The install script of the inherited tool calling (rig/.tools-inherited-and-confirmed.py), tier 1.

Run against real copies of the live files as they were at origin/main 856ced3 (`git show`), `--root` pointing at a temporary tree;
nothing here touches a host. It must: write nothing without `--apply`; turn every file into the version it carries (md5 against its
own declared md5); keep a backup of every file it replaces; patch a file that changed elsewhere since BASE by context; stop on a file
whose context is gone before writing anything; refuse while model-plan's lock is held; say "already installed" the second time; and
roll back to the backups and remove the file it created.
"""
import fcntl
import hashlib
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

BASE = "856ced3"
SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".tools-inherited-and-confirmed.py")


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("t_tools_inherited_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _tree(tmp_path, script, host):
    for repo, (live, md5s) in script.HOSTS[host].items():
        if repo in script.NEW:
            (tmp_path / live.lstrip("/")).parent.mkdir(parents=True, exist_ok=True)
            continue
        shown = subprocess.run(["git", "show", "%s:%s" % (BASE, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
        if shown.returncode != 0:
            pytest.skip("commit %s is not in this checkout" % BASE)
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(shown.stdout)
        target.chmod(0o755)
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


def _state(root, script, host):
    return {live: (_md5(root / live.lstrip("/")) if (root / live.lstrip("/")).exists() else None)
            for live, _m in script.HOSTS[host].values()}


@pytest.mark.parametrize("host", ["gateway", "devtools"])
def test_the_live_files_declared_as_the_base_are_what_base_holds_and_the_patch_reaches_the_declared_md5(
        script, tmp_path, capsys, host):
    root = _tree(tmp_path, script, host)
    for repo, (live, md5s) in script.HOSTS[host].items():
        if repo not in script.NEW:
            assert _md5(root / live.lstrip("/")) == md5s.split(":")[0]
    code, out = _run(script, root, host, "--apply", capsys=capsys)
    assert code == 0 and "already installed" not in out
    for repo, (live, md5s) in script.HOSTS[host].items():
        path = root / live.lstrip("/")
        assert _md5(path) == md5s.split(":")[1]
        if repo not in script.NEW:
            assert (tmp_path / (live.lstrip("/") + ".bak-" + script.SLUG)).read_bytes() != path.read_bytes()


def test_without_apply_nothing_is_written(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    before = _state(root, script, "gateway")
    code, out = _run(script, root, "gateway", capsys=capsys)
    assert code == 0 and "would be patched" in out and "would be created" in out and "report only" in out
    assert _state(root, script, "gateway") == before
    assert not list(root.rglob("*.bak-*")) and not (root / "run").exists(), "no lock file either: nothing was written"


def test_a_second_run_says_already_installed_and_writes_nothing(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    _run(script, root, "gateway", "--apply", capsys=capsys)
    after = _state(root, script, "gateway")
    code, out = _run(script, root, "gateway", "--apply", capsys=capsys)
    assert code == 0 and "already installed: nothing to do" in out
    assert _state(root, script, "gateway") == after


def test_an_install_holds_model_plans_lock_and_stops_while_it_is_held(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    before = _state(root, script, "gateway")
    (root / "run").mkdir()
    with open(root / "run" / "model-plan.lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(SystemExit) as stop:
            _run(script, root, "gateway", "--apply", capsys=capsys)
    assert "model-plan is running" in str(stop.value)
    assert _state(root, script, "gateway") == before and not list(root.rglob("*.bak-*"))


def test_a_file_changed_elsewhere_since_base_is_patched_by_context(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    plan = root / "usr/local/bin/model-plan"
    text = plan.read_text(encoding="utf-8")
    anchor = 'CATALOG = "/etc/litellm/model-catalog.json"\n'
    assert anchor in text
    plan.write_text(text.replace(anchor, anchor + "SOMEONE_ELSES_SETTING = 1\n"), encoding="utf-8")
    code, out = _run(script, root, "gateway", "--apply", capsys=capsys)
    assert code == 0 and "DIFFERS from origin/main" in out
    patched = plan.read_text(encoding="utf-8")
    assert "SOMEONE_ELSES_SETTING = 1" in patched and "capability_carry.settle(" in patched
    assert _run(script, root, "gateway", capsys=capsys)[0] == 0


def test_a_file_whose_context_is_gone_stops_the_install_before_anything_is_written(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    plan = root / "usr/local/bin/model-plan"
    line = '    if item.get("tool_call") is False and tier_name not in TOOLS_OPTIONAL_TIERS:\n'
    text = plan.read_text(encoding="utf-8")
    assert line in text
    plan.write_text(text.replace(line, line.replace("if item", "if  item")), encoding="utf-8")
    before = _state(root, script, "gateway")
    with pytest.raises(SystemExit) as stop:
        _run(script, root, "gateway", "--apply", capsys=capsys)
    assert "drifted" in str(stop.value)
    assert _state(root, script, "gateway") == before and not list(root.rglob("*.bak-*"))


def test_a_new_file_that_is_somebody_elses_is_not_overwritten(script, tmp_path, capsys):
    root = _tree(tmp_path, script, "gateway")
    mine = root / "etc/litellm/capability_carry.py"
    mine.write_text("# not ours\n", encoding="utf-8")
    with pytest.raises(SystemExit) as stop:
        _run(script, root, "gateway", "--apply", capsys=capsys)
    assert "another md5" in str(stop.value) and mine.read_text(encoding="utf-8") == "# not ours\n"


@pytest.mark.parametrize("host", ["gateway", "devtools"])
def test_rollback_puts_the_backups_back_and_removes_the_new_file_and_writes_only_with_apply(script, tmp_path, capsys, host):
    root = _tree(tmp_path, script, host)
    before = _state(root, script, host)
    _run(script, root, host, "--apply", capsys=capsys)
    installed = _state(root, script, host)
    assert installed != before
    code, out = _run(script, root, host, "--rollback", capsys=capsys)
    assert code == 0 and "report only" in out and _state(root, script, host) == installed
    code, out = _run(script, root, host, "--rollback", "--apply", capsys=capsys)
    assert code == 0 and "rolled back" in out
    assert _state(root, script, host) == before, "every file is back to its md5 at BASE; the created file is gone"
    code, out = _run(script, root, host, "--rollback", "--apply", capsys=capsys)
    assert code == 0 and "nothing to roll back" in out
    code, out = _run(script, root, host, "--apply", capsys=capsys)
    assert code == 0 and _state(root, script, host) == installed, "and it installs again"
