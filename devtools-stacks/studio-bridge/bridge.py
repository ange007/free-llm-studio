"""studio-bridge — a Telegram bridge for a self-hosted OpenHands.

Talk to your agent from a phone: bind a chat to a conversation and every agent
message, tool call and error arrives there; anything you type goes back as a user
message. Nothing in OpenHands has to be exposed to the internet — only this bridge
talks to it, over the LAN.

Why polling and not sockets: the v1 app server does not mount Socket.IO (the URL
returns the SPA), and `POST /api/v1/webhooks/events/{id}` is inbound — it is how a
sandbox pushes events *into* the app server, not a subscription for third parties.
What does exist is `GET /api/v1/conversation/{id}/events/search`, with
`timestamp__gte`, `kind__eq`, `page_id` and `limit`. Polling that every couple of
seconds is unglamorous and it works, survives restarts, and cannot miss events the
way a dropped socket can.

Security: the agent runs with full access to the workspace and the LAN, so an
unknown chat must never reach it. TG_ALLOWED_CHATS is required; an empty allowlist
refuses everyone rather than defaulting to open.
"""
import json
import io
import os
import re
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta

import subprocess
import requests

# rig-core step 00 (docs/research/2026-09-29-rig-core-module-design.md): the package every later step
# moves code into. `/usr/local/lib/free-llm` is *appended*, not inserted first, so a test's own repo
# path (already on sys.path ahead of this) always wins over whatever happens to be installed on a real
# host - the same precedence every host script here already relies on for `rigconf`/`room_keys`/etc.
_FREE_LLM_LIB = "/usr/local/lib/free-llm"
if _FREE_LLM_LIB not in sys.path:
    sys.path.append(_FREE_LLM_LIB)

from rigcore import _legacy as _rigcore_legacy  # noqa: E402  - after the sys.path append above
from rigcore import notify as _rigcore_notify  # noqa: E402
from rigcore.common import hooks as _rigcore_hooks  # noqa: E402  - a test registers its own Transport through `module._rigcore_hooks`
from rigcore.gate import tree as _rigcore_tree  # noqa: E402
from rigcore.admission import may_resume, may_start  # noqa: E402  - the one start gate (754c9a0 called it without importing it; goal-watch asks `b.may_start` too)

# `bind()` takes bridge.py's own `globals()` - the live dict this file keeps adding to as it runs - so
# every name below (however far down the file it is defined) is reachable through `_legacy.<name>`
# once it exists, without waiting for the rest of the file to finish executing. See
# rigcore/_legacy.py's own docstring for why this has to be `globals()` and not `sys.modules[...]`.
_rigcore_legacy.bind(globals())


def _rigcore_load_moves():
    """`moves.json` (design section 4.1): name -> the rigcore module that now owns it. Empty in step
    00 (nothing has moved yet), so the forwarding below is a no-op until a later step's move actually
    populates an entry. Looked up beside the installed `rigcore` package - the installer stages it
    there next to `MANIFEST.json` (section 5.2) - falling back to the repo layout so bridge.py works
    unchanged when imported straight out of a checkout, as every test here does.

    rig-core-2026-09-29-step-04 (found running tier 1-3 on 109 itself, not just in a container):
    `/usr/local/lib/free-llm/rigcore` is a *symlink* to `.rigcore-releases/<sha12>/rigcore`, and
    `moves.json` sits beside the release's `rigcore/` dir, i.e. inside `.rigcore-releases/<sha12>/`,
    not inside `/usr/local/lib/free-llm/` itself. `os.path.abspath` on `_legacy.__file__` normalises
    `..` at the *string* level without ever following the symlink, so the old, abspath-only candidate
    silently missed the installed layout (`/usr/local/lib/free-llm/rigcore/../moves.json` does not
    exist; the real file is one directory deeper, behind the symlink) and this returned `{}` - no
    functional effect live (nothing sets an attribute on the bridge module object at runtime outside
    a test), but it silently broke the `module.foo = stub` -> rigcore forwarding tests rely on
    whenever tests ran directly on a host with a real install already in place, which is exactly what
    109 is. `os.path.realpath` follows the symlink first, so the candidate below resolves to the
    release's own `moves.json` too."""
    here = os.path.dirname(os.path.realpath(_rigcore_legacy.__file__))
    for candidate in (os.path.join(here, "..", "moves.json"),
                       os.path.join(os.path.dirname(os.path.abspath(_rigcore_legacy.__file__)),
                                     "..", "moves.json")):
        candidate = os.path.abspath(candidate)
        if os.path.isfile(candidate):
            try:
                with open(candidate, encoding="utf-8") as fh:
                    return json.load(fh)
            except (OSError, ValueError):
                return {}
    return {}


_RIGCORE_MOVES = _rigcore_load_moves()

