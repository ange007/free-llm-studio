import subprocess
def ask(sql):
    out = subprocess.run(["su", "-", "postgres", "-c", 'psql -d litellm -tAc "%s"' % sql.replace('"', '\\"')],
                         capture_output=True, text=True, timeout=90)
    text = (out.stdout or "") + (out.stderr or "")
    return "\n".join(l.rstrip() for l in text.split("\n")
                     if l.strip() and "community-scripts" not in l and "Provided by" not in l
                     and not l.lstrip().startswith(("🌐","🖥","🏠","💡")) and "Open WebUI" not in l).strip()

print("=== leftover room-* keys (should be 0)")
print(ask("SELECT count(*) FROM \"LiteLLM_VerificationToken\" WHERE key_alias LIKE 'room-%'"))
print("=== repo05 probe rows")
print(ask("SELECT count(*) FROM \"LiteLLM_SpendLogs\" WHERE metadata::jsonb->>'user_api_key_alias' = "
          "'room-1e6f2969-repo05-split-probe'"))
