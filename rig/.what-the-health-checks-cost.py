# -*- coding: utf-8 -*-
"""What does LiteLLM's own background health check cost the fleet?

`background_health_checks: true` with `health_check_interval: 900` asks every deployment in the config
whether it is alive, four times an hour, and those are real completions - they appear in the spend log with
a cost. The lanes' providers allow one to five requests a minute, so this is not free: it is the same
capacity the rooms queue for.

Prints deployment count, the health alias's share of 24 h of traffic, and how its refusals compare with the
fleet's. No key values are read.
"""
import io
import subprocess

import yaml

CONFIG = "/etc/litellm/config.yaml"

QUERIES = [
    ("requests in 24 h, by key alias",
     "SELECT who || ' | rows ' || n::text || ' | usd ' || round(usd::numeric,6)::text FROM ("
     " SELECT coalesce(metadata::jsonb->>'user_api_key_alias','(no alias)') AS who,"
     " count(*) AS n, sum(spend) AS usd"
     ' FROM "LiteLLM_SpendLogs" WHERE "startTime" > now() - interval \'24 hours\''
     " GROUP BY 1) t ORDER BY n DESC LIMIT 6"),
    ("the health check's own failures in 24 h",
     "SELECT coalesce(status,'(none)') || ' | ' || count(*)::text FROM ("
     " SELECT metadata::jsonb->>'status' AS status"
     ' FROM "LiteLLM_SpendLogs" WHERE "startTime" > now() - interval \'24 hours\''
     "   AND metadata::jsonb->>'user_api_key_alias' = 'litellm-internal-health-check') t"
     " GROUP BY 1 ORDER BY 2 DESC LIMIT 6"),
    ("how many distinct models the check touches in 24 h",
     "SELECT count(DISTINCT model)::text || ' models, against ' ||"
     ' (SELECT count(DISTINCT model)::text FROM "LiteLLM_SpendLogs"'
     "  WHERE \"startTime\" > now() - interval '24 hours'"
     "    AND coalesce(metadata::jsonb->>'user_api_key_alias','') <> 'litellm-internal-health-check')"
     " || ' the fleet actually used'"
     ' FROM "LiteLLM_SpendLogs" WHERE "startTime" > now() - interval \'24 hours\''
     "   AND metadata::jsonb->>'user_api_key_alias' = 'litellm-internal-health-check'"),
]


def ask(sql):
    out = subprocess.run(["su", "-", "postgres", "-c", 'psql -d litellm -tAc "%s"' % sql.replace('"', '\\"')],
                         capture_output=True, text=True, timeout=120)
    text = (out.stdout or "") + (out.stderr or "")
    keep = [line.rstrip() for line in text.split("\n")
            if line.strip() and "community-scripts" not in line and "Provided by" not in line
            and not line.lstrip().startswith(("🌐", "🖥", "🏠", "💡"))
            and "Open WebUI LXC Container" not in line]
    return "\n".join(keep).strip()


cfg = yaml.safe_load(io.open(CONFIG, encoding="utf-8").read()) or {}
deployments = cfg.get("model_list") or []
general = cfg.get("general_settings") or {}
print("=== the config as it stands")
print("deployments: %d | background_health_checks: %s | interval: %ss"
      % (len(deployments), general.get("background_health_checks"), general.get("health_check_interval")))
print("a full cycle every %s minutes means %d requests a day if every deployment answers once"
      % (int(general.get("health_check_interval", 0)) // 60,
         len(deployments) * (86400 // max(int(general.get("health_check_interval", 900)), 1))))

for title, sql in QUERIES:
    print("=== " + title)
    print(ask(sql) or "(no rows)")
