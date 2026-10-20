"""Tier 1: the panel install script of the models fold (rig/provider-models-list.py). The two live files are stood in for, under a temporary
`--root`, by the files of origin/main at the script's BASE (read with `git show`); the new content is this checkout. Nothing here touches a
host. The rigcore package is NOT installed by this script: the printed steps name the command.

The script carries its 'from' / 'to' md5 constants as the literal placeholders until the caller has checked them on the host. The tests that
run it therefore run a copy of it with the real md5s written in (the 'from' of the file at BASE, the 'to' of this checkout); when the caller
has filled the constants in, the first test pins the 'from' ones to BASE and the copy is the script itself.
"""
import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys

import pytest

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "rig", "provider-models-list.py")
FROM, TO = "FROM_MD5_TO_FILL", "TO_MD5_TO_FILL"
SLUG = "provider-models-list"


def _load(path):
    spec = importlib.util.spec_from_file_location("t_provider_models_list_" + str(abs(hash(path))), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _show(ref, repo):
    shown = subprocess.run(["git", "show", "%s:%s" % (ref, repo)], cwd=conftest.REPO_ROOT, capture_output=True)
    return shown.stdout if shown.returncode == 0 else None


def _norm(data):
    return data.replace(b"\r\n", b"\n")


def _md5(data):
    return hashlib.md5(data).hexdigest()


def _source_root():
    """Where the script's new files come from: see conftest.install_source."""
    return conftest.install_source("rig/provider-models-list.py", [row[0] for row in _load(SCRIPT).ORDER], FROM)


def _repo_bytes(repo):
    with open(os.path.join(_source_root(), *repo.split("/")), "rb") as handle:
        return _norm(handle.read())


def _base_bytes(module, repo):
    before = _show(module.BASE, repo)
    if before is None:
        pytest.skip("commit %s is not in this checkout" % module.BASE)
    return _norm(before)


def _runnable(tmp_path):
    """(module, path of a script whose md5 constants are real): a copy with the placeholders replaced, or the script itself when filled."""
    module = _load(SCRIPT)
    text = open(SCRIPT, encoding="utf-8").read()
    if FROM not in text and TO not in text:
        return module, SCRIPT
    for repo, _live, _old, _new, _mode in module.ORDER:
        text = text.replace('"%s"' % FROM, '"%s"' % _md5(_base_bytes(module, repo)), 1)
        text = text.replace('"%s"' % TO, '"%s"' % _md5(_repo_bytes(repo)), 1)
    path = str(tmp_path / "provider-models-list.py")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return _load(path), path


def _tree(tmp_path):
    module, script = _runnable(tmp_path)
    root = str(tmp_path / "live")
    for repo, live, _old, _new, mode in module.ORDER:
        path = root + live
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(_base_bytes(module, repo))
        os.chmod(path, mode)
    return module, script, root


def _snapshot(root):
    out = {}
    for base, _dirs, files in os.walk(root):
        for name in files:
            path = os.path.join(base, name)
            with open(path, "rb") as handle:
                out[path[len(root):]] = (handle.read(), os.stat(path).st_mode & 0o7777)
    return out


def _run(script, *args):
    return subprocess.run([sys.executable, script] + list(args), capture_output=True, text=True)


def test_it_installs_exactly_the_review_server_the_providers_page_and_the_registry_reader_and_no_rigcore():
    module = _load(SCRIPT)
    assert [live for _r, live, _o, _n, _m in module.ORDER] == [
        "/usr/local/bin/review-server", "/usr/local/share/review-panel/pages/providers.html", "/usr/local/lib/free-llm/provider_map.py"]
    assert not any("rig-core" in repo or "rigcore" in repo for repo, _l, _o, _n, _m in module.ORDER)


def test_the_from_md5s_are_the_files_at_base_or_still_the_placeholder():
    module = _load(SCRIPT)
    for repo, _live, old, _new, _mode in module.ORDER:
        if old == FROM:
            continue                                             # not filled in yet: the caller fills it after checking the host
        assert old == _md5(_base_bytes(module, repo)), "%s: the 'from' md5 is not origin/main's at %s" % (repo, module.BASE)


def test_unfilled_constants_stop_a_real_run_with_nothing_written(tmp_path):
    text = open(SCRIPT, encoding="utf-8").read()
    if FROM not in text:
        pytest.skip("the constants are filled in")
    module, _script, root = _tree(tmp_path)
    before = _snapshot(root)
    done = _run(SCRIPT, "--root", root, "--source-dir", _source_root(), "--apply")
    assert done.returncode != 0 and "not filled in" in (done.stdout + done.stderr)
    assert before == _snapshot(root)


def test_a_dry_run_writes_nothing(tmp_path):
    module, script, root = _tree(tmp_path)
    before = _snapshot(root)
    done = _run(script, "--root", root, "--source-dir", _source_root())
    assert done.returncode == 0, done.stdout + done.stderr
    assert "nothing was written" in done.stdout and "to install" in done.stdout and before == _snapshot(root)


def test_apply_installs_keeps_the_first_backup_and_a_second_run_says_already_installed(tmp_path):
    module, script, root = _tree(tmp_path)
    before = _snapshot(root)
    first = _run(script, "--root", root, "--source-dir", _source_root(), "--apply", "--ref", "abc1234def")
    assert first.returncode == 0, first.stdout + first.stderr
    for repo, live, _old, _new, _mode in module.ORDER:
        assert _md5(open(root + live, "rb").read()) == _md5(_repo_bytes(repo)), live
        assert open(root + live + ".bak-" + SLUG, "rb").read() == before[live][0], live
        assert os.stat(root + live).st_mode & 0o7777 == before[live][1], "a file keeps its mode"
    # the steps: rig-core first (with the sha), then this script, then the restart
    assert "rig-core/install --ref abc1234def" in first.stdout and "systemctl restart review-server" in first.stdout
    assert first.stdout.index("rig-core install") < first.stdout.index("2. this script") < first.stdout.index("3. systemctl restart")
    stamp = {live: os.stat(root + live).st_mtime_ns for _r, live, _o, _n, _m in module.ORDER}
    second = _run(script, "--root", root, "--source-dir", _source_root(), "--apply")
    assert second.returncode == 0 and "\nalready installed" in second.stdout and "written" not in second.stdout, second.stdout
    assert stamp == {live: os.stat(root + live).st_mtime_ns for _r, live, _o, _n, _m in module.ORDER}
    # the first backup survives a later run with other content
    with open(root + module.ORDER[1][1], "ab") as handle:
        handle.write(b"<!-- later -->\n")
    assert _run(script, "--root", root, "--source-dir", _source_root(), "--apply").returncode != 0
    assert open(root + module.ORDER[1][1] + ".bak-" + SLUG, "rb").read() == before[module.ORDER[1][1]][0]


def test_a_run_that_stopped_half_way_resumes(tmp_path):
    module, script, root = _tree(tmp_path)
    repo, live = module.ORDER[0][0], module.ORDER[0][1]
    with open(root + live, "wb") as handle:                     # the first file is already the new one
        handle.write(_repo_bytes(repo))
    done = _run(script, "--root", root, "--source-dir", _source_root(), "--apply")
    assert done.returncode == 0 and "already installed" in done.stdout, done.stdout + done.stderr
    assert not os.path.exists(root + live + ".bak-" + SLUG), "a file that was already the new one is not backed up again"
    assert os.path.exists(root + module.ORDER[1][1] + ".bak-" + SLUG)


def test_a_live_file_that_is_neither_from_nor_to_stops_the_install_with_nothing_written(tmp_path):
    module, script, root = _tree(tmp_path)
    with open(root + "/usr/local/share/review-panel/pages/providers.html", "ab") as handle:
        handle.write(b"<!-- edited by hand -->\n")
    before = _snapshot(root)
    done = _run(script, "--root", root, "--source-dir", _source_root(), "--apply")
    out = done.stdout + done.stderr
    assert done.returncode != 0 and "providers.html" in out and "DRIFTED" in out and "nothing written" in out
    assert before == _snapshot(root)


def test_a_source_that_is_not_the_files_the_script_installs_is_refused(tmp_path):
    module, script, root = _tree(tmp_path)
    source = tmp_path / "src"
    for repo, _live, _old, _new, _mode in module.ORDER:
        target = source / repo
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(_source_root(), *repo.split("/")), target)
    with open(str(source / module.ORDER[1][0]), "ab") as handle:
        handle.write(b"<!-- another ref -->\n")
    before = _snapshot(root)
    done = _run(script, "--root", root, "--source-dir", str(source), "--apply")
    assert done.returncode != 0 and "nothing written" in (done.stdout + done.stderr) and before == _snapshot(root)


