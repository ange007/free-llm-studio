#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "mcp[cli]<2",
#     "tomli; python_version < '3.11'",
#     "pyyaml",
# ]
# ///
"""rig-ops: an MCP server for the operator to configure, debug and read errors of the free-llm rig.

Two transports, one server. stdio is the operator's own process (Claude Code on the owner's Windows
PC, run by `bash run-rig-ops.sh` from .mcp.json): every tool here instead pipes a script over stdin to
a plain `ssh host bash -s` (or `... python3 -`) — the command text never passes through a second shell,
so there is nothing to quote wrong.

`--http` is the route that does not need the operator at all: a container (the opencode stack) calling
the server's own host, where the panel lives next door. That is why the same server can be the
operator's door and the server's door - and why on the machine that publishes the route the panel
tools reach the panel through this process's own loop, with the token read off that machine's disk.

Runs under WSL via `uv run --script` (stdio) or via its launcher (`bash run-rig-ops.sh --http` from
`rig-ops-mcp.service`). See rig/mcp/README.md for how it is registered in .mcp.json, what each tool
does, and how to add a log source or a deploy-parity entry without touching this file.

No host address is hardcoded below: they come from devtools-stacks/host-scripts/rig.conf (where it
has them) and rig/mcp/hosts.toml (for the rest, plus the small maps for log sources, the panel and the
serve). A second rig reusing rig-ops swaps those two files, not this one.
"""

from __future__ import annotations

import hashlib
import base64
import importlib.util
import json
import os
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional

# Git for Windows' MSYS runtime rewrites an argument like "origin/main:some/path" into a mangled
# "origin\main;some\path" (it thinks any "/"-bearing argument is a path). Harmless on Linux/WSL,
# where this actually runs; needed so `git show origin/main:<path>` behaves the same when this is
# tested from native Windows.
os.environ.setdefault("MSYS_NO_PATHCONV", "1")

try:
    import tomllib  # type: ignore[import-not-found]
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib  # type: ignore[no-redef]

from mcp.server.auth.provider import AccessToken, TokenVerifier  # the bearer check: FastMCP answers 401 itself
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP

# --------------------------------------------------------------------------------------------
# Config: rig.conf + hosts.toml, read once at import time. Nothing below this block should ever
# spell out an IP literal — add it to hosts.toml instead.
# --------------------------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]
RIGCONF_PATH = REPO_ROOT / "devtools-stacks" / "host-scripts" / "rig.conf"
HOSTS_TOML_PATH = Path(__file__).resolve().parent / "hosts.toml"

# The task-file reader/writer is one stdlib-only file of the rig core; loaded by path so this server needs no
# rigcore package init (and no PyYAML for task files). That file itself does `import rigcore.common.filestore`
# though, so the rig-core root has to be importable before it is executed - `uv run --script` puts only the
# PEP 723 dependencies on sys.path, and the registry this server is registered in (.mcp.json) sets no
# PYTHONPATH, so without this the server dies at import with ModuleNotFoundError: No module named 'rigcore'.
_RIGCORE_ROOT = REPO_ROOT / "devtools-stacks" / "rig-core"
if str(_RIGCORE_ROOT) not in sys.path:
    sys.path.insert(0, str(_RIGCORE_ROOT))
_spec = importlib.util.spec_from_file_location(
    "rigcore_taskfile", _RIGCORE_ROOT / "rigcore" / "common" / "taskfile.py")
_taskfile = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_taskfile)
from rigcore.common import filestore as _artifact_fs


