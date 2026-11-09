"""A neighbour's dependency volume is refreshed when its package-lock.json changed, before it is mounted (2026-10-23).

`nodedeps_vue-edit-form-inputs` was installed on 2026-09-06; the package gained @vitejs/plugin-vue2 in the lock on 2026-10-23, and vue-block-builder's
`pretest` (which builds that neighbour with the neighbour's mounted volume) failed with `Cannot find module '@vitejs/plugin-vue2'`: the rig called
vue-block-builder's base broken. `nodedeps.ensure` is the one check sk-run (`tool_mounts`) and proj-test (`_dep_volume_mounts`) make: the volume's
`.sk-lock-sha` record against the lock's hash; docker is a fake here.
"""
import hashlib
import importlib.machinery
import importlib.util
import os
import sys
import time

import pytest

import conftest
import skrun_src

APP_HOST = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts")
sys.path.insert(0, APP_HOST)
import nodedeps  # noqa: E402

LOCK = '{"lockfileVersion": 3, "packages": {"node_modules/@vitejs/plugin-vue2": {}}}\n'
SHA = hashlib.sha256(LOCK.encode()).hexdigest()


class Docker:
    """A fake `docker`: one volume with a mountpoint on disk, every command recorded; `fail` names a command word that exits 1."""

    def __init__(self, mountpoint, fail=""):
        self.mountpoint, self.fail, self.calls = mountpoint, fail, []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        out = ""
        if cmd[1:3] == ["volume", "inspect"]:
            out = self.mountpoint if self.mountpoint else ""
            return type("R", (), {"returncode": 0 if self.mountpoint else 1, "stdout": out + "\n", "stderr": ""})()
        bad = bool(self.fail) and self.fail in " ".join(cmd)
        return type("R", (), {"returncode": 1 if bad else 0, "stdout": "", "stderr": "boom" if bad else ""})()

    def ran(self, word):
        return [c for c in self.calls if word in " ".join(c)]


@pytest.fixture
def world(tmp_path, monkeypatch):
    projects = tmp_path / "Domains"
    folder = projects / "components" / "vue-edit-form-inputs"
    folder.mkdir(parents=True)
    (projects / "libs").mkdir()
    (folder / "package.json").write_text("{}")
    (folder / "package-lock.json").write_text(LOCK)
    mp = tmp_path / "volume"
    mp.mkdir()
    monkeypatch.setattr(nodedeps, "STATE", str(tmp_path / "state"))
    return type("W", (), {"projects": str(projects), "mp": mp, "tmp": tmp_path})


def _ensure(world, docker, **kw):
    return nodedeps.ensure(world.projects, "components", "vue-edit-form-inputs", "node:test", run=docker, **kw)


def test_a_neighbour_volume_older_than_its_lock_is_refreshed_before_it_is_mounted(world):
    (world.mp / ".sk-lock-sha").write_text("0" * 64 + "\n")          # installed from an older lock
    docker = Docker(str(world.mp))
    state, said = _ensure(world, docker)
    assert state == "refreshed" and "vue-edit-form-inputs" in said and SHA[:8] in said and "00000000" in said
    install = docker.ran("npm ci")
    assert len(install) == 1 and "--ignore-scripts" in " ".join(install[0]) and "node:test" in install[0], "the install runs in the rig's node image"
    assert "npm rebuild" in install[0][-1] and "binding.gyp" in install[0][-1], "native addons are rebuilt: --ignore-scripts alone leaves canvas with no binary"
    assert any(a.startswith("nodedeps_vue-edit-form-inputs.new-") and a.endswith("/components/vue-edit-form-inputs/node_modules") for a in install[0]), \
        "into a scratch volume, over the package's own node_modules path"
    assert "package-lock.json | cut" in install[0][-1] and ".sk-lock-sha" in install[0][-1], "the hash of the lock it was installed from is recorded in the volume"
    copy = docker.ran("cp -a /from/.")
    assert len(copy) == 1 and "nodedeps_vue-edit-form-inputs:/to" in copy[0], "then copied over the real volume"
    assert docker.calls.index(install[0]) < docker.calls.index(copy[0]) and docker.ran("volume rm"), "the scratch volume is removed"


def test_a_volume_that_records_the_locks_hash_is_mounted_as_it_is(world):
    (world.mp / ".sk-lock-sha").write_text(SHA + "\n")
    docker = Docker(str(world.mp))
    assert _ensure(world, docker) == ("fresh", "")
    assert not docker.ran("npm ci") and not docker.ran("volume create")


