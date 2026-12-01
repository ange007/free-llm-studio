"""`rigcore.panel.routes_projects` - the POST routes of the packs, the demos, the project hold, the new project, the
project's base-branch selection and the sources/sync page, moved out of the review-server's `do_POST` unchanged (see
`rigcore.panel.routes`)."""
import time
from urllib.parse import urlsplit

import rigcore.common.config as _config
from rigcore import _legacy_panel as panel
import rigcore.panel.routes as routes

try:
    import rigcore.panel.basepinsel as _basepinsel
except ImportError:
    _basepinsel = None
    RIGCORE_BASEPINESEL_WHY = "base branch selection is unavailable"
else:
    RIGCORE_BASEPINESEL_WHY = ""


def _printed_address(url):
    """The `(hostname, port)` one address `new-app` printed actually names, `("", None)` when it does not parse.

    `urlsplit` answers both, and raises for a line printed malformed (an unbalanced `[`, a port that is
    not a number): that costs the demo one address, never a 500. Reading the parse rather than the line
    is what keeps a path, or a host that merely contains the zone, out of the zone's name.
    """
    try:
        parts = urlsplit(url)
        return (parts.hostname or ""), parts.port
    except ValueError:
        return "", None


@routes.post_route("/api/packs")
def post_packs(ctx, data, caller):
    """POST /api/packs."""
    # The new pack form and the owner's card (check | refresh | admit | discard): an admit is one commit in the rig repository, never an install.
    if panel._rigcore_packforms is None:
        return ctx._json({"ok": False, "error": "rigcore.panel.packforms is not installed on this host: " + panel.RIGCORE_PACKFORMS_WHY}, 501)
    body, status = panel._rigcore_packforms.packs_post(data, by=caller)
    panel.note_action("packs " + str(data.get("action") or "")[:20], str(data.get("name") or data.get("template") or "")[:40],
                body.get("error") or body.get("commit") or body.get("state") or "ok", caller=caller)
    return ctx._json(body, status)


@routes.post_route("/api/dash/demo")
def post_demo(ctx, data, caller):
    """POST /api/dash/demo."""
    action = str(data.get("action") or "")
    name = str(data.get("name") or "")
    if not name.replace("-", "").isalnum() or len(name) > 21:
        return ctx._json({"ok": False, "error": "bad demo name"}, 400)
    if action == "up":
        subdir = str(data.get("subdir") or "")
        kind = str(data.get("kind") or "static")
        if kind not in ("static", "php"):
            return ctx._json({"ok": False, "error": "kind must be static or php"}, 400)
        answer = panel.mcp_call("create_demo", {"name": name, "subdir": subdir, "kind": kind})
        # The refusal an operator meets most often is "it is already there", and the honest
        # answer to "raise it" is to start it. A demo is not protected from the host's memory
        # collector (`sk-mem` guards the infrastructure and the owner's own projects, nothing else), so a
        # demo that served this morning is routinely found stopped in the afternoon - that is the
        # collector working, and this is the button that brings it back.
        if not answer.get("ok") and "already exists" in str(answer.get("error") or ""):
            started = panel.mcp_call("compose_up", {"app": name}, timeout=600)
            if started.get("ok"):
                answer = dict(started)
                answer["ok"] = True
                answer["note"] = ("the stack was already on the host and had been stopped - it is "
                                  "started again, not recreated")
            else:
                answer["error"] = ("`%s` is already on the application host and could not be "
                                   "started: %s" % (name, started.get("error")
                                                    or started.get("output") or "no reason given"))
        panel.note_action("demo up", "%s <- %s (%s)" % (name, subdir, kind), answer.get("output") or answer,
                    caller=caller)
        if answer.get("ok"):
            # `new-app` prints its addresses: the `<name>.<zone>` one, which only resolves where
            # somebody added it by hand, a published port, which works from any machine on the
            # network, and the mDNS name in `DEMO_DOMAIN`, which resolves where mDNS answers. The
            # second is the one a person can actually click, so it is kept first.
            urls = [line.split("URL:", 1)[1].split("(")[0].strip()
                    for line in (answer.get("output") or "").splitlines() if "URL:" in line]
            # Same order as `dash_demos`: a published port, then the zone's name, read through the
            # two doors (`DEV_DOMAIN` for the wildcard Traefik name, `DEMO_DOMAIN` for the mDNS one
            # `new-app` publishes beside it) so this matches what it prints on any rig - a rig that
            # named its own mDNS zone is not answered by a `.demo.local` literal.
            # Which printed address is which is read off the parsed host and port, never off the
            # line: a name that merely contains the zone and a zone that sits in a path are neither,
            # a host that only ends with the zone is another demo's, and a line printed malformed is
            # skipped rather than raising.
            zone = _config.rig_setting("DEV_DOMAIN", "now")
            demo_zone = _config.rig_setting("DEMO_DOMAIN", "local")
            # the two names `new-app` prints for this demo, and no other address in either zone: the
            # wildcard one, and the mDNS one with a -demo suffix taken off (`${name%-demo}`).
            mine = ("%s.%s" % (name, zone),
                    "%s.%s" % (name[:-5] if name.endswith("-demo") else name, demo_zone))
            port, local = "", ""
            for url in urls:
                host, published = _printed_address(url)
                if published is not None:
                    port = port or url                       # the first one that works from anywhere
                if host and not local and host in mine:
                    local = url
            known = panel.demos_known()
            known[name] = {"subdir": subdir, "kind": kind, "since": int(time.time()),
                           "url": port or local or ("http://%s.%s" % (name, zone)),
                           "url_alt": local if port else ""}
            panel.demos_save(known)
            panel._CACHE.pop("dash_demos", None)
        return ctx._json(answer)
    if action == "down":
        answer = panel.mcp_call("remove_app", {"name": name})
        panel.note_action("demo down", name, answer.get("output") or answer, caller=caller)
        known = panel.demos_known()
        known.pop(name, None)
        panel.demos_save(known)
        panel._CACHE.pop("dash_demos", None)
        return ctx._json(answer)
    return ctx._json({"ok": False, "error": "action must be up or down"}, 400)


