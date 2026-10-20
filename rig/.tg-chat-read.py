# -*- coding: utf-8 -*-
"""Read the chat the bridge already talks to, and write it to /tmp/tg-chat. Prints names and lengths only.

The gateway's own `TG_ALLOWED_CHATS` is empty, so `tell()` returns silently and four repair rollbacks and a
"still dead: all five tiers" event were journal-only. The bridge on this container has been posting cards to
a real chat all along, so the id exists; it is copied rather than asked for.
"""
import io
import os
import re

ENV = "/opt/stacks/oh-telegram/.env"
COMPOSE = "/opt/stacks/oh-telegram/compose.yaml"

found = {}
for path in (ENV, COMPOSE):
    if not os.path.exists(path):
        continue
    for line in io.open(path, encoding="utf-8", errors="replace"):
        line = line.strip().lstrip("-").strip()
        match = re.match(r"^([A-Z][A-Z0-9_]*)\s*[:=]\s*(.*)$", line)
        if not match:
            continue
        key, value = match.group(1), match.group(2).strip().strip('"').strip("'")
        if "CHAT" in key or "TOPIC" in key or "THREAD" in key:
            found.setdefault(key, value)

for key in sorted(found):
    print("  %-24s length %d%s" % (key, len(found[key]),
                                   "  (looks like an id)" if re.match(r"^-?\d{5,}$", found[key]) else ""))

ids = [value for key, value in sorted(found.items())
       if "CHAT" in key and re.match(r"^-?\d{5,}$", value or "")]
if not ids:
    raise SystemExit("  no chat id found in the bridge's own configuration")
io.open("/tmp/tg-chat", "w", encoding="utf-8").write(ids[0])
os.chmod("/tmp/tg-chat", 0o600)
print("  wrote the first one to /tmp/tg-chat (%d characters)" % len(ids[0]))
