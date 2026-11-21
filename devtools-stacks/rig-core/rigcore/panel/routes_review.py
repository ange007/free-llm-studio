"""`rigcore.panel.routes_review` - the POST routes of the review page and the inbox (ask, send, decide, comment, comment/drop, viewed, confirm), moved out of the review-server's `do_POST` unchanged (see `rigcore.panel.routes`); the card lookup they share is `_route_card`."""
import os
import time

from rigcore import _legacy_panel as panel
import rigcore.panel.routes as routes


def _route_card(ctx, data, path, guarded=False):
    """The card a card route acts on: (task, cid, draft), or None after the refusal was sent (no such card; and, for `guarded` routes, a room works it)."""
    task = panel.task_by_cid(str(data.get("cid") or ""))
    if not task:
        ctx._json({"ok": False, "error": "no such task"}, 400)
        return None
    cid = task["cid"]
    draft = panel.load_draft(cid)
    if guarded:
        held = panel.working_refusal(path, str(data.get("action") or ""), cid=cid)
        if held:
            ctx._json(*held)
            return None
    return task, cid, draft


@routes.post_route("/api/ask")
def post_ask(ctx, data, caller):
    """POST /api/ask."""
    # The panel answers a room's question: it leaves `<cid>.ask.json` for the bridge, which delivers it the
    # way the Telegram button does and edits the Telegram message. Only an open question, only an option
    # it offered (rigcore.panel.inbox.ask_request) - the page cannot invent either.
    if panel._rigcore_inbox is None:
        return ctx._json({"ok": False, "error": "rigcore.panel.inbox is not installed on this host"}, 501)
    request, why = panel._rigcore_inbox.ask_request(panel.bridge_asks(), str(data.get("cid") or ""),
                                              data.get("choice"), data.get("text"))
    if not request:
        return ctx._json({"ok": False, "error": why, "code": "no_question"}, 409)
    # A room that is not working is resumed by the answer: the same predicate the resume endpoint asks says whether it can be.
    # Without this the answer was taken, logged and went nowhere (2026-10-14, a finished room whose tree was gone).
    refusal = panel.ask_room_refusal(request["cid"], caller)
    if refusal:
        panel.note_action("room question REFUSED", request["cid"][:8], refusal["error"], caller=caller)
        return ctx._json(dict(refusal, ok=False), 409)
    request["id"] = "%d-%s" % (int(time.time() * 1000), os.urandom(3).hex())
    try:
        os.remove(os.path.join(panel.REVIEW_DIR, "%s.decision.result" % request["cid"]))
    except OSError:
        pass
    panel._mailbox.post(panel.REVIEW_DIR, "%s.ask.json" % request["cid"], request)
    panel.note_action("room question answered", request["cid"][:8],
                "text" if request.get("text") else "option %s" % request["choice"], caller=caller)
    return ctx._json({"ok": True, "pending": request["id"], "cid": request["cid"]})


@routes.post_route("/api/comment")
def post_comment(ctx, data, caller):
    """POST /api/comment."""
    card = _route_card(ctx, data, "/api/comment")
    if card is None:
        return None
    task, cid, draft = card
    draft["comments"].append({
        "project": data.get("project"), "file": data.get("file"),
        "side": data.get("side"), "line": data.get("line"), "text": data.get("text"),
    })
    panel.save_draft(cid, draft)
    return ctx._json({"ok": True})


@routes.post_route("/api/comment/drop")
def post_comment_drop(ctx, data, caller):
    """POST /api/comment/drop."""
    card = _route_card(ctx, data, "/api/comment/drop")
    if card is None:
        return None
    task, cid, draft = card
    index = int(data.get("index") or -1)
    if 0 <= index < len(draft["comments"]):
        draft["comments"].pop(index)
        panel.save_draft(cid, draft)
    return ctx._json({"ok": True})


@routes.post_route("/api/viewed")
def post_viewed(ctx, data, caller):
    """POST /api/viewed."""
    card = _route_card(ctx, data, "/api/viewed")
    if card is None:
        return None
    task, cid, draft = card
    path = str(data.get("file") or "")
    marked = set(draft.get("viewed") or [])
    if data.get("viewed"):
        marked.add(path)
    else:
        marked.discard(path)
    draft["viewed"] = sorted(marked)
    panel.save_draft(cid, draft)
    return ctx._json({"ok": True, "viewed": draft["viewed"]})


