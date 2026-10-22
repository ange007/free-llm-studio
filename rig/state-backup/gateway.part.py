#!/usr/bin/env python3
"""Install the state backup on the gateway (LXC 104): restic, rig-backup, its timers and the gateway and notify manifests.

Design: docs/research/2026-10-05-backups-of-what-cannot-be-rebuilt.md, corrected by ...-backup-design-review.md and the gateway rebuild drill.
This host backs up: /etc/litellm state and keys, the Copilot and ChatGPT sign-ins, the learned state in /var/lib, the recorded LiteLLM release
(versions.txt), the units that exist in no repo, the `litellm` database (plain dump, three row-heavy tables without their rows) and the Postgres
roles (globals dump, secret). Restore order: recorded LiteLLM version, its local patches, the role, then the dump (see the gateway manifest).

It does, each only when not already done: apt restic; /usr/local/bin/rig-backup; its units; /etc/rig-backup.d/{gateway,notify}.toml;
/etc/rig-backup/config.toml (written once). The timers are enabled only after the repository host has enrolled this host
(`rig-backup enroll --host gateway --via "pct exec 104 --"` on serv1): re-run this script with --apply afterwards.

A file is touched only when it does not exist (all of this host's files are new); the 'to' md5 means "already installed"; anything else is drift
and NOTHING is written. Writes only with --apply.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import os

SLUG = "state-backup"
HOST = "gateway"

DIRS = [("/etc/rig-backup", 0o700), ("/var/lib/rig-backup", 0o700), ("/etc/rig-backup.d", 0o755)]
PACKAGES = [("restic", "restic")]
REQUIRE = [("/usr/local/bin/rig-notify", "84fe5c1ceb71901da24794034f520623")]       # origin/main's: --severity critical

# (repo path, live path, 'from' md5 = the live file now (None: a new file), mode, create-only)
FILES = [
    ("devtools-stacks/host-scripts/rig-backup", "/usr/local/bin/rig-backup", "092ad98a1b3cf9e7e1bfc3fab5502d06", 0o755, False),
    ("devtools-stacks/host-scripts/rig-backup.service", "/etc/systemd/system/rig-backup.service", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup.timer", "/etc/systemd/system/rig-backup.timer", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup-verify.service", "/etc/systemd/system/rig-backup-verify.service", None, 0o644, False),
    ("devtools-stacks/host-scripts/rig-backup-verify.timer", "/etc/systemd/system/rig-backup-verify.timer", None, 0o644, False),
    ("devtools-stacks/rig-backup.d/gateway.toml", "/etc/rig-backup.d/gateway.toml", None, 0o644, False),
    ("devtools-stacks/rig-backup.d/notify.toml", "/etc/rig-backup.d/notify.toml", None, 0o644, False),
    ("generated/config.toml", "/etc/rig-backup/config.toml", None, 0o600, True),
]

GENERATED = {
    "generated/config.toml": '''# rig-backup on %(host)s. Written once by rig/state-backup-%(host)s.py. `host`, `repository` and `rest_auth_file` are added by
# `rig-backup enroll` on the repository host; edit the rest freely, the install never rewrites this file.
password_file = "/etc/rig-backup/key"
''' % {"host": HOST},
}

AFTER = """
Installed (the timers are enabled once this host is enrolled). Now:
  1. rig-backup run --dry-run                    lists every component's files and size; writes nothing
  2. on serv1:  rig-backup enroll --host gateway --via "pct exec 104 --"        (creates the repository and login, delivers the key here)
  3. here:      re-run this script with --apply  (enables rig-backup.timer 02:40 and rig-backup-verify.timer)
  4. first backup, by hand:   rig-backup run       first restore check, by hand:   rig-backup verify
Rollback:  python3 this.py --rollback --apply
"""
