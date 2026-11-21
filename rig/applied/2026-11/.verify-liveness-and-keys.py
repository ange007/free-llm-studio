# -*- coding: utf-8 -*-
"""Check the gateway agent's numbers on the gateway: liveness rows, the key gate, the chains, the lanes.

Everything here is read-only except `model-plan --check`, which is a check by contract. No key values are
read or printed.
"""
import io
import subprocess

import yaml

CONFIG = "/etc/litellm/config.yaml"


def sh(command, timeout=300):
    got = subprocess.run(["sh", "-c", command], capture_output=True, text=True, timeout=timeout)
    return ((got.stdout or "") + (got.stderr or "")).strip()


def ask(sql):
    out = sh('su - postgres -c \'psql -d litellm -tAc "%s"\'' % sql.replace('"', '\\"'))
    keep = [line.rstrip() for line in out.split("\n")
            if line.strip() and "community-scripts" not in line and "Provided by" not in line
            and not line.lstrip().startswith(("🌐", "🖥", "🏠", "💡"))
            and "Open WebUI LXC Container" not in line]
    return "\n".join(keep).strip()


print("=== the setting, and the file it lives in")
print(sh("grep -n 'background_health_checks\\|health_check_interval\\|enable_health_check_routing' "
         + CONFIG))

print("=== rows by purpose, last 24 h and last 2 h")
for window in ("24 hours", "2 hours"):
    print("-- %s" % window)
    print(ask(
        "SELECT purpose || ' | rows ' || n::text || ' | prompt_tokens ' || tok::text FROM ("
        " SELECT CASE"
        "   WHEN metadata::jsonb->>'user_api_key_alias' = 'litellm-internal-health-check' THEN 'liveness'"
        "   WHEN metadata::jsonb->>'user_api_key_alias' IS NULL THEN 'unnamed'"
        "   ELSE 'work-or-bench' END AS purpose,"
        " count(*) AS n, coalesce(sum(prompt_tokens),0) AS tok"
        ' FROM "LiteLLM_SpendLogs" WHERE "startTime" > now() - interval \'%s\''
        " GROUP BY 1) t ORDER BY n DESC" % window))

print("=== the last liveness row ever")
print(ask('SELECT coalesce(max("startTime")::text, \'(none)\') FROM "LiteLLM_SpendLogs"'
          " WHERE metadata::jsonb->>'user_api_key_alias' = 'litellm-internal-health-check'"))

print("=== 500s before and after the unroute (Missing credentials)")
print(ask("SELECT window_ || ' | rows ' || n::text FROM ("
          " SELECT CASE WHEN \"startTime\" > now() - interval '2 hours' THEN 'last 2 h'"
          "             ELSE 'the 24 h before that' END AS window_, count(*) AS n"
          ' FROM "LiteLLM_SpendLogs"'
          " WHERE \"startTime\" > now() - interval '26 hours'"
          "   AND (coalesce(metadata::jsonb->>'status','') = 'failure')"
          "   AND coalesce(metadata::jsonb->>'error_information','') ILIKE '%credential%'"
          " GROUP BY 1) t"))

print("=== the config as it stands: deployments and chain lengths")
cfg = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}
router = cfg.get("router_settings") or {}
print("deployments: %d | fallbacks: %d | content_policy: %d | context_window: %d | aliases: %d"
      % (len(cfg.get("model_list") or []),
         len(router.get("fallbacks") or []),
         len(router.get("content_policy_fallbacks") or []),
         len(router.get("context_window_fallbacks") or []),
         len(router.get("model_group_alias") or {})))

print("=== does any chain link point at nothing")
names = {entry.get("model_name") for entry in (cfg.get("model_list") or [])}
names |= set((router.get("model_group_alias") or {}).keys())
dangling = []
for kind in ("fallbacks", "content_policy_fallbacks", "context_window_fallbacks"):
    for row in (router.get(kind) or []):
        for head, tail in row.items():
            for link in ([tail] if isinstance(tail, str) else list(tail or [])):
                if link not in names:
                    dangling.append("%s: %s -> %s" % (kind, head, link))
print("dangling links: %d %s" % (len(dangling), dangling[:6]))

print("=== every os.environ name the config asks for, against .env")
env_names = {line.split("=", 1)[0].strip()
             for line in io.open("/etc/litellm/.env", encoding="utf-8").read().split("\n")
             if "=" in line and not line.lstrip().startswith("#")}
import re
asked = sorted(set(re.findall(r"os\.environ/([A-Z0-9_]+)", io.open(CONFIG, encoding="utf-8").read())))
print("asked %d | present %d | MISSING %s"
      % (len(asked), len([a for a in asked if a in env_names]),
         [a for a in asked if a not in env_names] or "none"))

print("=== model-plan --check, exit code and its key line")
out = subprocess.run(["sh", "-c", "/usr/local/bin/model-plan --check; echo EXIT:$?"],
                     capture_output=True, text=True, timeout=600)
text = (out.stdout or "") + (out.stderr or "")
for line in text.split("\n"):
    if "keys:" in line or line.startswith("EXIT:"):
        print("  " + line.strip())
