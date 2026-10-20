#!/usr/bin/env python3
"""A dispatch whose worktree creation times out retries instead of stopping the rig.

Measured 2026-09-21 inside the agent-canvas container, against this rig's NFS-backed tree:
`git worktree add` takes 22s for kontrl (1695 files), 15s for vicus (1103), 8s for pie-js (565),
stable across repeated runs. The canvas runs that command under a 30s timeout hardcoded in the
agent-server bundle - no env configures it, and the module lives inside a PyInstaller archive, so it
cannot be raised from our side. kontrl therefore dispatches with 8s of headroom.

On 2026-09-16 load ate that headroom: six dispatches in two batches (09:25-09:27 and 19:50-19:53 UTC)
timed out, each answering HTTP 500 and leaving a `locked initializing` worktree plus an orphan
`openhands/<uuid>` branch behind. `dispatch_task` surfaced the 500 as final. The operator hit three in
four minutes, stopped, and the rig dispatched nothing for the next five days.

This patch does two things in `review-server`:
  1. adds `sweep_initializing_worktrees(project)` - removes what a previous timeout left behind;
  2. wraps the `POST /api/conversations` create in a bounded retry that sweeps first and retries only
     on a 5xx (a 4xx is the canvas refusing on purpose and will refuse the same way next time).

Idempotent: re-running it is a no-op once the marker is present.
"""
import ast
import os
import shutil
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/host-scripts/review-server"
REMOTE = "/usr/local/bin/review-server"
BAK = REMOTE + ".bak-worktree-timeout-retry"
MARKER = "def sweep_initializing_worktrees("

HELPER = '''
# How many times a room's creation is attempted, and how long between tries. Bounded on purpose: the
# failure this covers is a slow filesystem, not a broken canvas, and a canvas that is actually down
# must still fail the dispatch rather than hold the request open for minutes.
CREATE_ATTEMPTS = int(os.environ.get("CREATE_ATTEMPTS", "3"))
CREATE_BACKOFF = float(os.environ.get("CREATE_BACKOFF", "5"))
# How old a still-`initializing` worktree has to be before it is treated as left behind rather than
# merely slow. Measured 2026-09-21: a healthy `git worktree add` on this tree takes 8-22s, so two
# minutes is far past any live one.
WORKTREE_LEAK_AGE = int(os.environ.get("WORKTREE_LEAK_AGE", "120"))


def sweep_initializing_worktrees(project):
    """Remove worktrees a timed-out `git worktree add` left registered. Returns the paths removed.

    The canvas locks a room's worktree with the reason `initializing` while it cuts it, and lifts the
    lock when the create finishes. A create that dies on its own 30s timeout never lifts it: the entry
    stays registered, the checkout stays partial, and `openhands/<uuid>` stays as a branch. Six of
    these were left on 2026-09-16 and were still sitting there five days later, because nothing on
    either side of the failure cleans up after it.

    Age-gated by `WORKTREE_LEAK_AGE` so this never touches a creation that is merely slow - including
    the one this process is about to make.
    """
    root = os.path.join(PROJECTS_ROOT, project)
    listing = git_in(root, "worktree", "list", "--porcelain", timeout=30)
    if not listing:
        return []
    removed, path, locked = [], "", False
    for line in (listing + "\\n\\n").splitlines():
        if line.startswith("worktree "):
            path, locked = line[len("worktree "):].strip(), False
        elif line.startswith("locked"):
            locked = "initializing" in line
        elif not line.strip() and path:
            if locked and path != root:
                try:
                    age = time.time() - os.path.getmtime(path)
                except OSError:
                    age = WORKTREE_LEAK_AGE + 1       # gone from disk, only the registration is left
                if age > WORKTREE_LEAK_AGE:
                    git_in(root, "worktree", "unlock", path, timeout=30)
                    git_in(root, "worktree", "remove", "--force", path, timeout=60)
                    branch = "openhands/" + os.path.basename(os.path.dirname(path))
                    git_in(root, "branch", "-D", branch, timeout=30)
                    removed.append(path)
            path, locked = "", False
    if removed:
        git_in(root, "worktree", "prune", timeout=30)
        note_action("swept worktrees left by a timed-out create", project, ", ".join(removed))
    return removed


'''

OLD_CREATE = '''    request = urllib.request.Request(CANVAS + "/api/conversations",
                                     data=json.dumps(payload).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=240) as response:
            cid = str(json.load(response).get("id") or "")
    except Exception as error:                                     # noqa: BLE001
        return {"ok": False, "error": str(error)[:140]}, 502
    if not cid:
        return {"ok": False, "error": "the canvas created a room and did not say which"}, 502
'''

