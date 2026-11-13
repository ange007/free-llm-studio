#!/usr/bin/env python3
"""Tools an agent uses on its own conversation — compacting context, and later switching model.

Kept apart from `serverkit-mcp` on purpose. That server is about the machine where the applications run, and it
is replaceable: another panel, another host, a different way of starting a dev server. Nothing here depends on
any of that — it talks to the agent server about the conversation itself, so a project that never heard of
ServerKit still wants these.

The conversation being acted on is «the one that is running»: a tool has no way to learn the id of the
conversation calling it, and the agent is mid-step while the call happens, so exactly one conversation is
running. When that is not true the tools refuse — compacting the wrong conversation's history cannot be undone.
"""
import json
import os
import sys

import requests
from mcp.server.mcpserver import MCPServer

CANVAS_URL = os.environ.get("CANVAS_URL", "http://agent-canvas:8000")
TIMEOUT = float(os.environ.get("CANVAS_TIMEOUT", "120"))

# The canvas will not "run wide-open by default": on a host where `LOCAL_BACKEND_API_KEY` is blank it
# mints a session key and answers `401 {"detail":"Unauthorized"}` to every route, and this container
# has no way to read the key file that lands on the host. `oh-provision` step 5b pins the value and
# writes it into this stack's own `.env`, which compose hands over as `CANVAS_SESSION_KEY`.
#
# One session rather than a header argument at each of the four call sites: adding the fifth call is
# how the header gets forgotten.
CANVAS = requests.Session()
if os.environ.get("CANVAS_SESSION_KEY"):
    CANVAS.headers["X-Session-API-Key"] = os.environ["CANVAS_SESSION_KEY"]

mcp = MCPServer("conversation")

ACTIVE_CONVERSATION_STATUSES = {"running", "starting", "waiting_for_confirmation"}
IDLE_CONVERSATION_STATUSES = {"idle"}


def _running_conversation():
    """(id, error) of the conversation calling this tool, identified by being the one that is running."""
    try:
        response = CANVAS.get(CANVAS_URL + "/api/conversations/search?limit=20", timeout=15)
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:                                 # noqa: BLE001 - reported to the model
        return None, "could not get the list of conversations: %s %s" % (type(exc).__name__, str(exc)[:100])

    items = payload.get("items") if isinstance(payload, dict) else payload
    running = [c for c in (items or []) if str(c.get("execution_status")) == "running"]
    if len(running) == 1:
        return running[0].get("id"), ""
    if not running:
        return None, "no conversation is running — I cannot tell which one to clean"
    return None, "%d conversations are running — I will not guess which one to clean" % len(running)


def _all_conversations():
    """Read every page from the Canvas search endpoint; a missing page is not an empty result."""
    conversations = []
    page_id = None
    seen_pages = set()
    for _ in range(200):
        params = {"limit": 100}
        if page_id:
            params["page_id"] = page_id
        response = CANVAS.get(CANVAS_URL + "/api/conversations/search", params=params, timeout=15)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise ValueError("Canvas conversation search returned an invalid page")
        conversations.extend(payload["items"])
        next_page = payload.get("next_page_id")
        if not next_page:
            return conversations
        next_page = str(next_page)
        if next_page in seen_pages:
            raise ValueError("Canvas conversation search repeated a page cursor")
        seen_pages.add(next_page)
        page_id = next_page
    raise ValueError("Canvas conversation search exceeded the page limit")


@mcp.tool()
def active_conversations() -> dict:
    """Return active and idle Canvas conversation identifiers and statuses, without titles or contents.

    A failed or incomplete read is reported as unknown (`known: false`), never as an empty active list. Rig tasks
    and their linked rooms remain available from rig-ops; this tool covers the Canvas conversations themselves.
    """
    try:
        rows = _all_conversations()
    except Exception as exc:                                      # noqa: BLE001 - unknown must remain visible
        return {"ok": False, "known": False,
                "error": "could not read Canvas activity: %s %s" % (type(exc).__name__, str(exc)[:100])}

    conversations = []
    for row in rows:
        status = str((row or {}).get("execution_status") or "").lower()
        if status not in ACTIVE_CONVERSATION_STATUSES | IDLE_CONVERSATION_STATUSES:
            continue
        cid = str((row or {}).get("id") or "")
        if not cid:
            return {"ok": False, "known": False,
                    "error": "Canvas returned a conversation without an identifier"}
        conversations.append({
            "id": cid[:8],
            "status": status,
            "active": status in ACTIVE_CONVERSATION_STATUSES,
            "updated_at": str((row or {}).get("updated_at") or ""),
        })
    return {"ok": True, "known": True, "count": len(conversations), "conversations": conversations}


