#!/usr/bin/env python3
"""Take `192.168.1.232` — this rig's own address — out of the four places a process still reads it.

Measured for `rig-host-29-a-fresh-rig-inherits-this-rigs-addresses.md`. Unlike the application host,
every one of these names *the machine the file is on*, which is the one address a host can always work
out for itself. So none of them needs a variable an owner has to fill in, and none of them needs a
default at all.

    proxy/dynamic.yml:55          - url: http://192.168.1.232:7575     homarr
    proxy/dynamic.yml:59          - url: http://192.168.1.232:8443     code-server
    playwright-mcp/compose.yaml:19  --allowed-hosts 192.168.1.232:8931,devtools.local:8931,localhost:8931
    host-scripts/oh-verify-infra:14  MCP=${SK_MCP_URL:-http://192.168.1.232:8933/mcp}

Three different mechanisms, because the three files are read by three different things:

**traefik** parses `dynamic.yml` itself and does no environment substitution, so the address cannot
come from `.env` the way `parameterise-compose.py` moved the others. It does not have to: both backends
are containers publishing a port on traefik's *own* host, and docker already has a name for that —
`host.docker.internal`, mapped by `extra_hosts: host.docker.internal:host-gateway` in the proxy's
compose file. The address is then resolved by the docker daemon on whichever host this is, at container
start, with nothing written down. Checked live on 109 (docker 29.7.2) before and after.

**playwright-mcp** is a compose `command:`, which *is* interpolated, so this one is the ordinary case
`parameterise-compose.py` established: a `${PLAYWRIGHT_ALLOWED_HOSTS}` with `localhost:8931` as the
in-file default, and `rig-stack-env` filling the real value into the stack's `.env` from `hostname -I`
and `hostname` — the same derivation it already uses for `OH_BASE_URL`. A row was added there rather
than a second mechanism invented. `--allowed-hosts` is a Host-header allow list: an entry that names
another rig lets nothing through and protects nothing, which is why the literal was harmless *and*
useless.

**oh-verify-infra** runs on the host that publishes 8933. `localhost` is that host, needs no derivation
at all, and is exactly what the `NTFY` line two rows down already does. The fallback was described in
its own comment as effectively dead code — but "effectively" is how a fresh rig ends up curling this
rig's MCP and reporting it healthy.

Idempotent: every edit is skipped when its replacement is already there. Each changed file gets a
`.bak-this-host-not-that-one` beside it, is re-validated before install (`yaml.safe_load` for the two
compose/dynamic files, `ast.parse` for `rig-stack-env`, `bash -n` for `oh-verify-infra`) and replaced
through `os.replace` after an `fsync`. Nothing here reads or prints a `.env`.

    python3 rig/.a-fresh-rig-names-its-own-host.py [repo-root]
"""
import ast
import io
import os
import subprocess
import sys

import yaml

SLUG = "this-host-not-that-one"
ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else
                       os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
DS = os.path.join(ROOT, "devtools-stacks")

# ------------------------------------------------------------------------------------- proxy/dynamic.yml

DYN_OLD = """    homarr:
      loadBalancer:
        servers:
        - url: http://192.168.1.232:7575
    code-server:
      loadBalancer:
        servers:
        - url: http://192.168.1.232:8443"""
# `host.docker.internal` is mapped to this host by the `extra_hosts` line added to compose.yaml below.
# Both services publish their port on the host, so the docker bridge gateway reaches them on any rig.
DYN_NEW = """    # Both of these are containers publishing a port on traefik's own host. `host.docker.internal`
    # is mapped to that host by `extra_hosts` in this stack's compose.yaml, so the address is resolved
    # by the local docker daemon at start rather than written down here - traefik's file provider does
    # no environment substitution, and a literal here is one a fresh rig inherits (rig-host-29).
    homarr:
      loadBalancer:
        servers:
        - url: http://host.docker.internal:7575
    code-server:
      loadBalancer:
        servers:
        - url: http://host.docker.internal:8443"""

PROXY_COMPOSE_OLD = """    volumes:
    - ./dynamic.yml:/etc/traefik/dynamic.yml:ro
    - ./certs:/etc/traefik/certs:ro"""
PROXY_COMPOSE_NEW = """    # What `dynamic.yml` calls its two host-published backends by. traefik's file provider does no
    # environment substitution, so this is where the rig's own address enters - resolved by the local
    # docker daemon, never carried from another rig (rig-host-29).
    extra_hosts:
    - "host.docker.internal:host-gateway"
    volumes:
    - ./dynamic.yml:/etc/traefik/dynamic.yml:ro
    - ./certs:/etc/traefik/certs:ro"""

# ------------------------------------------------------------------------- playwright-mcp/compose.yaml

PW_OLD = ('"--isolated", "--allowed-hosts", '
          '"192.168.1.232:8931,devtools.local:8931,localhost:8931"]')
PW_NEW = ('"--isolated", "--allowed-hosts", '
          '"${PLAYWRIGHT_ALLOWED_HOSTS:-localhost:8931}"]')

PW_NOTE_ANCHOR = """    # HTTP transport so it works from the OpenHands GUI container, which has
    # no node/npx to run an stdio MCP server itself."""
