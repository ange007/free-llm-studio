"""rig-projects ensure: the operator's hand steps of 2026-10-24/25 as one idempotent script step (rig-host-2026-10-25-the-operators-hand-steps-
of-the-day-become-script-steps; design 2026-10-25 project sources and sync, 4.1).

A fixture tree, a fake `mega-sync` that keeps its pairs in a file, a real bare mirror: the dry run plans and changes nothing; --apply writes the
unit's .megaignore before the pair, adds the pair, initialises the canonical tree from the mirror without touching its files; a second run has
nothing to do. A pair that points elsewhere is reported, never re-pointed.
"""
import json
import os
import shutil
import subprocess
import sys

import conftest

SCRIPT = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "rig-projects")
FAKE_MEGA_SYNC = """#!/bin/sh
# a stand-in for MEGAcmd: `mega-sync --output-cols=...` lists the pairs kept in $PAIRS, `mega-sync LOCAL REMOTE` adds one
if [ "$#" -eq 2 ] && [ "${1#-}" = "$1" ]; then echo "$1|$2" >> "$PAIRS"; exit 0; fi
echo "LOCALPATH|REMOTEPATH"; cat "$PAIRS" 2>/dev/null; exit 0
"""


def _git(*args, cwd=None):
    return subprocess.run(["git", "-c", "safe.directory=*"] + list(args), cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def _host(tmp_path):
    root, mirrors, data = tmp_path / "projects", tmp_path / "git", tmp_path / "data"
    for d in (root / "app" / "lib", root / "old", mirrors, data):
        d.mkdir(parents=True)
    (root / "app" / "lib" / "main.dart").write_text("void main() {}\n")
    (root / "old" / "x.txt").write_text("x\n")
    owner = tmp_path / "owner"                                      # the owner's clone, pushed to the mirror (the hand step's first half)
    owner.mkdir()
    _git("init", "-q", "-b", "main", cwd=str(owner))
    (owner / "lib").mkdir()
    (owner / "lib" / "main.dart").write_text("void main() {}\n")
    _git("add", "-A", cwd=str(owner))
    _git("-c", "user.email=o@x", "-c", "user.name=o", "commit", "-q", "-m", "first", cwd=str(owner))
    _git("init", "-q", "--bare", str(mirrors / "app.git"))
    _git("push", "-q", str(mirrors / "app.git"), "main", cwd=str(owner))
    shutil.copy(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "sync", "ignore.default"), str(data / "ignore.default"))
    units = {"app": {"kind": "megacmd", "path": "/Develop/app", "mode": "bisync", "rig_owned": False, "inherit": False,
                     "ignore_add": [".dart_tool/", "build/"], "ignore_remove": []},
             "old": {"kind": "megacmd", "path": "/Domains/old", "mode": "bisync", "rig_owned": False, "inherit": False,
                     "ignore_add": [], "ignore_remove": []}}
    projects = {"app": {"unit": "app", "source": {"kind": "git", "from": "mirror", "branch": "main"}}}
    (data / "units.json").write_text(json.dumps({"schema": 1, "units": units, "projects": projects}))
    (tmp_path / "mirror-sync.conf").write_text("app   app\n@carry refs/rig/tasks\n")
    (tmp_path / "pairs").write_text("%s|/Domains/elsewhere\n" % (root / "old"))
    fake = tmp_path / "mega-sync"
    fake.write_text(FAKE_MEGA_SYNC)
    fake.chmod(0o755)
    env = dict(os.environ, SLOTENV_LIB=conftest.host_lib(tmp_path), RIG_SYNC_DATA=str(data), APP_HOST_PROJECTS_ROOT=str(root),
               MIRROR_SYNC_CONF=str(tmp_path / "mirror-sync.conf"), MIRROR_SYNC_MIRRORS=str(mirrors), RIG_MEGA_SYNC=str(fake),
               PAIRS=str(tmp_path / "pairs"), RIG_PROJECTS_STATE=str(tmp_path / "state"), RIG_CREDSTORE=str(tmp_path / "cred"),
               MIRROR_SYNC_DROPIN=str(tmp_path / "mirror-sync.d" / "panel.conf"), RIG_SYNC_COPY=str(tmp_path / "copy.json"))
    return root, env


def _run(env, *args):
    done = subprocess.run([sys.executable, SCRIPT, "ensure"] + list(args), env=env, capture_output=True, text=True, timeout=120)
    return done.returncode, done.stdout


def test_a_dry_run_plans_and_changes_nothing(tmp_path):
    root, env = _host(tmp_path)
    rc, out = _run(env)
    assert rc == 1, out                                                      # the pair that points elsewhere needs a person
    assert "would pair app <-> /Develop/app" in out and "would git in %s" % (root / "app") in out
    assert "!!    pair old  - paired with /Domains/elsewhere" in out
    assert not (root / "app" / ".megaignore").exists() and not (root / "app" / ".git").exists()
    assert (tmp_path / "pairs").read_text().count("\n") == 1


def test_apply_does_the_hand_steps_once_and_a_second_run_has_nothing_to_do(tmp_path):
    root, env = _host(tmp_path)
    _rc, out = _run(env, "--apply", "app")
    assert "did   pair app <-> /Develop/app" in out and "did   git in" in out, out
    megaignore = (root / "app" / ".megaignore").read_text()
    assert megaignore.startswith("# Generated") and "-dnG:.dart_tool" in megaignore and "-dnG:build" in megaignore
    assert "%s|/Develop/app" % (root / "app") in (tmp_path / "pairs").read_text()
    assert _git("rev-parse", "--abbrev-ref", "HEAD", cwd=str(root / "app")) == "main"
    assert _git("status", "--porcelain", cwd=str(root / "app")) == "?? .megaignore"     # the synced files ARE the commit; only the filter is new
    rc, out = _run(env, "app")
    assert rc == 0 and "0 change(s) planned" in out and "would" not in out, out
