"""`rigcore.panel.carried_registry` - the ONE registry the panel reads: the gateway's merged copy (shipped registry + the host's overlay, with its
hash), carried here by `litellm-usage-push` as `providers-registry.merged.json`.

The panel used to read the shipped copy and a docs/ fallback, so a provider the gateway's host added in its overlay (D8) was an unknown provider on
the panel, and a stale fallback was shown as if it were current. Now there is no fallback: a missing copy is "registry not carried" and a copy whose
hash does not match its bytes (a torn carry, a hand edit) is refused, and the page says which.

`registry_digest` is `lib/identity.registry_hash` (core): the sha256 of the canonical JSON (sorted keys, no spaces) without `_hash`. The same recipe is held
by a parity test (tests/test_carried_registry.py) until the panel imports the core's copy of `identity.py` itself.
"""
import hashlib
import json
import os

import rigcore.common.filestore as _fs

NAME = "providers-registry.merged.json"
NOT_CARRIED = "registry not carried"


def carried_path(mirror):
    """Where the carrier puts the merged registry: in the litellm mirror directory."""
    return os.path.join(mirror, NAME)


def registry_digest(data):
    body = {k: v for k, v in (data or {}).items() if k != "_hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def read_carried(path):
    """`(registry, "")` or `({}, why)`: the merged registry at `path` when it is there, parses, and holds the hash it states."""
    value, status = _fs.read_status(os.path.normpath(path), None, dict)
    if status == "missing":
        return {}, "%s (%s is not in the mirror)" % (NOT_CARRIED, NAME)
    if status != "ok":
        return {}, status
    if not value.get("_hash") or value["_hash"] != registry_digest(value):
        return {}, "the carried registry does not match its hash (a torn or edited copy)"
    return value, ""
