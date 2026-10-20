#!/usr/bin/env python3
"""serverkit-mcp: `serve_for(project, ref=<worktree-id>)` previews a room's branch; `init_demo` drafts one.

THE MEASUREMENT (2026-09-23, devtools 192.168.1.232, server.py md5 9eb6be60e44fcdceba0cfee134ab4892)

  * `create_app(name, kind="php")` always sends a kind: `create_app("pie-js-demo")` became
    `new-app pie-js-demo php`, and a positional kind is exactly what makes sk-run skip the project's
    declaration - the one-argument form the workspace skill tells rooms to use never reached it.
  * `serve_for(name, subdir, minutes, kind)` requires a subdirectory and a kind, so it cannot serve a
    project's own demo, and nothing can serve a room's tree: sk-run gained `preview <project>
    <worktree-id>` and `init-demo` (rig/.a-project-ships-its-own-demo-skrun.py) with no tool to reach them.

WHAT CHANGES
  * create_app: `kind` defaults to "" and is only sent when given.
  * serve_for(name, subdir="", minutes=20, kind="", ref=""): with `ref`, `name` is the project and the
    room's tree .worktrees/<ref>/<project> is previewed (`preview`); with no subdir, the project's own
    demo (`new-app <name> --for=`); otherwise exactly as before.
  * init_demo(project, worktree=""): a DRAFT compose.demo.yaml, into the room's tree when `worktree`.

Idempotent; exits non-zero on a missing anchor; ast.parse before install; temp + os.replace; mode kept.
The container is rebuilt by the caller (the Dockerfile COPYs server.py).
"""
import ast
import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

SLUG = "a-project-ships-its-own-demo-mcp"
TARGET = Path(os.environ.get("SK_MCP", "/opt/stacks/serverkit-mcp/server.py"))
src = original = TARGET.read_text(encoding="utf-8")

OLD_CREATE = '''@mcp.tool()
def create_app(name: str, kind: str = "php", project_dir: str = "") -> dict:
    """Create a new sandbox stack from a project directory (php or static) and route its domain.

    Only for new names — never an existing managed application.
    """
    return _remote("new-app", name, kind)
'''
NEW_CREATE = '''@mcp.tool()
def create_app(name: str, kind: str = "", project_dir: str = "") -> dict:
    """Create a new sandbox stack and route its domain. Only for new names, never a managed application.

    With only a name it serves what the project declares: `create_app("pie-js-demo")` builds and serves
    components/pie-js's own compose.demo.yaml. `kind` (php or static) forces the old direct form.
    """
    return _remote("new-app", name, kind)
'''
OLD_SERVE = '''@mcp.tool()
def serve_for(name: str, subdir: str, minutes: int = 20, kind: str = "static") -> dict:
    """Serve a directory inside a project for `minutes` (1-240), then take it down by itself.

    For looking at a page: `serve_for("crop-look", "components/vue-image-crop/dist", 20)`. The answer
    carries the URLs and an `EXPIRES:` line. When the time is up the app host removes the stack, its
    route and its mDNS name - nobody has to call `remove_app`, and a room that ends early leaves
    nothing behind. `remove_app(name)` still takes it down sooner. `static` = nginx, `php` = `php -S`.
    """
'''
NEW_SERVE = '''@mcp.tool()
def serve_for(name: str, subdir: str = "", minutes: int = 20, kind: str = "", ref: str = "") -> dict:
    """Serve something for `minutes` (1-240), then take it down by itself.

    - a room's branch before it is merged: `serve_for("pie-js", ref="<worktree-id>", minutes=60)` -
      the room's tree built and served with the project's compose.demo.yaml (a unique id prefix is
      enough); the answer carries the URLs and `EXPIRES:`.
    - a project's own demo: `serve_for("pie-js-demo", minutes=30)`.
    - a directory as it is: `serve_for("crop-look", "components/vue-image-crop/dist", 20)`
      (`kind`: static = nginx, the default; php = `php -S`).
    When the time is up the app host removes the stack, its route and its mDNS name; `remove_app(name)`
    takes it down sooner.
    """
'''
OLD_TAIL = '''    return _remote("new-app", name, kind, "", 0, subdir, minutes)


@mcp.tool()
def remove_app(name: str) -> dict:'''
NEW_TAIL = '''    if ref:
        if subdir or kind:
            return {"app": name, "command": "", "exit_code": None, "output": "",
                    "error": "ref previews a project's own demo: give the project and the ref, no subdir or kind"}
        if not all(c.isalnum() or c in "._-" for c in ref):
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
def remove_app(name: str) -> dict:'''

for marker, anchor, new, what in (
        ('kind: str = "", project_dir', OLD_CREATE, NEW_CREATE, "create_app"),
        ('ref: str = "") -> dict', OLD_SERVE, NEW_SERVE, "serve_for"),
        ("def init_demo(", OLD_TAIL, NEW_TAIL, "serve_for tail")):
    if marker in src:
        continue
    if src.count(anchor) != 1:
        sys.exit("anchor %s: found %d times" % (what, src.count(anchor)))
    src = src.replace(anchor, new, 1)

if src == original:
    print("%s: already installed" % SLUG)
else:
    ast.parse(src)
    fd, tmp = tempfile.mkstemp(dir=str(TARGET.parent), prefix=".server.tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(src)
    shutil.copystat(TARGET, tmp)
    backup = TARGET.with_name(TARGET.name + ".bak-" + SLUG)
    if not backup.exists():
        shutil.copy2(TARGET, backup)
    os.replace(tmp, TARGET)
    print("%s: installed (backup %s)" % (SLUG, backup.name))
live = TARGET.read_text(encoding="utf-8")
for needle in ('return _remote("preview", name, ref', "def init_demo(", 'kind: str = "", project_dir'):
    if needle not in live:
        sys.exit("post-install check failed: %r missing" % needle)
print("  %s md5 %s" % (TARGET, hashlib.md5(live.encode()).hexdigest()))     # noqa: S324
