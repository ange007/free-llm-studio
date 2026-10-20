#!/usr/bin/env python3
r"""A room's git history writes are refused twice: by the pre_tool_use guard, and by git itself.

Measured 2026-09-23 on LXC 109 (agent-canvas, review-server) and VM 105 (the room trees under
/opt/data/cloud/mega/Domains/.worktrees), for rig-canvas-2026-09-23-an-agent-committed-past-deny-git-writes:

  * Room 16e641ba (panel-dispatch, kontrl-tariff-34) ran `cd <tree> && git commit -m "feat(tariffs): ..."`
    through the `terminal` tool at 2026-09-23 01:20:47 and it ran: b877bdc (agent <agent@local>) sits on
    task/kontrl-kontrl-tariff-34-benefits-no-16e641ba. Its events hold no hook refusal of any kind.
  * The guard did not fail to read the command - it was never attached. `GET /api/conversations/16e641ba...`
    answers `"hook_config": null`, and so does `meta.json` of **every one of the 19 stored rooms**. The
    canvas server takes hooks only from the create body (`event_service.py`: `hook_config=self.stored.
    hook_config`); `{project}/.openhands/hooks.json` is read by the GUI's own create path only, and a
    room's working directory is its worktree, which has no `.openhands/`. review-server's `dispatch_task`
    never sent `hook_config`; its preflight checked the project's hooks.json, which reassured about a file
    no panel room ever reads.
  * With the guard absent, room 964ba9db (jqfsm-01) committed in the shared checkout, `reset --hard`,
    `stash push`, `cherry-pick`, `checkout -b`, and `git push origin fix/crlf-drift-dev` and `dev`.
    Pilot rooms 72ab5b4f and e77d899f ran `git commit` too.
  * The regex itself, fed the payloads the canvas sends: `git branch -f`, `git tag v9`, `g=git; $g commit`,
    `git pull`, `git fast-import`, `git -c core.hooksPath=/dev/null ...`, and file_editor writes into
    `.git/` passed; `grep 'git commit'`, `git log --grep=commit`, `git stash list`, `git grep reset` were
    refused. A script the agent writes then runs (`python3 c.py` -> `git commit`) passes any parser.
  * The agent's terminal runs in the canvas's tmux server (`tmux -Lopenhands`, pid 628 on this host); the
    bridge's `git_commit_task` runs through the agent-server's `/bash/execute_bash_command` - a subprocess
    of the server, no tmux. The canvas user has passwordless sudo (measured: `sudo -n true` succeeds).

What this installs, all idempotent:

  1. /root/.openhands-canvas/hooks/deny-git-writes.py - the parsing guard (whole file, from the repo).
  2. /root/.openhands-canvas/hooks/git-guard.py + git-guard.d/ (stubs written inside the container) -
     `reference-transaction` and `pre-push` refuse from an agent's terminal; every other hook name hands
     over to the repository's own `.git/hooks/<name>`, so kontrl's and vicus's yorkie hooks still run.
  3. /root/.openhands-canvas/gitconfig: `[core] hooksPath` pointing at git-guard.d - last, once the stubs
     exist, so there is no moment with a hooks path that runs nothing.
  4. /usr/local/bin/review-server: `dispatch_task` sends `hook_config` (and refuses to dispatch without
     it), then asks the canvas whether it kept it. Needs `systemctl restart review-server` to load.
  5. /usr/local/bin/oh-provision: a fresh rig installs the guards and the hooks path too.

usage: python3 .git-writes-stop-at-git-itself.py [REPO_ROOT]    (REPO_ROOT holds devtools-stacks/)
"""
import ast
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

SLUG = "gitguard"
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(HERE)
SRC = os.path.join(REPO, "devtools-stacks", "canvas-workspace")
HOOKS = os.environ.get("HOOKS_DIR", "/root/.openhands-canvas/hooks")
GITCONFIG = os.environ.get("CANVAS_GITCONFIG", "/root/.openhands-canvas/gitconfig")
REVIEW = os.environ.get("REVIEW_SERVER", "/usr/local/bin/review-server")
PROVISION = os.environ.get("OH_PROVISION", "/usr/local/bin/oh-provision")
CONTAINER = os.environ.get("CANVAS_CONTAINER", "agent-canvas")
IN_CONTAINER_HOOKS = "/home/openhands/.openhands/hooks"
STUB_DIR = "git-guard.d"

# The live deny-git-writes.py this was written against (the regex version, commit b32c6fb).
DENY_OLD_MD5 = "2056bbe71d5e37950efd40878c1b7d1e"
PROVISION_OLD_MD5 = "572a3344871385ddc2ce08d34d9736b3"

