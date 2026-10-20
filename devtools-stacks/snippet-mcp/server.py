#!/usr/bin/env python3
"""One tool: hand a small, self-contained coding job to the `snippet` lane and get code back.

A server of its own rather than a fifth tool in `conversation-mcp`, for the reason the agent profiles
already give for leaving context7 and websearch out of `default`: a server's schemas are resent on every
step of every room that mounts it. Mounting `conversation` to reach this tool would add its other four
tools to each request as well. Here the cost of offering the tool is this one schema, and a profile that
should not have it simply does not name the server.

An MCP tool, not a canvas client tool, on purpose: a client tool's name binds to one parameter schema
per canvas process, so a schema change needs a name bump or every new conversation fails with 422
(`ask_user_v1` -> `ask_user_v2`, log.md). An MCP tool's schema is read from this server when a
conversation starts, so it can change with a rebuild of this container.

The worker's output is never trusted: the answer says so, and the skill that tells a room when to call
this says the room must run the tests itself.
"""
import os

import requests
from mcp.server.mcpserver import MCPServer

import write_code as wc

LITELLM_URL = (os.environ.get("LITELLM_URL") or "").rstrip("/")
LITELLM_KEY = os.environ.get("LITELLM_KEY") or ""
CANVAS_URL = os.environ.get("CANVAS_URL", "http://agent-canvas:8000")
CANVAS = requests.Session()
if os.environ.get("CANVAS_SESSION_KEY"):
    CANVAS.headers["X-Session-API-Key"] = os.environ["CANVAS_SESSION_KEY"]

mcp = MCPServer("snippet")


def _running_room():
    """The id of the one running conversation, for the spend log only; "" when it is not exactly one.

    Unlike `conversation-mcp`, nothing here acts on the conversation, so an ambiguous answer only costs
    attribution and never refuses the call.
    """
    try:
        r = CANVAS.get(CANVAS_URL + "/api/conversations/search?limit=20", timeout=10)
        items = (r.json() or {}).get("items") or []
    except Exception:                                        # noqa: BLE001
        return ""
    running = [c for c in items if str(c.get("execution_status")) == "running"]
    return str(running[0].get("id") or "") if len(running) == 1 else ""


@mcp.tool()
def write_code(spec: str, language: str, context_snippets: list[str] | None = None, tests: str = "",
               signature: str = "") -> dict:
    """Have a small cheap model write one self-contained piece of code from a precise spec. Returns code only.

    For: a pure function, a test file, a regex, a SQL query, a small component - when you can state the
    signature and behaviour exactly and paste everything it needs. Not for: edits across files, or code that
    needs repository knowledge you cannot paste. The prompt is refused (not cut) above ~6000 tokens.

    spec: what the code must do - inputs, outputs, edge cases, errors.
    language: e.g. python, php, typescript, javascript, sql, bash.
    context_snippets: code the worker must match or call (signatures, types, a neighbouring function).
    tests: tests the code must pass; they are shown to the worker, not run.
    signature: the exact signature or interface to implement.

    The result is UNVERIFIED. Write it to a file yourself and run the tests before relying on it.
    """
    if not LITELLM_URL or not LITELLM_KEY:
        return {"ok": False, "error": "this container has no LiteLLM address or key"}
    result = wc.write_code(LITELLM_URL, LITELLM_KEY, spec, language, context_snippets, tests, signature,
                           room=_running_room())
    if result.get("ok"):
        result["note"] = ("UNVERIFIED output of a small model. Save it, then run the tests; if they fail, "
                          "fix it yourself or call again with the failure in `spec`.")
    return result


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=int(os.environ.get("PORT", "8939")))
