# -*- coding: utf-8 -*-
"""`oh-provision`'s drop-in resolution now has a unit to collide with, so its worked example moves.

Step 5 derives the unit a drop-in belongs to by stripping the file's name from the right, longest
first. Its comment gives the worked example it was written for:

    for `model-watch-notify.conf`, `model-watch-notify.service` is looked for first and
    `model-watch.service` second

At the time that was written, no `model-watch-notify.service` existed, so the first branch was
unreachable and the second one did the work. This pass created that unit - the notifier needs one on a
rig whose gateway is a different container - and the first branch became reachable: the drop-in would
install `/etc/systemd/system/model-watch-notify.service.d/override.conf` carrying
`ExecStartPost=/usr/local/bin/model-watch-notify`, hanging the notifier on itself.

Nothing is wrong with the resolution; the file name was. It is `model-watch-tell.conf` now, which
matches no unit, strips to `model-watch.service`, and installs as `model-watch.service.d/tell.conf` -
what it always meant. The comment is updated to the name it now describes, and says why, because the
next person to add a `<tool>-<something>.conf` beside a `<tool>-<something>.service` will hit it too.

Idempotent, `bash -n` before install, mode preserved, `.bak-dropin-self-attach` beside the file.

    python rig/.a-dropin-must-not-hang-a-tool-on-itself.py \\
        --provision devtools-stacks/host-scripts/oh-provision
"""
import argparse
import os
import subprocess
import sys


OLD = '''# The unit a drop-in belongs to is derived rather than stated, and checked at every step: for
# `model-watch-notify.conf`, `model-watch-notify.service` is looked for first and `model-watch.service`
# second, and the leftover (`notify`) becomes the drop-in's own filename - which reproduces the live
# rig's `model-watch.service.d/notify.conf` exactly. A name that matches no unit is skipped and said
# aloud, never guessed at.'''

NEW = '''# The unit a drop-in belongs to is derived rather than stated, and checked at every step: for
# `model-watch-tell.conf`, `model-watch-tell.service` is looked for first and `model-watch.service`
# second, and the leftover (`tell`) becomes the drop-in's own filename, giving
# `model-watch.service.d/tell.conf`. A name that matches no unit is skipped and said aloud, never
# guessed at.
#
# The file was called `model-watch-notify.conf` until 2026-09-13, and the whole-stem branch above was
# unreachable then because no unit had that name. One now does - the notifier needs its own unit on a
# rig whose gateway is a different container - and the branch started resolving to it, which would
# have installed `model-watch-notify.service.d/override.conf` carrying
# `ExecStartPost=/usr/local/bin/model-watch-notify`: the notifier hung on itself. The resolution is
# right and the name was wrong. Anyone adding a `<tool>-<leaf>.conf` beside a `<tool>-<leaf>.service`
# will meet the same thing.'''


SLUG = ".bak-dropin-self-attach"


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
    if "model-watch-tell.conf" in text:
        print("  %s: already carries this change - skipped" % os.path.basename(path))
        return 0
    if OLD not in text:
        raise SystemExit("  [!!] %s: anchor not found, refusing to guess" % path)
    text = text.replace(OLD, NEW, 1)
    check_bash(text)
    mode = os.stat(path).st_mode
    with open(path + SLUG, "w", encoding="utf-8", newline="") as backup:
        backup.write(read(path))
    tmp = path + ".tmp-dropin-self-attach"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("  %s: the worked example names model-watch-tell.conf (previous text at %s)"
          % (os.path.basename(path), os.path.basename(path) + SLUG))
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provision", action="append", default=[])
    args = parser.parse_args()
    changed = sum(patch(path) for path in args.provision)
    print("  %d file(s) changed" % changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