def test_a_review_server_that_does_not_compile_is_refused(tmp_path):
    module, script, root = _tree(tmp_path)
    source = tmp_path / "src"
    for repo, _live, _old, _new, _mode in module.ORDER:
        target = source / repo
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(os.path.join(_source_root(), *repo.split("/")), target)
    with open(str(source / module.ORDER[0][0]), "ab") as handle:
        handle.write(b"def broken(:\n")
    before = _snapshot(root)
    done = _run(script, "--root", root, "--source-dir", str(source), "--apply")
    assert done.returncode != 0 and before == _snapshot(root)


def test_rollback_restores_every_file_byte_for_byte(tmp_path):
    module, script, root = _tree(tmp_path)
    before = _snapshot(root)
    assert _run(script, "--root", root, "--source-dir", _source_root(), "--apply").returncode == 0
    dry = _run(script, "--root", root, "--rollback")
    assert dry.returncode == 0 and "would restore" in dry.stdout and "nothing was changed" in dry.stdout
    undone = _run(script, "--root", root, "--rollback", "--apply")
    assert undone.returncode == 0, undone.stdout + undone.stderr
    after = {k: v for k, v in _snapshot(root).items() if not k.endswith(".bak-" + SLUG)}
    assert after == before
    assert "systemctl restart review-server" in undone.stdout
