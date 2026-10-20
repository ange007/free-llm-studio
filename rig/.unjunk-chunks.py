# -*- coding: utf-8 -*-
"""Remove the chunk-splitting a room added while reporting `vicus-perf-52` complete.

Fifty-three lines of it, and none of it can fire. `manualChunks` is asked once per module id, and the first
`codemirror` branch returns before every "further split" branch below it, so `codemirror/mode/javascript`
is unreachable by construction. `id.includes('vendor-editors')` cannot match at all: that is the name of a
chunk this same function invents, never a substring of a module path.

Worse than dead: even if the branches did fire, splitting a chunk the page already downloads changes the
number of files, not the number of bytes - and the budget is bytes. The task stays open; the run after this
revert is the honest baseline for the actual work.
"""
import io
import re

PATH = "/opt/data/cloud/mega/Domains/vicus/vite.config.ts"
text = io.open(PATH, encoding="utf-8").read()

START = "                    // Lazy load the vendor-editors chunk"
END = "                    for (const [chunk, packages] of Object.entries(groups)) {"

if START not in text:
    raise SystemExit("  the added block is not there - nothing to remove")

head, rest = text.split(START, 1)
_, tail = rest.split(END, 1)
text = head + END + tail

io.open(PATH + ".bak-unjunk", "w", encoding="utf-8").write(io.open(PATH, encoding="utf-8").read())
io.open(PATH, "w", encoding="utf-8", newline="\n").write(text)

lines = text.splitlines()
print("  removed the dead splitting; vite.config.ts is now %d lines" % len(lines))
print("  chunk groups left: %s" % re.findall(r"'(vendor-[a-z-]+)':", text))
