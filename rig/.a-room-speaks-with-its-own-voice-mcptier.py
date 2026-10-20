#!/usr/bin/env python3
"""`switch_model` keeps the room's own key instead of replacing it with the shared one.

Runs on LXC 109. Patches /opt/stacks/conversation-mcp/server.py.

The agent-facing contract does not change: `switch_model(tier, reason, allow_paid)` takes the same
arguments, answers the same shape, and needs no new permission. The previous execution log expected
the repair to route the switch through the panel and so to change that contract; it does not have to.
The canvas will hand a stored LLM secret back *encrypted* (`GET /api/profiles/<name>` with
`X-Expose-Secrets: encrypted`) and decrypts whatever `switch_llm` is given
(`_secrets_exposure.decrypt_incoming_llm_secrets`), so this container can put a room's own key back on
the room without ever holding the value and without holding any management credential.

`POST /key/{key}/regenerate`, the other candidate, is Enterprise-gated on this licence and refused
even to the master key - measured on the gateway 2026-09-10:

    500 {"error":{"message":"Regenerating Virtual Keys is an Enterprise feature, You must be a
     LiteLLM Enterprise user to use this feature. ..."}}
"""
import ast
import io
import os
import sys

PATH = "/opt/stacks/conversation-mcp/server.py"
BACKUP = PATH + ".bak-a-room-speaks-with-its-own-voice-mcptier"
MARKER = "def _room_key_for("

ANCHOR = [
    '            "%s/api/conversations/%s/switch_llm" % (CANVAS_URL, cid),',
    '            json={"llm": {"model": "litellm_proxy/" + name, "base_url": LITELLM_URL,',
    '                          "api_key": LITELLM_KEY, "usage_id": "agent",',
]
NEW = [
    '            "%s/api/conversations/%s/switch_llm" % (CANVAS_URL, cid),',
    '            json={"llm": {"model": "litellm_proxy/" + name, "base_url": LITELLM_URL,',
    "                          # The room's own key when it has one, the shared key when it does not.",
    "                          # A switch rewrites the whole LLM object, so before this it always",
    "                          # rewrote the key too - and a room dispatched with a key of its own",
    "                          # lost it, with its rpm limit and its budget, the moment it changed",
    "                          # tier. What arrives here is the canvas's own encrypted form of the",
    "                          # value, which the switch_llm route decrypts itself; this container",
    "                          # never sees the key and holds nothing that could mint one.",
    '                          "api_key": _room_key_for(cid) or LITELLM_KEY,',
    '                          "usage_id": "agent",',
]

# The old comment beside `extra_headers` said the room's key could not be preserved. It can now, four
# lines above it, so the comment is a lie about the code it stands in - replaced rather than left.
STALE = [
    "                          # Who spent this, from here on. A switch puts the shared key back on the",
    "                          # room (`api_key` is write-only on this API and reads back as null, so this",
    "                          # cannot know the room's own key to preserve it), and without this header",
    "                          # everything the room does after a tier change would go back to being",
    "                          # unattributable - which is the state this whole change exists to end.",
]
FRESH = [
    "                          # Who spent this, from here on - and a second belt beside the key. A room",
    "                          # the bridge created has no key of its own, and a room whose kept key",
    "                          # could not be read falls back to the shared one; in both cases this",
    "                          # header is the only thing that still names the room, so it stays.",
    "                          # `api_key` is write-only on this API and reads back as null, which is",
    "                          # why the value above comes from the canvas's profile store rather than",
    "                          # from the conversation.",
]

