#!/usr/bin/env python3
"""Install the state backup on the hypervisor (serv1): the repository host, the rest-server, this host's own backup, and the weekly vzdump (B2).

Design: docs/research/2026-10-05-backups-of-what-cannot-be-rebuilt.md, corrected by ...-backup-design-review.md and the two rebuild drills.
Owner decisions of 2026-10-05: back up only state that changes; one repository per host behind `rest-server --private-repos --append-only
--htpasswd-file`; the owner's own passphrase as a second key slot in each (never generated or stored by this script); an encrypted nightly copy of
the repositories to MEGA (ciphertext); a weekly vzdump of 104, 105 and 109 (keep-last=1, no bash_events), kept until the first restore check has passed.

On this host (serv1) it does, each only when it is not already done:
  - apt: restic
  - /usr/local/bin/rest-server 0.14.0, from the upstream release, SHA-256 of the tarball pinned in this file
  - /usr/local/bin/rig-backup, its units and timers, the hypervisor manifest, /etc/rig-backup/config.toml (written once; its path keys follow /etc/rig.conf PROJECTS_MOUNT on every install, the rest is left alone)
  - this host's own repository (a random key in /etc/rig-backup/repos/hypervisor.key, mode 0600) and the empty login file for the guests
  - vzdump: the weekly job `rig-weekly` (104,109,105; Sunday 06:30; keep-last=1; no containerd, no bash_events) and the same bash_events exclude on the
    existing `rig-nightly`. `rig-nightly` is NOT touched otherwise (nor is the stale check, which keeps watching the nightly archives): it goes in the final step,
    rig/state-backup-drop-nightly-vzdump.py, which the operator runs only after the first restore check has passed. `home-nightly` (HA, runtipi) is never touched.
  - rest-server stops accepting data when the whole store reaches 10 GiB (--max-size; it is one quota for the server path, not per repository) and starts only with /mnt/backup mounted; /mnt/backup/restic is created only when /mnt/backup is a mount point
  - enables rig-backup.timer (02:40), rig-backup-verify.timer (1st of the month) and rig-backup-store.timer (05:30: guarded prune, off-site copy)
  - prints, ONCE, what the OWNER must do to add their own passphrase

A file is touched only when its live md5 is the 'from' md5 (measured on the host on 2026-10-05) or it does not exist; the 'to' md5 means "already
installed"; anything else is drift and NOTHING is written. A first backup `.bak-state-backup` is kept beside each replaced file. Writes only with --apply.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import io
import json
import os
import shutil
import tarfile
import tempfile
import urllib.request

SLUG = "state-backup"
HOST = "hypervisor"
STORE = "/mnt/backup/restic"
REST_VERSION = "0.14.0"
REST_URL = "https://github.com/restic/rest-server/releases/download/v%s/rest-server_%s_linux_amd64.tar.gz" % (REST_VERSION, REST_VERSION)
REST_SHA256 = "4c9c95bc079a0334e81fad379b19dc5c3353c71c2c88d652cafce2081c2b1c66"      # the release tarball, from GitHub's asset digest, re-checked 2026-10-05
REST_URL_BASE = "http://192.168.1.152:8765"                                          # where the guests reach rest-server (serv1 on the LAN)
PROJECTS_MOUNT_DEFAULT = "/mnt/pve/projects"                                          # the same default as rigconf.PROJECTS_MOUNT_DEFAULT; /etc/rig.conf PROJECTS_MOUNT wins
OFFSITE_DIR = ".rig-backup-offsite"                                                  # the app host's folder over NFS: ciphertext only, its OWN cloud sync (rig/state-backup-apphost.py)
OFFSITE = PROJECTS_MOUNT_DEFAULT + "/" + OFFSITE_DIR
PATH_KEYS = ("offsite_path", "offsite_status_file", "synced_roots")                  # the config keys that follow rig.conf's PROJECTS_MOUNT on every install
BASH_EVENTS = "/root/.openhands-canvas/agent-canvas/bash_events"
WEEKLY = "rig-weekly"
NIGHTLY = "rig-nightly"

DIRS = [("/etc/rig-backup", 0o700), ("/etc/rig-backup/repos", 0o700), ("/var/lib/rig-backup", 0o700),
        ("/etc/rig-backup.d", 0o755), ("/etc/systemd/system/rig-backup-verify.service.d", 0o755)]
PACKAGES = [("restic", "restic")]
REQUIRE = [("/usr/local/bin/rig-notify", "84fe5c1ceb71901da24794034f520623")]       # origin/main's: --severity critical

# (repo path, live path, 'from' md5 = the live file now (None: a new file), mode, create-only)
FILES = [
    ("devtools-stacks/host-scripts/rig-backup", "/usr/local/bin/rig-backup", "092ad98a1b3cf9e7e1bfc3fab5502d06", 0o755, False),
    ("devtools-stacks/host-scripts/rig-backup.service", "/etc/systemd/system/rig-backup.service", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup.timer", "/etc/systemd/system/rig-backup.timer", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup-verify.service", "/etc/systemd/system/rig-backup-verify.service", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup-verify.timer", "/etc/systemd/system/rig-backup-verify.timer", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup-verify-store.conf", "/etc/systemd/system/rig-backup-verify.service.d/store.conf", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup-store.service", "/etc/systemd/system/rig-backup-store.service", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup-store.timer", "/etc/systemd/system/rig-backup-store.timer", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-rest-server.service", "/etc/systemd/system/rig-rest-server.service", None, 0o644, False),
    ("devtools-stacks/rig-backup.d/hypervisor.toml", "/etc/rig-backup.d/hypervisor.toml", None, 0o644, False),
    ("generated/config.toml", "/etc/rig-backup/config.toml", None, 0o600, True),
    ("generated/htpasswd", "/etc/rig-backup/htpasswd", None, 0o600, True),
]

GENERATED = {
    "generated/config.toml": '''# rig-backup on the repository host. Written once by rig/state-backup-hypervisor.py; edit freely: an install re-renders only offsite_path, offsite_status_file and synced_roots from /etc/rig.conf PROJECTS_MOUNT.
host = "%(host)s"
repository = "%(store)s/%(host)s"
password_file = "/etc/rig-backup/repos/%(host)s.key"
store_path = "%(store)s"
repos_dir = "/etc/rig-backup/repos"
rest_url = "%(rest)s"
htpasswd_file = "/etc/rig-backup/htpasswd"
offsite_path = "%(offsite)s"
# the upload record the sync host writes into that folder (`rig-backup offsite-watch`): without a fresh one the copy is not called off-site
offsite_status_file = "%(offsite)s/.sync-status.json"
# the copy never grows past this (an over-quota cloud account stops EVERY sync on its host): 4 GiB, today's copy is about 0.5 GB
offsite_budget_bytes = 4294967296
# every command on this host refuses to run, and the server to start, when this volume is not mounted
store_mount = "/mnt/backup"
synced_roots = ["%(mount)s"]
# this host's own rig-notify has no Telegram leg: the gateway's does (the pattern rig-backup-notify uses)
notify_via = ["pct", "exec", "104", "--"]
''' % {"host": HOST, "store": STORE, "rest": REST_URL_BASE, "offsite": OFFSITE, "mount": PROJECTS_MOUNT_DEFAULT},
    "generated/htpasswd": "",
}

OWNER_TEXT = """
================================================================================================================
OWNER ACTION - printed once. Nothing in this install generates, stores or sees your passphrase.

Every repository is opened by a random key this install made (and keeps in /etc/rig-backup/repos, root only).
That key lives on the host. To restore after losing the hosts you need a key that lives only with you.
Add your OWN passphrase as a second key in each repository, yourself, in a terminal, once every host is
enrolled (the repositories exist after `rig-backup enroll`):

    ssh -t root@192.168.1.152
    for h in hypervisor gateway devtools apphost; do restic -r /mnt/backup/restic/$h --password-file /etc/rig-backup/repos/$h.key key add --user owner; done

