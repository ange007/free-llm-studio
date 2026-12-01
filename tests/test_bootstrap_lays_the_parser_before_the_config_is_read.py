"""rig-install-2026-11-30-the-clean-install-died-before-it-read-the-config.

`oh-provision` line 23 read the install config through `/usr/local/lib/rigconf.py` - a file no fresh
host has, because the only thing that installs it is step 2 of the very script that is reading it.
Measured 2026-11-30 in a clean-install drill from an empty system root: the run died there,
`PROJECTS_ROOT` came out empty, and the installer then answered

    python3: can't open file '/usr/local/lib/rigconf.py'
    [!!] no mirror at /free-llm-studio/devtools-stacks — mount MEGA first

- a mirror that was never even mounted. Installing only half of it is no better: `rigconf.py` imports
`envfile.py`, which imports `filestore.py`, so a half-laid chain answers
`ModuleNotFoundError: No module named 'filestore'` and the key-writing steps fail later, further from
the cause.

What a clean install does instead: `bootstrap.sh` lays the whole chain - the mirror's `rigconf.py` and
the pinned Core's `envfile.py` and `filestore.py` - into the library directory *before* it hands over
to `oh-provision`, and `oh-provision` reads the config through that chain (or through the mirror's own,
when the install started from a checkout that has not been bootstrapped) and refuses with one sentence
when there is none, before it changes anything.

This exercises the two real entrypoints - `bash bootstrap.sh --apply`, then the installed
`oh-provision` - against an empty temporary system root. `RIG_BIN`, `RIG_LIB` and `RIG_CONF` name the
root's three places, so nothing on the host running the test is read or written and no `PYTHONPATH` is
set anywhere. The Core is the real pinned one beside this checkout (`core/lib`), byte-compared rather
than mocked: a test that wrote its own `envfile.py` would pass on a host whose chain is missing.

The three cases are the contract a clean install has today: the chain is laid and read through, a
second bootstrap is a no-op, and a missing chain refuses without touching anything. The historical
failure is deliberately NOT a case here - it was reproduced against the pre-fix script in a throwaway
tree (and is reproducible again the same way, in an old checkout or a one-line temporary mutation), and
keeping it as a permanent fixture would make this suite depend on one immutable local commit and its
module layout for a fact the three cases above already cover.
"""
import os
import re
import shutil
import stat
import subprocess

import pytest

import conftest

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("python3") is None or os.name == "nt",
    reason="runs bootstrap.sh and oh-provision under bash against an empty system root; needs bash, "
           "python3 and a POSIX file system")

REPO = conftest.REPO_ROOT
CORE_LIB = os.path.join(REPO, "core", "lib")
RIGCONF_SRC = os.path.join(REPO, "devtools-stacks", "host-scripts", "rigconf.py")
# The kit directory is deliberately NOT the default name: the only way a run finds a mirror under this
# name is by reading KIT_DIR out of the config file, which is the whole point of the P1 test below.
KIT = "kit-under-test"
CHAIN = ("rigconf.py", "envfile.py", "filestore.py")
MIRROR_FOUND = re.compile(r"mirror: .*, files [1-9]")


class CleanHost:
    """An empty system root, a mirror beside the projects tree, and the two tools a fresh host has.

    Every path the installer would write to is under `tmp_path` and named by the environment, so the
    run never reaches the host's own `/usr/local`: the drill is a clean install, not a repair of one.
    """

    def __init__(self, tmp_path):
        self.work = tmp_path / "work"
        self.projects = self.work / "projects"
        self.sysroot = self.work / "sysroot"
        self.stubbin = self.work / "stubbin"
        self.projects.mkdir(parents=True)
        for place in ("etc", "opt/stacks", "usr/local/lib", "usr/local/bin"):
            (self.sysroot / place).mkdir(parents=True)
        self.stubbin.mkdir(parents=True)
        os.symlink(REPO, str(self.projects / KIT))
        # A kit name that is not the default one, already in the config file: `bootstrap.sh` leaves a
        # name that is there alone (only absent variables are added), and the only way a run finds a
        # mirror under this name is by reading KIT_DIR out of the file. A run that fell back to the
        # default would report a mirror that was never mounted - which is the P1 below.
        self.conf.write_text("KIT_DIR=%s\n" % KIT, encoding="utf-8")
        self._stub("docker", 'if [ "$1" = "buildx" ]; then echo "Docker buildx version v0.37.1"; exit 0; fi\nexit 0\n')
        self._stub("curl", "echo '{\"items\": []}'\n")
        self.env = dict(os.environ)
        # A host's own answers must not reach this run: every name an install derives from the
        # environment or from a config file is unset, and the three places are named afresh.
        for name in ("PROJECTS_ROOT", "KIT_DIR", "MIRROR", "CORE_DIR", "BRIDGE_STACK", "STACKS_DIR",
                     "WORKSPACE_ROOT", "APP_HOST_PROJECTS_ROOT", "LITELLM_URL", "SK_MCP_URL",
                     "WEBSEARCH_MCP_URL", "APPHOST", "DEFAULT_LANG", "DEV_DOMAIN", "DEMO_DOMAIN",
                     "CANVAS_LANES", "RIG_LIB", "RIG_BIN", "RIG_CONF", "FREE_LLM_LIB"):
            self.env.pop(name, None)
        self.env["RIG_CONF"] = str(self.sysroot / "etc" / "rig.conf")
        self.env["RIG_LIB"] = str(self.lib)
        self.env["RIG_BIN"] = str(self.bin)
        self.env["STACKS_DIR"] = str(self.sysroot / "opt" / "stacks")
        self.env["PATH"] = os.pathsep.join([str(self.stubbin), self.env.get("PATH", "")])

    @property
    def lib(self):
        return self.sysroot / "usr" / "local" / "lib"

    @property
    def bin(self):
        return self.sysroot / "usr" / "local" / "bin"

    @property
    def conf(self):
        return self.sysroot / "etc" / "rig.conf"

    def _stub(self, name, body):
        path = self.stubbin / name
        path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    def _run(self, argv, env=None, timeout=300):
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                              cwd=str(self.projects), env=env or self.env)

    def bootstrap(self):
        """`bootstrap.sh --apply`, the first thing a fresh host runs."""
        return self._run(["bash", str(self.projects / KIT / "bootstrap.sh"),
                          "--apply", "--root", str(self.projects)])

    def provision(self, **extra_env):
        """`oh-provision`, dry run, from the copy bootstrap installed - the way a host runs it."""
        env = dict(self.env)
        env.update({k: str(v) for k, v in extra_env.items()})
        return self._run(["bash", str(self.bin / "oh-provision")], env=env)

    def tree(self):
        """Every path under the system root, for "the refusal changed nothing"."""
        return sorted(str(p) for p in self.sysroot.rglob("*"))


