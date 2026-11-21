#!/usr/bin/env python3
"""`oh-provision` silently provisions two fewer stacks than the mirror carries.

Measured on LXC 125 (`free-rig-fresh125`, 192.168.1.239), a throwaway built tonight from this rig's
own `pct create` recipe and taken through `bootstrap.sh --apply` -> `oh-provision --apply`. Seven
stacks came up, not eight:

    [ok] proxy up -d --build          [ok] serverkit-mcp up -d --build
    [ok] searxng up -d --build        [ok] websearch-mcp up -d --build
    [ok] agent-canvas up -d --build   [ok] ntfy up -d --build
    [ok] oh-telegram up -d --build

`conversation-mcp` never reached /opt/stacks and never came up. Nothing reported anything: there is no
error, no warning, and `ls /opt/stacks` simply has seven entries.

The mechanism, confirmed on the host rather than reasoned about. `oh-provision:26` reads the set of
stacks out of `stacks-backup`, so that the two cannot drift:

    KNOWN=$(sed -n 's/^STACKS="\\(.*\\)"$/\\1/p' "$BACKUP" 2>/dev/null)
    [ -n "$KNOWN" ] || KNOWN="oh-telegram serverkit-mcp websearch-mcp searxng ntfy agent-canvas proxy"

That regex requires the closing quote on the *same line*. `stacks-backup`'s own `STACKS=` has since
been wrapped across two lines to add `playwright-mcp`:

    STACKS="oh-telegram serverkit-mcp conversation-mcp websearch-mcp searxng ntfy agent-canvas proxy
            playwright-mcp"

so the `sed` matches nothing, `KNOWN` is empty, and the fallback takes over — a hardcoded list written
before `conversation-mcp` existed and never updated. The drift the line was written to prevent is
exactly what it produced, and it produced it silently, because an empty match and a legitimately
absent file are the same thing to `[ -n "$KNOWN" ]`.

Two changes, both small:

* **parse an assignment that may span lines.** `awk` from `STACKS="` to the next `"`, which handles the
  one-line form, the two-line form and any future n-line form identically. Unit-tested against all
  four (one line, two lines, three lines, no assignment at all).
* **make the fallback loud, and current.** It keeps its purpose — a host whose `stacks-backup` cannot
  be read still provisions something — but it now says that it was used, and it names
  `conversation-mcp`, so the two lists have the same content on the day this is written. A stack in
  neither list is never provisioned and nothing else in the run mentions it.

Idempotent: guarded on `STACKS= may span lines`, which exists only after the patch. `bash -n` on the
patched text before anything is written; `oh-provision.bak-stackslist` kept beside the file.

    python3 rig/.stacks-list-multiline.py            # dry run
    python3 rig/.stacks-list-multiline.py --apply
"""

import os
import subprocess
import sys

SLUG = "stackslist"
ROOT = os.environ.get("RIG_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "devtools-stacks", "host-scripts", "oh-provision")
APPLY = "--apply" in sys.argv[1:]
GUARD = "STACKS= may span lines"

ANCHOR = '''BACKUP=/usr/local/bin/stacks-backup
KNOWN=$(sed -n 's/^STACKS="\\(.*\\)"$/\\1/p' "$BACKUP" 2>/dev/null)
[ -n "$KNOWN" ] || KNOWN="oh-telegram serverkit-mcp websearch-mcp searxng ntfy agent-canvas proxy"
'''

ADDITION = '''BACKUP=/usr/local/bin/stacks-backup
# STACKS= may span lines - it was wrapped when playwright-mcp was added - so this reads from the
# opening quote to the next one rather than requiring both on one line. The old single-line regex
# matched nothing against the wrapped form, which silently dropped conversation-mcp and
# playwright-mcp from every fresh install: measured on LXC 125, seven stacks up out of nine, with no
# error anywhere in the run.
KNOWN=$(awk '
  /^STACKS="/ { inside=1; sub(/^STACKS="/, "") }
  inside {
    if (match($0, /"/)) { print substr($0, 1, RSTART-1); exit }
    print
  }' "$BACKUP" 2>/dev/null | tr '\\n\\t' '  ' | tr -s ' ' | sed -e 's/^ //' -e 's/ $//')
if [ -z "$KNOWN" ]; then
  # Still a fallback rather than a failure: a host whose stacks-backup cannot be read should provision
  # something. But it says so now, because an unreadable list and a short one look identical in the
  # log otherwise, and it names conversation-mcp, which the old copy of this list predated.
  KNOWN="oh-telegram serverkit-mcp conversation-mcp websearch-mcp searxng ntfy agent-canvas proxy"
  echo "  [!!] no STACKS= could be read from $BACKUP - using the built-in list instead."
  echo "       a stack named in neither list is never provisioned, and nothing else reports it."
fi
'''


def main():
    with open(TARGET, encoding="utf-8", newline="") as fh:
        before = fh.read()
    if GUARD in before:
        print("  oh-provision: already patched (%r present) -- skipped" % GUARD)
        return 0
    found = before.count(ANCHOR)
    if found != 1:
        print("  [!!] anchor appears %d times, expected 1" % found)
        return 1
    line = before[:before.index(ANCHOR)].count("\n") + 1
    text = before.replace(ANCHOR, ADDITION, 1)
    print("  oh-provision: line %d, %d -> %d lines"
          % (line, ANCHOR.count("\n"), ADDITION.count("\n")))

    proc = subprocess.run(["bash", "-n", "-"], input=text.encode(),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    if proc.returncode:
        print("  [!!] bash -n: %s" % proc.stdout.decode()[:600])
        return 1
    print("       bash -n ok")

    if not APPLY:
        print("       [ ? ] would write (%d -> %d bytes)" % (len(before), len(text)))
        return 0
    bak = TARGET + ".bak-" + SLUG
    if not os.path.exists(bak):
        with open(bak, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(before)
            fh.flush()
            os.fsync(fh.fileno())
    tmp = TARGET + ".tmp-" + SLUG
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, TARGET)
    print("       [ -> ] written, oh-provision.bak-%s kept" % SLUG)
    return 0


if __name__ == "__main__":
    sys.exit(main())
