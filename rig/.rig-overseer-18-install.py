#!/usr/bin/env python3
"""Install `rig-overseer` and its daily timer on LXC 109. Idempotent; safe to re-run.

Carries `.rig-overseer-18.py` (scp'd beside this file) into `/usr/local/bin/rig-overseer`:
`ast.parse` first, so a truncated transfer is refused rather than installed; `fsync` then `os.replace`, so
the file is never half-written; `.bak-rig-overseer-18` beside anything it overwrites.

The timer is 20:40 UTC daily - see the execution log for what that avoids. `Persistent=true` because a host
that was asleep at 20:40 should still produce the day's report when it wakes, and this runs unattended for a
long time.
"""
import ast
import io
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, ".rig-overseer-18.py")
TARGET = "/usr/local/bin/rig-overseer"
SUFFIX = ".bak-rig-overseer-18"

PROPOSED = "/mnt/mega/free-llm/docs/TASKS/proposed"
STATE_DIR = "/var/lib/rig-overseer"

SERVICE = "/etc/systemd/system/rig-overseer.service"
TIMER = "/etc/systemd/system/rig-overseer.timer"

SERVICE_TEXT = """[Unit]
Description=A daily advisory pass over what the watchdogs and the panel already wrote
Documentation=file:///mnt/mega/free-llm/docs/TASKS/rig-overseer-18-a-daily-advisory-pass.md

[Service]
Type=oneshot
ExecStart=/usr/local/bin/rig-overseer
TimeoutStartSec=1800
"""

# 20:40 UTC = 23:40 in the owner's timezone: the day is finished, and the report is waiting in the morning.
# Nothing else on either host has a daily timer at this minute (see the execution log).
TIMER_TEXT = """[Unit]
Description=Run the daily advisory pass once a day, in the evening

[Timer]
OnCalendar=*-*-* 20:40:00
AccuracySec=1min
RandomizedDelaySec=0
Persistent=true

[Install]
WantedBy=timers.target
"""


def say(text=""):
    print(text)
    sys.stdout.flush()


def write(path, text, mode=0o644):
    """Idempotent write with a backup of whatever was there. True when it changed anything."""
    try:
        if io.open(path, encoding="utf-8").read() == text:
            say("  unchanged: %s" % path)
            return False
    except OSError:
        pass
    if os.path.exists(path) and not os.path.exists(path + SUFFIX):
        shutil.copy2(path, path + SUFFIX)
        say("  kept %s" % (path + SUFFIX))
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    os.chmod(path, mode)
    say("  wrote %s" % path)
    return True


def run(*command):
    result = subprocess.run(command, capture_output=True, text=True)
    tail = ((result.stdout or "") + (result.stderr or "")).strip()
    say("  $ %s -> %d%s" % (" ".join(command), result.returncode,
                            ("  " + tail[:200]) if tail else ""))
    return result.returncode == 0


def main():
    say("== the tool")
    try:
        carried = io.open(SOURCE, encoding="utf-8").read()
    except OSError as error:
        say("  [!!] cannot read %s: %s" % (SOURCE, error))
        return 1
    if not carried.strip():
        say("  [!!] %s is empty - refusing to install it" % SOURCE)
        return 1
    # The script is authored on a Windows workstation and carried by scp, which does not translate line
    # endings. `#!/usr/bin/env python3\r` makes the kernel look for an interpreter called `python3\r` and
    # the install would look fine and fail on execution, so the endings are normalised here rather than
    # remembered at every transfer.
    if "\r\n" in carried:
        carried = carried.replace("\r\n", "\n")
        say("  normalised CRLF line endings")
    try:
        ast.parse(carried)
    except SyntaxError as error:
        say("  [!!] %s does not parse (%s) - refusing to install it" % (SOURCE, error))
        return 1
    say("  ast.parse ok (%d bytes, %d lines)" % (len(carried), carried.count("\n") + 1))
    write(TARGET, carried, 0o755)

    say("== the directories")
    for path, mode in ((STATE_DIR, 0o700), (PROPOSED, 0o755)):
        if not os.path.isdir(path):
            os.makedirs(path, exist_ok=True)
            say("  created %s" % path)
        else:
            say("  present: %s" % path)
        try:
            os.chmod(path, mode)
        except OSError as error:
            # `proposed/` is on the MEGA mount, whose ownership is not this host's to set.
            say("  (chmod %s on %s: %s)" % (oct(mode), path, error.__class__.__name__))

    readme = os.path.join(PROPOSED, "README.md")
    if not os.path.exists(readme):
        write(readme, "# Drafts, not tasks\n\n"
                      "`rig-overseer` writes here once a day when its advisory pass names something "
                      "concrete.\n\n"
                      "**Nothing on this rig reads this directory.** No dispatch, no execution, no "
                      "`rig-tasks` run\nwill ever pick a file up from here. A draft becomes real work only "
                      "when a person reads it,\nchecks its numbers against the system itself, and moves it "
                      "into `docs/TASKS/`.\n\n"
                      "Each file carries `generated_by: rig-overseer`, so it stays identifiable after it "
                      "moves.\n")

    say("== the units")
    changed = write(SERVICE, SERVICE_TEXT)
    changed = write(TIMER, TIMER_TEXT) or changed
    if changed:
        run("systemctl", "daemon-reload")
    run("systemctl", "enable", "--now", "rig-overseer.timer")
    run("systemctl", "list-timers", "rig-overseer.timer", "--no-pager")
    return 0


if __name__ == "__main__":
    sys.exit(main())