NEW_CREATE = '''    # The canvas cuts the room's worktree itself, under a 30s timeout hardcoded in the agent-server
    # bundle: no env configures it, and the module sits inside a PyInstaller archive, so it cannot be
    # raised from here. Measured 2026-09-21 on this rig's NFS-backed tree, `git worktree add` takes
    # 22s for kontrl, 15s for vicus, 8s for pie-js - kontrl dispatches with 8s of headroom. On
    # 2026-09-16 load ate it: six creates timed out, each answering 500 and leaving a locked worktree,
    # and because this call surfaced the 500 as final the operator stopped after three. Nothing
    # dispatched for the five days that followed.
    #
    # Retry rather than surface, and sweep what the last attempt leaked before trying again. Only a
    # 5xx: a 4xx is the canvas refusing deliberately and will refuse identically next time.
    cid, why = "", ""
    for attempt in range(1, CREATE_ATTEMPTS + 1):
        sweep_initializing_worktrees(project)
        request = urllib.request.Request(CANVAS + "/api/conversations",
                                         data=json.dumps(payload).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=240) as response:
                cid = str(json.load(response).get("id") or "")
            break
        except urllib.error.HTTPError as error:
            why = "HTTP Error %s: %s" % (error.code, error.reason)
            if error.code < 500:
                return {"ok": False, "error": why[:140]}, 502
        except Exception as error:                                 # noqa: BLE001
            why = str(error)
        if attempt < CREATE_ATTEMPTS:
            note_action("dispatch create failed, retrying", "%s/%s" % (project, task),
                        "attempt %d of %d: %s" % (attempt, CREATE_ATTEMPTS, why[:90]))
            time.sleep(CREATE_BACKOFF)
    if not cid:
        return {"ok": False,
                "error": (why or "the canvas created a room and did not say which")[:140]}, 502
'''


def main():
    src = open(LOCAL).read()
    if MARKER in src:
        print("local source already patched")
    else:
        if OLD_CREATE not in src:
            print("the create block does not look as expected - aborting", file=sys.stderr)
            return 1
        if src.count(OLD_CREATE) != 1:
            print("the create block is not unique - aborting", file=sys.stderr)
            return 1
        anchor = "\n\ndef dispatch_task(task, project):"
        if anchor not in src:
            print("dispatch_task anchor missing - aborting", file=sys.stderr)
            return 1
        src = src.replace(anchor, "\n" + HELPER + "def dispatch_task(task, project):", 1)
        src = src.replace(OLD_CREATE, NEW_CREATE, 1)
        ast.parse(src)                                              # syntax check before it is written
        open(LOCAL, "w").write(src)
        print("local source patched")

    ast.parse(open(LOCAL).read())

    def ssh(cmd):
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=60)

    already = ssh("grep -c '%s' %s || true" % (MARKER, REMOTE))
    if already.stdout.strip() != "0":
        print("already installed live, nothing to do")
        return 0

    mode = ssh("stat -c %a " + REMOTE)
    if mode.returncode != 0:
        print("could not read the live file: " + mode.stderr, file=sys.stderr)
        return 1
    mode = mode.stdout.strip()

    if ssh("cp -p %s %s" % (REMOTE, BAK)).returncode != 0:
        print("backup failed", file=sys.stderr)
        return 1

    tmp = "/tmp/review-server.worktree-timeout-retry"
    up = subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                         LOCAL, "%s:%s" % (HOST, tmp)], capture_output=True, text=True, timeout=120)
    if up.returncode != 0:
        print("scp failed: " + up.stderr, file=sys.stderr)
        return 1

    check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
    install = ssh("%s && chmod %s %s && mv %s %s" % (check, mode, tmp, tmp, REMOTE))
    if install.returncode != 0:
        print("install failed: " + install.stderr, file=sys.stderr)
        return 1

    if ssh("grep -c '%s' %s" % (MARKER, REMOTE)).stdout.strip() == "0":
        print("post-install verify failed: the change is not in the installed file", file=sys.stderr)
        return 1
    if ssh("grep -c '%s' %s || true" % (MARKER, BAK)).stdout.strip() != "0":
        print("the backup already carries the change - refusing", file=sys.stderr)
        return 1

    restart = ssh("systemctl restart review-server.service && systemctl is-active review-server.service")
    if restart.stdout.strip() != "active":
        print("restart did not come back active: %s %s" % (restart.stdout, restart.stderr), file=sys.stderr)
        return 1

    print("installed, verified, review-server.service restarted and active")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
