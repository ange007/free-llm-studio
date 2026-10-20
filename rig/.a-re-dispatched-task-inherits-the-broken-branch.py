#!/usr/bin/env python3
r"""A re-dispatched task no longer continues the broken branch of the room that failed it (host half).

Measured 2026-09-30 after s1-s4 went live: room 69368c1b (vicus-prod-47) was dispatched fresh from the panel
but `continue_task_branch()` put it on task/vicus-vicus-prod-47-no-checkout-decbf9ea, the branch of failed
room 8d7a5ef7 (15 commits, deleted tests, an unlocked dependency); it reported `done` over the same
"vicus: Tests: 12 failed" run. Room bae59ec2 (foundation-test-12) did the same on ada09bb7's branch.

review-server (installed file, /usr/local/bin/review-server on 109):
  * `redispatch_base()` - when the earlier attempt `existing_task_branch()` finds ended badly (its own outcome,
    a `done` over a red or unmeasured run, an open room-failures record), the new room is NOT put on that
    branch. It keeps the fresh `task/<project>-<task>-<cid8>` name and its tree is reset to the project's
    working branch (`base_branch()`, the merge gate's `into`), or to the old room's `refs/rig/best/<cid>`
    when that checkpoint's measured run beat the old tip's. The old branch is never touched.
  * `repoint_to_working_branch(..., ref=)` takes the checkpoint ref.
  * the choice is written as `база: <ref> - <why>` into the room's `basenote` tag, the dash row's `base_note`,
    the brief, rig-notify and the dispatch answer.
The rules themselves live in `rigcore.outcome` (install the rigcore release FIRST); without them this file
behaves exactly as before.

Idempotent (the slug is the marker), exact anchors (exit 2 on a miss), drift check against the a121043 copy
(exit 4 unless --allow-drift), ast.parse before install, temp + os.replace, mode preserved, `.bak-<slug>`
beside the file, post-install assertions.

Usage:  python3 rig/.a-re-dispatched-task-inherits-the-broken-branch.py [--panel PATH] [--allow-drift]
"""
import ast
import hashlib
import os
import pathlib
import shutil
import sys
import tempfile

SLUG = "a-re-dispatched-task-inherits-the-broken-branch"
MARK = "def redispatch_base(project, task):"
A121043_MD5 = "c8db8781ebf2f92e9b031b16551f4362"
DEFAULT = pathlib.Path(__file__).resolve().parent.parent / "devtools-stacks" / "host-scripts" / "review-server"