@mcp.tool()
def clear_context(new_task: str = "") -> dict:
    """Compact this conversation's history into a summary and state the next task.

    Use when the user gives you work unrelated to what you have been doing: the history of a finished task is
    what pulls you back into it. The conversation keeps its tools, model, sandbox and topic — only the context is
    replaced by a summary of what happened.

    Do not use it to escape a hard problem mid-task: the details you would lose are the ones you need. And if the
    next task needs tools this conversation was not created with — a browser, for instance — say so and ask the
    user instead: a conversation's tool set is fixed when it starts, so that case needs a new conversation.

    `new_task` is echoed back so the goal survives the compaction in your own words.
    """
    cid, why = _running_conversation()
    if not cid:
        return {"ok": False, "error": why}
    try:
        response = CANVAS.post("%s/api/conversations/%s/condense" % (CANVAS_URL, cid), timeout=TIMEOUT)
        ok = response.status_code < 300
    except Exception as exc:                                 # noqa: BLE001
        return {"ok": False, "error": "%s %s" % (type(exc).__name__, str(exc)[:120])}
    return {"ok": ok, "conversation": str(cid)[:8], "status": response.status_code,
            "next_task": new_task,
            "note": ("The history has been condensed. The previous task is closed — do not return to it. Before "
                     "acting, check on disk what already exists." if ok else response.text[:200])}


@mcp.tool()
def context_size() -> dict:
    """How much of this conversation's context is in use, and when it was last compacted.

    Worth checking before starting something long: a conversation already near the compaction threshold will
    lose the beginning of the new work, and clearing first costs one call instead of an hour of re-reading.
    """
    cid, why = _running_conversation()
    if not cid:
        return {"ok": False, "error": why}
    try:
        response = CANVAS.get("%s/api/conversations/search?limit=20" % CANVAS_URL, timeout=15)
        items = response.json().get("items") or []
    except Exception as exc:                                 # noqa: BLE001
        return {"ok": False, "error": "%s %s" % (type(exc).__name__, str(exc)[:120])}

    for conversation in items:
        if conversation.get("id") != cid:
            continue
        stats = conversation.get("stats") or {}
        usage = (stats.get("usage_to_metrics") or {}) if isinstance(stats, dict) else {}
        model, cost = "?", None
        for entry in usage.values():
            if isinstance(entry, dict):
                model = str(entry.get("model_name") or "?").split("/")[-1]
                cost = entry.get("accumulated_cost")
                break
        return {"ok": True, "conversation": str(cid)[:8], "model": model,
                "accumulated_cost": cost,
                "note": "The condensation limit is 60000 tokens; the constant part of a request (rules and schemas) is ~14000."}
    return {"ok": False, "error": "the conversation was not in the list"}


LITELLM_URL = (os.environ.get("LITELLM_URL") or "").rstrip("/")
LITELLM_KEY = os.environ.get("LITELLM_KEY") or ""

# Which lanes an agent may pick, and every lane change itself, belong to the panel (`review-server`): it reads the gateway and the rig's
# own lane list, makes the one switch every lane change in the rig goes through (the room's own key, the rig's SDK retry settings, a
# read-back) and records it in the room's `model_switches` like the ladder's own. This container used to carry a lane list of its own
# (no `strong`), a switch body of its own (no retry settings) and no record of the switch.
PANEL_URL = (os.environ.get("PANEL_URL") or "").rstrip("/")
PANEL_TOKEN_FILE = os.environ.get("PANEL_TOKEN_FILE", "/panel-token")

# What a lane is for, in an agent's words. The names come from the panel; a lane with no sentence here is just "a lane of this rig".
LANE_NOTES = {
    "plan": "a strong model for analysis and planning; slower per step",
    "code": "for writing code: faster, shorter answers",
    "review": "re-read your own diff with somebody else's eyes",
    "reasoning": "for tasks that need long thinking about one place",
    "strong": "a few hard steps: the strongest free lane, slower and rate-limited",
    "fast": "small mechanical steps, when speed matters",
    "bulk": "many cheap calls of the same kind",
}


