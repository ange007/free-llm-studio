# -*- coding: utf-8 -*-
"""The Providers section, server side: read the registry and the real numbers, write an encrypted request.

Two halves, and the split matters:

* **reading** needs no ceremony. The registry says what a provider needs; `usage.json` already carries what
  each configured one actually did today (`allowances[]`: calls, failed, percent of its day capacity, rpm,
  whether it is enabled). So "is it configured" is answered by the gateway's own numbers rather than by
  asking the gateway a question - and a provider in the registry with no allowance row is simply not
  installed yet.
* **writing** is where the rule lives. The panel cannot reach the gateway and must not hold its keys, so a
  request is a **file**: the secret encrypted to the gateway's published public key, the caps in the open,
  written into the mirror where `provider-request-carry` picks it up. If the public key has not been
  published yet, the endpoint refuses rather than writing a key in the clear - that is the one failure mode
  worth being rude about.
"""
import ast
import io

SERVER = "/usr/local/bin/review-server"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused
text = lf(io.open(SERVER, encoding="utf-8").read())

BLOCK = lf('''
REGISTRY_FILE = os.path.join(MIRROR, "..", "..", "docs", "providers-registry.json")
REQUEST_DIR = os.path.join(MIRROR, "requests")
PUBLIC_KEY = os.path.join(MIRROR, "provider-request.pub")


def dash_providers():
    """Every provider the registry knows, with what the gateway's own snapshot says it did today."""
    def produce():
        out = {"rows": [], "error": "", "can_write": os.path.exists(PUBLIC_KEY)}
        try:
            registry = json.load(io.open(os.path.normpath(REGISTRY_FILE), encoding="utf-8"))
        except Exception as error:                                 # noqa: BLE001
            out["error"] = "the registry could not be read: %s" % str(error)[:120]
            return out
        out["caps"] = registry.get("caps") or {}

        live = {}
        try:
            usage = json.load(io.open(os.path.join(MIRROR, "usage.json"), encoding="utf-8"))
            for row in usage.get("allowances") or []:
                live.setdefault(str(row.get("provider") or ""), []).append(row)
        except Exception:                                          # noqa: BLE001 - then only the registry shows
            live = {}

        for item in registry.get("providers") or []:
            rows = live.get(item["id"]) or []
            calls = sum(int(row.get("calls") or 0) for row in rows)
            failed = sum(int(row.get("failed") or 0) for row in rows)
            percent = max([float(row.get("percent") or 0) for row in rows] or [0])
            out["rows"].append({
                "id": item["id"], "name": item.get("name") or item["id"],
                "env": item.get("env") or [], "free": bool(item.get("free")),
                "declared": bool(item.get("installed")),
                "seen": bool(rows), "models": len(rows),
                "calls": calls, "failed": failed, "percent": round(percent, 1),
                "request_cap": max([int(row.get("request_cap") or 0) for row in rows] or [0]),
                "rpm": max([int(row.get("rpm") or 0) for row in rows] or [0]),
                "why": item.get("why") or "", "limits_doc": item.get("limits_doc") or "",
                "secret": item.get("secret") is not False,
            })
        # the ones already carrying traffic first, then the ones worth adding
        out["rows"].sort(key=lambda row: (not row["seen"], not row["free"], row["name"].lower()))
        # any result the gateway sent back
        results = []
        try:
            for name in sorted(os.listdir(REQUEST_DIR))[-5:]:
                if name.endswith(".result.json"):
                    results.append(json.load(io.open(os.path.join(REQUEST_DIR, name), encoding="utf-8")))
        except OSError:
            pass
        out["results"] = results
        return out
    return cached("dash_providers", 60, produce)


def provider_request(data):
    """Write one request for the gateway to pull. Returns (payload, status)."""
    provider = str(data.get("provider") or "")
    action = str(data.get("action_kind") or "check")
    if action not in ("check", "apply"):
        return {"ok": False, "error": "action_kind must be check or apply"}, 400
    try:
        registry = json.load(io.open(os.path.normpath(REGISTRY_FILE), encoding="utf-8"))
    except Exception as error:                                     # noqa: BLE001
        return {"ok": False, "error": "no registry: %s" % str(error)[:100]}, 500
    known = {item["id"]: item for item in registry.get("providers") or []}
    if provider not in known:
        return {"ok": False, "error": "no provider `%s` in the registry" % provider[:40]}, 400

    request = {"provider": provider, "action": action, "written": int(time.time()),
               "from": "panel"}
    for key in ("provider_rpm", "provider_tpm", "provider_request_cap"):
        if data.get(key) not in (None, ""):
            try:
                request[key] = int(data[key])
            except (TypeError, ValueError):
                return {"ok": False, "error": "%s is not a number" % key}, 400
    if data.get("checked_token"):
        request["checked_token"] = str(data["checked_token"])

    secret = str(data.get("secret") or "")
    if secret:
        if not os.path.exists(PUBLIC_KEY):
            # Refusing is the point: without the gateway's public key the only way to send a key would be in
            # the clear, into a directory that syncs to somebody's cloud.
            return {"ok": False, "error": "the gateway has not published its public key yet - run "
                                          "`provider-request-carry` once"}, 409
        try:
            done = subprocess.run(["openssl", "pkeyutl", "-encrypt", "-pubin", "-inkey", PUBLIC_KEY],
                                  input=secret.encode(), capture_output=True, timeout=60)
            if done.returncode:
                raise ValueError((done.stderr or b"").decode()[:120])
            request["secret"] = base64.b64encode(done.stdout).decode()
        except Exception as error:                                 # noqa: BLE001
            return {"ok": False, "error": "the key could not be encrypted: %s" % str(error)[:120]}, 500

    try:
        os.makedirs(REQUEST_DIR, exist_ok=True)
        name = "%s-%d.json" % (provider, int(time.time()))
        io.open(os.path.join(REQUEST_DIR, name), "w", encoding="utf-8").write(
            json.dumps(request, ensure_ascii=False, indent=1))
    except OSError as error:
        return {"ok": False, "error": "the request was not written: %s" % error}, 500
    _CACHE.pop("dash_providers", None)
    return {"ok": True, "request": name, "encrypted": bool(secret),
            "note": "the gateway picks it up within two minutes and writes a result next to it"}, 200

''')

