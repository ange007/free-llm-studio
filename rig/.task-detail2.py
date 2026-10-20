# -*- coding: utf-8 -*-
"""Wire the detail endpoint into the router the dashboard actually uses.

The GET side dispatches `/api/dash/<name>` through a `producers` table of zero-argument functions, so a call
that needs `?project=&task=` does not fit it - hence the route goes in ahead of that table, where it can read
the query. `task` (singular) for one file, `tasks` (plural) for the list, which is the shape the POST side
already uses.
"""
import ast
import io

SERVER = "/usr/local/bin/review-server"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(SERVER, encoding="utf-8").read())

OLD = lf('''        if parts.path.startswith("/api/dash/"):
            what = parts.path[len("/api/dash/"):]''')
NEW = lf('''        if parts.path == "/api/dash/task":
            # One task file, opened by a click: it needs a query, and the table below takes no arguments.
            body, status = task_detail(str((query.get("project") or [""])[0]),
                                       str((query.get("task") or [""])[0]))
            return self._json(body, status)
        if parts.path.startswith("/api/dash/"):
            what = parts.path[len("/api/dash/"):]''')
if '/api/dash/task"' in text.split("def do_GET")[1][:2000]:
    print("  already wired")
else:
    assert OLD in text, "the GET dispatch table moved"
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)
    print("  GET /api/dash/task is wired in")
