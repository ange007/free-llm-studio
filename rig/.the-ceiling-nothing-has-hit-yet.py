#!/usr/bin/env python3
"""Re-measure big-read-guard.py's MAX_LINES/MAX_REFUSALS and dedupe-reads.py's MAX_REFUSALS/RELIEF_EVERY
against real usage now that both are genuinely per-conversation, and record the measurement in the comment
beside each number - this codebase explains every threshold with the evidence behind it, and until now
these two numbers were justified by a mechanism (rig-wide pooled state) that never actually worked that way.

Measured 2026-09-21 against every conversation retained on the devtools host (192.168.1.232) with real
tool-call history: `/root/.openhands-canvas/agent-canvas/conversations/*/events` and
`/root/.openhands-canvas/agent-canvas/retired/*/events`, 2026-08-17 through 2026-09-21. 45 conversation
directories exist; only 11 ever have a `file_editor` action in them (everything else is an opened-but-unused
room). Across those 11:

  * big-read-guard.py: every whole-file `file_editor view` call (no range given) was collected and matched
    to its observation to get the real line count of what was returned. The largest was 271 lines
    (theme-core/layouts/components/app-navbar/search-and-bookmark-data.ts), the next-largest 95, and every
    other one under 100. None of the 12 whole-file reads found were ever refused - MAX_LINES=500 has not
    fired once in the retained history, so there is nothing to move it against.
  * dedupe-reads.py: exactly one of the 11 conversations ever tripped this guard - a 2026-08-18 session
    re-reading vicus/resources/js/src/libs/websockets.js (83 lines) 3 times inside an 18-minute window
    before the file's own content changed and the streak reset ahead of a 4th refusal. RELIEF_EVERY=4 has
    never been exercised in the wild, and MAX_REFUSALS=300 has never been approached (3 is the highest
    real count, 1% of the ceiling).

Conclusion: no evidence argues for changing MAX_LINES, big-read-guard's MAX_REFUSALS, dedupe-reads'
MAX_REFUSALS, or RELIEF_EVERY in either direction - real usage never gets close enough to any of the four
to test them. This patch changes no numbers; it only adds the measurement as a comment beside each one, the
way every other threshold in this codebase already carries one.

Idempotent: a no-op once the marker comments are present in both files.
"""
import ast
import os
import subprocess
import sys

HOST = "root@192.168.1.232"
IDENTITY = os.path.expanduser("~/.ssh/id_ed25519")
LIVE_HOOK_DIR = "/root/.openhands-canvas/hooks"

FILES = {
    "big-read-guard.py": {
        "local": "/home/ange007/Domains/free-llm/devtools-stacks/canvas-workspace/big-read-guard.py",
        "old": (
            '# 1200 рядків - це ~20 КБ у '
            'спостереженні, '
            'тобто ~5 тис. токенів, '
            'які потім їдуть у '
            'кожному\n'
            '# наступному запиті '
            'цієї розмови. Заміря'
            'но: шість таких перег'
            'лядів у одній задачі. '
            '500 рядків -\n'
            '# межа, за якою читання'
            ' перестає бути дешев'
            'им.\n'
            'MAX_LINES = int(os.environ.get("BIG_READ_MAX_LINES", "500"))\n'
            'MAX_REFUSALS = 10\n'
        ),
        "new": (
            '# 1200 рядків - це ~20 КБ у '
            'спостереженні, '
            'тобто ~5 тис. токенів, '
            'які потім їдуть у '
            'кожному\n'
            '# наступному запиті '
            'цієї розмови. Заміря'
            'но: шість таких перег'
            'лядів у одній задачі. '
            '500 рядків -\n'
            '# межа, за якою читання'
            ' перестає бути дешев'
            'им.\n'
            '#\n'
            "# Re-measured 2026-09-21, now that the key below is genuinely per-conversation (was pooled\n"
            "# rig-wide until this same day - see the comment on `conv` further down). Every conversation\n"
            "# retained on this host with real tool-call history (agent-canvas/conversations + retired,\n"
            "# 2026-08-17 through 2026-09-21, 11 conversations that ever touched a file) was scanned for\n"
            "# `file_editor view` calls with no range: the largest whole-file read was 271 lines\n"
            "# (search-and-bookmark-data.ts), the next-largest 95, and every other one was under 100. Not\n"
            "# one of those reads was ever refused - MAX_LINES has not fired once in the retained history,\n"
            "# so there is no counter-example to move it either up or down. MAX_REFUSALS=10 is unexercised\n"
            "# for the same reason: a ceiling nothing has approached cannot be shown wrong. Both stay.\n"
            'MAX_LINES = int(os.environ.get("BIG_READ_MAX_LINES", "500"))\n'
            'MAX_REFUSALS = 10\n'
        ),
    },
    "dedupe-reads.py": {
        "local": "/home/ange007/Domains/free-llm/devtools-stacks/canvas-workspace/dedupe-reads.py",
        "old": (
            'STATE_DIR = "/home/openhands/.openhands/hooks-state"\n'
            'MIN_READS_BEFORE_REFUSING = 2          # the third identical read is the first one refused\n'
            'MAX_REFUSALS = 300                     # the limit for a whole conversation: only a real runaway loop reaches it\n'
            'RELIEF_EVERY = 4                       # every fourth refusal for one path lets the read through\n'
        ),
        "new": (
            'STATE_DIR = "/home/openhands/.openhands/hooks-state"\n'
            '\n'
            "# Re-measured 2026-09-21, now that this key is genuinely per-conversation (was pooled rig-wide\n"
            "# until this same day - see the comment on `conv` further down). Across every conversation\n"
            "# retained on this host with real tool-call history (agent-canvas/conversations + retired,\n"
            "# 2026-08-17 through 2026-09-21), exactly one ever tripped this guard: a 2026-08-18 session\n"
            "# re-reading vicus/resources/js/src/libs/websockets.js (83 lines) three times in an 18-minute\n"
            "# window before the file's own content changed and the streak reset before a 4th refusal.\n"
            "# That conversation never got past 3 refusals on that one path - RELIEF_EVERY has never been\n"
            "# exercised in the wild, and no conversation has reached even 1% of MAX_REFUSALS. Nothing in\n"
            "# real use argues for a smaller ceiling, and there is no data to size a larger one either, so\n"
            "# both numbers stay.\n"
            'MIN_READS_BEFORE_REFUSING = 2          # the third identical read is the first one refused\n'
            'MAX_REFUSALS = 300                     # the limit for a whole conversation: only a real runaway loop reaches it\n'
            'RELIEF_EVERY = 4                       # every fourth refusal for one path lets the read through\n'
        ),
    },
}
MARKERS = {
    "big-read-guard.py": "MAX_LINES has not fired once in the retained history",
    "dedupe-reads.py": "never got past 3 refusals on that one path",
}


