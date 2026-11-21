"""`rigcore.panel.routes_settings` - the POST routes of the panel's settings and mechanisms, moved out of the review-server's `do_POST` unchanged (see `rigcore.panel.routes`)."""
import re

from rigcore import _legacy_panel as panel
import rigcore.panel.routes as routes


@routes.post_route("/api/dash/provider")
def post_provider(ctx, data, caller):
    """POST /api/dash/provider."""
    body, status = panel.provider_request(data)
    panel.note_action("provider", panel.provider_label(data.get("provider")), body, caller=caller)
    return ctx._json(body, status)


@routes.post_route("/api/dash/messenger")
def post_messenger(ctx, data, caller):
    """POST /api/dash/messenger."""
    # A bot token is taken only on the listener that is https (`secure`); the refusal names the https address.
    body, status = panel.messenger_apply(data, caller=caller, secure=ctx.secure,
                                   secure_url=panel.tls_address(ctx.headers.get("Host"), panel.TLS_PORT) if panel.TLS_UP else "")
    return ctx._json(body, status)


@routes.post_route("/api/dash/rigconf")
def post_rigconf(ctx, data, caller):
    """POST /api/dash/rigconf."""
    changed, refused = panel.rig_conf_write(data.get("values") or {})
    if changed:
        panel.note_action("rig.conf", ",".join(sorted(changed)), changed, caller=caller)
    return ctx._json({"ok": not refused, "changed": changed, "refused": refused},
                      200 if not refused else 400)


@routes.post_route("/api/dash/settings")
def post_settings(ctx, data, caller):
    """POST /api/dash/settings."""
    who = re.sub(r"[^a-z]", "", str(data.get("who") or "panel").lower())[:12] or "panel"
    if data.get("undo"):
        changed, refused = panel.settings_undo(str(data["undo"]), who)
    else:
        changed, refused = panel.settings_write(data.get("values") or {}, who)
    if changed:
        panel.note_action("settings", ",".join(sorted(changed)), changed, caller=dict(caller, who=who))
        if any(str(key).startswith(("dispatch.", "rooms.")) for key in changed):
            panel._nudge.schedule_pass("settings changed")     # the switch or the room limit moved: look now, not at the timer's next tick
    return ctx._json({"ok": not refused, "changed": changed, "refused": refused},
                      200 if not refused else 400)


@routes.post_route("/api/dash/mech")
def post_mech(ctx, data, caller):
    """POST /api/dash/mech."""
    # A mechanism fired in another process (`rigcore.mechtrail`): one line, `mech <name> <room or project/task> -> <detail>`. Only the names the module lists.
    if str(data.get("name") or "") not in panel._mechtrail.NAMES:
        return ctx._json({"ok": False, "error": "not a mechanism of rigcore.mechtrail"}, 400)
    panel.note_action(panel._mechtrail.WHAT_PREFIX + str(data["name"]), str(data.get("target") or "-")[:80], str(data.get("detail") or "")[:200], caller=caller)
    return ctx._json({"ok": True})


@routes.post_route("/api/dash/room-key")
def post_room_key(ctx, data, caller):
    """POST /api/dash/room-key."""
    body, status = panel.room_key_action(data)
    panel.note_action("room key " + ("minted" if body.get("ok") else "REFUSED"), str(data.get("cid") or "")[:8], body, caller=caller)
    return ctx._json(body, status)


@routes.post_route("/api/dash/dispatch-nudge")
def post_dispatch_nudge(ctx, data, caller):
    """POST /api/dash/dispatch-nudge."""
    # The bridge's and goal-watch's door to the dispatcher: a room ended or a merge landed, so a seat is free. Coalesced and spaced
    # by `rigcore.common.dispatchnudge`; the pass it starts is the ordinary one with every gate. Not written to actions.log -
    # rig-autodispatch reads that file for its own dispatches, and this is one line per event.
    body, status = panel._nudge.nudge_action(data)
    panel.state_poke()                                           # a room ended or a merge landed: the state moved too
    return ctx._json(body, status)


routes.BODY_LIMITS["/api/run-budget"] = 4096     # five small fields: bounded before it is read


@routes.post_route("/api/run-budget")
def post_run_budget(ctx, data, caller):
    """POST /api/run-budget."""
    # The bridge's question (`rigcore.budget.ask_host`): may a room start or move on this task as far as the run budget says. Not logged to
    # actions.log: one line per sweep tick; what it writes is only what `budget.admit_run` writes (the run record, a park).
    body, status = panel.run_budget_action(data)
    return ctx._json(body, status)


@routes.post_route("/api/dash/room-switch")
def post_room_switch(ctx, data, caller):
    """POST /api/dash/room-switch."""
    body, status = panel.room_switch_action(data)
    panel.note_action("room switch " + ("done" if body.get("ok") else "REFUSED"), str(data.get("cid") or "")[:8], body, caller=caller)
    return ctx._json(body, status)
