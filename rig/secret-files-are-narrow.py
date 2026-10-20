#!/usr/bin/env python3
"""Secret files stop being readable by every local user (docs/TASKS rig-host-2026-10-05-secret-files-are-world-readable-on-109-and-105).

THE MEASUREMENT (2026-10-05, stat only, no value read)
  109  /root/.bridge-hook-token, /opt/stacks/ntfy/etc/user.db (users, ACLs, tokens), the session file and the retired keys file under /root,
       /etc/openhands/app-server.env.retired: 0644. /root/env-backups (2,900 copies of every project's .env, made by env-backup with `cp -a`)
       is 0755 and the copies are 0647.
  105  /opt/stacks/rclone/.env (the MEGA account), /opt/stacks/serverkit/.env, /root/.megaCmd/session, the proxmox-mcp-http .env.bak-* copies:
       0644. The projects' own .env files (kontrl, vicus, their rooms' worktrees) are 0647/0757: the tree's default ACL gives every new file
       `other::rwx`, and they sit inside the MEGA sync root, so a blanket 0600 would also lock out php-fpm's worker.

WHO READS WHAT (measured)
  - everything on 109 above is read by root only (the bridge and ntfy containers run as root; the canvas hook state is owned by uid 10001, which
    keeps it): 0600.
  - the 105 stack .env files are read by `docker compose` (root) for variable interpolation; the containers get them as `environment:`: 0600.
  - a project `.env` is read by root in the app containers (queue, scheduler, reverb, ssr, `user: 0:0`) and by php-fpm's worker, www-data (uid
    33), and is edited by the rooms as uid 10001. So: owner kept, group www-data, 0640. That rule lives in shared-perms-guard (new `.env`
    handling, `--secrets` for a sweep now), so a copy a room makes tomorrow is narrowed within five minutes. This script runs that sweep.

WHAT THIS DOES (each step only for files that exist on THIS host: run it on 109 and on 105; the hypervisor and 104 only get the rig-backup step)
  1. sets mode/owner of the fixed files above and of /root/env-backups (dir 0700, files 0600 root:root);
  2. installs, from the repo checkout (--src), env-backup (stops copying the source's mode), rig-backup (names a secret-class file that is open to
     other users in the nightly notice) and shared-perms-guard (the `.env` rule). A live file is replaced only when it is exactly the file
     origin/main had before this change, or already the repo's; anything else is drift and is left, loudly;
  3. on the app host, `shared-perms-guard --secrets` narrows every project `.env` (group www-data, mode 0640).
The old modes, owners and replaced files are kept (first run only) in /var/lib/rig/secret-files-are-narrow.json and `<file>.bak-secret-files-are-narrow`.
No file content is read or printed. Nothing is restarted: the guard and env-backup run from timers, rig-backup from its nightly timer.

Usage:  python3 this.py [--src REPO_DIR] [--apply]       (dry run without --apply)
        python3 this.py --rollback [--apply]
"""
import argparse
import glob
import grp
import hashlib
import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys

SLUG = "secret-files-are-narrow"
STATE = "/var/lib/rig/%s.json" % SLUG
GUARD_LIVE = "/usr/local/bin/shared-perms-guard"

# (path or glob, mode, owner, group); None keeps what the file has.
FILES = [
    # 109
    ("/root/.bridge-hook-token", 0o600, "root", "root"),
    ("/opt/stacks/ntfy/etc/user.db", 0o600, "root", "root"),
    ("/root/.openhands-canvas/hooks-state/session.json", 0o600, None, None),
    ("/root/.openhands.retired-*/.keys", 0o600, "root", "root"),
    ("/etc/openhands/app-server.env.retired", 0o600, "root", "root"),
    # 105
    ("/opt/stacks/rclone/.env", 0o600, "root", "root"),
    ("/opt/stacks/serverkit/.env", 0o600, "root", "root"),
    ("/opt/stacks/proxmox-mcp-http/.env.bak-*", 0o600, "root", "root"),
    ("/root/.megaCmd/session", 0o600, "root", "root"),
]
# (directory, mode of the directories, mode of the files): the whole tree, owner root.
TREES = [("/root/env-backups", 0o700, 0o600)]