@routes.post_route("/api/dash/project")
def post_project(ctx, data, caller):
    """POST /api/dash/project."""
    body, status = panel.project_hold_action(data)
    panel.note_action("project " + str(data.get("action")) + ("" if body.get("ok") else " REFUSED"), str(data.get("project") or ""), body, caller=caller)
    return ctx._json(body, status)


@routes.post_route("/api/dash/new-project")
def post_new_project(ctx, data, caller):
    """POST /api/dash/new-project."""
    # A new project from the panel (rigcore.panel.projectnew): `preview` writes nothing, `create` is made only for the plan the preview showed.
    if panel._rigcore_projectnew is None:
        return ctx._json({"ok": False, "error": "this rigcore release cannot create a project: " + panel.RIGCORE_CONTROLS_WHY}, 501)
    if data.get("token") and ctx.auth_needs_tls():               # a git token is typed only over https, like a bot token
        return None
    body, status = panel._rigcore_projectnew.new_project(data, secure=ctx.secure)
    if str(data.get("action") or "") in ("create", "clone") or not body.get("ok"):
        panel.note_action("new-project " + str(data.get("action") or "?") + ("" if body.get("ok") else " REFUSED"), str(data.get("name") or "")[:60],
                    {key: body.get(key) for key in ("ok", "code", "path", "commit") if key in body}, caller=caller)
    return ctx._json(body, status)


@routes.post_route("/api/base-pin")
def post_base_pin(ctx, data, caller):
    """POST /api/base-pin."""
    # The owner's base-branch selection (rigcore.panel.basepinsel): `preview` reads, `apply` is the one write - the
    # pin, through branchapply, only under the project's policy lock, only after the census, only while base_pin_enforce is on.
    # The read previews are not logged; the apply and its refusal are.
    if _basepinsel is None:
        return ctx._json({"ok": False, "error": "rigcore.panel.basepinsel is not installed on this host: " + RIGCORE_BASEPINESEL_WHY}, 501)
    action = str(data.get("action") or "")
    project = str(data.get("project") or "")
    ref = str(data.get("ref") or "")
    if action == "preview":
        body, status = _basepinsel.preview_base_selection(project, ref)
    elif action == "apply":
        body, status = _basepinsel.apply_base_selection(project, ref, str(data.get("digest") or ""))
        panel.note_action("base-pin" + ("" if body.get("ok") else " REFUSED"), project[:60] + " <- " + ref[:60],
                    {key: body.get(key) for key in ("ok", "code", "branch", "revision") if key in body}, caller=caller)
    else:
        return ctx._json({"ok": False, "error": "action must be preview or apply"}, 400)
    return ctx._json(body, status, headers=(("Cache-Control", "no-store"),))


@routes.post_route("/api/sync")
def post_sync(ctx, data, caller):
    """POST /api/sync."""
    # The project sources and sync page (rigcore.panel.projsync). A secret (the backup storage) and the SFTP password's reveal go only over
    # https; the reveal is the one answer the secret mask leaves alone, and needs no panel password (owner decision 2026-11-25). The log has names, never values.
    if panel._rigcore_projsync is None:
        return ctx._json({"ok": False, "error": "rigcore.panel.projsync is not installed on this host: " + panel.RIGCORE_PROJSYNC_WHY}, 501)
    action = str(data.get("action") or "")
    if action in ("access-show", "backup-set", "storage-create", "storage-answer", "oauth-relay") and ctx.auth_needs_tls():
        return None
    body, status = panel._rigcore_projsync.sync_post(data, ctx.secure)
    panel.note_action("sync " + action[:24] + ("" if body.get("ok") else " REFUSED"), str(data.get("unit") or "")[:60],
                {key: body.get(key) for key in ("ok", "code") if key in body}, caller=caller)
    return ctx._json(body, status, headers=(("Cache-Control", "no-store"),), unmasked=action == "access-show" and bool(body.get("ok")))
