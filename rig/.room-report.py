# -*- coding: utf-8 -*-
"""What every room actually said, including the finished ones - the status word is not the outcome.

`execution_status` says `finished` for a room that wrote nothing and for a room that did the work. The three
things that tell them apart are the final response, whether the task file changed, and whether the branch
has commits - so all three are read here for every room, in one table.
"""
import io
import json
import subprocess
import time
import urllib.error
import urllib.request

CANVAS = "http://localhost:8000/api"
PROJECTS = "/mnt/mega"


def get(path, timeout=60):
    try:
        with urllib.request.urlopen(CANVAS + path, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        return {"_error": "HTTP %s" % error.code}
    except Exception as error:                                    # noqa: BLE001
        return {"_error": str(error)[:60]}


def branch_state(project, branch):
    """Commits on the room's branch that are not on main, and what they touched."""
    root = "%s/%s" % (PROJECTS, project)
    def git(*args):
        out = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root] + list(args),
                             capture_output=True, text=True, timeout=60)
        return (out.stdout or "").strip()
    if not branch:
        return "no branch recorded"
    names = git("branch", "--list", branch)
    if not names:
        return "branch %s does not exist" % branch
    log = git("log", "--oneline", "main..%s" % branch)
    files = git("diff", "--name-only", "main...%s" % branch)
    count = len([line for line in log.splitlines() if line.strip()])
    touched = len([line for line in files.splitlines() if line.strip()])
    return "%d commit(s), %d file(s) changed" % (count, touched)


rooms = get("/conversations/search?limit=12").get("items") or []
print("%-9s %-9s %-7s %-46s %s" % ("room", "state", "events", "task", "outcome"))
for room in rooms:
    cid = room["id"]
    tags = room.get("tags") or {}
    task = tags.get("task") or ""
    events = get("/conversations/%s/events/count" % cid)
    if isinstance(events, dict):
        events = events.get("count", events.get("_error", "?"))
    final = get("/conversations/%s/agent_final_response" % cid, timeout=45)
    if isinstance(final, dict):
        text = final.get("content") or final.get("text") or final.get("_error") or ""
        if isinstance(text, list):
            text = " ".join(str(part.get("text") or "") for part in text if isinstance(part, dict))
    else:
        text = str(final)
    text = " ".join(str(text).split())[:300]
    print("%-9s %-9s %-7s %-46s" % (cid[:8], room.get("execution_status"), events, task[:46]))
    if tags.get("branch") and tags.get("projects"):
        for project in str(tags["projects"]).split(","):
            project = project.strip()
            if project:
                print("    %-22s %s" % (project, branch_state(project, tags["branch"])))
    print("    said: %s" % (text or "(nothing)"))
    stats = room.get("stats") or room.get("metrics") or {}
    if stats:
        print("    stats: %s" % json.dumps(stats, ensure_ascii=False)[:200])