def _load_rigconf(path: Path) -> dict[str, str]:
    """Parse the `KEY=VALUE` shell-ish format rig.conf uses. Quotes around a value are stripped;
    comments and blank lines are skipped. Multi-line values are not supported (rig.conf has none)."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        out[key] = val
    return out


def _load_hosts_toml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise RuntimeError(f"rig-ops: missing config {path}")
    with open(path, "rb") as f:
        return tomllib.load(f)


RIGCONF = _load_rigconf(RIGCONF_PATH)
HOSTS_CFG = _load_hosts_toml(HOSTS_TOML_PATH)


def _host_from_url(url: str) -> Optional[str]:
    m = re.match(r"^[a-zA-Z][\w+.-]*://([^/:]+)", url)
    return m.group(1) if m else None


def _resolve_address(key: str, entry: dict[str, Any]) -> str:
    """hosts.toml's own `address` is the default; a `rigconf_fallback` entry lets rig.conf override
    it for the two hosts rig.conf itself names (the gateway and the app host), so the two files
    cannot quietly disagree."""
    fallback_key = entry.get("rigconf_fallback")
    if fallback_key and fallback_key in RIGCONF and RIGCONF[fallback_key]:
        raw = RIGCONF[fallback_key]
        host = _host_from_url(raw) if "://" in raw else raw
        if host:
            return host
    return entry["address"]


HOSTS: dict[str, dict[str, Any]] = {}
for _key, _entry in HOSTS_CFG.get("hosts", {}).items():
    HOSTS[_key] = {
        "address": _resolve_address(_key, _entry),
        "route": _entry.get("route", "ssh"),
        "label": _entry.get("label", _key),
    }

ROUTES_CFG = HOSTS_CFG.get("routes", {})
SSH_BIN = ROUTES_CFG.get("ssh_bin", "ssh")
# The client a host whose route is `winssh` connects with: this rig's Windows OpenSSH binary,
# called by path from inside WSL because the hypervisor trusts the operator's Windows-side key.
# It is a config value (rig/mcp/hosts.toml `winssh_bin`), and carries no default in code: a WSL
# mount path is a fact of this rig's workstation, not a fact of every machine a rig can run on,
# and a winssh host that names no client is a refusal, never a guess.
WINSSH_BIN = ROUTES_CFG.get("winssh_bin")
SSH_USER = ROUTES_CFG.get("user", "root")
CONNECT_TIMEOUT = int(ROUTES_CFG.get("connect_timeout", 8))

PANEL_CFG = HOSTS_CFG.get("panel", {})
GATEWAY_CFG = HOSTS_CFG.get("gateway", {})
LOGS_CFG: dict[str, Any] = HOSTS_CFG.get("logs", {})
DEPLOY_PARITY_CFG: list[dict[str, Any]] = HOSTS_CFG.get("deploy_parity", [])
DEPLOY_PARITY_TREE_CFG: list[dict[str, Any]] = HOSTS_CFG.get("deploy_parity_tree", [])

SERVE_CFG: dict[str, Any] = HOSTS_CFG.get("serve", {})
SERVE_ADDR = os.environ.get("RIG_OPS_ADDR") or SERVE_CFG.get("addr") or "0.0.0.0"
SERVE_PORT = int(os.environ.get("RIG_OPS_PORT") or SERVE_CFG.get("port") or 8941)
SERVE_PATH = os.environ.get("RIG_OPS_PATH") or SERVE_CFG.get("path") or "/mcp"
SERVE_TOKEN_FILE = os.environ.get("RIG_OPS_TOKEN_FILE") or SERVE_CFG.get("token_file") or "/etc/rig-ops/token.env"
# What FastMCP needs to serve a bearer-checked streamable-http route: the (OAuth-shaped) settings
# object that carries the one-token auth - and the SDK refuses to mount the token_verifier without it
# (`Cannot specify auth_server_provider or token_verifier without auth settings`), which is a startup
# refusal, not a runtime feature. No OAuth authorization server is mounted (no auth_server_provider):
# this route is a one-bearer secret, and the SDK only uses the issuer/resource to build OAuth metadata.
SERVE_AUTH = AuthSettings(
    issuer_url="http://127.0.0.1:%d" % SERVE_PORT,
    resource_server_url="http://127.0.0.1:%d%s" % (SERVE_PORT, SERVE_PATH),
    validate_token_resource=False,          # the one bearer this host minted is the one the verifier compares
)

# The panel's own access mode: how a tool reaches the panel from THIS process. "auto" (the shipped
# default) reads the token in-process and calls 127.0.0.1 when the panel host names this machine, and
# over ssh otherwise - the operator's PC, which names nothing local, takes the ssh route; the
# rig-ops-mcp.service server route, which runs on the panel host itself, takes the local one. "local"
# and "ssh" force either (a rig may name a loopback panel without a [hosts.*] row for it).
PANEL_MODE = (PANEL_CFG.get("mode") or "auto").strip().lower() or "auto"
if PANEL_MODE not in ("auto", "local", "ssh"):
    PANEL_MODE = "auto"


def _local_addresses() -> set:
    """The addresses that name THIS machine, loopback included - what the panel host's `host` has to
    be for a tool running here to reach it without ssh. A machine that holds no ssh key to the panel
    is exactly the server route, so this branch is the one that has to work there. A hostname that
    resolves through a loopback alias (measured on the host that publishes the route: the name
    resolved to 127.0.1.1 while the box answered on its LAN interface) is a resolution quirk, not the
    machine's own answer, so the addresses this box's own route selects are collected as well -
    stdlib only, and a UDP connect picks a route without sending a packet that would leave the box."""
    out = {"127.0.0.1", "::1", "localhost"}
    name = socket.gethostname()
    try:
        out.update(info[4][0].split("%")[0].strip("[]") for info in socket.getaddrinfo(name, None))
    except OSError:
        pass
    try:
        out.add(socket.gethostbyname(name))
    except OSError:
        pass
    for family, destination in ((socket.AF_INET, ("192.0.2.0", 9)), (socket.AF_INET6, ("100::", 9))):
        try:
            sock = socket.socket(family, socket.SOCK_DGRAM)
            try:
                sock.connect(destination)
                out.add(str(sock.getsockname()[0]).split("%")[0].strip("[]"))
            finally:
                sock.close()
        except OSError:
            pass
    return out


def _panel_address() -> str:
    """The panel host's own address: a resolved [hosts.*] address, or the raw name when no
    [hosts.*] row names it (a rig may name a loopback panel with no host row for it)."""
    key = PANEL_CFG.get("host") or "devtools"
    return str(HOSTS.get(key, {}).get("address") or key)


def panel_local() -> bool:
    """Does THIS process reach the panel without ssh: the local route (a `local` mode, or `auto` with
    a panel address that names this machine). Read at every call, not cached at import: a process on
    a machine whose own address changes (a new ip from dhcp) still takes the right route, and a test
    can state the machine it runs on."""
    return PANEL_MODE == "local" or (PANEL_MODE == "auto" and _panel_address() in _local_addresses())

# --------------------------------------------------------------------------------------------
# Secrets never leave this process. Every tool's output is passed through redact() before it is
# returned, whatever the source (panel JSON, journal text, file contents).
# --------------------------------------------------------------------------------------------

_secretmask_spec = importlib.util.spec_from_file_location(
    "rigcore_secretmask", _RIGCORE_ROOT / "rigcore" / "common" / "secretmask.py")
_secretmask = importlib.util.module_from_spec(_secretmask_spec)        # the rig's one table of key shapes (stdlib only, so no package init)
_secretmask_spec.loader.exec_module(_secretmask)


def redact(text: Any) -> Any:
    """Mask key-shaped strings (`rigcore.common.secretmask`, the rig's one table). Applied to every tool's output, recursively for
    dict/list values, so a secret cannot leak through a nested field either."""
    if isinstance(text, str):
        return _secretmask.mask_text(text)
    if isinstance(text, dict):
        return {k: redact(v) for k, v in text.items()}
    if isinstance(text, list):
        return [redact(v) for v in text]
    return text


def truncate(text: str, limit: int = 8000) -> str:
    if text is None:
        return ""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n…truncated ({len(text) - limit} more chars)…"


# --------------------------------------------------------------------------------------------
# The one thing this whole server exists to make boring: run a script on a host with no shell
# quoting between here and there. The script always travels on stdin; the remote side is always
# `<interpreter> -s` (bash) or `<interpreter> -` (python3) reading it from there.
# --------------------------------------------------------------------------------------------


def run_remote(
    host_key: str,
    script: str,
    interpreter: str = "bash",
    timeout: int = 60,
    truncate_output: bool = True,
) -> dict[str, Any]:
    """Pipe `script` to `interpreter` on `host_key` over ssh. Returns stdout, stderr, exit_code and
    duration_s. Never raises for a remote failure — a non-zero exit_code or ssh's own error text is
    the answer, not an exception; this only raises for an unknown host_key, a bad interpreter,
    or a winssh host whose client winssh_bin was left unset in rig/mcp/hosts.toml.

    `truncate_output=False` skips the compact-for-display truncation (used internally by
    run_remote_json/the panel helpers, which need the full body to parse it as JSON — truncating
    first would hand json.loads a cut-off document)."""
    if host_key not in HOSTS:
        raise ValueError(f"unknown host {host_key!r}; known: {sorted(HOSTS)}")
    host = HOSTS[host_key]
    if interpreter == "bash":
        remote_cmd = ["bash", "-s"]
    elif interpreter == "python3":
        remote_cmd = ["python3", "-"]
    else:
        raise ValueError(f"unsupported interpreter {interpreter!r}")

    if host["route"] == "winssh":
        if not WINSSH_BIN:
            raise ValueError("host %r uses the `winssh` route but winssh_bin is not set in rig/mcp/hosts.toml" % host_key)
        ssh_bin = WINSSH_BIN
    else:
        ssh_bin = SSH_BIN
    cmd = [
        ssh_bin,
        "-o", "BatchMode=yes",
        "-o", f"ConnectTimeout={CONNECT_TIMEOUT}",
        "-o", "StrictHostKeyChecking=accept-new",
        f"{SSH_USER}@{host['address']}",
        *remote_cmd,
    ]
    maybe_truncate = truncate if truncate_output else (lambda s: s)
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd, input=script, capture_output=True, text=True, timeout=timeout,
        )
        return {
            "host": host_key,
            "stdout": maybe_truncate(proc.stdout),
            "stderr": maybe_truncate(proc.stderr),
            "exit_code": proc.returncode,
            "duration_s": round(time.monotonic() - t0, 2),
        }
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        err = e.stderr.decode() if isinstance(e.stderr, bytes) else (e.stderr or "")
        return {
            "host": host_key,
            "stdout": maybe_truncate(out),
            "stderr": maybe_truncate(err) + f"\n[rig-ops: timed out after {timeout}s]",
            "exit_code": None,
            "duration_s": round(time.monotonic() - t0, 2),
        }


def run_remote_json(host_key: str, script: str, interpreter: str = "python3", timeout: int = 60) -> Any:
    """Like run_remote, but expects the script to print exactly one JSON value on stdout and
    returns that value parsed. On any failure (non-zero exit, bad JSON) returns a dict carrying the
    raw result instead of raising, since a debug tool should degrade to "here is what happened"
    rather than throw the operator a traceback."""
    r = run_remote(host_key, script, interpreter=interpreter, timeout=timeout, truncate_output=False)
    if r["exit_code"] == 0:
        try:
            return json.loads(r["stdout"])
        except json.JSONDecodeError:
            pass
    r["stdout"] = truncate(r["stdout"])
    r["stderr"] = truncate(r["stderr"])
    return {"_error": "no parseable JSON from host", **r}


def _panel_token_script() -> str:
    return f'cat {PANEL_CFG.get("token_file", "/var/lib/review-server/panel-token")} 2>/dev/null'


def _panel_token() -> str:
    """The panel's own bearer, read off THIS machine's disk (the panel host's file) when the local
    route is the one in force - as it is on the machine that publishes the rig-ops HTTP route, the
    server route. The token never crosses back out of this process, not even over ssh: only the
    response body does. Empty when the file is absent or unreadable (the panel then answers 401)."""
    if not panel_local():
        return ""
    try:
        return Path(PANEL_CFG.get("token_file", "/var/lib/review-server/panel-token")).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _panel_request(method: str, path: str, body: Optional[dict[str, Any]] = None, timeout: int = 30) -> Any:
    """Call a panel endpoint over http on the local machine (127.0.0.1), the route a tool takes when
    it runs on the panel host itself - the panel is always 127.0.0.1 from the panel host, whatever its
    routable name. `body` travels as a JSON payload; a refusal (HTTP 422: a task the panel refuses with
    every finding) returns the panel's own JSON answer rather than raising it away."""
    port = PANEL_CFG.get("port", 8099)
    url = "http://127.0.0.1:%d%s" % (port, path)
    token = _panel_token()
    if not token:
        return {"_error": "panel request failed",
                "reason": "no panel token read off %s" % PANEL_CFG.get("token_file", "/var/lib/review-server/panel-token")}
    payload = json.dumps(body) if body is not None else None
    request = urllib.request.Request(url, data=payload.encode("utf-8") if payload is not None else None, method=method)
    request.add_header("X-Panel-Token", token)
    if payload is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            text = answer.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        text = error.read().decode("utf-8") or ""           # a refusal's body is the answer; the token is never in it
    except Exception as error:                              # noqa: BLE001 - a debug tool reports the failure, not a traceback
        return {"_error": "panel request failed", "reason": "%s: %s" % (error.__class__.__name__, str(error)[:200])}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"_error": "panel returned non-JSON", "body": truncate(text, 2000)}


def _panel_get(path: str, timeout: int = 20) -> Any:
    """GET a panel endpoint from inside the panel's own host (127.0.0.1), carrying the token read
    off disk there - or, on the server route, off this process's disk (the host it runs on). The token
    itself never crosses back to us; only the response body does."""
    if panel_local():
        return _panel_request("GET", path, None, timeout=timeout)
    port = PANEL_CFG.get("port", 8099)
    script = (
        "T=$(" + _panel_token_script() + ")\n"
        f'curl -s --max-time {timeout - 2} -H "X-Panel-Token: $T" '
        f'"http://127.0.0.1:{port}{path}"\n'
    )
    r = run_remote(PANEL_CFG.get("host", "devtools"), script, interpreter="bash", timeout=timeout,
                   truncate_output=False)
    if r["exit_code"] != 0 or not r["stdout"].strip():
        return {"_error": "panel request failed", **{**r, "stdout": truncate(r["stdout"]), "stderr": truncate(r["stderr"])}}
    try:
        return json.loads(r["stdout"])
    except json.JSONDecodeError:
        return {"_error": "panel returned non-JSON", "body": truncate(r["stdout"], 2000)}


def _panel_post(path: str, body: dict[str, Any], timeout: int = 30) -> Any:
    if panel_local():
        return _panel_request("POST", path, body, timeout=timeout)
    port = PANEL_CFG.get("port", 8099)
    payload = json.dumps(body)
    # The body travels as a quoted here-document: bash expands nothing in it, so a `$` or a backtick in a task's text (markdown has both) is data, not a command
    # run on the host. The marker is unique to this call, so no text can end the document early.
    marker = "RIGOPS_JSON_" + hashlib.sha1(os.urandom(16)).hexdigest()
    script = (
        "T=$(" + _panel_token_script() + ")\n"
        f'curl -s --max-time {timeout - 2} -H "X-Panel-Token: $T" -H "Content-Type: application/json" '
        f'--data-binary @- "http://127.0.0.1:{port}{path}" <<\'{marker}\'\n{payload}\n{marker}\n'
    )
    r = run_remote(PANEL_CFG.get("host", "devtools"), script, interpreter="bash", timeout=timeout,
                   truncate_output=False)
    if r["exit_code"] != 0 or not r["stdout"].strip():
        return {"_error": "panel request failed", **r}
    try:
        return json.loads(r["stdout"])
    except json.JSONDecodeError:
        return {"_error": "panel returned non-JSON", "body": r["stdout"][:2000]}


# --------------------------------------------------------------------------------------------
# MCP server
# --------------------------------------------------------------------------------------------
#
# Two transports, one server. `mcp.run()` (stdio) is the operator's route: the PC that runs it names
# no panel host locally, so panel_local() is False and every panel call goes over ssh. `--http` serves
# the same tools over streamable-http on [serve] - the route a container calls, and the reason this
# server can run on the rig's own host at all (the opencode container holds no python, and no WSL
# exists there): the machine that publishes the route IS the panel host, so the panel tools take the
# local branch above and the panel's own token never leaves it, not even over ssh.


def _serve_token() -> str:
    """The bearer the HTTP route demands: the environment first, else the [serve] token_file's own
    `RIG_OPS_TOKEN` line. Empty means the route has no token configured - it then refuses to serve
    rather than answer a request that carries none."""
    value = (os.environ.get("RIG_OPS_TOKEN") or "").strip()
    if value:
        return value
    try:
        return (_load_rigconf(Path(SERVE_TOKEN_FILE)).get("RIG_OPS_TOKEN") or "").strip()
    except OSError:
        return ""


def _bearer_verifier(expected: str) -> Any:
    """FastMCP's own auth hook, accepting exactly this one bearer: the SDK answers 401 to anything
    else (a request with no Authorization header included) before a tool is reached. The comparison
    is constant-time, and the token is never logged, echoed or returned by a tool."""
    import hmac

    class _OneBearer(TokenVerifier):
        async def verify_token(self, token: str) -> Optional[AccessToken]:
            if token and secrets.compare_digest(token, expected):
                return AccessToken(token=token, client_id="rig-ops", scopes=[], expires_at=None)
            return None

    return _OneBearer()


SERVE_TOKEN = _serve_token()
SERVE_AUTH_ERROR = ""                       # set when a token is configured but this SDK cannot check one
if SERVE_TOKEN:
    try:
        _SERVE_VERIFIER: Any = _bearer_verifier(SERVE_TOKEN)
    except Exception as error:              # noqa: BLE001 - an older SDK: the route refuses to serve
        _SERVE_VERIFIER = None
        SERVE_AUTH_ERROR = "%s: %s" % (error.__class__.__name__, error)
else:
    _SERVE_VERIFIER = None

mcp = FastMCP(
    "rig-ops",
    host=SERVE_ADDR,
    port=SERVE_PORT,
    streamable_http_path=SERVE_PATH,
    auth=SERVE_AUTH,                         # required by the SDK when a token_verifier is mounted
    token_verifier=_SERVE_VERIFIER,          # None on the stdio route (the process's own stdin is its door)
)


# ---- read tools --------------------------------------------------------------------------


@mcp.tool()
def rig_status() -> dict[str, Any]:
    """One call for the whole rig's health: gateway liveliness + query-engine RSS + litellm
    restarts/uptime, devtools' canvas/studio-bridge containers and panel reachability, the NFS mount
    on the hypervisor and on devtools plus a 24h count of "server not responding" in the
    hypervisor's dmesg, the last vzdump job and newest backup file, guest states (qm/pct list),
    rig-autodispatch's mode and its last few journal decisions, disk free on every host, and
    /api/dash/throughput's own numbers (merges, dispatches, outcomes, dispatch-to-merge time, fix
    rounds, calls/refusals over 1/7/30 days, lane idle hours) - rig-panel-2026-09-28-the-dashboard-
    shows-throughput."""

    gateway_script = r"""
import json, subprocess
def sh(cmd, timeout=8):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception as e:
        return "ERR:" + str(e)
out = {}
out["liveliness"] = sh("curl -s --max-time 5 http://127.0.0.1:4000/health/liveliness")
rss_kb = 0
for line in sh("ps -eo rss,cmd").splitlines():
    if "query-engine" in line:
        parts = line.split(None, 1)
        try:
            rss_kb += int(parts[0])
        except Exception:
            pass
out["query_engine_rss_mb"] = round(rss_kb / 1024, 1)
for line in sh("systemctl show litellm -p ActiveEnterTimestamp -p NRestarts").splitlines():
    k, _, v = line.partition("=")
    out[k] = v
out["disk_free"] = sh("df -h / | tail -1")
print(json.dumps(out))
"""

    devtools_script = r"""
import json, subprocess
def sh(cmd, timeout=8):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception as e:
        return "ERR:" + str(e)
out = {}
out["containers"] = sh("docker ps --format '{{.Names}}|{{.Status}}' | grep -E '^(studio-bridge|agent-canvas)\\|'")
out["panel_http_code"] = sh("curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://127.0.0.1:8099/")
out["nfs_mount"] = sh('findmnt -no FSTYPE,OPTIONS "$(python3 /usr/local/lib/rigconf.py root)" 2>/dev/null')
out["disk_free"] = sh("df -h / | tail -1")
out["autodispatch_mode"] = sh("rig-setting dispatch.mode 2>&1")
out["autodispatch_last_lines"] = sh("journalctl -u rig-autodispatch --no-pager -n 40 2>/dev/null | grep -E 'mode:|refusing|dispatch' | tail -5")
print(json.dumps(out))
"""

    apphost_script = r"""
import json, subprocess
def sh(cmd, timeout=8):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception as e:
        return "ERR:" + str(e)
print(json.dumps({"disk_free": sh("df -h / | tail -1")}))
"""

    localmodel_script = r"""
import json, subprocess
def sh(cmd, timeout=8):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception as e:
        return "ERR:" + str(e)
print(json.dumps({"disk_free": sh("df -h / | tail -1")}))
"""

    hypervisor_script = r"""
import json, subprocess, re, datetime
def sh(cmd, timeout=15):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout).stdout
    except Exception as e:
        return "ERR:" + str(e)
out = {}
out["nfs_mount"] = sh("findmnt -no FSTYPE,OPTIONS -t nfs,nfs4 | head -1").strip()
cutoff = datetime.datetime.now() - datetime.timedelta(hours=24)
count = 0
for line in sh("dmesg -T 2>/dev/null").splitlines():
    if "nfs: server" in line and "not responding" in line:
        m = re.match(r"\[(.*?)\]", line)
        ok = True
        if m:
            try:
                ts = datetime.datetime.strptime(m.group(1), "%a %b %d %H:%M:%S %Y")
                ok = ts >= cutoff
            except Exception:
                ok = True
        if ok:
            count += 1
out["nfs_not_responding_24h"] = count
out["vzdump_jobs"] = sh("pvesh get /cluster/backup --output-format json 2>/dev/null").strip()
out["vzdump_newest_local"] = sh("ls -t /var/lib/vz/dump/ 2>/dev/null | head -1").strip()
out["qm_list"] = sh("qm list 2>/dev/null").strip()
out["pct_list"] = sh("pct list 2>/dev/null").strip()
out["disk_free"] = sh("df -h / | tail -1").strip()
print(json.dumps(out))
"""

    result = {
        "gateway": run_remote_json("gateway", gateway_script),
        "devtools": run_remote_json("devtools", devtools_script),
        "apphost": run_remote_json("apphost", apphost_script),
        "localmodel": run_remote_json("localmodel", localmodel_script),
        "hypervisor": run_remote_json("hypervisor", hypervisor_script),
        # rig-panel-2026-09-28-the-dashboard-shows-throughput: the panel's own computation, not a
        # second one done here - one call to the endpoint /dash itself draws from.
        "throughput": _panel_get("/api/dash/throughput"),
    }
    return redact(result)


def _c8(value: Any) -> str:
    """A room id as the panel's pages show it: its first eight characters."""
    return str(value or "")[:8]


def _epoch_iso(value: Any) -> str:
    try:
        return time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(float(value)))
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _rows_of(data: Any) -> list[dict[str, Any]]:
    rows = data.get("rows", data) if isinstance(data, dict) else data
    return [r for r in rows or [] if isinstance(r, dict)]


