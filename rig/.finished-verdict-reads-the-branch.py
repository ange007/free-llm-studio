"""Deploy room-outcome-audit's branch-aware finished-room verdict.

Justified by two measurements:

* `docs/TASKS/proposed/rig-canvas-2026-09-16-a-finished-room-can-also-have-committed-nothing.md`:
  room `895df49c` reached `finished` with its task file untouched and its branch genuinely holding
  0 commits, and the only ladder that watches for a no-commit room (`RESUME_ITERATION_LIMIT` in
  `hold_stranded_lane()`) only fires on a *running* room crossing a call threshold - a room that
  finishes quickly never reaches it.
* The devtools host itself, 2026-09-16: room `d1497bf6` (task `pie-js-14-the-layer-model-question`)
  had 7 real commits on its own branch - the `pie-editor/` extraction series - and the exact same
  "finished without writing into its task file" verdict fired for it as for `895df49c`, because the
  loop that produces that verdict never reads a room's own branch, only whether the *shared* task
  file's mtime moved. An inverted verdict (calling a delivering room a failure) is worse than a miss.

Both are the same root cause: the `finished` loop in `room-outcome-audit` treats "task file untouched"
as "produced nothing" without ever asking git. The fix reads `task_branch_empty()` - already in this
file, already used by `hold_stranded_lane()`'s own give-up notice for a *held* room - off the same
`tags.branch` a `finished` room already carries, and only then decides which of three distinct verdicts
applies: branch confirmed empty (the same "produced nothing" notice a stalled room gets), branch holds
commits (a different, lesser complaint - committed but did not write up), or branch unreadable (report
the uncertainty, never guess "empty"). The same read now also gates the lane-based auto-delete-and-
redispatch a few lines above it, which previously deleted a `finished` room on a bad-lane guess alone
without ever checking whether that was actually safe.

Same discipline as `.commit-guard-and-resume-limit.py`: refuse unless the staged content both differs
from what is live and actually carries the change, preserve the file's mode, keep one backup, atomic
replace.
"""
import ast
import hashlib
import io
import os
import shutil

PATH = "/usr/local/bin/room-outcome-audit"
STAGED = "/root/room-outcome-audit.new-finishedverdict"
BAK_SUFFIX = ".bak-finishedverdict"
MARKERS = (
    "branch_empty = task_branch_empty(project, branch)",
    "A room finished with real commits, but never wrote up its task file.",
    "A room finished having produced nothing.",
    "and branch_empty is True:",
)


def main():
    text = io.open(STAGED, encoding="utf-8").read()
    ast.parse(text)                                    # refuse to install anything that does not parse

    missing = [marker for marker in MARKERS if marker not in text]
    if missing:
        raise SystemExit("REFUSING %s: the staged file is missing %r - wrong source" % (PATH, missing))

    current = io.open(PATH, "rb").read()
    fresh = text.encode("utf-8")
    if hashlib.sha256(current).digest() == hashlib.sha256(fresh).digest():
        print("already patched %s - nothing to do" % PATH)
        return

    mode = os.stat(PATH).st_mode
    bak = PATH + BAK_SUFFIX
    if not os.path.exists(bak):
        shutil.copyfile(PATH, bak)

    tmp = PATH + ".tmp-finishedverdict"
    with io.open(tmp, "wb") as fh:
        fh.write(fresh)
    os.chmod(tmp, mode)
    os.replace(tmp, PATH)
    print("deployed %s (%d -> %d bytes), backup %s" % (PATH, len(current), len(fresh), bak))

    # Prove the install actually took, not just that it did not crash.
    installed = io.open(PATH, encoding="utf-8").read()
    backed_up = io.open(bak, encoding="utf-8").read()
    assert all(marker in installed for marker in MARKERS), "installed file is missing a marker"
    assert installed != backed_up, "installed file is byte-identical to its own backup"
    print("verified: live file carries the change and differs from %s" % bak)


if __name__ == "__main__":
    main()
