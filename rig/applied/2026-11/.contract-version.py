# -*- coding: utf-8 -*-
"""Make `docs/contract.md` true: the two files it describes must carry the version it claims.

A contract that says "check `version` and refuse rather than guess" is worthless if neither file has the
field. So both writers stamp it, and the reader on the rig side checks it - and says which version it wanted
rather than failing on a missing key three functions later.

This is the first step of the split for a reason: nothing may move between repositories until the seam is
written down **and** the files match what is written.
"""
import ast
import io
import subprocess

GUARD = "/usr/local/bin/model-guard"
USAGE = "/usr/local/bin/model-usage-json"
lf = lambda text: text.replace("\r\n", "\n")                       # noqa: E731 - one expression, reused

# ---------------------------------------------------------------- guard.json
text = lf(io.open(GUARD, encoding="utf-8").read())
OLD = lf('''    state.update({
        "written": int(time.time()),''')
NEW = lf('''    state.update({
        # The shape consumers read. See docs/contract.md: add a field freely, change one and bump this.
        "version": 1,
        "written": int(time.time()),''')
if '"version": 1' not in text:
    assert OLD in text, "write_state is not as expected"
    text = text.replace(OLD, NEW, 1)
    ast.parse(text)
    io.open(GUARD, "w", encoding="utf-8", newline="\n").write(text)
    print("  guard.json carries version 1")
else:
    print("  guard.json already versioned")

# ---------------------------------------------------------------- usage.json
text = lf(io.open(USAGE, encoding="utf-8").read())
if '"version": 1' in text:
    print("  usage.json already versioned")
else:
    # The snapshot is assembled into one dict before it is written; find where `written` is set.
    for candidate in ('out = {"written":', 'snapshot = {"written":', '"written": int(time.time()),'):
        if candidate in text:
            text = text.replace(candidate, candidate.replace('"written"', '"version": 1, "written"', 1)
                                if candidate.startswith(('out', 'snapshot')) else
                                '"version": 1,\n        "written": int(time.time()),', 1)
            break
    else:
        raise SystemExit("  [!!] cannot find where usage.json is assembled - add `version` by hand")
    ast.parse(text)
    io.open(USAGE, "w", encoding="utf-8", newline="\n").write(text)
    print("  usage.json carries version 1")

result = subprocess.run(["bash", "-lc",
                         "set -a; . /etc/litellm/.env; set +a; model-usage-json >/dev/null 2>&1; "
                         "python3 -c \"import json,io; "
                         "u=json.load(io.open('/etc/litellm/usage.json')); "
                         "g=json.load(io.open('/etc/litellm/guard.json')); "
                         "print('  usage.json version:', u.get('version'), '| guard.json version:', "
                         "g.get('version'))\""],
                        capture_output=True, text=True, timeout=600)
print((result.stdout or result.stderr or "").rstrip()[-400:])
