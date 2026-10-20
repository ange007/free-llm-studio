#!/usr/bin/env python3
"""Install pilot 1/2 (trim observations, cache reads) on devtools LXC 109's canvas hooks.

Motivated by `docs/TASKS/proposed/rig-canvas-2026-09-27-pilot-trim-observations-and-cache-reads.md`,
built on the already-live `dedupe-reads.py`/`big-read-guard.py` (2026-09-21) and the two research docs
`docs/research/2026-09-27-small-models-in-rooms.md` and `-why-rooms-do-not-finish.md`.

Writes four files under /root/.openhands-canvas/hooks (bind-mounted read-only-by-convention into
agent-canvas as /home/openhands/.openhands/hooks — no restart needed, hooks-dispatch.py is re-read
fresh on every tool call):
  - obs-cap.py            (new)  the pipe filter a room uses to cap verbose command output itself
  - obs-cap-guard.py       (new)  pre_tool_use guard asking for that pipe, pilot-gated, off by default
  - dedupe-reads.py        (edit) same behaviour for every room; a pilot-gated short message on top
  - hooks-dispatch.py      (edit) registers obs-cap-guard in ORDER

Everything here is inert for a conversation that never gets a
`hooks-state/pilot-<session_id>.json` marker — this is what "new rooms only, do not disturb running
rooms" means in practice: no marker, no behaviour change, proven in `.scratch/test-pilot-hooks.py`
(20/20 local assertions) and by an end-to-end run of the real `hooks-dispatch.py` dispatch chain
against both a pilot and a non-pilot session_id before this script ever touched the live files.

Idempotent: running it again with identical source content is a no-op (content-equality check per
file, not a marker string — there is no single anchor line to grep for four different files).
"""
import os
import sys

HOOKS_DIR = "/root/.openhands-canvas/hooks"
# `../`-relative to this script, exactly as `rig-ops run_patch` stages sibling sources under
# /tmp/rig-ops-stage/ before running a patch — run any other way, this resolves against a real
# checkout of the rig repo instead.
SOURCE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                          "devtools-stacks", "canvas-workspace")

FILES = ("obs-cap.py", "obs-cap-guard.py", "dedupe-reads.py", "hooks-dispatch.py")


def read_new(name):
    path = os.path.join(SOURCE_DIR, name)
    if not os.path.isfile(path):
        print("!! cannot find source for %s at %s" % (name, path))
        sys.exit(1)
    with open(path, "rb") as fh:
        return fh.read()


def main():
    os.makedirs(HOOKS_DIR, exist_ok=True)
    changed = []
    for name in FILES:
        target = os.path.join(HOOKS_DIR, name)
        new_content = read_new(name)
        try:
            import ast
            ast.parse(new_content.decode("utf-8"))
        except SyntaxError as error:
            print("!! %s does not parse: %s" % (name, error))
            sys.exit(1)

        old_content = b""
        if os.path.isfile(target):
            with open(target, "rb") as fh:
                old_content = fh.read()

        if old_content == new_content:
            print("  [ok] %s already installed (content-identical)" % name)
            continue

        if old_content:
            backup = target + ".bak-pilot-trim-cache"
            with open(backup, "wb") as fh:
                fh.write(old_content)

        tmp = target + ".tmp-pilot-trim-cache"
        with open(tmp, "wb") as fh:
            fh.write(new_content)
        mode = 0o644
        if os.path.isfile(target):
            mode = os.stat(target).st_mode & 0o7777
        os.chmod(tmp, mode)
        os.replace(tmp, target)
        changed.append(name)
        print("  [written] %s (%d bytes)" % (name, len(new_content)))

    # Post-install assertions
    dispatch_path = os.path.join(HOOKS_DIR, "hooks-dispatch.py")
    with open(dispatch_path, encoding="utf-8") as fh:
        dispatch_src = fh.read()
    assert "obs-cap-guard" in dispatch_src, "hooks-dispatch.py does not register obs-cap-guard"
    assert os.path.isfile(os.path.join(HOOKS_DIR, "obs-cap.py"))
    assert os.path.isfile(os.path.join(HOOKS_DIR, "obs-cap-guard.py"))

    if changed:
        print("changed: %s" % ", ".join(changed))
    else:
        print("nothing to do — already installed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
