"""Deploy the no-commit ladder (bridge.py) and the resume-iteration limit (room-outcome-audit).

Justified by the measurement in
`docs/TASKS/proposed/rig-canvas-2026-09-16-a-room-can-run-13-hours-and-315-calls-with-no-commit-and-nothing-notices.md`:
room `a82e6190` (`pie-js-16`) ran 315 calls, 741 events, 13.7h, 0 commits, and nothing noticed while it
was `running` - every existing loop guard keys on repetition, none on lack of progress. And by the
correction found the same night: `max_iterations: 300` already caps every room, but resuming a held
room (`hold_stranded_lane()`) resets that cap - confirmed by reading `openhands-agent-server` 1.47.0's
own `LocalConversation.run()`/`arun()` (`iteration = 0`, a local variable, at the top of each call) and
by the live `/openapi.json` on 192.168.1.232, both checked 2026-09-16.

Two files, same discipline as `.deploy-refuses-a-no-op.py`: refuse unless the staged content both
differs from what is live and actually carries the change, preserve the file's mode, keep one backup,
atomic replace.
"""
import ast
import hashlib
import io
import os
import shutil

FILES = [
    ("/opt/stacks/oh-telegram/bridge.py", "/root/bridge.py.new-commitguard",
     ".bak-commitguard", "def commit_progress_recover"),
    ("/usr/local/bin/room-outcome-audit", "/root/room-outcome-audit.new-commitguard",
     ".bak-commitguard", "RESUME_ITERATION_LIMIT = 3"),
]

for path, new, bak_suffix, marker in FILES:
    text = io.open(new, encoding="utf-8").read()
    ast.parse(text)                                    # refuse to install anything that does not parse

    if marker not in text:
        raise SystemExit("REFUSING %s: the staged file does not contain %r - wrong source"
                         % (path, marker))

    current = io.open(path, "rb").read()
    fresh = text.encode("utf-8")
    if hashlib.sha256(current).digest() == hashlib.sha256(fresh).digest():
        print("already patched %s - nothing to do" % path)
        continue

    mode = os.stat(path).st_mode
    bak = path + bak_suffix
    if not os.path.exists(bak):
        shutil.copyfile(path, bak)

    tmp = path + ".tmp-commitguard"
    with io.open(tmp, "wb") as fh:
        fh.write(fresh)
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    print("deployed %s (%d -> %d bytes), backup %s" % (path, len(current), len(fresh), bak))