PAIRS = [
    ('''def repoint_to_working_branch(project, workdir, cid):
''', '''def repoint_to_working_branch(project, workdir, cid, ref=None):
'''),
    ('''    base = base_branch(project)
    if not base or not re.match(r"^[A-Za-z0-9._/-]+$", base):
        return "no working branch found (%r) - left where the canvas cut it" % base
    if not re.match(r"^/workspace/[A-Za-z0-9._/@-]+$", workdir or ""):
        return "unexpected working directory %r - left where the canvas cut it" % workdir
    script = ("cd %s || exit 1; "
              'if [ -n "$(git status --porcelain --untracked-files=no | head -1)" ]; then echo "DIRTY:yes"; '
              "else git reset -q --hard refs/heads/%s 2>&1 | tail -1; fi; "
              'echo "HEAD:$(git rev-parse HEAD)"' % (workdir, base))
''', '''    # `ref`: a full ref the tree goes onto instead of the working branch - an old room's
    # `refs/rig/best/<cid>` checkpoint (`redispatch_base()`).
    base = ref or base_branch(project)
    if not base or not re.match(r"^[A-Za-z0-9._/-]+$", base):
        return "no working branch found (%r) - left where the canvas cut it" % base
    if not re.match(r"^/workspace/[A-Za-z0-9._/@-]+$", workdir or ""):
        return "unexpected working directory %r - left where the canvas cut it" % workdir
    target_ref = ref or "refs/heads/" + base
    script = ("cd %s || exit 1; "
              'if [ -n "$(git status --porcelain --untracked-files=no | head -1)" ]; then echo "DIRTY:yes"; '
              "else git reset -q --hard %s 2>&1 | tail -1; fi; "
              'echo "HEAD:$(git rev-parse HEAD)"' % (workdir, target_ref))
'''),
    ('''    want = git(project, "rev-parse", "refs/heads/" + base).strip()
''', '''    want = git(project, "rev-parse", target_ref).strip()
'''),
    ('''    outcome_tool_call, render_outcome_section,
)
from rigcore.common.text import _trim_note, latinize
''', '''    outcome_tool_call, render_outcome_section,
)
# a-re-dispatched-task-inherits-the-broken-branch: optional like the ladder below - a host running an
# older rigcore release continues the earlier branch exactly as before.
try:
    from rigcore.outcome import (attempt_ended_badly as _attempt_ended_badly, choose_base as _choose_base,
                                 run_failed_count as _run_failed_count)
except ImportError:
    _attempt_ended_badly = _choose_base = _run_failed_count = None
from rigcore.common.text import _trim_note, latinize
'''),
    ('''                "outcome_note": tags.get("outcomenote") or "",
''', '''                "outcome_note": tags.get("outcomenote") or "",
                "base_note": tags.get("basenote") or "",
'''),
    ('''# rig-repo-2026-09-27-reset-task-branch-fails-on-a-stale-worktree: `git branch -f <b> <base>` refuses
''', '''ROOM_FAILURES_FILE = os.environ.get("ROOM_FAILURES_OUT", "/var/lib/review-server/room-failures.jsonl")


def room_failure_record(cid8):
    """The last room-failures record for this room, None when there is none or a `resolved` marker
    came after it (the same reading as room-failures' own `read_records()`)."""
    last = None
    try:
        with io.open(ROOM_FAILURES_FILE, encoding="utf-8") as handle:
            for line in handle:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if str(rec.get("cid8") or "") == cid8:
                    last = rec
    except OSError:
        return None
    return None if not last or last.get("resolved") else last


def redispatch_base(project, task):
    """None when the task's earlier attempt may be continued as it is (the one-branch-per-task rule).
    Otherwise a dict: {"ref": <ref the new room's tree goes onto, "" = refuse>, "kind", "line", "refusal"}.

    a-re-dispatched-task-inherits-the-broken-branch: an earlier room that ended badly (its own outcome,
    a `done` over a red or unmeasured run, or an open room-failures record) is not continued. The new room
    gets a branch of its own name, cut from the project's working branch (`base_branch()`, the merge
    gate's `into`) - or from the old room's `refs/rig/best/<cid>` checkpoint when its measured run beat the
    old tip's. The old branch is never touched. The rules are `rigcore.outcome`'s; this only reads facts.
    """
    if _attempt_ended_badly is None:
        return None
    branch, source = existing_task_branch(project, task)
    if not branch:
        return None
    full, row = source, {}
    try:
        names = [n for n in os.listdir(SNAP_DIR) if n.endswith(".goal.json") and n.startswith(source)]
        if names:
            full = names[0][: -len(".goal.json")]
            with io.open(os.path.join(SNAP_DIR, names[0]), encoding="utf-8") as handle:
                row = json.load(handle) or {}
    except Exception:                                              # noqa: BLE001
        row = {}
    why = _attempt_ended_badly(row, room_failure_record(str(source)[:8]))
    if not why:
        return None
    target = base_branch(project)
    if not target:
        return {"ref": "", "kind": "", "line": "", "refusal": "earlier attempt %s ended badly (%s) and the "
                "project has no working branch to start over from" % (branch, why)}
    tip = git(project, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch).strip()
    measured = str(row.get("test_head") or "")
    tip_failed = None
    if not measured or (tip and (tip.startswith(measured) or measured.startswith(tip))):
        tip_failed = _run_failed_count(row.get("test_line"), row.get("test_green"))
    best = None
    sha = git(project, "rev-parse", "--verify", "--quiet", "refs/rig/best/%s" % full).strip() if len(full) > 8 else ""
    if re.fullmatch(r"[0-9a-f]{7,40}", sha):
        snap = [s for s in (row.get("round_snapshots") or [])
                if sha.startswith(str(s.get("head") or "-")) or str(s.get("head") or "-").startswith(sha)]
        best = {"ref": "refs/rig/best/%s" % full, "sha": sha,
                "failed": snap[-1].get("failed") if snap else None}
    picked = _choose_base(target, {"failed": tip_failed}, best,
                          "рання кімната %s закінчила погано: %s" % (str(source)[:8], why))
    picked["refusal"] = ""
    return picked


# rig-repo-2026-09-27-reset-task-branch-fails-on-a-stale-worktree: `git branch -f <b> <base>` refuses
'''),
    ('''    native_branch = ""
    continued_branch = ""
    if workdir and own_checkout(workdir, project):
''', '''    native_branch = ""
    continued_branch = ""
    fresh_base, base_line = None, ""
    if workdir and own_checkout(workdir, project):
'''),
    ('''                continued_branch, continue_note, continue_refusal = continue_task_branch(
                    project, task, host_dir, native_branch, cid)
''', '''                # a-re-dispatched-task-inherits-the-broken-branch: an earlier attempt that ended badly
                # is not continued - a new branch name, cut from the working branch or a better checkpoint.
                fresh_base = redispatch_base(project, task)
                if fresh_base:
                    continued_branch, continue_note, continue_refusal = "", "", fresh_base["refusal"]
                else:
                    continued_branch, continue_note, continue_refusal = continue_task_branch(
                        project, task, host_dir, native_branch, cid)
'''),
    ('''                note_action("room base", cid[:8], repoint_to_working_branch(project, workdir, cid))
''', '''                note_action("room base", cid[:8], repoint_to_working_branch(
                    project, workdir, cid, ref=(fresh_base or {}).get("ref") if (fresh_base or {}).get("kind") == "best" else None))
                if fresh_base:
                    keep["basenote"] = tag_fit(fresh_base["line"])
                    base_line = fresh_base["line"]
                    note_action("room base choice", cid[:8], base_line)
                    rig_notify_rooms("%s/%s: %s" % (project, task, base_line))
'''),
    ('''                              "taskfile": taskfile, "where": where} + brief_language()
''', '''                              "taskfile": taskfile, "where": where} + brief_language()
    if base_line:
        brief += "\\n\\n" + base_line
'''),
    ('''            "workdir": workdir, "branch": branch, "branch_why": "" if branch else branch_why,
            "keyed": keyed,''', '''            "workdir": workdir, "branch": branch, "branch_why": "" if branch else branch_why,
            "base": base_line,
            "keyed": keyed,'''),
]
MUST = ["def redispatch_base(project, task):", "def room_failure_record(cid8):",
        "def repoint_to_working_branch(project, workdir, cid, ref=None):", "fresh_base = redispatch_base(project, task)",
        '"base_note": tags.get("basenote") or ""', 'keep["basenote"] = tag_fit(fresh_base["line"])',
        "brief += \"\\n\\n\" + base_line", '"base": base_line,']


