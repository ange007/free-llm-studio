#!/usr/bin/env python3
"""The two test-slot knobs leave the "Робота" card for their own "Оператор" card on /settings (devtools, CT 109).

Settings are grouped by what the owner decides. `tests.slot_ttl_hours` and `tests.slots_max_gb` (8599ea8) are test-infrastructure knobs, an operator's, and they
had landed in the owner's "Робота" card beside the autodispatch mode and rooms-at-once. The registry now puts them in the section `operator`; this page gets a card
for it (after "Диспетчеризація", with the same undo line) and its two headings.

Host: devtools. File:
  /usr/local/share/review-panel/pages/settings.html
The registry half is rigcore (rigcore/common/settings.py), delivered by devtools-stacks/rig-core/install --ref <sha of the commit that carries this script>.

The file is touched only when its live md5 is exactly the 'from' md5 (measured on the host on 2026-10-05, equal to origin/main 1b1c35d); the 'to' md5 means
"already installed"; anything else is drift and NOTHING is written. The patched text must come out with the 'to' md5 (the repo's file) before it is written. A first
backup `.bak-operator-card` is kept beside the file; --rollback restores it. Writes only with --apply.

Usage:  python3 this.py [--root DIR] [--apply] | --rollback [--apply]
"""
import argparse
import ast
import hashlib
import io
import os
import shutil
import subprocess
import sys

SLUG = "operator-card"
BASE = "1b1c35d"
# [(repo path, live path, md5 'from' = the live file now (None: a new file), md5 'to' = the repo's file after this change, python?)]
FILES = [
    ("devtools-stacks/review-panel/pages/settings.html", "/usr/local/share/review-panel/pages/settings.html", "b239696dfdf9436d3c436e33f5628259", "935b8730d7d9ac79689c3ba4ebcffd03", False),
]
UNITS = ()

STEPS = """
Installed. Now:
  1. rigcore:  devtools-stacks/rig-core/install --ref <sha of the commit that carries this script>   (moves the two keys to the section `operator`; restarts review-server)
  2. /settings shows "Робота" with two controls and, after "Диспетчеризація", "Оператор" with the two test-slot steppers
Rollback:  python3 this.py --rollback --apply   (and roll rigcore back with its own --rollback)
"""

DIFF = r'''
diff --git a/devtools-stacks/review-panel/pages/settings.html b/devtools-stacks/review-panel/pages/settings.html
index 12c5d7f..e76b543 100644
--- a/devtools-stacks/review-panel/pages/settings.html
+++ b/devtools-stacks/review-panel/pages/settings.html
@@ -79,6 +79,7 @@ addDict({
     h_messenger_who: "Хто може діяти", s_messenger_who: "кому з чату дозволено витрачати квоту й змінювати стан",
     h_rig: "Rig", s_rig: "що відрізняє цей rig від такого самого — /etc/rig.conf",
     h_dispatch: "Диспетчеризація", s_dispatch: "стартова інструкція для кожної нової кімнати",
+    h_operator: "Оператор", s_operator: "тестові слоти на 109: скільки живуть і скільки диска займають",
     save: "зберегти", cancel: "скасувати", changed: "змінено: {n}",
     msgTest: "надіслати тестове", msgSending: "надсилаю…",
     tokenPresent: "є, {n} символів", tokenAbsent: "немає", tokenReplace: "введи новий, щоб замінити",
@@ -103,6 +104,7 @@ addDict({
     h_messenger_who: "Who may act", s_messenger_who: "who in the chat may spend quota and change state",
     h_rig: "Rig", s_rig: "what makes this rig different from another one just like it - /etc/rig.conf",
     h_dispatch: "Dispatch", s_dispatch: "a standing instruction for every new room",
+    h_operator: "Operator", s_operator: "test slots on 109: how long they live and how much disk they take",
     save: "save", cancel: "cancel", changed: "changed: {n}",
     msgTest: "send a test message", msgSending: "sending…",
     tokenPresent: "present, {n} characters", tokenAbsent: "absent", tokenReplace: "type a new one to replace it",
@@ -144,6 +146,7 @@ const CARDS = [
   {name: "messenger_who"},
   {name: "rig"},
   {name: "dispatch"},
+  {name: "operator", history: true},
 ];
 const WHERE_WORD = {browser: "whereBrowser", host: "whereHost", project: "whereProject",
                     bridge: "whereBridge", rig: "whereRig"};
'''

NEW = {}


def split_diff(text):
    """{repo path: [hunk, ...]} where a hunk is [(op, line), ...], from a `git diff`."""
    files, hunks, hunk = {}, None, None
    for line in text.strip("\n").split("\n"):
        if line.startswith("diff --git "):
            hunks, hunk = [], None
            files[line.split(" b/", 1)[1].strip()] = hunks
        elif hunks is None:
            continue
        elif line.startswith("@@"):
            hunk = []
            hunks.append(hunk)
        elif hunk is not None and line == "":
            hunk.append((" ", ""))
        elif hunk is not None and line[:1] in (" ", "-", "+"):
            hunk.append((line[0], line[1:]))
    return files