GITCONFIG_OLD = "[core]\n\tpager = cat\n"
GITCONFIG_NEW = ("[core]\n\tpager = cat\n"
                 "\t# The second layer under deny-git-writes (hooks/git-guard.py): git itself refuses a\n"
                 "\t# history write from an agent's terminal. Every other hook name hands over to the\n"
                 "\t# repository's own .git/hooks. Written by rig/.git-writes-stop-at-git-itself.py.\n"
                 "\thooksPath = %s/%s\n" % (IN_CONTAINER_HOOKS, STUB_DIR))

RS_A_OLD = 'HOOKS_SOURCE = os.environ.get("HOOKS_SOURCE", "/root/canvas-workspace/hooks.json")\n'
RS_A_NEW = RS_A_OLD + '''

def dispatch_hook_config():
    """(the pre_tool_use hook config a panel room is created with, "") or (None, why not).

    rig-canvas-2026-09-23-an-agent-committed-past-deny-git-writes: every panel-dispatched room was
    created with no `hook_config`, so none of them ran deny-git-writes - room 16e641ba committed b877bdc
    itself and 964ba9db pushed `dev` to origin. The canvas server takes hooks only from the create body
    (`StoredConversation.hook_config`). `{project}/.openhands/hooks.json`, which `room_preflight` checks
    and `oh-hooks-apply` writes, is read by the GUI's own create path and nothing else, and a room's
    working directory is its worktree, which has no `.openhands/` at all. The bridge has sent this field
    since it moved to the canvas; this path never did.
    """
    try:
        with open(HOOKS_SOURCE, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError) as error:
        return None, "%s cannot be read (%s)" % (HOOKS_SOURCE, str(error)[:80])
    if not isinstance(cfg, dict) or not cfg.get("pre_tool_use"):
        return None, "%s has no pre_tool_use hook" % HOOKS_SOURCE
    return cfg, ""
'''

RS_B_OLD = '''        "client_tools": [OUTCOME_TOOL_SPEC],
    }
    # The Settings tab's standing instruction, if the operator set one'''
RS_B_NEW = '''        "client_tools": [OUTCOME_TOOL_SPEC],
    }
    # The guard goes with the room, or the room does not go: see `dispatch_hook_config`.
    guard, guard_why = dispatch_hook_config()
    if guard is None:
        return {"ok": False, "error": ("won't dispatch a room with no pre_tool_use guard: %s"
                                       % guard_why)[:160]}, 409
    payload["hook_config"] = guard
    # The Settings tab's standing instruction, if the operator set one'''

RS_C_OLD = '''    keyed, key_why = "", (ROOM_KEYS_WHY or "room_keys is not installed on this host")
'''
RS_C_NEW = '''    # ...and the canvas is asked whether it kept it: a field it ignored would look the same from here,
    # and `hook_config: null` is exactly what every panel room carried before anyone looked.
    try:
        kept = (canvas("/api/conversations/" + cid, timeout=45) or {}).get("hook_config")
        if not kept:
            note_action("room has NO pre_tool_use guard", "%s/%s" % (project, task),
                        "%s: the canvas stored no hook_config for it" % cid[:8])
    except Exception as error:                                     # noqa: BLE001
        note_action("room guard not checked", "%s/%s" % (project, task), str(error)[:120])

''' + RS_C_OLD
RS_MARK = "def dispatch_hook_config():"


