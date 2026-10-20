import json, subprocess

def get(path):
    out = subprocess.run(["curl", "-s", "-m", "20", "http://127.0.0.1:8099" + path],
                         capture_output=True, text=True, timeout=30)
    try:
        return json.loads(out.stdout)
    except Exception:
        return {"_raw": out.stdout[:300]}

rows = get("/api/tasks")
rows = rows if isinstance(rows, list) else rows.get("items") or []
for r in rows:
    print("=" * 70)
    print(json.dumps(r, ensure_ascii=False, indent=1)[:900])