if sys.modules.get(__name__) is not None:
    # Only when this module is registered in sys.modules - never for goal-watch.py's own unregistered
    # SourceFileLoader load of /app/bridge.py, which this must not disturb (design section 4.1). A
    # patch set directly on the bridge module (`monkeypatch.setattr(module, "sk_call", stub)`, or a
    # bare `module.merge_allowed = stub`, both common in tests/conftest.py's loaders) reaches the
    # rigcore module that now owns the name too, via moves.json - so a stub set the old way keeps
    # working for every caller, wherever the callee has actually moved to. Deleted in step 19, once
    # the last name has moved and nothing patches the bridge module directly any more.
    _RigcoreBridgeModuleBase = type(sys.modules[__name__])

    class _RigcoreForwardingModule(_RigcoreBridgeModuleBase):
        def __setattr__(self, name, value):
            _RigcoreBridgeModuleBase.__setattr__(self, name, value)
            target = _RIGCORE_MOVES.get(name)
            if target:
                import importlib as _rigcore_importlib
                _rigcore_importlib.import_module("rigcore." + target).__dict__[name] = value

    sys.modules[__name__].__class__ = _RigcoreForwardingModule

# >>> rigcore re-exports (rig/rigcore-move; design section 4.1) >>>
from rigcore.loop import *  # noqa: F401,F403
from rigcore.telegram.poller import *  # noqa: F401,F403
from rigcore.telegram.callbacks import handle_callback, inbound_thread  # noqa: F401  - the rest of the module has no reader outside rigcore (bridge slim 3)
from rigcore.telegram.commands import handle  # noqa: F401
from rigcore.telegram.access import allowed_users  # noqa: F401
from rigcore.telegram.media import *  # noqa: F401,F403
from rigcore.telegram.ask import *  # noqa: F401,F403
from rigcore.telegram.stream import *  # noqa: F401,F403
from rigcore.telegram.topics import *  # noqa: F401,F403
from rigcore.telegram.transport import *  # noqa: F401,F403
from rigcore.decide import *  # noqa: F401,F403
from rigcore.supervise.stall import *  # noqa: F401,F403
from rigcore.supervise.nudges import *  # noqa: F401,F403
from rigcore.cards import *  # noqa: F401,F403
from rigcore.review.start import *  # noqa: F401,F403
from rigcore.review.verdict import *  # noqa: F401,F403
from rigcore.review.watch import *  # noqa: F401,F403
from rigcore.review.watchdog import *  # noqa: F401,F403
from rigcore.review.claim import *  # noqa: F401,F403
from rigcore.review.fixround import *  # noqa: F401,F403
from rigcore.review.redgate import *  # noqa: F401,F403
from rigcore.review.escalate import *  # noqa: F401,F403
from rigcore.review.landing import *  # noqa: F401,F403
from rigcore.review.sweeps import *  # noqa: F401,F403
from rigcore.review.arbiter import *  # noqa: F401,F403
from rigcore.review.static import *  # noqa: F401,F403
from rigcore.handover import *  # noqa: F401,F403
from rigcore.preview import *  # noqa: F401,F403
from rigcore.lanes import *  # noqa: F401,F403
from rigcore.dispatch import *  # noqa: F401,F403
from rigcore.room import *  # noqa: F401,F403
from rigcore.git import *  # noqa: F401,F403
from rigcore.notify import *  # noqa: F401,F403
from rigcore.records import *  # noqa: F401,F403
from rigcore.findings import *  # noqa: F401,F403
from rigcore.gateway import *  # noqa: F401,F403
from rigcore.serverkit import *  # noqa: F401,F403
from rigcore.canvas import *  # noqa: F401,F403
from rigcore.merge.conflicts import *  # noqa: F401,F403
from rigcore.outcome import *  # noqa: F401,F403
from rigcore.merge.finish import *  # noqa: F401,F403
from rigcore.merge.breaker import *  # noqa: F401,F403
from rigcore.merge.policy import *  # noqa: F401,F403
from rigcore.gate.tests import *  # noqa: F401,F403
from rigcore.gate.check import *  # noqa: F401,F403
from rigcore.gate.validate import *  # noqa: F401,F403
from rigcore.gate.hygiene import *  # noqa: F401,F403
from rigcore.gate.rounds import *  # noqa: F401,F403
from rigcore.common import *  # noqa: F401,F403
from rigcore.common.backend import *  # noqa: F401,F403
from rigcore.common.text import *  # noqa: F401,F403
from rigcore.common.i18n import *  # noqa: F401,F403
from rigcore.common.state import *  # noqa: F401,F403
from rigcore.common.config import *  # noqa: F401,F403
# <<< rigcore re-exports <<<

if DEFAULT_BACKEND not in BACKENDS:
    DEFAULT_BACKEND = "canvas"


# ---------------------------------------------------------------- state


STATE.setdefault("paired", [])


if DEFAULT_LANG not in ("en", "uk"):
    DEFAULT_LANG = "en"


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)

# bridge-apply check
