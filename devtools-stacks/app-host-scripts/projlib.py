"""projlib - what rig-projects and its two parts (projaccess, projbackup) share on the app host: one command runner, the credential store, the
state folder (design 2026-10-25 project sources and sync, 3.5 and 4.1). Standard library only.

A secret lives in `/etc/credstore.encrypted/<name>`, sealed with the host key by `systemd-creds` (a copy of the folder alone opens nothing; the
host key `/var/lib/systemd/credential.secret` and the folder are both in the app host's backup, `rig-backup.d/projects-secrets.toml`). It comes in
on stdin and goes out on stdout, never in an argument, a log line or a file outside the store; `/run/` copies made for one run are removed after it.
"""
import json
import os
import subprocess

STATE = os.environ.get("RIG_PROJECTS_STATE", "/var/lib/rig/projsync")
CREDSTORE = os.environ.get("RIG_CREDSTORE", "/etc/credstore.encrypted")
HOST_KEY = "/var/lib/systemd/credential.secret"


def run(argv, stdin=None, timeout=120, env=None):
    """(rc, stdout, stderr) of a command; a missing program or a timeout is rc 127 / 124 with the reason, never an exception."""
    try:
        done = subprocess.run(argv, input=stdin, capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError as error:
        return 127, "", str(error)
    except subprocess.TimeoutExpired:
        return 124, "", "timed out after %d s" % timeout
    return done.returncode, (done.stdout or "").strip(), (done.stderr or "").strip()


def write_atomic(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.tmp-%d" % (path, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            value = json.load(fh)
        return value if isinstance(value, dict) else (default if default is not None else {})
    except (OSError, ValueError):
        return default if default is not None else {}


def state_path(name):
    return os.path.join(STATE, name)


def read_state(name):
    return read_json(state_path(name))


def write_state(name, value):
    write_atomic(state_path(name), json.dumps(value, indent=1, sort_keys=True) + "\n", 0o644)


# ---------------------------------------------------------------------------------------------------- the credential store

def cred_path(name):
    return os.path.join(CREDSTORE, name)


def cred_has(name):
    return os.path.isfile(cred_path(name))


def cred_put(name, value, runner=run):
    """Seal `value` under `name` (stdin to systemd-creds). "" when stored, else why not (never the value)."""
    os.makedirs(CREDSTORE, mode=0o700, exist_ok=True)
    if not os.path.exists(HOST_KEY):
        runner(["systemd-creds", "setup"])
    tmp = cred_path(name) + ".new"
    rc, _out, err = runner(["systemd-creds", "encrypt", "--with-key=host", "--name=" + name, "-", tmp], stdin=value)
    if rc != 0:
        return "systemd-creds encrypt: %s" % err[:200]
    os.chmod(tmp, 0o600)
    os.replace(tmp, cred_path(name))
    return ""


def cred_get(name, runner=run):
    """The value sealed under `name`, or None."""
    if not cred_has(name):
        return None
    rc, out, _err = runner(["systemd-creds", "decrypt", "--name=" + name, cred_path(name), "-"])
    return out if rc == 0 else None


def cred_drop(name):
    try:
        os.remove(cred_path(name))
    except OSError:
        pass