def main(argv):
    allow_drift = "--allow-drift" in argv
    argv = [a for a in argv if a != "--allow-drift"]
    path = DEFAULT
    if argv:
        if argv[0] != "--panel" or len(argv) != 2:
            sys.exit("usage: --panel PATH [--allow-drift]")
        path = pathlib.Path(argv[1])
    text = path.read_text(encoding="utf-8")
    if MARK in text:
        print("%s: already installed - nothing changed" % path.name)
    else:
        md5 = hashlib.md5(text.encode("utf-8")).hexdigest()
        if md5 != A121043_MD5 and not allow_drift:
            print("DRIFT: %s md5 %s is not the a121043 copy %s - someone else's change is on it. "
                  "Stop and reconcile, or rerun with --allow-drift if every anchor below still matches."
                  % (path.name, md5, A121043_MD5))
            sys.exit(4)
        for old, _new in PAIRS:
            if text.count(old) != 1:
                print("%s: anchor found %d times (want 1):\n%s" % (path.name, text.count(old), old[:240]))
                sys.exit(2)
        for old, new in PAIRS:
            text = text.replace(old, new, 1)
        ast.parse(text, filename=str(path))
        mode = os.stat(path).st_mode & 0o7777
        bak = path.with_name(path.name + ".bak-" + SLUG)
        if not bak.exists():
            shutil.copy2(path, bak)
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        print("%s: patched (%d anchors), backup %s" % (path.name, len(PAIRS), bak.name))
    final = path.read_text(encoding="utf-8")
    ast.parse(final, filename=str(path))
    for needle in MUST:
        if needle not in final:
            print("post-install check failed: %s lacks %r" % (path.name, needle))
            sys.exit(3)
    print("ok")


main(sys.argv[1:])
