# -*- coding: utf-8 -*-
"""Let a demo be raised from a subdirectory - the MCP side of what sk-run already accepts.

`sk-run new-app <name> <kind> <subdir>` exists now, but the MCP tool in front of it was written when
`new-app` took two arguments: `create_app(name, kind, project_dir)` never passed `project_dir` anywhere. So
the only way to serve a project's `build/` directory was by hand, which is how a forgotten stack ended up
routed for a day.

This adds the third argument to `_remote` and a `create_demo` tool that uses it. `create_app` keeps its
signature and behaviour, because something may already call it.
"""
import io

PATH = "/opt/stacks/serverkit-mcp/server.py"
text = io.open(PATH, encoding="utf-8").read()

OLD_SIG = 'def _remote(verb: str, app: str, arg: str = "", worktree: str = "", timeout: int = 0) -> dict:'
NEW_SIG = ('def _remote(verb: str, app: str, arg: str = "", worktree: str = "", timeout: int = 0,\n'
           '            extra: str = "") -> dict:')

OLD_CMD = '    command = " ".join(x for x in (verb, app, arg, where) if x)'
NEW_CMD = ('    # `extra` is a fourth positional for the verbs that take one (`new-app <name> <kind> <subdir>`).\n'
           '    # It is checked here rather than trusted: this string becomes part of a remote command line.\n'
           '    if extra and not all(c.isalnum() or c in "._-/@" for c in extra):\n'
           '        return {"app": app, "command": "", "exit_code": None,\n'
           '                "error": "bad characters in %s" % extra, "output": ""}\n'
           '    command = " ".join(x for x in (verb, app, arg, extra, where) if x)')

DEMO_TOOL = '''

@mcp.tool()
def create_demo(name: str, subdir: str, kind: str = "static") -> dict:
    """Serve a directory **inside** a project at http://<name>.now, on demand.

    For a build output, a playground or a docs site: `create_demo("pie-demo", "components/pie-js/build")`.
    `static` serves it with nginx, `php` runs `php -S` in it. Nothing is copied and the project is not
    touched; `remove_app(name)` takes the stack down again.
    """
    return _remote("new-app", name, kind, "", 0, subdir)
'''

if "def create_demo(" in text:
    raise SystemExit("  already patched")
for old, what in ((OLD_SIG, "the _remote signature"), (OLD_CMD, "the command line")):
    if old not in text:
        raise SystemExit("  [!!] %s is not what this patch expects" % what)

text = text.replace(OLD_SIG, NEW_SIG, 1).replace(OLD_CMD, NEW_CMD, 1)

anchor = "@mcp.tool()\ndef remove_app("
if anchor not in text:
    raise SystemExit("  [!!] remove_app is not where this patch expects it")
text = text.replace(anchor, DEMO_TOOL.strip("\n") + "\n\n\n" + anchor, 1)

io.open(PATH + ".bak-demo", "w", encoding="utf-8").write(io.open(PATH, encoding="utf-8").read())
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)
print("  create_demo added, _remote takes a fourth positional")
