# -*- coding: utf-8 -*-
"""`stacks-backup` stops carrying `model-watch`, because the rig's host no longer runs one.

The measurement is the core's and runs on the gateway host. `stacks-backup` collects the *rig's*
tools off 109 into the MEGA mirror, and it has been collecting `/usr/local/bin/model-watch` - the
pre-split copy, the one that still imports `rigconf` and still describes itself as reporting to
Telegram. Leaving that line in has a consequence beyond tidiness: `oh-provision` step 2 installs
**everything** in `$MIRROR/host-scripts/` into `/usr/local/bin`, so every fresh rig would be given the
retired tool back, and `rig-repo-05` would be reopened by its own installer.

Checked before removing, to the standard `oh-context-patch.py` was held to earlier tonight - no
guessing about callers:

    109: grep -rn "model-watch" /etc/systemd/system/*.service /etc/systemd/system/*/*.conf
                                /etc/cron.d/* /var/spool/cron
      -> /etc/systemd/system/model-watch.service:7:ExecStart=/usr/local/bin/model-watch

one caller, its own unit, which is retired in the same pass. Everything else that mentions the name on
that host mentions `model-watch-notify`, or is `rig-inventory`'s own docstring - which, having been
written to spot exactly this, already said it: *"A second `model-watch` sat on the LiteLLM host with no
timer"*. It had the right two hosts and the wrong idea about which one was the duplicate.

`model-watch` stays in `rig/core-manifest.py` and in `install.sh`'s unit glob. It is a core tool; this
only stops the rig's collector from carrying a second copy of it.

Idempotent, `bash -n` before install, mode preserved, `.bak-pre-split-watch-retired` beside the file.

    python rig/.the-pre-split-watch-is-retired.py --backup devtools-stacks/host-scripts/stacks-backup
"""
import argparse
import os
import subprocess
import sys


OLD = '''         /usr/local/bin/oh-hooks-apply /usr/local/bin/model-watch /usr/local/bin/oh-skills-lint \\'''
NEW = '''         /usr/local/bin/oh-hooks-apply /usr/local/bin/oh-skills-lint \\'''

# The reason, beside the list, because a name silently missing from a list is how the six artefacts
# this file has already recorded came to be missing from it.
NOTE_OLD = '''# the pieces that live outside /opt/stacks'''
NOTE_NEW = '''# the pieces that live outside /opt/stacks
#
# `model-watch` is deliberately not here. It is the core's measurement and runs on the gateway host,
# where `install.sh` installs it and its timer; this host ran a pre-split copy of it until
# 2026-09-13 and now runs only `model-watch-notify`, the half that decides who to tell. Collecting it
# here would put it back into `$MIRROR/host-scripts/`, and `oh-provision` step 2 installs everything
# in that directory - so a fresh rig would be handed the retired tool by its own installer.'''

SLUG = ".bak-pre-split-watch-retired"


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def check_bash(text):
    name = "candidate-%d.sh" % os.getpid()
    with open(name, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    try:
        done = subprocess.run(["bash", "-n", "./" + name], capture_output=True, text=True,
                              check=False)
        if done.returncode != 0:
            raise SystemExit("  [!!] bash -n refused the result:\n%s" % done.stderr.strip())
    finally:
        os.unlink(name)


def patch(path):
    if not os.path.isfile(path):
        print("  [!!] %s: not here" % path)
        return 0
    text = read(path)
    if "/usr/local/bin/model-watch " not in text:
        print("  %s: already carries this change - skipped" % os.path.basename(path))
        return 0
    for old, new in ((OLD, NEW), (NOTE_OLD, NOTE_NEW)):
        if old not in text:
            raise SystemExit("  [!!] %s: anchor not found, refusing to guess:\n      %s"
                             % (path, old.strip().splitlines()[0]))
        text = text.replace(old, new, 1)
    check_bash(text)
    mode = os.stat(path).st_mode
    with open(path + SLUG, "w", encoding="utf-8", newline="") as backup:
        backup.write(read(path))
    tmp = path + ".tmp-pre-split-watch-retired"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("  %s: stops carrying model-watch (previous text at %s)"
          % (os.path.basename(path), os.path.basename(path) + SLUG))
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--backup", action="append", default=[])
    args = parser.parse_args()
    changed = sum(patch(path) for path in args.backup)
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