def _project_matches(asked: Optional[str], *named: Any) -> bool:
    """`asked` names a project the way the panel does (`components/pie-js`) or by its last segment (`pie-js`)."""
    if not asked:
        return True
    want = asked.strip("/")
    for name in named:
        for one in str(name or "").replace(",", " ").split():
            one = one.strip("/")
            if one == want or one.endswith("/" + want):
                return True
    return False


def _room_kind(row: dict[str, Any]) -> str:
    """`review` (a reviewer: it reads another room), `machinery` (a rig child room that is not a reviewer), else `task`."""
    kind = str(row.get("kind") or "task")
    if kind == "task" and row.get("review_of"):
        return "review"
    if kind == "task" and row.get("lane") == "machinery":
        return "machinery"
    return kind


def _brief_review(entry: Any) -> Any:
    """One reviewer attached to a room, as `/api/now` lists it, with its room ids cut to eight characters."""
    if not isinstance(entry, dict):
        return _c8(entry) if isinstance(entry, str) else entry
    return {k: (_c8(v) if k in ("cid", "room", "review_cid") else v) for k, v in entry.items() if v not in ("", None)}


def _compact(d: dict[str, Any]) -> dict[str, Any]:
    """Drop what says nothing (empty string, None, empty list/dict); `False` and `0` stay, they are answers."""
    return {k: v for k, v in d.items() if not (v is None or v == "" or v == [] or v == {})}


def _room_line(row: dict[str, Any], by_cid: dict[str, dict[str, Any]], live: Optional[dict[str, Any]]) -> dict[str, Any]:
    cid = row.get("cid", "")
    watched = by_cid.get(row.get("review_of") or "") or {}
    out: dict[str, Any] = {
        "room_id8": _c8(cid), "cid": cid,
        "project": row.get("project", ""), "task": row.get("task", ""),
        "status": row.get("status", ""), "verdict": row.get("verdict", ""),
        "calls": row.get("calls", 0),
        "merge_ok": row.get("merge_ok", False), "merge_why": row.get("merge_why", ""), "fail_code": row.get("fail_code", ""),
    }
    out.update(_compact({
        "kind": _room_kind(row),
        "review_of": _c8(row.get("review_of")),
        "review_of_task": watched.get("task", "") if row.get("review_of") else "",
        "parent": _c8(row.get("parent")),
        "origin": row.get("origin", ""),
        "lane": row.get("lane", ""), "queue": row.get("queue", ""), "model": row.get("model", ""),
        "created": row.get("created", ""), "updated": row.get("updated", ""),
        "review_verdict": row.get("review_verdict", ""), "review_rounds": row.get("review_rounds") or None,
        "held": True if row.get("held") else None,
        "branch": row.get("branch", ""),
    }))
    if live is not None:
        out.update(_compact({
            "state": live.get("state", ""), "next_actor": live.get("next_actor", ""),
            "reason": live.get("reason") or None,
            "silent_min": live.get("silent_min"), "steps": live.get("steps"),
            "reviews": [_brief_review(x) for x in live.get("reviews") or []],
        }))
        out["live"] = bool(live.get("live"))
        out["owner_started"] = not live.get("rig_owned", False)
    else:
        out["live"] = bool(row.get("working"))
    return out


@mcp.tool()
def rooms(status: Optional[str] = None, kind: Optional[str] = None, project: Optional[str] = None,
          live_only: bool = False) -> dict[str, Any]:
    """Every room the canvas holds, one compact dict each (`GET /api/dash/rooms` joined with `GET /api/now` by room id).
    Always: room_id8, cid, project, task, status, verdict, calls, merge_ok, merge_why, fail_code, live. When set: `kind`
    (task | review | machinery), `review_of` (cid8 of the room a reviewer reads) and `review_of_task`, `parent` (cid8 of the
    canvas parent or the hand-over predecessor), `origin` (who opened it), `lane` (work/machinery/loose/debris), `queue`,
    `model`, `created`, `updated`, `review_verdict`, `review_rounds`, `held`, `branch`; and from /api/now, for the rooms it
    lists: `state`, `next_actor`, `reason` {code, vars}, `silent_min`, `steps`, `reviews` attached, `owner_started` (the
    owner, not the rig, opened it).
    Filters: `status` (the canvas status, equal), `kind`, `project` (`components/pie-js` or `pie-js`), `live_only` (rooms
    working now)."""
    data = _panel_get("/api/dash/rooms")
    if isinstance(data, dict) and "_error" in data:
        return redact(data)
    now_data = _panel_get("/api/now")
    rows = _rows_of(data)
    by_cid = {r.get("cid", ""): r for r in rows}
    now_ok = isinstance(now_data, dict) and "_error" not in now_data
    live_by = {_c8(r.get("cid")): r for r in _rows_of(now_data.get("rooms"))} if now_ok else {}
    table = []
    for row in rows:
        if status and row.get("status") != status:
            continue
        if kind and _room_kind(row) != kind:
            continue
        if not _project_matches(project, row.get("project"), row.get("projects")):
            continue
        line = _room_line(row, by_cid, live_by.get(_c8(row.get("cid"))))
        if live_only and not line["live"]:
            continue
        table.append(line)
    out: dict[str, Any] = {"rows": table, "count": len(table)}
    if not now_ok:
        out["now_error"] = (now_data or {}).get("_error", "no /api/now answer") if isinstance(now_data, dict) else "no /api/now answer"
    return redact(out)


_EVENT_FIELD_PREFIXES = ("test_", "review_")
_EVENT_EXTRA_FIELDS = {"branch", "outcome", "outcome_note", "outcome_quote", "native_branch", "merged", "merge_ok", "merge_why"}


_FULL_CID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$|^[0-9a-f]{32}$")


def _room_row(cid_or_prefix: str) -> tuple[Optional[dict[str, Any]], Optional[dict[str, Any]]]:
    """(row, None) for the one room of `rooms()` whose cid is `cid_or_prefix` or starts with it (the 8-character id every view prints), else
    (None, {"_error": ...}): no such room, or a prefix that more than one room has (named, so a longer one can be given). The one resolver of
    `room` and `room_action`."""
    if not cid_or_prefix:
        return None, {"_error": "a room id (the full cid or its first characters) is required"}
    rows_resp = _panel_get("/api/dash/rooms")
    if isinstance(rows_resp, dict) and "_error" in rows_resp:
        # A listing that failed (the panel timed out) is not an empty one: read as rows, the error dict gave its keys, none a room, and every
        # tool answered "no room matching" for rooms that existed (2026-11-22).
        why = " ".join(str(rows_resp.get(k) or "").strip() for k in ("_error", "stderr")).strip()
        return None, {"_error": f"could not list the rooms to find {cid_or_prefix!r} ({why}); the room may exist - try again"}
    rows = rows_resp.get("rows", rows_resp) if isinstance(rows_resp, dict) else rows_resp
    rows = [r for r in rows or [] if isinstance(r, dict)]
    exact = [r for r in rows if r.get("cid", "") == cid_or_prefix]
    found = exact or [r for r in rows if r.get("cid", "").startswith(cid_or_prefix)]
    if not found:
        return None, {"_error": f"no room matching {cid_or_prefix!r}"}
    if len(found) > 1:
        return None, {"_error": f"{cid_or_prefix!r} matches {len(found)} rooms ({', '.join(r['cid'][:12] for r in found[:5])}); give more of the id"}
    return found[0], None


@mcp.tool()
def room(cid_or_prefix: str, event_count: int = 20) -> dict[str, Any]:
    """Everything about one room: its row from `rooms()`, the goal record's test_*/review_*/
    branch/outcome fields, the outcome card, the worktree's HEAD sha (plus whether `.git` is a file,
    which is what a healthy git-worktree checkout looks like, vs a directory, which usually means
    something re-cloned it wrong), and a summary of the last `event_count` canvas events."""
    row, refused = _room_row(cid_or_prefix)
    if refused:
        return redact(refused)
    cid = row["cid"]
    cid_nodash = cid.replace("-", "")

    snapshot_dir = PANEL_CFG.get("snapshot_dir", "/opt/stacks/studio-bridge/data/run-snapshots")
    cards_dir = PANEL_CFG.get("cards_dir", snapshot_dir + "/cards")
    events_dir = PANEL_CFG.get("canvas_events_dir", "").format(cid=cid, cid_nodash=cid_nodash)
    worktrees_glob = PANEL_CFG.get("worktrees_glob", "").format(cid=cid, cid_nodash=cid_nodash)

    script = f"""
import json, glob, os, subprocess

def sh(cmd, timeout=10):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception as e:
        return "ERR:" + str(e)

out = {{}}

goal_path = {json.dumps(snapshot_dir + "/" + cid + ".goal.json")}
goal = {{}}
if os.path.exists(goal_path):
    try:
        full = json.load(open(goal_path, encoding="utf-8"))
        for k, v in full.items():
            if k.startswith(("test_", "review_")) or k in {json.dumps(sorted(_EVENT_EXTRA_FIELDS))}:
                goal[k] = v
    except Exception as e:
        goal = {{"_error": str(e)}}
out["goal"] = goal

card_path = {json.dumps(cards_dir + "/" + cid + ".json")}
card = None
if os.path.exists(card_path):
    try:
        card = json.load(open(card_path, encoding="utf-8"))
    except Exception as e:
        card = {{"_error": str(e)}}
out["card"] = card

worktree = {{}}
import sys
sys.path.insert(0, "/usr/local/lib")
import rigconf
matches = glob.glob(os.path.join(rigconf.projects_root(), {json.dumps(worktrees_glob)}))
if matches:
    wt = matches[0]
    worktree["path"] = wt
    worktree["head"] = sh(f"git -C {{wt}} rev-parse HEAD 2>&1")
    dotgit = os.path.join(wt, ".git")
    worktree["dotgit_is_file"] = os.path.isfile(dotgit)
    worktree["dotgit_is_dir"] = os.path.isdir(dotgit)
else:
    worktree["_error"] = "no worktree matched " + {json.dumps(worktrees_glob)}
out["worktree"] = worktree

events = []
edir = {json.dumps(events_dir)}
if os.path.isdir(edir):
    files = sorted(os.listdir(edir), reverse=True)[:{int(event_count)}]
    for fn in files:
        try:
            ev = json.load(open(os.path.join(edir, fn), encoding="utf-8"))
        except Exception as e:
            events.append({{"file": fn, "_error": str(e)}})
            continue
        kind = ev.get("kind", "")
        tool = ev.get("tool_name", "")
        command = ""
        first200 = ""
        error = False
        action = ev.get("action")
        if isinstance(action, dict):
            command = action.get("command", "")
        obs = ev.get("observation")
        if isinstance(obs, dict):
            command = command or obs.get("command", "")
            error = bool(obs.get("is_error", False))
            content = obs.get("content", "")
            if isinstance(content, str):
                first200 = content[:200]
        if not first200:
            summ = ev.get("summary") or ev.get("thought") or ""
            if isinstance(summ, str):
                first200 = summ[:200]
        events.append({{
            "file": fn, "kind": kind, "tool": tool, "command": command,
            "first_200_chars": first200, "error": error,
        }})
else:
    out["events_error"] = "no events dir " + edir
out["events"] = events

print(json.dumps(out))
"""
    remote = run_remote_json(PANEL_CFG.get("host", "devtools"), script)
    return redact({"row": row, **(remote if isinstance(remote, dict) else {"_raw": remote})})


@mcp.tool()
def tasks(project: Optional[str] = None) -> Any:
    """Task board from the panel (`GET /api/dash/tasks`), optionally filtered to one project."""
    data = _panel_get("/api/dash/tasks")
    if project and isinstance(data, dict) and "_error" not in data:
        data = {k: v for k, v in data.items() if k == project or k.startswith(project + "/")}
    return redact(data)


@mcp.tool()
def notices(limit: int = 20, category: Optional[str] = None) -> Any:
    """Recent notices from the panel (`GET /api/dash/notices`)."""
    path = f"/api/dash/notices?limit={int(limit)}"
    if category:
        path += f"&category={category}"
    return redact(_panel_get(path))


_MUTATING_PATTERNS = [
    re.compile(p) for p in [
        r"\brm\b", r"\bsystemctl\s+(stop|restart|disable|mask)\b",
        r"\bdocker\s+(rm|restart|stop|kill)\b", r"\b(pct|qm)\s+(stop|shutdown|destroy|reboot)\b",
        r"\bgit\s+(reset|checkout|stash)\b", r">>?(?!\S*/dev/null)", r"\bsed\s+-i\b",
        r"\bmv\b", r"\bchmod\s+.*--recursive\b", r"\bkill\b",
    ]
]


def _looks_mutating(script: str) -> Optional[str]:
    for pat in _MUTATING_PATTERNS:
        m = pat.search(script)
        if m:
            return m.group(0)
    return None


