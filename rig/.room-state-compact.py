import json, subprocess

def get(path):
    out = subprocess.run(["curl", "-s", "-m", "20", "http://127.0.0.1:8099" + path],
                         capture_output=True, text=True, timeout=30)
    return json.loads(out.stdout)

rows = get("/api/tasks")
rows = rows if isinstance(rows, list) else rows.get("items") or []
for r in rows:
    print("%-8s %-40s proj=%-16s branch=%-12s merged=%-5s dirty=%-4s reviews=%s"
          % (r.get("cid","")[:8], r.get("title","")[:40], ",".join(r.get("projects") or []),
             ("yes" if r.get("branch") else "NONE"), r.get("merged_into_base"), r.get("dirty"),
             r.get("reviews")))
