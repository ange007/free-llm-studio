# -*- coding: utf-8 -*-
"""Where a gateway tool reads a host setting from. Stdlib only; core-bound (it ships with the gateway, not with the rig).

`setting(name, default)` answers in this order, and the first hit wins:

  1. the process environment (a unit's `EnvironmentFile=`, a shell `export`, a test);
  2. the host's `hooks.env`, `<etc>/hooks.env` - non-secret `KEY=VALUE` lines the consumer of the gateway owns
     (this rig keeps `FREE_LLM_NOTIFY` there). Keys and tokens stay in `<etc>/.env`; they are not read here;
  3. the default the caller gave.

AN EMPTY VALUE IS AN UNSET ONE - the rule of every setting reader, spelled once in `first_set`: `NAME=` in the environment or in
hooks.env never beats the next source or the default with "". (It used to: `FREE_LLM_NOTIFY= tool` switched the hook off for one
call, and `LEAD_CALLERS=` fitted no caller. Neither works now; name something that cannot match instead - a hook `/bin/true`, a
pattern no alias has - because an empty line in a seeded file, or a unit's `NAME=` left blank, must mean "not set".) Nothing is
cached: the file is small and a tool run by hand must see what the unit saw a minute ago.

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


def first_set(*values):
    """The first of `values` that is set: not None and not an empty string; None when none is. THE rule of every setting reader of the
    core: an EMPTY value is an unset one, so `NAME=` in an environment or a file never beats the next source or the default with "".
    The rig's `rigconf.first_set` is the same rule for the rig's own settings."""
    for value in values:
        if value is not None and value != "":
            return value
    return None


def environ(name, default=None):
    """A setting of the process environment alone (a unit's `Environment=`), `default` when it is unset or empty (`first_set`)."""
    value = first_set(os.environ.get(name))
    return default if value is None else value


def setting(name, default=None):
    value = first_set(os.environ.get(name), hooks().get(name))
    return default if value is None else value
