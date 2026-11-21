#!/usr/bin/env python3
"""Install the notices-first rig-notify, and the callers that go through it, on one host.

THE MEASUREMENT (2026-09-24, docs/telegram-dependency-audit.md at 6efa287, then on the live hosts)

  * `rig-notify` main(): `if not token or not chats: ... return 1` came before `recent()`, `hold_kind()`
    and the quiet-hours queue, so with no Telegram a message was neither deduplicated, queued nor stored.
    Most of its 21 callers and both `OnFailure=` hooks pass `--quiet`, so not even the journal had it.
    Live copies: CT 104 69dbf18e (an older version, without quiet hours), CT 109 6999f34a (== repo).
    serv1 and VM 105 had no rig-notify at all.
  * `rig-vhost-nfs-guard` tell() returned True whatever rig-notify's exit code was; `rig-hv-pull` tell()
    ignored it; `rig-notify-unit-failed` had no fallback when CT 104 could not be reached.
  * Nine scripts carried their own Telegram client (grep 'api.telegram.org' outside rig-notify, the bridge
    and review-server): model-watch-notify, canvas-lane-follow, room-outcome-audit, sk-worktree-rooms,
    rig-overseer, site-watch, oh-conversation-monitor (not installed on 109), litellm-unpin, stack-update.sh.
    Every live copy was md5-equal to the repo at 6efa287.

WHAT THIS DOES, per host role (argv[1]):

  gateway     rig-notify, litellm-unpin; /etc/rig-notify.conf HOST=gateway
  devtools    rig-notify and the seven installed direct senders; HOST=devtools
  hypervisor  rig-notify (new, the fallback), rig-vhost-nfs-guard, rig-gateway-watch, rig-hv-pull,
              litellm-usage-push, rig-update, rig-notify-unit-failed; HOST=hypervisor
  app-host    rig-notify (new); HOST=app-host, NOTICES in the trees root 105 and 109 share

SECOND PASS, same day (owner, relayed by the coordinator; measured with counts only):

  * duplicates: the gateway's TG_ALLOWED_CHATS has 2 entries (the private chat and a group without a
    topic) and rig-notify sent to every entry, so each alert arrived twice. rig-gateway-watch (serv1,
    5df87b9a, not in the repo until now) posted to every paired chat by itself - a tenth direct sender.
  * the panel's switches were ignored: 109's settings.json says platform=telegram, notify_models/holds/
    rooms=false, notify_reviews=true, and muted kinds still arrived - only 109's scripts read the file.
  * quiet hours were a fixed UTC env window; the owner wants a panel setting, Europe/Kyiv, default off,
    with critical notices still delivered unless "mute everything".
  So rig-notify (v2) sends to ONE destination, gives every notice a category, reads the panel's settings
  on every host (litellm-usage-push carries settings.json to the gateway and the hypervisor), and takes
  its quiet hours from them. The v1 files this script installed an hour earlier are accepted predecessors.

Each file comes from the staged directory (argv[2], the repo copies). A live file is replaced only if its
md5 is the measured predecessor (or already the staged content - idempotent); anything else is a drift
this script did not measure, and it stops with exit 1 before touching anything. Python is ast-parsed and
shell is `bash -n`-checked before install; the mode is kept (0755 for a new file); the old file is kept
as `<path>.bak-an-alert-without-telegram-is-kept`; the write is temp + os.replace; and after install the
md5 must equal the staged file and `rig-notify --dry-run` must answer 0.
"""
import ast
import hashlib
import os
import shutil
import subprocess
import sys

SLUG = "an-alert-without-telegram-is-kept"
BIN = "/usr/local/bin/"
V1 = "975dd66ee6b548c2d1cef15725af7225"   # rig-notify as the first pass of this script installed it
V2 = "3414a0623ee4c529c9b09b98cb209622"   # and as the second pass did, before the digest said how many messages
V3 = "c3517e7dc168a414536afa2b26b1776f"   # third pass; the fourth fills an unset quiet window with the page defaults

