"""`modelplan-install` and the planner's launcher (design 2.2 and 5 of docs/research/2026-10-12-model-plan-split-design.md), proven the way
test_rigcore_install proves its installer: against a scratch `--root`, with no host involved.

What the design needs from them:
  * code and entry are one release: one symlink swap moves the package and `modelplan/_entry.py` together, one `--rollback` moves both back
    (launcher n against release n-1 cannot happen, because the launcher never changes and the entry is in the release);
  * the launcher is fixed - a few lines that put the library on `sys.path` and run the release's own entry - and runs whatever release the
    link names;
  * an install refuses when a live file is not the one the installed release recorded, and says "already installed" for the same ref.
"""
import hashlib
import importlib.machinery
import importlib.util
import os
import stat
import subprocess
import sys

import pytest

import conftest

LITELLM = conftest.GATEWAY_DIR
INSTALL = os.path.join(LITELLM, "modelplan-install")
LAUNCHER = os.path.join(LITELLM, "model-plan-launcher")
REF1, REF2, REF3 = "a" * 40, "b" * 40, "c" * 40
LAUNCHER_MD5 = "b014cf9396827e0ff73abe52b66da861"

_needs_symlinks = pytest.mark.skipif(sys.platform == "win32", reason="the swap is a symlink: the gateway is Linux (see test_rigcore_install)")


def _installer():
    loader = importlib.machinery.SourceFileLoader("modelplan_install_t", INSTALL)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("modelplan_install_t", loader))
    loader.exec_module(module)
    return module


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _source(tmp_path, name, entry_text, package=None, launcher=True):
    """A source tree as `git archive <ref> devtools-stacks/litellm` would give: the package, the entry, the launcher (the real one)."""
    root = str(tmp_path / name)
    litellm = os.path.join(root, "devtools-stacks", "litellm")
    for rel, text in (package or {"__init__.py": '"""pkg"""\nLAYERS = {}\n'}).items():
        _write(os.path.join(litellm, "modelplan", rel), text)
    _write(os.path.join(litellm, "model-plan"), entry_text)
    if launcher:
        with open(LAUNCHER, encoding="utf-8") as fh:
            _write(os.path.join(litellm, "model-plan-launcher"), fh.read())
    return root


def _entry(version):
    return 'def main():\n    print("entry %s")\n    return %d\n' % (version, 40 + len(version))


def _install(tmp_path, ref, source, *extra):
    return _installer().main(["--ref", ref, "--source-dir", source, "--root", str(tmp_path / "lib"),
                              "--launcher-path", str(tmp_path / "bin" / "model-plan"), *extra])


def _run_launcher(tmp_path):
    done = subprocess.run([sys.executable, str(tmp_path / "bin" / "model-plan")], capture_output=True, text=True, timeout=60,
                          env={"PATH": os.environ.get("PATH", ""), "MODELPLAN_LIB": str(tmp_path / "lib")})
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def test_the_launcher_is_five_lines_and_never_changes():
    with open(LAUNCHER, encoding="utf-8") as fh:
        text = fh.read()
    code = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    assert len(code) <= 5, code
    assert "from modelplan import _entry" in text and "sys.exit(_entry.main())" in text and "MODELPLAN_LIB" in text
    assert "/usr/local/lib/free-llm" in text
    # fixed: a change here needs a design, because every installed host would have to be visited (a release is the way to change the planner)
    assert hashlib.md5(text.encode("utf-8")).hexdigest() == LAUNCHER_MD5, "the launcher never changes (design 2.2): change the planner by a release"


@_needs_symlinks
def test_first_install_stages_package_and_entry_in_one_release_and_the_launcher_runs_it(tmp_path, capsys):
    source = _source(tmp_path, "src1", _entry("v1"), package={"__init__.py": "LAYERS = {}\n", "stores.py": "X = 1\n"})
    assert _install(tmp_path, REF1, source, "--install-launcher") == 0
    link = tmp_path / "lib" / "modelplan"
    release = tmp_path / "lib" / ".modelplan-releases" / REF1[:12]
    assert os.path.islink(str(link)) and os.readlink(str(link)) == os.path.join(".modelplan-releases", REF1[:12], "modelplan")
    assert (release / "MANIFEST.json").is_file()
    assert (release / "modelplan" / "stores.py").is_file()
    assert (release / "modelplan" / "_entry.py").read_text(encoding="utf-8") == _entry("v1"), "the entry travels inside the release"
    import json
    manifest = json.loads((release / "MANIFEST.json").read_text(encoding="utf-8"))
    assert sorted(manifest["files"]) == ["__init__.py", "_entry.py", "stores.py"] and manifest["sha"] == REF1
    launcher = tmp_path / "bin" / "model-plan"
    assert launcher.is_file() and stat.S_IMODE(launcher.stat().st_mode) == 0o755
    assert _run_launcher(tmp_path) == (41 + 1, "entry v1", ""), "exit code and output are the release entry's"
    assert "MANIFEST %s" % REF1 in capsys.readouterr().out