PW_NOTE_NEW = """    # HTTP transport so it works from the OpenHands GUI container, which has
    # no node/npx to run an stdio MCP server itself.
    # `--allowed-hosts` is a Host-header allow list, so it has to name *this* rig: it used to name
    # 192.168.1.232 and devtools.local, which on any other host allows nothing and protects nothing.
    # `rig-stack-env` fills PLAYWRIGHT_ALLOWED_HOSTS in this stack's .env from `hostname -I` and
    # `hostname`; the in-file default is loopback, which is true everywhere (rig-host-29)."""

# ------------------------------------------------------------------------------------ oh-verify-infra

VERIFY_OLD = "MCP=${SK_MCP_URL:-http://192.168.1.232:8933/mcp}"
VERIFY_NEW = ("# This script runs on the host that publishes 8933, so loopback is the derivation - the same\n"
              "# answer the NTFY line below already gives, and not an address any other rig can inherit.\n"
              "MCP=${SK_MCP_URL:-http://localhost:8933/mcp}")

# -------------------------------------------------------------------------------------- rig-stack-env

ENV_PORT_OLD = """LEGACY_OH_PORT = 3000          # openhands-serve.service, the legacy server the bridge can also drive
BRIDGE_HOOK_PORT = 8099        # oh-telegram's webhook listener (docker-internal; nothing publishes it)"""
ENV_PORT_NEW = """LEGACY_OH_PORT = 3000          # openhands-serve.service, the legacy server the bridge can also drive
BRIDGE_HOOK_PORT = 8099        # oh-telegram's webhook listener (docker-internal; nothing publishes it)
PLAYWRIGHT_PORT = 8931         # playwright-mcp's published port, and the one its allow list is keyed on"""

ENV_ROW_OLD = """        ("serverkit-mcp", "SERVERKIT_BASE_URL", "declare", "", "yours: the application host's API"),"""
ENV_ROW_NEW = """        ("playwright-mcp", "PLAYWRIGHT_ALLOWED_HOSTS", "fill", allowed_hosts(addr),
         "this host's own address and name - a Host-header allow list naming another rig allows nothing"),

        ("serverkit-mcp", "SERVERKIT_BASE_URL", "declare", "", "yours: the application host's API"),"""

ENV_FUNC_ANCHOR = """def env_read(path):"""
ENV_FUNC_NEW = '''def allowed_hosts(addr):
    """`--allowed-hosts` for playwright-mcp: every name this host answers to, on its published port.

    The container refuses a request whose Host header is not in this list, so the list has to be about
    *this* machine. It used to be `192.168.1.232:8931,devtools.local:8931,localhost:8931` in the compose
    file itself - one rig's address and one rig's mDNS name, allowing nothing anywhere else
    (rig-host-29). Loopback is always in it; the address and the `.local` name are added when this host
    can say what they are.
    """
    names = []
    if addr:
        names.append(addr)
    short = (socket.gethostname() or "").split(".")[0]
    if short:
        names.append(short + ".local")
    names.append("localhost")
    return ",".join("%s:%d" % (name, PLAYWRIGHT_PORT) for name in names)


def env_read(path):'''

EDITS = [
    (os.path.join(DS, "proxy", "dynamic.yml"), "yaml", [(DYN_OLD, DYN_NEW)]),
    (os.path.join(DS, "proxy", "compose.yaml"), "yaml", [(PROXY_COMPOSE_OLD, PROXY_COMPOSE_NEW)]),
    (os.path.join(DS, "playwright-mcp", "compose.yaml"), "yaml",
     [(PW_NOTE_ANCHOR, PW_NOTE_NEW), (PW_OLD, PW_NEW)]),
    (os.path.join(DS, "host-scripts", "oh-verify-infra"), "bash", [(VERIFY_OLD, VERIFY_NEW)]),
    (os.path.join(DS, "host-scripts", "rig-stack-env"), "python",
     [(ENV_PORT_OLD, ENV_PORT_NEW), (ENV_FUNC_ANCHOR, ENV_FUNC_NEW), (ENV_ROW_OLD, ENV_ROW_NEW)]),
]


def validate(kind, path, text):
    """Raise if the result is not a file of the kind it claims to be. Nothing is installed unchecked."""
    if kind == "yaml":
        yaml.safe_load(text)
    elif kind == "python":
        ast.parse(text, filename=path)
    elif kind == "bash":
        done = subprocess.run(["bash", "-n"], input=text.encode(), stderr=subprocess.PIPE)
        if done.returncode:
            raise SyntaxError(done.stderr.decode()[:200])


def write(path, kind, text):
    validate(kind, path, text)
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
    for path, kind, pairs in EDITS:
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
            write(path, kind, text)
        except (SyntaxError, yaml.YAMLError) as error:
            print("  [!!] %s: the result does not validate (%s) -- nothing written"
                  % (name, str(error)[:140]))
            rc = 1
            continue
        for head in done:
            print("  [->] %s: %s" % (name, head))
    return rc


if __name__ == "__main__":
    sys.exit(main())