@mcp.tool()
def logs(target: str, since: str = "1h", grep: Optional[str] = None, lines: int = 200) -> dict[str, Any]:
    """Tail a whitelisted log source. `target` must be one of: """ + ", ".join(sorted(LOGS_CFG)) + """.
    `since` is a journalctl-style duration (e.g. "1h", "30m") for journal/dmesg sources. `grep`, if
    given, filters lines (case-insensitive substring/regex). `lines` caps how many lines come back."""
    if target not in LOGS_CFG:
        return {"_error": f"unknown log target {target!r}; known: {sorted(LOGS_CFG)}"}
    cfg = LOGS_CFG[target]
    host = cfg["host"]
    kind = cfg["kind"]
    grep_clause = f" | grep -iE {json.dumps(grep)}" if grep else ""

    if kind == "journal":
        cmd = f"journalctl -u {cfg['unit']} --no-pager -S -{since} 2>&1{grep_clause} | tail -n {int(lines)}"
    elif kind == "journal-tag":
        cmd = f"journalctl -t {cfg['tag']} --no-pager -S -{since} 2>&1{grep_clause} | tail -n {int(lines)}"
    elif kind == "docker":
        cmd = f"docker logs --since {since} {cfg['container']} 2>&1{grep_clause} | tail -n {int(lines)}"
    elif kind == "dmesg":
        cmd = f"dmesg -T 2>&1{grep_clause} | tail -n {int(lines)}"
    elif kind == "file":
        cmd = f"tail -n {int(lines) * 4} {cfg['path']} 2>&1{grep_clause} | tail -n {int(lines)}"
    else:
        return {"_error": f"unsupported log kind {kind!r} for {target!r}"}

    r = run_remote(host, cmd + "\n", interpreter="bash", timeout=30)
    return redact(r)


@mcp.tool()
def gateway_lanes() -> dict[str, Any]:
    """Each lane's ordered models, read from /etc/litellm/config.yaml's model_list (grouped by
    model_name for the lanes named in rig.conf's CANVAS_LANES plus their `<lane>-fbN`/`-paid`
    variants), and the litellm_settings.callbacks list."""
    lanes = [s for s in RIGCONF.get("CANVAS_LANES", "").split() if s]
    script = f"""
import json, yaml, re
cfg = yaml.safe_load(open({json.dumps(GATEWAY_CFG.get("config_path", "/etc/litellm/config.yaml"))}))
lanes = {json.dumps(lanes)}
out_lanes = {{lane: [] for lane in lanes}}
for entry in cfg.get("model_list", []):
    name = entry.get("model_name", "")
    base = re.split(r"-(fb\\d+|paid.*)$", name)[0]
    if base in out_lanes:
        out_lanes[base].append({{"model_name": name, "model": entry.get("litellm_params", {{}}).get("model", "")}})
callbacks = cfg.get("litellm_settings", {{}}).get("callbacks", [])
print(json.dumps({{"lanes": out_lanes, "callbacks": callbacks}}))
"""
    return redact(run_remote_json(GATEWAY_CFG.get("host", "gateway"), script))


def _since_to_hours(since: str) -> int:
    """model-refusals' --window takes whole hours; `since` is a journalctl-style duration
    ("1h", "30m", "6h"). Converts, rounding up so a sub-hour window still reads at least 1h."""
    m = re.match(r"^(\d+(?:\.\d+)?)\s*([hm]?)$", since.strip())
    if not m:
        return 1
    val = float(m.group(1))
    hours = val / 60 if m.group(2) == "m" else val
    return max(1, round(hours))


@mcp.tool()
def gateway_errors(since: str = "1h") -> dict[str, Any]:
    """Error counts by class from the litellm journal ("isn't mapped yet", RateLimitError,
    Timeout, chain_deadline), plus per-model refusal state from `model-refusals --dry-run` if
    installed."""
    window_hours = _since_to_hours(since)
    script = f"""
import subprocess, json
def sh(cmd, timeout=20):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout).stdout
    except Exception as e:
        return ""
classes = ["isn't mapped yet", "RateLimitError", "Timeout", "chain_deadline"]
journal = sh("journalctl -u litellm --no-pager -S -{since} 2>&1")
counts = {{c: journal.count(c) for c in classes}}
refusals = sh("{GATEWAY_CFG.get('model_refusals_bin', '/usr/local/bin/model-refusals')} --dry-run --window {window_hours} 2>&1")
print(json.dumps({{"error_counts": counts, "refusals_dry_run": refusals}}))
"""
    return redact(run_remote_json(GATEWAY_CFG.get("host", "gateway"), script))