def ssh(cmd):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                           "-i", IDENTITY, HOST, cmd], capture_output=True, text=True, timeout=120)


def scp(local, remote):
    return subprocess.run(["scp", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-i", IDENTITY,
                           local, "%s:%s" % (HOST, remote)], capture_output=True, text=True, timeout=120)


def main():
    for name, spec in FILES.items():
        local = spec["local"]
        marker = MARKERS[name]
        src = open(local, encoding="utf-8").read()
        if marker in src:
            print("%s: local source already patched" % name)
        else:
            if src.count(spec["old"]) != 1:
                print("%s: expected block not found (or not unique) - aborting" % name, file=sys.stderr)
                return 1
            src = src.replace(spec["old"], spec["new"], 1)
            ast.parse(src)
            open(local, "w", encoding="utf-8").write(src)
            print("%s: local source patched" % name)
        ast.parse(open(local, encoding="utf-8").read())

        live = LIVE_HOOK_DIR + "/" + name
        bak = live + ".bak-ceiling-remeasure"

        already = ssh("grep -c '%s' %s || true" % (marker, live)).stdout.strip()
        if already.isdigit() and int(already) > 0:
            print("%s: already installed live, nothing to do" % name)
            continue

        mode = ssh("stat -c %a " + live)
        if mode.returncode != 0:
            print("%s: could not read the live file: %s" % (name, mode.stderr), file=sys.stderr)
            return 1
        mode = mode.stdout.strip()

        if ssh("cp -p %s %s" % (live, bak)).returncode != 0:
            print("%s: backup failed" % name, file=sys.stderr)
            return 1

        tmp = "/tmp/%s.ceiling-remeasure" % name
        up = scp(local, tmp)
        if up.returncode != 0:
            print("%s: scp failed: %s" % (name, up.stderr), file=sys.stderr)
            return 1

        check = "python3 -c " + repr("import ast; ast.parse(open('%s').read())" % tmp)
        install = ssh("%s && chmod %s %s && mv %s %s" % (check, mode, tmp, tmp, live))
        if install.returncode != 0:
            print("%s: install failed: %s" % (name, install.stderr), file=sys.stderr)
            return 1

        after = ssh("grep -c '%s' %s || true" % (marker, live)).stdout.strip()
        if not after.isdigit() or int(after) < 1:
            print("%s: post-install verify failed" % name, file=sys.stderr)
            return 1
        in_bak = ssh("grep -c '%s' %s || true" % (marker, bak)).stdout.strip()
        if not in_bak.isdigit() or int(in_bak) != 0:
            print("%s: the backup already carries the change - refusing" % name, file=sys.stderr)
            return 1

        print("%s: installed and verified" % name)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
