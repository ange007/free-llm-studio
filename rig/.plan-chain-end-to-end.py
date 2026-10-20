#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Measure the `plan` chain end to end: every step answers, or it is gone.

`rig-model-14`'s acceptance line asks for exactly this, and `llm-verify` does not cover it - its
`ALIASES` list holds 11 names and neither `plan` nor `plan-paid` is among them, which is part of why three
dead deployments sat on the lane's head unnoticed.

For each name the config or the chains mention, this says what it *is* (a deployment, an alias onto a live
group, or absent) and then asks it a one-token question through the proxy. Reads the gateway key from the
file that owns it and never prints it.
"""
import io
import json
import time
import urllib.error
import urllib.request

import yaml

CONFIG = "/etc/litellm/config.yaml"
PROXY = "http://127.0.0.1:4000/v1"


def master_key():
    for line in io.open("/etc/litellm/.env", encoding="utf-8"):
        if line.startswith("LITELLM_MASTER_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("no LITELLM_MASTER_KEY in /etc/litellm/.env")


KEY = master_key()
config = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}
settings = config.get("router_settings") or {}
alias = settings.get("model_group_alias") or {}
deployments = {}
for entry in config.get("model_list") or []:
    deployments.setdefault(str(entry.get("model_name")), []).append(
        str((entry.get("litellm_params") or {}).get("model")))

# Every name on or reachable from the lane, in chain order where there is one.
chain_of = {}
for kind in ("fallbacks", "content_policy_fallbacks", "context_window_fallbacks"):
    for row in settings.get(kind) or []:
        if isinstance(row, dict):
            for name, links in row.items():
                chain_of.setdefault(str(name), {})[kind] = list(links or [])

names = sorted({n for n in list(deployments) + list(alias) + list(chain_of)
                if n.startswith("plan") or n == "lane"})

print("== what each step is")
for name in names:
    served = deployments.get(name) or []
    if served:
        what = "deployment  -> %s" % ", ".join(m[:52] for m in served)
    elif str(alias.get(name) or "") in deployments:
        what = "alias       -> %s (%d deployment(s))" % (alias[name], len(deployments[alias[name]]))
    elif name in alias:
        what = "alias       -> %s  [TARGET HAS NO DEPLOYMENT]" % alias[name]
    else:
        what = "absent      -  no deployment and no alias"
    print("  %-16s %s" % (name, what))
    links = chain_of.get(name) or {}
    for kind, ls in sorted(links.items()):
        print("      %-26s %s" % (kind, ls))

print("\n== does each step answer? (one-token question through the proxy)")
worst = 0
for name in names:
    resolves = bool(deployments.get(name)) or str(alias.get(name) or "") in deployments
    if not resolves:
        print("  %-16s GONE     - no deployment, no alias; the chains no longer name it" % name)
        continue
    body = json.dumps({"model": name, "max_tokens": 16,
                       "messages": [{"role": "user", "content": "say ok"}]}).encode()
    request = urllib.request.Request(PROXY + "/chat/completions", data=body, headers={
        "Content-Type": "application/json", "Authorization": "Bearer " + KEY,
        "User-Agent": "free-llm/1.0 (+https://github.com/free-llm; model routing gateway)"})
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            data = json.load(response)
            served = response.headers.get("x-litellm-model-name") or ""
        took = time.time() - started
        text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        print("  %-16s ANSWERS  %6.1fs  served=%-44s %r"
              % (name, took, (served or data.get("model") or "")[:44], text.strip()[:24]))
    except urllib.error.HTTPError as error:
        took = time.time() - started
        detail = ""
        try:
            detail = error.read().decode("utf-8", "replace")[:150]
        except Exception:                                         # noqa: BLE001
            pass
        worst = max(worst, 1)
        print("  %-16s HTTP %-4s %6.1fs  %s" % (name, error.code, took, detail))
    except Exception as error:                                    # noqa: BLE001
        worst = max(worst, 1)
        print("  %-16s FAILED   %6.1fs  %s" % (name, time.time() - started, str(error)[:110]))
raise SystemExit(worst)
