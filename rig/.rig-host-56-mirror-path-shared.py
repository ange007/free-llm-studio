#!/usr/bin/env python3
"""rig-host-56: make oh-provision and stacks-backup agree on one mirror path.

`oh-provision`'s `MIRROR` default was `${PROJECTS_ROOT:-/mnt/mega}/.stacks-devtools` while
`stacks-backup`'s `DEST` - the path it actually writes to - was
`${PROJECTS_ROOT:-/mnt/mega}/free-llm/devtools-stacks`. Two independently-typed literals, never
reconciled since each was introduced (`stacks-backup`'s original commit and `oh-provision`'s), and
`oh-provision`'s own header comment already named the *correct* path - code and its own doc disagreed.

On LXC 109 this was silent: an old, unrelated directory happens to exist at `.stacks-devtools`
(mtime ~Aug 23, a stray `.megaignore` and one `litellm/` dir), so `oh-provision`'s directory guard
(`[ -d "$MIRROR" ] || { ... exit 1; }`) passed for the wrong reason and every step reported
"skipped ... (not in the mirror)" - the script exited 0 having provisioned nothing. On a genuinely
fresh host neither path exists and it fails instead with a misleading "mount MEGA first".

The fix: both now build the path from `${KIT_DIR:-free-llm}`, the same rig.conf-sourced variable
`oh-provision` already uses one screen down for `RIG_NOTIFY_SRC` and that `review-server` and
`shared-map-gen` already use for the same tree - a shared env var, not a second hand-typed literal.

Idempotent: matches the exact current lines and no-ops (prints "already patched") if they are not
found unchanged, e.g. on a second run.
"""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks" / "host-scripts"

CHANGES = [
    (
        ROOT / "oh-provision",
        "oh-provision.bak-mirror-path-shared",
        'MIRROR=${MIRROR:-${PROJECTS_ROOT:-/mnt/mega}/.stacks-devtools}\n',
        'MIRROR=${MIRROR:-${PROJECTS_ROOT:-/mnt/mega}/${KIT_DIR:-free-llm}/devtools-stacks}'
        '  # rig-host-56: same path stacks-backup writes to (KIT_DIR, not a second literal)\n',
    ),
    (
        ROOT / "stacks-backup",
        "stacks-backup.bak-mirror-path-shared",
        'DEST="${PROJECTS_ROOT:-/mnt/mega}/free-llm/devtools-stacks"\n',
        'DEST="${PROJECTS_ROOT:-/mnt/mega}/${KIT_DIR:-free-llm}/devtools-stacks"'
        '  # rig-host-56: KIT_DIR, so oh-provision\'s MIRROR default cannot drift from this again\n',
    ),
]

changed = 0
for target, bak_name, old, new in CHANGES:
    text = target.read_text(encoding="utf-8")
    if new in text:
        print("already patched: %s" % target.name)
        continue
    if old not in text:
        raise SystemExit("%s: expected line not found - has it already changed shape?" % target)
    bak = target.parent / bak_name
    if not bak.exists():
        bak.write_bytes(target.read_bytes())
        bak.chmod(target.stat().st_mode & 0o777)
    text = text.replace(old, new, 1)
    target.write_text(text, encoding="utf-8")
    target.chmod(bak.stat().st_mode if bak.exists() else target.stat().st_mode)
    print("patched: %s (backup: %s)" % (target.name, bak.name))
    changed += 1

print("done, %d file(s) changed" % changed)
