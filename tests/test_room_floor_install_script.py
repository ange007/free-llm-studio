"""rig/room-floor-and-churn-devtools.py: dry run by default, writes only from the md5 it was measured on, backs up,
and --rollback puts the old copies back."""
import hashlib
import importlib.machinery
import importlib.util
import os

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "room-floor-and-churn-devtools.py")


def _load(tmp_path, old=b"old\n", new=b"new\n"):
    loader = importlib.machinery.SourceFileLoader("room_floor_install", SCRIPT)
    spec = importlib.util.spec_from_loader("room_floor_install", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    repo = tmp_path / "repo"
    live = tmp_path / "live" / "tool"
    (repo / "x").mkdir(parents=True)
    live.parent.mkdir(parents=True)
    (repo / "x" / "tool").write_bytes(new)
    live.write_bytes(old)
    live.chmod(0o755)
    mod.FILES = [("x/tool", str(live), hashlib.md5(old).hexdigest(), 0o755)]
    return mod, str(repo), live


def test_a_dry_run_changes_nothing_and_apply_writes_with_a_backup(tmp_path):
    mod, repo, live = _load(tmp_path)
    assert mod.install(repo, False) == 0 and live.read_bytes() == b"old\n"
    assert mod.install(repo, True) == 0 and live.read_bytes() == b"new\n"
    assert os.stat(str(live)).st_mode & 0o777 == 0o755
    assert (live.parent / "tool.bak-room-floor").read_bytes() == b"old\n"
    assert mod.install(repo, True) == 0                              # a second run is a no-op


def test_a_live_file_that_drifted_is_not_written(tmp_path):
    mod, repo, live = _load(tmp_path)
    live.write_bytes(b"somebody edited this\n")
    assert mod.install(repo, True) == 1 and live.read_bytes() == b"somebody edited this\n"


def test_rollback_restores_the_old_copy_and_refuses_a_file_changed_since(tmp_path):
    mod, repo, live = _load(tmp_path)
    mod.install(repo, True)
    assert mod.rollback(repo, False) == 0 and live.read_bytes() == b"new\n"      # dry run
    assert mod.rollback(repo, True) == 0 and live.read_bytes() == b"old\n"
    mod.install(repo, True)
    live.write_bytes(b"changed after the install\n")
    assert mod.rollback(repo, True) == 1 and live.read_bytes() == b"changed after the install\n"


def test_every_listed_repo_file_exists_and_differs_from_its_expected_old_copy():
    loader = importlib.machinery.SourceFileLoader("room_floor_install2", SCRIPT)
    spec = importlib.util.spec_from_loader("room_floor_install2", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    for repo_rel, _live, before, _mode in mod.FILES:
        data = open(os.path.join(conftest.REPO_ROOT, repo_rel), "rb").read()
        assert hashlib.md5(data).hexdigest() != before, repo_rel