def _md5_of_text(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def _tree_repo_md5s(repo_dir: Path) -> dict[str, str]:
    """rel_path (posix, forward slashes on every platform) -> md5, for every `*.py` file under
    `repo_dir` - the repo side of a `[[deploy_parity_tree]]` entry (design
    docs/research/2026-09-29-rig-core-module-design.md section 5.1: "the unit of parity is the
    module")."""
    return {
        p.relative_to(repo_dir).as_posix(): _md5_of_text(p.read_text(encoding="utf-8", errors="replace"))
        for p in sorted(repo_dir.rglob("*.py"))
    }


def _tree_parity_report(repo_md5s: dict[str, str], live_md5s: dict[str, str]) -> dict[str, Any]:
    """Compare two `rel_path -> md5` maps. Factored out of `deploy_parity` so the comparison itself -
    "match"/"differ"/"missing_live"/"missing_in_repo" per file - is unit-testable without an ssh round
    trip; only building `live_md5s` needs the network."""
    files = []
    for rel in sorted(set(repo_md5s) | set(live_md5s)):
        repo_md5 = repo_md5s.get(rel)
        live_md5 = live_md5s.get(rel)
        if repo_md5 is None:
            state = "missing_in_repo"
        elif live_md5 is None:
            state = "missing_live"
        else:
            state = "match" if repo_md5 == live_md5 else "differ"
        files.append({"path": rel, "repo_md5": repo_md5, "live_md5": live_md5, "state": state})
    counts: dict[str, int] = {}
    for f in files:
        counts[f["state"]] = counts.get(f["state"], 0) + 1
    return {"files": files, "counts": counts, "count": len(files)}


_TREE_LIVE_SCRIPT = """\
import hashlib, json, os
root = %r
out = {}
for dirpath, _dirnames, filenames in os.walk(root):
    for fn in filenames:
        if not fn.endswith(".py"):
            continue
        full = os.path.join(dirpath, fn)
        rel = os.path.relpath(full, root).replace(os.sep, "/")
        with open(full, "rb") as fh:
            out[rel] = hashlib.md5(fh.read()).hexdigest()
manifest_sha = None
try:
    real = os.path.realpath(root)
    with open(os.path.join(os.path.dirname(real), "MANIFEST.json"), encoding="utf-8") as fh:
        manifest_sha = json.load(fh).get("sha")
except OSError:
    pass
print(json.dumps({"files": out, "manifest_sha": manifest_sha}))
"""


def _container_md5_script(container: str, path: str) -> str:
    """The remote script for a `container = "<compose project>/<service>"` row: find the running container by its compose labels (the
    names `docker compose` gives a service are not a contract; the labels are), then `docker exec <it> md5sum <path>`. Prints
    NOT_RUNNING, MISSING, or the md5sum line."""
    project, _, service = container.partition("/")
    return (
        f"cid=$(docker ps -q --filter label=com.docker.compose.project={shlex.quote(project)} "
        f"--filter label=com.docker.compose.service={shlex.quote(service)} | head -1)\n"
        f'if [ -z "$cid" ]; then echo NOT_RUNNING; exit 0; fi\n'
        f'docker exec "$cid" md5sum {shlex.quote(path)} 2>/dev/null || echo MISSING\n'
    )


def _container_state(repo_md5: str, out: str) -> tuple[str, Optional[str]]:
    """(state, container md5) from `_container_md5_script`'s output: match, differ_in_container (the host can match and this still
    differ - the image holds the snapshot of the last build), missing_in_container, not_running."""
    out = out.strip()
    if out == "NOT_RUNNING":
        return "not_running", None
    if out == "MISSING" or not out:
        return "missing_in_container", None
    md5 = out.split()[0]
    return ("match" if md5 == repo_md5 else "differ_in_container"), md5


@mcp.tool()
def deploy_parity(name: Optional[str] = None) -> dict[str, Any]:
    """For every file in the deploy-parity map (rig/mcp/hosts.toml's [[deploy_parity]] list, or
    just `name`'s repo_path if given): compare the repo's md5 to the live file's md5 on its host.
    Reports "match", "differ" or "missing" per file. A row with `container = "<compose project>/<service>"`
    + `container_path` is a file COPY'd into an image: it is compared with `docker exec <container> md5sum
    <container_path>` (the host copy can match while the running container keeps the last build's snapshot)
    and reports "match", "differ_in_container", "missing_in_container" or "not_running" - never plain "differ".

    Also covers `[[deploy_parity_tree]]` entries - a whole package installed by
    `devtools-stacks/rig-core/install` rather than a patch script (design section 5.1): every `*.py`
    file under `repo_dir` vs. the same relative path under `live_dir`, plus the live release's own
    `MANIFEST.json` sha, reported separately under `trees`."""
    entries = DEPLOY_PARITY_CFG
    if name:
        entries = [e for e in entries if e["repo_path"] == name or e["repo_path"].endswith("/" + name)]
    results = []
    for entry in entries:
        repo_file = REPO_ROOT / entry["repo_path"]
        if not repo_file.exists():
            results.append({**entry, "state": "missing_in_repo"})
            continue
        repo_text = repo_file.read_text(encoding="utf-8", errors="replace")
        if entry.get("repo_line"):
            # `repo_line = "commit"`: the deployed record is ONE LINE of the repo file (core.pin's `commit <sha>`), as rig-ship writes it
            wanted = re.search(r"^%s[ \t:=]+(\S+)[ \t]*$" % re.escape(entry["repo_line"]), repo_text, re.M)
            if not wanted:
                results.append({**entry, "state": "missing_in_repo", "why": "%s has no %s line" % (entry["repo_path"], entry["repo_line"])})
                continue
            repo_text = wanted.group(1) + "\n"
        repo_md5 = _md5_of_text(repo_text)
        if entry.get("container"):
            r = run_remote(entry["host"], _container_md5_script(entry["container"], entry["container_path"]), interpreter="bash", timeout=25)
            state, container_md5 = _container_state(repo_md5, r["stdout"])
            results.append({
                "repo_path": entry["repo_path"], "host": entry["host"], "container": entry["container"],
                "container_path": entry["container_path"], "repo_md5": repo_md5, "container_md5": container_md5, "state": state,
            })
            continue
        # `rendered_hooks = true`: the live file is the repo's text plus the two lines oh-hooks-apply generates, so
        # those lines are left out of the live md5 (a sub-agent definition under /root/.openhands-canvas/agents).
        live = entry["live_path"]
        sums = (f"grep -v -e '^# hooks: generated by oh-hooks-apply' -e '^hooks: {{' {live} | md5sum" if entry.get("rendered_hooks")
                else f"md5sum {live}")
        r = run_remote(
            entry["host"],
            f"test -f {live} && {sums} 2>/dev/null || echo MISSING\n",
            interpreter="bash", timeout=15,
        )
        out = r["stdout"].strip()
        if out == "MISSING" or not out:
            state = "missing_live"
            live_md5 = None
        else:
            live_md5 = out.split()[0]
            state = "match" if live_md5 == repo_md5 else "differ"
        results.append({
            "repo_path": entry["repo_path"], "host": entry["host"], "live_path": entry["live_path"],
            "repo_md5": repo_md5, "live_md5": live_md5, "state": state,
        })

    tree_entries = DEPLOY_PARITY_TREE_CFG
    if name:
        tree_entries = [e for e in tree_entries if e["repo_dir"] == name or e["repo_dir"].endswith("/" + name)]
    trees = []
    for entry in tree_entries:
        repo_dir = REPO_ROOT / entry["repo_dir"]
        if not repo_dir.is_dir():
            trees.append({**entry, "state": "missing_in_repo"})
            continue
        live = run_remote_json(entry["host"], _TREE_LIVE_SCRIPT % entry["live_dir"], timeout=20)
        ignored = set(entry.get("ignore") or ())      # files of the live release that another row compares (the planner's `_entry.py`)
        live_md5s = {rel: md5 for rel, md5 in (live.get("files", {}) if isinstance(live, dict) else {}).items() if rel not in ignored}
        report = _tree_parity_report(_tree_repo_md5s(repo_dir), live_md5s)
        report.update({
            "repo_dir": entry["repo_dir"], "host": entry["host"], "live_dir": entry["live_dir"],
            "live_manifest_sha": live.get("manifest_sha") if isinstance(live, dict) else None,
        })
        trees.append(report)

    return redact({"results": results, "count": len(results), "trees": trees, "tree_count": len(trees)})


# ---- act tools ----------------------------------------------------------------------------


@mcp.tool()
def room_message(cid_or_prefix: str, message: str) -> dict[str, Any]:
    """Send a correction or follow-up to the existing room (full cid or an unambiguous prefix).
    `message` must contain 1-16000 characters after trimming. Uses the panel's ordinary resume
    gates and Canvas helper, which requests execution/resumption with the message; creates no room and
    performs no separate force-run or review override. `accepted` only confirms the API accepted
    the message, not that the agent has executed it. Inspect `room`/`room_wait` for progress.
    A transport failure leaves acceptance unknown: inspect the room before retrying to avoid duplicates."""
    if not isinstance(message, str) or not message.strip() or len(message.strip()) > 16000:
        return {"ok": False, "_error": "message must contain 1-16000 characters after trimming"}
    row, refused = _room_row(cid_or_prefix)
    if refused:
        return redact({"ok": False, **refused})
    cid = row["cid"]
    if not _FULL_CID.fullmatch(cid):
        return {"ok": False, "_error": "room returned an invalid cid"}
    result = _panel_post("/api/dash/room", {"action": "message", "cid": cid, "message": message.strip()}, timeout=90)
    if not isinstance(result, dict):
        return {"ok": False, "error": "invalid message response", "acceptance": "unknown"}
    return redact({"cid": cid, **result})


DESTRUCTIVE_TIMEOUT = 240      # seconds a `delete`/`abandon` of a room may take on the panel (see `room_action`)


@mcp.tool()
def room_action(cid: str, action: str, steps: Optional[str] = None, confirm: bool = False) -> dict[str, Any]:
    """Act on a room. `action` is one of: continue, requeue, abandon, delete, run, stop, review
    (posted to `/api/dash/room`), or merge, park, fix, overrule (posted to `/api/decide`, then
    polled at `/api/decide/result?cid=` until its `id` changes; the result text is under `result`).
    `delete` and `abandon` are destructive and require `confirm=True`; the rest run without it.
    `cid` is the full id or the 8-character prefix every view prints (resolved as `room` does; an unknown or ambiguous prefix is refused with
    that reason). The panel's own answer, refusal included, comes back as it gave it."""
    destructive = action in ("delete", "abandon")
    if destructive and not confirm:
        return {"_error": f"action {action!r} on a room is destructive; call again with confirm=True"}
    if not _FULL_CID.match(cid or ""):                  # a full id goes as it is (a room the list no longer shows may still be acted on)
        row, refused = _room_row(cid)
        if refused:
            return redact(refused)
        cid = row["cid"]

    decide_actions = {"merge", "park", "fix", "overrule"}
    if action in decide_actions:
        before = _panel_get(f"/api/decide/result?cid={cid}")
        before_id = before.get("id") if isinstance(before, dict) else None
        posted = _panel_post("/api/decide", {"cid": cid, "action": action})
        if isinstance(posted, dict) and "_error" in posted:
            return redact(posted)
        deadline = time.monotonic() + 30
        result = None
        while time.monotonic() < deadline:
            polled = _panel_get(f"/api/decide/result?cid={cid}")
            if isinstance(polled, dict) and polled.get("id") != before_id:
                result = polled
                break
            time.sleep(1.5)
        if result is None:
            return redact({"_error": "timed out waiting for /api/decide/result to change", "posted": posted})
        return redact({"result": result.get("result", result)})

    body = {"action": action, "cid": cid}
    if steps is not None:
        body["steps"] = steps
    # A delete or an abandon stops the room and its child rooms against the canvas before it deletes the conversation: 60-90 s a room
    # (2026-11-22). Cut at the 30 s default, the call reported a timeout while the panel was mid-way, and most such deletions never finished.
    return redact(_panel_post("/api/dash/room", body, timeout=DESTRUCTIVE_TIMEOUT if destructive else 30))


@mcp.tool()
def task_hold(project: str, task: str, who: str, hours: float = 4, why: str = "") -> dict[str, Any]:
    """Take a task by hand: the rig opens no room on `project`/`task` while the hold lasts (the dispatcher, fix
    rounds, heirs and resumes all refuse it) and its rig-started rooms still running are paused with a card note
    "взято: <who> - <why>". Call it BEFORE you or another agent start working a task yourselves, and `task_release`
    when done. `hours` is how long (default 4, at most 72); a forgotten hold lapses by itself. `who` names the holder
    (your agent or person). A task already held by someone else is refused: release it first. Posted to
    `/api/dash/task` (action `hold`)."""
    if not (project and task and who):
        return {"_error": "project, task and who are all required"}
    return redact(_panel_post("/api/dash/task", {"action": "hold", "project": project, "task": task, "who": who,
                                                 "hours": hours, "why": why}))


@mcp.tool()
def task_release(project: str, task: str) -> dict[str, Any]:
    """Give a held task back to the rig (`task_hold`'s other half). Rooms paused by the hold stay paused: resume
    them from the panel or with `room_action(cid, "continue")`. Posted to `/api/dash/task` (action `release`)."""
    if not (project and task):
        return {"_error": "project and task are required"}
    return redact(_panel_post("/api/dash/task", {"action": "release", "project": project, "task": task}))


@mcp.tool()
def task_holds() -> dict[str, Any]:
    """The tasks somebody took by hand and has not given back: `{"holds": [{project, task, who, why, since, until,
    text}]}`, soonest end first; a hold on a whole project (`project_hold`) has task `*`. Expired holds are not listed. Read from `/api/dash/task-holds`."""
    return redact(_panel_get("/api/dash/task-holds"))


_LEVEL_ORDER = {"ok": 0, "warn": 1, "down": 2}


def _quota_line(quota: dict[str, Any]) -> dict[str, Any]:
    """One account of `/api/now`'s `quotas`: why it is spent (if it is), when that ends, and its windows."""
    spent = quota.get("spent") or {}
    windows = [_compact({"kind": w.get("kind"), "unit": w.get("unit"), "left": w.get("left"), "limit": w.get("limit"), "used": w.get("used"),
                         "level": w.get("level"), "binding": True if w.get("binding") else None, "resets": _epoch_iso(w.get("reset"))})
               for w in quota.get("windows") or [] if isinstance(w, dict)]
    level = max([w.get("level", "ok") for w in windows] + (["down"] if spent else []), key=lambda v: _LEVEL_ORDER.get(v, 0))
    return _compact({"provider": quota.get("provider"), "name": quota.get("name"), "level": level, "reason": quota.get("reason"),
                     "why": spent.get("why"), "until": _epoch_iso(spent.get("until")) if spent.get("until") else "",
                     "held": quota.get("held"), "windows": windows})


def _now_room(row: dict[str, Any], reviewers: list[dict[str, Any]]) -> dict[str, Any]:
    parent = row.get("review_parent") or {}
    return _compact({
        "room_id8": _c8(row.get("cid")), "task": row.get("task"), "project": row.get("project"), "queue": row.get("queue"), "model": row.get("model"),
        "state": row.get("state"), "next_actor": row.get("next_actor"), "reason": row.get("reason"),
        "silent_min": row.get("silent_min"), "stuck_in_min": row.get("stuck_in_min"), "steps": row.get("steps"), "budget": row.get("budget"),
        "calls": row.get("calls"), "rig_owned": row.get("rig_owned"), "note": row.get("note"), "error": row.get("error"),
        "review_of": _c8(row.get("review_of")),
        "review_parent": {"room_id8": _c8(parent.get("cid")), "task": parent.get("task"), "state": parent.get("state")} if parent else None,
        "reviews": [_brief_review(x) for x in row.get("reviews") or []],
        "reviewer": [_compact({"room_id8": _c8(r.get("cid")), "state": r.get("state"), "reason": r.get("reason"), "live": r.get("live"),
                               "silent_min": r.get("silent_min")}) for r in reviewers],
    })


@mcp.tool()
def now() -> dict[str, Any]:
    """The panel's "Зараз" view, condensed (`GET /api/now`): `weather` (live / asks / quiet / working / reviews / stuck counts and
    the finished/error/paused tally), `why` (the dispatcher's last verdict: code, detail, how old, active vs max), `health`
    chips, `rooms` (the LIVE rooms only, each with its `reviewer` line, or `review_parent` when it is the reviewer), `quotas`
    (one row per account: level, why it is spent, until when, its windows), `holds` (tasks taken by hand), `queue` (pool and
    open-task counts, ready tasks), `inbox` counts, failed `units`, the `day` summary lines. Rooms that are not live are
    counted in `weather.other`; read them with `rooms()`."""
    data = _panel_get("/api/now")
    if not isinstance(data, dict) or "_error" in data or data.get("error"):
        return redact(data if isinstance(data, dict) else {"_error": "the panel answered something that is not an object"})
    all_rows = _rows_of(data.get("rooms"))
    live = [r for r in all_rows if r.get("live")]
    queue = data.get("queue") or {}
    out = {
        "at": _epoch_iso(data.get("at")),
        "weather": data.get("weather") or {},
        "why": data.get("why") or {},
        "health": data.get("health") or [],
        "rooms": [_now_room(r, [x for x in all_rows if x.get("review_of") and _c8(x.get("review_of")) == _c8(r.get("cid"))]) for r in live],
        "quotas": [_quota_line(q) for q in data.get("quotas") or [] if isinstance(q, dict)],
        "holds": data.get("holds") or [],
        "queue": _compact({"pool": queue.get("pool"), "open": queue.get("open"), "ready": queue.get("ready"),
                           "held_groups": len(queue.get("held") or [])}),
        "inbox": data.get("inbox"), "inbox_gaveup": data.get("inbox_gaveup"),
        "units": data.get("units") or {},
        "day": (data.get("day") or {}).get("summary") or [],
        "errors": data.get("errors") or {},
    }
    return redact(out)


def _inbox_card(card: dict[str, Any]) -> dict[str, Any]:
    reason = card.get("reason") or {}
    given = reason.get("vars") or {}
    said = sorted((v for v in given.values() if isinstance(v, str) and v), key=len, reverse=True)
    human = (given.get("why") if isinstance(given.get("why"), str) else "") or (given.get("reason") if isinstance(given.get("reason"), str) else "") \
        or (said[0] if said else "") or card.get("why") or reason.get("code") or ""
    actions = card.get("actions") or []
    return _compact({
        "id": card.get("id"), "kind": card.get("kind"), "group": card.get("group"), "project": card.get("project"), "task": card.get("task"),
        "room_id8": _c8(card.get("room")), "room_status": card.get("room_status"), "waiting_min": card.get("waiting_min"),
        "code": reason.get("code") or card.get("state"), "reason": human[:400], "blocked_on": card.get("blocked_on"),
        "rounds": card.get("rounds") or None, "working": True if card.get("working") else None,
        "actions": [a.get("key") for a in actions if isinstance(a, dict) and a.get("on")],
        "blocked_actions": {a.get("key"): a.get("off") or a.get("why") or "" for a in actions if isinstance(a, dict) and not a.get("on")},
        "assumptions": len(card.get("assumptions") or []) or None,
    })


@mcp.tool()
def inbox() -> dict[str, Any]:
    """What waits for the owner (`GET /api/inbox`, the "Потребує мене" page): `cards` (merge / decide / ask / gave-up items:
    project, task, room_id8, `code`, the human `reason`, `waiting_min`, `actions` that can be taken now and `blocked_actions` with
    why not), `info` (assumptions and notes, same shape, `assumptions` = how many), `rig` (tasks the rig will act on: queued for
    a room, running, in review; `parent` names a stage's umbrella), `stopped` (tasks the rig opens no room on - the rig's own repository,
    a paused project, a task taken by hand; `stop` says which), `groups` counts and the `open` task counts by state."""
    data = _panel_get("/api/inbox")
    if not isinstance(data, dict) or "_error" in data or data.get("error"):
        return redact(data if isinstance(data, dict) else {"_error": "the panel answered something that is not an object"})
    return redact({
        "cards": [_inbox_card(c) for c in data.get("cards") or [] if isinstance(c, dict)],
        "info": [_inbox_card(c) for c in data.get("info") or [] if isinstance(c, dict)],
        "rig": [_compact({"project": r.get("project"), "task": r.get("task"), "state": r.get("state"), "code": (r.get("reason") or {}).get("code"),
                          "room_id8": _c8(r.get("room")), "parent": r.get("parent")}) for r in data.get("rig") or [] if isinstance(r, dict)],
        "stopped": [_compact({"project": r.get("project"), "task": r.get("task"), "stop": r.get("stop"), "parent": r.get("parent")})
                    for r in data.get("stopped") or [] if isinstance(r, dict)],
        "groups": data.get("groups") or {}, "count": data.get("count"), "open": data.get("open") or {},
    })


def _task_not_eligible(project: str, task: dict[str, Any]) -> list[dict[str, Any]]:
    """The reasons one open task of `/api/dash/tasks` gives for not getting a room: the owner hold (park, ladder, taken by hand ...), the
    file's own `blocked_on` / `depends_on`, the gate that judged it. Empty when the list says nothing against it."""
    why: list[dict[str, Any]] = []
    hold = task.get("owner_hold") or {}
    if hold:
        why.append({"code": hold.get("kind") or "owner_hold", "why": hold.get("reason") or ""})
    if task.get("blocked_on"):
        why.append({"code": "blocked_on", "why": str(task["blocked_on"])[:300]})
    if task.get("depends_on"):
        why.append({"code": "depends_on", "why": str(task["depends_on"])[:300]})
    cause = task.get("cause") or {}
    if cause.get("why"):
        why.append({"code": "cause:" + str(cause.get("gate") or cause.get("kind") or ""), "why": str(cause["why"])[:300]})
    return why


@mcp.tool()
def dispatch_why(project: Optional[str] = None) -> dict[str, Any]:
    """Why the dispatcher opens no room: the answer the panel already holds, no new source. `last` is rig-autodispatch's last decision
    (`/api/now` `why`: code, detail, age, active/max), `pool` the counts (eligible / held / other / open), `ready` the tasks it would
    take, `held_groups` its decision table (project, code, category, the human `line`, `unblock`, `count`, up to three example `tasks`),
    and `tasks` every open task of `GET /api/dash/tasks` that something holds, with its reasons (owner hold, blocked_on, depends_on,
    gate). The dispatcher names only three tasks per group: `held_groups[].count` can be larger than the tasks listed here.
    `project` narrows all of it (`components/pie-js` or `pie-js`)."""
    data = _panel_get("/api/now")
    if not isinstance(data, dict) or "_error" in data or data.get("error"):
        return redact(data if isinstance(data, dict) else {"_error": "the panel answered something that is not an object"})
    board = _panel_get("/api/dash/tasks")
    queue = data.get("queue") or {}
    out: dict[str, Any] = {
        "last": data.get("why") or {},
        "pool": queue.get("pool") or {},
        "ready": [r for r in queue.get("ready") or [] if isinstance(r, dict) and _project_matches(project, r.get("project"))],
        "held_groups": [_compact({k: g.get(k) for k in ("project", "code", "category", "line", "unblock", "raw", "count", "tasks")})
                        for g in queue.get("held") or [] if isinstance(g, dict) and _project_matches(project, g.get("project"))],
    }
    tasks_out = []
    if isinstance(board, dict) and "_error" not in board:
        for name, entry in board.items():
            if not isinstance(entry, dict) or not _project_matches(project, name):
                continue
            for task in entry.get("open") or []:
                reasons = _task_not_eligible(name, task) if isinstance(task, dict) else []
                if reasons:
                    tasks_out.append({"project": name, "task": task.get("id"), "severity": task.get("severity"), "why": reasons})
    else:
        out["tasks_error"] = (board or {}).get("_error", "no /api/dash/tasks answer") if isinstance(board, dict) else "no /api/dash/tasks answer"
    out["tasks"] = tasks_out
    return redact(out)


@mcp.tool()
def parks(project: Optional[str] = None, include_lifted: bool = False, include_closed: bool = False) -> dict[str, Any]:
    """The tasks parked for the owner (`GET /api/dash/task-parks`, the store `task-parks.json`): `{"parks": [{project, task, kind, why,
    cid, branch, at, active, holds, reason, closed, closed_why}]}`, newest first. `active` is true while the park is what holds the task; a
    park the owner lifted (`cleared_on`, an edit of the brief, a later approval) stays in the store and is listed only with `include_lifted=True`.
    A park whose task is done or gone is `closed` (`closed_why` "task done" / "task gone") and is listed only with `include_closed=True`.
    `holds` is the kind that holds the task now (may be another cause), `reason` its sentence."""
    data = _panel_get("/api/dash/task-parks" + ("?include_closed=1" if include_closed else ""))
    if not isinstance(data, dict) or "_error" in data or data.get("error"):
        return redact(data if isinstance(data, dict) else {"_error": "the panel answered something that is not an object"})
    rows = [p for p in data.get("parks") or [] if isinstance(p, dict) and _project_matches(project, p.get("project"))
            and (include_closed if p.get("closed") else (include_lifted or p.get("active")))]
    for p in rows:
        p["at_iso"] = _epoch_iso(p.get("at")) if p.get("at") else ""
        p["room_id8"] = _c8(p.get("cid"))
    return redact({"parks": rows, "count": len(rows)})


@mcp.tool()
def autodispatch_mode(mode: str) -> dict[str, Any]:
    """Set rig-autodispatch's mode: "off" (read nothing, do nothing), "dry" (decide and log,
    dispatch nothing) or "on" (actually dispatch). Writes the settings registry's `dispatch.mode`
    through the panel, the same door the /settings page uses, so the change lands in its history
    (who: mcp) and the owner can undo it there."""
    if mode not in ("off", "dry", "on"):
        return {"_error": f"mode must be off|dry|on, got {mode!r}"}
    return redact(_panel_post("/api/dash/settings", {"values": {"dispatch.mode": mode}, "who": "mcp"}))


_STAGE_DIR = "/tmp/rig-ops-stage"


@mcp.tool()
def run_patch(script_path: str, host: str, args: Optional[list[str]] = None, confirm: bool = False) -> dict[str, Any]:
    """Run a repo `rig/.<slug>.py` patch script on `host` by piping it to `python3 -`. If the
    script reads sibling files with a relative path (e.g. `../devtools-stacks/litellm/x.py`), those
    are staged first under /tmp/rig-ops-stage/ on the target host with the same relative layout, so
    the script's own path arithmetic still resolves. Returns the script's own output plus the md5
    of whatever it names as its target (best-effort, from a trailing `path` argument or the
    script's own printed md5). Scripts that only print "already installed"/"nothing to do" without
    writing anything do not need `confirm`; anything that writes needs `confirm=True`."""
    local_path = (REPO_ROOT / script_path.lstrip("/")).resolve()
    if REPO_ROOT not in local_path.parents and local_path != REPO_ROOT:
        return {"_error": f"{script_path!r} is not inside the repo"}
    if not local_path.exists():
        return {"_error": f"no such file: {local_path}"}
    text = local_path.read_text(encoding="utf-8")

    # Find `../`-relative imports/opens so their sources can be staged alongside the script.
    sibling_refs = set(re.findall(r"""['"](\.\./[\w./-]+)['"]""", text))
    stage_root = f"{_STAGE_DIR}/{local_path.stem}"
    stage_script = [f"mkdir -p {stage_root}"]
    for ref in sibling_refs:
        src = (local_path.parent / ref).resolve()
        if REPO_ROOT not in src.parents:
            continue
        rel_from_stage = ref  # same relative path, resolved from stage_root the same way
        dest = (Path(stage_root) / rel_from_stage).resolve()
        stage_script.append(f"mkdir -p {json.dumps(str(dest.parent))}")
        if src.exists():
            content = src.read_text(encoding="utf-8", errors="replace")
            marker = f"__RIGOPS_EOF_{hashlib.md5(str(dest).encode()).hexdigest()[:8]}__"
            stage_script.append(f"cat > {json.dumps(str(dest))} << '{marker}'\n{content}\n{marker}")

    dest_script_path = f"{stage_root}/{local_path.name}"
    marker = f"__RIGOPS_EOF_SCRIPT_{hashlib.md5(str(local_path).encode()).hexdigest()[:8]}__"
    stage_script.append(f"cat > {json.dumps(dest_script_path)} << '{marker}'\n{text}\n{marker}")

    if not confirm:
        # Detect whether the script is likely to write anything by looking for its own idempotency
        # markers; if uncertain, require confirm anyway.
        looks_readonly = bool(re.search(r"already installed|nothing to do", text))
        if not looks_readonly:
            return {"_error": "run_patch may write; call again with confirm=True (idempotent, "
                               "read-checking scripts still run once without writing when they "
                               "detect they're already installed)"}

    stage_result = run_remote(host, "\n".join(stage_script) + "\n", interpreter="bash", timeout=30)
    if stage_result["exit_code"] != 0:
        return redact({"_error": "staging failed", **stage_result})

    args_str = " ".join(json.dumps(a) for a in (args or []))
    run_result = run_remote(
        host, f"cd {json.dumps(stage_root)} && python3 {json.dumps(local_path.name)} {args_str}\n",
        interpreter="bash", timeout=120,
    )

    target_md5 = None
    if args:
        md5_check = run_remote(host, f"md5sum {json.dumps(args[0])} 2>/dev/null\n", interpreter="bash", timeout=15)
        if md5_check["exit_code"] == 0 and md5_check["stdout"].strip():
            target_md5 = md5_check["stdout"].split()[0]

    return redact({**run_result, "staged_at": stage_root, "target_md5": target_md5})


@mcp.tool()
def sh(host: str, script: str, timeout: int = 120, confirm: bool = False) -> dict[str, Any]:
    """Escape hatch: pipe arbitrary bash to `host` (one of: """ + ", ".join(sorted(HOSTS)) + """).
    A read-only script runs immediately. A script containing an obviously mutating command (rm,
    systemctl stop/restart, docker rm/restart/stop/kill, pct/qm stop/shutdown/destroy, git reset/
    checkout/stash, a `>` redirect, sed -i, mv, kill) requires confirm=True — it is refused
    otherwise, naming the pattern that matched."""
    matched = _looks_mutating(script)
    if matched and not confirm:
        return {"_error": f"script looks mutating (matched {matched!r}); call again with confirm=True"}
    return redact(run_remote(host, script, interpreter="bash", timeout=timeout))


# --------------------------------------------------------------------------------------------
# Proposals: task drafts in this same repo's docs/TASKS/ (proposed/ = draft, docs/TASKS/<id>.md =
# queued for rig-autodispatch, done/ = closed). See .claude/skills/rig-proposals/SKILL.md (on
# origin/future) for the full policy this only mechanises. Everything here runs local `git` against
# REPO_ROOT (this repo checkout, e.g. ~/Domains/free-llm-studio) — no ssh, no host.
# Branch model (README.md "Branches"): every change lands on `future`; `installed` (what the panel's canonical tree and CT 109's checkout
# follow) moves only through rig-ship; `main` only through rig/release-main. So reads go to origin/future, where the writes land (the local
# checkout "lags and is dirty" per that skill), and a write is a commit on top of origin/future in a detached temp worktree, pushed to
# future. When future held nothing unshipped (origin/installed was its tip, and the local `installed` agrees), the commit is recorded at
# once through rig-ship's own record step (`rig/rig-ship <sha> --yes`: a docs-only commit moves `installed` and refreshes both checkouts, so
# task_check reads it at once); otherwise it goes live with the next ship and the answer says so - a task edit never ships someone else's
# unshipped work.
# --------------------------------------------------------------------------------------------

_PROPOSAL_DIRS = {"proposed": "docs/TASKS/proposed", "queued": "docs/TASKS", "done": "docs/TASKS/done"}
_REQUIRED_FRONTMATTER_KEYS = {"id", "evidence", "acceptance"}
_DEV_LINE = "future"                   # where every change lands, and where the proposals are read
_LIVE_LINE = "installed"               # what is deployed; moved by rig-ship only


def _git_local(args: list[str], cwd: Optional[str] = None, timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=cwd or str(REPO_ROOT), capture_output=True, text=True, timeout=timeout,
    )


def _fetch_lines() -> None:
    _git_local(["fetch", "-q", "origin", f"+refs/heads/{_DEV_LINE}:refs/remotes/origin/{_DEV_LINE}",
                f"+refs/heads/{_LIVE_LINE}:refs/remotes/origin/{_LIVE_LINE}"])


def _rev(ref: str) -> str:
    r = _git_local(["rev-parse", "--verify", "-q", f"{ref}^{{commit}}"])
    return r.stdout.strip() if r.returncode == 0 else ""


def _show_origin(path: str) -> Optional[str]:
    r = _git_local(["show", f"origin/{_DEV_LINE}:{path}"])
    return r.stdout if r.returncode == 0 else None


def _ls_tree_origin(dirpath: str) -> list[str]:
    """Immediate .md children of dirpath on origin/future (non-recursive, so docs/TASKS itself does
    not also pick up proposed/'s or done/'s contents — those are subdirectory tree entries, which
    don't end in .md)."""
    r = _git_local(["ls-tree", "--name-only", f"origin/{_DEV_LINE}", "--", dirpath.rstrip("/") + "/"])
    if r.returncode != 0:
        return []
    return [line for line in r.stdout.splitlines() if line.endswith(".md")]


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """The front matter as a dict (dates stay the text they were written as) and the body; ({}, text)
    when there is none — callers treat an empty dict as "no usable frontmatter"."""
    return _taskfile.parse(text)


def _first_h1(body: str) -> str:
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return ""


def _load_proposal(pid: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Finds `pid` in whichever of proposed/queued/done currently has it, on origin/future. Returns
    (state, repo-relative path, full file text); all None if it isn't in any of the three."""
    _fetch_lines()
    for state, d in _PROPOSAL_DIRS.items():
        path = f"{d}/{pid}.md"
        text = _show_origin(path)
        if text is not None:
            return state, path, text
    return None, None, None


def _validate_frontmatter(fm: dict[str, Any], expected_id: str) -> Optional[str]:
    missing = _REQUIRED_FRONTMATTER_KEYS - set(fm)
    if missing:
        return f"frontmatter missing required key(s): {sorted(missing)}"
    if fm.get("id") != expected_id:
        return f"frontmatter id {fm.get('id')!r} does not match {expected_id!r}; id must stay stable"
    return None


_RIG_SHIP = os.path.join("rig", "rig-ship")


def _commit_and_record(wt: str, message: str, base: str) -> dict[str, Any]:
    """Commit what `fn` staged in the worktree `wt` (detached on origin/future at `base`), push it to future, then - when future held nothing
    unshipped (origin/installed was `base` and the local `installed` agrees) - record it the way a docs-only ship does: `rig/rig-ship <sha>
    --yes` (from the worktree, so it is that commit's own rig-ship) moves `installed` and refreshes the main checkout and CT 109's checkout.
    Otherwise the commit waits on future for the next ship, and the answer says so (`recorded` False). Nothing is copied from rig-ship: a
    refusal or a failed step comes back named, with the commit it made."""
    commit = _git_local(["commit", "-q", "-m", message], cwd=wt)
    if commit.returncode != 0:
        return {"_error": "git commit failed", "stderr": truncate(commit.stderr)}
    sha = _git_local(["rev-parse", "HEAD"], cwd=wt).stdout.strip()
    push = _git_local(["push", "-q", "origin", f"HEAD:refs/heads/{_DEV_LINE}"], cwd=wt)
    if push.returncode != 0:
        return {"_error": f"push of {sha[:8]} to origin/{_DEV_LINE} failed (moved since the fetch? retry): nothing changed",
                "commit": sha, "stderr": truncate(push.stderr)}
    live, local = _rev(f"origin/{_LIVE_LINE}"), _rev(_LIVE_LINE)
    if live != base or local != live:
        return {"commit": sha, "recorded": False,
                "note": f"pushed to {_DEV_LINE}; not live yet: {_DEV_LINE} holds commits not shipped yet (origin/{_LIVE_LINE} {live[:8]}, local "
                        f"`{_LIVE_LINE}` {local[:8]}, {_DEV_LINE} was {base[:8]}), so it goes live with the next rig-ship"}
    ship = subprocess.run([os.path.join(wt, _RIG_SHIP), sha, "--yes"], cwd=wt, capture_output=True, text=True, timeout=600,
                          stdin=subprocess.DEVNULL)
    if ship.returncode != 0:
        return {"_error": f"rig-ship did not record {sha[:8]} (exit {ship.returncode}): it is on {_DEV_LINE}, but `installed` and the checkouts "
                          f"may not have moved; run `rig/rig-ship {sha} --yes` from a worktree of the repo to finish",
                "commit": sha, "output": truncate((ship.stdout or "")[-1500:] + (ship.stderr or "")[-500:])}
    return {"commit": sha, "recorded": True}


def _with_temp_worktree(fn):
    """Fetch origin, add a detached temp worktree on origin/future, hand its filesystem path and that commit to `fn`, and always remove the
    worktree afterward — whether `fn` succeeds, returns an error dict, or raises. The local checkout (REPO_ROOT itself) is never touched."""
    _fetch_lines()
    base = _rev(f"origin/{_DEV_LINE}")
    if not base:
        return {"_error": f"origin has no `{_DEV_LINE}` branch (README.md \"Branches\"): nothing was written"}
    tmp = tempfile.mkdtemp(prefix="rig-ops-proposal-")
    add = _git_local(["worktree", "add", "--detach", "-q", tmp, base])
    if add.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        return {"_error": "git worktree add failed", "stderr": truncate(add.stderr)}
    try:
        return fn(tmp, base)
    finally:
        _git_local(["worktree", "remove", "--force", tmp])
        shutil.rmtree(tmp, ignore_errors=True)


@mcp.tool()
def proposals(state: str = "proposed", area: Optional[str] = None, author: Optional[str] = None,
              severity: Optional[str] = None) -> dict[str, Any]:
    """List proposal-state task files from origin/future. `state` is "proposed" (drafts awaiting
    triage), "queued" (docs/TASKS' own top level — what rig-autodispatch picks up) or "done"
    (closed, with a verdict). Returns a compact table sorted by severity then age: id, severity,
    generated_by, proposed_on, and "problem" (the file's own H1 heading, which is the one-line
    problem sentence a human should read instead of the whole file).
    Filters: `area` matches the id's `rig-<area>-`/`<area>-` prefix or its `project:` frontmatter;
    `author` matches the start of `generated_by` (e.g. "owner" catches owner/owner-request/
    owner-report); `severity` matches exactly."""
    if state not in _PROPOSAL_DIRS:
        return {"_error": f"state must be one of {sorted(_PROPOSAL_DIRS)}"}
    _fetch_lines()
    rows = []
    for path in _ls_tree_origin(_PROPOSAL_DIRS[state]):
        pid = Path(path).stem
        text = _show_origin(path)
        if text is None:
            continue
        fm, body = _parse_frontmatter(text)
        if area and not (pid.startswith(f"rig-{area}-") or pid.startswith(f"{area}-")
                          or fm.get("project") == area):
            continue
        if author and not str(fm.get("generated_by", "")).startswith(author):
            continue
        if severity and fm.get("severity") != severity:
            continue
        rows.append({
            "id": pid,
            "severity": fm.get("severity", ""),
            "generated_by": fm.get("generated_by", ""),
            "proposed_on": fm.get("proposed_on", ""),
            "problem": _first_h1(body) or pid,
        })
    rows.sort(key=lambda r: (_taskfile.severity_rank(r["severity"], 9),r["proposed_on"] or ""))
    return redact({"state": state, "rows": rows, "count": len(rows)})


@mcp.tool()
def proposal(id: str) -> dict[str, Any]:
    """One proposal's full text (from origin/future, wherever it currently lives — proposed/, queued
    or done) plus its frontmatter parsed as a dict."""
    state, path, text = _load_proposal(id)
    if text is None:
        return {"_error": f"no proposal {id!r} in proposed/, docs/TASKS/ or done/ on origin/future"}
    fm, _body = _parse_frontmatter(text)
    return redact({"id": id, "state": state, "path": path, "frontmatter": fm, "text": text})


@mcp.tool()
def proposal_edit(id: str, new_text: str, message: str) -> dict[str, Any]:
    """Replace one proposal's file content in place (wherever it currently lives), through a temp
    worktree on origin/future: write, commit `message`, push it to future and, when future held nothing unshipped, record it with rig-ship
    (moves `installed`, refreshes the checkouts, so task_check reads it at once; otherwise `recorded` is False and it goes live with the next
    ship). Refuses if `new_text`'s
    frontmatter doesn't parse, drops `id`/`evidence`/`acceptance`, or changes `id` — the id must
    stay stable; rename by superseding instead. Returns the pushed commit hash."""
    fm, _ = _parse_frontmatter(new_text)
    if not fm:
        return {"_error": "new_text has no parseable frontmatter"}
    err = _validate_frontmatter(fm, id)
    if err:
        return {"_error": err}
    _state, path, old_text = _load_proposal(id)
    if path is None:
        return {"_error": f"no existing proposal {id!r} to edit"}
    if old_text == new_text:
        return {"_error": "new_text is identical to what's already on origin/future; nothing to commit"}

    def _do(wt: str, base: str) -> dict[str, Any]:
        full = os.path.join(wt, path)
        with open(full, "w", encoding="utf-8", newline="\n") as f:
            f.write(new_text)
        add = _git_local(["add", path], cwd=wt)
        if add.returncode != 0:
            return {"_error": "git add failed", "stderr": truncate(add.stderr)}
        done = _commit_and_record(wt, message, base)
        return done if "_error" in done else dict(done, path=path)

    return redact(_with_temp_worktree(_do))


@mcp.tool()
def proposal_decide(id: str, decision: str, outcome: str, superseded_by: Optional[str] = None,
                     confirm: bool = False) -> dict[str, Any]:
    """Act on one proposal through a temp worktree on origin/future (commit, push to future, and the rig-ship record when nothing else
    waits to ship):
    "promote" `git mv`s proposed/<id>.md to docs/TASKS/<id>.md unchanged, so rig-autodispatch picks
    it up. "done"/"rejected"/"superseded" `git mv` it to docs/TASKS/done/<id>.md and set its
    frontmatter `status` to the decision and `outcome` to the given text (`superseded` also needs
    `superseded_by`). Refuses "rejected" on an owner-authored draft (`generated_by` starting with
    "owner") unless `confirm=True` — ask the owner instead of rejecting their own request quietly.
    Returns the pushed commit hash."""
    if decision not in ("promote", "done", "rejected", "superseded"):
        return {"_error": "decision must be one of promote|done|rejected|superseded"}
    if decision == "superseded" and not superseded_by:
        return {"_error": "decision=superseded needs superseded_by"}
    state, path, text = _load_proposal(id)
    if text is None:
        return {"_error": f"no proposal {id!r} found"}
    fm, body = _parse_frontmatter(text)

    if decision == "rejected" and str(fm.get("generated_by", "")).startswith("owner") and not confirm:
        return {
            "_error": f"refusing to reject an owner-authored draft (generated_by="
                      f"{fm.get('generated_by')!r}) without confirm=True — ask the owner instead",
        }
    if decision == "promote" and state != "proposed":
        return {"_error": f"{id!r} is not in proposed/ (state={state}); only a draft can be promoted"}

    if decision == "promote":
        dest = f"docs/TASKS/{id}.md"
        new_text = None  # unchanged
    else:
        new_text = _taskfile.set_fields(text, {"status": decision, "outcome": outcome,
                                               "superseded_by": superseded_by if decision == "superseded" else None})
        dest = f"docs/TASKS/done/{id}.md"

    def _do(wt: str, base: str) -> dict[str, Any]:
        mv = _git_local(["mv", path, dest], cwd=wt)
        if mv.returncode != 0:
            return {"_error": "git mv failed", "stderr": truncate(mv.stderr)}
        if new_text is not None:
            with open(os.path.join(wt, dest), "w", encoding="utf-8", newline="\n") as f:
                f.write(new_text)
            add = _git_local(["add", dest], cwd=wt)
            if add.returncode != 0:
                return {"_error": "git add failed", "stderr": truncate(add.stderr)}
        done = _commit_and_record(wt, f"triage: {decision} {id}", base)
        return done if "_error" in done else dict(done, **{"from": path, "to": dest})

    return redact(_with_temp_worktree(_do))


@mcp.tool()
def proposals_search(text: str) -> dict[str, Any]:
    """Grep `text` (case-insensitive) across every proposal in proposed/, queued and done on
    origin/future, to spot duplicates before triaging one. Returns matching ids grouped by state."""
    _fetch_lines()
    out: dict[str, list[str]] = {}
    needle = text.lower()
    for state, d in _PROPOSAL_DIRS.items():
        ids = []
        for path in _ls_tree_origin(d):
            body = _show_origin(path) or ""
            if needle in body.lower():
                ids.append(Path(path).stem)
        out[state] = ids
    return redact(out)


@mcp.tool()
def project_hold(project: str, who: str, hours: float = 4, why: str = "", pause_rooms: bool = False) -> dict[str, Any]:
    """Stop a whole project: the rig opens no room in `project` while the hold lasts (the dispatcher skips it with
    one line, and fix rounds, heirs and resumes refuse every task of it), the same hold as `task_hold` over every
    task at once. Use it to take a project by hand or to freeze it without turning dispatch off for the rig. With
    `pause_rooms=True` the rig-started rooms already running there are paused too (card note; reviewers and rooms
    you started yourself are not); by default they run on. `hours` defaults to 4, at most 72; it lapses by itself.
    A project already held by someone else is refused. Posted to `/api/dash/project` (action `hold`); it shows in
    `task_holds()` with task `*`. `project_release` gives it back."""
    if not (project and who):
        return {"_error": "project and who are both required"}
    return redact(_panel_post("/api/dash/project", {"action": "hold", "project": project, "who": who, "hours": hours,
                                                    "why": why, "pause_rooms": bool(pause_rooms)}))


@mcp.tool()
def project_release(project: str) -> dict[str, Any]:
    """Give a held project back (`project_hold`'s other half). Rooms the hold paused stay paused: resume them from
    the panel or with `room_action(cid, "continue")`. Posted to `/api/dash/project` (action `release`)."""
    if not project:
        return {"_error": "project is required"}
    return redact(_panel_post("/api/dash/project", {"action": "release", "project": project}))


@mcp.tool()
def automerge_reset(project: str, who: str = "owner") -> dict[str, Any]:
    """Reset a project's auto-merge breaker. The breaker trips when the project's base goes red with failures an automatic merge added, or when
    the owner reverts an automatic merge from its card; while it is tripped every mergeable task of the project is an owner merge card with the
    reason. It also clears itself when the base is green on a later head, so a reset is for the owner who has looked and decided to let
    auto-merge go on. Answers `{"ok": true, "reset": <the trip that was in force, or null when there was none>}`. Posted to `/api/dash/project`
    (action `automerge_reset`). Not a task hold: `project_hold` and `project_release` are about rooms."""
    if not project:
        return {"_error": "project is required"}
    return redact(_panel_post("/api/dash/project", {"action": "automerge_reset", "project": project, "who": who or "owner"}))


# --------------------------------------------------------------------------------------------
# Tasks: the panel's one door of the queue. Nothing here knows a rule of what makes a task ready: the check is `rigcore.common.taskready`, run by the panel
# against the project's own tree (`taskedit.read_form`, `taskwrite.add_task_write`); this returns its findings, each as a code and a sentence.
# --------------------------------------------------------------------------------------------

_PROJECT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@/-]{0,80}$")
_TASK_ID = _taskfile.TASK_ID_RE
_TASK_FIELDS = ("evidence", "estimate_h", "priority", "source", "files", "new_files", "check", "check_expect", "steps", "assumptions")


def _findings_view(rows: Any) -> list[dict[str, Any]]:
    """The panel's findings (`code`, `detail`, `note`, `text` in both languages) as `{code, detail, note, message}` with the English sentence."""
    out = []
    for row in rows or []:
        if isinstance(row, dict):
            text = row.get("text") if isinstance(row.get("text"), dict) else {}
            out.append({"code": row.get("code"), "detail": row.get("detail") or {}, "note": bool(row.get("note")), "message": text.get("en") or row.get("code")})
    return out


def _task_answer(data: Any) -> dict[str, Any]:
    """What a task tool returns: the panel's answer reduced to `ok`, `ready` (no refusal among the findings), the findings, and where the file is or went."""
    if not isinstance(data, dict):
        return {"ok": False, "error": "the panel answered something that is not an object"}
    if data.get("_error"):
        return redact(data)
    findings = _findings_view(data.get("findings") if "findings" in data else data.get("ready"))
    #  is a verdict only when the panel ran the check: an answer with no findings AND an error (a write that could not land, a bad request) is not "ready".
    checked = "findings" in data or "ready" in data
    out: dict[str, Any] = {"ok": bool(data.get("ok")), "ready": checked and not [f for f in findings if not f["note"]], "findings": findings}
    for key in ("id", "path", "state", "queue", "dry_run", "error", "code"):
        if data.get(key) not in (None, ""):
            out[key] = data[key]
    return redact(out)


@mcp.tool()
def task_check(project: str, task: str) -> dict[str, Any]:
    """Whether a room could carry out an existing task (proposed or queued) on its own: the panel's readiness check, run on the task's file in the project's
    tree (`GET /api/dash/task-edit`). `ready` is false when any finding is not a `note`; each finding is a `code`, its named `detail` and the sentence
    (`message`) that says what to change. A note (the size) never refuses. To check a task you have not filed yet, use `task_propose(..., dry_run=True)`."""
    if not _PROJECT_NAME.match(project or "") or not _TASK_ID.match(task or ""):
        return {"ok": False, "error": "project is a name such as components/pie-js; task is a task id"}
    data = _panel_get(f"/api/dash/task-edit?project={project}&task={task}")
    answer = _task_answer(data)
    if isinstance(data, dict) and data.get("ok"):
        answer["state"], answer["path"] = data.get("state"), data.get("path")
    return answer


@mcp.tool()
def room_result(cid: str) -> dict[str, Any]:
    """Persist and return a room's outcome, last agent message and changed files. A full room id also works after its conversation/project was cleaned up. Download full messages, git history and actual files with room_download."""
    if not _FULL_CID.fullmatch(cid or ""):
        row, refused = _room_row(cid)
        if refused:
            return redact(refused)
        cid = row["cid"]
    answer = _panel_post("/api/dash/agent-work", {"action": "result", "cid": cid}, timeout=180)
    if not isinstance(answer, dict) or not answer.get("ok"):
        return redact(answer)
    result = answer["result"]
    return redact(dict(ok=True, cid=cid, room=result.get("room"), outcome=result.get("outcome"),
                       outcome_note=result.get("outcome_note"), last_message=result.get("last_message"), branch=result.get("branch"),
                       changes=[{k: v for k, v in c.items() if k != "diff"} for c in result.get("changes", [])],
                       artifact_bytes=result["artifact_bytes"], artifact_sha256=result["artifact_sha256"]))


@mcp.tool()
def room_download(cid: str, directory: Optional[str] = None) -> dict[str, Any]:
    """Download the actual result tar.gz to this MCP host (default: a fresh temp directory). Verifies SHA-256 and returns a local path; does not extract or execute files. Archive includes room.json, git bundles and trees/<index>/ source files."""
    info = room_result(cid)
    if not isinstance(info, dict) or not info.get("ok"):
        return info
    cid, digest = info["cid"], info["artifact_sha256"]
    # Bounded transfer: report oversized artifacts for an explicit git/file transfer instead.
    if info["artifact_bytes"] > 512 * 1024 * 1024:
        return {"ok": False, "error": "artifact exceeds 512 MiB; retrieve its git branch/files directly", "cid": cid}
    data, offset = bytearray(), 0
    while offset < info["artifact_bytes"]:
        got = _panel_post("/api/dash/agent-work", {"action": "download", "cid": cid, "offset": offset, "sha256": digest}, timeout=60)
        if not isinstance(got, dict) or not got.get("ok"):
            return redact(got)
        try:
            part = base64.b64decode(got["data"], validate=True)
            if not part or got["next_offset"] != offset + len(part) or got.get("sha256") != digest:
                raise ValueError("invalid artifact chunk")
        except (ValueError, KeyError) as error:
            return {"ok": False, "error": str(error)}
        data.extend(part)
        offset += len(part)
        if offset > info["artifact_bytes"]:
            return {"ok": False, "error": "artifact size changed"}
    if hashlib.sha256(data).hexdigest() != digest:
        return {"ok": False, "error": "artifact checksum mismatch"}
    folder = Path(directory).expanduser().resolve() if directory else Path(tempfile.mkdtemp(prefix="agent-result-"))
    target = folder / (cid + "-" + digest[:12] + ".tar.gz")
    if target.exists():
        return {"ok": False, "error": "destination already exists", "path": str(target)}
    _artifact_fs.atomic_write(str(target), bytes(data), mode=0o600)
    return {"ok": True, "cid": cid, "path": str(target), "bytes": len(data), "sha256": digest}


@mcp.tool()
def task_upload(project: str, files: list[dict[str, str]]) -> dict[str, Any]:
    """Copy selected local files from this MCP host into an explicitly temporary project before any room starts. Each item is {source: absolute local file, path: new relative project path}. At most 100 files/16 MiB per call; server policy can impose a smaller limit. Existing paths are never overwritten. SHA-256 is verified and files committed as an input baseline. Never include credentials or sensitive data; uploaded input may reach model providers."""
    if not _PROJECT_NAME.fullmatch(project or ""):
        return {"ok": False, "error": "a project name is required"}
    if not isinstance(files, list) or not 1 <= len(files) <= 100:
        return {"ok": False, "error": "files must contain 1 to 100 source/path objects"}
    batch, total, destinations = [], 0, set()
    try:
        for item in files:
            if not isinstance(item, dict) or not isinstance(item.get("source"), str) or not isinstance(item.get("path"), str):
                raise ValueError("each file needs source and path strings")
            source, target = Path(item["source"]).expanduser(), item["path"]
            if not source.is_absolute() or source.is_symlink() or not source.is_file():
                raise ValueError("source must be an absolute regular file, not a symlink")
            parts = target.split("/")
            if not target or "\\" in target or any(p in {"", ".", "..", ".git"} for p in parts) or target in destinations:
                raise ValueError("destination must be a unique relative path without .git or traversal")
            remaining = 16 * 1024 * 1024 - total
            with source.open("rb") as stream:
                data = stream.read(remaining + 1)
            total += len(data)
            if total > 16 * 1024 * 1024:
                raise ValueError("upload exceeds 16 MiB per call")
            destinations.add(target)
            batch.append({"path": target, "data": base64.b64encode(data).decode("ascii"), "sha256": hashlib.sha256(data).hexdigest()})
    except (OSError, ValueError) as error:
        return {"ok": False, "error": str(error)}
    answer = _panel_post("/api/dash/agent-work", {"action": "upload", "project": project, "files": batch}, timeout=180)
    return redact(answer if isinstance(answer, dict) else {"ok": False, "error": "panel returned an invalid upload response"})


@mcp.tool()
def task_queue(project: str, task: str) -> dict[str, Any]:
    """Move an existing proposed task into the project queue through the panel's readiness gate. Refusals include all readiness findings; this never uses the owner's `anyway` override."""
    if not _PROJECT_NAME.match(project or "") or not _TASK_ID.match(task or ""):
        return {"ok": False, "error": "project is a name such as components/pie-js; task is a task id"}
    answer = _panel_post("/api/dash/task-edit", {"action": "apply", "project": project, "task": task, "to": "queue"}, timeout=60)
    return redact(answer if isinstance(answer, dict) else {"ok": False, "error": "panel returned an invalid queue response"})


@mcp.tool()
def task_dispatch(project: str, task: str) -> dict[str, Any]:
    """Ask the panel to start a room for an existing open task. Uses the ordinary dispatch gates and default lane; it never applies an owner override, skips readiness, or changes project priority. Refusals include the panel's gate and explanation. The returned room id can be passed to `room` and `room_action` for follow-up."""
    if not _PROJECT_NAME.match(project or "") or not _TASK_ID.match(task or ""):
        return {"ok": False, "error": "project is a name such as components/pie-js; task is a task id"}
    answer = _panel_post("/api/dash/task", {"action": "dispatch", "project": project, "task": task, "agent_result": True}, timeout=60)
    return redact(answer if isinstance(answer, dict) else {"ok": False, "error": "panel returned an invalid dispatch response"})


@mcp.tool()
def room_wait(cid_or_prefix: str, timeout_seconds: int = 240, poll_seconds: int = 20) -> dict[str, Any]:
    """Wait in a bounded MCP call for a room to finish or need owner attention. Polls the panel every 5–60 seconds (default 20); maximum wait is 240 seconds. A timeout is not a failure: inspect `room()` or call again later. This is bounded polling, not a push notification."""
    if not cid_or_prefix:
        return {"ok": False, "error": "a room id or prefix is required"}
    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int) or not 1 <= timeout_seconds <= 240:
        return {"ok": False, "error": "timeout_seconds must be from 1 to 240"}
    if isinstance(poll_seconds, bool) or not isinstance(poll_seconds, int) or not 5 <= poll_seconds <= 60:
        return {"ok": False, "error": "poll_seconds must be from 5 to 60"}
    deadline = time.monotonic() + timeout_seconds
    while True:
        row, refused = _room_row(cid_or_prefix)
        if refused:
            return redact({"ok": False, **refused})
        status = str(row.get("status") or "").lower()
        next_actor = str(row.get("next_actor") or "").lower()
        if status in {"finished", "error", "stopped", "abandoned"}:
            return redact({"ok": True, "done": True, "room": row})
        if next_actor in {"owner", "person", "user"} or status in {"paused", "stuck"}:
            return redact({"ok": True, "done": False, "needs_attention": True, "room": row})
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return redact({"ok": True, "done": False, "timed_out": True, "room": row})
        time.sleep(min(poll_seconds, remaining))