@_needs_symlinks
def test_one_swap_installs_code_and_entry_together_and_one_rollback_removes_both(tmp_path):
    assert _install(tmp_path, REF1, _source(tmp_path, "src1", _entry("v1"), {"__init__.py": "LAYERS = {}\n", "stores.py": "X = 1\n"}),
                    "--install-launcher") == 0
    assert _run_launcher(tmp_path)[1] == "entry v1"
    # release 2 moves a function out of the entry into a module AND changes the entry: launcher n with release n-1 cannot happen
    entry2 = 'from modelplan import stores\n\n\ndef main():\n    print("entry v2", stores.X)\n    return 7\n'
    assert _install(tmp_path, REF2, _source(tmp_path, "src2", entry2, {"__init__.py": "LAYERS = {}\n", "stores.py": "X = 2\n"})) == 0
    assert _run_launcher(tmp_path) == (7, "entry v2 2", "")
    assert _installer().main(["--rollback", "--root", str(tmp_path / "lib")]) == 0
    code, out, err = _run_launcher(tmp_path)
    assert (code, out) == (42, "entry v1") and err == "", "the old entry and the old package came back together"
    assert (tmp_path / "lib" / "modelplan" / "stores.py").read_text(encoding="utf-8") == "X = 1\n"


@_needs_symlinks
def test_the_same_ref_is_already_installed_and_a_hand_edited_live_file_stops_the_next_install(tmp_path, capsys):
    source = _source(tmp_path, "src1", _entry("v1"))
    assert _install(tmp_path, REF1, source) == 0
    capsys.readouterr()
    assert _install(tmp_path, REF1, source) == 0 and "already installed" in capsys.readouterr().out
    live = tmp_path / "lib" / "modelplan" / "_entry.py"
    live.write_text("# someone's edit\n" + live.read_text(encoding="utf-8"), encoding="utf-8")
    # a different ref changing that file is refused: the live file is not what the installed release recorded
    assert _install(tmp_path, REF2, _source(tmp_path, "src2", _entry("v2"))) == 1
    err = capsys.readouterr()
    assert "[precheck] _entry.py" in err.out and "modelplan-install:" in err.err
    assert os.readlink(str(tmp_path / "lib" / "modelplan")).startswith(os.path.join(".modelplan-releases", REF1[:12]))


@_needs_symlinks
def test_a_dry_run_changes_nothing_and_the_package_may_not_carry_an_entry_of_its_own(tmp_path, capsys):
    source = _source(tmp_path, "src1", _entry("v1"))
    assert _install(tmp_path, REF1, source, "--install-launcher", "--dry-run") == 0
    assert not (tmp_path / "lib").exists() and not (tmp_path / "bin").exists()
    assert "[dry-run]" in capsys.readouterr().out
    clash = _source(tmp_path, "src2", _entry("v1"), {"__init__.py": "", "_entry.py": "X = 1\n"})
    assert _install(tmp_path, REF2, clash) == 1
    assert "reserved" in capsys.readouterr().err


@_needs_symlinks
def test_the_launcher_is_put_atomically_the_old_planner_is_kept_once_and_can_be_put_back(tmp_path):
    old = tmp_path / "bin" / "model-plan"
    _write(str(old), "#!/usr/bin/env python3\nprint('the whole old planner')\n")
    source = _source(tmp_path, "src1", _entry("v1"))
    assert _install(tmp_path, REF1, source, "--install-launcher") == 0
    backup = tmp_path / "bin" / "model-plan.bak-modelplan"
    assert backup.read_text(encoding="utf-8").endswith("print('the whole old planner')\n")
    assert old.read_text(encoding="utf-8") == open(LAUNCHER, encoding="utf-8").read()
    assert not (tmp_path / "bin" / "model-plan.new").exists()
    # a second install keeps the FIRST backup (the monolith), not the launcher
    assert _install(tmp_path, REF2, _source(tmp_path, "src2", _entry("v2")), "--install-launcher") == 0
    assert backup.read_text(encoding="utf-8").endswith("print('the whole old planner')\n")
    assert _installer().main(["--restore-launcher", "--launcher-path", str(old)]) == 0
    assert old.read_text(encoding="utf-8").endswith("print('the whole old planner')\n") and stat.S_IMODE(old.stat().st_mode) == 0o755


def test_there_is_nothing_to_roll_back_on_a_first_install_and_a_source_must_be_complete(tmp_path, capsys):
    assert _installer().main(["--rollback", "--root", str(tmp_path / "lib")]) == 1
    assert "nothing to roll back" in capsys.readouterr().err
    incomplete = tmp_path / "src" / "devtools-stacks" / "litellm"
    incomplete.mkdir(parents=True)
    assert _installer().main(["--ref", REF1, "--source-dir", str(tmp_path / "src"), "--root", str(tmp_path / "lib")]) == 1
    assert "bad --source-dir" in capsys.readouterr().err


@_needs_symlinks
def test_the_real_package_and_entry_of_this_commit_install_and_compile(tmp_path):
    import json
    import shutil
    source = tmp_path / "real" / "devtools-stacks" / "litellm"
    os.makedirs(str(source))
    shutil.copytree(os.path.join(LITELLM, "modelplan"), str(source / "modelplan"), ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("model-plan", "model-plan-launcher"):
        shutil.copy(conftest.gateway_file(name), str(source / name))
    assert _install(tmp_path, REF3, str(tmp_path / "real"), "--install-launcher") == 0
    release = tmp_path / "lib" / ".modelplan-releases" / REF3[:12]
    manifest = json.loads((release / "MANIFEST.json").read_text(encoding="utf-8"))
    entry_md5 = hashlib.md5(open(os.path.join(LITELLM, "model-plan"), "rb").read()).hexdigest()
    assert manifest["files"]["_entry.py"] == entry_md5, "the release's entry is the repo file, byte for byte"
    assert "__init__.py" in manifest["files"]
    assert (release / "modelplan" / "__pycache__").is_dir(), "compiled on install"
