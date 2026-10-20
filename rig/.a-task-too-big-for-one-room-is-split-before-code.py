# -*- coding: utf-8 -*-
"""rig-bridge-2026-09-29-a-task-too-big-for-one-room-is-split-before-work-starts, part (a) only -
part (b) (the pre-dispatch size estimator and the planner completion in rig-autodispatch) is
deferred until after rig-core-2026-09-29-the-orchestrator-is-one-file-named-after-a-chat-app, per the
owner's own re-scoping.

Adds the sizing rule to the always-on workspace skill template
(devtools-stacks/oh-skills/01-workspace.md.tmpl, rendered by oh-workspace-skill into
/root/.openhands-canvas/skills/01-workspace.md): before writing code, a task needing more than ~3
files, more than one package, or independent acceptance items gets split into per-stage task files
(<task-id>-s1.md, ...), the room does stage 1 only and says so in its closing report, and every stage
must itself be a finished, working slice (an additive, tested, not-yet-wired API is fine; a stage that
only works once a later one lands is not). Measured need: pie-js-12 (5 review rounds, 3 fix rounds, an
escalation), pie-js-15 ('partial' after 3 review/2 fix rounds), pie-js-17 (a type error, tests green) -
all three wrote PLAN.md and started on everything in one sitting; all three were split by hand
afterwards. The hand-made split (pie-js-12-s1..s5, pie-js-15-s1..s3, commit 6dec8ea on `future`) is
named in the new section as the template to imitate.

A pure text change - one anchor, applied with `patch` the same way the wider bridge.py/review-server
changes in this same session were (unified diff, not a hand-anchored replace, kept auditable).

Idempotent: run again after the fix is live and it reports "already installed" and changes nothing.

Run on devtools (109) as root: python3 this.py [/usr/local/share/oh-skills/01-workspace.md.tmpl]
"""
import ast
import hashlib
import io
import os
import subprocess
import sys
import tempfile

PATH = sys.argv[1] if len(sys.argv) > 1 else "/usr/local/share/oh-skills/01-workspace.md.tmpl"
BAK = PATH + ".bak-a-task-too-big-for-one-room-is-split-before-code"
MARK = "A task too big for one room is split before code, not after"

DIFF = r'''
diff --git a/devtools-stacks/oh-skills/01-workspace.md.tmpl b/devtools-stacks/oh-skills/01-workspace.md.tmpl
index 9370356..5623126 100644
--- a/devtools-stacks/oh-skills/01-workspace.md.tmpl
+++ b/devtools-stacks/oh-skills/01-workspace.md.tmpl
@@ -157,6 +157,34 @@ specific name like `PLAN-billing.md` when one already exists. Write the steps as
 `- [x]` as they are done — chat scrolls away, a file survives and the user reads it with `/plan`. Keep
 the same items in `task_tracker`: that is what `/todo` and the Canvas task panel read.
 
+## A task too big for one room is split before code, not after
+
+Measured 2026-09-29: `pie-js-12` took 5 review rounds, 3 auto-fix rounds and an escalation; `pie-js-15`
+ended `partial` after 3 review rounds and 2 fix rounds; `pie-js-17` left a type error with tests green.
+All three wrote `PLAN.md` and started on everything the task named, in one sitting, on one branch. Both
+were split into stages by hand afterwards — the split is the fix; doing it **before** the first line of
+code is cheaper than doing it after three failed review rounds.
+
+Before writing any code, size the task: **more than about 3 files, more than one package, or independent
+acceptance items** (each provably done without the others) means it is too big for one sitting. When it
+is:
+
+1. Write one task file per stage next to the umbrella task, named `<task-id>-s1.md`, `-s2.md`, … — one
+   idea per file, not one file per changed function. Each stage's front matter names `depends_on:` the
+   stage(s) that must land first (or nothing, for the first), a `severity:` (`critical`/`major`/`minor`),
+   and **one** checkable acceptance sentence — the same shape every task file here already has.
+2. Do stage 1 only, in this sitting. Say so in the closing report: which stage this was, and that the
+   rest are filed as separate tasks.
+3. **Every stage must itself be a finished, working slice** — merged alone, it leaves the whole project
+   building, type-checking and passing its tests, with no behaviour change beyond what that one stage
+   states. A not-yet-wired API or module is fine to add in an early stage **only if it is additive**
+   (nothing existing calls it yet, so nothing existing can break) **and tested on its own**. A stage that
+   only works once some later stage also lands is not a stage — it is one task cut into unmerge-able
+   pieces, and it fails review the same way the whole task did before.
+
+The hand-made split of `components/pie-js` (`pie-js-12-s1` … `-s5`, `pie-js-15-s1` … `-s3`, commit
+`6dec8ea` on `future`) is the template to imitate — read it once before writing your first split.
+
 
 ## When a tool refuses
 
'''


def main():
    text = io.open(PATH, encoding="utf-8").read()
    if MARK in text:
        print("already installed, nothing to do (md5 %s)" % hashlib.md5(text.encode()).hexdigest())
        return
    fd_in, in_path = tempfile.mkstemp(suffix=".tmpl")
    os.close(fd_in)
    io.open(in_path, "w", encoding="utf-8", newline="\n").write(text)
    fd_diff, diff_path = tempfile.mkstemp(suffix=".diff")
    os.close(fd_diff)
    io.open(diff_path, "w", encoding="utf-8", newline="\n").write(DIFF)
    fd_out, out_path = tempfile.mkstemp(suffix=".tmpl")
    os.close(fd_out)
    try:
        result = subprocess.run(["patch", "-o", out_path, in_path],
                                stdin=io.open(diff_path, "rb"), capture_output=True)
        if result.returncode != 0:
            sys.exit("patch failed (rc=%d): %s" % (result.returncode,
                     result.stdout.decode("utf-8", "replace")[:2000]))
        new_text = io.open(out_path, encoding="utf-8").read()
    finally:
        for p in (in_path, diff_path, out_path):
            try:
                os.remove(p)
            except OSError:
                pass
    if not os.path.exists(BAK):
        with io.open(PATH, encoding="utf-8") as src, io.open(BAK, "w", encoding="utf-8", newline="\n") as out:
            out.write(src.read())
    mode = os.stat(PATH).st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(PATH), prefix=".01-workspace.md.")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_text)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    check = io.open(PATH, encoding="utf-8").read()
    if check.count(MARK) != 1:
        sys.exit("post-install assertion failed: marker not found exactly once")
    for must in ("<task-id>-s1.md", "depends_on:", "pie-js-12-s1", "6dec8ea"):
        if must not in check:
            sys.exit("post-install assertion failed: missing %r" % must)
    for marker in ("{{PROJECTS}}", "{{P1}}", "{{P2}}", "{{STACKS}}"):
        if marker not in check:
            sys.exit("post-install assertion failed: template placeholder %r lost" % marker)
    print("installed, md5 %s" % hashlib.md5(check.encode()).hexdigest())


if __name__ == "__main__":
    main()
