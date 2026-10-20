#!/usr/bin/env python3
"""Install projects-root-watch (and its systemd timer) on the machine that holds the projects root.

Incident 2026-10-05: a room renamed a top-level project directory, Docker made an empty one in its place and
the app restart-looped for ~37 h unnoticed. The watch (devtools-stacks/app-host-scripts/projects-root-watch)
looks at the project directories themselves, so it needs no sync client and works on a plain directory.

Run it ON that host (the app host, or a single machine whose projects are a plain directory), from a
checkout of this repo - files are copied byte for byte, never regenerated:

  python3 rig/projects-root-watch-install.py                      # dry run (default)
  python3 rig/projects-root-watch-install.py --apply              # script + units + timer
  python3 rig/projects-root-watch-install.py --apply --sync-example mega
                                                                  # also adds the MEGAcmd sync adapter to /etc/rig.conf
  python3 rig/projects-root-watch-install.py --rollback

--apply keeps `<file>.bak-projects-root-watch` (the first-ever original) beside each file it replaces and
marks files that did not exist; --rollback restores or removes those, disables the timer and removes the
adapter block it added (between its two marker lines). Nothing else in /etc/rig.conf is touched. The adapter
is only ever added when asked for; without it the watch checks the directories alone.
"""
import hashlib
import os
import shutil
import subprocess
import sys

REPO = os.environ.get("REPO_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN_DIR = os.environ.get("BIN_DIR", "/usr/local/bin")
UNIT_DIR = os.environ.get("UNIT_DIR", "/etc/systemd/system")
RIG_CONF = os.environ.get("RIG_CONF", "/etc/rig.conf")
SYSTEMCTL = os.environ.get("SYSTEMCTL", "systemctl")
SUFFIX = ".bak-projects-root-watch"
NEW_MARK = SUFFIX + "-absent"
SRC = os.path.join(REPO, "devtools-stacks", "app-host-scripts")
PLAN = [
    (os.path.join(SRC, "projects-root-watch"), BIN_DIR, "projects-root-watch", 0o755),
    (os.path.join(SRC, "projects-root-watch.service"), UNIT_DIR, "projects-root-watch.service", 0o644),
    (os.path.join(SRC, "projects-root-watch.timer"), UNIT_DIR, "projects-root-watch.timer", 0o644),
]
BEGIN = "# >>> projects-root-watch sync adapter (mega) - added by projects-root-watch-install.py"
END = "# <<< projects-root-watch sync adapter (mega)"
MEGA_ADAPTER = [
    "SYNC_STATUS_CMD='timeout 60 mega-sync --path-display-size=500 --col-separator=| --output-cols=LOCALPATH,RUN_STATE,STATUS,ERROR'",
    r"SYNC_BROKEN_REGEX='^(?!LOCALPATH)[^|]+\|(?!Running\|)|^(?!LOCALPATH)[^|]+\|[^|]*\|[^|]*\|(?!NO$|Sync Issues|$).+$'",
]


def md5(path):
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def systemctl(*args):
    try:
        subprocess.run([SYSTEMCTL] + list(args), check=False, timeout=60)
    except (OSError, subprocess.SubprocessError) as error:
        print("  (systemctl %s not run: %s)" % (" ".join(args), error))


def read_conf():
    try:
        with open(RIG_CONF, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def without_block(text):
    out, skipping = [], False
    for line in text.splitlines(keepends=True):
        if line.startswith(BEGIN):
            skipping = True
        if not skipping:
            out.append(line)
        if line.startswith(END):
            skipping = False
    return "".join(out)


def write_conf(text):
    tmp = RIG_CONF + ".tmp-projects-root-watch"
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(text)
    if os.path.exists(RIG_CONF):
        shutil.copymode(RIG_CONF, tmp)
    os.replace(tmp, RIG_CONF)


def apply(dry, sync_example):
    done = 0
    for source, directory, name, mode in PLAN:
        if not os.path.isfile(source):
            sys.exit("FAIL: %s is not in the repo checkout" % source)
        target = os.path.join(directory, name)
        same = os.path.isfile(target) and md5(source) == md5(target)
        print("  %s %s  (repo md5 %s)" % ("=" if same else "->", target, md5(source)))
        if same or dry:
            continue
        if os.path.isfile(target):
            if not os.path.exists(target + SUFFIX):
                shutil.copy2(target, target + SUFFIX)
        else:
            open(target + NEW_MARK, "w").close()
        tmp = target + ".tmp-projects-root-watch"
        shutil.copyfile(source, tmp)
        os.chmod(tmp, mode)
        os.replace(tmp, target)
        done += 1
    if sync_example:
        if sync_example != "mega":
            sys.exit("FAIL: the only shipped adapter example is `mega`; others are in rig.conf.example")
        text = read_conf()
        if "SYNC_STATUS_CMD=" in without_block(text):
            print("  %s already sets SYNC_STATUS_CMD - the adapter block is not added" % RIG_CONF)
        elif BEGIN in text:
            print("  = %s already has the mega adapter block" % RIG_CONF)
        else:
            print("  -> %s: add the mega adapter block" % RIG_CONF)
            if not dry:
                if os.path.exists(RIG_CONF) and not os.path.exists(RIG_CONF + SUFFIX):
                    shutil.copy2(RIG_CONF, RIG_CONF + SUFFIX)
                elif not os.path.exists(RIG_CONF):
                    open(RIG_CONF + NEW_MARK, "w").close()
                write_conf(text + ("" if not text or text.endswith("\n") else "\n") + "\n".join([BEGIN] + MEGA_ADAPTER + [END]) + "\n")
    if dry:
        print("dry run - nothing written; --apply to install")
        return
    systemctl("daemon-reload")
    systemctl("enable", "--now", "projects-root-watch.timer")
    print("installed %d file(s); the timer runs every 10 minutes. Try it: %s/projects-root-watch --list"
          % (done, BIN_DIR))


def rollback():
    systemctl("disable", "--now", "projects-root-watch.timer")
    for _source, directory, name, _mode in PLAN:
        target = os.path.join(directory, name)
        if os.path.exists(target + SUFFIX):
            os.replace(target + SUFFIX, target)
            print("  restored %s" % target)
        elif os.path.exists(target + NEW_MARK):
            if os.path.exists(target):
                os.remove(target)
            os.remove(target + NEW_MARK)
            print("  removed %s (it did not exist before)" % target)
        else:
            print("  nothing to roll back for %s" % target)
    text = read_conf()
    if BEGIN in text:
        write_conf(without_block(text))
        print("  removed the adapter block from %s" % RIG_CONF)
    for leftover in (RIG_CONF + SUFFIX, RIG_CONF + NEW_MARK):
        if os.path.exists(leftover):
            if leftover.endswith(NEW_MARK) and os.path.exists(RIG_CONF) and not read_conf().strip():
                os.remove(RIG_CONF)
            os.remove(leftover)
    systemctl("daemon-reload")


def main():
    args = sys.argv[1:]
    if "--rollback" in args:
        rollback()
        return
    example = args[args.index("--sync-example") + 1] if "--sync-example" in args else ""
    apply(dry="--apply" not in args, sync_example=example)


if __name__ == "__main__":
    main()
