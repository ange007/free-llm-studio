"""Secret files are narrow (rig-host-2026-10-05-secret-files-are-world-readable-on-109-and-105) and the units that were in no repo are.

Three rules, each with its proof:
  - shared-perms-guard takes the `other` bits off a project `.env` and gives its group read instead, leaves a `.env` that is not open to
    others and every non-`.env` file alone, and never widens anything in `--secrets` mode;
  - rig-backup names a secret-class file open to other users (by credential-looking name), and nothing else;
  - every timer oh-provision says the live devtools host owes has a unit file in the repo, and every /usr/local/bin script a repo unit runs
    has a file under host-scripts/ (the drill of 2026-10-05 found eleven units and ten scripts missing).
"""
import grp
import os
import re
import subprocess
import sys

import pytest

import conftest

HOST_SCRIPTS = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "host-scripts")
SYSTEMD = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "systemd")
GUARD = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "app-host-scripts", "shared-perms-guard")
posix = pytest.mark.skipif(sys.platform == "win32", reason="POSIX permission bits only")


def _mode(path):
    return os.lstat(str(path)).st_mode & 0o7777


def _run_guard(tmp_path, root, *flags):
    conf = tmp_path / "guard.conf"
    conf.write_text("%s\nsecret-group = %s\n" % (root, grp.getgrgid(os.getgid()).gr_name), encoding="utf-8")
    source = open(GUARD, encoding="utf-8").read()
    patched = source.replace('CONF = "/etc/shared-perms-guard.conf"', "CONF = %r" % str(conf)) \
                    .replace('STAMP = "/var/lib/shared-perms-guard.stamp"', "STAMP = %r" % str(tmp_path / "stamp"))
    assert patched != source
    script = tmp_path / "guard-patched.py"
    script.write_text(patched, encoding="utf-8")
    env = dict(os.environ, SLOTENV_LIB=conftest.host_lib(tmp_path))     # the app host's /usr/local/lib, from this checkout
    got = subprocess.run([sys.executable, str(script)] + list(flags), capture_output=True, text=True, timeout=60, env=env)
    assert got.returncode == 0, got.stderr
    return got


@posix
def test_guard_narrows_an_open_env_and_leaves_the_rest(tmp_path):
    proj = tmp_path / "vicus"
    (proj / "app").mkdir(parents=True)
    open_env, closed_env, example = proj / ".env", proj / ".env.testing", proj / ".env.example"
    other = proj / "app" / "notes.txt"
    for f, mode in ((open_env, 0o647), (closed_env, 0o600), (example, 0o644), (other, 0o600)):
        f.write_text("x\n")
        f.chmod(mode)
    got = _run_guard(tmp_path, proj, "--secrets")
    assert _mode(open_env) == 0o640                      # other bits gone, group read added, owner untouched
    assert _mode(closed_env) == 0o600                    # not open to others: the owner's choice
    assert _mode(example) == 0o644
    assert _mode(other) == 0o600                         # --secrets widens nothing
    assert not (tmp_path / "stamp").exists()             # and does not move the stamp the ordinary pass uses
    assert "(секрет" in got.stdout


@posix
def test_guard_dry_run_changes_nothing(tmp_path):
    proj = tmp_path / "kontrl"
    proj.mkdir()
    env = proj / ".env"
    env.write_text("x\n")
    env.chmod(0o757)
    got = _run_guard(tmp_path, proj, "--secrets", "--dry-run")
    assert _mode(env) == 0o757
    assert "0o757 -> 0o640" in got.stdout                # other and execute bits gone, group reads


