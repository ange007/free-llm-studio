"""`rigcore.panel.carried_registry` - the ONE registry the panel reads: the gateway's merged copy (shipped registry + the host's overlay, with its
hash), carried here by `litellm-usage-push` as `providers-registry.merged.json`.

The panel used to read the shipped copy and a docs/ fallback, so a provider the gateway's host added in its overlay (D8) was an unknown provider on
the panel, and a stale fallback was shown as if it were current. Now there is no fallback: a missing copy is "registry not carried" and a copy whose
hash does not match its bytes (a torn carry, a hand edit) is refused, and the page says which.

`registry_digest` is `lib/identity.registry_hash` (core): the sha256 of the canonical JSON (sorted keys, no spaces) without `_hash` and `_written`. The same recipe is held
by a parity test (tests/test_carried_registry.py) until the panel imports the core's copy of `identity.py` itself.
"""
import hashlib
import json
import os
import time

import rigcore.common.filestore as _fs

NAME = "providers-registry.merged.json"
NOT_CARRIED = "registry not carried"
STALE_AFTER = 86400          # the gateway re-stamps the copy at least hourly (provider_map.REFRESH_SECONDS): one that is a day old has no live publisher


def carried_path(mirror):
    """Where the carrier puts the merged registry: in the litellm mirror directory."""
    return os.path.join(mirror, NAME)


def registry_digest(data):
    body = {k: v for k, v in (data or {}).items() if k not in ("_hash", "_written")}      # the stamp says when, not what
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


def generic_words(registry):
    """The route-prefix words that name no provider: the registry's `endpoint.generic_prefixes`, and any word (`prefix`, `route_prefix`) two entries
    carry - the core identity's own rule (`identity.Registry.generic`; tests/test_carried_registry.py holds the two equal on the shipped registry)."""
    carriers = {}
    for entry in (registry or {}).get("providers") or []:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        for key in ("prefix", "route_prefix"):
            word = str(entry.get(key) or "").strip().rstrip("/")
            if word:
                carriers.setdefault(word, set()).add(entry["id"])
    end = (registry or {}).get("endpoint") if isinstance((registry or {}).get("endpoint"), dict) else {}
    return frozenset({str(w) for w in end.get("generic_prefixes") or []} | {w for w, ids in carriers.items() if len(ids) > 1})


def signin_providers(registry):
    """`{registry id: auth provider}` of every account that is connected by a sign-in, not keyed (`adapter.signin.auth_provider`, the core's
    `provider_map.signin`): the one sign-in table, read from the registry - a second sign-in provider is registry data alone."""
    out = {}
    for entry in (registry or {}).get("providers") or []:
        flow = ((entry.get("adapter") or {}).get("signin") if isinstance(entry, dict) and isinstance(entry.get("adapter"), dict) else None) or {}
        if isinstance(flow, dict) and flow.get("auth_provider") and entry.get("id"):
            out[str(entry["id"])] = str(flow["auth_provider"])
    return out


def registry_warning(registry, now):
    """A sentence when the carried copy is older than a day by its own `_written` stamp (the gateway's publisher, or the carrier, has stopped: what is shown
    is the registry of that day), or "" - also when the copy carries no stamp (published before the stamp existed)."""
    written = (registry or {}).get("_written")
    if not isinstance(written, (int, float)) or isinstance(written, bool) or now - written <= STALE_AFTER:
        return ""
    return "the registry shown is %d days old (the gateway last published it %s): the publisher or litellm-usage-push has stopped" % (
        int((now - written) // 86400), time.strftime("%Y-%m-%d %H:%M", time.gmtime(written)) + " UTC")
