"""Tests for `devtools-stacks/rig-core/install` (design section 5.2, task `rig-core-2026-09-29-step-
00-a-package-the-bridge-and-the-host-can-both-import`).

Exercises the installer's own logic - stage, the idempotency check, the per-module precheck, the
atomic symlink swap, `--rollback` and the HOST_SAFE restart decision - against a scratch `--root` and
`--no-restart`, so none of it needs a real docker or systemd. The live `docker`/`systemctl` calls, the
container-side import check, and a real `studio-bridge` restart are proven live on 109 as part of this
step's own acceptance, not here.
"""
import json
import os
import sys

import pytest

import conftest

REF1 = "a" * 12
REF2 = "b" * 12
REF3 = "c" * 12
REF4 = "d" * 12

# The installer's atomic symlink swap (design section 5.2 step 6) is real Linux-only semantics - a
# plain Windows account has no SeCreateSymbolicLinkPrivilege, so os.symlink raises WinError 1314
# (confirmed here, not assumed). This is exactly the case the rig-change skill's Windows-test-count
# note asks for: skipif, never a silent pass. The installer runs only on 109 (Linux) in real life;
# these are proven there directly (this step's own live acceptance) and by the Linux bundle run the
# rig-change skill describes for a platform-specific harness change.
_needs_symlinks = pytest.mark.skipif(
    sys.platform == "win32",
    reason="os.symlink needs a privilege a plain Windows account does not have; the installer's "
           "target platform is Linux (109) - proven there, see this step's task file")


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_source_tree(root, rigcore_files, bridge_text="print('bridge')\n",
                      goal_watch_text="print('goal-watch')\n", moves=None):
    for rel, text in rigcore_files.items():
        _write(os.path.join(root, "devtools-stacks", "rig-core", "rigcore", rel), text)
    _write(os.path.join(root, "devtools-stacks", "rig-core", "moves.json"), json.dumps(moves or {}))
    _write(os.path.join(root, "devtools-stacks", "studio-bridge", "bridge.py"), bridge_text)
    _write(os.path.join(root, "devtools-stacks", "studio-bridge", "goal-watch.py"), goal_watch_text)
    return root


_DEFAULT_INIT = "HOST_SAFE = frozenset({'common'})\nLAYERS = {'common': 0, 'canvas': 1}\n"


def _install(mod, tmp_path, ref, source_dir, root, bridge_path, goal_watch_path, extra=()):
    return mod.main([
        "--ref", ref, "--source-dir", source_dir, "--root", str(root),
        "--bridge-path", str(bridge_path), "--goal-watch-path", str(goal_watch_path),
        "--no-restart", *extra,
    ])


@_needs_symlinks
def test_first_install_stages_and_swaps(tmp_path, capsys):
    mod = conftest.load_rigcore_install()
    src = _make_source_tree(str(tmp_path / "src1"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 1\n",
    }, bridge_text="print('v1')\n")
    root = tmp_path / "live"
    bridge_path = tmp_path / "bridge.py"
    goal_watch_path = tmp_path / "goal-watch.py"

    rc = _install(mod, tmp_path, REF1, src, root, bridge_path, goal_watch_path)
    assert rc == 0

    link = root / "rigcore"
    assert os.path.islink(link)
    assert os.readlink(str(link)) == os.path.join(".rigcore-releases", REF1, "rigcore")
    assert (root / ".rigcore-releases" / REF1 / "MANIFEST.json").is_file()
    assert (root / ".rigcore-releases" / REF1 / "moves.json").is_file()
    assert (root / ".rigcore-releases" / REF1 / "rigcore" / "common" / "config.py").is_file()
    assert bridge_path.read_text(encoding="utf-8") == "print('v1')\n"
    assert goal_watch_path.read_text(encoding="utf-8") == "print('goal-watch')\n"

    out = capsys.readouterr().out
    assert "MANIFEST %s" % REF1 in out


