"""`rigcore.state.capture` - keep an input bundle as a file: a fixture for the corpus (`tests/fixtures/state/`) and the evidence of a violation.

A capture is the bundle exactly as `inputs.gather_inputs` made it (already scrubbed), in a folder of the owner's choosing; the default is
`/var/lib/rig-state/captures/`, kept `KEEP_DAYS` days. Writing goes through `filestore`.
"""
import os
import time

import rigcore.common.filestore as _fs

CAPTURES = "/var/lib/rig-state/captures"
KEEP_DAYS = 14


def write_capture(bundle, folder=CAPTURES, name="", now=None):
    """Write `bundle` to `<folder>/<name or capture-<UTC stamp>>.json` and return the path. The folder is made when missing."""
    now = time.time() if now is None else now
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, (name or "capture-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))) + ".json")
    _fs.write_json(path, bundle, ensure_ascii=False, indent=1, sort_keys=True)
    return path


def prune_captures(folder=CAPTURES, now=None):
    """Delete the captures older than `KEEP_DAYS`; the names removed."""
    now = time.time() if now is None else now
    gone = []
    for name in _fs.names(folder, ".json"):
        path = os.path.join(folder, name)
        try:
            if now - os.path.getmtime(path) > KEEP_DAYS * 86400:
                os.unlink(path)
                gone.append(name)
        except OSError:
            continue
    return gone
