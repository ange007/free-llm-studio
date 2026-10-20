# -*- coding: utf-8 -*-
"""Where a gateway tool reads a host setting from. Stdlib only; core-bound (it ships with the gateway, not with the rig).

`setting(name, default)` answers in this order, and the first hit wins:

  1. the process environment (a unit's `EnvironmentFile=`, a shell `export`, a test);
  2. the host's `hooks.env`, `<etc>/hooks.env` - non-secret `KEY=VALUE` lines the consumer of the gateway owns
     (this rig keeps `FREE_LLM_NOTIFY` there). Keys and tokens stay in `<etc>/.env`; they are not read here;
  3. the default the caller gave.

A variable that is PRESENT in the environment wins even when empty, so `FREE_LLM_NOTIFY= tool` switches the
hook off for one call. Likewise an empty `KEY=` line in hooks.env beats the default. Nothing is cached: the file is
small and a tool run by hand must see what the unit saw a minute ago.

Paths (each can be moved, for a test or a different layout):
  FREE_LLM_ETC  the directory with hooks.env       (default /etc/litellm)
  FREE_LLM_LIB  the directory of the shared helpers (default /usr/local/lib/free-llm)

hooks.env syntax: `KEY=VALUE`, one per line; blank lines and `#` comments are skipped; an optional leading
`export `; a value may be wrapped in one pair of single or double quotes. No expansion, no continuation lines -
systemd reads the same file with `EnvironmentFile=-/etc/litellm/hooks.env` and a bash tool may `source` it.
"""
import os

DEFAULT_ETC = "/etc/litellm"
DEFAULT_LIB = "/usr/local/lib/free-llm"
HOOKS_NAME = "hooks.env"


def etc_dir():
    return os.environ.get("FREE_LLM_ETC") or DEFAULT_ETC


def lib_dir():
    return os.environ.get("FREE_LLM_LIB") or DEFAULT_LIB


def hooks_path():
    return os.path.join(etc_dir(), HOOKS_NAME)


def parse(text):
    """`KEY=VALUE` lines -> dict. A later line for the same key wins, as it does for systemd."""
    out = {}
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        out[key] = value
    return out


def hooks():
    """The whole of hooks.env, or {} when it is absent or unreadable (a missing file is not an error)."""
    try:
        with open(hooks_path(), encoding="utf-8") as fh:
            return parse(fh.read())
    except (OSError, UnicodeError):
        return {}


def setting(name, default=None):
    if name in os.environ:
        return os.environ[name]
    return hooks().get(name, default)
