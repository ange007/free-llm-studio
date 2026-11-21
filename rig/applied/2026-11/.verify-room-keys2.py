# -*- coding: utf-8 -*-
"""Look at the probe room's full spend-row metadata to find where the room/task/project actually live."""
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


print(ask("SELECT metadata::text FROM \"LiteLLM_SpendLogs\""
          " WHERE metadata::jsonb->>'user_api_key_alias' = 'room-dc2a6d74-rig13-key-probe'"
          " ORDER BY \"startTime\" DESC LIMIT 1"))