def md5(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


def fail(msg):
    print("  [!!] " + msg)
    sys.exit(1)


def write_atomic(path, body, mode, owner=None):
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(body)
    os.chmod(tmp, mode)
    if owner:
        os.chown(tmp, *owner)
    os.replace(tmp, path)


def backup(path):
    b = path + ".bak-" + SLUG
    if os.path.exists(path) and not os.path.exists(b):
        shutil.copy2(path, b)
    return b


def install_whole(src, dst, old_md5s, mode, owner=None, python=True):
    body = open(src, encoding="utf-8").read()
    if python:
        ast.parse(body)
    if os.path.exists(dst):
        live = md5(dst)
        if live == md5(src):
            print("  [ok] %s already the repo's (%s)" % (dst, live))
            return
        if old_md5s and live not in old_md5s:
            fail("%s is %s - neither the version this was written against nor the new one; not guessing"
                 % (dst, live))
        st = os.stat(dst)
        mode = st.st_mode & 0o7777
        owner = (st.st_uid, st.st_gid)
        backup(dst)
    write_atomic(dst, body, mode, owner)
    assert md5(dst) == md5(src), dst
    print("  [->] %s installed (%s)" % (dst, md5(dst)))


def patch_anchors(path, pairs, mark, check):
    body = open(path, encoding="utf-8").read()
    if mark in body:
        print("  [ok] %s already carries %r" % (path, mark))
        return body
    for old, new in pairs:
        if body.count(old) != 1:
            fail("%s: anchor found %d times, want 1: %r" % (path, body.count(old), old[:70]))
        body = body.replace(old, new, 1)
    check(body)
    st = os.stat(path)
    backup(path)
    write_atomic(path, body, st.st_mode & 0o7777, (st.st_uid, st.st_gid))
    print("  [->] %s patched" % path)
    return body


def main():
    for f in ("deny-git-writes.py", "git-guard.py"):
        if not os.path.isfile(os.path.join(SRC, f)):
            fail("no %s under %s" % (f, SRC))

    print("-- 1. deny-git-writes.py (the parsing layer)")
    # The hooks directory is root's (0755): the agent's uid can read the guards and not edit them. New
    # files take the directory's owner, so that stays true.
    hooks_owner = (os.stat(HOOKS).st_uid, os.stat(HOOKS).st_gid)
    install_whole(os.path.join(SRC, "deny-git-writes.py"), os.path.join(HOOKS, "deny-git-writes.py"),
                  {DENY_OLD_MD5}, 0o755, hooks_owner)

    print("-- 2. git-guard.py and its stubs (the layer in git itself)")
    install_whole(os.path.join(SRC, "git-guard.py"), os.path.join(HOOKS, "git-guard.py"),
                  None, 0o755, hooks_owner)
    gg = os.path.join(HOOKS, "git-guard.py")
    if (os.stat(gg).st_uid, os.stat(gg).st_gid) != hooks_owner:
        os.chown(gg, *hooks_owner)
    # as root inside the container: the directory is root's, and so the stubs will be
    out = subprocess.run(["docker", "exec", "-u", "0", CONTAINER, "python3", IN_CONTAINER_HOOKS + "/git-guard.py",
                          "--install", IN_CONTAINER_HOOKS + "/" + STUB_DIR],
                         capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        fail("stub install inside %s failed: %s" % (CONTAINER, (out.stderr or out.stdout)[-300:]))
    print("  " + out.stdout.strip())
    stubs = os.path.join(HOOKS, STUB_DIR)
    names = sorted(os.listdir(stubs))
    assert "reference-transaction" in names and "pre-push" in names and "pre-commit" in names, names
    for n in names:
        assert os.stat(os.path.join(stubs, n)).st_mode & 0o777 == 0o755, n
    print("  [ok] %d stubs, all 0755" % len(names))

    print("-- 3. core.hooksPath in the canvas gitconfig")
    body = open(GITCONFIG, encoding="utf-8").read()
    if os.environ.get("GITGUARD_HOLD_HOOKSPATH") and "hooksPath" not in body:
        # It takes effect in every running room at once; held while somebody else's room is mid-run.
        print("  [..] held (GITGUARD_HOLD_HOOKSPATH): run again without it to switch the layer on")
    elif "hooksPath = %s/%s" % (IN_CONTAINER_HOOKS, STUB_DIR) in body:
        print("  [ok] already set")
    else:
        if "hookspath" in body.lower():
            fail("%s already names a different hooksPath; not overriding it" % GITCONFIG)
        if body.count(GITCONFIG_OLD) != 1:
            fail("%s: the [core] pager anchor is not there once" % GITCONFIG)
        st = os.stat(GITCONFIG)
        backup(GITCONFIG)
        write_atomic(GITCONFIG, body.replace(GITCONFIG_OLD, GITCONFIG_NEW, 1), st.st_mode & 0o7777,
                     (st.st_uid, st.st_gid))
        print("  [->] hooksPath set")
    got = subprocess.run(["docker", "exec", CONTAINER, "git", "config", "--global", "core.hooksPath"],
                         capture_output=True, text=True, timeout=30).stdout.strip()
    if got or not os.environ.get("GITGUARD_HOLD_HOOKSPATH"):
        assert got == "%s/%s" % (IN_CONTAINER_HOOKS, STUB_DIR), got
        print("  [ok] inside %s: core.hooksPath = %s" % (CONTAINER, got))

    print("-- 4. review-server sends hook_config with a panel room")
    patch_anchors(REVIEW, [(RS_A_OLD, RS_A_NEW), (RS_B_OLD, RS_B_NEW), (RS_C_OLD, RS_C_NEW)], RS_MARK,
                  ast.parse)
    after = open(REVIEW, encoding="utf-8").read()
    ast.parse(after)
    assert 'payload["hook_config"] = guard' in after and "room has NO pre_tool_use guard" in after
    print("  [ok] review-server parses and carries the change - restart it to load")

    print("-- 5. oh-provision (a fresh rig gets both layers)")
    src = os.path.join(REPO, "devtools-stacks", "host-scripts", "oh-provision")
    if subprocess.run(["bash", "-n", src]).returncode != 0:
        fail("bash -n %s failed" % src)
    install_whole(src, PROVISION, {PROVISION_OLD_MD5}, 0o755, None, python=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
