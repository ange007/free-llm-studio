#!/usr/bin/env python3
r"""A failed preview build reports its own exit code, not 0.

Measured 2026-09-23 20:44 on the first card preview this rig built by itself (room 902c23b8, stack
pie-js-pv-902c23b8, rig/.a-room-ends-with-a-card-the-owner-can-open.py): the build failed in tsc
("Cannot find name 'DrawMode'", "Property 'pathPreview' does not exist") and sk-run printed
"the demo did not build or start (exit 1)" - and then `---EXIT:0---`. `remove_stack`, called to clean
the failed stack up, assigns the global `rc` (compose down's status), so the marker after it carried the
clean-up's 0 instead of the build's 1. Every serve_for / create_app caller was told a failed build
succeeded; the card said "код 0".

  * sk-run: the build's status is kept in `build_rc` before the clean-up and printed in the marker.
  * bridge.py preview_result(): the code is read from sk-run's own "(exit N)" line when it is there,
    so a card is right on a host that has not taken the sk-run half yet.

Idempotent (the slug is the marker), exact anchors, exits non-zero on a miss, ast.parse / bash -n before
install, temp + os.replace, mode preserved, `.bak-<slug>` beside each file, post-install assertions.

Usage:  python3 rig/.a-room-ends-with-a-card-the-owner-can-open-exit.py [--bridge P] [--skrun P]
        (no arguments: the two repository copies)
"""
import ast
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

SLUG = "a-room-ends-with-a-card-the-owner-can-open-exit"
MARK = SLUG

TOP = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks"
DEFAULTS = {"--bridge": TOP / "oh-telegram" / "bridge.py",
            "--skrun": TOP / "app-host-scripts" / "sk-run"}

BRIDGE = [(
    '''    if urls and code == 0:
        return {"state": "up", "urls": urls, "expires": expires, "code": code}
''', '''    # a-room-ends-with-a-card-the-owner-can-open-exit: sk-run's own "(exit N)" is the build's status;
    # its marker carried the clean-up's 0 until that was fixed.
    built = re.search(r"did not build or start \\(exit (\\d+)\\)", out)
    if built:
        return {"state": "failed", "code": int(built.group(1)), "errors": build_error_lines(out)}
    if urls and code == 0:
        return {"state": "up", "urls": urls, "expires": expires, "code": code}
''')]
BRIDGE_ASSERT = ['built = re.search(r"did not build or start \\(exit (\\d+)\\)", out)']

SKRUN = [(
    '''      echo "the demo did not build or start (exit $rc); the stack is removed again, nothing is left behind"
      cd / && remove_stack "$name" >/dev/null 2>&1
      echo "---EXIT:$rc---"
''', '''      echo "the demo did not build or start (exit $rc); the stack is removed again, nothing is left behind"
      # a-room-ends-with-a-card-the-owner-can-open-exit: remove_stack sets the global rc (compose down's
      # status), so the marker printed after it said 0 for a build that had failed.
      build_rc=$rc
      cd / && remove_stack "$name" >/dev/null 2>&1
      echo "---EXIT:$build_rc---"
''')]
SKRUN_ASSERT = ['echo "---EXIT:$build_rc---"']


def check_syntax(text, path, kind):
    if kind == "python":
        ast.parse(text, filename=str(path))
        return
    # On stdin rather than through a temporary file: the same check then works where `bash` cannot see
    # the Python side's temporary directory (WSL's bash called from Windows).
    done = subprocess.run(["bash", "-n"], input=text.encode("utf-8"), capture_output=True)
    if done.returncode != 0:
        print("%s: bash -n failed: %s" % (path, done.stderr.decode("utf-8", "replace").strip()[:300]))
        sys.exit(4)


def patch(path, pairs, kind, must):
    path = pathlib.Path(path)
    text = path.read_text(encoding="utf-8")
    if MARK in text:
        print("%s: already patched - nothing changed" % path.name)
    else:
        for old, _new in pairs:
            if text.count(old) != 1:
                print("%s: anchor found %d times (want 1):\n%s" % (path.name, text.count(old), old[:240]))
                sys.exit(2)
        for old, new in pairs:
            text = text.replace(old, new, 1)
        check_syntax(text, path, kind)
        mode = os.stat(path).st_mode & 0o7777
        bak = path.with_name(path.name + ".bak-" + SLUG)
        if not bak.exists():
            shutil.copy2(path, bak)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        print("%s: patched (%d anchors), backup %s" % (path.name, len(pairs), bak.name))
    text = path.read_text(encoding="utf-8")
    check_syntax(text, path, kind)
    for needle in must:
        if needle not in text:
            print("post-install check failed: %s lacks %r" % (path.name, needle))
            sys.exit(3)


def main(argv):
    chosen = {}
    it = iter(argv)
    for flag in it:
        if flag not in DEFAULTS:
            sys.exit("unknown argument %s (want --bridge / --skrun PATH)" % flag)
        chosen[flag] = pathlib.Path(next(it))
    if not argv:
        chosen = dict(DEFAULTS)
    if "--bridge" in chosen:
        patch(chosen["--bridge"], BRIDGE, "python", BRIDGE_ASSERT)
    if "--skrun" in chosen:
        patch(chosen["--skrun"], SKRUN, "shell", SKRUN_ASSERT)
    print("ok")


main(sys.argv[1:])