@posix
def test_guard_narrows_every_secret_shape_and_its_trash_copies(tmp_path):
    """design 2026-10-25 3.5 / rig-host-2026-10-25-secret-shaped-files-in-project-trees-are-world-readable: the passport keys (0777 on VM 105),
    a `*.env` of the rig's mirror, a secret copy in MEGA's trash; an example and an ssh public key stay as they are, the trash is never widened."""
    proj = tmp_path / "kontrl"
    (proj / "storage").mkdir(parents=True)
    (proj / ".debris" / "2026-10-18").mkdir(parents=True)
    cases = {"storage/oauth-private.key": (0o777, 0o640), "storage/oauth-public.key": (0o777, 0o640), "app-server.env": (0o644, 0o640),
             ".debris/2026-10-18/hooks.env": (0o644, 0o640), ".debris/2026-10-18/notes.txt": (0o600, 0o600),
             ".env.example": (0o646, 0o646), "id_sk.pub": (0o644, 0o644), "keys.md": (0o644, 0o640)}
    for rel, (mode, _want) in cases.items():
        (proj / rel).write_text("x\n")
        (proj / rel).chmod(mode)
    _run_guard(tmp_path, proj)
    assert {rel: _mode(proj / rel) for rel in cases} == {rel: want for rel, (_mode_was, want) in cases.items()}


@posix
def test_guard_ordinary_pass_still_skips_credential_names_but_narrows_env(tmp_path):
    proj = tmp_path / "p"
    proj.mkdir()
    keys, env, plain = proj / "keys.md", proj / ".env", proj / "readme.txt"
    for f, mode in ((keys, 0o600), (env, 0o644), (plain, 0o600)):
        f.write_text("x\n")
        f.chmod(mode)
    _run_guard(tmp_path, proj)
    assert _mode(keys) == 0o600                          # never widened
    assert _mode(env) == 0o640
    assert _mode(plain) & 0o004                          # the guard's own job is unchanged


@posix
def test_rig_backup_names_open_secret_files_only(tmp_path):
    rb = conftest._load_module_from_path(os.path.join(HOST_SCRIPTS, "rig-backup"), "rig_backup",
                                         {"RIG_BACKUP_CONFIG": str(tmp_path / "config.toml")})
    cases = {".env": 0o644, ".env.testing": 0o600, ".env.example": 0o644, "id_sk": 0o600, "id_sk.pub": 0o644,
             "bridge-hook-token": 0o644, "panel.crt": 0o644, "compose.yaml": 0o644, "session": 0o640, "api-keys.txt": 0o604}
    files = []
    for name, mode in cases.items():
        p = tmp_path / name
        p.write_text("x\n")
        p.chmod(mode)
        files.append(str(p))
    got = {os.path.basename(path): mode for path, mode in rb.loose_secrets(files)}
    assert got == {".env": 0o644, "bridge-hook-token": 0o644, "api-keys.txt": 0o604}


def _owed_timers():
    text = open(os.path.join(HOST_SCRIPTS, "oh-provision"), encoding="utf-8").read()
    return re.search(r'OWED_TIMERS="([^"]*)"', text).group(1).split()


def _unit_file(name):
    """A unit is in systemd/, or beside its script in host-scripts/ (several are)."""
    return any(os.path.isfile(os.path.join(d, name)) for d in (SYSTEMD, HOST_SCRIPTS))


def test_every_timer_the_installer_owes_has_its_unit_in_the_repo():
    missing = [t for t in _owed_timers() if not _unit_file(t + ".timer")]
    assert not missing, "no unit file for: %s" % missing


# The units the 2026-10-05 drill found only on the live host; each runs a script from /usr/local/bin (or in the bridge container).
DRILL_UNITS = ("container-limits", "conv-retire", "goal-watch", "mcp-health", "oh-context-meter", "oh-skills-sync", "project-map",
               "project-notes", "rig-mirror-drift", "rig-overseer", "state-backup")


def test_every_script_a_drill_unit_runs_from_usr_local_bin_is_in_the_repo():
    missing = []
    for name in DRILL_UNITS:
        text = open(os.path.join(SYSTEMD, name + ".service"), encoding="utf-8").read()
        for script in re.findall(r"/usr/local/bin/([\w.-]+)", text):
            if not os.path.isfile(os.path.join(HOST_SCRIPTS, script)):
                missing.append("%s runs /usr/local/bin/%s" % (name, script))
    assert not missing, missing
