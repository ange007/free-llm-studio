import asyncio
import difflib
import json
import os
import re
import sys
import time

import requests
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent, Tool

# The application host's ServerKit API. No literal fallback, and this one is not a style point:
# `_login()` below posts SERVERKIT_EMAIL and SERVERKIT_PASSWORD to whatever this names. A fresh rig
# that inherited another rig's address here would send that rig's owner its credentials, silently.
# `rig-stack-env` declares the name in /opt/stacks/serverkit-mcp/.env for the owner to fill in
# (rig-host-29).
BASE_URL = os.environ.get("SERVERKIT_BASE_URL", "")
EMAIL = os.environ["SERVERKIT_EMAIL"]
PASSWORD = os.environ["SERVERKIT_PASSWORD"]

_token = {"access": None, "refresh": None, "exp": 0.0}


def _login():
    if not BASE_URL:
        raise RuntimeError(
            "SERVERKIT_BASE_URL is not set: name this rig's ServerKit API in "
            "/opt/stacks/serverkit-mcp/.env. Refusing to guess — the guess would be another "
            "rig's application host, and this call carries a password.")
    r = requests.post(
        f"{BASE_URL}/auth/login",
        json={"email": EMAIL, "password": PASSWORD},
        timeout=10,
    )
    r.raise_for_status()
    d = r.json()
    _token["access"] = d["access_token"]
    _token["refresh"] = d["refresh_token"]
    _token["exp"] = time.time() + 800


def _refresh():
    r = requests.post(
        f"{BASE_URL}/auth/refresh",
        headers={"Authorization": f"Bearer {_token['refresh']}"},
        timeout=10,
    )
    if r.status_code != 200:
        _login()
        return
    d = r.json()
    _token["access"] = d["access_token"]
    _token["exp"] = time.time() + 800


def _headers():
    if not _token["access"] or time.time() > _token["exp"]:
        if _token["refresh"]:
            _refresh()
        else:
            _login()
    return {"Authorization": f"Bearer {_token['access']}"}


def _get(path):
    r = requests.get(f"{BASE_URL}{path}", headers=_headers(), timeout=15)
    r.raise_for_status()
    return r.json()


def _post(path, payload=None):
    r = requests.post(f"{BASE_URL}{path}", headers=_headers(), json=payload or {}, timeout=30)
    if not r.ok:
        return {"error": True, "status": r.status_code, "detail": r.text}
    return r.json()


def _tools_wanted(query):
    """The tool names a `?tools=a,b` URL query asks to list, or None for all of them. Pure.

    rig-canvas-2026-10-03-the-fixed-prefix-fills-the-condenser-window: a worker room's MCP entry carries
    the tools its profile keeps in its URL, so the 34 schemas a room never calls stop riding on every
    request. Only the listing is narrowed; a call by name still reaches any tool.
    """
    from urllib.parse import parse_qs
    raw = ",".join(parse_qs(query or "").get("tools") or [])
    names = {name.strip() for name in raw.split(",") if name.strip()}
    return names or None


def _query_value(query, name):
    """The first value of `?name=` in a URL query, "" when absent. Pure."""
    from urllib.parse import parse_qs
    return ((parse_qs(query or "").get(name) or [""])[0]).strip()


# Rare tools behind one proxy (rig-canvas-2026-10-06-tools-on-demand-a-room-asks-for-a-tool-set-and-rare-tools-sit-behind-one-proxy).
# A room's entry may carry `?proxy=1` next to `?tools=`: the tools it does not list stay reachable through two tools of this server,
# `find_tool(query)` (the hidden tools matching the words, with their schemas) and `call_tool(name, args)` (one of them, its args checked
# against the real schema here, so a mistake comes back as a precise sentence). A call by name always worked; what a room lacked was
# the schema to make it with. The pair is listed only when the listing is narrowed AND the entry asks for it, and it is answered in
# `_ProfiledServer._handle_call_tool`, ahead of the tool manager, so a proxied call passes the same library guard as a direct one.
# An MCP tool, not a canvas client tool: a client tool answers "dispatched to client" and nothing else, and its name binds one schema.
PROXY_FIND = "find_tool"
PROXY_CALL = "call_tool"
PROXY_NAMES = (PROXY_FIND, PROXY_CALL)
_FIND_LIMIT = 4                 # schemas returned per find_tool call: a schema enters the room's context only when asked for
_JSON_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict, "null": type(None)}


def proxy_wanted(query):
    """Whether the URL query asks for the find/call pair (`?proxy=1`). Pure."""
    return _query_value(query, "proxy").lower() in ("1", "true", "yes")


def _bare(name):
    name = str(name or "")
    return name[len(_PREFIX):] if name.startswith(_PREFIX) else name


def hidden_tools(tools, wanted):
    """The tools (`{name, description, parameters}`) a listing narrowed to `wanted` leaves out, by name. Pure."""
    shown = {_bare(n) for n in (wanted or ())}
    return sorted((t for t in tools if _bare(t["name"]) not in shown and _bare(t["name"]) not in PROXY_NAMES), key=lambda t: t["name"])


