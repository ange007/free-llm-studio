#!/usr/bin/env python3
"""Cap a piped tool/test observation at the source, keeping head, tail and every failure line.

Not a hook: `PostToolUse` cannot rewrite `tool_response` (the SDK's hook output carries only
`decision`/`reason`/`additionalContext`), so the only place left to shrink real command output before it
reaches context is inside the command line itself, as a plain pipe - no model call.

The trimming itself is `obs_trim.py` (next to this file), shared with the rig's own test/build tools
(serverkit-mcp). This file is the pipe: it reads stdin, calls `obs_trim.trim`, saves the raw log under
`.freellm/obs/` in the room's own tree and names its path.

Usage inside a room's own terminal command:

    { <verbose command>; } 2>&1 | python3 /home/openhands/.openhands/hooks/obs-cap.py test '<verbose command>'; echo "exit code: ${PIPESTATUS[0]}"

The third argument (optional) is the command itself, shown as a `$ ` line ahead of the trimmed output.
`obs-cap-guard.py` (the paired `pre_tool_use` hook) asks for exactly this pipe, for every room, on commands it
recognises as verbose, unless the setting `rooms.trim_terminal_output` is switched off. The echo of the first
pipe member's status is what keeps the exit code: a pipe's own status is the last member's.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from obs_trim import (MAX_CHARS, HEAD_LINES, TAIL_LINES, FAILURE_RE, SUMMARY_RE, WARNING_RE,  # noqa: E402,F401
                      cap, trim)

OBS_DIR = ".freellm/obs"


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "output"
    command = sys.argv[2] if len(sys.argv) > 2 else ""
    try:
        content = sys.stdin.read()
    except Exception:                                        # noqa: BLE001 - never block a command
        return 0
    text, _path = trim(content, OBS_DIR, label=label, command=command, gitignore=True)
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
