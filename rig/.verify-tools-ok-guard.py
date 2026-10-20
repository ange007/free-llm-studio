import io, json, subprocess

d = json.load(io.open("/etc/litellm/bench-big.json", encoding="utf-8"))
rows = d if isinstance(d, list) else list(d.values())
print("total records:", len(rows))
guard = [r for r in rows if r.get("tools_ok_guard") is not None]
print("records with tools_ok_guard set:", len(guard))
if guard:
    r = guard[0]
    print("sample:", {k: v for k, v in r.items() if "guard" in k or k in ("model", "tools_ok")})

print("=== gateway health right now ===")
out = subprocess.run(["curl", "-s", "-m", "10", "-o", "/dev/null", "-w", "%{http_code}",
                      "http://127.0.0.1:4000/health/readiness"], capture_output=True, text=True)
print("readiness:", out.stdout)