def proxy_specs(hidden_names):
    """The two tool definitions the listing adds. The find tool says how many tools are hidden and of what kind, not their names: 28 names cost
    about 450 characters on every call, and `find_tool` with no words returns them once, when a room wants them. Pure."""
    return [
        {"name": PROXY_FIND,
         "description": "%d more ServerKit tools are not in your list (app and compose control, PHP and migration runs, demos, logs, host memory). "
                        "find_tool(query) returns those matching the words, with their schemas; "
                        "an empty query lists them all." % len(hidden_names),
         "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "description": "words from a tool's name or purpose"}}}},
        {"name": PROXY_CALL,
         "description": "Call one of those tools. name: from find_tool. args: its arguments exactly as its schema names them.",
         "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}, "args": {"type": "object"}}, "required": ["name"]}},
    ]


def _plain(schema):
    """`schema` without the `title` strings pydantic adds to every node (a property NAMED title keeps its schema). Pure."""
    if isinstance(schema, dict):
        return {k: _plain(v) for k, v in schema.items() if not (k == "title" and isinstance(v, str))}
    if isinstance(schema, list):
        return [_plain(v) for v in schema]
    return schema


def find_hidden(tools, wanted, query, limit=_FIND_LIMIT):
    """The answer of `find_tool`, as a dict. No words in `query`: every hidden tool with its first sentence. Words: the best `limit`
    hidden tools by hits in the name (3) or the description (1), each with its full schema; the rest are named. Pure."""
    hidden = hidden_tools(tools, wanted)
    words = [w for w in re.findall(r"[a-z0-9]+", str(query or "").lower()) if len(w) > 1]
    if not words:
        return {"hidden": [{"name": t["name"], "what": str(t.get("description") or "").strip().split("\n")[0][:90]} for t in hidden]}
    scored = []
    for t in hidden:
        name, text = t["name"].lower(), str(t.get("description") or "").lower()
        score = sum(3 if w in name else (1 if w in text else 0) for w in words)
        if score:
            scored.append((-score, t["name"], t))
    scored.sort(key=lambda row: row[:2])
    best = [row[2] for row in scored[:limit]]
    out = {"matches": [{"name": t["name"], "description": t.get("description") or "", "parameters": _plain(t.get("parameters") or {})}
                       for t in best]}
    rest = [t["name"] for t in hidden if t not in best]
    if rest:
        out["other_hidden"] = rest
    if not best:
        out["note"] = "nothing matched; try other words, or an empty query for the whole list"
    return out


def _describe(spec):
    if not isinstance(spec, dict):
        return "a valid value"
    if "enum" in spec:
        return "one of %s" % ", ".join(repr(v) for v in spec["enum"])
    alts = spec.get("anyOf") or spec.get("oneOf")
    if alts:
        return " or ".join(_describe(a) for a in alts)
    kind = spec.get("type")
    return " or ".join(kind) if isinstance(kind, list) else str(kind or "a valid value")


def _value_ok(value, spec):
    if not isinstance(spec, dict):
        return True
    alts = spec.get("anyOf") or spec.get("oneOf")
    if alts:
        return any(_value_ok(value, a) for a in alts)
    if "enum" in spec and value not in spec["enum"]:
        return False
    kind = spec.get("type")
    if kind is None:
        return True
    for k in (kind if isinstance(kind, list) else [kind]):
        py = _JSON_TYPES.get(k)
        if py is None:
            return True
        if k in ("integer", "number") and isinstance(value, bool):
            continue
        if isinstance(value, py):
            if k == "array" and isinstance(spec.get("items"), dict) and not all(_value_ok(v, spec["items"]) for v in value):
                continue
            return True
    return False


def check_args(schema, args):
    """The mistakes in `args` against a tool's input schema, as sentences naming the argument and what the schema wants; [] when it fits.
    Required, unknown, type and enum - the subset these tools use, with no dependency. Pure."""
    if not isinstance(args, dict):
        return ["args must be an object of {argument name: value}, not %s" % type(args).__name__]
    schema = schema if isinstance(schema, dict) else {}
    props = schema.get("properties") or {}
    errors = ["missing required argument `%s`" % name for name in (schema.get("required") or []) if name not in args]
    for name, value in args.items():
        if name not in props:
            if not schema.get("additionalProperties"):
                errors.append("unknown argument `%s` (this tool takes: %s)" % (name, ", ".join(sorted(props)) or "no arguments"))
        elif not _value_ok(value, props[name]):
            errors.append("argument `%s` must be %s, got %s" % (name, _describe(props[name]), type(value).__name__))
    return errors


def proxy_target(tools, name):
    """(tool, "") for the tool a `call_tool` names (bare or `serverkit_`-prefixed), else (None, the sentence that says why). Pure."""
    bare = _bare(name)
    if bare in PROXY_NAMES:
        return None, "`%s` is the proxy itself; name one of the tools find_tool lists" % bare
    for t in tools:
        if _bare(t["name"]) == bare:
            return t, ""
    near = difflib.get_close_matches(bare, [_bare(t["name"]) for t in tools], n=3, cutoff=0.5)
    return None, "no ServerKit tool named `%s`%s" % (str(name)[:60], (" (did you mean %s?)" % ", ".join(near)) if near else "; call find_tool")


def proxy_args(raw):
    """`call_tool`'s `args` as a dict: an object as it is, a JSON text parsed (some models send the object as a string), nothing as {}.
    Anything else is returned unchanged for `check_args` to refuse. Pure."""
    if raw is None or raw == "":
        return {}
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except ValueError:
            return raw
    return raw


# A library room's MCP entry carries `?profile=lib` (canvas-worker-profiles). Hiding a tool from that listing does not stop a call by
# name, so the call path answers for the profile: no call on a project that is not the room's own (run_e2e included: a library's own Playwright
# desktop run is its room's to make, a consumer's is not), and no run_e2e when the room's own projects are not known. The rig proves a
# library change on its consumers after the room finishes. sk-run says the same for a tree key, so the terminal route is shut too.
LIB_PROFILE = "lib"
LIB_ANSWER = "A library room does not run the suites of the projects that import it; this call is not available to a library room."
_LEAVES_TTL_S = 60
_LEAVES_TIMEOUT_S = 15                  # a hung app host must not hang every guarded call: the question gets its own short budget
_leaves = {}


def lib_refusal(profile, tool, app, own, suite=""):
    """LIB_ANSWER for a library room's call that is not its to make, else None. `own` is the set of projects in the room's tree, or
    None when it is not known (no tree key, or the host did not say): then only the tool decides. A pack suite named e2e (`run_suite`,
    `e2e-desktop`, `node22:e2e-mobile`) is an e2e run like run_e2e. Pure."""
    if profile != LIB_PROFILE:
        return None
    e2e = tool == "run_e2e" or (tool == "run_suite" and str(suite or "").rsplit(":", 1)[-1].startswith("e2e"))
    if own is None:
        return LIB_ANSWER if e2e else None         # not known: e2e is refused (it cannot be told to be the room's own), the rest is the host's call
    if app and app.strip("/").rsplit("/", 1)[-1] not in own:        # `libs/x` and `x` name one project
        return LIB_ANSWER
    if e2e and not app:
        return LIB_ANSWER
    return None


def _room_projects(worktree):
    """The projects a room's tree holds, from the app host (`sk-run room-projects`), kept for a minute; None when it did not say. An answer
    that failed (no reply in `_LEAVES_TIMEOUT_S`, a bad exit) is kept as unknown for the same minute: the call then goes through as before."""
    if not worktree or not all(c.isalnum() or c in "._-" for c in worktree):
        return None
    seen = _leaves.get(worktree)
    if seen and time.time() - seen[0] < _LEAVES_TTL_S:
        return seen[1]
    got = _remote("room-projects", worktree, timeout=_LEAVES_TIMEOUT_S, floor=_LEAVES_TIMEOUT_S)
    names = {n.strip() for n in (got.get("output") or "").splitlines() if n.strip()} if got.get("exit_code") == 0 else set()
    names = names or None
    _leaves[worktree] = (time.time(), names)
    return names


def _query_of(ctx):
    request = getattr(ctx, "request", None)
    url = getattr(request, "url", None)
    return getattr(url, "query", "") if url is not None else ""


def _as_tools(listing):
    return [{"name": t.name, "description": t.description or "", "parameters": getattr(t, "input_schema", None) or {}}
            for t in listing.tools]


def _said(text, is_error=False):
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=is_error)


class _ProfiledServer(MCPServer):
    async def _handle_call_tool(self, ctx, params):
        query = _query_of(ctx)
        if _bare(params.name) in PROXY_NAMES:
            return await self._proxy(ctx, params, query)
        profile = _query_value(query, "profile")
        if profile == LIB_PROFILE:
            # The guard never turns into a protocol error: whatever goes wrong in it, the call goes through as it did before it.
            try:
                args = params.arguments or {}
                tool = params.name[len(_PREFIX):] if params.name.startswith(_PREFIX) else params.name
                app, tree = str(args.get("app") or ""), str(args.get("worktree") or "")
                own = await asyncio.to_thread(_room_projects, tree) if tree else None
                said = lib_refusal(profile, tool, app, own, str(args.get("suite") or ""))
                if said:
                    return CallToolResult(content=[TextContent(type="text", text=said)], is_error=True)
            except Exception as exc:                                    # noqa: BLE001
                print("lib guard skipped: %s: %s" % (type(exc).__name__, exc), file=sys.stderr, flush=True)
        return await super()._handle_call_tool(ctx, params)

    async def _proxy(self, ctx, params, query):
        """`find_tool` and `call_tool`: answered here for a room whose entry asked for them (`?proxy=1` with `?tools=`), refused for any
        other. A proxied call is handed back to `_handle_call_tool` under the real tool's name, so the library guard runs on it."""
        wanted = _tools_wanted(query)
        if not (wanted and proxy_wanted(query)):
            return _said("find_tool and call_tool are not offered to this room; call a listed tool by name.", True)
        tools = _as_tools(await super()._handle_list_tools(ctx, None))
        args = params.arguments or {}
        if _bare(params.name) == PROXY_FIND:
            return _said(json.dumps(find_hidden(tools, wanted, args.get("query")), separators=(",", ":")))
        target, why = proxy_target(tools, args.get("name"))
        if target is None:
            return _said(why, True)
        given = proxy_args(args.get("args"))
        errors = check_args(target["parameters"], given)
        if errors:
            return _said("%s: %s. Its schema: %s" % (target["name"], "; ".join(errors),
                         json.dumps(_plain(target["parameters"]), separators=(",", ":"))), True)
        return await self._handle_call_tool(ctx, params.model_copy(update={"name": target["name"], "arguments": given}))

    async def _handle_list_tools(self, ctx, params):
        result = await super()._handle_list_tools(ctx, params)
        query = _query_of(ctx)
        wanted = _tools_wanted(query)
        if not wanted:
            return result
        kept = [tool for tool in result.tools
                if tool.name in wanted or tool.name[len(_PREFIX):] in wanted]
        if proxy_wanted(query):
            hidden = hidden_tools(_as_tools(result), wanted)
            if hidden:
                kept = kept + [Tool.model_validate(spec) for spec in proxy_specs([t["name"] for t in hidden])]
        return result.model_copy(update={"tools": kept})


mcp = _ProfiledServer("serverkit")


@mcp.tool()
def list_apps() -> list:
    """List all applications managed by ServerKit, with id, name, status, type, and domains."""
    data = _get("/apps")
    return [
        {
            "id": a["id"],
            "name": a["name"],
            "status": a["status"],
            "type": a["app_type"],
            "domains": [d["name"] for d in a.get("domains", [])],
        }
        for a in data.get("apps", [])
    ]


@mcp.tool()
def app_status(app_id: int) -> dict:
    """Get detailed status of a single ServerKit application by its id."""
    return _get(f"/apps/{app_id}")


@mcp.tool()
def start_app(app_id: int) -> dict:
    """Start an application: the panel's API call, then compose on the host.

    The API alone does nothing for apps registered as `php` — the compose step is what raises them.
    """
    result = _post(f"/apps/{app_id}/start")
    app = result.get("app") if isinstance(result, dict) else None
    name = (app or {}).get("name")
    if name:
        # Apps outside the host whitelist answer DENIED; kept in the result rather than hidden, so a
        # surprising failure is visible instead of silently swallowed.
        result["compose"] = _remote("up", name)
    return result


@mcp.tool()
def stop_app(app_id: int) -> dict:
    """Stop a ServerKit application's containers/process."""
    return _post(f"/apps/{app_id}/stop")


@mcp.tool()
def restart_app(app_id: int) -> dict:
    """Restart a ServerKit application."""
    return _post(f"/apps/{app_id}/restart")


@mcp.tool()
def wake_app(app_id: int) -> dict:
    """Wake a sleeping ServerKit application (on-demand dev servers sleep when idle)."""
    return _post(f"/apps/{app_id}/wake")


@mcp.tool()
def sleep_app(app_id: int) -> dict:
    """Put a ServerKit application to sleep."""
    return _post(f"/apps/{app_id}/sleep")


# ---------------------------------------------------------------------------
# Running things in the app's own environment.
#
# ServerKit's REST API covers app lifecycle but has no exec endpoint, and the PHP
# runtime exists only inside each app's image (php:8.3-fpm). Duplicating that
# toolchain elsewhere would drift from what actually runs, so these tools reach the
# app host over a key that is pinned to a single forced command (/usr/local/bin/sk-run)
# with a fixed whitelist of verbs. No shell is reachable through it.
# ---------------------------------------------------------------------------

# No literal fallback: this is the host `id_sk` is authorised on, and the id_sk of a rig that never
# named one is not authorised anywhere. `rig-stack-env` declares SK_SSH_HOST in this stack's own
# .env as the owner's to supply; empty is an answer, and `_remote` below says which name to set
# rather than dialling somebody else's machine (rig-host-29).
SSH_HOST = os.environ.get("SK_SSH_HOST", "")
SSH_KEY = os.environ.get("SK_SSH_KEY", "/app/id_sk")
EXIT_MARKER = "---EXIT:"

# The verbs whose output is a test, lint or build log (p90 11-14k characters in a room's context).
TRIMMED_VERBS = frozenset(("tests", "phpunit", "npm", "unit", "e2e", "install", "validate", "lint",
                           "migrate-test", "rollback-test", "suite"))
# Where the untouched log goes. A bind mount shared read-only with the canvas, so a room can open the path
# named in the result (`/var/lib/rig/sk-raw` on the host; see compose.yaml).
RAW_DIR = os.environ.get("SK_RAW_DIR", "/sk-raw")
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import obs_trim                                          # the shared trimmer, mounted at /app/obs_trim.py
except ImportError:                                          # an install without the mount keeps the old cut
    obs_trim = None


def _remote(verb: str, app: str, arg: str = "", worktree: str = "", timeout: int = 0,
            extra: str = "", lifetime: int = 0, floor: int = 60, lib: str = "") -> dict:
    import re
    import subprocess

    if not SSH_HOST:
        return {"app": app, "command": "", "exit_code": None,
                "error": "SK_SSH_HOST is not set: name this rig's application host in /opt/stacks/serverkit-mcp/.env (the host id_sk is authorised on). Refusing to dial another rig's machine.", "output": ""}

    # A long build or a full e2e run can outlast the default; a caller may ask for more, within reason.
    budget = 960 if not timeout else min(max(int(timeout), floor), 1800)

    # The task's tree: `--in=<key>` substitutes the source and the test database on sk-run's side. An empty
    # key means the canonical directory and the shared `<app>_test` database — the behaviour from before trees.
    where = ""
    if worktree:
        if not all(c.isalnum() or c in "._-" for c in worktree):
            return {"app": app, "command": "", "exit_code": None,
                    "error": "bad tree key: %s" % worktree, "output": ""}
        where = "--in=%s" % worktree
    # `extra` is a fourth positional for the verbs that take one (`new-app <name> <kind> <subdir>`).
    # It is checked here rather than trusted: this string becomes part of a remote command line.
    if extra and not all(c.isalnum() or c in "._-/@" for c in extra):
        return {"app": app, "command": "", "exit_code": None,
                "error": "bad characters in %s" % extra, "output": ""}
    # `lifetime` is `new-app --for=<N>m`: the stack removes itself after N minutes. Built from an int.
    life = "--for=%dm" % int(lifetime) if lifetime else ""
    # `lib` is `--lib=<library tree key>:<library>` (the merge gate's consumer check, `/consumer-suite`): sk-run mounts that tree over the library
    # in an application's run. Checked here too: it becomes part of a remote command line.
    if lib and not re.fullmatch(r"[A-Za-z0-9._-]{1,64}:@?[A-Za-z0-9._-]{1,64}", lib):
        return {"app": app, "command": "", "exit_code": None, "error": "bad library tree: %s" % lib, "output": ""}
    command = " ".join(x for x in (verb, app, arg, extra, where, life, "--lib=%s" % lib if lib else "") if x)
    try:
        proc = subprocess.run(
            ["ssh", "-i", SSH_KEY,
             "-o", "BatchMode=yes",
             "-o", "StrictHostKeyChecking=accept-new",
             "-o", "ConnectTimeout=8",
             "root@" + SSH_HOST, command],
            capture_output=True, text=True, timeout=budget,
            # The output travels through ssh and somebody else's locale: without an explicit utf-8 the Cyrillic
            # in excerpts from a run came back as rubbish, and that is what then landed in the failure report.
            encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired:
        return {"app": app, "command": command, "exit_code": None,
                "error": "timed out after %ds" % budget, "output": ""}

    out = (proc.stdout or "") + (proc.stderr or "")
    # A changed host key: cloud-init regenerated it, and `accept-new` accepts only an unknown key, not a
    # changed one. Without this, every call to the host would fail until somebody cleaned known_hosts by
    # hand — and it would look like a broken tool.
    if "REMOTE HOST IDENTIFICATION HAS CHANGED" in out or "Host key verification failed" in out:
        subprocess.run(["ssh-keygen", "-R", SSH_HOST], capture_output=True, text=True,
                       timeout=30)
        try:
            proc = subprocess.run(
                ["ssh", "-i", SSH_KEY,
                 "-o", "BatchMode=yes",
                 "-o", "StrictHostKeyChecking=accept-new",
                 "-o", "ConnectTimeout=8",
                 "root@" + SSH_HOST, command],
                capture_output=True, text=True, timeout=budget,
                encoding="utf-8", errors="replace",
            )
        except subprocess.TimeoutExpired:
            return {"app": app, "command": command, "exit_code": None,
                    "error": "timed out after %ds (after the host key was replaced)" % budget,
                    "output": ""}
        out = (proc.stdout or "") + (proc.stderr or "")
    exit_code = None
    tested_head = None
    if EXIT_MARKER in out:
        head, tail = out.rsplit(EXIT_MARKER, 1)
        digits = tail.split("---")[0].strip()
        exit_code = int(digits) if digits.isdigit() else None
        out = head
        stamp = re.search(r"\n---TESTED-HEAD:([0-9a-f]{40}|unverified)---\n\Z", out)
        if stamp and exit_code is not None:
            tested_head = "" if stamp[1] == "unverified" else stamp[1]
            out = out[:stamp.start()]

    out = out.strip()
    result = {
        "app": app,
        "command": command,
        "exit_code": exit_code,
        "denied": out.startswith("DENIED:"),
    }
    if tested_head is not None:
        result["tested_head"] = tested_head
    raw_log = ""
    if verb in TRIMMED_VERBS and obs_trim is not None:
        # The same trimmer a room's own terminal output goes through (obs_trim.py, mounted from the canvas
        # hooks directory): head, tail, every failing test name and the first error, the summary and the exit
        # code are kept; the untouched log is saved under SK_RAW_DIR and its path is named in the output.
        out, raw_log = obs_trim.trim(out, RAW_DIR, label=verb, command=command, exit_code=exit_code)
    elif len(out) > 12000 and verb != "pack-check":         # pack-check answers one JSON document (a candidate's files): never cut
        # the tail carries the failures; keep the payload small enough to reason about
        out = out[:2000] + "\n...[output truncated]...\n" + out[-9000:]
    result["output"] = out
    if raw_log:
        result["raw_log"] = raw_log
    return result


@mcp.tool()
def run_tests(app: str, filter: str = "", worktree: str = "", timeout: int = 0) -> dict:
    """Run the PHP test suite in the app's own container (php artisan test). `filter` narrows it.

    `worktree` is the task tree's key (the first 8 characters of the conversation's id). Without it a run goes
    against the canonical directory and the shared database, i.e. it measures something other than your branch.


    Tests use a separate `<app>_test` database; they cannot touch development data.
    """
    return _remote("tests", app, filter, worktree, timeout)


@mcp.tool()
def run_phpunit(app: str, filter: str = "", worktree: str = "", timeout: int = 0) -> dict:
    """Run vendor/bin/phpunit directly, when artisan test is not wanted.
    """
    return _remote("phpunit", app, filter, worktree, timeout)


@mcp.tool()
def create_app(name: str, kind: str = "", project_dir: str = "") -> dict:
    """Create a new sandbox stack and route its domain. Only for new names, never a managed application.

    With only a name it serves what the project declares: `create_app("pie-js-demo")` builds and serves
    components/pie-js's own compose.demo.yaml. `kind` (php or static) forces the old direct form.
    """
    return _remote("new-app", name, kind)


@mcp.tool()
def create_demo(name: str, subdir: str, kind: str = "static") -> dict:
    """Serve a directory **inside** a project at http://<name>.now, on demand.

    For a build output, a playground or a docs site: `create_demo("pie-demo", "components/pie-js/build")`.
    `static` serves it with nginx, `php` runs `php -S` in it. Nothing is copied and the project is not
    touched; `remove_app(name)` takes the stack down again.
    """
    return _remote("new-app", name, kind, "", 0, subdir)


@mcp.tool()
def serve_for(name: str, subdir: str = "", minutes: int = 20, kind: str = "", ref: str = "") -> dict:
    """Serve something for `minutes` (1-240), then take it down by itself.

    - a room's branch before it is merged: `serve_for("pie-js", ref="<worktree-id>", minutes=60)` -
      the room's tree built and served with the project's compose.demo.yaml (a unique id prefix is
      enough); the answer carries the URLs and `EXPIRES:`.
    - any branch of a project, by name or by its 40-hex head: `serve_for("pie-js", ref="spike/fabric-objects", minutes=60)` -
      its head checked out into a disposable tree, built the same way, removed with the stack.
    - a project's own demo: `serve_for("pie-js-demo", minutes=30)`. `<project>-demo` follows the project's base branch by
      itself; never remove it or replace it with another tree - show a branch with `ref=` instead.
    - a directory as it is: `serve_for("crop-look", "components/vue-image-crop/dist", 20)`
      (`kind`: static = nginx, the default; php = `php -S`).
    When the time is up the app host removes the stack, its route and its mDNS name; `remove_app(name)`
    takes it down sooner.
    """
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return {"app": name, "command": "", "exit_code": None, "error": "minutes must be a number",
                "output": ""}
    if not 1 <= minutes <= 240:
        return {"app": name, "command": "", "exit_code": None,
                "error": "minutes must be between 1 and 240 - for longer, create_demo is the permanent form",
                "output": ""}
    if ref:
        if subdir or kind:
            return {"app": name, "command": "", "exit_code": None, "output": "",
                    "error": "ref previews a project's own demo: give the project and the ref, no subdir or kind"}
        if not all(c.isalnum() or c in "._-/" for c in ref) or ".." in ref or ref.startswith(("/", "-")):
            return {"app": name, "command": "", "exit_code": None, "error": "bad ref: %s" % ref, "output": ""}
        return _remote("preview", name, ref, "", 0, "", minutes)
    if subdir and not kind:
        kind = "static"
    return _remote("new-app", name, kind, "", 0, subdir, minutes)


@mcp.tool()
def init_demo(project: str, worktree: str = "") -> dict:
    """Write a DRAFT compose.demo.yaml into a project (or your room's tree, with `worktree`) from its
    package.json / composer.json, to review and commit. Never overwrites an existing file. Then
    `serve_for("<project>", ref="<worktree>")` shows it running.
    """
    return _remote("init-demo", project, "", worktree)


@mcp.tool()
def remove_app(name: str) -> dict:
    """Remove a stack created by create_app, leaving the project directory untouched.
    """
    return _remote("remove-app", name)


@mcp.tool()
def run_php(app: str, script: str) -> dict:
    """Run a PHP script inside a stack created by create_app. Not available for managed apps.
    """
    return _remote("php-cli", app, script)


@mcp.tool()
def app_logs(app: str) -> dict:
    """Show the last lines of the app's container logs.
    """
    return _remote("logs", app)


@mcp.tool()
def migration_status(app: str, worktree: str = "") -> dict:
    """Show php artisan migrate:status — a partly applied migration is visible here.
    """
    return _remote("migrate-status", app, "", worktree)


@mcp.tool()
def run_npm_script(app: str, script: str = "test", worktree: str = "", timeout: int = 0, package: str = "") -> dict:
    """Run an npm script in a container with the right node, chosen by the package itself.

    Allowed scripts: test, build, lint, type-check, typecheck, type-check:checkjs, vue3:readiness, build:lib, build:types, test:vue2, test:coverage.
    `timeout` is seconds for the whole run (60..1800); 0 means the default 960.
    `package` (workspace libraries only) is one directory directly under the library: the script runs in it alone.
    """
    return _remote("npm", app, script, worktree, timeout, extra=package)


@mcp.tool()
def run_unit_spec(app: str, spec: str, worktree: str = "", timeout: int = 0) -> dict:
    """Run ONE vitest spec file (`npx vitest run <spec>`) in the project's own container.

    `spec` is a relative path inside the project; no flags are passed on. Use `run_npm_script` for the whole
    suite. `worktree` is the task tree's key, as for `run_tests`.
    """
    return _remote("unit", app, spec, worktree, timeout)


@mcp.tool()
def run_e2e(app: str, spec: str = "", worktree: str = "", timeout: int = 0) -> dict:
    """Run Playwright against the real dev server, starting the stack if it is idle.

    `spec` narrows it to one file. This is the only way to run a browser suite here: the sandbox has no
    browsers, so `npx playwright test` inside it fails at `browserType.launch`. For a library with its own
    Playwright config it runs the DESKTOP projects only, in the room's own tree (needs `worktree`).
    `timeout` is seconds for the whole run (60..1800); 0 means the default 960.
    """
    return _remote("e2e", app, spec, worktree, timeout)


@mcp.tool()
def run_suite(app: str, suite: str, arg: str = "", worktree: str = "", timeout: int = 0) -> dict:
    """Run one suite of the project's toolchain pack in the pack's own image (a Flutter or Go project is tested only this way).

    `suite` is a name list_suites gives (`analyze`, `unit`, `build`, `lint`, ...) or `<pack>:<suite>`. `arg` is the suite's one
    argument when it takes one (flutter344 `unit`: one test file, `test/core/api_test.dart`), checked against the pack's own pattern.
    `worktree` is the task tree's key, as for `run_tests`; the suites a suite needs first (fetching packages, code generation) run by
    themselves when their inputs changed. The first line of the answer names the pack and the parser; the exit code is the verdict.
    `timeout` is seconds for the whole run (60..1800); 0 means the default 960.
    """
    return _remote("suite", app, suite, worktree, timeout, extra=arg)


@mcp.tool()
def list_suites(app: str, worktree: str = "") -> dict:
    """The suites of the project's toolchain packs, one line each: `<pack> <suite> arg=<what it takes> gate=<true|false|fallback|builtin>
    advisory=<yes|no> parser=<name>`. The gate runs the `gate=true` ones; an advisory suite only warns. A node or php project's suites
    (node22 unit, typecheck, build, e2e-desktop; php83 tests, phpunit) say `gate=builtin`: run_suite runs them as run_npm_script /
    run_e2e / run_tests / run_phpunit would."""
    return _remote("suites", app, "", worktree)


@mcp.tool()
def remove_room_tree(app: str, worktree: str) -> dict:
    """Remove what is left on disk of a room's tree after it was merged and deregistered.

    Runs as root on the app host, so files a room's test runs created as root go too. Refused while the
    tree is still a registered worktree of its project (a-merged-room-tree-is-removed).
    """
    return _remote("tree-rm", app, "", worktree)


@mcp.tool()
def install_deps(app: str, worktree: str = "", timeout: int = 0) -> dict:
    """Install a package's dependencies (npm ci when a lockfile exists, npm install otherwise).

    The node version comes from the package itself, and the modules live in the runner's own volume, so
    this does not write node_modules into the project directory.
    """
    return _remote("install", app, "", worktree, timeout)


@mcp.tool()
def app_php_version(app: str) -> dict:
    """Report the PHP version inside the app's container.
    """
    return _remote("php-version", app)


@mcp.tool()
def compose_status(app: str) -> dict:
    """Show `docker compose ps` for an app: which of its containers are up."""
    return _remote("status", app)


@mcp.tool()
def run_seeder(app: str, seeder: str = "", worktree: str = "") -> dict:
    """Run database seeders (php artisan db:seed), optionally one class.

    Writes to the development database. Nothing here drops data.
    """
    return _remote("seed", app, seeder, worktree)


@mcp.tool()
def run_migrate(app: str, worktree: str = "") -> dict:
    """Apply pending migrations (php artisan migrate --force). Forward only.
    """
    return _remote("migrate", app, "", worktree)


@mcp.tool()
def migrate_test(app: str, path: str = "", worktree: str = "") -> dict:
    """Apply migrations to the app's TEST database (`<app>_test`), optionally one file.

    This is where a new migration is proven: the development database is not touched, so a mistake costs nothing.
    `path` must be a file under `database/migrations`. Pair it with `rollback_test` to check `down()` as well.
    """
    return _remote("migrate-test", app, path, worktree)


@mcp.tool()
def rollback_test(app: str, path: str = "", worktree: str = "") -> dict:
    """Roll back on the TEST database — one step, or the batch containing `path`.

    Only the test database has a rollback verb: on the development one, rolling back is data loss with extra steps.
    """
    return _remote("rollback-test", app, path, worktree)


@mcp.tool()
def compose_up(app: str) -> dict:
    """Start an app's containers (docker compose up -d). Use this, not start_app.

    These stacks carry no restart policy, so they stay down after the docker daemon restarts. Only a `-db-` container in compose_status means the app itself is down.
    """
    return _remote("up", app)


@mcp.tool()
def follow_demos() -> dict:
    """Rebuild every project demo stack whose base branch has moved on from the head it was built from.

    Cheap when nothing moved. The rig calls it after a merge; a timer on the app host calls it every few
    minutes, so a merge done by hand is followed too. Builds one stack at a time, at most one per project
    per ten minutes, and the old container serves until the new image is built.
    """
    return _remote("follow-demos", "", timeout=1800)


@mcp.tool()
def compose_restart(app: str) -> dict:
    """Restart an app's running containers. For a changed config; use compose_up to raise one that is down.
    """
    return _remote("restart", app)


# validate-code-in-the-project-runtime: the syntax/type check a room cannot run in its own sandbox (no php
# there). sk-run maps the paths onto the project or the room's tree and refuses anything outside it; this
# only refuses what sk-run's command line could not carry (spaces, quotes, wildcards).
_VALIDATE_PATH_OK = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._/@+~-")


def _validate(project: str, paths, ref: str = "") -> dict:
    if isinstance(paths, str):
        paths = paths.split()
    paths = [p.strip() for p in (paths or []) if p and p.strip()]
    if not paths:
        return {"app": project, "command": "", "exit_code": None, "output": "",
                "error": "paths is empty: name the files (or a directory) you changed"}
    if len(paths) > 40:
        return {"app": project, "command": "", "exit_code": None, "output": "",
                "error": "at most 40 paths in one call; a directory counts as one"}
    bad = [p for p in paths if len(p) > 400 or not set(p) <= _VALIDATE_PATH_OK]
    if bad:
        return {"app": project, "command": "", "exit_code": None, "output": "",
                "error": "path(s) sk-run cannot take - spaces, quotes and wildcards are refused: %s" % ", ".join(bad[:3])}
    return _remote("validate", project, " ".join(paths), ref, 360)


@mcp.tool()
def validate_code(project: str, paths: list[str], ref: str = "") -> dict:
    """Check files in the project's own runtime before you call a change done: php -l, node --check,
    tsc/vue-tsc with the project's tsconfig (errors in the given files only), python compile, bash -n,
    json/yaml parse. `paths`: files or directories, relative to the project or absolute (/workspace/...,
    your room's tree). `ref`: your room's tree id, when the paths are relative.
    One line per file: OK, or FAIL path:line:col: message.
    """
    return _validate(project, paths, ref)


# rig-bridge-2026-09-29: "some linters can fix validation problems themselves" - lint/fix share
# validate_code's own path mapping and per-file answer shape, just with SKV_MODE naming which sk-run
# verb runs (`lint`, read-only; `fix`, its own fixer, only ever in a room's tree).
def _lint(project: str, paths, ref: str = "", verb: str = "lint") -> dict:
    if isinstance(paths, str):
        paths = paths.split()
    paths = [p.strip() for p in (paths or []) if p and p.strip()]
    if not paths:
        return {"app": project, "command": "", "exit_code": None, "output": "",
                "error": "paths is empty: name the files (or a directory) you changed"}
    if len(paths) > 40:
        return {"app": project, "command": "", "exit_code": None, "output": "",
                "error": "at most 40 paths in one call; a directory counts as one"}
    bad = [p for p in paths if len(p) > 400 or not set(p) <= _VALIDATE_PATH_OK]
    if bad:
        return {"app": project, "command": "", "exit_code": None, "output": "",
                "error": "path(s) sk-run cannot take - spaces, quotes and wildcards are refused: %s" % ", ".join(bad[:3])}
    if verb == "fix" and not ref:
        return {"app": project, "command": "", "exit_code": None, "output": "",
                "error": "fix only runs in a room's own tree: pass ref=<worktree id>"}
    return _remote(verb, project, " ".join(paths), ref, 360)


@mcp.tool()
def lint_code(project: str, paths: list[str], ref: str = "") -> dict:
    """Run the project's OWN linter (eslint/phpstan/phpcs/ruff - only whichever the project already
    configures) on the given files, read-only. Findings are WARNINGS: they never fail this call. A
    language with no linter config in the project answers "не налаштовано" for it - no config is ever
    invented here. Same `paths`/`ref` shape as `validate_code`.
    """
    return _lint(project, paths, ref, "lint")


@mcp.tool()
def autofix_code(project: str, paths: list[str], ref: str) -> dict:
    """Run the project's OWN linter's fixer (eslint --fix, phpcbf, ruff check --fix + ruff format,
    prettier --write - only whichever the project already configures) on the given files, IN PLACE.
    `ref` (your room's tree id) is required: this never runs against the canonical directory. Review
    what changed before trusting it - this writes files, it does not just report on them.
    """
    return _lint(project, paths, ref, "fix")


# NOT an MCP tool. The rig's own call after a merge that changed a library's composer.json (`rigcore.merge.finish`): it rewrites the
# canonical checkout's vendor/, which every room's tests borrow. Every MCP entry - the profiled ones list a subset, but a call by
# name reaches any tool, and the default `serverkit` entry lists them all - would have offered it to a room. A plain route is not in
# any MCP tool list and no room's profile reaches it.
@mcp.custom_route("/refresh-deps", methods=["POST"])
async def refresh_deps_http(request):
    from urllib.parse import parse_qs

    from starlette.concurrency import run_in_threadpool
    from starlette.responses import JSONResponse

    form = parse_qs((await request.body())[:4096].decode("utf-8", "replace"))
    app = (form.get("app") or [""])[0]
    if not app or not all(c.isalnum() or c in "._-" for c in app):
        return JSONResponse({"app": app, "exit_code": None, "error": "bad app name", "output": ""}, status_code=400)
    res = await run_in_threadpool(_remote, "refresh-deps", app, "", "", 1800)
    return JSONResponse(res)


# NOT an MCP tool either: the merge gate's consumer check (`rigcore.gate.consumers`). One suite of an APPLICATION, run with a library's tree
# (`library_tree`, a room's or the gate's landing tree key) mounted over the canonical library in the app's container; an empty `library_tree`
# is the same suite on the canonical library (the base run the gate reads a red candidate against). A room's profile reaches no plain route.
@mcp.custom_route("/consumer-suite", methods=["POST"])
async def consumer_suite_http(request):
    import re as _re
    from urllib.parse import parse_qs

    from starlette.concurrency import run_in_threadpool
    from starlette.responses import JSONResponse

    form = parse_qs((await request.body())[:4096].decode("utf-8", "replace"))
    app, suite, library, tree = [(form.get(k) or [""])[0] for k in ("app", "suite", "library", "library_tree")]
    if (not _re.fullmatch(r"[a-z0-9-]{1,40}", app) or not _re.fullmatch(r"[a-z0-9:-]{1,40}", suite)
            or bool(library) != bool(tree) or (tree and not _re.fullmatch(r"[A-Za-z0-9._-]{1,64}", tree))
            or (library and not _re.fullmatch(r"@?[A-Za-z0-9._-]{1,64}", library))):
        return JSONResponse({"app": app, "exit_code": None, "error": "app, suite, and library with library_tree together", "output": ""}, status_code=400)
    res = await run_in_threadpool(_remote, "suite", app, suite, "", 1700, lib="%s:%s" % (tree, library) if tree else "")
    return JSONResponse(res)


# NOT an MCP tool either: the panel's "new toolchain pack" form (toolchain packs design 2026-10-25, s9). A candidate pack made from a template
# is built and validated in a scratch place on the app host (`sk-run pack-check`, packsandbox.py) - only the owner's panel asks, never a room.
_PACK_ACTIONS = ("list", "start", "status", "clean")


@mcp.custom_route("/pack-check", methods=["POST"])
async def pack_check_http(request):
    import re as _re
    from urllib.parse import parse_qs

    from starlette.concurrency import run_in_threadpool
    from starlette.responses import JSONResponse

    form = parse_qs((await request.body())[:8192].decode("utf-8", "replace"))
    action, name, token = [(form.get(k) or [""])[0] for k in ("action", "name", "form")]
    if (action not in _PACK_ACTIONS or (action != "list" and not _re.fullmatch(r"[a-z][a-z0-9]{1,15}", name))
            or (action == "list" and name) or (token and (action != "start" or not _re.fullmatch(r"[A-Za-z0-9_-]{1,4096}", token)))):
        return JSONResponse({"exit_code": None, "error": "action list | start <name> <form> | status <name> | clean <name>", "output": ""},
                            status_code=400)
    res = await run_in_threadpool(_remote, "pack-check", action, name, "", 180, token)
    return JSONResponse(res)


@mcp.custom_route("/validate", methods=["GET", "POST"])
async def validate_http(request):
    """The same check for a terminal (the implementer sub-agent has no MCP tools):
    curl -s http://<this host>:8933/validate -d project=kontrl -d path=/opt/.../app/X.php [-d ref=<tree id>]
    Plain text back; the last line is ---EXIT:<n>--- (0 = every file OK)."""
    import json as _json
    from urllib.parse import parse_qs

    from starlette.concurrency import run_in_threadpool
    from starlette.responses import PlainTextResponse

    q = request.query_params
    project, ref, paths = q.get("project", ""), q.get("ref", ""), list(q.getlist("path"))
    if request.method == "POST":
        raw = (await request.body())[:65536].decode("utf-8", "replace")
        if "json" in request.headers.get("content-type", ""):
            try:
                body = _json.loads(raw or "{}")
            except ValueError:
                return PlainTextResponse("body is not JSON\n---EXIT:None---\n", status_code=400)
            project = body.get("project", project) or project
            ref = body.get("ref", ref) or ref
            got = body.get("paths") or body.get("path") or []
            paths += [got] if isinstance(got, str) else list(got)
        else:
            form = parse_qs(raw, keep_blank_values=False)
            project = (form.get("project") or [project])[0]
            ref = (form.get("ref") or [ref])[0]
            paths += form.get("path", []) + form.get("paths", [])
    if not project:
        return PlainTextResponse("project is required: -d project=<name> -d path=<file>\n---EXIT:None---\n",
                                 status_code=400)
    res = await run_in_threadpool(_validate, project, paths, ref)
    text = res.get("error") or res.get("output", "")
    code = res.get("exit_code")
    return PlainTextResponse("%s\n---EXIT:%s---\n" % (text.rstrip(), code),
                             status_code=200 if code is not None else 400)


# A client that lost its tool list mid-conversation sends the namespaced name it shows the model
# ("serverkit_run_tests") instead of the bare one. Both are answered, so a restart of this container never
# turns into "Unknown tool" for a conversation that is already running.
_PREFIX = "serverkit_"
@mcp.tool()
def host_memory() -> dict:
    """How much memory and disk the application host has left, and what is eating them.

    Read this when something fails without an explanation, when a build breaks off, or before long work:
    the answer holds a `verdict` (ok / tight / critical / disk_tight), how many MB are available, the largest
    containers and processes, and whether anything was killed for lack of memory in the last day. This is a
    measurement, not a guess — in a report about a broken build a number beats the word "probably".
    """
    return _remote("mem", "")


@mcp.tool()
def host_reclaim(level: str = "light") -> dict:
    """Free memory and disk on the application host. Returns what each step actually gave back.

    The levels, from harmless to intervention:
      light - abandoned run containers (a suite killed on time leaves a process behind),
              images without a name, build cache older than two days. It touches nothing alive.
      deep  - plus sandbox stacks that have stood up for over six hours (`sk-run up <app>` brings them
              back), plus unused images older than a week.
      hard  - plus restarting a container that outgrew its ceiling. Applications, databases, the router
              and DNS are never touched.

    Take light when you are simply short of space. Take deep or hard only when `host_memory` says tight or
    critical — otherwise you pay with a restart for something that was not short.
    """
    return _remote("mem-free", "", level)


_tool_manager = mcp._tool_manager
_get_tool = _tool_manager.get_tool
_call_tool = _tool_manager.call_tool


def _get_tool_either(name):
    tool = _get_tool(name)
    if tool is None and name.startswith(_PREFIX):
        tool = _get_tool(name[len(_PREFIX):])
    return tool


def _call_tool_either(name, arguments, context, convert_result=False):
    if _get_tool(name) is None and name.startswith(_PREFIX):
        name = name[len(_PREFIX):]
    return _call_tool(name, arguments, context, convert_result)


_tool_manager.get_tool = _get_tool_either
_tool_manager.call_tool = _call_tool_either


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=8933,
            # No sessions: a session the client lost came back as a 404, and its map of names went stale —
            # the agent saw "Unknown tool" for a tool that is right here.
            stateless_http=True)
