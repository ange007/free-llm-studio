#!/usr/bin/env python3
"""The second layer under deny-git-writes: git itself refuses a history write from an agent's terminal.

Measured 2026-09-23 (rig-canvas-2026-09-23-an-agent-committed-past-deny-git-writes): room 16e641ba made
commit b877bdc with `cd <tree> && git commit`, and room 964ba9db committed, reset --hard, cherry-picked
and pushed `dev` to origin in a shared checkout. Neither room had a pre_tool_use hook attached at all -
every panel-dispatched room was created without `hook_config` - so the only guard there was one that
depended on being attached and on reading the command right. A script the agent writes and then runs
(`python3 c.py` calling `git commit`) gets past any parser, attached or not.

This layer depends on neither. The canvas gitconfig (GIT_CONFIG_GLOBAL, read by every git inside the
agent-canvas container) sets `core.hooksPath` to the directory this file fills. git then calls:

  * `reference-transaction prepared` before any ref moves - commit, reset, rebase, merge, cherry-pick,
    branch -f, tag, stash, update-ref, checkout/switch (HEAD), notes. Refused, and the transaction is
    aborted, when the process is an agent's and the repository lives under the project roots.
  * `pre-push` before anything leaves. Refused on the same condition.

"An agent's" is told by where the process runs, not by what it says: the agent's terminal tool runs
every command inside the canvas's tmux server (`tmux -Lopenhands`), so the command and anything it
starts carries `$TMUX` and has the tmux server among its ancestors. The bridge's commit
(`git_commit_task`) goes through the agent-server's `/bash/execute_bash_command`, a subprocess of the
server itself in its own session: no tmux, no `$TMUX` - and the canvas cutting a room's worktree is the
server too. Both keep working unchanged. `sudo` resets the environment but not the parent chain, and a
double fork keeps `$TMUX`; removing both on purpose is what deny-git-writes refuses (`unset TMUX`,
`env -u TMUX`, `TMUX=`, `-c core.hooksPath=`).

Only repositories under the project roots are guarded: a scratch repository a test suite makes in /tmp
is not anybody's history. Only `refs/remotes/*` may move from an agent's terminal - that is `git fetch`.

Setting `core.hooksPath` switches off `.git/hooks` for every repository, and kontrl and vicus have real
hooks there (yorkie). So every hook name gets a stub here that runs the repository's own hook after this
layer has had its say, with the same arguments and the same stdin: nothing the bridge's commit ran
before stops running.

    git-guard.py --install DIR [--self PATH]
                                    write the stubs into DIR (idempotent); PATH is where the stubs
                                    will find this file, when that is not where it is being run from
    git-guard.py HOOKNAME ARGS...   what the stubs call
"""
import os
import subprocess
import sys

if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canvasroots  # noqa: E402 - the one list of the tree's spellings, beside the hooks
if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import filestore as fs  # noqa: E402 - the one way a file of the rig is written, shipped beside the hooks
ROOTS = canvasroots.shared_roots("GIT_GUARD_ROOTS")
ALLOWED_REF_PREFIXES = ("refs/remotes/",)
GUARDED = {"reference-transaction", "pre-push"}
# The hook names of githooks(5) (git 2.47) that a repository here can have, so its own hook still runs.
# Left out on purpose: `post-index-change` (fires on every index write, `git status` included - a stub
# there would tax every read for a hook no project has), `fsmonitor-watchman` (called only through
# core.fsmonitor, never by name from this directory) and the p4-* names (git-p4 only).
HOOK_NAMES = ("applypatch-msg", "pre-applypatch", "post-applypatch", "pre-commit", "pre-merge-commit",
              "prepare-commit-msg", "commit-msg", "post-commit", "pre-rebase", "post-checkout",
              "post-merge", "pre-push", "pre-receive", "update", "proc-receive", "post-receive",
              "post-update", "reference-transaction", "push-to-checkout", "pre-auto-gc", "post-rewrite",
              "sendemail-validate")
# The stubs call this file by the path it was installed from: run `--install` inside the container.
SELF = os.path.abspath(__file__)

STUB = """#!/bin/sh
# written by git-guard.py --install; see that file. Do not edit: re-run the installer.
exec /usr/bin/env python3 %s %s "$@"
"""
# The unguarded names skip python entirely: a stub that only hands over to the repository's own hook.
PASS_STUB = """#!/bin/sh
# written by git-guard.py --install; see that file. Do not edit: re-run the installer.
h="$(git rev-parse --git-common-dir 2>/dev/null)/hooks/%s"
[ -x "$h" ] && exec "$h" "$@"
exit 0
"""


