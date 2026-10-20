# -*- coding: utf-8 -*-
"""Every conversation the rig holds, judged by the thing that actually decides: is its task still open.

The first pass judged by branch state and age, and got five rows wrong - a review of a **merged** branch was
called `resume`, and three rooms whose tasks are already in `done/` were called `resume` as well. Branch
state cannot judge a room that works in the main tree (the operator dispatches do), and age cannot judge
anything at all.

So the order of questions is now:

  1. is the conversation still on the server?                      no  -> `gone`
  2. is it running or idle right now?                              yes -> `keep`
  3. does its task file still exist outside `done/`?               no  -> `close`
  4. is there a newer conversation for the same task?               yes -> `superseded`
  5. is its branch merged or gone?                                 yes -> `close`
  6. anything left                                                     -> `resume`

`--apply` deletes the `close`/`gone`/`superseded` rows from the server and archives their goal snapshots, so
the review panel stops listing finished work as pending. `resume` and `keep` are never touched.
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


# Where a task file lives when it is still open, per project root under /mnt/mega.
def task_open(task):
    if not task:
        return None
    for root, _dirs, files in os.walk(PROJECTS):
        if os.path.basename(root) != "TASKS":
            continue
        if task + ".md" in files:
            return True
        if os.path.isdir(os.path.join(root, "done")) and task + ".md" in os.listdir(os.path.join(root, "done")):
            return False
    return None


snapshots = {}
for name in sorted(os.listdir(SNAP_DIR)):
    if name.endswith(".goal.json"):
        path = os.path.join(SNAP_DIR, name)
        try:
            with open(path, encoding="utf-8") as handle:
                snapshots[name[: -len(".goal.json")]] = (json.load(handle), os.path.getmtime(path))
        except Exception:                                         # noqa: BLE001
            continue

server = {c["id"]: c for c in get("/conversations/search?limit=100")["items"]}

# A newer conversation for the same task supersedes an older one: the work moved on.
newest = {}
for cid, conv in server.items():
    task = (conv.get("tags") or {}).get("task")
    when = conv.get("created_at") or ""
    if task and when > newest.get(task, ("", ""))[1]:
        newest[task] = (cid, when)

rows = []
for cid in sorted(set(list(server) + list(snapshots))):
    conv = server.get(cid)
    snap, mtime = snapshots.get(cid, ({}, 0))
    status = (conv or {}).get("execution_status") or "not on server"
    task = ((conv or {}).get("tags") or {}).get("task") or ""
    label = task or " ".join(str(snap.get("objective") or "").split())[:34]
    branch = snap.get("branch") or ""
    projects = as_list(snap.get("projects"))
    project = projects[0] if projects else ""

    branch_state = "no branch"
    if branch and project:
        if not git(project, "rev-parse", "--verify", "--quiet", branch):
            branch_state = "gone"
        else:
            base = base_of(project)
            counts = git(project, "rev-list", "--left-right", "--count", "%s...%s" % (base, branch)).split() \
                if base else []
            ahead = int(counts[1]) if len(counts) == 2 and counts[1].isdigit() else 0
            branch_state = "live (+%d)" % ahead if ahead else "merged"

    still_open = task_open(task)
    if not conv:
        verdict = "gone"
    elif status in ("running", "idle"):
        verdict = "keep"
    elif still_open is False:
        verdict = "close"
    elif task and newest.get(task, ("", ""))[0] != cid:
        verdict = "superseded"
    elif branch_state in ("gone", "merged"):
        verdict = "close"
    else:
        verdict = "resume"

    rows.append({"cid": cid, "status": status, "label": label, "branch_state": branch_state,
                 "verdict": verdict, "on_server": bool(conv), "task": task,
                 "open": {True: "open", False: "done", None: "?"}[still_open]})

print("%-9s %-13s %-11s %-6s %-11s %s" % ("id", "status", "branch", "task", "verdict", "what"))
for row in rows:
    print("%-9s %-13s %-11s %-6s %-11s %s"
          % (row["cid"][:8], row["status"], row["branch_state"], row["open"], row["verdict"],
             str(row["label"])[:44]))

counts = {}
for row in rows:
    counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
print("\n%d conversations: %s" % (len(rows), counts))

if "--apply" not in sys.argv:
    print("\ninspection only; pass --apply to delete the finished ones and archive their snapshots")
    raise SystemExit(0)

os.makedirs(ARCHIVE, exist_ok=True)
for row in rows:
    if row["verdict"] not in ("close", "gone", "superseded"):
        continue
    if row["on_server"]:
        request = urllib.request.Request(BASE + "/conversations/" + row["cid"], method="DELETE")
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                print("  deleted %s (%s, %s)" % (row["cid"][:8], row["verdict"], response.status))
        except urllib.error.HTTPError as error:
            print("  [!!] %s not deleted: HTTP %s" % (row["cid"][:8], error.code))
            continue
    source = os.path.join(SNAP_DIR, row["cid"] + ".goal.json")
    if os.path.exists(source):
        shutil.move(source, os.path.join(ARCHIVE, row["cid"] + ".goal.json"))
        print("  archived %s" % row["cid"][:8])
print("\nleft alone: %s"
      % ", ".join("%s (%s)" % (r["cid"][:8], r["verdict"]) for r in rows if r["verdict"] in ("resume", "keep")))