@_needs_symlinks
def test_second_install_same_ref_prints_already_installed(tmp_path, capsys):
    mod = conftest.load_rigcore_install()
    src = _make_source_tree(str(tmp_path / "src1"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 1\n",
    })
    root = tmp_path / "live"
    bridge_path = tmp_path / "bridge.py"
    goal_watch_path = tmp_path / "goal-watch.py"

    assert _install(mod, tmp_path, REF1, src, root, bridge_path, goal_watch_path) == 0
    capsys.readouterr()

    rc = _install(mod, tmp_path, REF1, src, root, bridge_path, goal_watch_path)
    assert rc == 0
    assert "already installed" in capsys.readouterr().out


def test_dry_run_makes_no_changes(tmp_path):
    mod = conftest.load_rigcore_install()
    src = _make_source_tree(str(tmp_path / "src1"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 1\n",
    })
    root = tmp_path / "live"
    bridge_path = tmp_path / "bridge.py"
    goal_watch_path = tmp_path / "goal-watch.py"

    rc = _install(mod, tmp_path, REF1, src, root, bridge_path, goal_watch_path, extra=("--dry-run",))
    assert rc == 0
    assert not (root / "rigcore").exists()
    assert not bridge_path.exists()


@_needs_symlinks
def test_second_ref_changes_only_the_touched_module(tmp_path):
    mod = conftest.load_rigcore_install()
    src1 = _make_source_tree(str(tmp_path / "src1"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 1\n", "canvas.py": "Y = 1\n",
    }, bridge_text="print('v1')\n")
    root = tmp_path / "live"
    bridge_path = tmp_path / "bridge.py"
    goal_watch_path = tmp_path / "goal-watch.py"
    assert _install(mod, tmp_path, REF1, src1, root, bridge_path, goal_watch_path) == 0

    src2 = _make_source_tree(str(tmp_path / "src2"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 1\n", "canvas.py": "Y = 2\n",
    }, bridge_text="print('v1')\n")  # bridge unchanged this time
    bridge_mtime_before = bridge_path.stat().st_mtime
    rc = _install(mod, tmp_path, REF2, src2, root, bridge_path, goal_watch_path)
    assert rc == 0

    link = root / "rigcore"
    assert os.readlink(str(link)) == os.path.join(".rigcore-releases", REF2, "rigcore")
    assert (root / ".rigcore-releases" / REF2 / "rigcore" / "canvas.py").read_text(encoding="utf-8") == "Y = 2\n"
    # bridge.py content did not change between the two refs, so install must not touch the file (and
    # must leave no backup) - "written in place only if it changed" (design section 5.2).
    assert bridge_path.read_text(encoding="utf-8") == "print('v1')\n"
    assert not any(p.name.startswith("bridge.py.bak-") for p in tmp_path.iterdir())
    assert bridge_path.stat().st_mtime == bridge_mtime_before


@_needs_symlinks
def test_precheck_stops_on_a_hand_edited_live_module(tmp_path):
    mod = conftest.load_rigcore_install()
    src1 = _make_source_tree(str(tmp_path / "src1"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 1\n",
    })
    root = tmp_path / "live"
    bridge_path = tmp_path / "bridge.py"
    goal_watch_path = tmp_path / "goal-watch.py"
    assert _install(mod, tmp_path, REF1, src1, root, bridge_path, goal_watch_path) == 0

    # simulate a hand edit (or an unfinished install) of the live module this next ref also touches
    live_module = root / ".rigcore-releases" / REF1 / "rigcore" / "common" / "config.py"
    live_module.write_text("X = 999  # hand-edited\n", encoding="utf-8")

    src2 = _make_source_tree(str(tmp_path / "src2"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 2\n",
    })
    rc = _install(mod, tmp_path, REF2, src2, root, bridge_path, goal_watch_path)
    assert rc != 0
    # the symlink must still point at the untouched release - a failed precheck must not swap
    assert os.readlink(str(root / "rigcore")) == os.path.join(".rigcore-releases", REF1, "rigcore")


