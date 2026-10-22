#!/usr/bin/env python3
"""Install the state backup on the application host (VM 105), RIG PARTS ONLY: restic, rig-backup, its timers and the app-host manifest.

Design: docs/research/2026-10-05-backups-of-what-cannot-be-rebuilt.md, corrected by ...-backup-design-review.md.
This host backs up: /srv/git (the git mirrors: the only copy of the branch history, since MEGA excludes .git), the rig stacks (traefik with its
certificates, dnsmasq, rclone and its MEGA credentials, the MCP servers, serverkit's .env) and the keys. The user projects' data (kontrl, vicus) is NOT
included: devtools-stacks/rig-backup.d/user-kontrl.toml.example is the optional, disabled example the owner may copy. /root/.megaCmd (a full MEGA-account
credential) is deliberately not backed up: `mega-login` is a manual restore step.

It also brings this host's rig-notify to the repository's current file (md5 57a28323... is origin/main's 7193f5a, the file this host runs today; the new one
carries `--severity critical`, which the backup's failure notices use). It does, each only when not already done: apt restic; /usr/local/bin/rig-backup;
its units; /etc/rig-backup.d/app-host.toml; /etc/rig-backup/config.toml (written once, with this host's MEGA sync root as a synced root: the key and the
staging directory must never sit under it). The timers are enabled only after the repository host has enrolled this host
(`rig-backup enroll --host apphost --via "qm guest exec 105 --pass-stdin 1 --"` on serv1): re-run this script with --apply afterwards.

It also gives the OFF-SITE COPY of the other hosts' repositories (ciphertext, mirrored by serv1 into the NFS-shared folder
/opt/data/cloud/mega/Domains/.rig-backup-offsite) its OWN MEGA sync, set up like the per-project syncs in rig/README-mega-sync.md: the folder and its
.megaignore first (no half-copied `*.part` file, not the upload record), then `mega-mkdir -p /rig-backup-offsite` and `mega-sync <folder> /rig-backup-offsite`.
Domains/ itself is not a sync, and the folder is not inside a project's sync (those are two-way to the PC). And `rig-backup-offsite-watch.timer`
(hourly): `rig-backup offsite-watch` proves the sync is Running and Synced without error, that every snapshot older than 4 hours is listed in the cloud, and how
much cloud space is free; it writes that into the folder for serv1 to read and sends a critical notice when it fails. These two run whether or not this host is enrolled.

A file is touched only when its live md5 is the 'from' md5 or it does not exist; the 'to' md5 means "already installed"; anything else is drift and NOTHING
is written. A first backup `.bak-state-backup` is kept beside each replaced file. Writes only with --apply.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import os

SLUG = "state-backup"
HOST = "apphost"

OFFSITE_LOCAL = "/opt/data/cloud/mega/Domains/.rig-backup-offsite"      # serv1 mirrors the repositories here over NFS (/mnt/pve/mega-domains)
OFFSITE_REMOTE = "/rig-backup-offsite"                                 # at the root of the cloud account, not under /Domains: no PC syncs it

DIRS = [("/etc/rig-backup", 0o700), ("/var/lib/rig-backup", 0o700), ("/etc/rig-backup.d", 0o755), (OFFSITE_LOCAL, 0o757)]
PACKAGES = [("restic", "restic")]
REQUIRE = []

# (repo path, live path, 'from' md5 = the live file now (None: a new file), mode, create-only)
FILES = [
    ("devtools-stacks/rig-core/rigcore/common/secretmask.py", "/usr/local/lib/secretmask.py", None, 0o644, False),      # rig-notify masks through it (guarded import)
    ("devtools-stacks/litellm/rig-notify", "/usr/local/bin/rig-notify", "57a283231ac8db7e0a9eac58ea6f5d17", 0o755, False),
    ("devtools-stacks/host-scripts/rig-backup", "/usr/local/bin/rig-backup", "092ad98a1b3cf9e7e1bfc3fab5502d06", 0o755, False),
    ("devtools-stacks/host-scripts/rig-backup.service", "/etc/systemd/system/rig-backup.service", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup.timer", "/etc/systemd/system/rig-backup.timer", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup-verify.service", "/etc/systemd/system/rig-backup-verify.service", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup-verify.timer", "/etc/systemd/system/rig-backup-verify.timer", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup-offsite-watch.service", "/etc/systemd/system/rig-backup-offsite-watch.service", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup-offsite-watch.timer", "/etc/systemd/system/rig-backup-offsite-watch.timer", None, 0o644, False),
    ("generated/megaignore", OFFSITE_LOCAL + "/.megaignore", None, 0o644, True),
    ("devtools-stacks/rig-backup.d/app-host.toml", "/etc/rig-backup.d/app-host.toml", None, 0o644, False),
    ("generated/config.toml", "/etc/rig-backup/config.toml", None, 0o600, True),
]

GENERATED = {
    "generated/config.toml": '''# rig-backup on %(host)s. Written once by rig/state-backup-%(host)s.py. `host`, `repository` and `rest_auth_file` are added by
# `rig-backup enroll` on the repository host; edit the rest freely, the install never rewrites this file.
password_file = "/etc/rig-backup/key"
# the MEGA sync root on this host is plain ext4: no mount type reveals it, so it is named here
synced_roots = ["/opt/data/cloud/mega"]
# the off-site folder's own cloud sync, watched hourly by `rig-backup offsite-watch` (see the docstring of the installer)
offsite_sync_local = "%(local)s"
offsite_sync_remote = "%(remote)s"
''' % {"host": HOST, "local": OFFSITE_LOCAL, "remote": OFFSITE_REMOTE},
    "generated/megaignore": """# Written once by rig/state-backup-apphost.py, BEFORE the sync is added (rig/README-mega-sync.md). Only ciphertext belongs here.
