# -*- coding: utf-8 -*-
"""Is the core tree really free of this rig, checked without a shell in the way?

Two shell attempts at this tonight disagreed with each other and with `publish-audit.py`, and the reason was
the shell, not the tree: a `for p in …` loop invoked through `wsl bash -lc` from Windows lost the loop
variable, so the pattern reaching `grep` was the empty string - which matches every file. This reads the
files in Python: no quoting, no interpolation, and it prints the file and line for every hit so a claim of
zero can be checked rather than believed.
"""
import io
import os
import re
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/home/ange007/Domains/free-llm-core"

PATTERNS = [
    ("this network", re.compile(r"192\.168\.\d+\.\d+")),
    ("hypervisor call", re.compile(r"\bpct (?:exec|push|start|status|stop)\b")),
    ("mega path", re.compile(r"/mnt/mega|/opt/data/cloud/mega")),
    ("container id", re.compile(r"\b(?:LXC|CT|VM)\s*\d{2,3}\b")),
    ("operator mail", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    ("canvas or bridge", re.compile(r"agent-canvas|oh-telegram|review-server|openhands")),
    ("room uuid", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")),
]

SKIP = {".git", "node_modules", "__pycache__"}
BINARY = (".png", ".jpg", ".gz", ".zip", ".pyc", ".woff", ".woff2")

files = 0
hits = {label: [] for label, _ in PATTERNS}
for here, dirs, names in os.walk(ROOT):
    dirs[:] = [d for d in dirs if d not in SKIP]
    for name in sorted(names):
        if name.endswith(BINARY):
            continue
        path = os.path.join(here, name)
        rel = os.path.relpath(path, ROOT)
        try:
            text = io.open(path, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        files += 1
        for number, line in enumerate(text.split("\n"), 1):
            for label, pattern in PATTERNS:
                found = pattern.search(line)
                if found:
                    hits[label].append((rel, number, found.group(0)[:40]))

print("read %d files under %s" % (files, ROOT))
worst = 0
for label, _ in PATTERNS:
    rows = hits[label]
    worst += len(rows)
    print("  %-18s %4d" % (label, len(rows)))
    for rel, number, excerpt in rows[:4]:
        print("      %s:%d  %s" % (rel, number, excerpt))
    if len(rows) > 4:
        print("      … and %d more" % (len(rows) - 4))
print("total: %d" % worst)
