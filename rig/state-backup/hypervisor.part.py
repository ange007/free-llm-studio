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
