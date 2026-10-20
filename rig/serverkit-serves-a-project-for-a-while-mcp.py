#!/usr/bin/env python3
"""The serverkit MCP gains `serve_for`: a room asks for a page to be served, and it goes away by itself.

THE MEASUREMENT (2026-09-22, devtools 192.168.1.232)

A room reaches the app host only through this MCP (`/opt/stacks/serverkit-mcp/server.py`, built into
the image - `compose.yaml` mounts only `id_sk`). Its two stack-creating tools are `create_app` and
`create_demo`, both ending in `new-app`, both permanent: the stack stays until `remove_app`. Nothing
a room can call creates one that removes itself, so `new-app ... --for=` on the app host
(`serverkit-serves-a-project-for-a-while-skrun.py`) would be unreachable from the one place that needs
it without this.

WHAT CHANGES

  * `_remote()` gains `lifetime` (minutes). It becomes `--for=<N>m` on the remote command line,
    the way `worktree` becomes `--in=<key>`: built here from an int, never from caller text.
  * a new tool, `serve_for(name, subdir, minutes=20, kind="static")`. A **new** tool and not a new
    parameter on `create_demo`: a room already holding the old schema keeps working unchanged, and the
    name says what is different about it. Bounded 1-240 minutes here as well as on the app host.

`create_app` still drops its `project_dir` (`return _remote("new-app", name, kind)`), as the closing
record of the deploy-declaration task already says; not changed here, because `.rig/deploy` is now
how `new-app` learns its subdirectory and the positional form is the fallback.

The image has to be rebuilt for this to reach a room: `docker compose up -d --build` in
`/opt/stacks/serverkit-mcp`. This script does not do it; it prints the command.

Idempotent: guarded by the `def serve_for(` marker.
"""
import ast
import os
import shutil
import sys
from pathlib import Path

SLUG = "serverkit-serves-a-project-for-a-while-mcp"
TARGET = Path(os.environ.get("SK_MCP_SERVER", "/opt/stacks/serverkit-mcp/server.py"))

if not TARGET.is_file():
    sys.exit("no serverkit MCP server at %s" % TARGET)

src = original = TARGET.read_text(encoding="utf-8")

EDITS = [
    ("_remote's signature",
     '''def _remote(verb: str, app: str, arg: str = "", worktree: str = "", timeout: int = 0,
            extra: str = "") -> dict:
''',
     '''def _remote(verb: str, app: str, arg: str = "", worktree: str = "", timeout: int = 0,
            extra: str = "", lifetime: int = 0) -> dict:
'''),
    ("_remote's command line",
     '''    command = " ".join(x for x in (verb, app, arg, extra, where) if x)
''',
     '''    # `lifetime` is `new-app --for=<N>m`: the stack removes itself after N minutes. Built from an int.
    life = "--for=%dm" % int(lifetime) if lifetime else ""
    command = " ".join(x for x in (verb, app, arg, extra, where, life) if x)
'''),
    ("create_demo, which serve_for goes after",
     '''    return _remote("new-app", name, kind, "", 0, subdir)
''',
     '''    return _remote("new-app", name, kind, "", 0, subdir)


@mcp.tool()
def serve_for(name: str, subdir: str, minutes: int = 20, kind: str = "static") -> dict:
    """Serve a directory inside a project for `minutes` (1-240), then take it down by itself.

    For looking at a page: `serve_for("crop-look", "components/vue-image-crop/dist", 20)`. The answer
    carries the URLs and an `EXPIRES:` line. When the time is up the app host removes the stack, its
    route and its mDNS name - nobody has to call `remove_app`, and a room that ends early leaves
    nothing behind. `remove_app(name)` still takes it down sooner. `static` = nginx, `php` = `php -S`.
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
    return _remote("new-app", name, kind, "", 0, subdir, minutes)
'''),
]

if "def serve_for(" not in src:
    for what, anchor, new in EDITS:
        if anchor not in src:
            sys.exit("anchor missing: %s - server.py has changed since this was measured" % what)
    for what, anchor, new in EDITS:
        src = src.replace(anchor, new, 1)

if src == original:
    print("%s: already installed, nothing to do" % SLUG)
    sys.exit(0)

ast.parse(src)
backup = TARGET.with_name(TARGET.name + ".bak-" + SLUG)
if not backup.exists():
    shutil.copy2(TARGET, backup)
tmp = TARGET.with_name(TARGET.name + ".tmp-" + SLUG)
with open(tmp, "w", encoding="utf-8") as handle:
    handle.write(src)
    handle.flush()
    os.fsync(handle.fileno())
shutil.copystat(TARGET, tmp)
os.replace(tmp, TARGET)

# ------------------------------------------------------------------ post-install assertions
# `_remote` and `serve_for` out of the installed file, with ssh replaced by a recorder: the command
# line a room's call becomes, and the refusals that never leave this host.
live = TARGET.read_text(encoding="utf-8")
tree = ast.parse(live)
funcs = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
for name in ("_remote", "serve_for", "create_demo"):
    if name not in funcs:
        sys.exit("post-install check failed: %s is not in %s" % (name, TARGET))
seen = []


class _Proc:
    stdout, stderr, returncode = "URL: http://x\n---EXIT:0---\n", "", 0


class _Sub:
    TimeoutExpired = TimeoutError

    @staticmethod
    def run(argv, **_kw):
        seen.append(argv[-1])
        return _Proc()


for fn in (funcs["_remote"], funcs["serve_for"]):
    fn.decorator_list = []
body = [funcs["_remote"], funcs["serve_for"]]
space = {"SSH_HOST": "app-host.invalid", "SSH_KEY": "/dev/null", "EXIT_MARKER": "---EXIT:"}
exec(compile(ast.Module(body=body, type_ignores=[]), str(TARGET), "exec"), space)   # noqa: S102
# `_remote` imports subprocess inside itself; the recorder stands in for it for these two calls only.
import builtins                                                      # noqa: E402
builtins_import = builtins.__import__


def _import(name, *args, **kwargs):
    return _Sub if name == "subprocess" else builtins_import(name, *args, **kwargs)


builtins.__import__ = _import
try:
    ok = space["serve_for"]("crop-look", "components/vue-image-crop/dist", 20)
    bad = space["serve_for"]("crop-look", "components/vue-image-crop/dist", 500)
finally:
    builtins.__import__ = builtins_import
if seen != ["new-app crop-look static components/vue-image-crop/dist --for=20m"] or ok.get("exit_code") != 0:
    sys.exit("post-install check failed: serve_for became %r / %r" % (seen, ok))
if "between 1 and 240" not in str(bad.get("error")):
    sys.exit("post-install check failed: 500 minutes was not refused locally: %r" % bad)

print("%s: installed into %s (backup %s)" % (SLUG, TARGET, backup.name))
print("  rebuild for rooms to see it: cd %s && docker compose up -d --build" % TARGET.parent)
