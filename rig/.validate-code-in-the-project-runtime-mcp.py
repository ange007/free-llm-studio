#!/usr/bin/env python3
"""serverkit-mcp: `validate_code(project, paths, ref?)`, and the same check at POST /validate for a terminal.

THE MEASUREMENT (2026-09-24, devtools LXC 109, /opt/stacks/serverkit-mcp/server.py md5
c6b0bdd7bf37e9c66075c5c946884ad6)

  * Rooms reach the app host's runtimes only through this server (`serverkit` in the canvas's mcp_config,
    http://192.168.1.232:8933/mcp, no auth header). The `implementer` sub-agent has terminal + file_editor
    and no MCP server at all; its terminal is the agent-canvas container (no php), which does reach
    192.168.1.232:8933 (curl answered 200 from inside it).
  * The SDK would accept `mcp_servers:` in a sub-agent's frontmatter (openhands/sdk/subagent/schema.py), but
    that brings every serverkit tool's schema into a lane capped at 20000 input tokens; a plain HTTP route
    costs the lane nothing beyond the paragraph in implementer.md that names it.
  * `sk-run validate` (validate-code-in-the-project-runtime) is the check itself; this only carries paths
    to it. The route has no key of its own: it is served on the same unauthenticated port as the MCP
    endpoint, which already offers verbs that write (migrate, seed); validate only reads.

Idempotent (marker `def validate_code(`). Exits non-zero on a missing anchor, before writing.
"""
import ast
import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

SLUG = "validate-code-in-the-project-runtime-mcp"
SERVER = Path(os.environ.get("SK_MCP", "/opt/stacks/serverkit-mcp/server.py"))
if not SERVER.is_file():
    sys.exit("missing %s" % SERVER)
src = original = SERVER.read_text(encoding="utf-8")

ANCHOR = '''# A client that lost its tool list mid-conversation sends the namespaced name it shows the model
'''

BLOCK = '''# validate-code-in-the-project-runtime: the syntax/type check a room cannot run in its own sandbox (no php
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
                return PlainTextResponse("body is not JSON\\n---EXIT:None---\\n", status_code=400)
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
        return PlainTextResponse("project is required: -d project=<name> -d path=<file>\\n---EXIT:None---\\n",
                                 status_code=400)
    res = await run_in_threadpool(_validate, project, paths, ref)
    text = res.get("error") or res.get("output", "")
    code = res.get("exit_code")
    return PlainTextResponse("%s\\n---EXIT:%s---\\n" % (text.rstrip(), code),
                             status_code=200 if code is not None else 400)


'''

if "def validate_code(" in src:
    print("%s: already patched" % SLUG)
else:
    if src.count(ANCHOR) != 1:
        sys.exit("anchor: found %d times in %s, expected 1 - it changed since this was measured"
                 % (src.count(ANCHOR), SERVER))
    src = src.replace(ANCHOR, BLOCK + ANCHOR, 1)
    ast.parse(src)
    fd, tmp = tempfile.mkstemp(dir=str(SERVER.parent), prefix=".server.tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(src)
    shutil.copystat(SERVER, tmp)
    bak = SERVER.with_name(SERVER.name + ".bak-" + SLUG)
    if not bak.exists():
        shutil.copy2(SERVER, bak)
    os.replace(tmp, SERVER)
    print("%s: patched (backup %s)" % (SLUG, bak.name))

live = SERVER.read_text(encoding="utf-8")
ast.parse(live)
for needle in ("def validate_code(", '@mcp.custom_route("/validate"', 'return _remote("validate", project',
               "def remove_room_tree("):
    if needle not in live:
        sys.exit("post-install check failed: %r is not in %s" % (needle, SERVER))
if live.index("def validate_code(") > live.index("_tool_manager = mcp._tool_manager"):
    sys.exit("post-install check failed: validate_code is registered after the tool manager is wrapped")
print("  %s md5 %s" % (SERVER, hashlib.md5(live.encode("utf-8")).hexdigest()))     # noqa: S324
