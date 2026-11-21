# -*- coding: utf-8 -*-
"""Verify the per-room key mechanism against the live gateway. No key values ever printed."""
import subprocess


def ask(sql):
    out = subprocess.run(["su", "-", "postgres", "-c", 'psql -d litellm -tAc "%s"' % sql.replace('"', '\\"')],
                         capture_output=True, text=True, timeout=90)
    text = (out.stdout or "") + (out.stderr or "")
    keep = [line.rstrip() for line in text.split("\n")
            if line.strip() and "community-scripts" not in line and "Provided by" not in line
            and not line.lstrip().startswith(("🌐", "🖥", "🏠", "💡"))
            and "Open WebUI LXC Container" not in line]
    return "\n".join(keep).strip()


print("=== rig-room-keys: alias, routes, rpm")
print(ask("SELECT key_alias || ' | routes: ' || coalesce(allowed_routes::text,'null')"
          " || ' | rpm ' || coalesce(rpm_limit::text,'-')"
          ' FROM "LiteLLM_VerificationToken" WHERE key_alias = \'rig-room-keys\''))

print("=== any room-* keys left over (should be 0 - the probe room's key was revoked)")
print(ask("SELECT count(*) FROM \"LiteLLM_VerificationToken\" WHERE key_alias LIKE 'room-%'"))

print("=== spend rows naming the probe room, and their metadata shape")
print(ask("SELECT count(*) || ' rows' FROM \"LiteLLM_SpendLogs\""
          " WHERE metadata::jsonb->>'user_api_key_alias' = 'room-dc2a6d74-rig13-key-probe'"))
print(ask("SELECT metadata::jsonb->>'user_api_key_alias' || ' | project=' || "
          "coalesce(metadata::jsonb->>'project','(none)') || ' | status=' || "
          "coalesce(metadata::jsonb->>'status','(none)')"
          ' FROM "LiteLLM_SpendLogs" WHERE metadata::jsonb->>\'user_api_key_alias\' = '
          "'room-dc2a6d74-rig13-key-probe' ORDER BY \"startTime\" DESC LIMIT 3"))

print("=== 24h spend by alias, to see whether attribution generalises beyond the one probe")
print(ask("SELECT who || ' | rows ' || n::text FROM ("
          " SELECT coalesce(metadata::jsonb->>'user_api_key_alias','(none)') AS who, count(*) AS n"
          ' FROM "LiteLLM_SpendLogs" WHERE "startTime" > now() - interval \'6 hours\''
          " GROUP BY 1) t ORDER BY n DESC LIMIT 10"))