@_needs_symlinks
def test_install_then_rollback_then_reinstall(tmp_path):
    mod = conftest.load_rigcore_install()
    src1 = _make_source_tree(str(tmp_path / "src1"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 1\n",
    }, bridge_text="print('v1')\n")
    root = tmp_path / "live"
    bridge_path = tmp_path / "bridge.py"
    goal_watch_path = tmp_path / "goal-watch.py"
    assert _install(mod, tmp_path, REF1, src1, root, bridge_path, goal_watch_path) == 0

    src2 = _make_source_tree(str(tmp_path / "src2"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 2\n",
    }, bridge_text="print('v2')\n")
    assert _install(mod, tmp_path, REF2, src2, root, bridge_path, goal_watch_path) == 0
    assert bridge_path.read_text(encoding="utf-8") == "print('v2')\n"

    # --rollback: back to REF1, bridge.py restored from its .bak-<REF1> backup
    rc = mod.main(["--rollback", "--root", str(root), "--bridge-path", str(bridge_path), "--no-restart"])
    assert rc == 0
    assert os.readlink(str(root / "rigcore")) == os.path.join(".rigcore-releases", REF1, "rigcore")
    assert bridge_path.read_text(encoding="utf-8") == "print('v1')\n"

    # re-install REF2 again - the standard "install -> rollback -> install" proof
    rc = _install(mod, tmp_path, REF2, src2, root, bridge_path, goal_watch_path)
    assert rc == 0
    assert os.readlink(str(root / "rigcore")) == os.path.join(".rigcore-releases", REF2, "rigcore")
    assert bridge_path.read_text(encoding="utf-8") == "print('v2')\n"


@_needs_symlinks
def test_rollback_also_restores_goal_watch_from_its_backup(tmp_path):
    mod = conftest.load_rigcore_install()
    root = tmp_path / "live"
    bridge_path, goal_watch_path = tmp_path / "bridge.py", tmp_path / "goal-watch.py"
    src1 = _make_source_tree(str(tmp_path / "src1"), {"__init__.py": _DEFAULT_INIT, "common/config.py": "X = 1\n"},
                             goal_watch_text="print('gw1')\n")
    assert _install(mod, tmp_path, REF1, src1, root, bridge_path, goal_watch_path) == 0
    src2 = _make_source_tree(str(tmp_path / "src2"), {"__init__.py": _DEFAULT_INIT, "common/config.py": "X = 2\n"},
                             goal_watch_text="print('gw2')\n")
    assert _install(mod, tmp_path, REF2, src2, root, bridge_path, goal_watch_path) == 0
    assert goal_watch_path.read_text(encoding="utf-8") == "print('gw2')\n"
    assert (tmp_path / ("goal-watch.py.bak-" + REF1)).read_text(encoding="utf-8") == "print('gw1')\n"
    assert mod.main(["--rollback", "--root", str(root), "--bridge-path", str(bridge_path),
                     "--goal-watch-path", str(goal_watch_path), "--no-restart"]) == 0
    assert goal_watch_path.read_text(encoding="utf-8") == "print('gw1')\n"


