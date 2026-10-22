"""rig-host-2026-09-30-sk-worktree-gc-dry-run-still-drops-databases-and-prunes.

`sk-worktree gc --dry-run` used to drop test databases and prune worktree registrations for real
(measured 2026-09-29 on VM 105: vicus_test_decbf9ea and vicus_test_479478ed were dropped). Runs the
real script as a subprocess against a throwaway repo, with `docker` replaced by a stub that logs every
call, and checks that nothing destructive was requested and nothing in the trees root changed.
"""
import os
import stat
import subprocess

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "sk-worktree")

DOCKER_STUB = r'''#!/bin/bash
echo "$*" >> "$DOCKER_LOG"
case "$*" in
  *"select datname"*) echo "kontrl_test_deadbeef" ;;
esac
exit 0
'''


def _git(cwd, *args):
    out = subprocess.run(("git",) + args, cwd=str(cwd), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return out.stdout


def _setup(tmp_path):
    canon = tmp_path / "Domains"
    proj = canon / "kontrl"
    proj.mkdir(parents=True)
    _git(proj, "init", "-q", "-b", "master")
    _git(proj, "config", "user.email", "t@example.com")
    _git(proj, "config", "user.name", "t")
    (proj / "README.md").write_text("x\n")
    _git(proj, "add", "README.md")
    _git(proj, "commit", "-q", "-m", "init")
    root = canon / ".worktrees"
    tree = root / "aaaa1111" / "kontrl"
    tree.parent.mkdir(parents=True)
    _git(proj, "worktree", "add", "-q", "-b", "room-aaaa1111", str(tree), "master")
    # The registration's directory is gone: a real (non-dry) prune would deregister it.
    import shutil
    shutil.rmtree(str(tree))
    stacks = tmp_path / "stacks" / "kontrl"
    stacks.mkdir(parents=True)
    (stacks / "docker-compose.yml").write_text("services: {}\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    docker = bin_dir / "docker"
    docker.write_text(DOCKER_STUB, newline="\n")
    docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
    return canon, root, proj, tmp_path / "stacks", bin_dir


def _run_gc(tmp_path, script_text, extra_args):
    canon, root, proj, stacks, bin_dir = _setup(tmp_path)
    script = tmp_path / "sk-worktree"
    script.write_text(script_text, newline="\n")
    log = tmp_path / "docker.log"
    log.write_text("")
    env = dict(os.environ)
    env.update({"PATH": str(bin_dir) + os.pathsep + env.get("PATH", ""), "DOCKER_LOG": str(log),
                "SK_ROOT": str(root), "SK_CANON": str(canon), "SK_STACKS": str(stacks),
                "SK_KEPT": str(root / ".kept-trees"), "WORKTREE_PATH_ALIASES": str(tmp_path / "noalias"),
                "SK_LIB": os.path.dirname(SCRIPT)})            # the script is copied out of the checkout: base-branch.sh stays where it is
    before = sorted(str(p) for p in root.rglob("*"))
    out = subprocess.run(conftest.bash_argv("bash %s gc %s" % (str(script).replace("\\", "/"), extra_args)),
                         env=env, capture_output=True, text=True, timeout=60)
    after = sorted(str(p) for p in root.rglob("*"))
    registered = _git(proj, "worktree", "list", "--porcelain")
    return out, log.read_text(), before, after, registered


def test_dry_run_drops_nothing_prunes_nothing_and_touches_nothing(tmp_path):
    src = open(SCRIPT, encoding="utf-8").read()
    out, dockerlog, before, after, registered = _run_gc(tmp_path, src, "--dry-run")
    assert "DROP DATABASE" not in dockerlog, dockerlog
    assert "force-recreate" not in dockerlog, dockerlog
    assert "would remove a database without a tree: kontrl_test_deadbeef" in out.stdout, out.stdout + out.stderr
    assert "room-aaaa1111" in registered or "aaaa1111" in registered   # registration survived
    assert before == after


def test_pre_fix_script_really_dropped_the_database_under_dry_run(tmp_path):
    src = conftest.git_show("49441df:devtools-stacks/app-host-scripts/sk-worktree")
    # The pre-fix script has no SK_* overrides for its paths; make them overridable for the harness only.
    src = (src.replace("ROOT=/opt/data/cloud/mega/Domains/.worktrees", 'ROOT="$SK_ROOT"')
              .replace("CANON=/opt/data/cloud/mega/Domains\n", 'CANON="$SK_CANON"\n')
              .replace("STACKS=/opt/stacks", 'STACKS="$SK_STACKS"'))
    out, dockerlog, _b, _a, _r = _run_gc(tmp_path, src, "--dry-run")
    assert "DROP DATABASE" in dockerlog
