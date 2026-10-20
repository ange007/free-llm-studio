#!/usr/bin/env python3
"""hygiene_scan_project and base_branch_cmd build `git -C <root> ...` shell one-liners with `root`
substituted in unquoted - fine for every Linux project path this rig has ever pointed at (no spaces, no
backslashes), but the same unquoted substitution is a real shell bug regardless of OS: a path containing
a space would already word-split it, and a path containing a backslash - which the Windows-native test
harness for this exact file produces - gets silently mangled: bash strips a backslash before a
non-special character outside quotes, so `C:\\Users\\x` becomes `C:Usersx`, `git -C` opens nothing, and
every downstream section (`===STATUS===`, `===NUMSTAT===`, `===IGNORED===`) comes back empty rather than
erroring - `tests/test_hygiene.py`'s five scenario tests measured this as `findings == []` on every one
of them (2026-09-27, Windows/Git-Bash run of rig/run-tests). Quoting `@ROOT@`/`@BRANCH@`/`@R@` fixes it
on both platforms and changes nothing for any path that already worked.

Run on 109 as root: python3 this.py [/opt/stacks/oh-telegram/bridge.py]
"""
import ast
import hashlib
import os
import subprocess
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "/opt/stacks/oh-telegram/bridge.py"
BAK = PATH + ".bak-an-unquoted-root-breaks-on-a-backslash-path"
MARK = "always double-quoted once substituted in"

