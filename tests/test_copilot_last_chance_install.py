"""The install script of the last-chance rating fix (rig/.copilot-last-chance-keeps-verified-models.py), tier 1.

Run on a real copy of model-plan as it was at origin/main 6b7d67c (`git show`), `--root` at a temporary tree:
nothing without `--apply`, the declared md5 after it, a backup, a file changed elsewhere patched by context, a
file whose context is gone stops it before any write, and "already installed" the second time.
"""
import hashlib
import importlib.util
import os
import subprocess
import sys

import pytest

import conftest

BASE = "6b7d67c"
REPO = "devtools-stacks/litellm/model-plan"
SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", ".copilot-last-chance-keeps-verified-models.py")


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("t_copilot_last_chance_install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def live(tmp_path, script):
    shown = subprocess.run(["git", "show", "%s:%s" % (BASE, REPO)], cwd=conftest.REPO_ROOT, capture_output=True)
    if shown.returncode != 0:
        pytest.skip("commit %s is not in this checkout" % BASE)
    path = tmp_path / "usr/local/bin/model-plan"
    path.parent.mkdir(parents=True)
    path.write_bytes(shown.stdout)
    return path


def _run(script, root, *flags, capsys):
    old = sys.argv
    sys.argv = ["x", "--root", str(root)] + list(flags)
    try:
        code = script.main()
    finally:
        sys.argv = old
    return code, capsys.readouterr().out


def _md5(path):
    return hashlib.md5(path.read_bytes()).hexdigest()


def test_the_patch_takes_the_base_file_to_the_declared_md5_and_keeps_a_backup(script, live, tmp_path, capsys):
    base_md5, new_md5 = script.HOSTS["gateway"][REPO][1].split(":")
    assert _md5(live) == base_md5
    code, out = _run(script, tmp_path, "--apply", capsys=capsys)
    assert code == 0 and _md5(live) == new_md5
    assert _md5(tmp_path / ("usr/local/bin/model-plan.bak-" + script.SLUG)) == base_md5


def test_without_apply_nothing_is_written_and_a_second_run_says_already_installed(script, live, tmp_path, capsys):
    before = _md5(live)
    code, out = _run(script, tmp_path, capsys=capsys)
    assert code == 0 and "would be patched" in out and _md5(live) == before
    _run(script, tmp_path, "--apply", capsys=capsys)
    code, out = _run(script, tmp_path, "--apply", capsys=capsys)
    assert code == 0 and "already installed: nothing to do" in out


def test_a_file_changed_elsewhere_is_patched_by_context_and_a_lost_context_stops_before_writing(
        script, live, tmp_path, capsys):
    text = live.read_text(encoding="utf-8")
    live.write_text(text.replace('LEAD_LANE = "lead"\n', 'LEAD_LANE = "lead"\nOTHER = 1\n'), encoding="utf-8")
    assert _run(script, tmp_path, "--apply", capsys=capsys)[0] == 0
    assert "OTHER = 1" in live.read_text(encoding="utf-8") and "last_hope_tier(tier, pol)" in live.read_text(
        encoding="utf-8")
    live.write_text(text.replace("normalize_pool(hopeful,", "normalize_pool( hopeful,"), encoding="utf-8")
    before = _md5(live)
    with pytest.raises(SystemExit) as stop:
        _run(script, tmp_path, "--apply", capsys=capsys)
    assert "drifted" in str(stop.value) and _md5(live) == before