def test_a_volume_that_records_nothing_is_rebuilt_once(world):
    state, said = _ensure(world, Docker(str(world.mp)))
    assert state == "refreshed" and "none" in said, "no record is no proof it matches the lock"


def test_a_failed_install_leaves_the_volume_alone_names_the_neighbour_and_is_not_retried_at_once(world):
    (world.mp / ".sk-lock-sha").write_text("0" * 64 + "\n")
    docker = Docker(str(world.mp), fail="npm ci")
    state, said = _ensure(world, docker)
    assert state == "failed" and "components/vue-edit-form-inputs" in said and "nodedeps.py refresh components vue-edit-form-inputs" in said
    assert not docker.ran("cp -a /from/."), "a failed install never reaches the real volume"
    again = Docker(str(world.mp))
    assert _ensure(world, again, now=lambda: time.time() + 60)[0] == "failed" and not again.ran("npm ci"), "a failure a minute ago is not tried again every call"
    later = Docker(str(world.mp))
    assert _ensure(world, later, now=lambda: time.time() + 2 * nodedeps.RETRY_S)[0] == "refreshed" and later.ran("npm ci"), "an hour on it is"
    (world.mp / ".sk-lock-sha").write_text("0" * 64 + "\n")
    _ensure(world, Docker(str(world.mp), fail="npm ci"))
    forced = Docker(str(world.mp))
    assert _ensure(world, forced, force=True)[0] == "refreshed" and forced.ran("npm ci"), "`refresh` ignores an earlier failure"


def test_no_lock_and_no_volume_are_left_alone(world):
    docker = Docker(None)
    assert _ensure(world, docker) == ("absent", "") and not docker.ran("npm ci")
    os.remove(os.path.join(world.projects, "components", "vue-edit-form-inputs", "package-lock.json"))
    assert _ensure(world, Docker(str(world.mp))) == ("nolock", "")


def test_a_scope_name_has_the_volume_name_sk_run_gives_it():
    assert nodedeps.volume_name("@foundation") == "nodedeps__at_foundation" and nodedeps.volume_name("pie-js") == "nodedeps_pie-js"
    assert 'echo "nodedeps__at_${1#@}"' in skrun_src.lib("tools"), "the bash rule this one mirrors"


def test_proj_test_checks_each_neighbours_volume_before_it_mounts_it(world, monkeypatch, capsys):
    loader = importlib.machinery.SourceFileLoader("proj_test_nodedeps", os.path.join(APP_HOST, "proj-test"))
    spec = importlib.util.spec_from_loader("proj_test_nodedeps", loader)
    loader.exec_module(importlib.util.module_from_spec(spec))
    import packnode as pt                                    # proj-test's node runner (builtin:node, toolchain packs s6)
    monkeypatch.setattr(pt, "_docker_volumes", lambda: {"nodedeps_vue-edit-form-inputs": str(world.mp)})
    seen = []
    monkeypatch.setattr(pt.nodedeps, "ensure", lambda *a, **kw: seen.append((a, kw)) or ("refreshed", "NOTE: refreshed it"))
    args = pt._dep_volume_mounts(world.projects, None, "node:test")
    assert [a for a in args if a.endswith("/components/vue-edit-form-inputs/node_modules:ro")], "still mounted, read-only"
    assert seen and seen[0][0][:3] == (world.projects, "components", "vue-edit-form-inputs") and seen[0][1]["mountpoint"] == str(world.mp)
    assert "NOTE: refreshed it" in capsys.readouterr().err
    assert not hasattr(pt, "dep_volume"), "the name rule is nodedeps.volume_name, not a second copy"


def test_sk_run_asks_the_same_helper_before_it_mounts_a_neighbours_volume():
    tools = skrun_src.lib("tools")
    body = tools.split("tool_mounts() {", 1)[1].split("\n}\n", 1)[0]
    branch = body.split('elif docker volume inspect "$vol" >/dev/null 2>&1; then\n        # A neighbour', 1)[1].split("\n      fi", 1)[0]
    assert branch.index("neighbour_deps_fresh") < branch.index('mounts="$mounts -v $vol:/$root/$pkg/node_modules:ro"')
    helper = tools.split("neighbour_deps_fresh() {", 1)[1].split("\n}\n", 1)[0]
    assert 'python3 "$NODEDEPS" ensure "$1" "$2" --image "$image"' in helper
    assert "NODEDEPS=/usr/local/lib/nodedeps.py" in skrun_src.script()
