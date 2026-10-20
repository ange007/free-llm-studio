#!/usr/bin/env python3
"""Check a project can actually hold a room before one is dispatched into it - not just that git has a HEAD.

`repo_can_branch` already refused `components/poster-gen` four times with the right reason (a repository
with no commit has no HEAD to branch from). That refusal was correct and precise - and it is the only
readiness check there is, so every other way a project can be unfit for a room still shows up as a failure
inside the room, hours later, looking like the model's fault.

This widens it into `room_preflight(project)`, one function returning every problem it finds. Each check is
here because this rig has already been bitten by it:

  * **no commit to branch from** - `components/poster-gen`, four rejected dispatches, 2026-09-09..09-16.
    Kept exactly as it was.
  * **no base branch a worktree can start from** - `actions.log` carries 21 `origin-check ... skip:
    origin/HEAD is not a working symbolic ref` lines, and `libs/@foundation` has no `origin` at all. The
    canvas falls back `origin/<default>` -> `main` -> `master` -> `HEAD`, so this is a warning when some
    fallback exists and a refusal when none does.
  * **the pre_tool_use hook is missing or has drifted** - the guard lives in each project's own
    `.openhands/hooks.json` (`oh-hooks-apply`); a project without it runs a room with no guard at all, and
    nothing says so.
  * **no `docs/TASKS/`** - a room told to record its outcome in a task file needs the directory to exist.
  * **files the container cannot read** - a MEGA-synced file lands 0600 owned by another uid, the
    container cannot read it, and the failure surfaces at login inside the suite looking like a bug in the
    application (this is a known, already-documented trap on this rig).

Not covered here, deliberately: whether a project's test server can come up. That is per-project and
`sk-run`'s business, it costs minutes rather than milliseconds, and it belongs in a scheduled check rather
than in the dispatch path. Filed separately.

Idempotent: a no-op once the marker is present.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LOCAL = "/home/ange007/Domains/free-llm/devtools-stacks/host-scripts/review-server"
REMOTE = "/usr/local/bin/review-server"
BAK = REMOTE + ".bak-room-preflight"
MARKER = "def room_preflight("

HELPER = '''

# The reference copy of the pre_tool_use guard, as `oh-hooks-apply` writes it into every project. Compared
# by content rather than by presence: a project whose `.openhands/hooks.json` has drifted runs a room under
# a different guard than the one this rig thinks it applied.
HOOKS_SOURCE = os.environ.get("HOOKS_SOURCE", "/root/canvas-workspace/hooks.json")


def _has_ref(folder, ref):
    try:
        done = subprocess.run(["git", "-c", "safe.directory=" + folder, "-C", folder,
                               "rev-parse", "--verify", "--quiet", ref],
                              capture_output=True, text=True, timeout=20)
        return done.returncode == 0
    except Exception:                                                  # noqa: BLE001
        return False


def room_preflight(project):
    """Everything wrong with this project that would spoil a room in it. Returns (blocking, warnings).

    `blocking` is a list of reasons a room must not be dispatched at all; `warnings` is a list of things
    worth saying that do not justify refusing. Both are plain sentences meant for whoever pressed dispatch.

    Written after `components/poster-gen` was refused four times for the one condition that *was* checked
    while nothing checked the rest - see this file's patch script for the incident behind each rule.
    """
    folder = os.path.join(PROJECTS_ROOT, project)
    blocking, warnings = [], []

    fine, why = repo_can_branch(project)
    if not fine:
        blocking.append(why)
        return blocking, warnings              # nothing below means anything without a repository

    # A base to cut the worktree from. The canvas tries origin/<default>, then main, then master, then
    # HEAD; HEAD always resolves once there is a commit, so this can only ever be a warning about which
    # branch a room will actually start on.
    bases = [name for name in ("refs/remotes/origin/HEAD", "refs/heads/main", "refs/heads/master")
             if _has_ref(folder, name)]
    if not bases:
        warnings.append("%s has neither origin/HEAD nor main nor master - a room will branch from "
                        "whatever HEAD points at" % project)

    # The guard that runs before every tool call, per project, as oh-hooks-apply writes it.
    hooks = os.path.join(folder, ".openhands", "hooks.json")
    try:
        with open(HOOKS_SOURCE, encoding="utf-8") as fh:
            want = fh.read()
    except OSError:
        want = ""
    if not os.path.isfile(hooks):
        warnings.append("%s has no .openhands/hooks.json - a room there runs with no pre_tool_use guard "
                        "(run oh-hooks-apply)" % project)
    elif want:
        try:
            with open(hooks, encoding="utf-8") as fh:
                if fh.read() != want:
                    warnings.append("%s/.openhands/hooks.json has drifted from %s - the room's guard is "
                                    "not the one this rig applied" % (project, HOOKS_SOURCE))
        except OSError as error:
            warnings.append("%s/.openhands/hooks.json cannot be read (%s)" % (project, error))

    # Somewhere to record the outcome.
    if not os.path.isdir(os.path.join(folder, "docs", "TASKS")):
        warnings.append("%s has no docs/TASKS/ - a room has nowhere to write its outcome" % project)

    # A MEGA-synced file arrives 0600 under another uid; the container then cannot read it and the failure
    # surfaces deep inside a test run looking like the application's fault.
    unreadable = []
    for name in (".env", "composer.json", "package.json"):
        path = os.path.join(folder, name)
        if os.path.isfile(path) and not (os.stat(path).st_mode & 0o044):
            unreadable.append(name)
    if unreadable:
        warnings.append("%s: %s readable only by the owner - the container runs as another uid and will "
                        "not see them" % (project, ", ".join(unreadable)))

    return blocking, warnings

'''

OLD_CALL = '''    # Before asking the canvas for a room: can this project even give one a branch?
    fine, why = repo_can_branch(project)
    if not fine:
        return {"ok": False, "error": why}, 409
'''

NEW_CALL = '''    # Before asking the canvas for a room: can this project hold one at all? `repo_can_branch` is the
    # blocking half of this and is unchanged; the rest is reported rather than enforced, because a missing
    # guard or a missing docs/TASKS spoils a room's work without making the room impossible.
    blocking, warnings = room_preflight(project)
    if blocking:
        return {"ok": False, "error": blocking[0], "preflight": blocking + warnings}, 409
    for note in warnings:
        note_action("dispatch preflight", project, note)
'''


def main():
    src = open(LOCAL, encoding="utf-8").read()
    if MARKER in src:
        print("local source already patched")
    else:
        if src.count(OLD_CALL) != 1:
            print("the dispatch precheck is not where it was expected - aborting", file=sys.stderr)
            return 1
        anchor = "\ndef repo_can_branch(project):"
        if anchor not in src:
            print("repo_can_branch anchor missing - aborting", file=sys.stderr)
            return 1
        # The helper goes after repo_can_branch, since it calls it.
        tail = "\n                   \"first state of the repository and dispatch again\" % (project, reason or \"no HEAD\"))\n"
        if src.count(tail) != 1:
            print("could not find the end of repo_can_branch - aborting", file=sys.stderr)
            return 1
        src = src.replace(tail, tail + HELPER, 1)
        src = src.replace(OLD_CALL, NEW_CALL, 1)
        ast.parse(src)
        open(LOCAL, "w", encoding="utf-8").write(src)
        print("local source patched")

    ast.parse(open(LOCAL, encoding="utf-8").read())

    def ssh(cmd):
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=120)

    if ssh("grep -c '%s' %s || true" % (MARKER, REMOTE)).stdout.strip() != "0":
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

    tmp = "/tmp/review-server.room-preflight"
    up = subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                         LOCAL, "%s:%s" % (HOST, tmp)], capture_output=True, text=True, timeout=180)
    if up.returncode != 0:
        print("scp failed: " + up.stderr, file=sys.stderr)
        return 1

    check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
    install = ssh("%s && chmod %s %s && mv %s %s" % (check, mode, tmp, tmp, REMOTE))
    if install.returncode != 0:
        print("install failed: " + install.stderr, file=sys.stderr)
        return 1

    if ssh("grep -c '%s' %s" % (MARKER, REMOTE)).stdout.strip() == "0":
        print("post-install verify failed", file=sys.stderr)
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