@_needs_symlinks
def test_touches_host_safe_flags_only_a_host_safe_or_panel_module(tmp_path):
    mod = conftest.load_rigcore_install()
    src1 = _make_source_tree(str(tmp_path / "src1"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 1\n", "canvas.py": "Y = 1\n",
    })
    root = tmp_path / "live"
    bridge_path = tmp_path / "bridge.py"
    goal_watch_path = tmp_path / "goal-watch.py"
    assert _install(mod, tmp_path, REF1, src1, root, bridge_path, goal_watch_path) == 0
    release_dir = str(root / ".rigcore-releases" / REF1)
    with open(os.path.join(release_dir, "MANIFEST.json"), encoding="utf-8") as fh:
        old_manifest = json.load(fh)

    src2 = _make_source_tree(str(tmp_path / "src2"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 1\n", "canvas.py": "Y = 2\n",
    })
    not_host_safe_manifest = mod.manifest_of(
        os.path.join(src2, "devtools-stacks", "rig-core", "rigcore"), REF2)
    assert mod.touches_host_safe(not_host_safe_manifest, old_manifest, release_dir) is False

    src3 = _make_source_tree(str(tmp_path / "src3"), {
        "__init__.py": _DEFAULT_INIT, "common/config.py": "X = 2\n", "canvas.py": "Y = 1\n",
    })
    host_safe_manifest = mod.manifest_of(
        os.path.join(src3, "devtools-stacks", "rig-core", "rigcore"), REF3)
    assert mod.touches_host_safe(host_safe_manifest, old_manifest, release_dir) is True


@_needs_symlinks
def test_touches_host_safe_flags_a_changed_top_level_single_file_module(tmp_path):
    """rig-core-2026-09-29-step-05, found live: HOST_SAFE names two kinds of module - a sub-package
    directory (`common/config.py`, `top = "common"`) and a single top-level file (`outcome.py`,
    `rigcore/outcome.py` with no `/` in its own `rel` path at all). `top = rel.split("/")[0]` alone
    is right for the first shape and silently wrong for the second - `"outcome.py" != "outcome"`, so
    a real change to `outcome.py` (this step's own move) was never flagged, and `install` would never
    have restarted review-server for it once review-server actually depends on it (step 31)."""
    top_level_init = "HOST_SAFE = frozenset({'outcome'})\nLAYERS = {'outcome': 1}\n"
    src1 = _make_source_tree(str(tmp_path / "src4a"), {
        "__init__.py": top_level_init, "outcome.py": "X = 1\n",
    })
    root = tmp_path / "live4"
    bridge_path = tmp_path / "bridge4.py"
    goal_watch_path = tmp_path / "goal-watch4.py"
    assert _install(mod=conftest.load_rigcore_install(), tmp_path=tmp_path, ref=REF1, source_dir=src1,
                    root=root, bridge_path=bridge_path, goal_watch_path=goal_watch_path) == 0
    mod = conftest.load_rigcore_install()
    release_dir = str(root / ".rigcore-releases" / REF1)
    with open(os.path.join(release_dir, "MANIFEST.json"), encoding="utf-8") as fh:
        old_manifest = json.load(fh)

    src2 = _make_source_tree(str(tmp_path / "src4b"), {
        "__init__.py": top_level_init, "outcome.py": "X = 2\n",
    })
    changed_manifest = mod.manifest_of(
        os.path.join(src2, "devtools-stacks", "rig-core", "rigcore"), REF4)
    assert mod.touches_host_safe(changed_manifest, old_manifest, release_dir) is True


def test_top_level_package_strips_py_only_for_a_root_file():
    mod = conftest.load_rigcore_install()
    assert mod.top_level_package("outcome.py") == "outcome"
    assert mod.top_level_package("common/config.py") == "common"
    assert mod.top_level_package("gate/tests.py") == "gate"


def test_prune_old_releases_keeps_only_the_most_recent(tmp_path):
    mod = conftest.load_rigcore_install()
    releases_dir = tmp_path / "releases"
    for i in range(7):
        sha = "r%011d" % i
        rd = releases_dir / sha
        rd.mkdir(parents=True)
        with open(rd / "MANIFEST.json", "w", encoding="utf-8") as fh:
            json.dump({"sha": sha, "installed_at": i, "files": {}}, fh)
    mod.prune_old_releases(str(releases_dir), keep=5)
    remaining = sorted(p.name for p in releases_dir.iterdir())
    assert remaining == ["r%011d" % i for i in range(2, 7)]