# name -> the md5s measured live before this change (None: the file did not exist)
ROLES = {
    "gateway": {
        "files": {"rig-notify": ["69dbf18e38426f20d4ba4b413de93566", "6999f34aa34aad6570f5c61cc19bce57", V1, V2, V3],
                  "litellm-unpin": ["9226f76e4d0db883fedea8d812ef9baf"]},
        "conf": "HOST=gateway\n",
    },
    "devtools": {
        "files": {"rig-notify": ["6999f34aa34aad6570f5c61cc19bce57", V1, V2, V3],
                  "model-watch-notify": ["26242e981eca5627ff3fc2c6bf601165"],
                  "canvas-lane-follow": ["5c314bbe3ef79c38405e139e3292c383"],
                  "room-outcome-audit": ["eea9d892d02bdee189cf32311b7eb3a4"],
                  "sk-worktree-rooms": ["b8bb77873612c3d6467f28f5cb8c3f08"],
                  "rig-overseer": ["93ff002e1539fc3a4c133325bc7b6210"],
                  "site-watch": ["a7349e93aa33b7d516257456e0e3f60b", "d5573575a0bf50a55a199b8587363b7b"],
                  "stack-update.sh": ["39e0f1662b67b9e36acc48f12555fd71", "f8fb421b31f8646728f1b8c62a5c84f2"]},
        "conf": "HOST=devtools\n",
    },
    "hypervisor": {
        "files": {"rig-notify": [None, V1, V2, V3],
                  "rig-vhost-nfs-guard": ["d4bb73b153182c7aac5dba636483e3d9"],
                  "rig-gateway-watch": ["5df87b9ad41c041995b2958b4c9c60b8"],
                  "rig-hv-pull": ["b65c39266c55eb71512e9d485b69cec6"],
                  "litellm-usage-push": ["ea80ef2475df358c4066a024e3f6c84e", "eeecebb5eb1d9577695bfa0869bda1da",
                                         "8eb45f3d0a5ac141904a067b54abd2d2"],
                  "rig-update": ["3ee6a6ff74a9018c006bf8e583f8752d"],
                  "rig-notify-unit-failed": ["6d0bab99c3e76bb99aab1240d480874b"]},
        "conf": "HOST=hypervisor\n",
    },
    "app-host": {
        "files": {"rig-notify": [None, V1, V2, V3]},
        "conf": "HOST=app-host\nNOTICES=/opt/data/cloud/mega/Domains/.worktrees/.rig-notices-app-host.jsonl\n",
    },
}
CONF = "/etc/rig-notify.conf"
CONF_HEAD = ("# rig-notify: which host this is in the panel, and where its notices file lives.\n"
             "# Written by rig/.%s.py.\n" % SLUG)


def md5(path):
    try:
        return hashlib.md5(open(path, "rb").read()).hexdigest()
    except OSError:
        return None


def check_syntax(path):
    head = open(path, "rb").read(200).decode("utf-8", "replace").splitlines()[0]
    if "python" in head:
        ast.parse(open(path, encoding="utf-8").read(), path)
    elif head.endswith("/sh"):
        subprocess.run(["sh", "-n", path], check=True)
    else:
        subprocess.run(["bash", "-n", path], check=True)


def install(src, dst):
    mode = os.stat(dst).st_mode & 0o7777 if os.path.exists(dst) else 0o755
    if os.path.exists(dst):
        shutil.copy2(dst, dst + ".bak-" + SLUG)
    tmp = dst + ".tmp-" + SLUG
    shutil.copyfile(src, tmp)
    os.chmod(tmp, mode)
    os.replace(tmp, dst)
    return mode


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ROLES:
        sys.exit("usage: %s {%s} <staged dir>" % (sys.argv[0], "|".join(ROLES)))
    role, staged = ROLES[sys.argv[1]], sys.argv[2]

    plan = []
    for name, before in role["files"].items():
        src, dst = os.path.join(staged, name), BIN + name
        if not os.path.exists(src):
            sys.exit("MISS: %s is not in the staged directory" % src)
        check_syntax(src)
        want, have = md5(src), md5(dst)
        if have == want:
            print("already in place: %s (%s)" % (dst, want))
            continue
        if have not in before:
            sys.exit("MISS: %s is %s, not a measured predecessor %s - drift nobody measured, stopping"
                     % (dst, have, before))
        plan.append((src, dst, want))

    for src, dst, want in plan:
        mode = install(src, dst)
        got = md5(dst)
        if got != want:
            sys.exit("POST: %s is %s after install, not %s" % (dst, got, want))
        print("installed %s (%s, mode %o)" % (dst, got, mode))

    conf = CONF_HEAD + role["conf"]
    try:
        current = open(CONF, encoding="utf-8").read()
    except OSError:
        current = None
    if current != conf:
        if current is not None:
            shutil.copy2(CONF, CONF + ".bak-" + SLUG)
        with open(CONF + ".tmp", "w", encoding="utf-8") as fh:
            fh.write(conf)
        os.chmod(CONF + ".tmp", 0o644)
        os.replace(CONF + ".tmp", CONF)
        print("wrote %s" % CONF)
    else:
        print("already in place: %s" % CONF)

    done = subprocess.run([BIN + "rig-notify", "--dry-run", "--json", "installer post-check"],
                          capture_output=True, text=True, timeout=60)
    if done.returncode != 0 or '"notice"' not in done.stdout:
        sys.exit("POST: rig-notify --dry-run answered %d: %s" % (done.returncode, done.stdout[-300:]))
    print("post-check: rig-notify --dry-run answers 0")
    for line in done.stdout.splitlines():
        if line.startswith("dry run: would record"):
            print("  " + line)


if __name__ == "__main__":
    main()