@mcp.tool()
def temporary_project_create(name_hint: str) -> dict[str, Any]:
    """Create an explicitly temporary agent-* git project. After all its rooms finish, Rig saves messages/files/git results outside the project, then removes it after the configured 30-60 minute grace (default 45). Saved results remain downloadable by full room id."""
    hint = re.sub(r"[^a-z0-9]+", "-", str(name_hint or "").lower()).strip("-")[:20].strip("-") or "work"
    name = "agent-%s-%s" % (hint, secrets.token_hex(4))
    preview = _panel_post("/api/dash/new-project", {"action": "preview", "name": name}, timeout=60)
    if not isinstance(preview, dict) or not preview.get("ok"):
        return redact(preview if isinstance(preview, dict) else {"ok": False, "error": "panel returned an invalid project preview"})
    plan = preview.get("plan") if isinstance(preview.get("plan"), dict) else {}
    digest = plan.get("digest")
    if not digest:
        return redact({"ok": False, "error": "project preview did not return a create digest", "preview": preview})
    created = _panel_post("/api/dash/new-project", {"action": "create", "name": name, "confirm": digest, "temporary": True}, timeout=90)
    if isinstance(created, dict) and created.get("ok"):
        created["temporary"] = True
        created.setdefault("cleanup_minutes", 45)
        created["artifacts_retained"] = True
    return redact(created if isinstance(created, dict) else {"ok": False, "error": "panel returned an invalid project creation response"})


