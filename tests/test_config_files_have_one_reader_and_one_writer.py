"""Step 8 of the one-entry-one-exit task: `/etc/rig.conf` and every `.env` go through `rigconf` / `envfile`.

Measured before: rigconf read first-match-wins and bash `source` last-match-wins; the panel wrote a value with spaces
that broke every script sourcing the file; about 40 parsers disagreed on quotes; `.env` and `panel-token` were written
and only then chmod-ed. These pin the replacement: what the writer writes, bash reads back as the same string.
"""
import os
import re
import shutil
import stat
import subprocess

import pytest

import conftest  # (puts host-scripts on sys.path)
import envfile
import rigconf

AWKWARD = ["plain", "a b", "it's", 'say "hi"', "a#b", "x $HOME `id` $(id)", "trailing\\", "tab\there", "a  #  b", "=eq=", ""]

needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="no bash")


def _bash_value(path, name):
    out = subprocess.run(["bash", "-c", '. "$1"; printf %s "${!2}"', "_", str(path), name],
                         capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    return out.stdout


@pytest.fixture
def conf(tmp_path, monkeypatch):
    path = tmp_path / "rig.conf"
    path.write_text("# the rig\nPROJECTS_ROOT=/mnt/x   # where\nexport KIT_DIR=free-llm-studio\n")
    monkeypatch.setattr(rigconf, "CONF", str(path))
    for name in ["PROJECTS_ROOT", "KIT_DIR"] + ["V%d" % i for i in range(len(AWKWARD))]:
        monkeypatch.delenv(name, raising=False)
    return path


def test_rigconf_round_trips_awkward_values(conf):
    values = {"V%d" % i: value for i, value in enumerate(AWKWARD)}
    assert rigconf.set_values(values) == ""
    for name, value in values.items():
        assert rigconf.get(name) == value, name
    assert rigconf.get("PROJECTS_ROOT") == "/mnt/x"                 # untouched lines still read
    assert rigconf.get("KIT_DIR") == "free-llm-studio"
    assert "# the rig" in conf.read_text()                          # and are still there, comment and all


@needs_bash
def test_sourcing_the_file_gives_what_rigconf_gives(conf):
    values = {"V%d" % i: value for i, value in enumerate(AWKWARD)}
    assert rigconf.set_values(values) == ""
    for name in list(values) + ["PROJECTS_ROOT", "KIT_DIR"]:
        assert _bash_value(conf, name) == rigconf.get(name), name


@needs_bash
def test_a_repeated_name_is_last_wins_in_both_readers_and_the_writer_refuses_it(conf):
    conf.write_text("A=first\nB=keep\nA=second\n")
    assert rigconf.get("A") == "second" == _bash_value(conf, "A")
    before = conf.read_text()
    assert "assigned more than once" in rigconf.set_values({"A": "third"})
    assert conf.read_text() == before                              # refused, not guessed at
    assert rigconf.set_values({"B": "new"}) == ""                  # another name is still fine


def test_the_environment_still_wins_and_the_fallback_still_answers(conf, monkeypatch):
    monkeypatch.setenv("PROJECTS_ROOT", "/override")
    assert rigconf.get("PROJECTS_ROOT") == "/override"
    assert rigconf.get("NOT_THERE", "fb") == "fb"


def test_a_line_break_in_a_value_is_refused(conf):
    assert "line break" in rigconf.set_values({"X": "a\nB=injected"})
    assert "injected" not in conf.read_text()


def test_one_quote_rule_for_env_files(tmp_path):
    env = tmp_path / ".env"
    env.write_text('A="dq"\nB=\'sq\'\nC=bare\nD=a b\nE=x # note\nF=\nexport G=exp\n')
    assert envfile.read(env) == {"A": "dq", "B": "sq", "C": "bare", "D": "a b", "E": "x", "F": "", "G": "exp"}
    assert envfile.set_values(env, {"A": 'it\'s "q"', "C": None, "H": "new"}) == ""
    got = envfile.read(env)
    assert got["A"] == 'it\'s "q"' and "C" not in got and got["H"] == "new" and got["B"] == "sq"


def test_the_env_file_is_private_before_any_content_is_in_it(tmp_path, monkeypatch):
    seen = []
    real_mkstemp = envfile._fs.tempfile.mkstemp

    def watching_mkstemp(*args, **kw):
        fd, name = real_mkstemp(*args, **kw)                        # the temporary file the content goes into
        info = os.fstat(fd)
        seen.append((info.st_size, stat.S_IMODE(info.st_mode)))
        return fd, name

    monkeypatch.setattr(envfile._fs.tempfile, "mkstemp", watching_mkstemp)
    old = os.umask(0o000)                                           # a lax umask must not widen a secret
    try:
        target = tmp_path / ".env"
        assert envfile.set_values(target, {"TOKEN": "s3cret"}) == ""
        assert seen == [(0, 0o600)]                                 # empty and already 0600 when created
        assert stat.S_IMODE(target.stat().st_mode) == 0o600
        token = tmp_path / "panel-token"
        token.write_text("")
        os.chmod(token, 0o644)
        envfile.write_text(token, "abc\n", 0o600)
        assert stat.S_IMODE(token.stat().st_mode) == 0o600          # an older, wider file is narrowed
        assert seen[-1] == (0, 0o600)
    finally:
        os.umask(old)
    assert sorted(os.listdir(tmp_path)) == [".env", "panel-token"]  # no temp file, no lock file left behind


def test_an_existing_file_keeps_its_owner_and_a_narrower_mode(tmp_path):
    target = tmp_path / "rig.conf"
    target.write_text("A=1\n")
    os.chmod(target, 0o640)
    assert rigconf.set_values({"A": "2"}, path=str(target)) == ""
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert target.stat().st_uid == os.getuid()
    assert (tmp_path / "rig.conf.bak-panel").read_text() == "A=1\n"


def test_a_backup_is_kept_once_or_every_time_as_asked(tmp_path):
    target = tmp_path / ".env"
    target.write_text("A=1\n")
    envfile.set_values(target, {"A": "2"}, backup=".bak-x")
    envfile.set_values(target, {"A": "3"}, backup=".bak-x")
    assert (tmp_path / ".env.bak-x").read_text() == "A=1\n"
    envfile.set_values(target, {"A": "4"}, backup=".bak-y", backup_once=False)
    envfile.set_values(target, {"A": "5"}, backup=".bak-y", backup_once=False)
    assert (tmp_path / ".env.bak-y").read_text() == "A=4\n"


# The value parsers of a KEY=value line that are left outside envfile/rigconf, each with why it may not import them. The core's own (core/**)
# are the core's (free-llm-core-2026-11-10-the-core-tools-write-through-filestore) and not counted here. Step 8 of
# rig-core-2026-10-07-every-store-gets-one-entry-and-exit-point moved room-preview-gc, project-shapes, canvas-llm-profiles, oh-model-bench and
# projects-root-watch onto envfile and deleted the dead sk-run `PROJECTS=` fallback of projects-root-watch and app-vendor-guard.
PRIVATE_ENV_PARSERS = {
    "devtools-stacks/litellm/rig-notify": (2, "a notifier: it must speak when the shared libraries are missing or broken, it reports that"),
    "devtools-stacks/litellm/rig-api": (1, "the gateway API daemon imports no shared library; its one read is the master key, to refuse it as a token"),
    "devtools-stacks/host-scripts/rig-update": (1, "the hypervisor's self-update: it must run when the libraries it replaces are broken"),
    "devtools-stacks/host-scripts/rig-backup": (1, "the backup and restore tool: it must run when /usr/local/lib is missing or broken"),
    "devtools-stacks/host-scripts/rig-hv-pull": (1, "the hypervisor's pull of the libraries themselves: it must run before they are there"),
    "devtools-stacks/host-scripts/rigguests.py": (1, "imported by rig-update and rig-backup, so it carries their self-contained rule"),
    "devtools-stacks/rig-core/rigcore/split.py": (1, "runs in the bridge container, where only rigcore is importable (envfile is a core/lib file)"),
}
_ENV_VALUE = re.compile(r"""split\("=", ?1\)\[(1|-1)\]\.strip\(\)\.strip\(""")


def test_env_values_are_parsed_by_envfile_outside_the_named_exceptions():
    found = {}
    for top in ("devtools-stacks", os.path.join("rig", "mcp")):
        for folder, dirs, names in os.walk(os.path.join(conftest.REPO_ROOT, top)):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules", ".git")]
            for name in names:
                if name.startswith(".") or ".bak" in name:
                    continue
                path = os.path.join(folder, name)
                try:
                    with open(path, encoding="utf-8") as fh:
                        n = len(_ENV_VALUE.findall(fh.read()))
                except (UnicodeDecodeError, OSError):
                    continue
                if n:
                    found[os.path.relpath(path, conftest.REPO_ROOT).replace(os.sep, "/")] = n
    want = {rel: n for rel, (n, _why) in PRIVATE_ENV_PARSERS.items()}
    assert found == want, "read a KEY=value file with envfile.get/read (or rigconf.get); a kept exception needs its why here"