# a file the mirror is still writing, and the upload record `rig-backup offsite-watch` keeps beside the copy
-fnG:*.part
-fnG:.sync-status.json*
""",
}


def mega(ctx, *argv):
    return ctx.run(["mega-" + argv[0]] + list(argv[1:]))


def sync_done(ctx):
    got = mega(ctx, "sync", "--path-display-size=500", "--col-separator=|", "--output-cols=LOCALPATH")
    return OFFSITE_LOCAL in [l.strip() for l in got.stdout.splitlines()]


def sync_do(ctx):
    if shutil.which("mega-sync") is None:
        sys.exit("mega-sync (MEGAcmd) is not installed or not on PATH here: the off-site folder cannot be synced. Install and log in to MEGAcmd, then re-run")
    mega(ctx, "mkdir", "-p", OFFSITE_REMOTE)                  # `mega-sync` does not create the remote folder
    done = mega(ctx, "sync", OFFSITE_LOCAL, OFFSITE_REMOTE)
    if done.returncode != 0 or "Added sync" not in done.stdout:
        sys.exit("mega-sync %s %s failed: %s" % (OFFSITE_LOCAL, OFFSITE_REMOTE, done.stdout.strip()[-300:]))


def sync_undo(ctx):
    mega(ctx, "sync", "--delete", OFFSITE_LOCAL)             # the pair only: the files, local and in the cloud, stay


def watch_done(ctx):
    return ctx.run(["systemctl", "is-enabled", "rig-backup-offsite-watch.timer"]).returncode == 0


def watch_do(ctx):
    systemd(ctx, ("systemctl", "enable", "--now", "rig-backup-offsite-watch.timer"))


def watch_undo(ctx):
    systemd(ctx, ("systemctl", "disable", "--now", "rig-backup-offsite-watch.timer"))


EXTRA_STEPS = [
    {"label": "MEGA sync of the off-site folder %s -> %s (its .megaignore is already in place)" % (OFFSITE_LOCAL, OFFSITE_REMOTE),
     "done": sync_done, "do": sync_do, "undo": sync_undo, "real_only": True},
    {"label": "enable rig-backup-offsite-watch.timer (hourly: is the copy in the cloud, how much space is free)",
     "done": watch_done, "do": watch_do, "undo": watch_undo, "real_only": True, "needs_units": True},
]

AFTER = """
Installed. The off-site folder has its own MEGA sync and an hourly watch (already running); the backup timers are enabled once this host is enrolled. Now:
  1. rig-backup run --dry-run                    lists every component's files and size; writes nothing
  2. on serv1:  rig-backup enroll --host apphost --via "qm guest exec 105 --pass-stdin 1 --"      (serv1's root key is not authorized here, so not ssh; creates the repository and login, delivers the key)
  3. here:      re-run this script with --apply  (enables rig-backup.timer 02:40 and rig-backup-verify.timer)
  4. first backup, by hand:   rig-backup run       first restore check, by hand:   rig-backup verify
  5. the off-site sync: `mega-sync` lists /opt/data/cloud/mega/Domains/.rig-backup-offsite -> /rig-backup-offsite as Running; `rig-backup offsite-watch` writes .sync-status.json there
     (once serv1 has mirrored: `rig-backup offsite`); `mega-ls /rig-backup-offsite` lists the repositories
  6. `mega-login` is a manual restore step: the MEGA session is not in the backup, on purpose
Rollback:  python3 this.py --rollback --apply
"""
