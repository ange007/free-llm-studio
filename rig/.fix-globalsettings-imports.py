# -*- coding: utf-8 -*-
"""Every file the room touched that uses `GlobalSettings` without importing it.

The same mistake twice: `Class "App\\Console\\Commands\\GlobalSettings" not found` in six tariff-expiry
tests, and before that an unbootable `AppServiceProvider`. PHP resolves an unqualified class name inside the
current namespace, so using `GlobalSettings::get()` without `use Foundation\\Settings\\GlobalSettings;` fails
at runtime in whatever namespace the file happens to live in - and only when that code path runs, which is
why the suite caught it and a syntax check would not have.

So this checks every file with uncommitted changes, adds the import where the class is used and not
imported, and reports what it found. It does not touch anything else the room is doing.
"""
import io
import os
import subprocess

ROOT = "/mnt/mega/vicus"
IMPORT = "use Foundation\\Settings\\GlobalSettings;"

changed = subprocess.run(
    ["git", "-c", "safe.directory=" + ROOT, "-C", ROOT, "status", "--porcelain", "--untracked-files=no"],
    capture_output=True, text=True, timeout=300)

files = []
for line in (changed.stdout or "").splitlines():
    path = line[3:].strip()
    if path.endswith(".php"):
        files.append(os.path.join(ROOT, path))

print("  php files with uncommitted changes: %d" % len(files))

fixed, already, unrelated = [], [], 0
for path in files:
    try:
        text = io.open(path, encoding="utf-8").read()
    except OSError:
        continue
    if "GlobalSettings" not in text:
        unrelated += 1
        continue
    if IMPORT in text:
        already.append(os.path.relpath(path, ROOT))
        continue
    # A file that only mentions it in a comment does not need the import.
    lines = [line for line in text.splitlines()
             if "GlobalSettings" in line and not line.strip().startswith(("*", "//", "#"))]
    if not lines:
        already.append(os.path.relpath(path, ROOT) + " (only in comments)")
        continue
    body = text.splitlines(True)
    uses = [index for index, line in enumerate(body) if line.startswith("use ")]
    if not uses:
        print("  [!!] %s uses GlobalSettings and has no `use` block - left alone"
              % os.path.relpath(path, ROOT))
        continue
    body.insert(max(uses) + 1, IMPORT + "\n")
    io.open(path, "w", encoding="utf-8", newline="\n").write("".join(body))
    fixed.append(os.path.relpath(path, ROOT))

for name in fixed:
    print("  imported into %s" % name)
for name in already:
    print("  already fine: %s" % name)
print("  %d changed files do not mention it" % unrelated)
