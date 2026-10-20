#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`rig-carry-tools`'s FILES list omits `model-catalog.json`, so the mirror's copy is whatever a person
last copied by hand.

Measured 2026-09-10 13:00 (hypervisor 192.168.1.152, `rig-carry-tools.timer`, hourly, last run 12:55:18):

    /etc/litellm/model-catalog.json                                  (LXC 104, the gateway)
      bytes 304977  mtime 2026-09-10 04:49:45  "keyless" 910  baskets 16  rows 1126
    /mnt/mega/free-llm/devtools-stacks/litellm/model-catalog.json    (LXC 109, the MEGA mirror)
      bytes 125818  mtime 2026-09-07 16:41:20  "keyless"   0  baskets  7  rows  241

Three days old, 7 baskets against 16, and **no `keyless` field at all** - so an agent that reasons about
capacity from the mirror cannot see which baskets have a key, which is the field `rig-model-14` wrote 147
rows of. The mirror's copy dates from the manual seeding of 2026-09-07 16:41 (every file in that directory
with that timestamp is one the lists do not carry); the hourly run has never touched it.

The tool is the right place: `TOOLS` and `FILES` are the only two lists it reads, `.env` is refused by name
before either loop, and the key-shaped-string scan already runs over everything it writes.

Idempotent: re-running prints `already carries the catalogue`. Line-index edits with assertions, `bash -n`
before installing, `os.replace` after `fsync`, `.bak-the-mirror-carries-the-catalogue` beside the file.
"""
import io
import os
import subprocess
import sys

TOOL = "/usr/local/bin/rig-carry-tools"
BACKUP = TOOL + ".bak-the-mirror-carries-the-catalogue"
WANT = "model-catalog.json"

text = io.open(TOOL, encoding="utf-8").read()
if WANT in text:
    print("already carries the catalogue: %s names %s - nothing to do" % (TOOL, WANT))
    sys.exit(0)

lines = text.splitlines(True)
first = next(i for i, line in enumerate(lines) if line.startswith("FILES="))
last = first + 1
assert lines[first] == ('FILES="config.yaml providers.yaml providers-registry.json health.json usage.json '
                        'guard.json bench.json\n'), \
    "line %d is not the FILES head this patch was measured against: %r" % (first + 1, lines[first])
assert lines[last] == '       bench-big.json quality-index.json reliability.json"\n', \
    "line %d is not the FILES tail this patch was measured against: %r" % (last + 1, lines[last])

lines[last] = ('       bench-big.json quality-index.json reliability.json\n'
               # The catalogue is what an agent reads to reason about capacity, and it carries `keyless`:
               # which baskets have a key at all. Left out of this list, the mirror held a copy from
               # 2026-09-07 with 241 rows and no `keyless` field against the gateway's 1126 rows and 910.
               '       model-catalog.json"\n')
new = "".join(lines)

tmp = TOOL + ".tmp-catalogue"
with io.open(tmp, "w", encoding="utf-8") as fh:
    fh.write(new)
    fh.flush()
    os.fsync(fh.fileno())
check = subprocess.run(["bash", "-n", tmp], capture_output=True, text=True)
if check.returncode != 0:
    os.unlink(tmp)
    sys.exit("bash -n refused the patched script: %s" % (check.stderr or "").strip())

if not os.path.exists(BACKUP):
    with io.open(BACKUP, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())

os.chmod(tmp, os.stat(TOOL).st_mode & 0o7777)
os.replace(tmp, TOOL)

print("FILES now reads:")
for line in lines[first:last + 1]:
    print("  " + line.rstrip("\n"))
print("backup: %s" % BACKUP)