if "def dash_providers(" not in text:
    anchor = lf("\ndef note_action(")
    assert anchor in text, "the anchor moved"
    text = text.replace(anchor, BLOCK + anchor, 1)
    print("  dash_providers() and provider_request() added")

# ---- the GET table
OLD = lf('''            producers = {"rooms": dash_rooms, "tasks": dash_tasks, "queues": dash_queues,''')
NEW = lf('''            producers = {"rooms": dash_rooms, "tasks": dash_tasks, "queues": dash_queues,
                         "providers": dash_providers,''')
if '"providers": dash_providers' not in text:
    assert OLD in text, "the producers table moved"
    text = text.replace(OLD, NEW, 1)
    print("  GET /api/dash/providers added")

# ---- the POST
OLD = lf('''        if parts.path == "/api/dash/settings":''')
NEW = lf('''        if parts.path == "/api/dash/provider":
            body, status = provider_request(data)
            note_action("provider", str(data.get("provider")), body)
            return self._json(body, status)

        if parts.path == "/api/dash/settings":''')
if '"/api/dash/provider"' not in text:
    assert OLD in text, "the POST routes moved"
    text = text.replace(OLD, NEW, 1)
    print("  POST /api/dash/provider added")

for module in ("base64", "subprocess"):
    if "\nimport %s" % module not in text:
        text = text.replace("\nimport html", "\nimport %s\nimport html" % module, 1)
        print("  imported %s" % module)

ast.parse(text)
io.open(SERVER, "w", encoding="utf-8", newline="\n").write(text)
print("  review-server parses")