restic asks twice for the new passphrase at its own prompt (use the same one for all four). Type it only
there: not as an argument, not in an exported variable. Keep it in your password manager and on paper.
`rig-backup owner-key-command` prints this command again; `rig-backup check` reports every month which
repository still has no owner slot.
================================================================================================================
"""

AFTER = """
Installed. Now, in this order (each with its check):
  1. rig-backup run --dry-run                          lists every component's files and size; writes nothing
  2. systemctl list-timers 'rig-backup*'               rig-backup.timer 02:40, rig-backup-verify.timer monthly, rig-backup-store.timer 05:30
  3. enroll each guest (guests' own install scripts first), from this host, for example:
       rig-backup enroll --host gateway  --via "pct exec 104 --"
       rig-backup enroll --host devtools --via "pct exec 109 --"
       rig-backup enroll --host apphost  --via "qm guest exec 105 --pass-stdin 1 --"      (this host's root key is not authorized on 105: ssh fails; the exit status is read from the exec JSON)
     then re-run the guest's install script with --apply (it enables the timer once the key is there)
  4. first backup, by hand, per host:   rig-backup run          then   restic -r /mnt/backup/restic/hypervisor --password-file /etc/rig-backup/repos/hypervisor.key snapshots
  5. the owner's passphrase (printed above, once)
  6. first restore check, by hand, per host:   rig-backup verify
  7. the off-site copy: first `rig-backup offsite` (after rig/state-backup-apphost.py --apply has set up the MEGA sync and its watch on 105), then after an hour
       cat <PROJECTS_MOUNT>/.rig-backup-offsite/.sync-status.json     ("ok": true, free_bytes, every repository listed)
     then `rig-backup check`: it writes /var/lib/rig-backup/last-check.json (owner_slots_ok, offsite_ok), which the final vzdump step requires
Rollback:  python3 this.py --rollback --apply
"""


def _which(ctx, name):
    return shutil.which(name) is not None


def rest_done(ctx):
    path = "/usr/local/bin/rest-server"
    if not os.path.exists(path):
        return False
    return REST_VERSION in ctx.run([path, "--version"]).stdout


def rest_do(ctx):
    say("downloading %s" % REST_URL)
    with urllib.request.urlopen(REST_URL, timeout=120) as resp:
        blob = resp.read()
    got = hashlib.sha256(blob).hexdigest()
    if got != REST_SHA256:
        sys.exit("rest-server tarball sha256 is %s, not the pinned %s: NOT installed" % (got, REST_SHA256))
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        member = [m for m in tar.getmembers() if m.isfile() and m.name.endswith("/rest-server")][0]
        data = tar.extractfile(member).read()
    tmp = "/usr/local/bin/rest-server.tmp-" + SLUG
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.chmod(tmp, 0o755)
    os.replace(tmp, "/usr/local/bin/rest-server")


def rest_undo(ctx):
    ctx.run(["systemctl", "disable", "--now", "rig-rest-server"])
    if os.path.exists("/usr/local/bin/rest-server"):
        os.unlink("/usr/local/bin/rest-server")


def key_path(ctx):
    return ctx.path("/etc/rig-backup/repos/%s.key" % HOST)


def repo_done(ctx):
    return os.path.exists(key_path(ctx)) and os.path.exists(os.path.join(STORE, HOST, "config"))


def repo_do(ctx):
    if not os.path.ismount("/mnt/backup"):
        sys.exit("/mnt/backup is not a mount point: refusing to create the repositories on the root filesystem")
    os.makedirs(STORE, mode=0o700, exist_ok=True)               # only here, after the mount point is proven
    if not os.path.exists(key_path(ctx)):
        fd = os.open(key_path(ctx), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(secrets.token_hex(32) + "\n")
    done = ctx.run(["restic", "init", "-r", os.path.join(STORE, HOST), "--password-file", key_path(ctx)])
    if done.returncode != 0:
        sys.exit("restic init failed: %s" % done.stdout.strip()[-300:])


def projects_mount(ctx):
    """PROJECTS_MOUNT from this host's /etc/rig.conf (KEY=value lines, optional quotes), else the default: the one source of the mount."""
    try:
        with io.open(ctx.path("/etc/rig.conf"), encoding="utf-8") as fh:
            for line in fh:
                key, sep, val = line.strip().partition("=")
                val = val.strip().strip("\"'").rstrip("/")
                if sep and key.strip() == "PROJECTS_MOUNT" and val:
                    return val
    except OSError:
        pass
    return PROJECTS_MOUNT_DEFAULT


def rendered_paths(ctx):
    mount = projects_mount(ctx)
    off = mount + "/" + OFFSITE_DIR
    return {"offsite_path": '"%s"' % off, "offsite_status_file": '"%s/.sync-status.json"' % off, "synced_roots": '["%s"]' % mount}


def render_paths(text, want):
    """`text` with the value of each path key replaced; every other line (hand-set keys, comments) is kept byte for byte. A key that is not there is not added."""
    out = []
    for line in text.split("\n"):
        key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else ""
        out.append("%s = %s" % (key, want[key]) if key in want else line)
    return "\n".join(out)


def paths_done(ctx):
    real = ctx.path("/etc/rig-backup/config.toml")
    if not os.path.exists(real):
        return False                                      # the file is written first, then this step follows it
    text = read_text(real)
    return render_paths(text, rendered_paths(ctx)) == text


def paths_do(ctx):
    real = ctx.path("/etc/rig-backup/config.toml")
    write_file(real, render_paths(read_text(real), rendered_paths(ctx)), 0o600)


def timers_done(ctx):
    names = ["rig-backup.timer", "rig-backup-verify.timer", "rig-backup-store.timer"]
    return all(ctx.run(["systemctl", "is-enabled", n]).returncode == 0 for n in names)


def timers_do(ctx):
    systemd(ctx, ("systemctl", "enable", "--now", "rig-backup.timer", "rig-backup-verify.timer", "rig-backup-store.timer"))


def timers_undo(ctx):
    systemd(ctx, ("systemctl", "disable", "--now", "rig-backup.timer", "rig-backup-verify.timer", "rig-backup-store.timer", "rig-rest-server"))


def jobs(ctx):
    done = ctx.run(["pvesh", "get", "/cluster/backup", "--output-format", "json"])
    try:
        return {j["id"]: j for j in json.loads(done.stdout)}
    except (ValueError, KeyError):
        sys.exit("could not read /cluster/backup: %s" % done.stdout.strip()[-200:])


def weekly_done(ctx):
    return WEEKLY in jobs(ctx)


def weekly_do(ctx):
    argv = ["pvesh", "create", "/cluster/backup", "--id", WEEKLY, "--schedule", "sun 06:30", "--vmid", "104,109,105",
            "--storage", "backup", "--mode", "snapshot", "--compress", "zstd", "--prune-backups", "keep-last=1", "--enabled", "1",
            "--node", "serv1", "--script", "/usr/local/bin/rig-backup-notify", "--mailnotification", "failure",
            "--notification-mode", "notification-system", "--repeat-missed", "0",
            "--comment", "weekly full vzdump of the slow-to-rebuild guests (state backup B2); kept until the first restore check passes",
            "--exclude-path", "/var/lib/containerd", "--exclude-path", BASH_EVENTS]
    done = ctx.run(argv)
    if done.returncode != 0:
        sys.exit("pvesh create failed: %s" % done.stdout.strip()[-300:])


def weekly_undo(ctx):
    ctx.run(["pvesh", "delete", "/cluster/backup/" + WEEKLY])


def nightly_done(ctx):
    job = jobs(ctx).get(NIGHTLY)
    return job is None or BASH_EVENTS in (job.get("exclude-path") or [])


def nightly_do(ctx):
    job = jobs(ctx)[NIGHTLY]
    saved = ctx.path("/var/lib/rig-backup/%s.exclude-before.json" % NIGHTLY)
    with open(saved, "w") as fh:
        json.dump(job.get("exclude-path") or [], fh)
    argv = ["pvesh", "set", "/cluster/backup/" + NIGHTLY]
    for path in (job.get("exclude-path") or []) + [BASH_EVENTS]:
        argv += ["--exclude-path", path]
    done = ctx.run(argv)
    if done.returncode != 0:
        sys.exit("pvesh set failed: %s" % done.stdout.strip()[-300:])


def nightly_undo(ctx):
    saved = ctx.path("/var/lib/rig-backup/%s.exclude-before.json" % NIGHTLY)
    if os.path.exists(saved):
        argv = ["pvesh", "set", "/cluster/backup/" + NIGHTLY]
        for path in json.load(open(saved)):
            argv += ["--exclude-path", path]
        ctx.run(argv)


def repeat_done(ctx):
    job = jobs(ctx).get(NIGHTLY)
    return job is None or bool(job.get("repeat-missed"))


def repeat_do(ctx):
    done = ctx.run(["pvesh", "set", "/cluster/backup/" + NIGHTLY, "--repeat-missed", "1"])
    if done.returncode != 0:
        sys.exit("pvesh set failed: %s" % done.stdout.strip()[-300:])


def repeat_undo(ctx):
    ctx.run(["pvesh", "set", "/cluster/backup/" + NIGHTLY, "--repeat-missed", "0"])


def owner_done(ctx):
    return os.path.exists(ctx.path("/var/lib/rig-backup/owner-key-instruction-shown"))


def owner_do(ctx):
    say(OWNER_TEXT)
    with open(ctx.path("/var/lib/rig-backup/owner-key-instruction-shown"), "w") as fh:
        fh.write("shown\n")


STEPS = [
    {"label": "rest-server %s from the upstream release (sha256 pinned)" % REST_VERSION, "done": rest_done, "do": rest_do, "undo": rest_undo,
     "real_only": True},
    {"label": "this host's own repository and key (%s/%s)" % (STORE, HOST), "done": repo_done, "do": repo_do, "real_only": True},
    {"label": "the weekly vzdump job %s (104,109,105; keep-last=1; no bash_events)" % WEEKLY, "done": weekly_done, "do": weekly_do,
     "undo": weekly_undo, "real_only": True},
    {"label": "exclude bash_events from %s (14 GB of event logs)" % NIGHTLY, "done": nightly_done, "do": nightly_do, "undo": nightly_undo,
     "real_only": True},
    {"label": "run %s after boot when its slot fell in an outage (--repeat-missed 1)" % NIGHTLY, "done": repeat_done, "do": repeat_do,
     "undo": repeat_undo, "real_only": True},
    {"label": "enable rig-backup.timer, rig-backup-verify.timer, rig-backup-store.timer", "done": timers_done, "do": timers_do,
     "undo": timers_undo, "real_only": True, "needs_units": True},
    {"label": "the path keys of /etc/rig-backup/config.toml follow /etc/rig.conf PROJECTS_MOUNT (%s)" % ", ".join(PATH_KEYS), "done": paths_done, "do": paths_do},
    {"label": "print the owner's passphrase instruction (once)", "done": owner_done, "do": owner_do},
]

# ---- the files this installer writes, embedded (raw strings, each starting after the newline that follows the opening quotes)
CONTENT = {
    "devtools-stacks/host-scripts/rig-backup": r'''
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""rig-backup - back up the state a rig cannot rebuild, and nothing else. restic underneath, one repository per host.

The tool knows no host, guest id, project, table or path. Every rig component declares its own state in a
manifest, `/etc/rig-backup.d/<component>.toml`, which that component's install drops next to its units. A
host with only the gateway has only the gateway manifest. Design and the drills that corrected it:
docs/research/2026-10-05-backups-of-what-cannot-be-rebuilt.md, ...-backup-design-review.md, ...-rebuild-drill-*.md.

MANIFEST (TOML, schema 1; Python 3.11+ for tomllib)

    schema = 1
    component = "gateway"            # unique; becomes the restic tag
    description = "text"
    after = ["other-component"]      # restore order (names, not integers)
    volatile = true                  # optional: this component's size swings by design (live rooms). Its snapshots get the
                                     # tag `volatile`, which the repository host's prune guard does not size-test
    versions = [["/usr/bin/litellm", "--version"]]   # argv lists; their output is recorded in every snapshot

    [[path]]                         # a state directory: the WHOLE directory minus the exclusions
    path    = "/etc/litellm"         # absolute
    include = ["*.json"]             # optional narrowing (globs relative to path); empty = everything
    exclude = ["*.bak*", "cache"]    # always win. No slash: matches any path component; slash: anchored
    depth   = 1                      # optional: only files at most this deep
    class   = "state"                # state | secret (secret: restored 0600 whatever the source mode was)
    [path.live]                      # optional: `path` holds one child directory per object, and only the
    url = "http://127.0.0.1:8000/api/conversations/search?limit=100"     # children the URL lists as live
    items = "items"; id = "id"; status = "execution_status"     # are backed up (the rest is somebody's
    statuses = ["running", "paused"]; id_format = "hex"           # git history already)
    next_page = "next_page_id"; page_param = "page_id"

    [[ignore]]                       # state deliberately NOT kept, with the reason
    path = "/var/lib/docker"
    reason = "images, re-pulled"

    [[dump]]                         # written to the staging directory before the snapshot
    name = "litellm-db"              # kind postgres | sqlite | command
    kind = "postgres"                # postgres: database, via = "local" | "docker:<container>", user, owner,
    class = "state"                  #   format plain|custom, exclude_table_data = [], only_table = [],
                                     #   globals = true (roles: pg_dumpall --globals-only, no database)
                                     # sqlite: path (backup API, never a file copy)
                                     # command: argv (stdout is the dump)
    restore = "auto"                 # auto | manual (+ restore_note)

    [restore]
    stop = [["systemctl", "stop", "litellm"]]      # argv lists, run by `restore --in-place`
    before = [["/usr/local/bin/litellm-local-fixes"]]   # after the files, before the dumps
    start = [["systemctl", "start", "litellm"]]
    check = [["curl", "-fsS", "http://127.0.0.1:4000/health/readiness"]]
    verify_check = []                # run against the restored copy by `verify`
    note = ["text printed first by `restore`: steps only a person can do"]

COMMANDS
    run [--component C] [--dry-run] [--json]     the nightly backup of this host (every manifest)
    restore COMPONENT --target DIR | --in-place --yes [--snapshot ID]
    verify                                       the monthly restore check (scratch restore, dumps loaded, no undeclared files)
    receive-credentials                          reads a JSON credential bundle on stdin (written by `enroll`), writes the host's files
  on the host that stores the repositories:
    enroll --host NAME --via "ARGV PREFIX"       create NAME's repository and rest-server login, push the credentials into the guest
    forget                                       guarded `forget --group-by host,tags --keep-daily 2 --prune` on every repository. Each snapshot
                                                 carries the tag `def-<hash>` of the manifest definition it was taken under; the guard's
                                                 size baseline is the snapshots of the SAME definition, so editing a manifest needs no `accept`
    accept --repo NAME                           accept the newest snapshots of NAME as legitimately smaller (lifts a guard refusal)
    check                                        `restic check` on every repository (+ owner-passphrase slot, + the off-site copy and
                                                 its upload record); writes last-check.json (owner_slots_ok, offsite_ok)
    offsite                                      mirror every repository (ciphertext) to the off-site folder; refuses (critical
                                                 notice) a missing or emptied source, a copy over its budget, or too little cloud space
    owner-key-command                            print the one command the OWNER runs to add their own passphrase
  on the host that runs the cloud sync client for the off-site folder:
    offsite-watch                                is the folder a healthy sync, are its snapshots in the cloud, how much cloud space is
                                                 free? Writes .sync-status.json into the folder (no secret) for the store host to read.
                                                 Config: offsite_sync_local, offsite_sync_remote. Run by a timer, hourly.
  a repository no store host prunes (the projects' backup on an rclone storage): `keep_within = "14d"` makes `run` forget older snapshots
  itself after a clean run; `verify_days = 0` drops the restore-check deadline (default 40 days) for it
  store host config (besides repository settings): store_mount, offsite_path, offsite_status_file (the record above, as the store
  host sees the folder), offsite_budget_bytes (default 4 GiB), offsite_status_hours (3), upload_grace_hours (4)

Exit codes: 0 ok, 1 something failed (a critical notice was attempted), 2 usage or configuration.
Secrets: never printed, never in an environment block of a unit, never in argv. restic reads RESTIC_PASSWORD_FILE.
"""
import argparse
import base64
import datetime
import fnmatch
import hashlib
import json
import os
import re
import secrets as _secrets
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

try:
    import tomllib
except ImportError:                                  # Python < 3.11: stated in SETUP, fail loudly
    tomllib = None

SCHEMA = 1
CONFIG = os.environ.get("RIG_BACKUP_CONFIG", "/etc/rig-backup/config.toml")
RIG_CONF = "/etc/rig.conf"
CLASSES = ("state", "secret")
DUMP_KINDS = ("postgres", "sqlite", "command")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
SOURCE = "rig-backup"
DEFINITION_PREFIX = "def-"                           # every snapshot is tagged `def-<hash>` of the manifest definition it was taken under
VOLATILE_TAG = "volatile"                         # a manifest's `volatile = true`: the prune guard does not size-test its snapshots
OFFSITE_BUDGET = 4 << 30                             # bytes the off-site copy may hold: an over-quota cloud account stops EVERY sync on its host
OFFSITE_STATUS_HOURS = 3                             # how old the upload-status record may be before it proves nothing
STATUS_NAME = ".sync-status.json"                    # the upload record `offsite-watch` writes beside the copy
OFFSITE_SKIP_DAYS = 2                                # an off-site copy skipped for longer than this is a critical notice and fails `check`
UPLOAD_GRACE_HOURS = 4                              # a mirrored file may take this long to reach the cloud before it is a failure
# Folders a sync client leaves behind. A destination under any of them is on a synced path.
SYNC_MARKERS = (".megaignore", ".debris", ".stfolder", ".stignore", ".dropbox", ".dropbox.cache",
                ".owncloudsync.log", ".csync_journal.db")
NETWORK_FS = ("nfs", "nfs4", "9p", "cifs", "smb3", "smbfs", "fuse.rclone", "fuse.mega", "fuse.sshfs",
              "fuse.gdfs", "fuse.cloudmounter", "vboxsf")
# What a state-less OS directory looks like in the undeclared-state guard: operating-system housekeeping, not rig state.
OS_NOISE = ("apt", "dpkg", "systemd", "ucf", "private", "dhcp", "dhcpcd", "man-db", "logrotate", "docker", "containerd",
            "postgresql", "sgml-base", "xml-core", "vim", "wtmpdb", "misc", "pam", "shells.state", "grub", "libuuid",
            "lighttpd",      # a package's empty conf-enabled skeleton (no config of ours lives there)
            "rig-backup", "rig-backup.d",   # this tool's own keys and installed manifests, see SELF_RESTORE_NOTE
            "python", "cloud", "git", "sudo", "unattended-upgrades", "alternatives", "ssl", "ld.so.cache", "mailcap",
            "resolv.conf", "mtab", "machine-id", "hostname", "hosts", "passwd", "shadow", "group", "gshadow", "subuid",
            "subgid", "fstab", "ca-certificates", "ca-certificates.conf", "dbus", "nfs", "cron.d", "cron.daily", "default",
            "pve", "apparmor.d", "network", "netplan", "ssh", "init.d", "rc0.d", "rc1.d", "rc2.d", "rc3.d", "rc4.d",
            "rc5.d", "rc6.d", "rcS.d", "locale.gen", "environment", "timezone", "localtime", "adjtime", "motd", "shells",
            "postfix", "fonts", "xfonts", "xkb", "dictionaries-common", "ifupdown2", "lxc", "lxcfs", "chrony", "dkms")
# This tool's own /etc/rig-backup (the host's repository key and login, config.toml) and /etc/rig-backup.d (the manifests) are never in a
# snapshot: a key inside the repository it opens is useless on the day it is needed, and the manifests come from the install script.
# A rebuilt host gets both back with its install script, then `rig-backup enroll --host <name>` on the repository host (a new key).
SELF_RESTORE_NOTE = ("rig-backup's own key and config are not in the snapshot: re-run this host's rig/state-backup-<host>.py --apply, "
                     "then `rig-backup enroll --host <name>` on the repository host (the repository host's own key: owner-key).")


class Refusal(Exception):
    """A rule the tool enforces refuses to run (a synced destination, a bad manifest): loud, never a silent skip."""


# --------------------------------------------------------------------------- manifests

def parse_manifest(text, source="<manifest>"):
    if tomllib is None:
        raise Refusal("Python 3.11+ is required (tomllib)")
    try:
        m = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise Refusal("%s: not valid TOML: %s" % (source, exc))
    if m.get("schema") != SCHEMA:
        raise Refusal("%s: schema must be %d" % (source, SCHEMA))
    name = m.get("component")
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise Refusal("%s: component must match %s" % (source, NAME_RE.pattern))
    m.setdefault("description", "")
    m["volatile"] = bool(m.get("volatile", False))
    m["after"] = list(m.get("after") or [])
    m["paths"] = [_check_path(p, source) for p in m.pop("path", [])]
    m["ignores"] = [_check_ignore(i, source) for i in m.pop("ignore", [])]
    m["dumps"] = [_check_dump(d, source) for d in m.pop("dump", [])]
    m["versions"] = [list(v) for v in (m.get("versions") or [])]
    for v in m["versions"]:
        if not v or not all(isinstance(x, str) for x in v):
            raise Refusal("%s: each versions entry is a non-empty argv list of strings" % source)
    r = m.setdefault("restore", {})
    for key in ("stop", "before", "start", "check", "verify_check"):
        r[key] = [list(a) for a in (r.get(key) or [])]
    r["note"] = list(r.get("note") or [])
    m["_source"] = source
    return m


def _check_class(value, source):
    value = value or "state"
    if value not in CLASSES:
        raise Refusal("%s: class must be one of %s, not %r" % (source, "|".join(CLASSES), value))
    return value


def _check_path(p, source):
    path = p.get("path")
    if not isinstance(path, str) or not path.startswith("/"):
        raise Refusal("%s: [[path]] needs an absolute path, got %r" % (source, path))
    live = p.get("live")
    if live is not None:
        if not isinstance(live, dict) or not live.get("url") or not live.get("statuses"):
            raise Refusal("%s: [path.live] needs url and statuses" % source)
        live = dict(live)
        live.setdefault("items", "items")
        live.setdefault("id", "id")
        live.setdefault("status", "status")
        live.setdefault("id_format", "as-is")
        if live["id_format"] not in ("as-is", "hex"):
            raise Refusal("%s: live.id_format is as-is or hex" % source)
    return {"path": path.rstrip("/") or "/", "include": list(p.get("include") or []), "exclude": list(p.get("exclude") or []),
            "depth": p.get("depth"), "class": _check_class(p.get("class"), source), "live": live}


def _check_ignore(i, source):
    if not isinstance(i.get("path"), str) or not i["path"].startswith("/") or not i.get("reason"):
        raise Refusal("%s: [[ignore]] needs an absolute path and a reason" % source)
    return {"path": i["path"].rstrip("/") or "/", "reason": i["reason"]}


def _check_dump(d, source):
    name, kind = d.get("name"), d.get("kind")
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise Refusal("%s: [[dump]] name must match %s" % (source, NAME_RE.pattern))
    if kind not in DUMP_KINDS:
        raise Refusal("%s: dump %s: kind must be one of %s" % (source, name, "|".join(DUMP_KINDS)))
    d = dict(d)
    d["class"] = _check_class(d.get("class"), source)
    d.setdefault("restore", "auto")
    if kind == "sqlite" and not str(d.get("path", "")).startswith("/"):
        raise Refusal("%s: dump %s: sqlite needs an absolute path" % (source, name))
    if kind == "command" and not (isinstance(d.get("argv"), list) and d["argv"]):
        raise Refusal("%s: dump %s: command needs argv (a list, never a shell string)" % (source, name))
    if kind == "postgres":
        if not d.get("globals") and not d.get("database"):
            raise Refusal("%s: dump %s: postgres needs database (or globals = true)" % (source, name))
        via = d.get("via", "local")
        if via != "local" and not via.startswith("docker:"):
            raise Refusal("%s: dump %s: via is local or docker:<container>" % (source, name))
        if d.get("format", "plain") not in ("plain", "custom"):
            raise Refusal("%s: dump %s: format is plain or custom" % (source, name))
    return d


def load_manifests(directory):
    """Every *.toml in the directory (a host with only one component has one file), restore-ordered by `after`."""
    found = []
    try:
        names = sorted(n for n in os.listdir(directory) if n.endswith(".toml"))
    except OSError:
        return []
    for name in names:
        with open(os.path.join(directory, name), encoding="utf-8") as fh:
            m = parse_manifest(fh.read(), os.path.join(directory, name))
        if m.get("enabled", True) is False:
            continue
        found.append(m)
    seen = {}
    for m in found:
        if m["component"] in seen:
            raise Refusal("component %s is declared twice (%s, %s)" % (m["component"], seen[m["component"]], m["_source"]))
        seen[m["component"]] = m["_source"]
    return order_components(found)


def order_components(manifests):
    """Topological order on `after` (dependencies first); names a component does not have on this host are ignored."""
    by = {m["component"]: m for m in manifests}
    done, out, stack = set(), [], []

    def visit(name):
        if name in done:
            return
        if name in stack:
            raise Refusal("`after` cycle: %s" % " -> ".join(stack + [name]))
        stack.append(name)
        for dep in sorted(by[name]["after"]):
            if dep in by:
                visit(dep)
        stack.pop()
        done.add(name)
        out.append(by[name])

    for name in sorted(by):
        visit(name)
    return out


# --------------------------------------------------------------------------- selecting files

def _glob_regex(pattern):
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
            if pattern.startswith("/", i):          # `a/**/b` also matches `a/b`
                out[-1] = "(?:.*/)?"
                i += 1
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def glob_match(rel, pattern):
    """gitignore-like: a pattern with no slash matches any single path component (so `*.bak*` also drops a directory
    of that name, `cache` drops every `cache` directory); a pattern with a slash is anchored at the path root and
    also matches everything below a directory it names."""
    pattern = pattern.strip("/") if pattern.endswith("/") else pattern
    parts = rel.split("/")
    if "/" not in pattern:
        return any(fnmatch.fnmatchcase(p, pattern) for p in parts)
    rx = _glob_regex(pattern)
    return any(rx.match("/".join(parts[:n])) for n in range(1, len(parts) + 1))


def _could_match_inside(dir_rel, include):
    """Prune the walk: may an include pattern match something below this directory? A pattern with no slash or with a
    wildcard in its first segment could; a pattern naming a literal first directory only below that directory."""
    if not include:
        return True
    parts = dir_rel.split("/")
    for pat in include:
        if "/" not in pat:
            return True
        first = pat.split("/")[0]
        if any(ch in first for ch in "*?["):
            return True
        pat_parts = pat.split("/")
        k = min(len(parts), len(pat_parts))
        if all(fnmatch.fnmatchcase(parts[i], pat_parts[i]) for i in range(k)):
            return True
    return False


def live_ids(spec, fetch=None):
    """The ids a state source (the canvas/panel API) lists as live. A source that cannot be read raises Refusal: a
    backup that silently saved no conversations is worse than one that fails loudly."""
    fetch = fetch or _fetch_json
    ids, page, seen_pages = set(), None, 0
    while True:
        url = spec["url"]
        if page:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode({spec.get("page_param", "page_id"): page})
        try:
            body = fetch(url)
        except Exception as exc:
            raise Refusal("live source %s unreadable: %s" % (spec["url"].split("?")[0], exc))
        items = body.get(spec["items"]) if isinstance(body, dict) else body
        if not isinstance(items, list):
            raise Refusal("live source %s: no list under %r" % (spec["url"].split("?")[0], spec["items"]))
        for item in items:
            if str(item.get(spec["status"]) or "").lower() in [s.lower() for s in spec["statuses"]]:
                ids.add(_norm_id(item.get(spec["id"]), spec["id_format"]))
        page = body.get(spec["next_page"]) if isinstance(body, dict) and spec.get("next_page") else None
        seen_pages += 1
        if not page or seen_pages >= 200:
            break
    return ids


def _norm_id(value, fmt):
    value = str(value or "")
    return value.replace("-", "").lower() if fmt == "hex" else value


def _fetch_json(url):
    with urllib.request.urlopen(url, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def select_files(entry, live=None):
    """The absolute files of one [[path]] entry (symlinks included as themselves, never followed). `live` is the set
    of live child ids for an entry that has [path.live]. Returns (files, missing)."""
    root = entry["path"]
    if not os.path.lexists(root):
        return [], True
    if os.path.isfile(root) or os.path.islink(root):
        return [root], False
    include, exclude, depth = entry["include"], entry["exclude"], entry.get("depth")
    out = []
    for cur, dirs, files in os.walk(root, followlinks=False):
        rel_dir = os.path.relpath(cur, root).replace(os.sep, "/")
        rel_dir = "" if rel_dir == "." else rel_dir
        level = 0 if not rel_dir else rel_dir.count("/") + 1
        keep = []
        for d in sorted(dirs):
            rel = (rel_dir + "/" + d) if rel_dir else d
            if any(glob_match(rel, x) for x in exclude):
                continue
            if os.path.islink(os.path.join(cur, d)):          # a symlink to a directory is kept as the link
                if not include or any(glob_match(rel, x) for x in include):
                    out.append(os.path.join(cur, d))
                continue
            if depth is not None and level + 1 >= depth:      # its files would be deeper than `depth`
                continue
            if entry.get("live") and not rel_dir and _norm_id(d, entry["live"]["id_format"]) not in (live or set()):
                continue
            if not _could_match_inside(rel, include):
                continue
            keep.append(d)
        dirs[:] = keep
        if entry.get("live") and not rel_dir:
            continue                                 # loose files beside the children are not objects
        for f in sorted(files):
            rel = (rel_dir + "/" + f) if rel_dir else f
            if any(glob_match(rel, x) for x in exclude):
                continue
            if include and not any(glob_match(rel, x) for x in include):
                continue
            if depth is not None and level + 1 > depth:
                continue
            out.append(os.path.join(cur, f))
    return out, False


# --------------------------------------------------------------------------- the synced-folder refusal

def parse_mountinfo(text):
    """[(mount point, fstype)] from /proc/self/mountinfo text."""
    out = []
    for line in text.splitlines():
        left, sep, right = line.partition(" - ")
        if not sep:
            continue
        fields = left.split()
        if len(fields) < 5:
            continue
        mp = fields[4].replace("\\040", " ")
        out.append((mp, right.split()[0]))
    return out


def fs_type(path, mounts):
    best, kind = "", ""
    for mp, fstype in mounts:
        if (path == mp or path.startswith(mp.rstrip("/") + "/")) and len(mp) >= len(best):
            best, kind = mp, fstype
    return kind


def is_synced(path, synced_roots=(), mounts=(), exists=os.path.lexists):
    """Why this DESTINATION (a key, the staging directory, a verify or restore target) is, or may be, on a synced
    folder; "" when it is not. Three tests, none of which needs the mount to look like a sync mount (on the app host
    the sync root is plain ext4): a configured root, a sync marker in any parent directory, a network/fuse filesystem."""
    real = os.path.realpath(path)
    for root in synced_roots:
        root = os.path.realpath(root).rstrip("/") or "/"
        if real == root or real.startswith(root + "/"):
            return "under the synced root %s" % root
    cur = real
    while True:
        for marker in SYNC_MARKERS:
            if exists(os.path.join(cur, marker)):
                return "%s holds a sync marker (%s)" % (cur, marker)
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    kind = fs_type(real, mounts)
    if kind in NETWORK_FS:
        return "on a %s mount" % kind
    return ""


def refuse_synced(paths, synced_roots=(), mounts=None):
    """Raise Refusal for the first destination that is on a synced path. The repository itself is NOT checked: it is
    ciphertext, and the off-site copy of it goes to a synced folder on purpose."""
    if mounts is None:
        try:
            with open("/proc/self/mountinfo", encoding="utf-8") as fh:
                mounts = parse_mountinfo(fh.read())
        except OSError:
            mounts = []
    for label, path in paths:
        why = is_synced(path, synced_roots, mounts)
        if why:
            raise Refusal("%s %s is %s: refusing (a key or a staged dump must never sit where a sync client uploads it)"
                          % (label, path, why))


# --------------------------------------------------------------------------- dumps

def pg_prefix(dump):
    via = dump.get("via", "local")
    if via == "local":
        return ["runuser", "-u", dump.get("os_user", "postgres"), "--"]
    return ["docker", "exec", "-i", via.split(":", 1)[1]]


def _pg_user_args(dump):
    return ["-U", dump.get("user", "postgres")] if dump.get("via", "local") != "local" else []


def _pg_pattern(name):
    """pg_dump folds an unquoted pattern to lower case; `LiteLLM_SpendLogs` then matches nothing (measured: a 1.1 GB
    dump instead of 18 MB). Always quote."""
    return '"%s"' % name.replace('"', '""')


def dump_argv(dump):
    """(argv, extension) for a dump: the command whose stdout is the dump."""
    kind = dump["kind"]
    if kind == "command":
        return list(dump["argv"]), "txt"
    if kind == "postgres":
        pre = pg_prefix(dump)
        if dump.get("globals"):
            return pre + ["pg_dumpall"] + _pg_user_args(dump) + ["--globals-only"], "sql"
        fmt = dump.get("format", "plain")
        argv = pre + ["pg_dump"] + _pg_user_args(dump) + ["--format=" + ("custom" if fmt == "custom" else "plain")]
        for t in dump.get("exclude_table_data") or []:
            argv.append("--exclude-table-data=" + _pg_pattern(t))
        for t in dump.get("only_table") or []:
            argv += ["--table=" + _pg_pattern(t)]
        return argv + [dump["database"]], ("dump" if fmt == "custom" else "sql")
    return [], "sqlite"


def stage_dump(dump, outdir, run=subprocess.run):
    """Write one dump into the (0700) staging directory; returns the file. A failing dump raises Refusal, and the
    component then makes no snapshot (yesterday's stays)."""
    argv, ext = dump_argv(dump)
    dest = os.path.join(outdir, "%s.%s" % (dump["name"], ext))
    if dump["kind"] == "sqlite":
        src = None
        try:                                    # a missing file is mode=ro's OperationalError: this component fails, the run goes on
            src = sqlite3.connect("file:%s?mode=ro" % urllib.parse.quote(dump["path"]), uri=True, timeout=30)
            dst = sqlite3.connect(dest)
            try:
                src.backup(dst)
            finally:
                dst.close()
        except sqlite3.Error as exc:
            raise Refusal("dump %s: sqlite backup of %s failed: %s" % (dump["name"], dump["path"], exc))
        finally:
            if src is not None:
                src.close()
        os.chmod(dest, 0o600)
        return dest
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            got = run(argv, stdout=fh, stderr=subprocess.PIPE, timeout=int(dump.get("timeout", 900)))
    except (OSError, subprocess.SubprocessError) as exc:
        raise Refusal("dump %s: %s did not run: %s" % (dump["name"], argv[0], exc))
    if got.returncode != 0:
        err = (got.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
        raise Refusal("dump %s: %s exited %d: %s" % (dump["name"], argv[0], got.returncode, err[0][:200]))
    if os.path.getsize(dest) == 0:
        raise Refusal("dump %s is empty" % dump["name"])
    return dest


def record_versions(manifest, outdir, run=subprocess.run):
    """What a reinstall must match (a LiteLLM release, a package set): written beside the dumps."""
    if not manifest["versions"]:
        return None
    dest = os.path.join(outdir, "versions.txt")
    lines = []
    for argv in manifest["versions"]:
        try:
            got = run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
            text = (got.stdout or b"").decode("utf-8", "replace").strip()
            lines.append("$ %s\n%s\n" % (" ".join(argv), text))
        except (OSError, subprocess.SubprocessError) as exc:
            lines.append("$ %s\n(failed: %s)\n" % (" ".join(argv), exc))
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
    return dest


# --------------------------------------------------------------------------- config, restic

def read_toml(path):
    if tomllib is None:
        raise Refusal("Python 3.11+ is required (tomllib)")
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def rig_conf_value(name, conf=RIG_CONF):
    try:
        with open(conf, encoding="utf-8") as fh:
            for line in fh:
                line = line.split("#", 1)[0].strip()
                if line.startswith(name + "="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def rig_conf_roots():
    """The synced roots the rig's own settings file names."""
    return [r for name in ("PROJECTS_ROOT", "SYNCED_ROOTS") for r in rig_conf_value(name).split(":") if r]


def load_config(path=CONFIG):
    try:
        cfg = read_toml(path)
    except OSError:
        raise Refusal("no %s: run the install script for this host, then `enroll` on the store host" % path)
    cfg.setdefault("manifests", "/etc/rig-backup.d")
    cfg.setdefault("state_dir", "/var/lib/rig-backup")
    cfg.setdefault("staging", os.path.join(cfg["state_dir"], "staging"))
    cfg.setdefault("password_file", "/etc/rig-backup/key")
    cfg.setdefault("synced_roots", [])
    cfg["synced_roots_all"] = list(cfg["synced_roots"]) + rig_conf_roots()
    return cfg


def restic_env(cfg, repo=None, password_file=None, rest_auth=True):
    env = dict(os.environ)
    env["RESTIC_REPOSITORY"] = repo or cfg["repository"]
    env["RESTIC_PASSWORD_FILE"] = password_file or cfg["password_file"]
    env["RESTIC_CACHE_DIR"] = os.path.join(cfg["state_dir"], "cache")
    env["RESTIC_PROGRESS_FPS"] = "0.05"
    env.pop("RESTIC_PASSWORD", None)
    auth = cfg.get("rest_auth_file")
    if rest_auth and auth and os.path.exists(auth):
        with open(auth, encoding="utf-8") as fh:
            user, _, password = fh.read().strip().partition(":")
        env["RESTIC_REST_USERNAME"], env["RESTIC_REST_PASSWORD"] = user, password
    return env


def restic(cfg, args, env=None, check=True, run=subprocess.run):
    got = run([cfg.get("restic", "restic")] + args, env=env or restic_env(cfg), stdout=subprocess.PIPE,
              stderr=subprocess.PIPE)
    if check and got.returncode not in (0, 3):
        err = (got.stderr or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or [""]
        raise Refusal("restic %s exited %d: %s" % (args[0], got.returncode, err[0][:200]))
    return got


def parse_backup_summary(stdout):
    """The `summary` line of `restic backup --json`."""
    last = {}
    for line in (stdout or b"").decode("utf-8", "replace").splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("message_type") == "summary":
            last = obj
    return last


# --------------------------------------------------------------------------- notices

def notify(cfg, text, kind, run=subprocess.run):
    """A critical notice (ignores a muted category and quiet hours; one per `kind` per hour). The text carries names
    and sizes, never a key, token or chat id. `notify_via` (config) is an argv prefix for a host whose own rig-notify
    has no Telegram leg (the hypervisor reaches the gateway's through `pct exec`)."""
    argv = list(cfg.get("notify_via") or []) + [cfg.get("rig_notify", "/usr/local/bin/rig-notify"), "--severity", "critical",
            "--source", SOURCE, "--category", "infra", "--kind", kind, text]
    try:
        return run(["timeout", "60"] + argv).returncode
    except OSError:
        return 127


# --------------------------------------------------------------------------- the nightly run

def build_plan(manifests, live_fetch=None, seen=None):
    """Per component: files, dumps, warnings, errors and `vanished`. Pure of side effects except reading the tree and the live source.

    A declared path that existed on an earlier run and is gone now (`seen`) is `vanished`, not an error: the rest of the component is
    still backed up (one removed stack must not stop the git mirrors from being copied), and the run ends critical, naming the path and
    the manifest to edit, every night until the definition is corrected. A path never seen is a warning (first run)."""
    plan = []
    seen = seen or {}
    for m in manifests:
        entry = {"component": m["component"], "files": [], "secret": set(), "warnings": [], "errors": [], "vanished": [], "manifest": m}
        for p in m["paths"]:
            live = None
            if p["live"]:
                try:
                    live = live_ids(p["live"], live_fetch)
                except Refusal as exc:
                    entry["errors"].append(str(exc))
                    continue
            files, missing = select_files(p, live)
            if missing:
                msg = "%s: declared path %s does not exist" % (m["component"], p["path"])
                if p["path"] in seen.get(m["component"], []):
                    entry["vanished"].append(p["path"])
                    entry["warnings"].append(msg + " (it existed on an earlier run)")
                else:
                    entry["warnings"].append(msg + " (first run)")
                continue
            entry["files"] += files
            if p["class"] == "secret":
                entry["secret"].update(files)
        plan.append(entry)
    return plan


def vanished_notice(host, entry):
    """The sentence for a component whose declared path is gone: what was still backed up, and the exact edit that ends the
    notice (the manifest file on this host and the block in it), for a path removed on purpose."""
    m = entry["manifest"]
    paths = ", ".join(entry["vanished"])
    return ("backup of %s on %s is INCOMPLETE: declared path %s does not exist (it existed on an earlier run); %s. "
            "If it was removed on purpose, delete its [[path]] block from %s on %s (and from the rig repository's copy of that manifest); "
            "if not, restore it" % (m["component"], host, paths,
                                    "the rest of the component was backed up" if entry["files"] else "nothing else of the component was left to back up",
                                    m.get("_source", "its manifest"), host))


def plan_bytes(entry):
    total = 0
    for f in entry["files"]:
        try:
            total += os.lstat(f).st_size
        except OSError:
            pass
    return total


def stage_component(cfg, entry, run=subprocess.run):
    """Dumps and the versions record, into <staging>/<component>/. Returns the staged files (all secret-treated: a dump
    of class state is still only ever in a 0700 directory)."""
    m = entry["manifest"]
    outdir = os.path.join(cfg["staging"], m["component"])
    shutil.rmtree(outdir, ignore_errors=True)
    os.makedirs(outdir, mode=0o700)
    staged = []
    for d in m["dumps"]:
        f = stage_dump(d, outdir, run)
        staged.append(f)
        if d["class"] == "secret":
            entry["secret"].add(f)
    v = record_versions(m, outdir, run)
    if v:
        staged.append(v)
    return staged


def backup_component(cfg, entry, run=subprocess.run):
    m = entry["manifest"]
    staged = stage_component(cfg, entry, run)
    files = entry["files"] + staged
    if not files:
        raise Refusal("%s: nothing to back up" % m["component"])
    listing = os.path.join(cfg["state_dir"], "files-%s.txt" % m["component"])
    fd = os.open(listing, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(files) + "\n")
    t0 = time.time()
    tags = ["--tag", m["component"], "--tag", definition_tag(m)] + (["--tag", VOLATILE_TAG] if m["volatile"] else [])
    got = restic(cfg, ["backup", "--json", "--files-from-verbatim", listing, "--host", cfg["host"]] + tags, run=run)
    summary = parse_backup_summary(got.stdout)
    return {"component": m["component"], "files": len(files), "snapshot": summary.get("snapshot_id", ""),
            "bytes": summary.get("total_bytes_processed", 0), "added": summary.get("data_added", 0),
            "seconds": round(time.time() - t0, 1), "partial": got.returncode == 3}


_CREDENTIAL_NAME = re.compile(r"(^\.env(\..*)?$|key|token|secret|passw|session|\.pem$)", re.I)
_NOT_A_CREDENTIAL = re.compile(r"(\.example\b|\.pub$|\.crt$)", re.I)


def loose_secrets(files):
    """Of the secret-class files, the ones whose name says credential and whose mode lets any local user in: a list of
    (path, mode). A restore makes every secret file 0600 (apply_modes), so the live sources are what this watches."""
    out = []
    for f in sorted(set(files)):
        name = os.path.basename(f)
        if not _CREDENTIAL_NAME.search(name) or _NOT_A_CREDENTIAL.search(name):
            continue
        try:
            st = os.lstat(f)
        except OSError:
            continue
        if stat.S_ISREG(st.st_mode) and st.st_mode & 0o007:
            out.append((f, stat.S_IMODE(st.st_mode)))
    return out


def loose_listing(loose, limit=8):
    """"<component>: <path> <mode>, ..." for (component, path, mode) triples: the component is the manifest that declares the file as a
    secret, i.e. whose owner knows what writes and reads it."""
    return ", ".join("%s: %s %o" % item for item in loose[:limit]) + (" ..." if len(loose) > limit else "")


def cmd_run(args):
    cfg = load_config()
    refuse_synced([("key file", cfg["password_file"]), ("staging directory", cfg["staging"]),
                   ("state directory", cfg["state_dir"])], cfg["synced_roots_all"])
    manifests = load_manifests(cfg["manifests"])
    if args.component:
        manifests = [m for m in manifests if m["component"] == args.component]
        if not manifests:
            print("rig-backup: no component %s on this host" % args.component, file=sys.stderr)
            return 2
    seen_path = os.path.join(cfg["state_dir"], "seen.json")
    seen = _read_json(seen_path)
    plan = build_plan(manifests, seen=seen)
    if args.dry_run:
        return _print_plan(plan, args.json)
    os.makedirs(cfg["staging"], mode=0o700, exist_ok=True)
    results, failures, incomplete = [], [], []
    for entry in plan:
        name = entry["component"]
        for w in entry["warnings"]:
            print("rig-backup: warning: " + w, file=sys.stderr)
        if entry["errors"]:
            failures.append((name, "; ".join(entry["errors"])))
            continue
        try:
            results.append(backup_component(cfg, entry))
        except Exception as exc:                         # one component's surprise never stops the others or the run record
            failures.append((name, str(exc) if isinstance(exc, (Refusal, OSError)) else "%s: %s" % (type(exc).__name__, exc)))
        finally:
            shutil.rmtree(os.path.join(cfg["staging"], name), ignore_errors=True)
        if entry["vanished"]:
            incomplete.append(entry)
        # a vanished path stays in the record: the notice comes every night until the manifest is corrected, not once
        seen[name] = [p["path"] for p in entry["manifest"]["paths"] if os.path.lexists(p["path"]) or p["path"] in entry["vanished"]]
    _write_json(seen_path, seen)
    for r in results:
        print("rig-backup: %s: snapshot %s, %d files, %.1f MB read, %.2f MB added, %.0fs%s" % (
            r["component"], r["snapshot"][:8], r["files"], r["bytes"] / 1e6, r["added"] / 1e6, r["seconds"],
            " (some files vanished or were unreadable)" if r["partial"] else ""))
    _write_json(os.path.join(cfg["state_dir"], "last-run.json"),
                {"host": cfg["host"], "at": int(time.time()), "ok": [r["component"] for r in results],
                 "failed": [n for n, _ in failures], "incomplete": [e["component"] for e in incomplete], "results": results})
    loose = [(e["component"], f, mode) for e in plan for f, mode in loose_secrets(e["secret"])]
    if loose:
        listing = loose_listing(loose)
        print("rig-backup: warning: secret files readable by any local user: " + listing, file=sys.stderr)
        notify(cfg, "%s: %d secret file(s) readable by any local user: %s; `chmod 600` them" % (cfg["host"], len(loose), listing[:300]),
               "secret-modes:" + cfg["host"])
    late = verify_overdue(cfg["state_dir"], days=int(cfg.get("verify_days", 40))) if int(cfg.get("verify_days", 40)) > 0 else ""
    if late:
        notify(cfg, "%s: %s" % (cfg["host"], late), "backup-verify-overdue:" + cfg["host"])
    if cfg.get("keep_within") and not failures:
        # A repository this host owns alone (the projects' backup on an rclone storage, rigcore projbackup): no store host prunes it, so the
        # run forgets what is older than `keep_within` itself, keeping each component's newest snapshot whatever its age.
        got = restic(cfg, ["forget", "--group-by", "host,tags", "--keep-within", str(cfg["keep_within"]), "--keep-last", "1", "--prune"], check=False)
        if got.returncode != 0:
            failures.append(("forget", (got.stderr or b"").decode("utf-8", "replace").strip()[-200:]))
    for name, why in failures:
        print("rig-backup: %s FAILED: %s" % (name, why), file=sys.stderr)
        notify(cfg, "backup of %s on %s failed: %s" % (name, cfg["host"], why[:300]), "backup:%s:%s" % (cfg["host"], name))
    for entry in incomplete:
        text = vanished_notice(cfg["host"], entry)
        print("rig-backup: %s" % text, file=sys.stderr)
        notify(cfg, text[:500], "backup-incomplete:%s:%s" % (cfg["host"], entry["component"]))
    return 1 if failures or incomplete else 0


def verify_overdue(state_dir, now=None, days=40):
    """"" or the sentence for a critical notice: no restore check has passed or even run for `days` days (counted from
    the last verify, or from this host's first backup when it has never had one). A backup nobody ever restores is a guess."""
    now = now or time.time()
    last = _read_json(os.path.join(state_dir, "last-verify.json")).get("at")
    first_path = os.path.join(state_dir, "first-run.json")
    first = _read_json(first_path).get("at")
    if first is None:
        _write_json(first_path, {"at": int(now)})
        first = now
    since = last if last else first
    if now - since > days * 86400:
        return "no restore check has run for %d days (rig-backup verify)" % ((now - since) // 86400)
    return ""


def _print_plan(plan, as_json):
    rows = []
    for e in plan:
        rows.append({"component": e["component"], "files": len(e["files"]), "bytes": plan_bytes(e),
                     "secret_files": len(e["secret"]), "dumps": [d["name"] for d in e["manifest"]["dumps"]],
                     "warnings": e["warnings"], "errors": e["errors"],
                     "ignored": [i["path"] + " (" + i["reason"] + ")" for i in e["manifest"]["ignores"]]})
    if as_json:
        print(json.dumps(rows, indent=1))
    else:
        for r in rows:
            print("%-14s %6d files %10.2f MB (+dumps: %s) secret files %d" % (r["component"], r["files"], r["bytes"] / 1e6,
                  ", ".join(r["dumps"]) or "none", r["secret_files"]))
            for w in r["warnings"] + ["ERROR " + x for x in r["errors"]]:
                print("    " + w)
    return 1 if any(r["errors"] or e["vanished"] for r, e in zip(rows, plan)) else 0


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _write_json(path, obj, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1)
    os.chmod(tmp, mode)                              # whatever the umask: 0644 must stay 0644, 0600 must not widen
    os.replace(tmp, path)


# --------------------------------------------------------------------------- prune guard (store host)

def snap_size(snap):
    """(bytes, files) a snapshot read, from restic's own summary; (None, None) when it has none."""
    s = snap.get("summary") or {}
    if "total_bytes_processed" not in s:
        return None, None
    return int(s["total_bytes_processed"]), int(s.get("total_files_processed", 0))


def guard_group(snaps, accepted=(), ratio=0.5):
    """May `forget` run on this group (one host + tag set)? Refuse when the newest snapshot is empty or under `ratio`
    of the LARGEST snapshot the group still holds. Comparing against the largest, not the previous one, is what stops
    a compromised guest from appending two empty snapshots: after the second, "previous" is also empty.

    A snapshot carries the tag `def-<hash>` of the manifest's path and dump definition it was taken under. When the newest one is
    under a different definition than older ones, only the snapshots under ITS definition form the baseline: a deliberate change of
    what is backed up (a directory dropped from the manifest) is not a loss. The first snapshot under a new definition is judged
    only for being empty; `definition_change` says so for the notice. (A guest holding its repository key can forge the tag, as it can
    write any snapshot: the notice and the two-night wait before `retired_ids` removes the old ones are what make that visible.)"""
    if len(snaps) < 2:
        return True, ""
    ordered = sorted(snaps, key=_snap_epoch)
    newest = ordered[-1]
    if newest.get("id") in accepted or newest.get("short_id") in accepted:
        return True, ""
    nb, nf = snap_size(newest)
    older = ordered[:-1]
    definition = snap_definition(newest)
    if definition:
        older = [s for s in older if snap_definition(s) == definition]
    sizes = [snap_size(s) for s in older]
    if nb is None or any(b is None for b, _ in sizes):
        return False, "a snapshot has no size summary; cannot judge"
    if nf == 0 or nb == 0:
        return False, "the newest snapshot %s is empty" % newest.get("short_id", "?")
    if not sizes:
        return True, ""
    biggest_b = max(b for b, _ in sizes)
    biggest_f = max(f for _, f in sizes)
    if biggest_b and nb < ratio * biggest_b:
        return False, "the newest snapshot %s is %d%% of the largest kept (%d bytes against %d)" % (
            newest.get("short_id", "?"), 100 * nb // biggest_b, nb, biggest_b)
    if biggest_f and nf < ratio * biggest_f:
        return False, "the newest snapshot %s has %d files, the largest kept has %d" % (newest.get("short_id", "?"), nf, biggest_f)
    return True, ""


def definition_tag(manifest):
    """`def-<8 hex>`: a hash of what the manifest says to back up (its paths with their include/exclude/class and its dumps), not of the
    live files. Editing the definition changes it; a path vanishing or a file changing does not."""
    body = json.dumps({"paths": manifest["paths"], "dumps": manifest["dumps"]}, sort_keys=True, default=str)
    return DEFINITION_PREFIX + hashlib.sha256(body.encode("utf-8")).hexdigest()[:8]


def snap_definition(snap):
    """The definition tag of a snapshot, "" for one taken before the tool wrote them."""
    for t in snap.get("tags") or []:
        if t.startswith(DEFINITION_PREFIX):
            return t
    return ""


def group_snapshots(snaps):
    """(host, component tags) -> snapshots. The definition tag is not part of the key: a component is one group across definitions."""
    groups = {}
    for s in snaps:
        key = (s.get("hostname", ""), tuple(sorted(t for t in (s.get("tags") or []) if not t.startswith(DEFINITION_PREFIX))))
        groups.setdefault(key, []).append(s)
    return groups


def definition_change(group, ratio=0.5):
    """"" or a sentence: the newest snapshot of this group is under a different definition than older ones AND is under `ratio` of the
    largest of them, i.e. the guard passes it only because the definition changed. For the notice that makes such a pass visible."""
    ordered = sorted(group, key=_snap_epoch)
    newest = ordered[-1]
    definition = snap_definition(newest)
    other = [s for s in ordered[:-1] if snap_definition(s) != definition]
    if not definition or not other or any(snap_definition(s) == definition for s in ordered[:-1]):
        return ""
    nb, _ = snap_size(newest)
    sizes = [b for b, _f in (snap_size(s) for s in other) if b is not None]
    if nb is None or not sizes or nb >= ratio * max(sizes):
        return ""
    return "%s is %d%% of the largest earlier snapshot, accepted because its definition changed (%s)" % (
        newest.get("short_id", "?"), 100 * nb // max(sizes), definition)


def retired_ids(group):
    """The snapshots of a group taken under an OLDER definition, once the newest definition has two snapshots of its own (so the
    baseline exists and a new definition has been seen on two nights). `forget --group-by host,tags` would keep two of them for ever:
    the definition tag makes them a group of their own."""
    ordered = sorted(group, key=_snap_epoch)
    definition = snap_definition(ordered[-1])
    if not definition or sum(1 for s in ordered if snap_definition(s) == definition) < 2:
        return []
    return [s["id"] for s in ordered if snap_definition(s) != definition and s.get("id")]


def stale_groups(snaps, now=None, hours=36):
    """Sentences for every (host, component) whose newest snapshot is older than `hours`: a guest whose timer silently
    stopped, or a component that fails every night."""
    now = now or time.time()
    out = []
    for (host, tags), group in sorted(group_snapshots(snaps).items()):
        newest = max(_snap_epoch(s) for s in group)
        if now - newest > hours * 3600:
            out.append("%s %s newest is %d h old" % (host, "+".join(tags), (now - newest) // 3600))
    return out


def _snap_epoch(snap):
    try:
        return datetime.datetime.fromisoformat(snap["time"]).timestamp()
    except (KeyError, ValueError):
        return 0.0


def repo_dirs(cfg):
    """[(name, path, key file)] of the repositories this store host holds."""
    out = []
    keys = cfg.get("repos_dir", "/etc/rig-backup/repos")
    try:
        for fn in sorted(os.listdir(keys)):
            if fn.endswith(".key"):
                name = fn[:-4]
                out.append((name, os.path.join(cfg["store_path"], name), os.path.join(keys, fn)))
    except OSError:
        pass
    return out


def _store_env(cfg, path, keyfile):
    env = restic_env(cfg, repo=path, password_file=keyfile, rest_auth=False)
    return env


def store_ready(cfg):
    """Raise Refusal unless the repository store is where it should be. `store_mount` (config) names the volume the store lives on: a
    store directory made on the root filesystem because that volume was not mounted would silently hold (and later mirror) nothing."""
    mount = cfg.get("store_mount")
    if mount and not os.path.ismount(mount):
        raise Refusal("%s is not a mount point: the repository store is not there (is the volume mounted?)" % mount)
    if not os.path.isdir(cfg["store_path"]):
        raise Refusal("the repository store %s does not exist" % cfg["store_path"])


def cmd_forget(args):
    cfg = load_config()
    store_ready(cfg)
    accepted = _read_json(os.path.join(cfg["state_dir"], "guard-accepted.json"))
    bad = 0
    for name, path, keyfile in repo_dirs(cfg):
        env = _store_env(cfg, path, keyfile)
        try:
            snaps = json.loads(restic(cfg, ["snapshots", "--json"], env=env).stdout or b"[]")
        except (Refusal, ValueError) as exc:
            bad += 1
            notify(cfg, "prune of %s skipped: cannot list its snapshots: %s" % (name, exc), "backup-prune:" + name)
            continue
        old = stale_groups(snaps)
        if old:
            bad += 1
            notify(cfg, "no fresh backup in repository %s: %s" % (name, "; ".join(old)[:300]), "backup-stale:" + name)
        problems, retire = [], []
        for (host, tags), group in sorted(group_snapshots(snaps).items()):
            retire += retired_ids(group)
            if VOLATILE_TAG in tags:                  # its size swings by design; every other test still applies to the repository
                continue
            ok, why = guard_group(group, accepted.get(name, []))
            if not ok:
                problems.append("%s %s: %s" % (host, "+".join(tags), why))
            else:
                changed = definition_change(group)
                if changed:                           # the guard let a big shrink through on the strength of a tag the guest wrote: say so
                    print("rig-backup: %s %s: %s" % (host, "+".join(tags), changed))
                    notify(cfg, "repository %s, %s %s: %s. Expected after a manifest in /etc/rig-backup.d on that host was edited; if nobody "
                           "edited it, look at that host before the older snapshots are retired (in two nights)"
                           % (name, host, "+".join(tags), changed), "backup-definition:%s:%s" % (name, "+".join(tags)))
        if problems:
            bad += 1
            notify(cfg, "prune of repository %s REFUSED, snapshots kept: %s. If the drop is real, run `rig-backup accept --repo %s`."
                   % (name, "; ".join(problems)[:400], name), "backup-guard:" + name)
            continue
        try:
            if retire:                                # snapshots under a superseded definition: the grouped rule below would keep two for ever
                restic(cfg, ["forget"] + sorted(retire), env=env)
            restic(cfg, ["forget", "--group-by", "host,tags", "--keep-daily", "2", "--prune"], env=env)
            print("rig-backup: pruned %s" % name)
        except Refusal as exc:
            bad += 1
            notify(cfg, "prune of %s failed: %s" % (name, exc), "backup-prune:" + name)
    return 1 if bad else 0


def cmd_accept(args):
    cfg = load_config()
    for name, path, keyfile in repo_dirs(cfg):
        if name != args.repo:
            continue
        snaps = json.loads(restic(cfg, ["snapshots", "--json"], env=_store_env(cfg, path, keyfile)).stdout or b"[]")
        ids = []
        for group in group_snapshots(snaps).values():
            newest = sorted(group, key=_snap_epoch)[-1]
            ids += [newest.get("id"), newest.get("short_id")]
        book = _read_json(os.path.join(cfg["state_dir"], "guard-accepted.json"))
        book[name] = sorted(set(book.get(name, []) + ids))
        _write_json(os.path.join(cfg["state_dir"], "guard-accepted.json"), book)
        print("rig-backup: accepted the newest snapshots of %s as legitimately smaller" % name)
        return 0
    print("rig-backup: no repository %s here" % args.repo, file=sys.stderr)
    return 2


# --------------------------------------------------------------------------- store host: check, offsite, enroll

def key_slots(cfg, env):
    got = restic(cfg, ["key", "list"], env=env, check=False)
    return len([l for l in (got.stdout or b"").decode("utf-8", "replace").splitlines()
                if re.match(r"^\*?\s*[0-9a-f]{8}\b", l.strip())])


def tree_bytes(path):
    total = 0
    for cur, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(cur, f)).st_size
            except OSError:
                pass
    return total


def upload_findings(cfg, names, now=None):
    """Sentences for everything that stops the off-site copy from being proven in the cloud; [] when it is. The proof is the record the sync
    host's `offsite-watch` writes into the copy's folder (the sync client lives there, nowhere else can see the cloud): fresh, sync healthy,
    and every repository's snapshots uploaded."""
    now = now or time.time()
    path = cfg.get("offsite_status_file")
    if not path:
        return ["no offsite_status_file in the config: nothing proves the copy reaches the cloud"]
    st = _read_json(path)
    if not st:
        return ["no upload record at %s (is `offsite-watch` running on the sync host?)" % path]
    age = (now - float(st.get("at") or 0)) / 3600
    if age > float(cfg.get("offsite_status_hours", OFFSITE_STATUS_HOURS)):
        return ["the upload record is %d h old (the watch on the sync host stopped)" % age]
    out = list(st.get("problems") or [])
    out += ["%s: not in the upload record" % n for n in names if n not in (st.get("repos") or {})]
    return out


def offsite_findings(cfg, names, now=None):
    """Everything that keeps the off-site copy from being a real second copy that reached the cloud; [] when nothing does."""
    off = cfg.get("offsite_path")
    if not off:
        return ["no off-site copy is configured"]
    out = ["%s: no copy in %s yet" % (n, off) for n in names if not os.path.isdir(os.path.join(off, n))]
    out += upload_findings(cfg, names, now)
    used, budget = tree_bytes(off), int(cfg.get("offsite_budget_bytes", OFFSITE_BUDGET))
    if used > 0.8 * budget:
        out.append("the copy holds %d MB, over 80%% of its %d MB budget" % (used >> 20, budget >> 20))
    return out


def cmd_check(args):
    cfg = load_config()
    store_ready(cfg)
    bad, owner_ok, names = [], True, []
    subset = "%d/10" % (datetime.date.today().month % 10 + 1)    # another tenth each month: the whole repository about yearly
    for name, path, keyfile in repo_dirs(cfg):
        names.append(name)
        env = _store_env(cfg, path, keyfile)
        got = restic(cfg, ["check", "--read-data-subset=" + subset], env=env, check=False)
        if got.returncode != 0:
            bad.append("%s: restic check exited %d" % (name, got.returncode))
        if key_slots(cfg, env) < 2:
            owner_ok = False
            bad.append("%s: no owner passphrase slot yet (run `rig-backup owner-key-command`)" % name)
        off = cfg.get("offsite_path")
        if off and os.path.isdir(os.path.join(off, name)):
            got = restic(cfg, ["check"], env=_store_env(cfg, os.path.join(off, name), keyfile), check=False)
            if got.returncode != 0:
                bad.append("%s: the off-site copy fails restic check" % name)
    off_problems = offsite_findings(cfg, names)
    if cfg.get("offsite_path"):                 # a rig that configured no off-site copy is told so in the record, not failed for it
        bad += ["off-site: " + p for p in off_problems]
        skipped = offsite_skip_problem(cfg)
        if skipped:
            bad.append("off-site: " + skipped)
            off_problems.append(skipped)
    _write_json(os.path.join(cfg["state_dir"], "last-check.json"),
                {"host": cfg["host"], "date": datetime.date.today().isoformat(), "at": int(time.time()), "ok": not bad,
                 "owner_slots_ok": owner_ok, "offsite_ok": not off_problems, "problems": bad + (off_problems if not cfg.get("offsite_path") else [])})
    for line in bad:
        print("rig-backup: " + line, file=sys.stderr)
    if bad:
        notify(cfg, "backup repository check: " + "; ".join(bad)[:500], "backup-check")
    return 1 if bad else 0


def offsite_room(cfg, total, now=None):
    """"" when the cloud account has room for the copy to grow, else the sentence for a critical notice. An over-quota account stops EVERY
    sync on its host, so with no fresh record of the free space the copy is skipped, not hoped for."""
    if not cfg.get("offsite_status_file"):
        return ""
    now = now or time.time()
    st = _read_json(cfg["offsite_status_file"])
    age = (now - float(st.get("at") or 0)) / 3600
    if not st and not os.path.isfile(cfg["offsite_status_file"]):
        # no record at all, not an old one. The usual cause is a config pointing at a folder that is no longer the sync host's share
        # (a renamed mount), so the notice names the path instead of blaming the watch (2026-11: skipped silently for 24 days)
        return ("the cloud free space is unknown: there is no upload record at %s (the path is wrong, or `offsite-watch` never wrote it)"
                % cfg["offsite_status_file"])
    if not st or age > float(cfg.get("offsite_status_hours", OFFSITE_STATUS_HOURS)):
        return "the cloud free space is unknown (no upload record younger than %d h)" % cfg.get("offsite_status_hours", OFFSITE_STATUS_HOURS)
    free = st.get("free_bytes")
    if free is None:
        return "the sync host could not read the cloud free space"
    if free < 2 * total:
        return "the cloud account has %d MB free, under twice the copy (%d MB)" % (free >> 20, total >> 20)
    return ""


def _skip_file(cfg):
    return os.path.join(cfg["state_dir"], "offsite-skipped.json")


def note_offsite_skip(cfg, why, now=None):
    """Remember since when the off-site copy has not run (kept across runs); after OFFSITE_SKIP_DAYS the notice says how long, with its own kind."""
    now = now or time.time()
    rec = _read_json(_skip_file(cfg))
    since = float(rec.get("since") or now)
    _write_json(_skip_file(cfg), {"since": since, "last": now, "why": why})
    days = (now - since) / 86400
    if days > float(cfg.get("offsite_skip_days", OFFSITE_SKIP_DAYS)):
        notify(cfg, "off-site copy has been skipped for %d days (since %s): %s" % (days, time.strftime("%Y-%m-%d", time.gmtime(since)), why),
               "backup-offsite-stale")


def offsite_skip_problem(cfg, now=None):
    """The sentence `check` fails on when the off-site copy has been skipped for more than OFFSITE_SKIP_DAYS, else ""."""
    rec = _read_json(_skip_file(cfg)) if cfg.get("state_dir") else {}
    if not rec.get("since"):
        return ""
    days = ((now or time.time()) - float(rec["since"])) / 86400
    if days <= float(cfg.get("offsite_skip_days", OFFSITE_SKIP_DAYS)):
        return ""
    return "the off-site copy has been skipped for %d days (%s)" % (days, rec.get("why") or "no reason recorded")


def cmd_offsite(args):
    cfg = load_config()
    store_ready(cfg)
    dest = cfg.get("offsite_path")
    if not dest:
        print("rig-backup: no offsite_path in %s: nothing mirrored" % CONFIG, file=sys.stderr)
        return 2
    if not os.path.isdir(os.path.dirname(dest.rstrip("/"))):
        why = "%s is not reachable (is the synced folder mounted?)" % os.path.dirname(dest.rstrip("/"))
        notify(cfg, "off-site copy: " + why, "backup-offsite")
        note_offsite_skip(cfg, why)
        return 1
    repos = repo_dirs(cfg)
    total = sum(tree_bytes(p) for _n, p, _k in repos if os.path.isdir(p))
    budget = int(cfg.get("offsite_budget_bytes", OFFSITE_BUDGET))
    why = ("the repositories hold %d MB, over the %d MB budget of the copy (raise offsite_budget_bytes, or the cloud quota is at risk)"
           % (total >> 20, budget >> 20)) if total > budget else offsite_room(cfg, total)
    if why:
        notify(cfg, "off-site copy SKIPPED: %s" % why, "backup-offsite")
        print("rig-backup: off-site copy skipped: " + why, file=sys.stderr)
        note_offsite_skip(cfg, why)
        return 1
    os.makedirs(dest, exist_ok=True)
    bad = 0
    try:
        os.unlink(_skip_file(cfg))                    # the copy runs again: the skip streak ends
    except OSError:
        pass
    for name, path, _key in repos:
        try:
            copied, removed = mirror_repo(path, os.path.join(dest, name))
            print("rig-backup: off-site %s: %d files copied, %d removed" % (name, copied, removed))
        except (OSError, Refusal) as exc:
            bad += 1
            notify(cfg, "off-site copy of %s failed: %s" % (name, exc), "backup-offsite:" + name)
    return 1 if bad else 0


def count_files(path):
    return sum(len(files) for _cur, _dirs, files in os.walk(path))


def mirror_repo(src, dst):
    """Make `dst` an exact copy of the restic repository `src` (ciphertext; the files are immutable, so a name and size that
    match are the same file). Order matters for a folder a sync client uploads while this runs: the data and index first,
    the snapshots last, and removals after everything is in place, so the copy is never a repository that names data it lacks.
    Returns (files copied, files removed). Lock files are not copied.

    The removal phase deletes every file the source does not list, so it runs only from a source that is plainly a repository with
    its snapshots: a store that is missing, empty or recreated (an unmounted volume, a lost disk) is the disaster this copy exists for,
    and must never be mirrored over it. Refusal leaves the copy untouched."""
    if not os.path.isfile(os.path.join(src, "config")):
        raise Refusal("%s is not a repository (no config file): the copy is left as it is" % src)
    have, had = count_files(os.path.join(src, "snapshots")), count_files(os.path.join(dst, "snapshots"))
    if have == 0:
        raise Refusal("%s holds no snapshots: the copy (%d snapshots) is left as it is" % (src, had))
    if have * 2 < had:
        raise Refusal("%s holds %d snapshots, under half the copy's %d: the copy is left as it is" % (src, have, had))
    order = {"config": 0, "keys": 1, "data": 2, "index": 3, "snapshots": 4}
    copied = removed = 0
    wanted = set()
    entries = []
    for cur, dirs, files in os.walk(src):
        rel_dir = os.path.relpath(cur, src)
        if rel_dir == "locks" or rel_dir.startswith("locks" + os.sep):
            dirs[:] = []
            continue
        for f in files:
            rel = os.path.normpath(os.path.join(rel_dir, f))
            entries.append((order.get(rel.split(os.sep)[0], 5), rel))
    for _o, rel in sorted(entries):
        wanted.add(rel)
        s, d = os.path.join(src, rel), os.path.join(dst, rel)
        if os.path.exists(d) and os.path.getsize(d) == os.path.getsize(s):
            continue
        os.makedirs(os.path.dirname(d), exist_ok=True)
        try:
            shutil.copyfile(s, d + ".part")
            os.replace(d + ".part", d)
        except BaseException:                       # a full disk or a stop leaves no half file for a sync client to upload
            try:
                os.unlink(d + ".part")
            except OSError:
                pass
            raise
        copied += 1
    for cur, dirs, files in os.walk(dst):
        for f in files:
            rel = os.path.normpath(os.path.relpath(os.path.join(cur, f), dst))
            if rel not in wanted:
                os.unlink(os.path.join(cur, f))
                removed += 1
    return copied, removed


# --------------------------------------------------------------------------- the sync host: is the off-site copy in the cloud?

def parse_sync_table(text, local):
    """The row of `mega-sync --col-separator=|` for this local folder, as a dict; None when the folder is not a sync."""
    for line in text.splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) == 5 and parts[0] == local.rstrip("/"):
            return dict(zip(("local", "remote", "run_state", "status", "error"), parts))
    return None


def parse_df(text):
    """(used, total) bytes of the cloud account from `mega-df` (bytes, not -h); (None, None) when it does not say."""
    m = re.search(r"USED STORAGE:\s+(\d+)\s+[\d.]+%\s+of\s+(\d+)", text)
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def watch_status(cfg, run=subprocess.run, now=None):
    """On the host that runs the sync client: the record of whether the off-site folder reaches the cloud. Read-only. Problems are
    sentences; a mirrored file gets UPLOAD_GRACE_HOURS to arrive before it counts."""
    now = now or time.time()
    local, remote = cfg["offsite_sync_local"].rstrip("/"), cfg["offsite_sync_remote"].rstrip("/")
    prev = _read_json(cfg.get("offsite_status_file") or os.path.join(local, STATUS_NAME))
    grace = float(cfg.get("upload_grace_hours", UPLOAD_GRACE_HOURS)) * 3600
    problems, repos = [], {}

    def tool(*argv):
        try:
            got = run(["timeout", "120"] + list(argv), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as exc:
            return 127, str(exc)
        return got.returncode, (got.stdout or b"").decode("utf-8", "replace")

    rc, text = tool("mega-sync", "--path-display-size=500", "--col-separator=|", "--output-cols=LOCALPATH,REMOTEPATH,RUN_STATE,STATUS,ERROR")
    sync = parse_sync_table(text, local) if rc == 0 else None
    not_synced_since = None
    if sync is None:
        problems.append("%s is not a sync (or the sync client does not answer): nothing is uploaded" % local)
    else:
        if sync["run_state"] != "Running":
            problems.append("the sync is %s" % sync["run_state"])
        if sync["error"] not in ("NO", ""):
            problems.append("the sync reports: %s" % sync["error"])
        if sync["status"] != "Synced":
            not_synced_since = prev.get("not_synced_since") or now
            if now - not_synced_since > grace:
                problems.append("the sync has not been Synced for %d h (%s)" % ((now - not_synced_since) // 3600, sync["status"]))
    rc, text = tool("mega-df")
    used, total = parse_df(text) if rc == 0 else (None, None)
    if used is None:
        problems.append("the cloud free space cannot be read")
    for name in sorted(os.listdir(local)) if os.path.isdir(local) else []:
        snaps = os.path.join(local, name, "snapshots")
        if name.startswith(".") or not os.path.isdir(snaps):
            continue
        rc, text = tool("mega-ls", "%s/%s/snapshots" % (remote, name))
        remote_names = set(text.split()) if rc == 0 else None
        late = [f for f in os.listdir(snaps) if os.path.getmtime(os.path.join(snaps, f)) < now - grace]
        missing = [f for f in late if remote_names is None or f not in remote_names]
        repos[name] = {"snapshots": len(os.listdir(snaps)), "not_in_cloud": len(missing)}
        if remote_names is None:
            problems.append("%s: its folder in the cloud cannot be listed" % name)
        elif missing:
            problems.append("%s: %d snapshot(s) older than %d h are not in the cloud" % (name, len(missing), grace // 3600))
    return {"at": int(now), "ok": not problems, "problems": problems, "sync": sync, "repos": repos, "not_synced_since": not_synced_since,
            "free_bytes": None if used is None else total - used, "total_bytes": total, "local_bytes": tree_bytes(local) if os.path.isdir(local) else 0,
            "notified_at": prev.get("notified_at"), "notified": prev.get("notified")}


def cmd_offsite_watch(args):
    cfg = load_config()
    local = cfg.get("offsite_sync_local")
    if not local or not cfg.get("offsite_sync_remote"):
        print("rig-backup: offsite_sync_local and offsite_sync_remote are not in %s" % CONFIG, file=sys.stderr)
        return 2
    path = cfg.get("offsite_status_file") or os.path.join(local, STATUS_NAME)
    st = watch_status(cfg)
    if st["problems"] and (st["problems"] != st.get("notified") or time.time() - float(st.get("notified_at") or 0) > 6 * 3600):
        notify(cfg, "off-site copy is not reaching the cloud: " + "; ".join(st["problems"])[:400], "backup-offsite-sync")
        st["notified_at"], st["notified"] = int(time.time()), st["problems"]
    elif not st["problems"]:
        st["notified_at"] = st["notified"] = None
    _write_json(path, st, 0o644)                     # no secret in it; the store host reads it through the shared folder
    for p in st["problems"]:
        print("rig-backup: " + p, file=sys.stderr)
    return 1 if st["problems"] else 0


def owner_key_command(cfg):
    base = cfg.get("store_path", "/mnt/backup/restic")
    keys = cfg.get("repos_dir", "/etc/rig-backup/repos")
    names = [n for n, _p, _k in repo_dirs(cfg)] or ["<each repository name>"]
    return ("for h in %s; do restic -r %s/$h --password-file %s/$h.key key add --user owner; done"
            % (" ".join(names), base, keys))


def cmd_owner_key(args):
    print(owner_key_command(load_config()))
    return 0


def new_secret():
    return base64.b32encode(_secrets.token_bytes(32)).decode().rstrip("=").lower()


def htpasswd_line(user, password):
    """`{SHA}` entry: the password is 160 random bits, so a plain SHA-1 is not guessable."""
    return "%s:{SHA}%s" % (user, base64.b64encode(hashlib.sha1(password.encode()).digest()).decode())


def via_exit(got):
    """(exit status, error text) of a command run through a --via channel. A channel that always exits 0 and reports the command's own
    status as JSON ({"exitcode": N}, what a hypervisor's guest-agent exec does) is read from that JSON, so a failed delivery is not a success."""
    err = (got.stderr or b"").decode("utf-8", "replace")
    if got.returncode == 0:
        try:
            obj = json.loads((got.stdout or b"").decode("utf-8", "replace"))
        except ValueError:
            return 0, err
        if isinstance(obj, dict) and "exitcode" in obj:
            return int(obj["exitcode"]), str(obj.get("err-data") or obj.get("out-data") or "")
    return got.returncode, err


def cmd_enroll(args):
    """On the store host: make the repository and the login for HOST, then push both into the guest over --via."""
    cfg = load_config()
    store_ready(cfg)                                     # never make a store on the root filesystem because its volume is not mounted
    host = args.host
    if not NAME_RE.match(host):
        print("rig-backup: host name must match %s" % NAME_RE.pattern, file=sys.stderr)
        return 2
    keys_dir = cfg.get("repos_dir", "/etc/rig-backup/repos")
    os.makedirs(keys_dir, mode=0o700, exist_ok=True)
    keyfile = os.path.join(keys_dir, host + ".key")
    repo = os.path.join(cfg["store_path"], host)
    authfile = os.path.join(keys_dir, host + ".rest")
    if os.path.exists(keyfile) and os.path.exists(authfile):
        with open(keyfile, encoding="utf-8") as fh:
            repo_password = fh.read().strip()
        with open(authfile, encoding="utf-8") as fh:
            rest_password = fh.read().strip().partition(":")[2]
        print("rig-backup: %s already enrolled here; pushing the same credentials again" % host)
    else:
        repo_password, rest_password = new_secret(), new_secret()
        for path, text in ((keyfile, repo_password + "\n"), (authfile, "%s:%s\n" % (host, rest_password))):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(text)
        _set_htpasswd(cfg, host, rest_password)
    if not os.path.exists(os.path.join(repo, "config")):
        restic(cfg, ["init"], env=_store_env(cfg, repo, keyfile))
    bundle = json.dumps({"host": host, "repository": "rest:" + cfg["rest_url"].rstrip("/") + "/" + host + "/", "repo_password": repo_password,
                         "rest_user": host, "rest_password": rest_password})
    via = args.via.split()
    got = subprocess.run(via + ["/usr/local/bin/rig-backup", "receive-credentials"], input=bundle.encode(),
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    code, err = via_exit(got)
    if code != 0:
        print("rig-backup: pushing credentials to %s failed (exit %d): %s" % (host, code, err.strip()[-200:]), file=sys.stderr)
        return 1
    print("rig-backup: %s enrolled: repository %s, credentials delivered" % (host, repo))
    return 0


def _set_htpasswd(cfg, user, password):
    path = cfg["htpasswd_file"]
    lines = []
    try:
        with open(path, encoding="utf-8") as fh:
            lines = [l for l in fh.read().splitlines() if l and not l.startswith(user + ":")]
    except OSError:
        pass
    lines.append(htpasswd_line(user, password))
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write("\n".join(lines) + "\n")
    os.replace(path + ".tmp", path)
    _reload_rest_server()


def _reload_rest_server():
    """The first login starts the server; later ones reach it by SIGHUP (it re-reads the file)."""
    subprocess.run(["systemctl", "enable", "rig-rest-server"], check=False)
    subprocess.run(["systemctl", "reload-or-restart", "rig-rest-server"], check=False)


def cmd_receive(args):
    """On a guest: write /etc/rig-backup/{key,rest-auth} and the repository line of config.toml from a JSON bundle on stdin."""
    cfg = load_config() if os.path.exists(CONFIG) else {"synced_roots_all": rig_conf_roots()}
    bundle = json.loads(sys.stdin.read())
    base = os.path.dirname(cfg.get("password_file", "/etc/rig-backup/key"))
    refuse_synced([("key directory", base), ("config file", CONFIG)], cfg["synced_roots_all"])      # the key is written before any run could refuse
    os.makedirs(base, mode=0o700, exist_ok=True)
    for path, text in ((os.path.join(base, "key"), bundle["repo_password"] + "\n"),
                       (os.path.join(base, "rest-auth"), "%s:%s\n" % (bundle["rest_user"], bundle["rest_password"]))):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
    text = open(CONFIG, encoding="utf-8").read() if os.path.exists(CONFIG) else ""
    text = re.sub(r'(?m)^(host|repository|rest_auth_file)\s*=.*\n', "", text)
    text = ('host = "%s"\nrepository = "%s"\nrest_auth_file = "%s"\n' % (bundle["host"], bundle["repository"],
            os.path.join(base, "rest-auth"))) + text
    fd = os.open(CONFIG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
    print("rig-backup: credentials for %s installed" % bundle["host"])
    return 0


# --------------------------------------------------------------------------- restore and verify

def apply_modes(target, files_secret):
    """Secret-class files come back 0600 whatever mode they had when saved (a world-readable key stays no more
    readable than it needs to be); directories above them 0700 inside the target."""
    for f in files_secret:
        p = target.rstrip("/") + f if f.startswith("/") else os.path.join(target, f)
        if os.path.isfile(p) and not os.path.islink(p):
            os.chmod(p, 0o600)


def restore_to(cfg, component, target, snapshot="latest"):
    got = restic(cfg, ["restore", snapshot, "--host", cfg["host"], "--tag", component, "--target", target])
    return got


def cmd_restore(args):
    cfg = load_config()
    manifests = {m["component"]: m for m in load_manifests(cfg["manifests"])}
    m = manifests.get(args.component)
    if not m:
        print("rig-backup: no manifest for %s on this host" % args.component, file=sys.stderr)
        return 2
    for line in m["restore"]["note"]:
        print("NOTE: " + line)
    print("NOTE: " + SELF_RESTORE_NOTE)
    target = "/" if args.in_place else args.target
    if not target:
        print("rig-backup: give --target DIR (a scratch restore) or --in-place --yes", file=sys.stderr)
        return 2
    if args.in_place and not args.yes:
        print("rig-backup: --in-place overwrites live files; add --yes", file=sys.stderr)
        return 2
    if not args.in_place:
        refuse_synced([("restore target", target)], cfg["synced_roots_all"])
    if args.in_place:
        for argv in m["restore"]["stop"]:
            _step(argv)
    restore_to(cfg, args.component, target, args.snapshot)
    secret = set()
    for p in m["paths"]:
        if p["class"] == "secret":
            secret.update(_restored_files(target, p))
    staged = os.path.join(cfg["staging"], args.component)
    for d in m["dumps"]:
        if d["class"] == "secret":
            secret.add(os.path.join(staged, "%s.%s" % (d["name"], dump_argv(d)[1])))
    apply_modes(target, [s for s in secret])
    if args.in_place:
        for argv in m["restore"]["before"]:          # e.g. the local patches: a dump must not load on an unpatched install
            if not _step(argv):
                print("rig-backup: a `before` step failed; dumps NOT loaded, nothing started", file=sys.stderr)
                return 1
        for d in sorted(m["dumps"], key=lambda x: not x.get("globals")):      # roles first, then the databases
            if d.get("restore", "auto") == "manual":
                print("NOTE: dump %s is restored by hand: %s" % (d["name"], d.get("restore_note", "")))
            else:
                _load_dump(d, os.path.join(target.rstrip("/") + staged, "%s.%s" % (d["name"], dump_argv(d)[1])))
        shutil.rmtree(staged, ignore_errors=True)
        for argv in m["restore"]["start"]:
            _step(argv)
        bad = [argv for argv in m["restore"]["check"] if subprocess.run(argv, stdout=subprocess.DEVNULL).returncode != 0]
        for argv in bad:
            print("CHECK FAILED: " + " ".join(argv), file=sys.stderr)
        return 1 if bad else 0
    print("rig-backup: %s restored under %s (dumps are in %s%s)" % (args.component, target, target.rstrip("/"), staged))
    return 0


def _step(argv):
    """One restore step (an argv): True when it ran and exited 0. A missing program is a failed step, not a crash."""
    try:
        return subprocess.run(argv).returncode == 0
    except OSError as exc:
        print("rig-backup: step %s did not run: %s" % (" ".join(argv), exc), file=sys.stderr)
        return False


def _restored_files(target, entry):
    root = target.rstrip("/") + entry["path"]
    if os.path.islink(root) or os.path.isfile(root):          # a [[path]] that is ONE file: os.walk would yield nothing
        return [entry["path"]]
    out = []
    for cur, _dirs, files in os.walk(root):
        for f in files:
            out.append(os.path.join(cur, f)[len(target.rstrip("/")):])
    return out


def _load_dump(d, file):
    if d["kind"] == "sqlite":
        shutil.copyfile(file, d["path"])
        return
    if d["kind"] != "postgres":
        return
    pre = pg_prefix(d)
    ua = _pg_user_args(d)
    if d.get("globals"):
        with open(file, "rb") as fh:
            subprocess.run(pre + ["psql"] + ua + ["-d", "postgres"], stdin=fh, check=False)
        return
    subprocess.run(pre + ["dropdb"] + ua + ["--if-exists", d["database"]], check=False)
    subprocess.run(pre + ["createdb"] + ua + (["-O", d["owner"]] if d.get("owner") else []) + [d["database"]], check=True)
    with open(file, "rb") as fh:
        subprocess.run(pre + ["psql", "-v", "ON_ERROR_STOP=1"] + ua + ["-d", d["database"]], stdin=fh, check=True)


def undeclared(manifests, days=30, roots=("/etc", "/var/lib"), now=None, max_seconds=120):
    """Directories directly under the watch roots that changed in the last `days` days, that no manifest includes,
    excludes or ignores, and that are not operating-system housekeeping: state somebody forgot to declare."""
    now = now or time.time()
    declared = [p["path"] for m in manifests for p in m["paths"]] + [i["path"] for m in manifests for i in m["ignores"]]
    out, t0 = [], time.time()
    for root in roots:
        try:
            names = sorted(os.listdir(root))
        except OSError:
            continue
        for n in names:
            full = os.path.join(root, n)
            if n in OS_NOISE or ".bak" in n or any(d == full or d.startswith(full + "/") or full.startswith(d.rstrip("/") + "/") for d in declared):
                continue
            if _newest(full, now - days * 86400, t0 + max_seconds):
                out.append(full)
    return out


def _newest(path, since, deadline):
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if not os.path.isdir(path) or os.path.islink(path):
        return st.st_mtime >= since
    for cur, dirs, files in os.walk(path):
        if time.time() > deadline:
            return False
        for f in files:
            try:
                if os.lstat(os.path.join(cur, f)).st_mtime >= since:
                    return True
            except OSError:
                pass
    return False


def cmd_verify(args):
    cfg = load_config()
    day = datetime.date.today().isoformat()
    scratch = os.path.join(cfg["state_dir"], "verify", day)
    refuse_synced([("verify directory", scratch), ("key file", cfg["password_file"])], cfg["synced_roots_all"])
    manifests = load_manifests(cfg["manifests"])
    result = {"host": cfg["host"], "date": day, "at": int(time.time()), "components": {}, "ok": True}
    t0 = time.time()
    shutil.rmtree(scratch, ignore_errors=True)
    os.makedirs(scratch, mode=0o700)
    try:
        for m in manifests:
            r = _verify_component(cfg, m, scratch)
            result["components"][m["component"]] = r
            if r["problems"]:
                result["ok"] = False
        gap = undeclared(manifests, roots=tuple(cfg.get("undeclared_roots") or ("/etc", "/var/lib")))
        result["undeclared"] = gap
        if gap:
            result["ok"] = False
        result["seconds"] = round(time.time() - t0, 1)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)               # a failed check leaves no secrets lying around
    _write_json(os.path.join(cfg["state_dir"], "last-verify.json"), result)
    problems = ["%s: %s" % (c, "; ".join(r["problems"])) for c, r in result["components"].items() if r["problems"]]
    if result.get("undeclared"):
        problems.append("state nobody declared: " + ", ".join(result["undeclared"][:8]))
    if problems:
        notify(cfg, "%s: restore check failed: %s" % (cfg["host"], " | ".join(problems)[:500]), "backup-verify:" + cfg["host"])
        return 1
    print("rig-backup: restore check ok on %s in %.0fs" % (cfg["host"], result["seconds"]))
    return 0


def _verify_component(cfg, m, scratch):
    name = m["component"]
    problems = []
    target = os.path.join(scratch, name)
    os.makedirs(target, mode=0o700)
    try:
        restore_to(cfg, name, target)
    except Refusal as exc:
        return {"problems": ["restore: %s" % exc]}
    secret = set()
    for p in m["paths"]:
        if p["class"] == "secret":
            secret.update(_restored_files(target, p))
    apply_modes(target, secret)
    now = time.time()
    checked = 0
    for p in m["paths"]:
        got = _restored_files(target, p)
        # expected = what the backup itself would take from this path now (an empty directory has nothing to find)
        if not got and not p["live"] and select_files(p)[0]:
            problems.append("nothing of %s in the snapshot" % p["path"])
        for rel in got:
            restored = target + rel
            checked += 1
            if rel.endswith((".json", ".toml")):
                try:
                    data = open(restored, "rb").read()
                    json.loads(data) if rel.endswith(".json") else tomllib.loads(data.decode("utf-8"))
                except (ValueError, OSError, getattr(tomllib, "TOMLDecodeError", ValueError)):
                    problems.append("does not parse: " + rel)
            try:
                live = os.lstat(rel)
            except OSError:
                continue
            if now - live.st_mtime > 86400 and os.path.isfile(rel) and not os.path.islink(rel) and _sha(rel) != _sha(restored):
                problems.append("differs from the live file: " + rel)
        for rel in (r for r in got if r in secret):
            if os.stat(target + rel).st_mode & 0o077:
                problems.append("secret file not 0600: " + rel)
    staged = os.path.join(target, cfg["staging"].lstrip("/"), name)
    for d in m["dumps"]:
        problems += _verify_dump(d, staged)
    for argv in m["restore"]["verify_check"]:
        if subprocess.run(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
            problems.append("check failed: " + " ".join(argv))
    return {"problems": problems, "files": checked}


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_dump(d, staged):
    ext = dump_argv(d)[1]
    f = os.path.join(staged, "%s.%s" % (d["name"], ext))
    if not os.path.exists(f) or os.path.getsize(f) == 0:
        return ["dump %s missing or empty" % d["name"]]
    if d["kind"] == "sqlite":
        con = sqlite3.connect(f)
        try:
            ok = con.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            con.close()
        return [] if ok == "ok" else ["dump %s: integrity_check says %s" % (d["name"], ok)]
    if d["kind"] == "postgres" and not d.get("globals") and d.get("format", "plain") == "plain":
        return _verify_pg(d, f)
    if d["kind"] == "postgres" and d.get("globals"):
        with open(f, encoding="utf-8", errors="replace") as fh:
            return [] if "CREATE ROLE" in fh.read() else ["dump %s holds no CREATE ROLE" % d["name"]]
    return []


def _verify_pg(d, f):
    """Load a plain dump into a scratch database next to the live one and compare row counts (5%, 10 rows slack).
    Tables dumped without data are skipped."""
    scratch = "rig_verify_" + datetime.date.today().strftime("%Y%m%d")
    pre, ua = pg_prefix(d), _pg_user_args(d)
    problems = []

    def sh(argv, stdin=None):
        return subprocess.run(pre + argv, stdin=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    sh(["dropdb"] + ua + ["--if-exists", scratch])
    try:
        if sh(["createdb"] + ua + [scratch]).returncode != 0:
            return ["dump %s: could not create the scratch database" % d["name"]]
        with open(f, "rb") as fh:
            got = sh(["psql"] + ua + ["-d", scratch], stdin=fh)
        errs = [l for l in (got.stderr or b"").decode("utf-8", "replace").splitlines() if "ERROR" in l and "role" not in l]
        if errs:
            problems.append("dump %s does not load: %s" % (d["name"], errs[0][:160]))
        skip = {t.lower() for t in d.get("exclude_table_data") or []}
        tables = sh(["psql"] + ua + ["-d", scratch, "-Atc", "select quote_ident(tablename) from pg_tables where schemaname='public'"])
        for t in (tables.stdout or b"").decode().split():
            if t.strip('"').lower() in skip:
                continue
            a = sh(["psql"] + ua + ["-d", scratch, "-Atc", "select count(*) from public.%s" % t]).stdout.decode().strip()
            b = sh(["psql"] + ua + ["-d", d["database"], "-Atc", "select count(*) from public.%s" % t]).stdout.decode().strip()
            if a.isdigit() and b.isdigit() and abs(int(a) - int(b)) > max(0.05 * int(b), 10):
                problems.append("dump %s: %s has %s rows, live has %s" % (d["name"], t, a, b))
    finally:
        sh(["dropdb"] + ua + ["--if-exists", scratch])
    return problems


# --------------------------------------------------------------------------- entry

def main(argv=None):
    ap = argparse.ArgumentParser(prog="rig-backup", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--component")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("restore")
    p.add_argument("component")
    p.add_argument("--target")
    p.add_argument("--in-place", action="store_true")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--snapshot", default="latest")
    sub.add_parser("verify")
    sub.add_parser("receive-credentials")
    p = sub.add_parser("enroll")
    p.add_argument("--host", required=True)
    p.add_argument("--via", required=True, help='argv prefix that runs a command in the guest, e.g. "pct exec 104 --"')
    sub.add_parser("forget")
    p = sub.add_parser("accept")
    p.add_argument("--repo", required=True)
    sub.add_parser("check")
    sub.add_parser("offsite")
    sub.add_parser("offsite-watch")
    sub.add_parser("owner-key-command")
    args = ap.parse_args(argv)
    fn = {"run": cmd_run, "restore": cmd_restore, "verify": cmd_verify, "receive-credentials": cmd_receive,
          "enroll": cmd_enroll, "forget": cmd_forget, "accept": cmd_accept, "check": cmd_check, "offsite": cmd_offsite,
          "offsite-watch": cmd_offsite_watch, "owner-key-command": cmd_owner_key}[args.cmd]
    try:
        return fn(args)
    except Refusal as exc:
        print("rig-backup: " + str(exc), file=sys.stderr)
        try:
            notify(load_config(), "rig-backup %s refused: %s" % (args.cmd, str(exc)[:300]), "backup-refused:" + args.cmd)
        except Refusal:
            pass
        return 2


if __name__ == "__main__":
    sys.exit(main())
''',
    "devtools-stacks/host-scripts/rig-backup.service": r'''
[Unit]
Description=Back up this host's declared state (rig-backup run): restic, one repository per host
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/bin/rig-backup run
UMask=0077
Nice=10
IOSchedulingClass=idle
TimeoutStartSec=2h
# No Environment= line: restic reads RESTIC_PASSWORD_FILE from /etc/rig-backup, so `systemctl show` and the journal never hold a secret.
''',
    "devtools-stacks/host-scripts/rig-backup.timer": r'''
[Unit]
Description=Nightly state backup, before the 03:30 vzdump jobs

[Timer]
OnCalendar=*-*-* 02:40
# a stable per-machine offset inside 20 minutes: five hosts do not hit the repository host together
RandomizedDelaySec=20min
FixedRandomDelay=true
Persistent=true

[Install]
WantedBy=timers.target
''',
    "devtools-stacks/host-scripts/rig-backup-verify.service": r'''
[Unit]
Description=Monthly restore check: restore to scratch, load every dump, look for undeclared state (rig-backup verify)
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/bin/rig-backup verify
UMask=0077
Nice=10
IOSchedulingClass=idle
TimeoutStartSec=3h
''',
    "devtools-stacks/host-scripts/rig-backup-verify.timer": r'''
[Unit]
Description=Monthly restore check

[Timer]
OnCalendar=*-*-01 06:30
RandomizedDelaySec=40min
FixedRandomDelay=true
Persistent=true

[Install]
WantedBy=timers.target
''',
    "devtools-stacks/host-scripts/rig-backup-verify-store.conf": r'''
# On the repository host only: the monthly run also reads a tenth of every repository's data (a different tenth each
# month), and checks that each repository has the owner's passphrase slot and that the off-site copy is whole.
[Service]
ExecStart=-/usr/local/bin/rig-backup check
''',
    "devtools-stacks/host-scripts/rig-backup-store.service": r'''
[Unit]
Description=Repository host: guarded prune, off-site copy (rig-backup forget, offsite)
After=network-online.target rig-rest-server.service

[Service]
Type=oneshot
# the "-" lets the off-site copy run even when a prune was refused; each failure is its own critical notice
ExecStart=-/usr/local/bin/rig-backup forget
ExecStart=-/usr/local/bin/rig-backup offsite
UMask=0077
Nice=10
IOSchedulingClass=idle
TimeoutStartSec=2h
''',
    "devtools-stacks/host-scripts/rig-backup-store.timer": r'''
[Unit]
Description=Guarded prune and off-site copy of the backup repositories, after the guests have written

[Timer]
OnCalendar=*-*-* 05:30
Persistent=true

[Install]
WantedBy=timers.target
''',
    "devtools-stacks/host-scripts/rig-rest-server.service": r'''
[Unit]
Description=restic rest-server: one private, append-only repository per host (rig-backup)
After=network-online.target mnt-backup.mount
# never serve (or let a login create) a store on the root filesystem because the volume is not mounted: no volume, no server
RequiresMountsFor=/mnt/backup
ConditionPathExists=/etc/rig-backup/htpasswd

[Service]
# --private-repos: a login reaches only /<its own name>/. --append-only: a guest can add snapshots, never delete or
# rewrite one; the repository host prunes locally, behind the guard in `rig-backup forget`. --htpasswd-file: no
# anonymous access. --max-size: the WHOLE store (rest-server 0.14.0 keeps one quota for the server path, not one per repository) stops accepting data at 10 GiB (today it is about 0.5 GB), so a
# compromised guest or a manifest edit that drops an exclusion cannot fill the thin pool every guest shares.
# `systemctl reload` (SIGHUP) re-reads the file after `rig-backup enroll` adds a login.
ExecStart=/usr/local/bin/rest-server --path /mnt/backup/restic --listen :8765 --private-repos --append-only --htpasswd-file /etc/rig-backup/htpasswd --max-size 10737418240
ExecReload=/bin/kill -HUP $MAINPID
Restart=on-failure
RestartSec=10
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=/mnt/backup/restic

[Install]
WantedBy=multi-user.target
''',
    "devtools-stacks/rig-backup.d/hypervisor.toml": r'''
# The Proxmox host (serv1): guest configs and storage definitions, the CA behind every TLS certificate, the host's own
# keys, and the few scripts and units that exist in no repo. Installed by rig/state-backup-hypervisor.py.
# /etc/pve is the pmxcfs view of /var/lib/pve-cluster/config.db: it is backed up as FILES (priv/ included), never as
# the live sqlite file (docs/research/2026-10-05-backup-design-review.md, section 1).
schema = 1
component = "hypervisor"
description = "Proxmox: /etc/pve (guest configs, jobs, storage, users), the homelab CA, host keys, host-only units and scripts"

[[path]]
path = "/etc/pve"
exclude = ["priv", ".version", ".members", ".vmlist", ".clusterlog", ".rrd", ".debug", "lock"]

[[path]]
path = "/etc/pve/priv"                  # authkey.key, pve-root-ca.key, tfa.cfg, token.cfg, acme/
exclude = ["lock"]
class = "secret"

[[path]]
path = "/root/homelab-ca"               # ca.key signs every certificate on 109 and 105; losing it means re-trusting the CA everywhere
class = "secret"

[[path]]
path = "/root/.ssh"                     # the host key, the deploy key rig-hv-pull uses, the ssh config
exclude = ["known_hosts*"]
class = "secret"

[[path]]
path = "/etc/systemd/system"            # filebrowser, openhands-web, proxmox-service-discovery and the rig timers have no other source
exclude = ["*.bak*", "*.new"]

[[path]]
path = "/var/spool/cron/crontabs/root"
[[path]]
path = "/usr/local/sbin"
exclude = ["*.bak*"]
[[path]]
path = "/usr/local/community-scripts/fq-config.yaml"
[[path]]
path = "/etc/fstab"
[[path]]
path = "/etc/network/interfaces"
[[path]]
path = "/etc/rig.conf"
[[path]]
path = "/etc/rig-notify.conf"
[[path]]
path = "/etc/vzdump.conf"
[[path]]
path = "/etc/update-lxcs.conf"
[[path]]
path = "/etc/sysctl.d"
[[path]]
path = "/etc/modules-load.d"
[[path]]
path = "/etc/lvm"
exclude = ["cache", "*.bak*"]            # backup/ and archive/ hold the volume group metadata
[[path]]
path = "/var/lib/rig"
[[path]]
path = "/var/lib/rig-gateway-watch"
[[path]]
path = "/var/lib/rig-host-memory"
[[path]]
path = "/var/lib/rig-mega-mount-guard"
[[path]]
path = "/var/lib/rig-notify"
exclude = ["*.bak*", "*.lock"]
[[path]]
path = "/var/lib/rig-pvestatd-probe"
[[path]]
path = "/var/lib/rig-update"
[[path]]
path = "/var/lib/rig-vhost-nfs-guard"

[[ignore]]
path = "/var/lib/vz"
reason = "vzdump archives and templates: kept by the weekly vzdump, never copied into restic"
[[ignore]]
path = "/var/lib/pve-cluster"
reason = "config.db is the live sqlite behind /etc/pve; /etc/pve is backed up as files"
[[ignore]]
path = "/etc/issue"
reason = "operating-system banner"
[[ignore]]
path = "/var/lib/pve-manager"
reason = "package-managed caches"
[[ignore]]
path = "/var/lib/smartmontools"
reason = "SMART attribute history, regenerates"
[[ignore]]
path = "/var/lib/xfsprogs"
reason = "package-managed"
[[ignore]]
path = "/var/lib/rrdcached"
reason = "graphs"
[[ignore]]
path = "/var/lib/rig-backup"
reason = "this tool's own staging, cache and records"

[restore]
note = [
  "Reinstall Proxmox first. Restore this component with --target /root/restore-hv and copy storage.cfg, jobs.cfg, lxc/ and qemu-server/ from there into /etc/pve by hand: a running pmxcfs does not take files written under it by a restore.",
]
check = [["pct", "list"]]
''',
}
CONTENT = {k: v[1:] for k, v in CONTENT.items()}
CONTENT.update(GENERATED)
TO_MD5 = {
    "devtools-stacks/host-scripts/rig-backup": "c41f5332423920190d2610e4a3d57d96",
    "devtools-stacks/host-scripts/rig-backup.service": "3119383962d72922ba2656f3484fcb91",
    "devtools-stacks/host-scripts/rig-backup.timer": "49aa0867927ad4ad0b7c953af3240d59",
    "devtools-stacks/host-scripts/rig-backup-verify.service": "081dc2426f042bae18763a7a7cf38972",
    "devtools-stacks/host-scripts/rig-backup-verify.timer": "2ea76de2f5c65b76f6517b01f97910a2",
    "devtools-stacks/host-scripts/rig-backup-verify-store.conf": "2393057d2d53c203e164fefb684cc263",
    "devtools-stacks/host-scripts/rig-backup-store.service": "63f282847e161026d4b20524ae5c58e7",
    "devtools-stacks/host-scripts/rig-backup-store.timer": "64a353de94970ecf44a4059d322a0187",
    "devtools-stacks/host-scripts/rig-rest-server.service": "96d67c8e91befb9ec71f974620937b5b",
    "devtools-stacks/rig-backup.d/hypervisor.toml": "2a24264f99d6398b803f799f31cd5180",
}

# ---- shared installer: identical in every rig/state-backup-<host>.py (assembled by rig/state-backup/build.sh; a test compares them)
import argparse
import ast
import hashlib
import io
import json
import os
import secrets
import shutil
import subprocess
import sys
import urllib.request


def md5_text(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read_text(path):
    with io.open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def say(line=""):
    print(line)


class Ctx:
    """root is "" on a real host and a temp directory in tests: steps that need the real system skip themselves."""
    def __init__(self, root, apply):
        self.root, self.apply = root, apply

    @property
    def real_host(self):
        return self.root == ""

    def path(self, live):
        return self.root + live

    def run(self, argv, **kw):
        return subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, **kw)


def check_syntax(repo, text):
    if text.startswith("#!") and "python" in text.split("\n", 1)[0]:
        ast.parse(text)
    elif text.startswith("#!"):
        done = subprocess.run(["bash", "-n"], input=text, universal_newlines=True, stderr=subprocess.PIPE)
        if done.returncode != 0:
            sys.exit("%s: bash -n: %s" % (repo, done.stderr.strip()))
    elif repo.endswith(".toml"):
        try:
            import tomllib
        except ImportError:
            return
        tomllib.loads(text)


def write_file(real, text, mode):
    """One step: a temp file beside it, the FIRST backup kept, then replace. A new file has no backup."""
    os.makedirs(os.path.dirname(real), exist_ok=True)
    tmp = real + ".tmp-" + SLUG
    with io.open(tmp, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    os.chmod(tmp, mode)
    backup = real + ".bak-" + SLUG
    if os.path.exists(real) and not os.path.exists(backup):
        shutil.copy2(real, backup)
    os.replace(tmp, real)


def file_state(ctx, repo, live, before, create_only):
    """("new"|"replace"|"already"|"drift", detail)"""
    real = ctx.path(live)
    want = md5_text(CONTENT[repo])
    if not os.path.exists(real):
        return "new", ""
    if create_only:
        return "already", "exists, kept as it is"
    have = md5_text(read_text(real))
    if have == want:
        return "already", "md5 " + have
    if before is not None and have == before:
        return "replace", "md5 %s as expected" % have
    return "drift", "md5 %s is neither the file this was written against (%s) nor the installed file (%s)" % (
        have, before or "absent", want)


def systemd(ctx, *cmds):
    if not ctx.real_host:
        return
    for cmd in cmds:
        done = ctx.run(cmd)
        say("%s: %s" % (" ".join(cmd), "ok" if done.returncode == 0 else "FAILED " + done.stdout.strip()))


def ensure_dirs(ctx):
    todo = [(d, m) for d, m in DIRS if not os.path.isdir(ctx.path(d))]
    return todo


def make_dirs(ctx, todo):
    for d, mode in todo:
        os.makedirs(ctx.path(d), exist_ok=True)
        os.chmod(ctx.path(d), mode)


def missing_packages(ctx):
    return [binary for binary, _pkg in PACKAGES if ctx.real_host and shutil.which(binary) is None]


def install_packages(ctx):
    pkgs = [pkg for binary, pkg in PACKAGES if shutil.which(binary) is None]
    if pkgs:
        say("apt-get install -y %s" % " ".join(pkgs))
        done = subprocess.run(["apt-get", "install", "-y"] + pkgs)
        if done.returncode != 0:
            sys.exit("apt-get failed: nothing else was changed after this point")


def python_ok(ctx):
    if sys.version_info < (3, 11):
        sys.exit("Python 3.11+ is required (tomllib); this host has %d.%d" % sys.version_info[:2])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default="", help="operate under this directory (tests); system steps are skipped")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args()
    ctx = Ctx(args.root, args.apply)
    python_ok(ctx)
    for live, md5 in REQUIRE:
        real = ctx.path(live)
        if ctx.real_host and (not os.path.exists(real) or md5_text(read_text(real)) != md5):
            sys.exit("precondition: %s must have md5 %s (the repo's, with --severity critical); nothing written" % (live, md5))
    if args.rollback:
        return rollback(ctx)
    for repo, expect in TO_MD5.items():
        if md5_text(CONTENT[repo]) != expect:
            sys.exit("%s: the embedded copy has md5 %s, not the repo's %s: rebuild this script" % (repo, md5_text(CONTENT[repo]), expect))
    pending, drift = [], []
    for repo, live, before, mode, create_only in FILES:
        state, detail = file_state(ctx, repo, live, before, create_only)
        say("%s: %s %s" % (ctx.path(live), {"new": "a new file", "replace": "will be replaced,", "already": "already installed,",
                                            "drift": "DRIFT"}[state], detail))
        if state == "drift":
            drift.append(ctx.path(live) + ": " + detail)
        elif state != "already":
            check_syntax(repo, CONTENT[repo])
            pending.append(("file", (repo, live, mode)))
    if drift:
        for line in drift:
            say("DRIFT " + line)
        say("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    todo_dirs = ensure_dirs(ctx)
    if todo_dirs:
        pending.insert(0, ("dirs", todo_dirs))              # before any file, so a key directory is born 0700
    for step in STEPS:
        if ctx.real_host or not step.get("real_only"):
            if not step["done"](ctx):
                pending.append(("step", step))
    if ctx.real_host and missing_packages(ctx):
        pending.insert(0, ("packages", None))
    if not pending:
        say("already installed: every file, directory and step is in place, nothing to do")
        return 0
    if not args.apply:
        for kind, what in pending:
            say("would: " + {"step": lambda: what["label"], "file": lambda: "write " + what[1],
                             "dirs": lambda: "create " + ", ".join(d for d, _m in what),
                             "packages": lambda: "apt-get install " + ", ".join(p for b, p in PACKAGES)}[kind]())
        say("\n(nothing was written: add --apply)")
        return 0
    wrote_units = False
    for kind, what in pending:
        if kind == "packages":
            install_packages(ctx)
        elif kind == "dirs":
            make_dirs(ctx, what)
        elif kind == "file":
            repo, live, mode = what
            write_file(ctx.path(live), CONTENT[repo], mode)
            say("%s: written (first backup %s.bak-%s, if it existed)" % (ctx.path(live), ctx.path(live), SLUG))
            wrote_units = wrote_units or live.endswith((".service", ".timer"))
        elif kind == "step":
            if wrote_units and what.get("needs_units"):
                systemd(ctx, ("systemctl", "daemon-reload"))
                wrote_units = False
            say("step: " + what["label"])
            what["do"](ctx)
    if wrote_units:
        systemd(ctx, ("systemctl", "daemon-reload"))
    say(AFTER)
    return 0


def rollback(ctx):
    # the step undos run FIRST: `systemctl disable --now` needs the unit file it stops, and a deleted unit would stay loaded and running
    for step in reversed(STEPS):
        if step.get("undo") and (ctx.real_host or not step.get("real_only")):
            say("%s: %s" % ("undo" if ctx.apply else "would undo", step["label"]))
            if ctx.apply:
                step["undo"](ctx)
    for repo, live, before, _mode, create_only in FILES:
        real = ctx.path(live)
        backup = real + ".bak-" + SLUG
        if create_only:
            what = "kept (it may hold this host's credentials)"
        elif os.path.exists(backup):
            what = "restore the backup"
        elif os.path.exists(real) and md5_text(read_text(real)) == md5_text(CONTENT[repo]):
            what = "remove the file this script created"          # no backup: it was a new file (a replaced one always has a backup)
        else:
            what = "not this script's file: nothing to undo"
        say("%s: %s" % (real, what if ctx.apply else "would " + what))
        if ctx.apply and not create_only:
            if what == "restore the backup":
                shutil.copy2(backup, real)
            elif what.startswith("remove"):
                os.unlink(real)
    if ctx.apply:
        systemd(ctx, ("systemctl", "daemon-reload"))
        say("\nRolled back. Packages, directories, keys and repositories were left in place (they hold data); remove them by hand.")
    else:
        say("\n(nothing was changed: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