@mcp.tool()
def task_propose(project: str, fields: dict[str, Any], dry_run: bool = False) -> dict[str, Any]:
    """File a task in a project's `docs/TASKS/proposed/`, through the panel's one door: the panel runs the readiness check on the file as it would be written and
    refuses it with every reason (a code and a sentence each) or commits it in the project's tree as the owner's commit path does. Never write a task file by hand.
    `fields`: `title` and `acceptance` (required), `goal` (the body under the title), `severity` (critical, major, moderate, minor), `evidence` (a list of strings),
    `estimate_h`, `priority`, `source`, `files`, `check`, `depends_on` (a list or a comma-separated text), `parent`, and `id` when the project names its tasks
    by its own pattern (the skill says which; without it the id is made from the project's own numbering and the title). Read
    `.claude/skills/rig-task-writing/SKILL.md` first. `dry_run=True` answers what a real call would, writes nothing."""
    if not _PROJECT_NAME.match(project or ""):
        return {"ok": False, "error": "project is a name such as components/pie-js"}
    if not isinstance(fields, dict) or not str(fields.get("title") or "").strip() or not str(fields.get("acceptance") or "").strip():
        return {"ok": False, "error": "fields needs a title and an acceptance"}
    similar = [] if dry_run else _similar_recent(project, fields)
    depends = fields.get("depends_on")
    extra = {key: fields[key] for key in _TASK_FIELDS if key in fields}
    extra.setdefault("source", "agent")
    extra["generated_by"] = "agent"                  # an agent's task is never the owner's own: the triage never rejects an owner's task without asking
    body = {"project": project, "id": str(fields.get("id") or ""), "title": fields["title"], "goal": fields.get("goal") or "", "acceptance": fields["acceptance"],
            "severity": fields.get("severity") or "moderate", "parent": fields.get("parent") or "",
            "depends_on": ", ".join(str(item) for item in depends) if isinstance(depends, (list, tuple)) else (depends or ""),
            "strict": True, "dry_run": bool(dry_run), "fields": extra}
    answer = _task_answer(_panel_post("/api/dash/add-task", body, timeout=60))
    if similar and isinstance(answer, dict):
        answer["similar_recent"] = similar[0] if len(similar) == 1 else similar
    return answer


