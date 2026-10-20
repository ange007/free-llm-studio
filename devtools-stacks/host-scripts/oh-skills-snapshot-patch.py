#!/usr/bin/env python3
"""Refresh the account-level `agent_context.skills` snapshot, the same way oh-suffix-patch refreshes
the suffix.

A conversation started through the bridge gets fresh skills because `start_conversation()` strips this
field from the request it sends, so the server loads straight from disk. A conversation started
directly in the Canvas browser is built from the STORED account settings as-is, and if a skill file has
been edited since those settings were last saved, the GUI conversation gets the OLD content — proven
tonight: 00-defaults was answering in English again, and the stored snapshot turned out to be 3392 B
against a current file north of 4 KB.

There is no "clear this field" call; PATCHing it with any value makes the server re-snapshot the skills
fresh from disk as a side effect, which is the whole fix. Run this after every skill edit, same as
oh-suffix-patch — ideally called from oh-apply-config so it never has to be remembered separately.
"""
import json
import sys
import urllib.error
import urllib.request

CANVAS = "http://localhost:8000/api/settings"


def req(url, method, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=40) as resp:
        raw = resp.read().decode()
    return json.loads(raw) if raw.strip() else {}


def detail(exc):
    if hasattr(exc, "read"):
        try:
            return exc.read().decode()[:300]
        except Exception:
            return ""
    return ""


def snapshot_size(agent_settings):
    skills = (agent_settings.get("agent_context") or {}).get("skills") or []
    return {s.get("name"): len(s.get("content") or "") for s in skills if isinstance(s, dict)}


def main():
    try:
        cur = req(CANVAS, "GET")
    except Exception as e:
        print("  [!!] the GET did not go through: %s" % str(e)[:70])
        return 1

    before = snapshot_size(cur.get("agent_settings") or {})
    if not before:
        print("  [ok] there is no skills snapshot — nothing to freeze")
        return 0

    try:
        req(CANVAS, "PATCH", {"agent_settings_diff": {"agent_context": {"skills": []}}})
    except Exception as e:
        print("  [!!] the PATCH did not go through: %s %s" % (str(e)[:60], detail(e)))
        return 1

    after = snapshot_size((req(CANVAS, "GET").get("agent_settings") or {}))
    changed = [n for n in before if before.get(n) != after.get(n)]
    print("  [->] skills snapshot updated: %d files, %d changed" % (len(after), len(changed)))
    for n in changed[:8]:
        print("       %-20s %d B -> %d B" % (n, before.get(n, 0), after.get(n, 0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
