"""`rigcore.panel.routes` - the POST routes of the review-server as a table: one handler per path, one lookup in `do_POST`.

`ROUTES` maps a path to `handler(ctx, data, caller)`: `ctx` is the request handler (`self` of `do_POST`: `ctx._json(body, status)`,
`ctx.headers`), `data` the JSON body, `caller` who asked. A handler is moved out of `do_POST` unchanged (same statements, same order,
`self` -> `ctx`); the review-server's own globals are reached through `panel` (the migration shim), never by importing the file.
`@post_route(path)` registers a handler; `dispatch_route(ctx, parts, data, caller)` calls it and says whether there was one.
The other route modules (`routes_*.py`) register into the same table and are imported by the review-server.
"""
from rigcore import _legacy_panel as panel

ROUTES = {}
BODY_LIMITS = {}      # path -> the most bytes of body `do_POST` reads for it; a longer one is a 413 before the body is read


def post_route(path):
    """Register the decorated function as the handler of the POST path."""
    def register(handler):
        ROUTES[path] = handler
        return handler
    return register


def dispatch_route(ctx, parts, data, caller):
    """Call the handler of `parts.path` and return True; False when no route answers it (the caller goes on)."""
    handler = ROUTES.get(parts.path)
    if handler is None:
        return False
    handler(ctx, data, caller)
    return True


@post_route("/api/dash/ide-key")
def post_ide_key(ctx, data, caller):
    """POST /api/dash/ide-key."""
    return ctx.ide_key(data, caller)


@post_route("/api/dash/notices")
def post_notices(ctx, data, caller):
    """POST /api/dash/notices."""
    if str(data.get("action") or "") != "read":
        return ctx._json({"ok": False, "error": "action must be read"}, 400)
    body, status = panel.notices_mark_read(data, caller=caller)
    return ctx._json(body, status)


@post_route("/api/state/poke")
def post_state_poke(ctx, data, caller):
    """POST /api/state/poke."""
    panel.state_poke()
    return ctx._json({"ok": panel._rigcore_state is not None})
