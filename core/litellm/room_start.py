# -*- coding: utf-8 -*-
"""Which link of a lane a NEW room starts on: the one rule, read by the planner (which writes each fit link's weight) and by `room_sticky` (which picks).

Measured 2026-11-03 on one gateway: every room of a lane started on the lane's head (the head group carries the router weight and the pin only
remembers the group a room last succeeded on), so the head took every new room of its lane; under daytime load the head went silent (17.7% of its
calls cut at the stream deadline in one morning) and the silence followed the head when it changed - the provider behind whatever leads saturates,
and a quota-limited provider spends its allowance first and then waits. The planner's own room outcomes did not favour the head either.

The rule. A lane's FIT SET is the links of its chain the planner allows to lead it (the head's own admission: `modelplan.stability.room_start_fit`), each
written with a weight per mode in its row's `model_info.room_start` (`{"equal": w, "rating": w, "outcome": w}`, every weight already multiplied by the
share of its provider's day the lanes planned before it left free: `modelplan.chain._book`). The gateway takes out what is held right now (a router
cooldown, a quota hold, a failing mark: `room_sticky`) and a room with no pin starts on the link a weighted rendezvous hash of its key (alias + lane)
picks: the same room lands on the same link in every process and after a restart, and a link that leaves the set moves only the rooms it had. The
pick is the room's HOME: every pin rule of `room_sticky` comes back to it instead of the lane's head.

Policy (`providers.yaml`):

    room_start:
      mode: equal          # equal (default) | rating | outcome | off (every room on the head, as before 2026-11-03)
      lanes: [code, ...]   # default: the room loop lanes (`lane_roles.loop_lanes`)
      ab: [equal, off]     # optional: each room gets one of these modes by a hash of its key (a concurrent A/B); fewer than two = none
      outcome: shadow      # shadow (default): `outcome` picks as `equal` and records what it would have picked | apply

A word it does not know is `off`, never a guess, and so is a YAML boolean (an unquoted `off` reads as False). Only the `agent` class is spread
(`caller_classes`): a client is sticky too, and keeps today's head. Stdlib only, no side effect at import; nothing here names a provider or a model.
"""
import hashlib
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_roles                                            # noqa: E402  (the room loop lanes, the default set of lanes)

MODES = ("equal", "rating", "outcome", "off")
SPREAD = ("equal", "rating", "outcome")                      # the modes that write and read weights
DEFAULT_MODE = "equal"                                       # owner, 2026-11-03
OUTCOME_STATES = ("shadow", "apply")
INFO = "room_start"                                          # the row's `model_info` key the planner writes and the gateway reads
STAMP = "rig_room_start"                                     # the request's `spend_logs_metadata` key: mode, home, start, fit size, first call
AGENT = "agent"                                              # the one caller class that is spread


def _word(value, allowed, default):
    if value is None or value == "":
        return default
    if isinstance(value, str) and value.strip().lower() in allowed:
        return value.strip().lower()
    return "off" if "off" in allowed else default            # a boolean or an unknown word: nothing is spread


def settings(pol):
    """`{"mode", "lanes", "ab", "outcome"}` of the policy's `room_start:` block (absent: the defaults). `lanes` None = the room loop lanes; `ab` a tuple
    of at least two modes, else (); `room_start: off` (or False) alone is mode off."""
    block = (pol or {}).get(INFO) if isinstance(pol, dict) else None
    if not isinstance(block, dict):
        block = {} if block is None else {"mode": block}
    mode = _word(block.get("mode"), MODES, DEFAULT_MODE)
    own = block.get("lanes")
    own = tuple(str(lane) for lane in own) if isinstance(own, (list, tuple)) else None
    ab = tuple(word for word in (_word(w, MODES, None) for w in (block.get("ab") or ()) if isinstance(w, str)) if word)
    return {"mode": mode, "lanes": own, "ab": ab if len(ab) >= 2 else (), "outcome": _word(block.get("outcome"), OUTCOME_STATES, "shadow")}


def lanes(pol):
    """The lanes the rule covers: the policy's `room_start.lanes`, else the room loop lanes."""
    own = settings(pol)["lanes"]
    return own if own is not None else tuple(lane_roles.loop_lanes(pol))


def spreads(pol):
    """True when some room may be spread: the mode, or a mode of the A/B, is not `off`."""
    found = settings(pol)
    return any(mode in SPREAD for mode in (found["mode"],) + found["ab"])


def covers(lane, pol):
    """True when the rooms of `lane` are spread under the policy (some mode spreads, and the lane is one of `lanes`)."""
    return spreads(pol) and str(lane) in lanes(pol)


def _unit(*parts):
    """A number in (0, 1) from the parts, the same in every process (sha256, not Python's salted `hash`)."""
    digest = hashlib.sha256("\0".join(str(p) for p in parts).encode("utf-8")).hexdigest()
    return (int(digest[:13], 16) + 0.5) / float(16 ** 13)


def mode_for(alias, pol):
    """The mode of the room whose key alias is `alias`: its A/B bucket (a hash of the alias alone, so a room is in one arm on every lane), else the policy's mode."""
    found = settings(pol)
    if found["ab"]:
        return found["ab"][min(len(found["ab"]) - 1, int(_unit("room-start-ab", alias) * len(found["ab"])))]
    return found["mode"]


def picks_by(mode, pol):
    """The weights a mode picks by: `outcome` in shadow picks as `equal` (and records the outcome pick beside it); `off` picks nothing."""
    if mode == "outcome" and settings(pol)["outcome"] != "apply":
        return "equal"
    return mode if mode in SPREAD else None


def weights_of(info):
    """`{mode: weight}` of a row's `model_info` (the planner's `room_start`), the positive numbers only; {} when it carries none."""
    found = (info or {}).get(INFO) if isinstance(info, dict) else None
    if not isinstance(found, dict):
        return {}
    out = {}
    for mode, value in found.items():
        if mode in SPREAD and isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 and math.isfinite(value):
            out[mode] = float(value)
    return out


def pick(key, weights):
    """The link a room of key `key` starts on among `weights` ({link: weight > 0}), or None when none has a weight: the weighted rendezvous hash
    (each link scores `-weight / ln(u)`, `u` from the key and the link; the highest wins). A link that leaves moves only the rooms it had; the shares
    are the weights' shares."""
    best, top = None, None
    for link in sorted(weights):
        weight = weights[link]
        if not (isinstance(weight, (int, float)) and weight > 0):
            continue
        score = -float(weight) / math.log(_unit("room-start", key, link))
        if top is None or score > top:
            best, top = link, score
    return best


def room_key(alias, lane):
    """The identity a room's pick is a function of: its key alias and the lane (a room is a lane's room)."""
    return "%s\0%s" % (alias, lane)