# (path in the repo, path on the host, md5 of every earlier file that may be replaced: origin/main before this change)
INSTALL = [
    ("devtools-stacks/host-scripts/env-backup", "/usr/local/bin/env-backup", {"e457ab1a4db5d7d49f1f5e0ac6851f5d"}),
    ("devtools-stacks/host-scripts/rig-backup", "/usr/local/bin/rig-backup", {"b3eea264e521b68df2d13ec48f04bfa5"}),
    ("devtools-stacks/app-host-scripts/shared-perms-guard", GUARD_LIVE, {"d19ae6ac8eb57cfbf50e0f12bd24303c"}),
]

STEPS = """
Applied. Nothing to restart. Check, on this host:
  - 109:  stat -c '%a %U:%G %n' /root/.bridge-hook-token /opt/stacks/ntfy/etc/user.db /root/env-backups
          docker exec ntfy ntfy user list >/dev/null && echo ntfy-reads-its-db ; systemctl start env-backup && find /root/env-backups -type f ! -perm 600 | head -3
  - 105:  stat -c '%a %U:%G %n' /opt/stacks/rclone/.env /opt/stacks/serverkit/.env /root/.megaCmd/session /opt/data/cloud/mega/Domains/vicus/.env
          open kontrl and vicus in the browser: a 500 here means php-fpm cannot read its .env (then rollback)
          docker exec vicus-app-1 sh -c 'su -s /bin/sh www-data -c "head -c0 /app/.env" && echo www-data-reads'
  - anywhere, the proof the task asks for:
          find /opt/stacks /root /etc/litellm /opt/data/cloud/mega/Domains -xdev \\( -name '.env*' -o -name '*.key' -o -name '*token*' -o -name 'session*' \\) -type f -perm /007 ! -name '*.example*' 2>/dev/null
Rollback:  python3 this.py --rollback --apply
"""


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load():
    try:
        with open(STATE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"files": {}, "installed": []}


def save(state):
    os.makedirs(os.path.dirname(STATE), mode=0o700, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=1, sort_keys=True)
    os.chmod(tmp, 0o600)
    os.replace(tmp, STATE)


def ids(owner, group):
    return (pwd.getpwnam(owner).pw_uid if owner else -1), (grp.getgrnam(group).gr_gid if group else -1)


def wanted():
    """Every (path, mode, uid, gid) this host should have. uid/gid -1 keep the file's own."""
    for pattern, mode, owner, group in FILES:
        uid, gid = ids(owner, group)
        for path in sorted(glob.glob(pattern)):
            if os.path.isfile(path) and not os.path.islink(path):
                yield path, mode, uid, gid
    for top, dmode, fmode in TREES:
        if not os.path.isdir(top):
            continue
        yield top, dmode, 0, 0
        for base, dirs, files in os.walk(top):
            for d in dirs:
                yield os.path.join(base, d), dmode, 0, 0
            for f in files:
                path = os.path.join(base, f)
                if not os.path.islink(path):
                    yield path, fmode, 0, 0


def narrow(state, apply):
    changed = 0
    for path, mode, uid, gid in wanted():
        st = os.lstat(path)
        have = (stat.S_IMODE(st.st_mode), st.st_uid, st.st_gid)
        want = (mode, st.st_uid if uid < 0 else uid, st.st_gid if gid < 0 else gid)
        if have == want:
            continue
        changed += 1
        if changed <= 40:
            print("  %s %s %o %d:%d -> %o %d:%d" % ("narrow" if apply else "would narrow", path, have[0], have[1], have[2],
                                                    want[0], want[1], want[2]))
        if apply:
            state["files"].setdefault(path, list(have))     # the first old state is the one a rollback goes back to
            os.chown(path, want[1], want[2])
            os.chmod(path, want[0])
    if changed > 40:
        print("  ... and %d more" % (changed - 40))
    print("  %d file(s) %s, the rest already narrow" % (changed, "narrowed" if apply else "would change"))


