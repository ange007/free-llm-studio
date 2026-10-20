# -*- coding: utf-8 -*-
"""Do the providers we have no key for actually list their models without one? Measure, do not assume.

`provider-discover` refuses before it asks: if the provider's class `needs_key` and the registry entry does
not say `secret: false`, and no key is in the environment, it returns "no key in the environment". The audit
claims eighteen of them would answer anyway. This asks each one - a plain GET of the models path, no
Authorization header - and counts.

Nothing is written. The point is to know whether the refusal costs us a catalogue.
"""
import io
import json
import os
import urllib.error
import urllib.request

REGISTRY = "/etc/litellm/providers-registry.json"
ENV_FILE = "/etc/litellm/.env"


def env_value(name):
    try:
        for line in io.open(ENV_FILE, encoding="utf-8"):
            if line.strip().startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


data = json.load(io.open(REGISTRY, encoding="utf-8"))
classes = data.get("classes") or {}
providers = data.get("providers") or []

answered, refused, skipped = [], [], []
for item in providers:
    kind = classes.get(str(item.get("class"))) or {}
    if not kind.get("discoverable"):
        skipped.append((item.get("id"), "class not discoverable"))
        continue
    base = item.get("api_base")
    if not base:
        skipped.append((item.get("id"), "no api_base"))
        continue
    have_key = any(env_value(name) for name in (item.get("env") or []))
    if have_key:
        skipped.append((item.get("id"), "we have a key"))
        continue

    path = kind.get("models_path") or "/models"
    url = base.rstrip("/") + path
    request = urllib.request.Request(url, headers={"User-Agent": "free-llm/1.0 (registry check)"})
    try:
        with urllib.request.urlopen(request, timeout=12) as answer:
            payload = json.load(answer)
        rows = payload.get("data") if isinstance(payload, dict) else payload
        count = len(rows) if isinstance(rows, list) else "?"
        answered.append((item.get("id"), url, count))
    except urllib.error.HTTPError as error:
        refused.append((item.get("id"), url, "HTTP %s" % error.code))
    except Exception as error:                                     # noqa: BLE001
        refused.append((item.get("id"), url, str(error)[:60]))

print("  %d provider(s) with no key answered a keyless listing:" % len(answered))
for name, url, count in sorted(answered):
    print("     %-16s %-52s %s model(s)" % (name, url[:52], count))
print("  %d refused:" % len(refused))
for name, url, why in sorted(refused)[:14]:
    print("     %-16s %-52s %s" % (name, url[:52], why))
print("  %d not asked (%s)" % (len(skipped), ", ".join(sorted({why for _n, why in skipped}))))
