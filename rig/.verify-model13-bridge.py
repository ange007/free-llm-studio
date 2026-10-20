import subprocess
def ask(sql):
    out = subprocess.run(["su", "-", "postgres", "-c", 'psql -d litellm -tAc "%s"' % sql.replace('"', '\\"')],
                         capture_output=True, text=True, timeout=90)
    text = (out.stdout or "") + (out.stderr or "")
    return "\n".join(l.rstrip() for l in text.split("\n")
                     if l.strip() and "community-scripts" not in l and "Provided by" not in l
                     and not l.lstrip().startswith(("🌐","🖥","🏠","💡")) and "Open WebUI" not in l).strip()

print("=== bridge probe room, attribution via spend_logs_metadata (not a dedicated key)")
print(ask("SELECT count(*) FROM \"LiteLLM_SpendLogs\" "
          "WHERE metadata::jsonb->'spend_logs_metadata'->>'room' = 'e4a106b8-b903-4376-90e0-74167989be17' "
          "OR metadata::jsonb->'spend_logs_metadata'->>'task' ILIKE '%rig13%bridge%'"))
print(ask("SELECT metadata::jsonb->'spend_logs_metadata' FROM \"LiteLLM_SpendLogs\" "
          "WHERE metadata::jsonb->'spend_logs_metadata'->>'task' ILIKE '%rig13%bridge%' LIMIT 3"))
