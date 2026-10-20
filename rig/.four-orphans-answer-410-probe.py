#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only: what each denied NIM deployment actually answers, and how many deployments its group has.

One request per name, by name, the way `model-prune` already does daily at 10:20 - so this adds nothing a
lane's capacity is not already paying. `minimax` is asked too because it is the one denied deployment that
is *routed*: `fallbacks` names it from `critic`, and it is the only deployment its group has.
"""
import io
import json
import time
import urllib.request

import yaml

CONFIG = "/etc/litellm/config.yaml"
NAMES = ["plan-fb-nim", "reasoning-fb-nim", "review-fb-nim", "code-fb-nim", "minimax", "critic"]


def master_key():
    for line in io.open("/etc/litellm/.env", encoding="utf-8"):
        if line.startswith("LITELLM_MASTER_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("no LITELLM_MASTER_KEY")


KEY = master_key()
cfg = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}
entries = cfg.get("model_list") or []
router = cfg.get("router_settings") or {}

print("group sizes in the live config:")
for name in NAMES:
    same = [e for e in entries if str(e.get("model_name")) == name]
    print("   %-18s %d deployment(s): %s"
          % (name, len(same),
             ", ".join(str((e.get("litellm_params") or {}).get("model")) for e in same) or "-"))
print()
print("chain rows naming any of them:")
for kind in ("fallbacks", "content_policy_fallbacks", "context_window_fallbacks"):
    for row in router.get(kind) or []:
        for head, chain in (row or {}).items():
            if head in NAMES or any(n in NAMES for n in (chain or [])):
                print("   %-26s %s -> %s" % (kind, head, chain))
alias = router.get("model_group_alias") or {}
hits = {k: v for k, v in alias.items() if k in NAMES or str(v) in NAMES}
print("model_group_alias rows naming any of them: %s" % (hits or "none"))
print()

for name in NAMES:
    body = json.dumps({"model": name,
                       "messages": [{"role": "user", "content": "say ok"}]}).encode()
    req = urllib.request.Request("http://localhost:4000/v1/chat/completions", data=body,
                                 headers={"Authorization": "Bearer " + KEY,
                                          "Content-Type": "application/json"})
    t0 = time.time()
    try:
        d = json.loads(urllib.request.urlopen(req, timeout=150).read())
        print("   %-18s ANSWERS   %5.1fs  served=%s" % (name, time.time() - t0, d.get("model", "?")))
    except Exception as error:                                        # noqa: BLE001
        text = str(error)
        code = getattr(error, "code", "")
        detail = ""
        if hasattr(error, "read"):
            try:
                detail = error.read().decode("utf-8", "replace")[:180]
            except Exception:                                         # noqa: BLE001
                detail = ""
        print("   %-18s HTTP %-4s %5.1fs  %s" % (name, code or "-", time.time() - t0,
                                                 (detail or text)[:180]))
