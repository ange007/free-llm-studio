import subprocess
def ask(sql):
    out = subprocess.run(["su", "-", "postgres", "-c", 'psql -d litellm -tAc "%s"' % sql.replace('"', '\\"')],
                         capture_output=True, text=True, timeout=90)
    text = (out.stdout or "") + (out.stderr or "")
    return "\n".join(l.rstrip() for l in text.split("\n")
                     if l.strip() and "community-scripts" not in l and "Provided by" not in l
                     and not l.lstrip().startswith(("🌐","🖥","🏠","💡")) and "Open WebUI" not in l).strip()

print("=== total virtual keys (should be 9: 8 original + rig-room-keys)")
print(ask('SELECT count(*) FROM "LiteLLM_VerificationToken"'))
print("=== leftover room-* keys (should be 0)")
print(ask("SELECT count(*) FROM \"LiteLLM_VerificationToken\" WHERE key_alias LIKE 'room-%'"))
print("=== the two probe rooms' attribution rows")
for alias in ("room-e4a106b8-rig13-bridge-probe", "room-fad2e2cf-rig13-tier-probe"):
    print(alias, "->", ask("SELECT count(*) FROM \"LiteLLM_SpendLogs\" WHERE metadata::jsonb->>'user_api_key_alias' = '%s'" % alias))
