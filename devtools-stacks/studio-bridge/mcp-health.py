"""Check each MCP server with the canvas's own tester, passing the server config it asks for.

`/api/mcp/test` wants the whole server spec, not its name - which is right: it tests a configuration, not a registry entry. The
specs come from the same place conversations get them, so a pass here means the config we hand to agents works, not that some other
config does.

Silent when healthy. The blank-screenshot failure was a server that answered its handshake and returned nothing useful, so the
check asks for the tool list rather than a ping, and complains in the chat only when something is actually broken.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import urllib.error
import urllib.request

loader = importlib.machinery.SourceFileLoader("bridge", "/app/bridge.py")
b = importlib.util.module_from_spec(importlib.util.spec_from_loader("bridge", loader))
loader.exec_module(b)


def specs():
    try:
        settings = b.canvas_agent_settings("full", [])
        config = settings.get("mcp_config") or {}
        if config:
            return config
    except Exception as e:                                             # noqa: BLE001
        print("the settings did not parse:", str(e)[:100])
    try:
        return b.settings_mcp_servers() or {}
    except Exception:                                                  # noqa: BLE001
        return {}


def test_server(name, spec):
    body = {"name": name, "server": spec, "timeout": 25}
    request = urllib.request.Request(
        b.api_base() + "/mcp/test", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            out = json.load(response)
    except urllib.error.HTTPError as e:
        return False, "HTTP %s %s" % (e.code, e.read()[:130].decode("utf-8", "replace"))
    except Exception as e:                                             # noqa: BLE001
        return False, str(e)[:130]
    if not isinstance(out, dict):
        return True, str(out)[:80]
    if out.get("success") is False or out.get("ok") is False:
        return False, json.dumps(out, ensure_ascii=False)[:150]
    tools = out.get("tools") or out.get("tool_names") or []
    if isinstance(tools, dict):
        tools = list(tools)
    return (len(tools) > 0), ("%d tools" % len(tools)) if tools else "listed no tools"


config = specs()
print("servers in the settings:", ", ".join(config) or "none")
broken, lines = [], []
for name, spec in config.items():
    ok, detail = test_server(name, spec)
    lines.append("  %-13s %-8s %s" % (name, "ok" if ok else "BROKEN", detail))
    if not ok:
        broken.append("%s — %s" % (name, detail))
print(chr(10).join(lines) if lines else "  nothing was checked")

if broken and os.environ.get("MCP_HEALTH_NOTIFY", "1") == "1":
    text = ("MCP servers listing no tools:" + chr(10) + chr(10)
            + chr(10).join("- " + row for row in broken))
    try:
        for chat in list(b.allowed_chats())[:1]:
            b.say(int(chat), text)
    except Exception as e:                                             # noqa: BLE001
        print("the message did not go out:", str(e)[:100])

sys.exit(1 if broken else 0)
