import json, subprocess

def get(path):
    out = subprocess.run(["curl", "-s", "-m", "20", "http://localhost:8000" + path],
                         capture_output=True, text=True, timeout=30)
    try:
        return json.loads(out.stdout)
    except Exception:
        return {"_raw": out.stdout[:300]}

d = get("/api/conversations/search?limit=50")
items = d.get("items") or []
print("rooms:", len(items))
for c in items:
    tags = c.get("tags") or {}
    print("- %s | %-10s | %-45s | project=%s" % (
        str(c.get("id",""))[:8], c.get("execution_status",""), (c.get("title") or "")[:45],
        tags.get("project","")))

print()
print("=== panel task view (review-server) ===")
out = subprocess.run(["curl", "-s", "-m", "20", "http://127.0.0.1:8099/api/tasks"], capture_output=True, text=True)
try:
    rows = json.loads(out.stdout)
    rows = rows if isinstance(rows, list) else rows.get("items") or []
    print("cards:", len(rows))
    for r in rows:
        print("  -", str(r.get("cid",""))[:8], r.get("state"), "|", (r.get("title") or "")[:45], "| dirty", r.get("dirty"))
except Exception as e:
    print("parse failed:", e, out.stdout[:200])
