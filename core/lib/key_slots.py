# -*- coding: utf-8 -*-
"""The names a provider's keys go by: one answer, from a registry entry and the names `.env` sets, for the gateway, the planner and the panel.

A provider may hold several keys. Free limits are often per key (one provider documents 10 requests and 4M input / 100k output tokens a minute
per API key, `limits.rpm_scope: key`), so a second key doubles what it may be sent. The provider's FIRST `env` name is its key, as it has always
been; its other keys are that name with `_2` .. `_9` after it (`key_slots`), each set in the host's `.env` or not. The first key is the
provider's and the others add to it: none counts while the first is not set (`keys_held`).

Two keys of one model are ONE model for ratings, outcomes and every rule of `identity.deployment_key` (the same weights answer at the same
address), and two deployments for limits: the config door writes a row per key (`gateway_store.key_twins`), and every counter that holds a key
(the gateway's `call_meter` and holds, the learned limits, `key_health`) is filed under the key's NAME, so each key is counted, held and judged
on its own. A key's name is found from its value (`key_name`): the router resolves `os.environ/NAME` when it loads, so a call carries the value.

Pure: stdlib only, no file and no environment read here (an environment is passed in). Nothing here names a provider.
"""
import re

KEY_SLOTS = 9
_SLOT = re.compile(r"^(.+)_([2-9])$")


def key_slots(name):
    """The names a key may be held under: `name` itself, then `name_2` .. `name_<KEY_SLOTS>`; () for no name."""
    name = str(name or "").strip()
    return (name,) + tuple("%s_%d" % (name, n) for n in range(2, KEY_SLOTS + 1)) if name else ()


def slot_of(name):
    """`(first name, slot)` of a key name: `("X", 2)` for `X_2`, `("X", 1)` for anything else. Read from the name alone: a caller that must be
    sure a `_2` name is a second key also finds its first one (`gateway_store.twin_rows` asks for a row under the first)."""
    found = _SLOT.match(str(name or ""))
    return (found.group(1), int(found.group(2))) if found else (str(name or ""), 1)


def key_names(entry):
    """Every name a registry entry's key may be held under (`key_slots` of its first `env` name), the first first; () for a provider with no
    key (`secret: false`, a local runtime, a sign-in)."""
    if not isinstance(entry, dict) or entry.get("secret") is False:
        return ()
    return key_slots((entry.get("env") or [None])[0])


def keys_held(entry, present):
    """The names of `key_names(entry)` that `present` (the names `.env` gives a value) holds, in slot order; none while the first is not set."""
    names = key_names(entry)
    present = set(present or ())
    return tuple(name for name in names if name in present) if names and names[0] in present else ()


def key_name(value, environ):
    """The NAME of the variable in `environ` holding the key `value`: the first in sorted order of the names with `KEY` in them, else None.
    The rule `quota_gate` files a call's pool under. Never the value."""
    value = str(value or "")
    if not value:
        return None
    names = sorted(name for name, held in (environ or {}).items() if held == value and "KEY" in name.upper())
    return names[0] if names else None