def _title_slug(text: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")


def _similar_recent(project: str, fields: dict[str, Any]) -> list[str]:
    """The recently closed tasks of `project` whose id IS this task's id or ends in its title's slug (exact, never a substring): told in the answer
    so the caller can look at that task's result, never a reason not to file the task. Best effort: a panel that does not answer gives []."""
    wanted = {_title_slug(fields.get("title")), _title_slug(fields.get("id"))} - {""}
    try:
        rows = ((_panel_get("/api/dash/tasks?project=%s" % project) or {}).get(project) or {}).get("done_recent") or []
    except Exception:                                    # noqa: BLE001 - only a mention; the task is filed either way
        return []
    out = []
    for row in rows:
        done = str((row or {}).get("id") or "").strip() if isinstance(row, dict) else ""
        if done and any(done == w or done.endswith("-" + w) for w in wanted):
            out.append(done)
    return out


if __name__ == "__main__":
    if "--check" in sys.argv[1:]:                       # `rig-ops --check`: the file loaded (hosts.toml, rig.conf, the rig's task and mask modules) - what a launcher asks before it serves
        print("rig-ops ok: %d hosts, %d log sources, panel %s (%s)"
              % (len(HOSTS), len(LOGS_CFG), "local" if panel_local() else "ssh", _panel_address()))
        sys.exit(0)
    if "--http" in sys.argv[1:]:                        # the server route: the same tools over streamable-http, one bearer
        if not SERVE_TOKEN:
            sys.exit("rig-ops: no token for the http route (%s holds no RIG_OPS_TOKEN and the "
                     "environment names none); refusing to serve an unauthenticated route" % SERVE_TOKEN_FILE)
        if _SERVE_VERIFIER is None:
            sys.exit("rig-ops: this SDK cannot check a bearer token (%s); refusing to serve an "
                     "unauthenticated route" % (SERVE_AUTH_ERROR or "no token verifier available"))
        if SERVE_AUTH_ERROR:
            sys.exit("rig-ops: bearer check unavailable (%s)" % SERVE_AUTH_ERROR)
        mcp.run(transport="streamable-http")
        sys.exit(0)
    mcp.run()
