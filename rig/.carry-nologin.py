# -*- coding: utf-8 -*-
"""The carrier read the container's login banner as a list of filenames.

`pct exec <id> -- bash -lc "ls …"` runs a **login** shell, which prints the MOTD - the same banner that has
been decorating every command tonight - and the loop then dutifully tried to carry files called `Address:`
and `192.168.1.162`. It even pushed a few to the panel.

`bash -c` does not read the profile, and a `^/` filter is the second line of defence: a filename produced by
`ls -1` with an absolute glob always starts with a slash, and nothing else does.
"""
import io

TOOL = "/usr/local/bin/provider-request-carry"
text = io.open(TOOL, encoding="utf-8").read()

OLD_IN = ('names=$(pct exec "$SRC_CT" -- bash -lc "ls -1 $REQ_DIR/*.json 2>/dev/null | '
          "grep -v '.result.json' | head -20\" 2>/dev/null)")
NEW_IN = ('# `bash -c`, not `-lc`: a login shell prints the container MOTD, and the loop read that banner as\n'
          '# filenames. The `^/` filter is the belt to that brace.\n'
          'names=$(pct exec "$SRC_CT" -- bash -c "ls -1 $REQ_DIR/*.json 2>/dev/null" 2>/dev/null '
          "| grep '^/' | grep -v '\\.result\\.json' | head -20)")

OLD_OUT = ('results=$(pct exec "$DST_CT" -- bash -lc "ls -1 $INBOX/*.result.json 2>/dev/null | head -20" '
           '2>/dev/null)')
NEW_OUT = ('results=$(pct exec "$DST_CT" -- bash -c "ls -1 $INBOX/*.result.json 2>/dev/null" 2>/dev/null '
           "| grep '^/' | head -20)")

for old, new, what in ((OLD_IN, NEW_IN, "requests"), (OLD_OUT, NEW_OUT, "results")):
    if new.splitlines()[-1] in text:
        print("  %s already fixed" % what)
        continue
    if old not in text:
        print("  [!!] the %s listing is not as expected" % what)
        continue
    text = text.replace(old, new, 1)
    print("  %s listed without a login shell" % what)

io.open(TOOL, "w", encoding="utf-8", newline="\n").write(text)