def test_bootstrap_lays_the_chain_the_config_is_read_through(tmp_path):
    host = CleanHost(tmp_path)
    boot = host.bootstrap()
    assert boot.returncode == 0, boot.stdout + boot.stderr

    # The chain is the one this release installs: the mirror's parser and the pinned Core's two
    # helpers, byte for byte - not a copy a test wrote, and not the host's own install.
    assert (host.lib / "rigconf.py").read_bytes() == open(RIGCONF_SRC, "rb").read()
    assert (host.lib / "envfile.py").read_bytes() == open(os.path.join(CORE_LIB, "envfile.py"), "rb").read()
    assert (host.lib / "filestore.py").read_bytes() == open(os.path.join(CORE_LIB, "filestore.py"), "rb").read()
    # ... and it is laid before bootstrap hands over, which is the ordering the P1 was about.
    assert boot.stdout.index("envfile.py -> ") < boot.stdout.index("== 3. Next"), boot.stdout

    # The config the installer wrote names this mirror...
    conf = host.conf.read_text(encoding="utf-8")
    assert "PROJECTS_ROOT=%s\n" % host.projects in conf, conf

    # ... and the deployment's dry run reads it through the chain bootstrap laid: the mirror it finds
    # is the one the config names, so neither PROJECTS_ROOT nor KIT_DIR came out empty.
    run = host.provision()
    out = run.stdout + run.stderr
    assert run.returncode == 0, out
    assert "Traceback" not in out and "ModuleNotFoundError" not in out, out
    assert "no rigconf.py, envfile.py and filestore.py" not in out, out
    assert MIRROR_FOUND.search(out), out


def test_the_second_bootstrap_changes_nothing_the_chain_needs(tmp_path):
    """`bootstrap.sh` is run twice on every host that re-runs it: the chain is replaced only when it
    differs from the Core's, and says so either way."""
    host = CleanHost(tmp_path)
    assert host.bootstrap().returncode == 0
    again = host.bootstrap()
    assert again.returncode == 0, again.stdout + again.stderr
    assert "envfile.py is already here and unchanged" in again.stdout, again.stdout
    assert "filestore.py is already here and unchanged" in again.stdout, again.stdout


def test_with_no_chain_anywhere_it_refuses_before_it_changes_anything(tmp_path):
    """The half-installed host the P1 described: no parser chain in the library and a mirror whose
    Core half has no helper. One sentence and exit 1, and the system root is exactly as it was."""
    host = CleanHost(tmp_path)
    assert host.bootstrap().returncode == 0
    for name in CHAIN:
        os.remove(str(host.lib / name))

    other = host.work / "other-kit"
    (other / "devtools-stacks" / "host-scripts").mkdir(parents=True)
    (other / "core" / "lib").mkdir(parents=True)
    shutil.copy(RIGCONF_SRC, str(other / "devtools-stacks" / "host-scripts" / "rigconf.py"))
    before = host.tree()

    run = host.provision(MIRROR=str(other / "devtools-stacks"))
    out = run.stdout + run.stderr
    assert run.returncode == 1, out
    assert "no rigconf.py, envfile.py and filestore.py to read the install config with" in out, out
    assert "run bootstrap.sh from the mirror checkout" in out, out
    # At the head, not after it had already tried to prepare a parser and failed there instead: the
    # prepared-parser block would also refuse (with different words, further down), so the absence of
    # its sentence and of any step is what says this run stopped before it did anything at all. Both
    # together are what make the rc above mean "refused here", not "died somewhere later".
    assert "could not lay envfile.py and filestore.py beside rigconf.py" not in out, out
    assert "-- " not in out, "a step ran before the refusal:\n%s" % out
    assert host.tree() == before, "the refusal wrote something: %s" % (set(host.tree()) - set(before))