def _panel(path, body=None):
    """(answer, error): one call to the panel's own API. Every call carries the panel's token, mounted read-only into this container:
    a write needs it, and a read needs it once the panel has a password."""
    if not PANEL_URL:
        return None, "this container has no PANEL_URL - the panel decides which lanes exist"
    headers = {}
    try:
        with open(PANEL_TOKEN_FILE, encoding="utf-8") as handle:
            headers["X-Panel-Token"] = handle.read().strip()
    except OSError:
        if body is not None:
            return None, "no panel token at %s" % PANEL_TOKEN_FILE
    try:
        response = requests.request("POST" if body is not None else "GET", PANEL_URL + path, json=body, headers=headers, timeout=120)
        answer = response.json()
    except Exception as exc:                                 # noqa: BLE001 - reported to the model
        return None, "the panel did not answer: %s %s" % (type(exc).__name__, str(exc)[:120])
    return answer, ("" if response.status_code < 300 else str(answer.get("error") or response.status_code)[:200])


@mcp.tool()
def list_models() -> dict:
    """The model tiers this conversation can switch to, and what each one is for.

    Only the working tiers are listed. The rest of the aliases in the proxy are fallback links, not choices.
    """
    answer, error = _panel("/api/dash/lanes")
    if error:
        return {"ok": False, "error": error}
    return {"ok": True, "tiers": {lane: LANE_NOTES.get(lane, "a lane of this rig's gateway") for lane in answer.get("lanes") or []},
            "paid": answer.get("paid") or [],
            "note": "The paid ones require allow_paid=True and spend money from the first call."}


@mcp.tool()
def switch_model(tier: str, reason: str = "", allow_paid: bool = False) -> dict:
    """Switch this conversation to another model tier. Say why in `reason`.

    Worth doing when the work changed shape: a step that failed the same way twice on a cheap tier, a design
    question that needs `plan`, a long mechanical pass that `fast` would finish sooner. Not worth doing because a
    single call was slow.

    The switch applies to this conversation from the next step; nothing in the history changes, and the tool set
    stays as it was. Paid tiers require `allow_paid=True` — they cost money from the first call.
    """
    cid, why = _running_conversation()
    if not cid:
        return {"ok": False, "error": why}
    answer, error = _panel("/api/dash/room-switch", {"cid": cid, "lane": (tier or "").strip(), "reason": reason, "allow_paid": bool(allow_paid)})
    if error:
        return {"ok": False, "error": error}
    return {"ok": True, "tier": answer.get("lane"), "reason": reason,
            "note": "Switched from the next step. The history and the tools are unchanged."}


# ai_command: one call to a small model without a room or a sub-agent. The module and its tasks (data) are
# canvas-workspace/ai_command.py and ai-tasks.json, mounted read-only (compose.yaml); without the mount the tool says so.
sys.path.insert(0, "/usr/local/lib/rig")
try:
    import ai_command as _ai
except ImportError:
    _ai = None


@mcp.tool()
def ai_command(task: str, input: str) -> dict:
    """Ask a small model ONE thing, with no sub-agent and no new room: condense, summarize, translate, classify, extract.

    `task` is a name or alias from the task list (`ai_command("list", "")` shows it, with what each task's input must
    look like); `input` is the text itself. The answer comes back in `text`. Worth it when a piece of text is
    self-contained and long: it costs the text alone, and nothing of it stays in your context.

    It is refused, with the reason, when the input is over the task's cap, when the task's lane costs money and the owner
    has not allowed that, or when this room has used up its calls for today. It never falls back to your own lane. Pictures
    are not made here: run `gen-image "prompt" out.png` in your terminal.
    """
    if _ai is None:
        return {"ok": False, "code": "not_installed", "error": "ai_command.py is not mounted into this container"}
    if str(task).strip().lower() == "list":
        try:
            _defaults, tasks = _ai.load_tasks()
        except (OSError, ValueError) as exc:
            return {"ok": False, "code": "no_tasks", "error": str(exc)[:120]}
        return {"ok": True, "tasks": {name: {"about": t.get("about", ""), "aliases": t.get("aliases", []),
                                              "max_input_chars": t.get("max_input_chars")}
                                      for name, t in tasks.items() if name == t["name"] and (t.get("kind") or "chat") == "chat"}}
    cid, _why = _running_conversation()
    # More than one room running makes the caller unknowable, which must not turn the cap off: those calls share one bucket.
    result = _ai.ai_command(task, input, room=str(cid or "unattributed"), base_url=LITELLM_URL, key=LITELLM_KEY)
    if result.get("code") == "no_output":
        result["error"] = 'pictures are made in your terminal: gen-image "prompt" out.png'
    return result


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=int(os.environ.get("PORT", "8938")))
