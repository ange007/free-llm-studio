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


def _holders(kwargs):
    """The metadata dicts of a request, `litellm_metadata` ones and `metadata` ones apart: `(proxy_named, plain)`, each a list, the
    call's own first and the `litellm_params` copy a success or failure hook gets after."""
    params = kwargs.get("litellm_params") if isinstance(kwargs.get("litellm_params"), dict) else {}
    pick = lambda name: [d for d in (kwargs.get(name), params.get(name)) if isinstance(d, dict)]    # noqa: E731
    return pick("litellm_metadata"), pick("metadata")


def _auth_object(held):
    """The proxy's `user_api_key_auth` object of a request, or None. A request body is JSON, so it can only send a dict, a string or a
    number under that name; the proxy's own value is an object, and an object is the one thing a client cannot forge."""
    for meta in held:
        auth = meta.get("user_api_key_auth")
        if auth is not None and not isinstance(auth, (dict, list, tuple, str, bytes, int, float, bool)) and hasattr(auth, "key_alias"):
            return auth
    return None


def request_meta(kwargs):
    """What the proxy says about who made a request: `{"user_api_key_alias", "user_api_key_hash"}`, '' for what it does not say.

    Only proxy-set fields are read, never a field the client wrote. Per route (LiteLLM 1.99.0, `proxy/litellm_pre_call_utils.py`):

    * every route: the proxy stores the authenticated key as the object `user_api_key_auth` in its metadata dict; that is read first, wherever
      it is (`litellm_metadata`, `metadata`, and the same two in `litellm_params` for the success and failure hooks). It also settles a
      request whose key has no alias: the answer is '' and no other field is asked;
    * `/chat/completions`: the proxy names its dict `metadata` (the body's own `metadata` is merged into it, and the proxy writes its
      `user_api_key_*` fields over it); without the object the flat `user_api_key_alias` / `user_api_key_hash` there are read;
    * `/v1/messages` (and batches, responses, files, assistants): the proxy names its dict `litellm_metadata`, and `metadata` is the
      request BODY's own field, written by the client (Claude Code puts its `user_id` there). Once the request carries a `litellm_metadata`
      dict, `metadata` is never read.

    No top-level `user_api_key_alias` is read: a body may carry any top-level field and the proxy sets none of them."""
    named, plain = _holders(kwargs if isinstance(kwargs, dict) else {})
    auth = _auth_object(named + plain)
    if auth is not None:
        return {"user_api_key_alias": str(getattr(auth, "key_alias", None) or ""), "user_api_key_hash": str(getattr(auth, "api_key", None) or "")}
    for meta in named or plain:
        if meta.get("user_api_key_alias") or meta.get("user_api_key_hash"):
            return {"user_api_key_alias": str(meta.get("user_api_key_alias") or ""), "user_api_key_hash": str(meta.get("user_api_key_hash") or "")}
    return {"user_api_key_alias": "", "user_api_key_hash": ""}


def alias_of(kwargs):
    """The alias of the virtual key a request was made with ('' for the master key and for a request with no key)."""
    return request_meta(kwargs)["user_api_key_alias"]


def key_of(kwargs):
    """The caller's own stable key: its alias, else the hash of the key it presented ('' when the request names neither)."""
    return alias_of(kwargs) or request_meta(kwargs)["user_api_key_hash"]
