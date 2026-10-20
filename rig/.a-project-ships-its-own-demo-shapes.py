#!/usr/bin/env python3
"""project-shapes: a project that ships `compose.demo.yaml` is deployable; `.freellm/` before `.rig/`.

THE MEASUREMENT (2026-09-23, devtools 192.168.1.232, project-shapes md5 4a30d32d629e5f31aa98ae6bc3ce323d)

`declaration()` reads only `<project>/.rig/deploy` and `toolchain_kinds()` only `.rig/toolchain`. Since
rig/.a-project-ships-its-own-demo-skrun.py, sk-run serves a project's own `compose.demo.yaml` (pie-js
carries one now) and reads the rig's directory as `.freellm/` first, `.rig/` after it (pie-js and
poster-gen were renamed the same day). Left alone, pie-js would lose its `deploy` shape the moment its
owner deletes the legacy file, and a renamed project would lose it at once. `sk-run apps` now also says
which mechanism each app uses (`demo=compose|legacy-...`); it is carried into the published entry.

Idempotent; exits non-zero on a missing anchor; ast.parse before install; mode kept; temp + os.replace.
"""
import ast
import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

SLUG = "a-project-ships-its-own-demo-shapes"
TARGET = Path(os.environ.get("SHAPES", "/usr/local/bin/project-shapes"))
src = original = TARGET.read_text(encoding="utf-8")

EDITS = [
    ("DEMO_FILE = ", '''RIG_DIR = ".rig"
''', '''RIG_DIR = ".rig"
# Renamed 2026-09-23: `.freellm/` is read first, `.rig/` after it until every project has moved.
RIG_DIRS = (".freellm", RIG_DIR)
# A project that ships its own demo definition is deployable whatever else it carries (sk-run serves it).
DEMO_FILE = "compose.demo.yaml"
''', "RIG_DIR"),
    ('return {"kind": "compose"', '''    try:
        with open(os.path.join(path, RIG_DIR, "deploy"), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None
''', '''    if os.path.isfile(os.path.join(path, DEMO_FILE)):
        return {"kind": "compose", "file": DEMO_FILE}
    text = None
    for rig_dir in RIG_DIRS:
        try:
            with open(os.path.join(path, rig_dir, "deploy"), encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            break
        except OSError:
            continue
    if text is None:
        return None
''', "declaration read"),
    ("for rig_dir in RIG_DIRS:\n        try:\n            with open(os.path.join(path, rig_dir, \"toolchain\")", '''    try:
        with open(os.path.join(path, RIG_DIR, "toolchain"), encoding="utf-8", errors="replace") as fh:
            name = (fh.readline() or "").strip().lower()
    except OSError:
        return []
''', '''    name = None
    for rig_dir in RIG_DIRS:
        try:
            with open(os.path.join(path, rig_dir, "toolchain"), encoding="utf-8", errors="replace") as fh:
                name = (fh.readline() or "").strip().lower()
            break
        except OSError:
            continue
    if name is None:
        return []
''', "toolchain read"),
    ('"demo": fields.get("demo", "-")', '''                                   "managed": fields.get("managed") == "yes",
''', '''                                   "managed": fields.get("managed") == "yes",
                                   "demo": fields.get("demo", "-"),
''', "apps fields"),
]
for marker, anchor, new, what in EDITS:
    if marker in src:
        continue
    if src.count(anchor) != 1:
        sys.exit("anchor %s: found %d times" % (what, src.count(anchor)))
    src = src.replace(anchor, new, 1)

if src == original:
    print("%s: already installed" % SLUG)
else:
    ast.parse(src)
    fd, tmp = tempfile.mkstemp(dir=str(TARGET.parent), prefix=".shapes.tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(src)
    shutil.copystat(TARGET, tmp)
    backup = TARGET.with_name(TARGET.name + ".bak-" + SLUG)
    if not backup.exists():
        shutil.copy2(TARGET, backup)
    os.replace(tmp, TARGET)
    print("%s: installed (backup %s)" % (SLUG, backup.name))
live = TARGET.read_text(encoding="utf-8")
for needle in ("RIG_DIRS = ", 'return {"kind": "compose"', '"demo": fields.get("demo", "-")'):
    if needle not in live:
        sys.exit("post-install check failed: %r missing" % needle)
if not os.access(TARGET, os.X_OK):
    sys.exit("post-install check failed: not executable")
print("  %s md5 %s" % (TARGET, hashlib.md5(live.encode()).hexdigest()))     # noqa: S324