HELPER = '''
# The name of the profile carrying one room's own gateway key. The same rule is written literally in
# `bridge.py` and in `room_keys.profile_for` on the host: eight characters of the room's uuid. Three
# separate processes with no importable module in common, so it is three literals rather than one.
ROOM_KEY_PROFILE = "roomkey-"
# What the canvas's encrypted form looks like (`openhands/sdk/utils/cipher.py`). Checked rather than
# assumed: if this ever read back a plaintext key, sending it on would put a plaintext key through
# this process for no reason, and falling back to the shared key is the better failure.
FERNET_PREFIX = "gAAAAA"


def _room_key_for(cid):
    """This room's own gateway key in the canvas's encrypted form, or "" when it has none.

    A room dispatched by the panel gets a key of its own at dispatch, with its own rpm limit and its
    own budget, and its spend rows name the room and the task. A tier switch used to undo all of that:
    `switch_llm` takes a whole LLM object, so it decided the key too, and the only key this container
    has is the shared one.

    `POST /key/{key}/regenerate` would have re-issued the room's key under the same identity; it is
    Enterprise-gated on this licence and refused even to the master key (measured 2026-09-10:
    *"Regenerating Virtual Keys is an Enterprise feature"*). So the dispatcher keeps the value in the
    canvas's own LLM profile store, and this reads it back encrypted. Nothing secret passes through
    here, and every failure answers "" so that a tier switch still happens - losing the attribution is
    better than refusing the switch the agent asked for.
    """
    stem = str(cid or "").replace("-", "")[:8]
    if len(stem) < 8:
        return ""
    try:
        response = requests.get(
            "%s/api/profiles/%s%s" % (CANVAS_URL, ROOM_KEY_PROFILE, stem),
            headers={"X-Expose-Secrets": "encrypted"}, timeout=25)
    except Exception:                                        # noqa: BLE001 - the shared key still works
        return ""
    # 404 is the ordinary answer for a room nobody dispatched, and means nothing is wrong.
    if response.status_code != 200:
        return ""
    try:
        got = str(((response.json() or {}).get("config") or {}).get("api_key") or "")
    except Exception:                                        # noqa: BLE001
        return ""
    return got if got.startswith(FERNET_PREFIX) else ""


'''


def find(lines, anchor, what):
    """The one index where `anchor` (a list of whole lines) sits, or -1."""
    hits = [index for index in range(len(lines) - len(anchor) + 1)
            if lines[index:index + len(anchor)] == anchor]
    assert len(hits) < 2, "%s: anchor matches %d times" % (what, len(hits))
    return hits[0] if hits else -1


def main():
    text = io.open(PATH, encoding="utf-8").read()
    lines = text.split("\n")
    did = []

    if MARKER not in text:
        at = find(lines, ANCHOR, "switch_model body")
        assert at >= 0, "switch_model body anchor not found"
        lines = lines[:at] + NEW + lines[at + len(ANCHOR):]
        did.append("switch_model body at line %d: %d -> %d lines"
                   % (at + 1, len(ANCHOR), len(NEW)))
        # The helper goes immediately before the tool that uses it.
        where = lines.index("@mcp.tool()",
                            lines.index('LITELLM_KEY = os.environ.get("LITELLM_KEY") or ""'))
        while not lines[where + 1].startswith("def switch_model("):
            where = lines.index("@mcp.tool()", where + 1)
        lines = ("\n".join(lines[:where]) + HELPER + "\n".join(lines[where:])).split("\n")
        did.append("helper before switch_model")

    at = find(lines, STALE, "stale comment")
    if at >= 0:
        lines = lines[:at] + FRESH + lines[at + len(STALE):]
        did.append("stale comment at line %d: %d -> %d lines" % (at + 1, len(STALE), len(FRESH)))

    if not did:
        print("already installed:", PATH)
        return 0
    fresh = "\n".join(lines)
    for line in did:
        print("  ", line)

    ast.parse(fresh)
    if not os.path.exists(BACKUP):
        with io.open(BACKUP, "w", encoding="utf-8") as handle:
            handle.write(text)
    tmp = PATH + ".new"
    with io.open(tmp, "w", encoding="utf-8") as handle:
        handle.write(fresh)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, PATH)
    print("patched", PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
