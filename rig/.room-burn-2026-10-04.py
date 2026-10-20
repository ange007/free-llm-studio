#!/usr/bin/env python3
"""Install the rooms-per-task count (2026-10-04) on LXC 109: review-server reads the bridge's rooms ledger and puts
`rooms_opened` / `empty_rooms` on every task row, and the card page has the words for the new reason `empty_rooms`.

    /usr/local/bin/review-server                 imports rigcore.common.roomburn, adds the two fields in dash_tasks()
    /usr/local/share/review-panel/cards.js       r_empty_rooms, in both languages

ORDER. rigcore FIRST: `devtools-stacks/rig-core/install --ref <sha>` brings `rigcore.common.roomburn` (new) and the
panel states that read the fields, and restarts oh-telegram and review-server. Run this script AFTER it, then
`systemctl restart review-server` (the operator's) so the new review-server file is the one running. review-server
imports roomburn at start: this script refuses to write when the installed rigcore does not have it yet.

The live files are those committed in b4d6ac8 (md5sum on 109, 2026-10-04). A file is replaced only when its live md5 is
exactly that; the md5 of the target means "already installed"; anything else is drift and nothing at all is written. The
change travels as anchored hunks applied to the live text (an anchor found other than once is drift too) and the result
must have the repo's md5. A `.bak-room-burn-2026-10-04` copy is kept beside each file it replaces.

    python3 .room-burn-2026-10-04.py             check, change nothing (exit 1 on drift)
    python3 .room-burn-2026-10-04.py --apply     write
    --root DIR                                   prefix every live path (tests)
"""
import argparse
import hashlib
import os
import shutil
import sys
import tempfile

SLUG = "room-burn-2026-10-04"
ROOMBURN = "/usr/local/lib/free-llm/rigcore/common/roomburn.py"

# (live path, md5 live now = b4d6ac8, md5 after = the repo's file, hunks (old, new))
ENTRIES = [
    ("/usr/local/bin/review-server", "8afcb4e6b20c0b4f3f8ae99e6678eac2", "8223f68882cbfe1fa73a8845ad397fab", [
        ("import rigcore.common.places as _places\nfrom rigcore.outcome import (",
         "import rigcore.common.places as _places\nimport rigcore.common.roomburn as _roomburn\nfrom rigcore.outcome import ("),
        ("    def produce():\n        found = {}\n        for project in candidates():\n            root = os.path.join(PROJECTS_ROOT, project, \"docs\", \"TASKS\")",
         "    def produce():\n        found = {}\n"
         "        burn = _roomburn.of_task(SNAP_DIR)         # rooms opened / thrown away empty per task today (rigcore.common.roomburn)\n"
         "        for project in candidates():\n            root = os.path.join(PROJECTS_ROOT, project, \"docs\", \"TASKS\")"),
        ("                                      \"audit_hold\": task_audit_hold(project, task_id)})\n            done = os.path.join(root, \"done\")",
         "                                      \"audit_hold\": task_audit_hold(project, task_id),\n"
         "                                      \"rooms_opened\": burn.get((project, task_id), {}).get(\"opened\", 0),\n"
         "                                      \"empty_rooms\": burn.get((project, task_id), {}).get(\"empty\", 0)})\n"
         "            done = os.path.join(root, \"done\")"),
    ]),
    ("/usr/local/share/review-panel/cards.js", "c65df75d8faa0c9bb52abf58318f96e7", "96180b33f81da85a2facc5ae9a62c11a", [
        ("    r_out_of_steps: \"Кімната вичерпала кроки.\", r_gave_up: \"Кімнату покинуто після повторів.\",",
         "    r_empty_rooms: \"Збій rig: за добу на цю задачу відкрито кімнат {opened}, порожніх з них {rooms}. Кімната не змогла передати "
         "задачу новій, і rig не відкриватиме нових, поки не зміниться причина.\",\n"
         "    r_out_of_steps: \"Кімната вичерпала кроки.\", r_gave_up: \"Кімнату покинуто після повторів.\","),
        ("    r_out_of_steps: \"The room ran out of steps.\", r_gave_up: \"The room was given up after retries.\",",
         "    r_empty_rooms: \"Rig fault: {opened} rooms were opened on this task today, {rooms} of them empty. A room could not hand the "
         "task to a new one, and the rig opens no more until the reason changes.\",\n"
         "    r_out_of_steps: \"The room ran out of steps.\", r_gave_up: \"The room was given up after retries.\","),
    ]),
]


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return handle.read()


def patched(text, hunks):
    for old, new in hunks:
        if text.count(old) != 1:
            raise ValueError("anchor found %d times: %r" % (text.count(old), old[:70]))
        text = text.replace(old, new)
    return text


def write(path, text):
    bak = path + ".bak-" + SLUG
    if not os.path.exists(bak):
        shutil.copy2(path, bak)
    mode = os.stat(path).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix="." + os.path.basename(path) + ".")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--root", default="")
    args = parser.parse_args()
    where = lambda live: (args.root.rstrip("/") + live) if args.root else live
    plan, drift = [], []
    for live, before, after, hunks in ENTRIES:
        path = where(live)
        try:
            text = read(path)
        except OSError:
            drift.append("%s: cannot read" % path)
            continue
        have = md5(text)
        if have == after:
            print("  [ok] %s already installed" % path)
        elif have != before:
            drift.append("%s: md5 %s, expected %s (b4d6ac8) or %s (installed)" % (path, have, before, after))
        else:
            try:
                new = patched(text, hunks)
            except ValueError as error:
                drift.append("%s: %s" % (path, error))
                continue
            if md5(new) != after:
                sys.exit("%s: the hunks do not make the repo's file (md5 %s, expected %s)" % (path, md5(new), after))
            plan.append((path, new))
    for line in drift:
        print("  [!!] DRIFT %s" % line)
    if drift:
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    if not plan:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    if args.apply and not os.path.exists(where(ROOMBURN)):
        print("  [!!] %s is missing: install rigcore first (devtools-stacks/rig-core/install --ref <sha>); nothing written" % where(ROOMBURN))
        return 1
    for path, new in plan:
        if not args.apply:
            print("  [ ? ] %s would be replaced" % path)
        else:
            write(path, new)
            print("  [->] %s, md5 %s" % (path, md5(read(path))))
    if args.apply:
        for live, _before, after, _hunks in ENTRIES:
            if md5(read(where(live))) != after:
                sys.exit("%s: not the repo's file after install" % where(live))
        print("installed: every file has the repo's md5; restart review-server")
    return 0


if __name__ == "__main__":
    sys.exit(main())