def find_src(arg):
    for cand in [arg, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")]:
        if cand and os.path.isdir(os.path.join(cand, "devtools-stacks", "host-scripts")):
            return os.path.abspath(cand)
    return ""


def install(state, src, apply):
    problems = 0
    for rel, live, earlier in INSTALL:
        if not os.path.isfile(live):
            continue
        new = os.path.join(src, rel) if src else ""
        if not new or not os.path.isfile(new):
            print("  skipped %s: no repo copy (--src DIR names the checkout)" % live)
            continue
        have, want = md5(live), md5(new)
        if have == want:
            print("  already %s" % live)
        elif have in earlier:
            print("  %s %s (%s -> %s)" % ("install" if apply else "would install", live, have[:8], want[:8]))
            if apply:
                backup = live + ".bak-" + SLUG
                if not os.path.exists(backup):
                    shutil.copy2(live, backup)
                tmp = live + ".new"
                shutil.copyfile(new, tmp)
                os.chmod(tmp, 0o755)
                os.replace(tmp, live)
                if backup not in state["installed"]:
                    state["installed"].append(backup)
        else:
            problems += 1
            print("  DRIFT %s is %s, neither the repo's %s nor a known earlier file: left alone" % (live, have[:8], want[:8]))
    return problems


def guard_run(guard, *flags):
    out = subprocess.run([sys.executable, guard, "--secrets"] + list(flags), capture_output=True, text=True, check=False)   # noqa: S603
    if out.stderr.strip():
        print(out.stderr.rstrip(), file=sys.stderr)
    return out


def sweep_env(state, src, apply):
    """The project `.env` files, narrowed by the guard itself so the rule exists once. Always asked with --dry-run first, to record each
    file's old mode and owner for a rollback; the dry run uses the repo's copy of the guard, because the live one may still be the old
    guard, which does not know --dry-run and would do its ordinary pass."""
    if not os.path.isfile(GUARD_LIVE) or not os.path.isdir("/opt/data/cloud/mega/Domains"):
        return 0
    repo_guard = os.path.join(src, "devtools-stacks/app-host-scripts/shared-perms-guard") if src else ""
    if not os.path.isfile(repo_guard):
        print("  skipped the project .env sweep: needs --src")
        return 1
    if apply and md5(GUARD_LIVE) != md5(repo_guard):
        print("  skipped the project .env sweep: the live guard is not the repo's")
        return 1
    dry = guard_run(repo_guard, "--dry-run")
    paths = [m.group(1) for m in (re.match(r"^(.*) 0o[0-7]+ -> 0o[0-7]+ \(\.env", line) for line in dry.stdout.splitlines()) if m]
    listing = [line for line in dry.stdout.splitlines() if "(.env" in line]
    print("\n".join("  %s %s" % ("narrow" if apply else "would narrow", line) for line in listing)
          or "  no project .env is open to other users")
    if apply and paths:
        for path in paths:
            st = os.lstat(path)
            state["files"].setdefault(path, [stat.S_IMODE(st.st_mode), st.st_uid, st.st_gid])
        save(state)                                       # the old states are on disk before the first change
        guard_run(GUARD_LIVE)
    return dry.returncode


def rollback(apply):
    state = load()
    for path, (mode, uid, gid) in sorted(state["files"].items()):
        print("  %s %s -> %o %d:%d" % ("restore" if apply else "would restore", path, mode, uid, gid))
        if apply and os.path.lexists(path):
            os.chown(path, uid, gid)
            os.chmod(path, mode)
    for backup in state["installed"]:
        live = backup[:-len(".bak-" + SLUG)]
        print("  %s %s from %s" % ("restore" if apply else "would restore", live, backup))
        if apply and os.path.isfile(backup):
            shutil.copy2(backup, live)
    if apply:
        save({"files": {}, "installed": []})
        print("Rolled back, including the old shared-perms-guard (the new one would narrow the project .env files again).")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="", help="the repo checkout (devtools-stacks/ inside it); needed to install the scripts")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="put the recorded modes, owners and scripts back (with --apply)")
    args = ap.parse_args()
    if args.rollback:
        return rollback(args.apply)
    state = load()
    src = find_src(args.src)
    print("[1] modes and owners")
    narrow(state, args.apply)
    print("[2] scripts from the repo")
    problems = install(state, src, args.apply)
    print("[3] project .env files")
    problems += 1 if sweep_env(state, src, args.apply) else 0
    if args.apply:
        save(state)
        print(STEPS)
    else:
        print("\nDry run: nothing was changed. Run again with --apply.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
