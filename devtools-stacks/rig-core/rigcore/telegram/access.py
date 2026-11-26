"""`rigcore.telegram.access` - who may act, and from where.

A chat must be allowed (`rigcore.notify.allowed_chats`, or paired while pairing is open: `pairing_open`); on top of that a short
list of users may run the privileged actions (`allowed_users`, read from the file the panel writes, `actor_may`). Viewing is open
to the whole allowed chat; spending quota, changing state or touching `main` is not. Buttons are a closed set (`OPEN_CALLBACKS`
names the read-only ones, everything else is privileged by default) and typed input is the other way round (`PRIVILEGED_COMMANDS`
names the gated ones).

Layer 12, the Telegram package.
"""
import io
import json
import os
import time

import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.state as _state
from rigcore import notify as _notify


def pairing_open():
    """Open while nobody is paired, or during a window a paired chat opened with /open."""
    if not _notify.allowed_chats():
        return True
    return time.time() < float(_state.STATE.get("pairing_until") or 0)


# The file's mtime and what was read at it, so a gate check on every update is a `stat` and not a parse.
_USERS_SEEN = [0.0, None]


def allowed_users():
    """Users permitted to run privileged actions. Empty = the gate is disabled.

    There is deliberately no pairing flow here and no roles beyond "listed or not". The bridge has no
    login and this does not invent one; it is an allowlist, and anything more was ruled out of scope.

    Read from disk rather than from the environment, because the panel writes it while this process is
    running and a value that only arrives at the next restart is a setting that does nothing. The cost
    is one `stat` per privileged action; the file is parsed only when its mtime moves.

    Precedence, stated rather than implied: the file wins whenever it exists - including when it lists
    nobody, which is the operator turning the gate off - and `TG_ALLOWED_USERS` is what a rig starts
    with before anyone has opened the panel. A file that cannot be parsed changes nothing: a half-written
    one is a moment, not an instruction, and the wrong moment to drop a gate is while it is being set.
    """
    try:
        stamp = os.path.getmtime(_config.ALLOWED_USERS_FILE)
    except OSError:
        return _config.ALLOWED_USERS                    # no file: the environment is the whole answer, as before
    if stamp != _USERS_SEEN[0] or _USERS_SEEN[1] is None:
        try:
            said = json.load(io.open(_config.ALLOWED_USERS_FILE, encoding="utf-8"))
            users = {str(u).strip() for u in (said.get("users") or []) if str(u).strip()}
        except Exception:                       # noqa: BLE001 - keep the last good answer, see above
            return _USERS_SEEN[1] if _USERS_SEEN[1] is not None else _config.ALLOWED_USERS
        _USERS_SEEN[0], _USERS_SEEN[1] = stamp, users
    return _USERS_SEEN[1]


def actor_id(update):
    """The Telegram user behind a message or a callback query, as a string ("" when absent).

    Both update kinds carry `from`; the bridge simply never looked at it. Compared as a string for the
    same reason chat ids are: the id arrives as a number and the allowlist is text.
    """
    return str(((update or {}).get("from") or {}).get("id") or "")


# The policy, in one place. Viewing is open to the whole allowed chat; spending quota, changing state or
# touching `main` is not.
#
# Buttons are a closed set, so this names the read-only ones and everything else is privileged by
# default - a button added later is gated until somebody says otherwise.
OPEN_CALLBACKS = (
    "a:diff",         # shows changed files
    "a:cost",         # shows spend for this conversation
    "a:profiles",     # opens the profile menu; picking one (p:) is not open
    "a:back",         # closes it again
)

# Typed input is open-ended - most of it is prose for the agent - so here it is the other way round and
# only these are gated. Ordinary talk to the agent stays open to the whole allowed chat.
PRIVILEGED_COMMANDS = (
    "new", "active", "sync", "reload",          # dispatch and rebuild rooms
    "stop", "pause", "resume",                  # drive a running agent
    "yes", "no", "confirm",                     # approve what an agent is waiting on
    "profile", "tier", "tools", "backend", "project",   # change what a room costs and may touch
    "branch",                                   # take or release a task branch
    "close", "delete", "unbind",                # destructive
    "open",                                     # opens pairing to another chat - security-relevant
    "check",                                    # the unscheduled provider check: real quota per press
)


def callback_is_open(data):
    """True for the read-only buttons; everything else needs a listed user."""
    return str(data or "") in OPEN_CALLBACKS


def command_is_privileged(text):
    """The typed equivalent. Groups send `/stop@botname`, so compare the bare word."""
    first = (str(text or "").strip().split() or [""])[0]
    if not first.startswith("/"):
        return False                      # ordinary talk to the agent, not an action
    return first[1:].split("@")[0].lower() in PRIVILEGED_COMMANDS


def actor_may(update, privileged):
    """Whether this sender may run this action.

    An empty allowlist disables the gate outright, which is what keeps this change inert until the owner
    populates it. A read-only action never consults it at all.
    """
    if not privileged:
        return True
    users = allowed_users()
    if not users:
        return True                       # not configured: chat-level authorization only, as before
    return actor_id(update) in users


def denied_text():
    """Named once so the button and the command refuse in the same words, in the language in effect now."""
    return _i18n.t("tg.access.denied")


def __getattr__(name):
    # `DENIED_TEXT` stays an attribute for its callers but is read per access, so a `/lang` change applies at once.
    if name == "DENIED_TEXT":
        return denied_text()
    raise AttributeError(name)

__all__ = ['DENIED_TEXT', 'OPEN_CALLBACKS', 'PRIVILEGED_COMMANDS', '_USERS_SEEN', 'actor_id', 'actor_may', 'allowed_users', 'callback_is_open', 'command_is_privileged', 'pairing_open']
