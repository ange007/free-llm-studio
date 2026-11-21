#!/usr/bin/env python3
"""Take `192.168.1.247` — this rig's application host — out of the five places a process reads it.

Measured for `rig-host-29-a-fresh-rig-inherits-this-rigs-addresses.md`, on throwaway LXCs built from
this rig's own `pct create` recipe. Five of the twelve remaining literal addresses name the application
host, and every one of them is a *fallback*: the variable is declared for the owner to fill in, and
when it is empty or absent the code quietly substitutes this rig's VM 105.

    serverkit-mcp/server.py:7     BASE_URL  = os.environ.get("SERVERKIT_BASE_URL", "http://192.168.1.247:8081/api/v1")
    serverkit-mcp/server.py:138   SSH_HOST  = os.environ.get("SK_SSH_HOST", "192.168.1.247")
    serverkit-mcp/sk_tools.py:12  SSH_HOST  = os.environ.get("SK_SSH_HOST", "192.168.1.247")
    host-scripts/review-server    APP_HOST  = os.environ.get("APP_HOST", "192.168.1.247")
    host-scripts/review-server    row["url"] = "http://192.168.1.247:%s" % port

The first three are the worst of the twelve, and not because of the address. `_login()` posts
`SERVERKIT_EMAIL` and `SERVERKIT_PASSWORD` to `BASE_URL`, and `_remote()` opens an ssh session to
`root@SSH_HOST` with `id_sk`. A fresh rig whose owner has not filled the `.env` in does not fail — it
sends this rig's neighbour somebody else's credentials, and dials a host it was never authorised on.
`rig-stack-env` already declares all four names (`SERVERKIT_BASE_URL`, `SERVERKIT_EMAIL`,
`SERVERKIT_PASSWORD`, `SK_SSH_HOST`) in that stack's own 0600 `.env` as "yours" — so the answer is not
a better default, it is no default and a message naming the variable.

Not derivable from this host, unlike the rest of the twelve: the application host is *another machine*,
so `hostname -I` cannot answer it. That is the same reason `bootstrap.sh`'s `rig_conf_stanza()` writes
`APPHOST` from what the host already holds or not at all (`28e1daa`), and the same shape
`oh-verify-infra` now uses — skip the check, name the variable, never guess.

`review-server` reads `APPHOST` through `rigconf` for exactly that reason: it is the name this rig's own
`/etc/rig.conf` records the value under, and `review-server.service` already carries
`EnvironmentFile=-/etc/rig.conf`. Its older `APP_HOST` environment name still wins when set, so a host
that was configured by hand keeps working.

Idempotent: each edit is skipped when its replacement is already present. Every changed file gets a
`.bak-app-host-not-ours` beside it, is re-parsed (`ast.parse` for the two Python modules, `compile` for
`review-server`, which is Python with no extension) and only then replaced through `os.replace` after an
`fsync`. No value from any `.env` is read or printed.

    python3 rig/.a-fresh-rig-never-dials-this-rigs-app-host.py [repo-root]
"""
import ast
import io
import os
import sys

SLUG = "app-host-not-ours"
ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else
                       os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

SK = os.path.join(ROOT, "devtools-stacks", "serverkit-mcp")
HS = os.path.join(ROOT, "devtools-stacks", "host-scripts")

# ---------------------------------------------------------------------------- the edits, as literals
#
# (path, [(old, new), ...]) — `old` must appear exactly once, and `new` must not appear at all, or the
# file is left alone and said to be already patched. No regular expressions: these are five known lines.

BASE_URL_OLD = 'BASE_URL = os.environ.get("SERVERKIT_BASE_URL", "http://192.168.1.247:8081/api/v1")'
BASE_URL_NEW = (
    '# The application host\'s ServerKit API. No literal fallback, and this one is not a style point:\n'
    '# `_login()` below posts SERVERKIT_EMAIL and SERVERKIT_PASSWORD to whatever this names. A fresh rig\n'
    '# that inherited another rig\'s address here would send that rig\'s owner its credentials, silently.\n'
    '# `rig-stack-env` declares the name in /opt/stacks/serverkit-mcp/.env for the owner to fill in\n'
    '# (rig-host-29).\n'
    'BASE_URL = os.environ.get("SERVERKIT_BASE_URL", "")')

LOGIN_OLD = '''def _login():
    r = requests.post('''
LOGIN_NEW = '''def _login():
    if not BASE_URL:
        raise RuntimeError(
            "SERVERKIT_BASE_URL is not set: name this rig's ServerKit API in "
            "/opt/stacks/serverkit-mcp/.env. Refusing to guess — the guess would be another "
            "rig's application host, and this call carries a password.")
    r = requests.post('''

SSH_HOST_OLD = 'SSH_HOST = os.environ.get("SK_SSH_HOST", "192.168.1.247")'
SSH_HOST_NEW = (
    '# No literal fallback: this is the host `id_sk` is authorised on, and the id_sk of a rig that never\n'
    '# named one is not authorised anywhere. `rig-stack-env` declares SK_SSH_HOST in this stack\'s own\n'
    '# .env as the owner\'s to supply; empty is an answer, and `_remote` below says which name to set\n'
    '# rather than dialling somebody else\'s machine (rig-host-29).\n'
    'SSH_HOST = os.environ.get("SK_SSH_HOST", "")')