def find(lines, block):
    n = len(block)
    return [i for i in range(len(lines) - n + 1) if lines[i:i + n] == block]


def sides(hunk):
    return [t for op, t in hunk if op in " -"], [t for op, t in hunk if op in " +"]


def patch_text(src, hunks, path):
    """The patched text; exits on a context that is not found exactly once."""
    lines = src.split("\n")
    for hunk in hunks:
        old, new = sides(hunk)
        where = find(lines, old)
        if len(where) != 1:
            sys.exit("%s: a hunk's context was found %d times (the live file is not the one this was written against): %r"
                     % (path, len(where), old[:2]))
        lines[where[0]:where[0] + len(old)] = new
    return "\n".join(lines)


def md5_text(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def read(path):
    return io.open(path, encoding="utf-8", newline="").read()


def write(real, text, executable):
    """Write `text` at `real` in one step, after keeping the FIRST backup of what was there (a new file has none)."""
    tmp = real + ".tmp-" + SLUG
    os.makedirs(os.path.dirname(real), exist_ok=True)
    io.open(tmp, "w", encoding="utf-8", newline="").write(text)
    backup = real + ".bak-" + SLUG
    if os.path.exists(real):
        if not os.path.exists(backup):
            shutil.copy2(real, backup)
        shutil.copymode(real, tmp)
    else:
        os.chmod(tmp, 0o755 if executable else 0o644)
    os.replace(tmp, real)


def systemd(root):
    if root:
        return
    for cmd in UNITS:
        done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        print("%s: %s" % (" ".join(cmd), "ok" if done.returncode == 0 else "FAILED " + done.stdout.strip()))


def rollback(root, apply):
    for _repo, live, before, _after, _py in FILES:
        real = root + live
        backup = real + ".bak-" + SLUG
        if before is None:
            what = "remove the file this script created" if os.path.exists(real) else "not there: nothing to undo"
        else:
            what = "restore the backup" if os.path.exists(backup) else "no backup: nothing to undo"
        print("%s: %s" % (real, what if apply else "would " + what))
        if apply and before is None and os.path.exists(real):
            os.unlink(real)
        elif apply and before is not None and os.path.exists(backup):
            shutil.copy2(backup, real)
    if apply:
        systemd(root)
        print("\nRolled back.")
    else:
        print("\n(nothing was changed: add --apply)")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="")
    ap.add_argument("--apply", action="store_true", help="write (without it: only say what would happen)")
    ap.add_argument("--rollback", action="store_true", help="undo this install (with --apply)")
    args = ap.parse_args()
    root = args.root
    if args.rollback:
        return rollback(root, args.apply)
    hunks = split_diff(DIFF)
    plan, drift = [], []
    for repo, live, before, after, is_python in FILES:
        real = root + live
        exists = os.path.exists(real)
        if before is None and not exists:
            new = NEW[repo]
            if md5_text(new) != after:
                drift.append("%s: the embedded file has md5 %s, not the repo's %s" % (repo, md5_text(new), after))
            else:
                if is_python:
                    ast.parse(new)
                plan.append((real, new, is_python))
                print("%s: a new file" % real)
            continue
        if not exists:
            drift.append("%s does not exist - this is not the host this change was written for" % real)
            continue
        text = read(real)
        have = md5_text(text)
        if have == after:
            print("%s: already installed (md5 %s)" % (real, have))
        elif before is None or have != before:
            drift.append("%s: md5 %s is neither the file this was written against (%s) nor the installed file (%s)"
                         % (real, have, before or "absent", after))
        else:
            new = patch_text(text, hunks[repo], real)
            if md5_text(new) != after:
                drift.append("%s: the patch gives md5 %s, not the repo's %s" % (real, md5_text(new), after))
            else:
                if is_python:
                    ast.parse(new)
                plan.append((real, new, is_python))
                print("%s: md5 %s as expected" % (real, have))
    if drift:
        for line in drift:
            print("DRIFT " + line)
        print("nothing written: a drifted file belongs to someone else's unfinished change")
        return 1
    if not plan:
        print("already installed: every file has the repo's md5, nothing to do")
        return 0
    for real, new, is_python in plan:
        if not args.apply:
            print("%s: would be written" % real)
        else:
            write(real, new, is_python)
            print("%s: written (first backup %s.bak-%s, if it existed)" % (real, real, SLUG))
    if args.apply:
        if any(real.endswith((".timer", ".service")) for real, _new, _py in plan):
            systemd(root)
        print(STEPS)
    else:
        print("\n(nothing was written: add --apply)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
