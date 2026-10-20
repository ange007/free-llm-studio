---
id: rig-host-2026-10-05-secret-files-are-world-readable-on-109-and-105
project: free-llm
source: measurement
severity: moderate
evidence:
  - "Backup design review 2026-10-05 (docs/research/2026-10-05-backup-design-review.md, section 3), read with ls/stat on the live hosts; no value was printed."
  - "VM 105: /opt/stacks/rclone/.env (the MEGA account name and password) is mode 0644; the project .env files of kontrl and vicus are 0647 or 0757
    (megaignored, inside the sync root); /opt/stacks/serverkit/.env is 0644; /root/.megaCmd/session is 0644 inside a 0700 /root."
  - "LXC 109: /root/.bridge-hook-token is 0644; the ntfy user database (/opt/stacks/ntfy/etc/user.db: users, ACLs, tokens) is 0644; /root/env-backups holds copies of
    the user projects' .env files at 0647 (2842 files)."
  - "restic preserves modes, and a restore elsewhere carries them along; rig-backup now restores every file of a secret-class entry 0600 whatever its mode was, but the
    sources stay as they are until this is fixed."
acceptance: "stat shows mode 0600 (or 0640 with a named group that needs it) on every file listed above, owner root, on 105 and 109; `rig-inventory` or a one-line find proves no
  other .env, *.key, *-token or session file under /opt/stacks, /root and /etc/litellm is group- or world-readable; each service that reads one of them still starts (a container
  that runs as another user needs its group, not 0644); proven by restarting nothing on 105 without the owner's consent, so the change is listed for him first."
generated_by: backup design review, filed with the state backup implementation
proposed_on: 2026-10-05
---

# Secret files are world-readable on 109 and 105

Found while reviewing the backup design; pre-existing, not caused by it. Any local user (and any room container that mounts the project tree) can read them today.

What to do: tighten the modes listed in the evidence, in this order of exposure: the MEGA password file, the project `.env` files inside the sync root (MEGA also
re-downloads files as 0600, which the app containers cannot read: see the mega-file-permissions note, so these need a group, not a blanket 0600), the bridge hook
token, the ntfy database, `/root/env-backups`. Do not print a value to prove it: `stat -c '%a %U:%G %n'` is the evidence.

Out of scope: rotating any credential (the owner decides; the local rig is not exposed outside the LAN), and the backup tool itself, which never copies a secret to a synced path.

## Merged from `rig-host-2026-10-05-secrets-readable-by-anyone-on-the-host`

Same finding, same review. What it added: the user projects' `.env` files are 0647 / 0757, and 0647 is also world-*writable*; the other stacks' `.env`
files on 105 have similar modes; `/root/keys.md` (109) is the only copy of what it holds. Owner policy stands: no key rotation, this is about who can read
and about a second copy. Its acceptance, kept here:
- each `.env` gets the narrowest mode under which its consumer still reads it, found by looking at who reads it first (done below);
- `rclone/.env` is 0600 root;
- `/root/keys.md` is covered by the encrypted state backup (it is: `devtools-stacks/rig-backup.d/bridge.toml`, class `secret`) and never copied in clear to a
  synced folder;
- a check reports any open file named `*.env`, `*key*` or `*token*` under the declared state paths, through the normal notice path.

## Status (branch of 2026-10-05, not yet applied on any host)

Measured (stat only, no value read), who reads what: the 109 files are read by root alone (bridge and ntfy containers run as root; the canvas hook state is
owned by uid 10001, which keeps it); the 105 stack `.env` files are read by `docker compose` for interpolation (root); a project `.env` is read by root in the app
containers (queue, scheduler, reverb, ssr: `user: 0:0`) and by php-fpm's worker `www-data` (uid 33), and edited by the rooms as uid 10001 - so the owner stays,
the group becomes `www-data`, the mode 0640. The tree's default ACL (`other::rwx`) is why every new file starts 0647.
- `rig/secret-files-are-narrow.py` (dry run by default, `--apply`, `--rollback`) sets the modes of the fixed files and of `/root/env-backups`, installs the
  three changed scripts, and runs the `.env` sweep.
- `shared-perms-guard` keeps the project `.env` files narrow from now on (`.env` rule, `secret-group`, `--secrets`, `--dry-run`); `env-backup` writes its copies
  0600 in a 0700 directory whatever the source mode was.
- `rig-backup run` names every secret-class file with a credential-looking name that is open to other users (critical notice kind `secret-modes:<host>`).
- Not done, deliberately: the default ACL itself (`other::rwx` on the Domains tree) - the rooms and the containers rely on it; the guard narrows only `.env`
  files, after the fact. A `.env` a room re-saves through a temporary file (0600) stays unreadable to php-fpm, as it always did; the guard does not widen it.
- The project `.env` change is the owner's file: the dry run lists each file with its old and new mode before anything is written.

## Closed 2026-10-11

Fixed by 9a80083f (archive) ('secret files are narrow'). Verified live, read-only: on 109 /root/.bridge-hook-token, /opt/stacks/ntfy/etc/user.db, /etc/openhands/app-server.env.retired and the canvas hooks-state/session.json are mode 0600 (the 2026-10-05 snapshot in /var/lib/rig/secret-files-are-narrow.json recorded them at 0644); a find for .env / *.key / *-token / session.json readable by group or other under /opt/stacks, /root and /etc/litellm on 109 returns only deny-db-reset.py.bak-token (a script backup, no secret), and the same find on 105 returns nothing.