@routes.post_route("/api/send")
def post_send(ctx, data, caller):
    """POST /api/send."""
    card = _route_card(ctx, data, "/api/send", guarded=True)
    if card is None:
        return None
    task, cid, draft = card
    # rig-panel-2026-09-28-a-note-sent-to-a-superseded-attempt-says-ok-and-goes-nowhere:
    # checked before anything is queued, and before the "nothing to send" guard below - a
    # note aimed at a conversation already gone used to answer {ok: true} and then sit in
    # data/reviews/ while the bridge retried a 404 every minute forever.
    if panel.conversation_confirmed_gone(cid):
        latest = panel._latest_open_attempt_cid(cid)
        if latest:
            return ctx._json({"ok": False, "error":
                               "this room's own conversation is gone - the task's own later "
                               "attempt is %s; send there instead" % latest[:8]}, 409)
        return ctx._json({"ok": False, "error": "this room's own conversation is gone"}, 409)
    draft["note"] = data.get("note") or ""
    if not draft["comments"] and not draft["note"].strip():
        return ctx._json({"ok": False, "error": "nothing to send"})
    # merged with a note the bridge has not taken yet (e.g. the review's own defects), not over it
    panel._mailbox.post_note(panel.REVIEW_DIR, cid, {"cid": cid, "branch": task.get("branch"), "title": task.get("title"),
                                         "comments": draft["comments"], "note": draft["note"]})
    panel.save_draft(cid, {"comments": [], "note": "", "viewed": draft.get("viewed") or []})
    return ctx._json({"ok": True})


@routes.post_route("/api/decide")
def post_decide(ctx, data, caller):
    """POST /api/decide."""
    card = _route_card(ctx, data, "/api/decide", guarded=True)
    if card is None:
        return None
    task, cid, draft = card
    action = str(data.get("action") or "")
    # the-panel-is-where-a-card-lives: every action a room's card offers.
    # `buildfix` is the card's own action for a build that fails on the branch head (bridge.py `card_actions`); the
    # old review page offered it and this list refused it.
    if action not in ("merge", "park", "overrule", "fix", "task", "minors", "reviewer", "preview", "automerge_stop", "revert", "buildfix", "mark_merged"):
        return ctx._json({"ok": False, "error": "unknown action"})
    os.makedirs(panel.REVIEW_DIR, exist_ok=True)
    busy = panel._rigcore_decisions.pending(panel.REVIEW_DIR, cid)
    if busy and not busy["slow"]:         # a second click would be a second decision; a stuck one may be replaced
        return ctx._json({"ok": False, "error": "a decision is already being carried out", "pending": busy["id"]})
    # a-panel-merge-says-what-happened: the decision carries an id, the answer names it, and
    # the page waits for the bridge's outcome with that id instead of stopping at "passed on".
    pending = "%d-%s" % (int(time.time() * 1000), os.urandom(3).hex())
    try:
        os.remove(os.path.join(panel.REVIEW_DIR, "%s.decision.result" % cid))
    except OSError:
        pass
    panel._mailbox.post(panel.REVIEW_DIR, "%s.decision.json" % cid, {
        "cid": cid, "action": action, "branch": task.get("branch"), "base": task.get("base"), "id": pending})
    panel.state_poke()                                           # the owner decided: the state says `deciding` at the next build, not in 20 s
    return ctx._json({"ok": True, "pending": pending})


@routes.post_route("/api/confirm")
def post_confirm(ctx, data, caller):
    """POST /api/confirm."""
    card = _route_card(ctx, data, "/api/confirm")
    if card is None:
        return None
    task, cid, draft = card
    # rig-panel-confirm: the panel's own path to `bridge.py`'s `respond_confirmation()` -
    # parallel to `/api/decide` just above, because this side cannot answer the sandbox
    # itself (only the bridge holds `sandbox_for()`), so it leaves a `.confirm.json` file for
    # `take_reviews()` to pick up on its own tick, the same way `.decision.json` already works.
    accept = bool(data.get("accept"))
    reason = str(data.get("reason") or "")[:500]
    os.makedirs(panel.REVIEW_DIR, exist_ok=True)
    pending = "%d-%s" % (int(time.time() * 1000), os.urandom(3).hex())
    try:
        os.remove(os.path.join(panel.REVIEW_DIR, "%s.decision.result" % cid))
    except OSError:
        pass
    panel._mailbox.post(panel.REVIEW_DIR, "%s.confirm.json" % cid,
                  {"cid": cid, "accept": accept, "reason": reason, "id": pending})
    panel.note_action("room confirm" if accept else "room confirm refuse", cid[:8],
                reason or "(no reason given)", caller=caller)
    return ctx._json({"ok": True, "pending": pending})
