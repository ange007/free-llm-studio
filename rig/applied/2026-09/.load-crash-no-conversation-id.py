# -*- coding: utf-8 -*-
"""Every message in three real Telegram topics crashes with 'Впало на обробці команди' - the owner hit
this live tonight and reported it as breaking after `/load`. Root cause, read from the code:
`set_topic_label()` (bridge.py ~2860) creates a binding entry with only `topic_name` set - no
`conversation_id` - and `create_topic()` calls it immediately after making the Telegram topic, before
anything necessarily binds a real conversation to it. If whatever caller created the topic doesn't also
complete a real `bind()` afterward, the binding is permanently half-built: truthy (so
`if not b: ...` doesn't catch it), but `b["conversation_id"]` throws `KeyError` on the very next message.

Two independent fixes, applied together so a restart picks up both:
1. The crash site becomes defensive - a binding with no conversation_id gets a real, helpful message
   instead of an unhandled KeyError.
2. The three live bindings measured broken tonight are repaired: two match real, known rooms and get
   their conversation_id filled in; the third has no real room behind it (a stage-only "continue with
   clean context" stub) and is cleared so /new works cleanly in that topic instead of crashing forever.

Idempotent: the code patch checks its own marker; the state repair checks each binding for a real
conversation_id before touching it.
"""
import io
import json
import os
import shutil
import time

BRIDGE = "/opt/stacks/oh-telegram/bridge.py"
STATE = "/opt/stacks/oh-telegram/data/state.json"
MARK = "no conversation_id: a real message, not a crash"

# Two of the three broken bindings match rooms this rig already knows about, from tonight's own
# room-by-room audit. The third has no real conversation behind it at all.
REPAIRS = {
    "-1004363991898:10711": "a4f69e5c-7b9c-4036-b58f-232d9e8e0ec4",   # kontrl-tariff-34-benefits-not-editable
    "-1004363991898:10741": "fcca452d-ac46-4ddd-bc6a-080311c3a8f6",   # foundation-test-11-inverted-coverage
}
CLEAR = ["-1004363991898:10588"]   # "продовжити цю ж задачу з чистим контекстом" - a stage stub, no room ever attached

# --- 1. the code patch ---
lines = io.open(BRIDGE, encoding="utf-8").read().split("\n")
if any(MARK in line for line in lines):
    print("  code already patched")
else:
    at = next((i for i, line in enumerate(lines) if line.strip() == 'cid = b["conversation_id"]'), -1)
    assert at > 0, "the crash line has moved or changed - re-check before patching"
    indent = " " * (len(lines[at]) - len(lines[at].lstrip()))
    replacement = [
        indent + '# ' + MARK + ' - set_topic_label() can leave a binding with a topic_name and no',
        indent + '# conversation_id if whatever created the topic never finished binding a room to it.',
        indent + 'if "conversation_id" not in b:',
        indent + '    say2(chat_id, thread, "Ця тема створена, але жодної розмови до неї не привʼязано. '
        + '/new <задача>, щоб почати, або /use <id>, якщо розмова вже існує.")',
        indent + '    return',
        indent + 'cid = b["conversation_id"]',
    ]
    fresh = lines[:at] + replacement + lines[at + 1:]
    shutil.copy2(BRIDGE, BRIDGE + ".bak-load-crash-no-conversation-id")
    text = "\n".join(fresh)
    compile(text, BRIDGE, "exec")   # syntax check before writing
    with io.open(BRIDGE + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(BRIDGE + ".tmp", BRIDGE)
    print("  code patched: %d line(s) replaced with %d" % (1, len(replacement)))

# --- 2. the state repair ---
data = json.load(io.open(STATE, encoding="utf-8"))
bindings = data.get("bindings") or {}
changed = []
for key, cid in REPAIRS.items():
    b = bindings.get(key)
    if b is None:
        print("  %s: not present, skipping" % key)
        continue
    if "conversation_id" in b:
        print("  %s: already has a conversation_id, left alone" % key)
        continue
    b["conversation_id"] = cid
    changed.append("%s -> conversation_id set to %s" % (key, cid))

for key in CLEAR:
    if key in bindings and "conversation_id" not in bindings[key]:
        del bindings[key]
        changed.append("%s -> cleared (no real room behind it)" % key)
    elif key in bindings:
        print("  %s: has a conversation_id now, left alone" % key)

if changed:
    shutil.copy2(STATE, STATE + ".bak-load-crash-%d" % int(time.time()))
    with io.open(STATE + ".tmp", "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(STATE + ".tmp", STATE)
    print("  state repaired:")
    for c in changed:
        print("    " + c)
else:
    print("  state: nothing to repair (already fixed or already clean)")

print("  restart oh-telegram to load both fixes")