EDITS = [
    (
        '        \'git -C @ROOT@ diff --no-renames --name-status "$BASE"..@BRANCH@ 2>/dev/null; \'\n'
        "        'echo ===NUMSTAT===; '\n"
        '        \'git -C @ROOT@ diff --no-renames --numstat "$BASE"..@BRANCH@ 2>/dev/null | \'\n'
        "        'while IFS=$\\'\\\\t\\' read -r a r p; do '\n"
        '        \'if [ "$a" = "-" ] && [ "$r" = "-" ]; then \'\n'
        '        \'sz=$(git -C @ROOT@ cat-file -s "@BRANCH@:$p" 2>/dev/null); \'\n'
        '        \'printf "BIN\\\\t%s\\\\t%s\\\\n" "${sz:-0}" "$p"; \'\n'
        '        \'else printf "TXT\\\\t%s\\\\t%s\\\\t%s\\\\n" "$a" "$r" "$p"; fi; done; \'\n'
        "        'echo ===IGNORED===; '\n"
        '        \'git -C @ROOT@ diff --no-renames --name-only --diff-filter=AM "$BASE"..@BRANCH@ 2>/dev/null | \'\n'
        '        \'git -C @ROOT@ -c core.excludesFile="$PATFILE" check-ignore --no-index --stdin 2>/dev/null; \'\n',
        '        # @ROOT@ and @BRANCH@ are always double-quoted once substituted in: an unquoted `-C @ROOT@`\n'
        '        # is fine on every Linux project path seen so far, but a Windows-style root (backslash\n'
        '        # separators, as a test harness running on Windows produces) is exactly the kind of value an\n'
        '        # unquoted shell word mangles - bash strips a backslash before a non-special character outside\n'
        '        # quotes, so `C:\\Users\\x` becomes `C:Usersx` and every `-C` below silently opens nothing,\n'
        '        # falling through to empty output rather than an error. Quoting costs nothing on the paths that\n'
        '        # already worked and fixes the ones that did not (measured on Windows, 2026-09-27).\n'
        '        \'git -C "@ROOT@" diff --no-renames --name-status "$BASE".."@BRANCH@" 2>/dev/null; \'\n'
        "        'echo ===NUMSTAT===; '\n"
        '        \'git -C "@ROOT@" diff --no-renames --numstat "$BASE".."@BRANCH@" 2>/dev/null | \'\n'
        "        'while IFS=$\\'\\\\t\\' read -r a r p; do '\n"
        '        \'if [ "$a" = "-" ] && [ "$r" = "-" ]; then \'\n'
        '        \'sz=$(git -C "@ROOT@" cat-file -s "@BRANCH@:$p" 2>/dev/null); \'\n'
        '        \'printf "BIN\\\\t%s\\\\t%s\\\\n" "${sz:-0}" "$p"; \'\n'
        '        \'else printf "TXT\\\\t%s\\\\t%s\\\\t%s\\\\n" "$a" "$r" "$p"; fi; done; \'\n'
        "        'echo ===IGNORED===; '\n"
        '        \'git -C "@ROOT@" diff --no-renames --name-only --diff-filter=AM "$BASE".."@BRANCH@" 2>/dev/null | \'\n'
        '        \'git -C "@ROOT@" -c core.excludesFile="$PATFILE" check-ignore --no-index --stdin 2>/dev/null; \'\n',
    ),
    (
        "BASE_RULE_SH = (\n"
        "    'C=$(git -C @R@ rev-parse --path-format=absolute --git-common-dir 2>/dev/null); '\n"
        "    'M=$(dirname \"$C\" 2>/dev/null); BASE=; '\n"
        "    'if [ -n \"$C\" ] && [ -r \"$M/.freellm/branch\" ]; then '\n"
        "    'BASE=$(head -n1 \"$M/.freellm/branch\" | tr -d \\' \\\\t\\\\r\\'); fi; '\n"
        "    'if [ -n \"$BASE\" ] && ! git -C @R@ rev-parse --verify --quiet \"refs/heads/$BASE\" >/dev/null 2>&1; '\n"
        "    'then BASE=; fi; '\n"
        "    'if [ -z \"$BASE\" ] && [ -n \"$C\" ]; then '\n"
        "    'BASE=$(git --git-dir=\"$C\" symbolic-ref --quiet --short HEAD 2>/dev/null); '\n"
        "    'case \"$BASE\" in task/*|openhands/*|review/*) BASE=;; esac; fi; '\n"
        "    'if [ -z \"$BASE\" ]; then BASE=master; '\n"
        "    'git -C @R@ rev-parse --verify --quiet refs/heads/master >/dev/null 2>&1 || BASE=main; '\n"
        "    'git -C @R@ rev-parse --verify --quiet \"refs/heads/$BASE\" >/dev/null 2>&1 || '\n"
        "    'BASE=$(git -C @R@ rev-parse --abbrev-ref HEAD 2>/dev/null); fi; '\n"
        ")\n",
        "BASE_RULE_SH = (\n"
        "    # @R@ is always double-quoted once substituted in - see the note beside @ROOT@ in\n"
        "    # `hygiene_scan_project`'s template: unquoted, a Windows-style root mangles under bash's own\n"
        "    # backslash stripping outside quotes, and every `-C` below silently opens nothing.\n"
        "    'C=$(git -C \"@R@\" rev-parse --path-format=absolute --git-common-dir 2>/dev/null); '\n"
        "    'M=$(dirname \"$C\" 2>/dev/null); BASE=; '\n"
        "    'if [ -n \"$C\" ] && [ -r \"$M/.freellm/branch\" ]; then '\n"
        "    'BASE=$(head -n1 \"$M/.freellm/branch\" | tr -d \\' \\\\t\\\\r\\'); fi; '\n"
        "    'if [ -n \"$BASE\" ] && ! git -C \"@R@\" rev-parse --verify --quiet \"refs/heads/$BASE\" >/dev/null 2>&1; '\n"
        "    'then BASE=; fi; '\n"
        "    'if [ -z \"$BASE\" ] && [ -n \"$C\" ]; then '\n"
        "    'BASE=$(git --git-dir=\"$C\" symbolic-ref --quiet --short HEAD 2>/dev/null); '\n"
        "    'case \"$BASE\" in task/*|openhands/*|review/*) BASE=;; esac; fi; '\n"
        "    'if [ -z \"$BASE\" ]; then BASE=master; '\n"
        "    'git -C \"@R@\" rev-parse --verify --quiet refs/heads/master >/dev/null 2>&1 || BASE=main; '\n"
        "    'git -C \"@R@\" rev-parse --verify --quiet \"refs/heads/$BASE\" >/dev/null 2>&1 || '\n"
        "    'BASE=$(git -C \"@R@\" rev-parse --abbrev-ref HEAD 2>/dev/null); fi; '\n"
        ")\n",
    ),
]


def main():
    with open(PATH, encoding="utf-8") as f:
        text = f.read()
    if MARK in text:
        print("already installed, nothing to do (md5 %s)" % hashlib.md5(text.encode()).hexdigest())
        return
    for old, new in EDITS:
        if text.count(old) != 1:
            sys.exit("anchor miss (%d matches): %r" % (text.count(old), old[:100]))
        text = text.replace(old, new, 1)
    ast.parse(text)
    if not os.path.exists(BAK):
        with open(BAK, "w", encoding="utf-8") as out:
            out.write(open(PATH, encoding="utf-8").read())
    # bridge.py is a single-file bind mount into the oh-telegram container - write in place, never
    # os.replace (that would swap the inode out from under the mount).
    with open(PATH, "w", encoding="utf-8") as f:
        f.write(text)
    check = open(PATH, encoding="utf-8").read()
    if check.count(MARK) != 2 or 'git -C @ROOT@' in check or 'git -C @R@' in check:
        sys.exit("post-install assertion failed")
    print("installed, md5 %s" % hashlib.md5(check.encode()).hexdigest())
    subprocess.run(["docker", "restart", "oh-telegram"], check=True)


if __name__ == "__main__":
    main()
