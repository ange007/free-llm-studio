# -*- coding: utf-8 -*-
"""Which callers a host lets through a gate or a wait: key aliases matched against patterns the host sets.

The gateway tells its callers apart by the alias of the virtual key they present. Which aliases may wait for a lane
(`lane_wait`), call the strong single-shot lane (`lead_lane`), spend the last-chance purse (`last_chance`) or are kept on the link
that holds their prompt cache (`room_sticky`) is the host's decision, not the code's: each is a setting (`LANE_WAIT_CALLERS`,
`LEAD_CALLERS`, `LAST_CHANCE_CALLERS`, `ROOM_STICKY_CALLERS`) holding shell-style
patterns separated by commas or white space - `room-*, batch`, `[0-9a-f]` and `?` work as in a shell - read through
`lib/env.py` (the process environment first, then the host's hooks.env) at each decision, so a changed hooks.env needs no
restart. A pattern fits the whole alias, case-sensitively; `*` alone fits every alias, an empty one included; an empty setting
fits none.

Stdlib only; imported by the gateway callbacks, which the proxy loads from its own directory.
"""
import fnmatch
import os
import sys


def _host_setting_reader():
    """`lib/env.py` (environment, hooks.env, default), found beside this module, in $FREE_LLM_LIB or in the installed
    library directory; None when it is nowhere, and then the process environment alone answers."""
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (os.environ.get("FREE_LLM_LIB") or "", os.path.join(here, "lib"), here, "/usr/local/lib/free-llm"):
        if base and os.path.isfile(os.path.join(base, "env.py")):
            if base not in sys.path:
                sys.path.append(base)
            try:
                import env
                return env
            except Exception:                                # noqa: BLE001 - a broken helper must not stop the proxy loading
                return None
    return None


def patterns(setting, default=""):
    """The patterns a host set under `setting`, else `default`: a tuple of words."""
    reader = _host_setting_reader()
    value = reader.setting(setting, default) if reader is not None else os.environ.get(setting, default)
    return tuple(str(default if value is None else value).replace(",", " ").split())


def fits(listed, alias):
    """True when `alias` fits one of the patterns in `listed`."""
    name = str(alias or "")
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in listed)


def allowed(setting, default, alias):
    """True when `alias` fits the patterns the host set under `setting` (else `default`)."""
    return fits(patterns(setting, default), alias)


def request_meta(kwargs):
    """The metadata dict a proxy request carries (`metadata`, or `litellm_metadata` on the routes that name it so); {} when there is none."""
    meta = (kwargs or {}).get("metadata") or (kwargs or {}).get("litellm_metadata") or {}
    return meta if isinstance(meta, dict) else {}


def alias_of(kwargs):
    """The alias of the virtual key a request was made with ('' for the master key and for a request with no key)."""
    return str(request_meta(kwargs).get("user_api_key_alias") or (kwargs or {}).get("user_api_key_alias") or "")


def key_of(kwargs):
    """The caller's own stable key: its alias, else the hash of the key it presented ('' when the request names neither)."""
    return alias_of(kwargs) or str(request_meta(kwargs).get("user_api_key_hash") or "")