NO_HOST = ('SK_SSH_HOST is not set: name this rig\'s application host in '
           '/opt/stacks/serverkit-mcp/.env (the host id_sk is authorised on). '
           'Refusing to dial another rig\'s machine.')

TOOLS_REMOTE_OLD = '''def _remote(verb: str, app: str, arg: str = "") -> dict:
    import subprocess

    command = " ".join(x for x in (verb, app, arg) if x)'''
TOOLS_REMOTE_NEW = '''def _remote(verb: str, app: str, arg: str = "") -> dict:
    import subprocess

    if not SSH_HOST:
        return {"app": app, "command": "", "exit_code": None,
                "error": "%s", "output": ""}

    command = " ".join(x for x in (verb, app, arg) if x)''' % NO_HOST

SERVER_REMOTE_OLD = '''    # A long build or a full e2e run can outlast the default; a caller may ask for more, within reason.
    budget = 960 if not timeout else min(max(int(timeout), 60), 1800)'''
SERVER_REMOTE_NEW = '''    if not SSH_HOST:
        return {"app": app, "command": "", "exit_code": None,
                "error": "%s", "output": ""}

    # A long build or a full e2e run can outlast the default; a caller may ask for more, within reason.
    budget = 960 if not timeout else min(max(int(timeout), 60), 1800)''' % NO_HOST

PANEL_HOST_OLD = '''# The application host, for the address that works where mDNS does not.
APP_HOST = os.environ.get("APP_HOST", "192.168.1.247")'''
PANEL_HOST_NEW = '''# The application host, for the address that works where mDNS does not. `APPHOST` is the name
# `bootstrap.sh`'s rig.conf stanza writes it under and `oh-verify-infra` reads it by; `APP_HOST` is this
# unit's older environment name and still wins when it is set. No literal third choice: a rig that has
# named no application host shows the `.now` name alone rather than a link into another rig's machine
# (rig-host-29).
APP_HOST = os.environ.get("APP_HOST", "") or rigconf.get("APPHOST", "")'''

PANEL_URL_OLD = '''            row["url"] = ("http://192.168.1.247:%s" % port) if port else ("http://%s.now" % name)
            row["url_alt"] = ("http://%s.now" % name) if port else ""'''
PANEL_URL_NEW = '''            row["url"] = (("http://%s:%s" % (APP_HOST, port)) if (port and APP_HOST)
                          else ("http://%s.now" % name))
            row["url_alt"] = ("http://%s.now" % name) if (port and APP_HOST) else ""'''

PANEL_ALT_OLD = '''            row["url_alt"] = ("http://%s:%s" % (APP_HOST, port)) if port else row.get("url_alt") or ""'''
PANEL_ALT_NEW = '''            row["url_alt"] = (("http://%s:%s" % (APP_HOST, port)) if (port and APP_HOST)
                              else row.get("url_alt") or "")'''

EDITS = [
    (os.path.join(SK, "server.py"), [
        (BASE_URL_OLD, BASE_URL_NEW),
        (LOGIN_OLD, LOGIN_NEW),
        (SSH_HOST_OLD, SSH_HOST_NEW),
        (SERVER_REMOTE_OLD, SERVER_REMOTE_NEW),
    ]),
    (os.path.join(SK, "sk_tools.py"), [
        (SSH_HOST_OLD, SSH_HOST_NEW),
        (TOOLS_REMOTE_OLD, TOOLS_REMOTE_NEW),
    ]),
    (os.path.join(HS, "review-server"), [
        (PANEL_HOST_OLD, PANEL_HOST_NEW),
        (PANEL_URL_OLD, PANEL_URL_NEW),
        (PANEL_ALT_OLD, PANEL_ALT_NEW),
    ]),
]


def write(path, text):
    """Parse first, then replace atomically, keeping the old bytes beside the file."""
    ast.parse(text, filename=path)                       # `review-server` is Python without a suffix
    old = io.open(path, encoding="utf-8").read()
    io.open(path + ".bak-" + SLUG, "w", encoding="utf-8", newline="").write(old)
    tmp = path + ".tmp-" + SLUG
    mode = os.stat(path).st_mode & 0o777
    with io.open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def main():
    rc = 0
    for path, pairs in EDITS:
        if not os.path.exists(path):
            print("  [!!] %s: not here" % path)
            rc = 1
            continue
        text = io.open(path, encoding="utf-8").read()
        before = text
        done, already, broken = [], [], []
        for old, new in pairs:
            head = old.strip().splitlines()[0][:56]
            if new in text:
                already.append(head)
                continue
            if text.count(old) != 1:
                broken.append("%s (found %d times, need exactly 1)" % (head, text.count(old)))
                continue
            text = text.replace(old, new, 1)
            done.append(head)
        name = os.path.relpath(path, ROOT)
        for head in already:
            print("  [ok] %s: already patched -- %s" % (name, head))
        for why in broken:
            print("  [!!] %s: cannot patch -- %s" % (name, why))
            rc = 1
        if text == before:
            continue
        try:
            write(path, text)
        except SyntaxError as error:
            print("  [!!] %s: the result does not parse (%s) -- nothing written" % (name, error))
            rc = 1
            continue
        for head in done:
            print("  [->] %s: %s" % (name, head))
    return rc


if __name__ == "__main__":
    sys.exit(main())
