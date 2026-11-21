"""Install the honest-verdict `model-widen` and the OpenRouter declaration import.

The measurement that justifies it, taken live on LXC 104 on 2026-09-15:

  * `/etc/litellm/bench-big.json` holds 190 rows. `tools_ok` is `true` on 74, `false` on **0**, and
    unmeasured (null or absent) on 116. `tools_ok_direct` on the same rows is `true` on 75 and
    **`false` on 10** - so a negative verdict is computed and stored, just not in the field anything
    on the eligibility path reads.
  * `model-widen` decides what to probe from `tools_ok is not None` alone. `tools_ok` is the *gateway*
    verdict, and `model-context-bench.measure_tools` can only ever write it for a route that is a
    deployment in `config.yaml`. Of the 95 candidates `model-widen --dry-run` queues today, **5** are
    deployments. For the other 90 no outcome can be recorded in the only field that decides eligibility,
    so they stay "never tried" however often they are tried: 45 of the 95 already carry a bench row, and
    the three `cerebras` routes last probed 2026-09-10 (`unrouted: no gateway address for cerebras`)
    stood 2nd, 5th and 6th in tonight's queue.
  * `model-widen`'s pass detection reads `if "ok" in verdict` against a line that since 2026-09-13 prints
    `tool call: True  3/3  via proxy:<alias>`. The substring is in neither outcome, so `passed` was always
    empty and the expensive 30k stage never ran for anything.
  * `https://openrouter.ai/api/v1/models` returns 446 models, 377 declaring `tools` in
    `supported_parameters`. 49 of this rig's 51 `openrouter|*`/`openrouter-free|*` bench rows match; 28 of
    the 29 rows with no verdict of any kind match, and 27 of those declare tool support.

What is installed: `model-widen` reads all three verdict fields, skips a `false` for
`RETRY_AFTER_DAYS = 21` instead of forever, stamps `tools_widen_*` on a run that could obtain nothing so
the clock has something to run on, and orders by the vendor declaration as a prior. `openrouter-tools-
declared` writes that declaration into `tools_declared*` and never into `tools_ok*`.

Idempotent: re-running installs nothing once the live files already carry the change, and refuses loudly
rather than reporting success on a byte-identical replacement - the failure mode of 2026-09-15 20:05
recorded in `rig/.deploy-refuses-a-no-op.py`.
"""
import ast
import hashlib
import io
import json
import os
import shutil

SLUG = ".bak-record-the-failed-gate"
FILES = [
    ("/usr/local/bin/model-widen", "/root/model-widen.new", "RETRY_AFTER_DAYS = 21"),
    ("/usr/local/bin/openrouter-tools-declared", "/root/openrouter-tools-declared.new",
     'row["tools_declared_by"] = SOURCE_NAME'),
]
DATA = ["/etc/litellm/bench-big.json"]

# The store is rewritten by the new tool, so it gets a backup before anything is installed - once, so a
# re-run never overwrites the pre-change copy with a post-change one.
for path in DATA:
    with io.open(path, encoding="utf-8") as handle:
        json.load(handle)                                    # it must be readable before it is trusted
    backup = path + SLUG
    if os.path.exists(backup):
        print("kept   %s (already there)" % backup)
    else:
        shutil.copyfile(path, backup)
        print("backed %s -> %s" % (path, backup))

installed, skipped = 0, 0
for path, staged, marker in FILES:
    text = io.open(staged, encoding="utf-8").read()
    ast.parse(text)                                          # a syntax error must not reach /usr/local/bin

    if marker not in text:
        raise SystemExit("REFUSING %s: the staged file does not contain %r - wrong source" % (path, marker))

    fresh = text.encode("utf-8")
    exists = os.path.exists(path)
    current = io.open(path, "rb").read() if exists else b""
    same = hashlib.sha256(current).digest() == hashlib.sha256(fresh).digest()
    if exists and same:
        # Idempotent, but only when the installed file genuinely already carries the change. A staged file
        # that is identical to an installed file *without* the marker is the 2026-09-15 no-op deploy, and
        # the marker check above has already refused it.
        print("skip   %s is already the staged content" % path)
        skipped += 1
        continue

    mode = os.stat(path).st_mode if exists else 0o755
    if exists:
        backup = path + SLUG
        if not os.path.exists(backup):
            shutil.copyfile(path, backup)
            print("backed %s -> %s" % (path, backup))

    tmp = path + ".tmp-record-the-failed-gate"
    with io.open(tmp, "wb") as handle:
        handle.write(fresh)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    installed += 1
    print("installed %s (%d -> %d bytes, mode %o)" % (path, len(current), len(fresh), mode & 0o7777))

for path in DATA:
    with io.open(path, encoding="utf-8") as handle:
        json.load(handle)
print("done: %d installed, %d already current" % (installed, skipped))