def ancestors(pid):
    """(pid, comm) up the parent chain, this process excluded."""
    seen = 0
    while pid > 1 and seen < 64:
        seen += 1
        try:
            with open("/proc/%d/stat" % pid, encoding="utf-8", errors="replace") as fh:
                stat = fh.read()
        except OSError:
            return
        # comm is in parentheses and may itself contain spaces or parentheses
        comm = stat[stat.find("(") + 1:stat.rfind(")")]
        rest = stat[stat.rfind(")") + 2:].split()
        yield pid, comm
        try:
            pid = int(rest[1])
        except (IndexError, ValueError):
            return


def agent_context():
    """Why this git runs on an agent's behalf, or '' when it does not."""
    if os.environ.get("TMUX") or os.environ.get("TMUX_PANE"):
        return "$TMUX is set"
    for pid, comm in ancestors(os.getppid()):
        if comm.startswith("tmux"):
            return "pid %d (%s) is an ancestor" % (pid, comm)
    return ""


def git_is_fetch():
    """Whether the git that called this hook is a `git fetch` (or the fetch half of a pull)."""
    try:
        with open("/proc/%d/cmdline" % os.getppid(), "rb") as fh:
            argv = [a.decode("utf-8", "replace") for a in fh.read().split(b"\0") if a]
    except OSError:
        return False
    return "fetch" in argv[1:]


def repo_dirs():
    try:
        out = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                             capture_output=True, text=True, timeout=20)
        common = out.stdout.strip()
    except Exception:                                            # noqa: BLE001
        common = ""
    if not common:
        common = os.path.abspath(os.environ.get("GIT_COMMON_DIR") or os.environ.get("GIT_DIR") or ".git")
    return common


def guarded_repo(common):
    real = os.path.realpath(common)
    for root in ROOTS:
        for candidate in (common, real):
            if candidate == root or candidate.startswith(root.rstrip("/") + "/"):
                return True
    return False


def chain(name, common, args, data):
    hook = os.path.join(common, "hooks", name)
    if not (os.path.isfile(hook) and os.access(hook, os.X_OK)):
        return 0
    done = subprocess.run([hook] + list(args), input=data)
    return done.returncode


def refuse(what, why):
    sys.stderr.write(
        "git-guard: refused - %s from an agent's terminal (%s).\n"
        "git-guard: history is written by the bridge when the room ends, never by the agent; a model\n"
        "git-guard: that can commit can also rewrite history. Report what changed (`git status`,\n"
        "git-guard: `git diff`) and stop there.\n" % (what, why))
    return 1


def run_hook(name, args):
    data = b""
    if name in ("reference-transaction", "pre-push", "pre-receive", "post-receive", "post-rewrite",
                "proc-receive"):
        data = sys.stdin.buffer.read()
    common = repo_dirs()
    if name in GUARDED:
        why = agent_context()
        if why and guarded_repo(common):
            if name == "pre-push":
                return refuse("push", why)
            if args and args[0] == "prepared":
                moved = []
                for line in data.decode("utf-8", "replace").splitlines():
                    parts = line.split()
                    if len(parts) < 3:
                        continue
                    old, ref = parts[0], parts[2]
                    if ref.startswith(ALLOWED_REF_PREFIXES):
                        continue
                    # `git fetch` also brings the remote's new tags. Allowed only as that: a tag that did
                    # not exist, created by a git process that is a fetch. Moving or deleting one is not.
                    if ref.startswith("refs/tags/") and old.strip("0") == "" and git_is_fetch():
                        continue
                    moved.append(ref)
                if moved:
                    return refuse("ref update %s" % ", ".join(moved[:4]), why)
    return chain(name, common, args, data)


def install(directory):
    os.makedirs(directory, exist_ok=True)
    changed = 0
    for name in HOOK_NAMES:
        body = (STUB % (SELF, name)) if name in GUARDED else (PASS_STUB % name)
        path = os.path.join(directory, name)
        try:
            with open(path, encoding="utf-8") as fh:
                same = fh.read() == body
        except OSError:
            same = False
        if not same:
            fs.atomic_write(path, body, mode=0o755, keep=False)
            changed += 1
        elif os.stat(path).st_mode & 0o777 != 0o755:
            os.chmod(path, 0o755)
            changed += 1
    print("git-guard: %d stubs in %s, %d written" % (len(HOOK_NAMES), directory, changed))
    return 0


def main(argv):
    if len(argv) >= 3 and argv[1] == "--install":
        global SELF
        if len(argv) >= 5 and argv[3] == "--self":                  # installing from outside the container
            SELF = argv[4]
        return install(argv[2])
    if len(argv) < 2:
        print(__doc__)
        return 0
    try:
        return run_hook(argv[1], argv[2:])
    except Exception as error:                                   # noqa: BLE001
        # A broken guard on a history write from an agent refuses; anywhere else it stays out of the way.
        if argv[1] in GUARDED and agent_context():
            return refuse("%s (the guard itself failed: %s)" % (argv[1], str(error)[:80]), "fail closed")
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
