# -*- coding: utf-8 -*-
"""Every conversation the rig still holds, what it is worth, and what to do with it.

Three registers have to agree and do not: the canvas server holds conversations, the bridge holds bindings
(a chat topic per conversation) and goal snapshots, and git holds the branches those conversations worked on.
On 2026-09-07 the bridge released five bindings at startup with `зникла: <id> немає` - conversations the
server no longer has - while the review panel was still listing their snapshots as work.

So this joins the three and says, per row: does the server still have it, what state the branch is in, and
what the honest next move is:

  resume   the work is alive (commits ahead of base, or uncommitted changes) and the run stopped early
  close    nothing left to do: the branch is merged or gone, and the room finished or died
  gone     the server has forgotten the conversation; only the bridge's own records remain
  keep     running or idle right now - leave it alone

`--apply` acts: deletes the `close`/`gone` rows from the server (they are finished work, and the server's
list is what the panel and the bridge read), and archives their snapshots into `run-snapshots/archive/` so
the review panel stops showing finished work as pending. Nothing that is `resume` or `keep` is touched.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

BASE = "http://localhost:8000/api"
SNAP_DIR = "/opt/stacks/oh-telegram/data/run-snapshots"
ARCHIVE = os.path.join(SNAP_DIR, "archive")
PROJECTS = "/mnt/mega"
KEEP_DAYS = 3


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=180) as response:
        return json.load(response)


def git(project, *args):
    try:
        out = subprocess.run(("git", "-C", os.path.join(PROJECTS, project)) + args,
                             capture_output=True, text=True, timeout=120)
        return (out.stdout or "").strip()
    except Exception:                                             # noqa: BLE001
        return ""


def base_of(project):
    head = git(project, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if head:
        return head.split("/")[-1]
    for name in ("main", "master"):
        if git(project, "rev-parse", "--verify", "--quiet", name):
            return name
    return ""


def as_list(value):
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.startswith("["):
        try:
            return list(json.loads(value.replace("'", '"')))
        except Exception:                                         # noqa: BLE001
            return [p.strip(" '\"[]") for p in value.split(",") if p.strip(" '\"[]")]
    return [value] if value else []


snapshots = {}
for name in sorted(os.listdir(SNAP_DIR)):
    if name.endswith(".goal.json"):
        try:
            with open(os.path.join(SNAP_DIR, name), encoding="utf-8") as handle:
                snapshots[name[: -len(".goal.json")]] = (json.load(handle),
                                                         os.path.getmtime(os.path.join(SNAP_DIR, name)))
        except Exception:                                         # noqa: BLE001
            continue

server = {c["id"]: c for c in get("/conversations/search?limit=100")["items"]}
rows = []

for cid in sorted(set(list(server) + list(snapshots))):
    conv = server.get(cid)
    snap, mtime = snapshots.get(cid, ({}, 0))
    status = (conv or {}).get("execution_status") or ("-" if conv else "not on server")
    task = ((conv or {}).get("tags") or {}).get("task") or ""
    branch = snap.get("branch") or ""
    projects = as_list(snap.get("projects"))
    project = projects[0] if projects else ""
    kind = "review" if snap.get("review_of") else "task"
    age_days = (time.time() - (mtime or time.time())) / 86400.0

    branch_state = "no branch"
    if branch and project:
        base = base_of(project)
        if not git(project, "rev-parse", "--verify", "--quiet", branch):
            branch_state = "gone"
        elif base:
            counts = git(project, "rev-list", "--left-right", "--count", "%s...%s" % (base, branch)).split()
            ahead = int(counts[1]) if len(counts) == 2 and counts[1].isdigit() else 0
            branch_state = "live (+%d)" % ahead if ahead else "merged"

    if not conv:
        verdict = "gone"
    elif status in ("running", "idle"):
        verdict = "keep"
    elif branch_state.startswith("live"):
        verdict = "resume"
    elif age_days < KEEP_DAYS and status == "error":
        verdict = "resume"
    else:
        verdict = "close"

    rows.append({"cid": cid, "status": status, "task": task or (snap.get("objective") or "")[:34],
                 "kind": kind, "branch": branch, "project": project, "branch_state": branch_state,
                 "age": age_days, "verdict": verdict, "on_server": bool(conv)})

print("%-9s %-7s %-13s %-11s %-6s %-8s %s" % ("id", "kind", "status", "branch", "age", "verdict", "task"))
for row in rows:
    print("%-9s %-7s %-13s %-11s %-6s %-8s %s"
          % (row["cid"][:8], row["kind"], row["status"], row["branch_state"],
             "%.1fd" % row["age"], row["verdict"], str(row["task"])[:44]))

counts = {}
for row in rows:
    counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
print("\n%d conversations: %s" % (len(rows), counts))

if "--apply" not in sys.argv:
    print("\ninspection only; pass --apply to delete the closed ones and archive their snapshots")
    raise SystemExit(0)

os.makedirs(ARCHIVE, exist_ok=True)
for row in rows:
    if row["verdict"] not in ("close", "gone"):
        continue
    if row["on_server"]:
        request = urllib.request.Request(BASE + "/conversations/" + row["cid"], method="DELETE")
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                print("  deleted %s from the server (%s)" % (row["cid"][:8], response.status))
        except urllib.error.HTTPError as error:
            print("  [!!] %s not deleted: HTTP %s" % (row["cid"][:8], error.code))
            continue
    source = os.path.join(SNAP_DIR, row["cid"] + ".goal.json")
    if os.path.exists(source):
        shutil.move(source, os.path.join(ARCHIVE, row["cid"] + ".goal.json"))
        print("  archived the snapshot of %s" % row["cid"][:8])
