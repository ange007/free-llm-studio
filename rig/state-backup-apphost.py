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

def enrolled(ctx):
    return os.path.exists(ctx.path("/etc/rig-backup/key")) and os.path.exists(ctx.path("/etc/rig-backup/rest-auth"))


def timers_done(ctx):
    if not enrolled(ctx):
        return True                                  # nothing to enable until `rig-backup enroll` has delivered the key
    return all(ctx.run(["systemctl", "is-enabled", n]).returncode == 0 for n in ("rig-backup.timer", "rig-backup-verify.timer"))


def timers_do(ctx):
    systemd(ctx, ("systemctl", "enable", "--now", "rig-backup.timer", "rig-backup-verify.timer"))


def timers_undo(ctx):
    systemd(ctx, ("systemctl", "disable", "--now", "rig-backup.timer", "rig-backup-verify.timer"))


STEPS = list(globals().get("EXTRA_STEPS", [])) + [      # a host's own steps (apphost.part.py) come first
    {"label": "enable rig-backup.timer (02:40) and rig-backup-verify.timer (monthly) - only once this host is enrolled",
     "done": timers_done, "do": timers_do, "undo": timers_undo, "real_only": True, "needs_units": True},
]

# ---- the files this installer writes, embedded (raw strings, each starting after the newline that follows the opening quotes)
CONTENT = {
    "devtools-stacks/rig-core/rigcore/common/secretmask.py": r'''
"""`secretmask` - the one answer to "is this a secret, and how is it masked". Standard library only.

This file is `rigcore.common.secretmask` AND, byte for byte, `secretmask.py` beside every host script that has no rigcore (the gateway
host's `rig-unit-failed`, the app host's guards, `rig-notify` on every host): `devtools-stacks/rig-core/shared-copies.json` lists the
places and `tests/test_secretmask_2026_10_22.py` holds them equal. It is imported by bare name there, so it imports nothing of the rig.

    mask_text(text, values=())   `text` with each of `values` (the secrets in force) and every key-shaped string replaced by `•••`;
                            whitespace and length outside a hit are kept, so it is safe over a whole JSON body or a log line
    find(text)              the key-shaped strings in `text` (each cut at 24 characters): what the commit gate refuses
    SHAPES / PATTERNS       the table: (name, regex) pairs and the bare regexes. The CI greps, the commit gate and the maskers all read it
    PREFIXES                the key prefixes alone, for a reader that masks more loosely (`scrub`, which works on one sentence)

A shape is an unmistakable one: a provider's prefix plus the body length that provider issues, so a commit sha, a model id
(`xai-grok-4-fast`) or a script name (`sk-worktree-rooms`) is never touched. What the table cannot know is a secret that has no shape; those
are masked by value (`values`), which is why a caller that holds the gateway key, the bot token or the panel token passes them.

Why a table here and not in each script: eleven lists once stood in the rig (audit 2026-10-22, F5) and each missed what another had. The
panel's last guard lacked every provider shape but `sk-`, and `rig-notify` masked nothing.
"""
import re

MASK = "•••"
KNOWN_MIN = 12            # a shorter "secret" would mask ordinary words; none of this rig's keys is that short

# Key prefixes (each followed by `-` or `_`), for a reader that masks by prefix alone on short, free text.
PREFIXES = ("sk", "nvapi", "gsk", "xai", "hf", "ghp", "gho", "ghs", "ghu", "ghr", "csk", "pplx", "fw", "r8", "glpat", "xox[abprs]")

BOT_TOKEN = r"[0-9]{6,}:[A-Za-z0-9_\-]{30,}"      # `<bot id>:<35 characters>`; the panel's settings accept exactly this shape too
_B = r"(?<![A-Za-z0-9])"                                   # a key does not start inside a longer word: `task-`, `risk-` never match `sk-`
SHAPES = (
    # OpenAI, OpenRouter (`sk-or-v1-`), Anthropic (`sk-ant-api03-`), the gateway's own. Up to three short segments, then a run of 20+ characters
    # with no hyphen: the rig's task ids start `sk-run-...` and `sk-worktree-...` and are all short hyphenated words, so they never match.
    ("sk key", _B + r"sk-(?:[A-Za-z0-9]{1,12}-){0,3}[A-Za-z0-9_]{20,}[A-Za-z0-9_\-]*"),
    ("stripe key", _B + r"[spr]k_live_[A-Za-z0-9]{8,}"),
    ("nvidia key", _B + r"nvapi-[A-Za-z0-9_\-]{20,}"),
    ("groq key", _B + r"gsk_[A-Za-z0-9]{20,}"),
    ("xai key", _B + r"xai-[A-Za-z0-9]{20,}"),
    ("hugging face key", _B + r"hf_[A-Za-z0-9]{20,}"),
    ("github token", _B + r"gh[pousr]_[A-Za-z0-9]{20,}"),
    ("github pat", _B + r"github_pat_[A-Za-z0-9_]{20,}"),
    ("gitlab token", _B + r"glpat-[A-Za-z0-9_\-]{20,}"),
    ("cerebras / perplexity / fireworks / replicate key", _B + r"(?:csk-|pplx-|fw_|r8_)[A-Za-z0-9]{20,}"),
    ("slack token", _B + r"xox[abprs]-[A-Za-z0-9\-]{10,}"),
    ("google key", _B + r"AIza[A-Za-z0-9_\-]{20,}"),
    ("aws key id", _B + r"(?:AKIA|ASIA)[0-9A-Z]{16}(?![A-Za-z0-9])"),
    ("bearer header", r"(?i:\bBearer)\s+[A-Za-z0-9._~+/=\-]{20,}"),
    ("telegram bot token", _B + BOT_TOKEN),
    # The header of a private key, the base64 lines after it (32+ characters each, so prose after a bare header is left alone; a JSON-escaped
    # `\n` counts as a line break and a quote ends the run) and the END line when it is there.
    ("private key block", r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:(?:\s|\\[nr])*[A-Za-z0-9+/=]{32,})*(?:(?:\s|\\[nr])*-----END [A-Z ]*PRIVATE KEY-----)?"),
)
PATTERNS = tuple(pattern for _name, pattern in SHAPES)       # bare regex strings, no capturing group: `re.findall` returns whole hits
_COMPILED = tuple(re.compile(pattern) for pattern in PATTERNS)
# The same table as ONE `grep -P` pattern, for the scans that read a tree (the CI check, the publish scripts): every shape but the bearer
# header, which is prose in a source file. `rig/key-shapes.pcre` and the two inline copies are held equal to it by tests/test_secretmask_2026_10_22.py.
GREP_PCRE = "|".join(pattern for name, pattern in SHAPES if name != "bearer header")


def mask_values(text, values=()):
    """`text` with each of `values` (exact match, at least `KNOWN_MIN` long, longest first) replaced by `MASK`."""
    out = str(text if text is not None else "")
    for value in sorted({str(v) for v in (values or ()) if v and len(str(v)) >= KNOWN_MIN}, key=len, reverse=True):
        out = out.replace(value, MASK)
    return out


def mask_shapes(text):
    """`text` with every key-shaped string replaced by `MASK`."""
    out = str(text if text is not None else "")
    for shape in _COMPILED:
        out = shape.sub(MASK, out)
    return out


def mask_text(text, values=()):
    """`text` with the secrets in force (`values`) and every key-shaped string replaced by `MASK`; whitespace and length outside a hit are kept."""
    return mask_shapes(mask_values(text, values))


def find(text):
    """The key-shaped strings in `text`, each cut at 24 characters: what the commit gate refuses (empty means none)."""
    text = str(text if text is not None else "")
    return [hit[:24] for shape in _COMPILED for hit in shape.findall(text)]


# Secret-shaped FILE names (design 2026-10-25 project sources and sync, 3.5): what a guard narrows to owner + group (never other users), what
# a sync to a third-party storage never carries, what a check lists as a finding when it is open to others. A name, not a path; fnmatch shapes.
FILE_SHAPES = (".env", ".env.*", "*.env", "*.key", "*.pem", "id_*", "keys.md")
# Names of those shapes that hold nothing secret: an example file, an ssh public key. A `*.key` stays in even when it is a public half (an
# oauth-public.key open to others can be REPLACED, and the app then trusts tokens somebody else signed).
FILE_NOT_SECRET = ("*example*", "*.pub")


def _name_glob(shapes):
    """One regex for a tuple of name shapes (`*` any run of characters, everything else literal)."""
    return re.compile("^(?:%s)$" % "|".join(re.escape(shape).replace(r"\*", ".*") for shape in shapes))


_SECRET_NAME, _NOT_SECRET_NAME = _name_glob(FILE_SHAPES), _name_glob(FILE_NOT_SECRET)


def is_secret_file(name):
    """True when the file NAME has a secret's shape (`FILE_SHAPES`) and is not an example or an ssh public key (`FILE_NOT_SECRET`)."""
    name = str(name or "")
    return bool(_SECRET_NAME.match(name)) and not _NOT_SECRET_NAME.match(name)
''',
    "devtools-stacks/litellm/rig-notify": r'''
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tell a human. One channel, used by every guard, with a self-test - because a silent guard is no guard.

Reads `TG_BOT_TOKEN` and `TG_ALLOWED_CHATS` from /etc/litellm/.env (0600). A chat may be written as
`<chat_id>` or `<chat_id>:<thread_id>`, the second form for a forum topic.

ONE destination (owner, 2026-09-24). TG_ALLOWED_CHATS is the allow-list of who may talk to the bot, not a
broadcast list: sending to every entry gave the owner each alert twice (2 entries - the private chat and a
group with no topic, which lands in General). A notice goes to the panel's `notify_chat` (a chat, or
`chat:topic`), else the group in TG_ALLOWED_CHATS, else its first entry - never to all of them. In a chat
with topics the notice goes to the RIG TOPIC (the panel's `rig_topic`, made by the bridge and carried to every
host with the settings), never to the chat's General: until that setting exists the notice waits in the queue
(`queue.json`, capped at QUEUE_MAX) and goes out when it arrives.
`--to CHAT_ID` (repeatable, or comma-separated) and `TG_TEST_CHATS` (environment, or the env file) override
the destination without touching any hold/collapse decision - so a verification pass, or a live
`--self-test`, can be pointed at a throwaway chat. `--to` wins over `TG_TEST_CHATS`.

The notices file comes first (rig-panel-2026-09-24-an-alert-with-no-telegram-reaches-nobody-and-leaves-no-
trace). Measured at 6467fc9: with `TG_BOT_TOKEN` or the chat list empty this program returned 1 before
the notices file or the queue ever ran, and most of its 21 callers pass `--quiet` - so on a rig
without Telegram an OOM-killed gateway unit, the NFS reclaim guard, the Prisma engine runaway, dead lanes,
paid routing and rolled-back updates vanished with no trace at all. Telegram is optional; the panel is the
primary surface. So every message is now appended to a local notices file BEFORE any Telegram decision:

  {"v": 1, "id", "at", "iso", "host", "source", "category", "severity", "kind", "dedup", "text",
   "telegram": "pending"}

and, once the Telegram leg has decided, a second line with the same `id` and what happened to it there:

  {"v": 1, "id", "at", "telegram": sent|failed|duplicate|held|queued|muted|off|not-configured|ntfy, "detail"}

A message queued for quiet hours gets its "sent" line when the digest carrying it is delivered. The panel
(`review-server` `/api/dash/notices`) folds the two lines into one row. The file is `NOTICES` in
`/etc/rig-notify.conf` (default `/var/lib/rig-notify/notices.jsonl`), trimmed in place to its newest half
once it passes 512 KB, and never holds anything older than 30 days after a trim. `HOST` in the same file
names the host in the panel (default: the node name). A call that arrives through `pct exec` from the
hypervisor (PPid 0 inside the container) is recorded as host `hypervisor`, because that is where it was
said; `--origin HOST` names it explicitly. The source is `--source NAME`, else the calling script's name
read from the process tree, else the systemd unit.

The panel's settings steer the push leg on EVERY host and never the notices file. They are the settings
registry's store, `/var/lib/rig/settings.json`: the panel writes it on the devtools host, and elsewhere
litellm-usage-push carries a copy to the same path every 15 minutes. Absent: Telegram, every category on, no
quiet hours. `platform: none` = notices file only; `platform: ntfy` posts to ntfy instead of Telegram.
Every notice has a category (`--category`/`--event`, else SOURCE_CATEGORY by its source, else the script
named at the head of its text, else `infra`); `notify_<category>: false` mutes its Telegram leg, and the
row says `muted` - except a critical notice (below), which a muted category never silences. Categories: models holds rooms reviews worktrees overseer sites updates routing infra
security, plus `replies` (an answer to a command), which has no switch.

Quiet hours are the panel's too: `quiet_hours` (default off), `quiet_from`/`quiet_to` (HH:MM, Europe/Kyiv),
Inside them the Telegram leg is written to `/var/lib/rig-notify/queue.json` instead of
sent; a critical notice (`--severity critical`, or CRITICAL_SOURCES/CRITICAL_TEXT: the gateway down or
OOM-killed, the NFS deadlock guard, the runaway engine, a rolled-back update) goes out alone, always: it
ignores the category mute and the quiet hours, and also the fold below. Its only limit is one per
incident key (`--kind`, else the text's folded shape) per hour, `critical.json` in the state directory. `--self-test` is never queued. The queue goes out as one digest (split only if Telegram's
~4096-char limit requires it) on the first call after the window - at the latest the `--flush` that
litellm-usage-push runs on every host every 15 minutes. Each entry keeps its own timestamp, so the digest
reads as a timeline. A chunk that fails to send stays queued.

One notice per event (docs/research/2026-10-11-one-door-for-telegram.md, section 6). A notice's fold key is
(destination, `--kind`), else (destination, the text's folded shape). The first occurrence is sent; a repeat inside
24 h of that first one is NOT sent - `merge_or_append()` counts it on the first one's row (`repeats`, `last_at`, which
the panel shows) and `fold` is the answer. A notice whose wording changed in substance is a new row and is sent. A row
whose Telegram leg failed is not folded into: the repeat is the retry. Measured 2026-10-10: `room-outcome-audit` sent
384 notices to Telegram in one day, mostly repeats of the same stranded rooms, because the old text-hash window
(`recent()`, 30 min) and the third-occurrence counter (`hold_kind()`, `kinds.json`) never closed for a subject that
repeats every few minutes; both are gone. `--urgent` and `--self-test` skip the fold, not the quiet hours; a
critical notice keeps its own hourly rule above. `RIG_NOTIFY_TELEGRAM=off` in the environment switches the Telegram leg off for one call, for
tests, without touching the token.

Options: `--quiet`, `--urgent`, `--silent` (deliver without a sound; a critical notice ignores it), `--to CHAT`, `--self-test`, `--flush`; `--source NAME`, `--kind KEY` (the
panel's grouping label and the subject a repeat folds under), `--category NAME` (`--event` is the same),
`--origin HOST`, `--severity warning|urgent|critical`, `--room CID` / `--task KEY` (the notice is about a room or a
task: on 109 it goes to that task's topic through the bridge's spool, below; on a host with no bridge it goes to the rig
topic, named by `[cid8]`/`[task]`), `--markdown` (try Telegram Markdown, resend plain if refused),
`--ntfy` (also post to ntfy, for the callers that always did), `--title T`/`--tags T` (ntfy headers),
`--json` (one machine-readable line at the end), `--dry-run` (say what would happen, write and send nothing).
(`--no-hold` of the older callers is ignored: every notice folds.)

The spool (109 only, where `/root/.openhands-canvas` - the bridge's `/canvas` - exists). A room or task notice is not
posted by this program: it is written as one file `{id, text, dest: {scope, id}, kind, severity, at}` (tmp + rename,
root, 0644) into `notify-spool/` there, and the bridge sends it through its own door (`bridge.tg`: the task's topic, made
once, revived if closed or deleted), paced, at most 10 per pass. The spool holds at most 200 files and 512 KB: past
that the oldest are removed and one line per destination says how many ("N older notices ... were dropped").
The bridge writes what became of each file to `notify-spool/outcomes.jsonl`; this program copies those lines into
its own notices file on every call (and so at the latest on the 15-minute `--flush`), because the bridge cannot
write that file. The row then reads sent, failed or no-topic like any other. `--to` and quiet hours bypass the spool.

Exit codes: 0 kept - recorded, and Telegram sent it, or deliberately did not (duplicate, held, queued,
muted, not configured, switched off); 3 recorded, but a configured Telegram leg failed; 1 kept nowhere (the
notices file could not be written and Telegram did not take it); 2 usage. No chat id and no token is ever
printed.
"""
import fcntl
import hashlib
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# secretmask.py (one repo file, rigcore/common/secretmask.py, byte for byte) sits beside this tool or in a shared library directory of the host.
# A notice is a message that leaves the host: it passes the one masking function before anything records or sends it.
for _lib in (os.path.dirname(os.path.abspath(__file__)), "/usr/local/lib", "/usr/local/lib/free-llm", "/etc/litellm"):
    if os.path.isfile(os.path.join(_lib, "secretmask.py")) and _lib not in sys.path:
        sys.path.append(_lib)
try:
    import secretmask
except ImportError:                      # a guard that cannot tell is no guard: the notice still goes, and says its text was not masked
    secretmask = None

ENV = os.environ.get("LITELLM_ENV", "/etc/litellm/.env")
STATE_DIR = os.environ.get("RIG_NOTIFY_STATE_DIR", "/var/lib/rig-notify")   # tests point this elsewhere
SPOOL = os.environ.get("RIG_NOTIFY_SPOOL", "/root/.openhands-canvas/notify-spool")   # the bridge's /canvas/notify-spool; tests point this elsewhere
SPOOL_FILES = 200                                    # at most this many files waiting for the bridge ...
SPOOL_BYTES = 512 * 1024                             # ... and this many bytes; past it the oldest fold into one line per destination
SPOOL_SEEN = os.path.join(STATE_DIR, "spool-seen.json")   # `at` of the newest bridge outcome already copied into the notices file
QUEUE = os.path.join(STATE_DIR, "queue.json")
QUEUE_MAX = 200                                      # held notices kept; past it the oldest fold into one "N dropped" line
FORUM = os.path.join(STATE_DIR, "forum.json")        # chat -> [is it a forum, when asked]; a send with no topic into one is General
DIGEST_PACE = float(os.environ.get("RIG_NOTIFY_PACE", "1.1"))   # seconds between the messages of one flush
CRITICAL = os.path.join(STATE_DIR, "critical.json")   # incident key -> when its critical notice last went out
CRITICAL_EVERY = 3600                                # at most one critical notice per incident key per hour
CONF = os.environ.get("RIG_NOTIFY_CONF", "/etc/rig-notify.conf")
NTFY_URL = os.environ.get("PANEL_NTFY", "http://localhost:8934/openhands")
NOTICES_MAX = 512 * 1024     # bytes; past this the file is trimmed to its newest half
NOTICES_DAYS = 30            # and nothing older than this survives a trim
TEXT_MAX = 16000             # one notice's text in the file; Telegram gets it in parts
TG_PART = 3900               # under Telegram's 4096 UTF-16 limit


def conf_value(name):
    """One `KEY=VALUE` from /etc/rig-notify.conf, or "" - the file is optional."""
    try:
        for line in io.open(CONF, encoding="utf-8"):
            line = line.strip()
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


NOTICES = os.environ.get("RIG_NOTIFY_NOTICES") or conf_value("NOTICES") or "/var/lib/rig-notify/notices.jsonl"
HOST = os.environ.get("RIG_NOTIFY_HOST") or conf_value("HOST") or os.uname().nodename
# rig-host-2026-09-29-the-notice-feed-repeats-itself: a notice about the same subject folds into one row
# in the notices FILE for this long, and (one door for Telegram, stage 4) a folded repeat is not sent to
# Telegram either: the fold IS the repeat control. Measured live: `room-outcome-audit` sent 73 separate rows in ~22 h for
# one room (`3e0b594c`, task `kontrl-tariff-34-benefits-not-editable`) because it calls `--no-hold` (it
# means to decide Telegram for itself) and every call still landed as a brand-new line in the file - the
# file had no dedup of its own at all, `--no-hold` or not. A caller that names a stable `--kind` (a
# subject: a room, a task, a host) now folds a repeat of that subject inside this window into the
# existing row (`repeats` + `last_at`) instead of adding another one; only a longer gap, or the text
# actually changing in substance (`fold`, below), starts a fresh row.
REPEAT_MERGE_WINDOW = 24 * 3600
NOT_TOLD = ("failed", "no-topic")    # a row whose last Telegram outcome is one of these is not folded into: nobody heard it

# Quiet hours are the panel's setting now (owner, 2026-09-24): `quiet_hours` on/off (default OFF),
# `quiet_from`/`quiet_to` as HH:MM in Europe/Kyiv. Inside them a notice's Telegram
# leg is queued for one digest when they end - except a critical one, which always goes out. The notices file records everything regardless. The old env pair
# `RIG_NOTIFY_QUIET_FROM_UTC`/`_TO_UTC` is honoured only when set explicitly, and only when the panel's
# settings do not say anything about quiet hours.
QUIET_ENV = (os.environ.get("RIG_NOTIFY_QUIET_FROM_UTC"), os.environ.get("RIG_NOTIFY_QUIET_TO_UTC"))
QUIET_TZ = "Europe/Kyiv"
QUIET_DEFAULT = ("23:00", "08:00")   # the settings page's own defaults for quiet_from / quiet_to

# The panel's settings reach every host as one file, the registry's store: on the devtools host it is the panel's own;
# elsewhere litellm-usage-push carries a copy every 15 minutes (the direction the rig's transports already run).
SETTINGS = os.environ.get("RIG_NOTIFY_SETTINGS", "/var/lib/rig/settings.json")

# Every notice carries a category, and the panel's `notify_<category>` switch decides its Telegram leg on
# every host. `replies` (the answer to a command someone just typed) has no switch.
CATEGORIES = ("models", "holds", "rooms", "reviews", "worktrees", "overseer", "sites", "updates",
              "routing", "infra", "security")
SOURCE_CATEGORY = {
    # gateway
    "rig-unit-failed": "infra", "litellm-engine-watch": "infra", "litellm-snapshot": "infra",
    "litellm-reload": "infra", "model-guard": "models", "model-repair": "models", "model-refusals": "models",
    "model-health": "models", "quality-index-build": "models", "model-daily-cap": "routing",
    "model-autoroute": "routing", "model-plan": "routing", "litellm-unpin": "routing", "rig-run": "replies",
    # hypervisor
    "rig-vhost-nfs-guard": "infra", "rig-pvestatd-probe": "infra", "rig-mega-mount-guard": "infra",
    "rig-gateway-watch": "infra", "rig-host-memory": "infra", "rig-notify-unit-failed": "infra",
    "rig-hv-pull": "updates", "rig-update": "updates", "rig-carry-tools": "security",
    # devtools
    "stack-update": "updates", "stack-update.sh": "updates", "mega-revert-watch": "infra",
    "shared-checkout-write-watch": "rooms", "rig-autodispatch": "rooms", "rig-idle-alarm": "rooms",
    "room-outcome-audit": "rooms", "oh-conversation-monitor": "rooms", "canvas-lane-follow": "holds",
    "model-watch-notify": "models", "sk-worktree-rooms": "worktrees", "rig-overseer": "overseer",
    "site-watch": "sites",
}
# Critical: the few things worth waking somebody for even inside quiet hours - the gateway down or
# OOM-killed, the NFS reclaim deadlock guard, the runaway Prisma engine, an update that was rolled back.
CRITICAL_SOURCES = ("rig-gateway-watch", "rig-vhost-nfs-guard", "rig-pvestatd-probe", "litellm-engine-watch")
CRITICAL_TEXT = re.compile(r"OOM-KILLED|FAILED and was rolled back|rolled back to snapshot|"
                           r"gateway (is )?(down|not answering)|NFS reclaim|vhost worker", re.I)
# Telegram's own limit is 4096 UTF-16 code units; this stays well under it in plain bytes/chars so a
# digest chunk never has to be split again by `send()` itself.
DIGEST_LIMIT = 3500


def env_value(name):
    try:
        for line in io.open(ENV, encoding="utf-8"):
            if line.startswith(name + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


def masked(text):
    """`text` with the bot token, the gateway key and every key-shaped string taken out (`secretmask.mask`). Without the module on this
    host the text goes as it is, with a first line saying so: the notice is worth more than the silence, and the gap is not hidden."""
    if not text:
        return text
    if secretmask is None:
        return "(secretmask.py is missing on this host: this text is not masked) " + text
    return secretmask.mask_text(text, [env_value("TG_BOT_TOKEN"), env_value("LITELLM_MASTER_KEY")])


def critical_due(key):
    """May a critical notice for this incident key reach the chat now? Once per `CRITICAL_EVERY`, whatever the
    category switch or the quiet hours say; the clock starts only when a send succeeds (critical_sent), so a
    Telegram outage does not spend the hour."""
    return time.time() - float(_read(CRITICAL).get(key) or 0) >= CRITICAL_EVERY


def critical_sent(key):
    now = time.time()
    book = {k: v for k, v in _read(CRITICAL).items() if isinstance(v, (int, float)) and now - v < CRITICAL_EVERY}
    book[key] = now
    _write(CRITICAL, book)


def _read(path):
    try:
        found = json.load(io.open(path, encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _read_list(path):
    try:
        found = json.load(io.open(path, encoding="utf-8"))
        return found if isinstance(found, list) else []
    except (OSError, ValueError):
        return []


def _write(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with io.open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(data, fh)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(path + ".tmp", path)
    except OSError:
        pass


def kind_of(text):
    """What *sort* of failure this is, with everything that differs between two of the same removed.

    `rig-notify@.service` sends the failed unit's last six journal lines, so one root cause produces a
    different string every time it fires and an exact-text comparison never matches. The
    difference is always digits - a clock, a pid, a duration, a count - so a run of them becomes `#` and
    the two messages become one kind. The unit name, the exception class and the words survive, which is
    what actually distinguishes one failure from another.
    """
    folded = re.sub(r"0x[0-9a-fA-F]+", "#", text)
    folded = re.sub(r"\d+", "#", folded)
    folded = re.sub(r"\s+", " ", folded).strip()[:400]
    return hashlib.sha256(folded.encode("utf-8")).hexdigest()[:16]


DELIVERED = []               # message_id of everything this run actually put in a chat (never the chat id)


def _send_one(token, chat, text, markdown, silent=False):
    thread = ""
    if ":" in chat:
        chat, thread = chat.split(":", 1)
    fields = {"chat_id": chat, "text": text, "disable_web_page_preview": "true"}
    if silent:
        fields["disable_notification"] = "true"        # delivered without a sound (`--silent`: a report the owner reads when he looks)
    if thread.strip().isdigit():
        fields["message_thread_id"] = thread.strip()
    if markdown:
        fields["parse_mode"] = "Markdown"
    body = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request("https://api.telegram.org/bot%s/sendMessage" % token, data=body)
    try:
        answer = json.loads(urllib.request.urlopen(request, timeout=20).read().decode("utf-8"))
        if answer.get("ok"):
            DELIVERED.append((answer.get("result") or {}).get("message_id"))
            return ""
        return str(answer.get("description") or "refused")[:120]
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = json.loads(error.read().decode("utf-8")).get("description") or ""
        except Exception:                                         # noqa: BLE001
            detail = ""
        return ("HTTP %s %s" % (error.code, detail))[:120]
    except Exception as error:                                    # noqa: BLE001
        return str(error).replace(token, "<token>")[:120] if token else str(error)[:120]


def parts_of(text, limit=TG_PART):
    """Split on line boundaries so a long report arrives whole, in order, and no table breaks mid-row."""
    if len(text) <= limit:
        return [text]
    out, current = [], ""
    for line in text.split("\n"):
        piece = line if len(line) <= limit else line[:limit]
        if current and len(current) + len(piece) + 1 > limit:
            out.append(current)
            current = piece
        else:
            current = (current + "\n" + piece) if current else piece
    if current:
        out.append(current)
    return out or [""]


def send(token, chat, text, markdown=False, silent=False):
    """One message (in parts if it is long). "" on success or the reason it failed; ids land in DELIVERED.

    `markdown`: the callers that used to post with parse_mode=Markdown keep it, and a message Telegram
    refuses to parse is sent again as plain text - the text matters, the formatting does not.
    `silent`: Telegram's disable_notification - the message arrives, the phone does not ring.
    """
    for part in parts_of(text):
        problem = _send_one(token, chat, part, markdown, silent)
        if problem and markdown:
            problem = _send_one(token, chat, part, False, silent)
        if problem:
            return problem
    return ""


# ───────────────────────────── quiet hours ─────────────────────────────

def _minutes(value):
    """"HH:MM" -> minutes after midnight, or None."""
    found = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(value or ""))
    if not found or int(found.group(1)) > 23 or int(found.group(2)) > 59:
        return None
    return int(found.group(1)) * 60 + int(found.group(2))


def quiet_status(settings=None, now=None):
    """(in quiet hours now?, a sentence describing the window and the current time).

    The panel's `quiet_hours`/`quiet_from`/`quiet_to` (Europe/Kyiv) decide; off when the panel says
    nothing, unless the old UTC env pair is set explicitly. A `FROM > TO` window crosses midnight, so
    "quiet" is either side of midnight rather than between two clock times in order.
    """
    settings = settings or {}
    now = now or time.time()
    if "quiet_hours" in settings:
        if not settings.get("quiet_hours"):
            return False, "quiet hours are off in the panel settings"
        # The page shows its schema defaults for a value nobody changed, and stores only what changed -
        # measured 2026-09-24: settings.json held `quiet_hours: true` and no window at all. So the same
        # defaults apply here, or the switch the owner turned on would do nothing.
        window = (settings.get("quiet_from") or QUIET_DEFAULT[0], settings.get("quiet_to") or QUIET_DEFAULT[1])
        start, end = _minutes(window[0]), _minutes(window[1])
        if start is None or end is None or start == end:
            return False, "quiet hours are on but %r-%r is not a window - treated as off" % window
        try:
            from zoneinfo import ZoneInfo
            import datetime
            local = datetime.datetime.fromtimestamp(now, ZoneInfo(QUIET_TZ))
            zone = QUIET_TZ
        except Exception:                                         # noqa: BLE001 - no tzdata: say so, use UTC
            import datetime
            local = datetime.datetime.fromtimestamp(now, datetime.timezone.utc)
            zone = "UTC (no tzdata for %s)" % QUIET_TZ
        here = local.hour * 60 + local.minute
        quiet = (here >= start or here < end) if start > end else (start <= here < end)
        desc = "%s-%s %s, now %02d:%02d" % (window[0], window[1], zone, local.hour, local.minute)
        return quiet, desc
    if QUIET_ENV[0] and QUIET_ENV[1]:
        start, end, utc = int(QUIET_ENV[0]), int(QUIET_ENV[1]), time.gmtime(now)
        quiet = (utc.tm_hour >= start or utc.tm_hour < end) if start > end else (start <= utc.tm_hour < end)
        return quiet, "%02d:00-%02d:00 UTC (environment), now %02d:%02d UTC" % (
            start, end, utc.tm_hour, utc.tm_min)
    return False, "no quiet hours set"


def queue_add(text, nid=""):
    """Hold a message for the digest instead of sending it now. Its own timestamp travels with it, so the
    digest can say *when* it happened rather than only when it was finally told. `nid` is its notice id, so
    the digest can mark the panel's row delivered when it finally goes out."""
    items = _read_list(QUEUE)
    items.append({"at": time.time(), "text": text, "nid": nid})
    if len(items) > QUEUE_MAX:
        # Bounded: a queue that waits for something that never comes (no quiet hours end, no rig topic) must not grow
        # for ever. The oldest fold into ONE line that says how many went; their panel rows say so too.
        old, items = items[:len(items) - QUEUE_MAX + 1], items[len(items) - QUEUE_MAX + 1:]
        gone = sum(int(entry.get("dropped") or 1) for entry in old)
        for entry in old:
            if entry.get("nid"):
                outcome(entry["nid"], "failed", "dropped: more than %d notices were held" % QUEUE_MAX)
        items.insert(0, {"at": old[0].get("at") or time.time(), "dropped": gone, "nid": "",
                         "text": "%d older held notice(s) were dropped: only the newest %d are kept" % (gone, QUEUE_MAX)})
    _write(QUEUE, items)
    return len(items)


def _digest_chunks(items):
    """[(chunk text, the items it covers), ...] - one chunk unless Telegram's length limit forces more.

    A whole entry is never split across two chunks; only a single entry longer than the limit on its own
    is hard-truncated, and that is noted in the text rather than done silently.
    """
    lines = []
    for item in items:
        stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(float(item.get("at") or 0)))
        line = "[%s] %s" % (stamp, str(item.get("text") or "")[:800])
        if len(line) > DIGEST_LIMIT - 120:
            line = line[:DIGEST_LIMIT - 140] + " …[truncated]"
        lines.append(line)

    groups, cur_lines, cur_items, cur_len = [], [], [], 0
    for line, item in zip(lines, items):
        added = len(line) + 1
        if cur_lines and cur_len + added > DIGEST_LIMIT - 120:
            groups.append((cur_lines, cur_items))
            cur_lines, cur_items, cur_len = [], [], 0
        cur_lines.append(line)
        cur_items.append(item)
        cur_len += added
    if cur_lines:
        groups.append((cur_lines, cur_items))

    total = len(groups)
    out = []
    for i, (part_lines, part_items) in enumerate(groups, 1):
        header = ("quiet-hours digest, %d message(s) held while notifications were paused:" % len(part_items)
                   if total == 1 else
                   "quiet-hours digest, part %d/%d, %d message(s) held while notifications were paused:"
                   % (i, total, len(part_items)))
        out.append((header + "\n" + "\n".join(part_lines), part_items))
    return out


def flush_queue(token, chats, quiet_flag):
    """Send whatever is queued, oldest first, as one digest (or a few, only if length forces it).

    A chunk that reaches nobody stays in the queue for the next call that flushes - "never silently drop
    information a person would want" applies to the digest itself, not only to the messages inside it.
    Bypasses the fold on purpose: it already decided, when each entry was queued, that
    it was worth telling a human. This only decides *when* that lands.
    """
    items = _read_list(QUEUE)
    if not items:
        return
    items.sort(key=lambda entry: float(entry.get("at") or 0))
    remaining = list(items)
    delivered_count = 0
    for index, (chunk_text, part_items) in enumerate(_digest_chunks(items)):
        if index:
            time.sleep(DIGEST_PACE)                # a backlog is a few messages a second apart, not a burst Telegram answers with 429
        delivered = False
        for number, chat in enumerate(chats, 1):
            problem = send(token, chat, chunk_text)
            if not problem:
                delivered = True
            elif not quiet_flag:
                print("  chat #%d not delivered (queued digest): %s" % (number, problem))
        if delivered:
            delivered_count += len(part_items)
            for entry in part_items:
                if entry in remaining:
                    remaining.remove(entry)
                if entry.get("nid"):
                    outcome(entry["nid"], "sent", "in the quiet-hours digest")
            _write(QUEUE, remaining)          # persisted per chunk, so a crash mid-flush loses nothing
    if not quiet_flag:
        print("flushed %d queued message(s) from quiet hours in %d Telegram message(s) (%d left for next time)"
              % (delivered_count, len(DELIVERED), len(remaining)))


# ───────────────────────────── the notices file ─────────────────────────────

def _trim(path):
    """Keep the file bounded: past NOTICES_MAX, keep the newest half and nothing older than NOTICES_DAYS.

    In place (temp + rename) rather than rotated to a `.1`, so the one file a carrier moves is always the
    whole story that is kept. Called with the lock held.
    """
    try:
        if os.path.getsize(path) <= NOTICES_MAX:
            return
        lines = io.open(path, encoding="utf-8", errors="replace").read().splitlines(True)
    except OSError:
        return
    cutoff = time.time() - NOTICES_DAYS * 86400
    kept, size = [], 0
    for line in reversed(lines):
        try:
            if float(json.loads(line).get("at") or 0) < cutoff:
                break
        except ValueError:
            continue
        size += len(line.encode("utf-8"))
        if size > NOTICES_MAX // 2:
            break
        kept.append(line)
    kept.reverse()
    try:
        with io.open(path + ".tmp", "w", encoding="utf-8") as fh:
            fh.writelines(kept)
        os.chmod(path + ".tmp", 0o644)
        os.replace(path + ".tmp", path)
    except OSError:
        pass


def append_notice(row):
    """One JSON line onto the notices file. True if it is on disk. Never raises."""
    if DRY_RUN:
        return True
    try:
        os.makedirs(os.path.dirname(NOTICES), exist_ok=True)
        line = json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
        with io.open(NOTICES + ".lock", "a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            fresh = not os.path.exists(NOTICES)
            with io.open(NOTICES, "a", encoding="utf-8") as fh:
                fh.write(line)
                fh.flush()
                os.fsync(fh.fileno())
            if fresh:
                os.chmod(NOTICES, 0o644)
            _trim(NOTICES)
        return True
    except OSError as error:
        print("rig-notify: could not write the notices file %s: %s" % (NOTICES, str(error)[:100]),
              file=sys.stderr)
        return False


def merge_or_append(row):
    """(written?, folded?): append `row` to the notices file - or, if it repeats the same subject inside
    REPEAT_MERGE_WINDOW of that row's FIRST occurrence with unchanged content, fold it into the existing row
    instead of adding another one (`repeats` + `last_at`; rig-host-2026-09-29-the-notice-feed-repeats-itself).
    `folded` decides the Telegram leg: a repeat is counted, not sent (one door for Telegram, stage 4).

    "Same subject" is `(host, dedup)`; "unchanged content" is `fold` (the text's own folded shape,
    digits replaced - two calls whose only difference is a running number are the same fold). A caller
    with no stable `--kind` still gets this: its `dedup` is the fold itself, so a repeat of an unchanged
    message still merges, and a message whose *wording* actually changed still starts a fresh row. The window
    runs from the first occurrence, not the latest: a problem that repeats every few minutes is told again once
    a day, instead of never. A row whose Telegram leg failed (its last outcome line says so) is not folded
    into - the repeat is the retry. Locked the same way `append_notice()` is, and, unlike it, always a full
    read-modify-write - the file is capped at NOTICES_MAX (trimmed below) so this stays cheap.
    """
    if DRY_RUN:
        return True, False
    try:
        os.makedirs(os.path.dirname(NOTICES), exist_ok=True)
        with io.open(NOTICES + ".lock", "a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                lines = io.open(NOTICES, encoding="utf-8", errors="replace").read().splitlines(True)
            except OSError:
                lines = []
            now = float(row.get("at") or time.time())
            merged, said = False, {}
            for i in range(len(lines) - 1, -1, -1):
                try:
                    existing = json.loads(lines[i])
                except ValueError:
                    continue
                if not isinstance(existing, dict):
                    continue
                if "text" not in existing:                    # a telegram-outcome line: the latest of a row is met first
                    said.setdefault(existing.get("id"), existing.get("telegram"))
                    continue
                if existing.get("host") != row.get("host") or existing.get("dedup") != row.get("dedup"):
                    continue
                # The most recent row for this (host, dedup) is the only candidate worth reading - an
                # older one further back is stale by definition once this one has been looked at.
                if (now - float(existing.get("at") or 0) < REPEAT_MERGE_WINDOW and existing.get("fold") == row.get("fold")
                        and said.get(existing.get("id")) not in NOT_TOLD):
                    existing["repeats"] = int(existing.get("repeats") or 1) + 1
                    existing["last_at"] = round(now, 3)
                    existing["last_iso"] = row.get("iso")
                    lines[i] = json.dumps(existing, ensure_ascii=False, sort_keys=True) + "\n"
                    merged = True
                break
            if not merged:
                lines.append(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            with io.open(NOTICES + ".tmp", "w", encoding="utf-8") as fh:
                fh.writelines(lines)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(NOTICES + ".tmp", 0o644)
            os.replace(NOTICES + ".tmp", NOTICES)
            _trim(NOTICES)
        return True, merged
    except OSError as error:
        print("rig-notify: could not write the notices file %s: %s" % (NOTICES, str(error)[:100]),
              file=sys.stderr)
        return False, False


def outcome(nid, what, detail="", **where):
    """The Telegram leg's result for notice `nid`, as its own line (the notice line is already on disk). `where` is
    `chat`, `thread`, `message_ids` of a send that arrived - the same fields the bridge records for its own."""
    if nid:
        append_notice(dict({"v": 1, "id": nid, "at": round(time.time(), 3), "telegram": what,
                            "detail": str(detail)[:200]}, **where))


# ───────────────────────────── the bridge's spool (109) ─────────────────────────────

def spool_ready():
    """Is the bridge's state directory here? Only 109 has it; 104, the hypervisor and VM 105 know no rooms."""
    return os.path.isdir(os.path.dirname(SPOOL))


def _spool_files():
    try:
        return sorted(name for name in os.listdir(SPOOL) if name.endswith(".json") and not name.startswith("."))
    except OSError:
        return []


def spool_put(nid, text, dest, kind, severity):
    """Hand one notice to the bridge: a file `{id, text, dest, kind, severity, at}` (tmp + rename; the directory is
    root's, 0755, the file 0644 - the bridge only reads and removes). Bounded: past SPOOL_FILES or SPOOL_BYTES the oldest
    files are removed and ONE line per destination says how many went, so the spool never grows and nothing goes
    unsaid. Returns "" or why it could not."""
    now = time.time()
    try:
        os.makedirs(SPOOL, exist_ok=True)
        os.chmod(SPOOL, 0o755)
        names = _spool_files()
        sizes = {name: os.path.getsize(os.path.join(SPOOL, name)) for name in names}
        total, gone = sum(sizes.values()), {}

        def drop(name):
            nonlocal total
            old = _read(os.path.join(SPOOL, name))
            where = (old.get("dest") or {}).get("scope"), (old.get("dest") or {}).get("id")
            gone[where] = gone.get(where, 0) + int(old.get("dropped") or 1)
            total -= sizes[name]
            os.remove(os.path.join(SPOOL, name))
            return where

        while names and (len(names) + len(gone) + 1 > SPOOL_FILES or total + 2048 * (len(gone) + 1) > SPOOL_BYTES):
            drop(names.pop(0))
        for name in list(names):                       # an earlier "N dropped" line for the same destination joins the new one
            old = _read(os.path.join(SPOOL, name)) if gone else {}
            if old.get("dropped") and ((old.get("dest") or {}).get("scope"), (old.get("dest") or {}).get("id")) in gone:
                drop(name)
                names.remove(name)
        for (scope, ident), count in gone.items():
            _spool_write("%013d-dropped-%s" % (now * 1000 - 1, hashlib.sha256(str(ident).encode()).hexdigest()[:6]),
                         {"id": "", "text": "%d older notice(s) for this %s were dropped: the spool holds at most %d"
                          % (count, scope, SPOOL_FILES), "dest": {"scope": scope, "id": ident}, "kind": "spool-dropped",
                          "severity": "warning", "at": round(now, 3), "dropped": count})
        _spool_write("%013d-%s" % (now * 1000, nid[-6:]), {"id": nid, "text": text[:TEXT_MAX], "dest": dest, "kind": kind,
                                                            "severity": severity, "at": round(now, 3)})
        return ""
    except OSError as error:
        return str(error)[:100]


def _spool_write(stem, body):
    path = os.path.join(SPOOL, stem + ".json")
    _write(path, body)
    os.chmod(path, 0o644)


def import_outcomes():
    """Copy what the bridge says became of the spooled notices (`outcomes.jsonl`, written by the bridge, which cannot write
    this file) into the notices file as outcome lines. `spool-seen.json` remembers the newest `at` already copied, so a
    trim of the bridge's file cannot make a line come twice."""
    if DRY_RUN or not spool_ready():
        return
    seen = float(_read(SPOOL_SEEN).get("at") or 0)
    newest = seen
    try:
        lines = io.open(os.path.join(SPOOL, "outcomes.jsonl"), encoding="utf-8", errors="replace").read().splitlines()
    except OSError:
        return
    for line in lines:
        try:
            row = json.loads(line)
            at = float(row.get("at") or 0)
        except (ValueError, AttributeError):
            continue
        if at <= seen or not isinstance(row, dict) or not row.get("id"):
            continue
        where = {key: row[key] for key in ("chat", "thread") if row.get(key) not in (None, "")}
        if row.get("message_id"):
            where["message_ids"] = [row["message_id"]]
        outcome(row["id"], row.get("outcome") or "failed", row.get("detail") or "", **where)
        newest = max(newest, at)
    if newest > seen:
        _write(SPOOL_SEEN, {"at": newest})


def _proc(pid, name):
    try:
        return io.open("/proc/%s/%s" % (pid, name), "rb").read()
    except OSError:
        return b""


def _ppid(pid):
    for line in _proc(pid, "status").decode("utf-8", "replace").splitlines():
        if line.startswith("PPid:"):
            try:
                return int(line.split()[1])
            except (IndexError, ValueError):
                return -1
    return -1


INTERPRETERS = re.compile(r"^(sh|bash|dash|python|python3(\.\d+)?|env|timeout|sudo|nice|ionice|flock)$")
NOT_A_SOURCE = {"rig-notify", "sshd", "sshd-session", "lxc-attach", "su", "login", "systemd", "cron", "CRON"}


def _script_of(argv):
    """The script an ancestor is running, or "" for an interpreter running inline code or a login shell."""
    words = list(argv)
    while words:
        prog = os.path.basename(words[0])
        if not INTERPRETERS.match(prog):
            return prog.lstrip("-")
        rest = words[1:]
        if "-c" in rest:
            return ""                                           # `sh -c '...'` names nothing; look further up
        words = [a for a in rest if not a.startswith("-") and not re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", a)]
        if words and re.match(r"^\d+$", words[0]):
            words = words[1:]                                   # `timeout 60 cmd`
    return ""


def caller():
    """(the script that called this, did the call come in through `pct exec`?).

    Walks up the process tree: the first ancestor running a script (not a bare shell or interpreter)
    names the source. PPid 0 for a process other than pid 1 means the chain left this host's pid namespace:
    `pct exec`/`lxc-attach` from the hypervisor, the only thing that attaches to these containers.
    """
    pid, source, attached = os.getpid(), "", False
    for _ in range(10):
        parent = _ppid(pid)
        if parent == 0 and pid != 1:
            attached = True
            break
        if parent <= 1:
            break
        argv = [a.decode("utf-8", "replace") for a in _proc(parent, "cmdline").split(b"\0") if a]
        name = _script_of(argv)
        if not source and name and name not in NOT_A_SOURCE:
            source = name
        pid = parent
    if not source:
        for line in _proc("self", "cgroup").decode("utf-8", "replace").splitlines():
            unit = line.rsplit("/", 1)[-1]
            if unit.startswith("session-") and unit.endswith(".scope"):
                source = "shell"
                break
            if unit.endswith(".service") or unit.endswith(".scope"):
                source = unit
                break
    return source or "unknown", attached


def panel_settings():
    """The panel's settings: the registry's store, {} if it does not exist (then: Telegram, every category on, no
    quiet hours - the behaviour before the panel)."""
    try:
        found = json.load(io.open(SETTINGS, encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def category_of(source, text, asked):
    """The notice's category: `--category`/`--event`, else what its source is known to say, else the name
    at the head of the text (a call through `pct exec` cannot see its caller, but its text says
    "rig-pvestatd-probe on serv1: ..."), else infra - the guards are what is left."""
    if asked:
        return asked
    if source in SOURCE_CATEGORY:
        return SOURCE_CATEGORY[source]
    head = re.match(r"^\s*([a-z][a-z0-9.-]+)(:| on )", text)
    if head and head.group(1) in SOURCE_CATEGORY:
        return SOURCE_CATEGORY[head.group(1)]
    return "infra"


def severity_of(asked, source, text, urgent, self_test):
    if asked:
        return asked
    if self_test:
        return "test"
    if source in CRITICAL_SOURCES or CRITICAL_TEXT.search(text):
        return "critical"
    return "urgent" if urgent else "warning"


def panel_leg(settings, category, severity=""):
    """(where the push leg goes, why not) from the panel's settings - the same answer on every host.

    A critical notice is not silenced by a muted category: 2026-10-03 the thin pool filled to 100% and
    took VM 105, LXC 109 and 110 down while rig-storage-guard had been warning daily into a muted `infra`."""
    if category in CATEGORIES and settings.get("notify_" + category) is False and severity != "critical":
        return "", "muted: the panel switched %s notices off (notify_%s)" % (category, category)
    platform = str(settings.get("platform") or "telegram").strip().lower()
    if platform == "none":
        return "", "the panel settings say platform none - notices file only"
    return platform, ""


def rig_topic(settings):
    """`chat:thread` of the rig topic the bridge made (the panel copies it into settings, the carrier takes it to every
    host), or "" until it exists."""
    value = str(settings.get("rig_topic") or "").strip()
    chat, _, thread = value.partition(":")
    return value if chat and thread.strip().isdigit() else ""


def is_forum(token, chat):
    """Does `chat` have topics? A message with no thread into one lands in its General, so it waits for the rig topic.
    Asked of Telegram once an hour per chat; a failed question is "no" and not remembered (the send then goes as before)."""
    hit = _read(FORUM).get(chat)
    if hit and time.time() - float(hit[1]) < 3600:
        return bool(hit[0])
    try:
        request = urllib.request.Request("https://api.telegram.org/bot%s/getChat" % token,
                                         data=urllib.parse.urlencode({"chat_id": chat}).encode())
        found = (json.loads(urllib.request.urlopen(request, timeout=15).read().decode("utf-8")).get("result") or {})
    except Exception:                                             # noqa: BLE001
        return False
    if not found:
        return False
    known = _read(FORUM)
    known[chat] = [bool(found.get("is_forum")), time.time()]
    _write(FORUM, known)
    return known[chat][0]


def destination(settings, allowed):
    """ONE chat (optionally `chat:topic`), never all of them.

    TG_ALLOWED_CHATS is the allow-list of who may talk to the bot, not a broadcast list: sending to every
    entry gave the owner each alert twice (measured 2026-09-24: 2 entries, one private chat and one group
    with no topic). The panel's `notify_chat` wins; otherwise the group (the first `-` entry), else the
    first entry.
    """
    chosen = str(settings.get("notify_chat") or "").strip()
    rig = rig_topic(settings)
    if chosen:
        if ":" not in chosen and rig and rig.split(":")[0] == chosen:
            return [rig], "the rig topic of the panel's notify_chat chat"      # a forum's bare chat is its General
        return [chosen], "the panel's notify_chat%s" % (" (a topic)" if ":" in chosen else "")
    if rig:
        return [rig], "the rig topic"
    groups = [chat for chat in allowed if chat.startswith("-")]
    if groups:
        return groups[:1], "the group in TG_ALLOWED_CHATS (1 of %d entries)" % len(allowed)
    return allowed[:1], "the first TG_ALLOWED_CHATS entry (1 of %d, no group)" % len(allowed)


def to_ntfy(text, title, tags, urgent):
    """ntfy on the devtools host. Title is ASCII on purpose (ntfy reads headers as latin-1)."""
    headers = {"Content-Type": "text/plain", "Title": (title or "free-llm").encode("ascii", "replace").decode(),
               "Priority": "high" if urgent else "default"}
    if tags:
        headers["Tags"] = tags
    try:
        request = urllib.request.Request(NTFY_URL, data=text[:900].encode("utf-8"), headers=headers)
        urllib.request.urlopen(request, timeout=15).read()
        return ""
    except Exception as error:                                    # noqa: BLE001
        return str(error)[:120]


DRY_RUN = False


def split_chats(value):
    """`TG_ALLOWED_CHATS`, `TG_TEST_CHATS` and `--to` all share one format: comma-separated, each
    `<chat_id>` or `<chat_id>:<thread_id>`."""
    return [c.strip() for c in (value or "").split(",") if c.strip()]


VALUED = ("--source", "--kind", "--event", "--category", "--origin", "--severity", "--title", "--tags", "--room", "--task")


def parse_to(argv):
    """Pull every `--to CHAT` / `--to=CHAT` out of argv before it can leak into the message text.

    Repeatable and comma-friendly, so a verification pass can point at more than one test chat without
    touching the code. The other valued options (`--source NAME` ...) are pulled out the same way.
    """
    to_chats, rest, values, i = [], [], {}, 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--to" and i + 1 < len(argv):
            to_chats.extend(split_chats(argv[i + 1]))
            i += 2
            continue
        if arg.startswith("--to="):
            to_chats.extend(split_chats(arg.split("=", 1)[1]))
            i += 1
            continue
        if arg in VALUED and i + 1 < len(argv):
            values[arg[2:]] = argv[i + 1]
            i += 2
            continue
        if "=" in arg and arg.split("=", 1)[0] in VALUED:
            key, value = arg.split("=", 1)
            values[key[2:]] = value
            i += 1
            continue
        rest.append(arg)
        i += 1
    return rest, to_chats, values


def say(quiet, line):
    if not quiet:
        print(line)


def main():
    global DRY_RUN
    argv, to_chats, values = parse_to(sys.argv[1:])
    quiet = "--quiet" in argv
    self_test = "--self-test" in argv
    urgent = "--urgent" in argv               # say it now whatever the history says
    flush_only = "--flush" in argv            # no new message - just flush the queue if it is due
    markdown = "--markdown" in argv
    silent = "--silent" in argv               # arrive without a sound: a report, not something that needs the owner now
    also_ntfy = "--ntfy" in argv
    as_json = "--json" in argv
    DRY_RUN = "--dry-run" in argv
    argv = [a for a in argv if not a.startswith("--")]
    text = masked(" ".join(argv).strip())
    values = {name: masked(value) if name == "title" else value for name, value in values.items()}
    if self_test and not text:
        text = ("rig-notify self-test from %s at %s - if you can read this, the guards can reach you"
                % (HOST, time.strftime("%H:%M:%S")))
    if not text and not flush_only:
        print("usage: rig-notify [--quiet] [--urgent] [--to CHAT_ID] [--source NAME] [--kind KEY] "
              "[--event NAME] [--room CID | --task KEY] \"what happened\"   |   rig-notify --self-test   |   rig-notify --flush")
        return 2
    if text and flush_only:
        print("usage: --flush takes no message text")
        return 2

    # 1. The notices file, before anything decides whether Telegram hears of it.
    result = {"notice": "", "recorded": False, "telegram": "", "detail": "", "message_ids": []}
    settings = panel_settings()
    import_outcomes()             # what the bridge did with the notices spooled earlier (109), onto their rows
    nid, category, severity, folded = "", "", "", False
    room, task = values.get("room") or "", values.get("task") or ""
    dest = {"scope": "room", "id": room} if room else {"scope": "task", "id": task} if task else None
    if not flush_only:
        source, attached = caller()
        source = values.get("source") or source
        origin = values.get("origin") or ("hypervisor" if attached else HOST)
        category = category_of(source, text, values.get("category") or values.get("event") or "")
        severity = severity_of(values.get("severity") or "", source, text, urgent, self_test)
        # rig-host-2026-09-29-the-notice-feed-repeats-itself: `fold` is the text's own folded shape (the
        # content fingerprint - unchanged across a repeat whose only difference is a running number);
        # `dedup` is the stable key a repeat FOLDS UNDER - the caller's own `--kind` (a subject it names
        # itself: a room, a task, a host) when it gave one, else `fold` itself. Two different callers'
        # `--kind` never collide with each other's raw text by chance because `dedup` hashes the kind
        # string, not the text, when a kind is present.
        subject = values.get("kind") or ""
        fold = kind_of(text)
        # one door for Telegram, stage 4: the fold key is (destination, kind), so the same kind about two rooms is two
        # subjects. The destination is hashed raw: `kind_of` turns digits into `#`, and two room ids may differ only in them.
        dedup = kind_of(subject) if subject else fold
        if dest:
            dedup = hashlib.sha256(("%s|%s:%s" % (dedup, dest["scope"], dest["id"])).encode()).hexdigest()[:16]
        now = time.time()
        nid = "%s-%d-%s" % (re.sub(r"[^A-Za-z0-9_.-]", "_", origin), int(now * 1000),
                            hashlib.sha256(("%s%s%s" % (now, os.getpid(), text)).encode()).hexdigest()[:6])
        row = {"v": 1, "id": nid, "at": round(now, 3),
               "iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
               "host": origin, "via": HOST if origin != HOST else "", "source": source,
               "severity": severity, "kind": subject or fold, "dedup": dedup, "fold": fold,
               "repeats": 1, "last_at": round(now, 3),
               "event": values.get("event") or "", "category": category, "text": text[:TEXT_MAX],
               "telegram": "pending"}
        if dest:
            row["dest"] = dest
        result["notice"] = nid
        result["recorded"], folded = merge_or_append(row)
        if DRY_RUN:
            print("dry run: would record notice %s in %s (host %s, source %s, category %s, severity %s, "
                  "kind %s)" % (nid, NOTICES, origin, source, category, severity, row["kind"]))
        elif result["recorded"]:
            say(quiet and not self_test, "recorded as notice %s in %s" % (nid, NOTICES))
        elif self_test:
            print("notices file: NOT written (%s) - the panel will not see this" % NOTICES)

    placed = {}                   # where the message arrived (the first chat it reached): chat, thread

    def finish(what, detail="", code=None):
        result["telegram"], result["detail"] = what, detail
        result["message_ids"] = [m for m in DELIVERED if m is not None]
        if not DRY_RUN and not (folded and what != "sent"):          # a folded repeat has no row of its own to put an outcome on
            outcome(nid, what, detail, **(dict(placed, message_ids=result["message_ids"]) if what == "sent" else {}))
        if code is None:
            code = 0 if (result["recorded"] or what == "sent") else 1
        if as_json:
            print(json.dumps(result, ensure_ascii=False))
        return code

    # 2. What the panel's settings ask of the push leg - the same settings on every host.
    leg, why = panel_leg(settings, category, severity)
    if os.environ.get("RIG_NOTIFY_TELEGRAM", "").strip().lower() in ("off", "0", "no", "false"):
        leg, why = "", "RIG_NOTIFY_TELEGRAM=off for this call"
    if flush_only and leg != "telegram":
        return 0
    if not leg:
        say(quiet and not self_test, "telegram: not sent - %s" % why)
        return finish("muted" if why.startswith("muted") else "off", why)
    if not flush_only and (leg == "ntfy" or also_ntfy):
        ntfy_title = values.get("title") or "free-llm: %s" % (values.get("source") or "notice")
        if DRY_RUN:
            problem = ""
            print("dry run: would post to ntfy %s (title %r)" % (NTFY_URL, ntfy_title))
        else:
            problem = to_ntfy(text, ntfy_title, values.get("tags") or "", urgent)
            say(quiet and not self_test, "ntfy: %s" % (problem or "posted"))
        if leg == "ntfy":
            return finish("dry-run" if DRY_RUN else "ntfy" if not problem else "ntfy-failed", problem)
    if leg != "telegram":
        return finish("off", "the panel asks for platform %r, which this program does not speak" % leg)

    # A repeat inside 24 h of the notice already told is counted on its row (`merge_or_append`), not told again. Before
    # anything is queued or spooled, or the repeat would wait in the queue instead.
    critical = severity == "critical" and not self_test
    if folded and not (critical or urgent or self_test):
        say(quiet, "folded: the same notice went out less than %d h ago - counted on its row" % (REPEAT_MERGE_WINDOW // 3600))
        return finish("folded", "a repeat of a notice sent less than %d h ago" % (REPEAT_MERGE_WINDOW // 3600))

    # 3. Telegram, exactly as before when it is configured.
    token = env_value("TG_BOT_TOKEN")
    override_chats = to_chats or split_chats(os.environ.get("TG_TEST_CHATS") or env_value("TG_TEST_CHATS"))
    # About a room or a task: on 109 the bridge says it in the task's topic (the spool); anywhere else it is a notice about
    # the rig, in the rig topic, and its text says whose it is.
    spooled = bool(dest) and not override_chats and spool_ready()
    label = "[%s] " % (dest["id"][:8] if dest["scope"] == "room" else dest["id"]) if dest else ""
    if not spooled:
        text = label + text
    if override_chats:
        chats, how = override_chats, "%d override chat(s) from --to/TG_TEST_CHATS" % len(override_chats)
        say(quiet, "routing to %s, NOT the notify destination" % how)
    else:
        chats, how = destination(settings, split_chats(env_value("TG_ALLOWED_CHATS")))
        # A bare chat that is a forum is its General. Until the bridge has made the rig topic (and the panel carried it
        # here) the notice waits in the queue that already holds quiet-hours notices; it goes out when `rig_topic` arrives.
        bare = [chat for chat in chats if chat.startswith("-") and ":" not in chat and token and is_forum(token, chat)]
        if bare:
            chats = [chat for chat in chats if chat not in bare]
            if not chats and not spooled:              # a spooled notice needs no rig topic: the bridge finds the task's
                if flush_only:
                    return 0
                if DRY_RUN:
                    print("dry run: would queue - the chat has topics and the rig topic is not made yet")
                    return finish("dry-run", how)
                waiting = queue_add(text, nid)
                say(quiet, "queued - %d message(s) waiting for the rig topic" % waiting)
                return finish("queued", "the chat has topics and the rig topic is not made yet")
    if not token or not (chats or spooled):
        if flush_only:
            return 0
        what = ("recorded, no Telegram configured (TG_BOT_TOKEN %s, %d chat(s) in %s)"
                % ("set" if token else "empty", len(chats), ENV))
        if DRY_RUN:
            print("dry run: " + what.replace("recorded, ", "would be recorded, "))
        elif result["recorded"]:
            say(quiet and not self_test, what)
        else:
            say(quiet, "nobody to tell and the notices file could not be written: " + what)
        return finish("not-configured", "TG_BOT_TOKEN %s, %d chat(s)" % ("set" if token else "empty",
                                                                        len(chats)))
    if DRY_RUN:
        print("dry run: would try Telegram: %s (category %s, severity %s)" % (how, category, severity))
        return finish("dry-run", how)

    # The first call once quiet hours end flushes whatever piled up - this call, whichever one it turns
    # out to be, and at the latest the `--flush` litellm-usage-push runs on every host each 15 minutes.
    # Inside quiet hours nothing flushes: a critical notice that goes through goes alone, it does not
    # drag the night's backlog along with it.
    hushed, hushed_desc = quiet_status(settings)
    if not hushed and chats:
        flush_queue(token, chats, quiet)
    if flush_only:
        return 0

    # A critical notice has its own rule instead of the fold: it is held back only by its incident's hour (critical_due).
    if critical and not critical_due(dedup):
        say(quiet, "held: this incident already reached the chat less than %d min ago" % (CRITICAL_EVERY // 60))
        return finish("held", "a critical notice for this incident went out less than %d min ago" % (CRITICAL_EVERY // 60))

    if hushed and not self_test and not critical:
        waiting = queue_add(label + text if spooled else text, nid)
        say(quiet, "queued (quiet hours %s) - %d message(s) waiting for the digest" % (hushed_desc, waiting))
        return finish("queued", "quiet hours %s" % hushed_desc)
    if hushed and critical:
        say(quiet, "critical: sent inside quiet hours (%s)" % hushed_desc)

    if spooled:
        problem = spool_put(nid, text, dest, subject or fold, severity)
        if problem:
            say(quiet and not self_test, "spool: %s" % problem)
            return finish("failed", "the spool for the bridge could not be written: %s" % problem, code=3 if result["recorded"] else 1)
        if critical:
            critical_sent(dedup)
        say(quiet and not self_test, "spooled for the bridge: its %s topic" % dest["scope"])
        return finish("spooled", "handed to the bridge, which says it in the %s's topic" % dest["scope"])

    sent = 0
    problems = []
    for number, chat in enumerate(chats, 1):
        problem = send(token, chat, text, markdown, **({"silent": True} if silent and not critical else {}))
        if problem:
            problems.append(problem)
            if not quiet or self_test:
                print("  chat #%d not delivered: %s" % (number, problem))
        else:
            sent += 1
            if not placed:
                where_chat, _, where_thread = chat.partition(":")
                placed.update(chat=where_chat, thread=where_thread.strip() or None)
            if self_test:
                print("  chat #%d delivered" % number)
    if sent:
        if critical:
            critical_sent(dedup)
        say(quiet and not self_test, "telegram: sent to %s, message id(s) %s"
            % (how, ", ".join(str(m) for m in DELIVERED)))
        return finish("sent", how)
    # Nothing reached a chat: the row says `failed`, and `merge_or_append` does not fold the next repeat into a row nobody
    # heard, so the outage does not spend the 24 h.
    say(quiet and not self_test, "telegram: nobody was told (%d chat(s) tried)" % len(chats))
    return finish("failed", (problems or [""])[0], code=3 if result["recorded"] else 1)


if __name__ == "__main__":
    sys.exit(main())
''',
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
    "devtools-stacks/host-scripts/rig-backup-offsite-watch.service": r'''
[Unit]
Description=Is the off-site backup copy reaching the cloud? (rig-backup offsite-watch: sync state, uploaded snapshots, free cloud space)
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/bin/rig-backup offsite-watch
# the record it writes holds no secret and is read by the store host through the shared folder: world-readable on purpose
UMask=0022
Nice=10
TimeoutStartSec=15min
''',
    "devtools-stacks/host-scripts/rig-backup-offsite-watch.timer": r'''
[Unit]
Description=Hourly: is the off-site backup copy in the cloud?

[Timer]
OnCalendar=hourly
RandomizedDelaySec=5min
Persistent=true

[Install]
WantedBy=timers.target
''',
    "devtools-stacks/rig-backup.d/app-host.toml": r'''
# The application host (VM 105), RIG PARTS ONLY: the git mirrors the rig pushes to, the rig's stacks and their keys.
# The user projects' data (kontrl, vicus) is not here: see user-kontrl.toml.example.
#
# /srv/git is the only copy of the branch history: MEGA excludes .git (-dnG:.git in each project's .megaignore), so the
# mirrors and the owner's PC clones are all there is. Plain files, not bundles: the packs dedup.
schema = 1
component = "app-host"
description = "git mirrors, rig stacks (compose, .env, traefik), rclone and mcp keys"

[[path]]
path = "/srv/git"
exclude = ["*.lock", "gc.log"]

[[path]]
path = "/opt/stacks/traefik"
exclude = ["*.bak*"]
class = "secret"                        # certs/ holds the private key
[[path]]
path = "/opt/stacks/proxmox-mcp-http"
exclude = ["*.bak*"]
class = "secret"
[[path]]
path = "/opt/stacks/server-mcp"
exclude = ["*.bak*", "__pycache__", "*.py", "Dockerfile", ".env.example"]
class = "secret"
[[path]]
path = "/opt/stacks/rclone"
exclude = ["*.bak*", "data"]
class = "secret"                        # .env holds the MEGA account password; sealed in the repository, never in clear on MEGA
[[path]]
path = "/opt/stacks/serverkit/.env"
class = "secret"
[[path]]
path = "/opt/stacks/serverkit/compose.yaml"
[[path]]
path = "/root/.config/rclone"
class = "secret"
[[path]]
path = "/root/.ssh/authorized_keys"
class = "secret"
[[path]]
path = "/etc/systemd/system"
exclude = ["*.bak*", "*.new"]
[[path]]
path = "/etc/rig-notify.conf"
[[path]]
path = "/etc/netplan"
exclude = ["*.bak*"]

[[ignore]]
path = "/root/.megaCmd"
reason = "a full MEGA-account credential: `mega-login` is a manual restore step (not backed up on purpose)"
[[ignore]]
path = "/opt/stacks/serverkit/data"
reason = "serverkit.db, 1.1 GB sqlite: the owner has not classified it; add a dump entry if it is state"
[[ignore]]
path = "/opt/stacks/kontrl"
reason = "user project stack: see user-kontrl.toml.example"
[[ignore]]
path = "/opt/stacks/vicus"
reason = "user project stack: see user-kontrl.toml.example"
[[ignore]]
path = "/opt/stacks/lampac"
reason = "20 MB, rebuilt"
[[ignore]]
path = "/opt/data"
reason = "the MEGA sync root and project sources: git or MEGA hold them"
[[ignore]]
path = "/var/lib/docker"
reason = "images and volumes of the user stacks"
[[ignore]]
path = "/var/lib/rig-cache"
reason = "test cache"
[[ignore]]
path = "/var/lib/rig-slots"
reason = "test slots"
[[ignore]]
path = "/var/lib/rig-backup"
reason = "this tool's own staging, cache and records"
[[ignore]]
path = "/var/lib/sk-e2e"
reason = "end-to-end test state"
[[ignore]]
path = "/var/lib/sk-mem"
reason = "memory sampler output"
[[ignore]]
path = "/var/lib/mega-revert-watch"
reason = "watcher state, regenerates"
[[ignore]]
path = "/var/lib/shared-perms-guard.stamp"
reason = "a timestamp"

[restore]
note = [
  "git mirrors come from this snapshot, NOT from MEGA. After restoring, run `mega-login` by hand (the MEGA session is not backed up).",
]
''',
}
CONTENT = {k: v[1:] for k, v in CONTENT.items()}
CONTENT.update(GENERATED)
TO_MD5 = {
    "devtools-stacks/rig-core/rigcore/common/secretmask.py": "c4a4712866579bbdcd6d59d682761cf2",
    "devtools-stacks/litellm/rig-notify": "84fe5c1ceb71901da24794034f520623",
    "devtools-stacks/host-scripts/rig-backup": "c41f5332423920190d2610e4a3d57d96",
    "devtools-stacks/host-scripts/rig-backup.service": "3119383962d72922ba2656f3484fcb91",
    "devtools-stacks/host-scripts/rig-backup.timer": "49aa0867927ad4ad0b7c953af3240d59",
    "devtools-stacks/host-scripts/rig-backup-verify.service": "081dc2426f042bae18763a7a7cf38972",
    "devtools-stacks/host-scripts/rig-backup-verify.timer": "2ea76de2f5c65b76f6517b01f97910a2",
    "devtools-stacks/host-scripts/rig-backup-offsite-watch.service": "a4720c9945984b0b0832e3ad07eaa84d",
    "devtools-stacks/host-scripts/rig-backup-offsite-watch.timer": "9fbbd1314d372710782966c03a9a2659",
    "devtools-stacks/rig-backup.d/app-host.toml": "dd1168e5b1e2b4c19d5c29caf362a40b",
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
