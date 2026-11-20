"""`rigcore.common.noticerules` - which message of the rig makes a sound in Telegram, which stays silent, which is not sent
at all, which is folded into the one already sent. One table, `RULES`; no `if` per call site.

The owner's rule (2026-10-20): Telegram rings only for what needs the owner - a card that asks for a decision, and a
real failure. How a room is getting on is on the panel and, without a sound, in the room's topic; an empty message
("0 remarks") is not sent; a repeat is one message that says how many times.

A message is looked up by its KEY: what `notify.notice_gate` knows it by - the function that speaks (`card_note`, `say_conv`,
`announce_orphans`...), or a finer name the call site gave it with `notify.notice_as()` (`send_card:merge` is a card that
asks for a merge decision, `send_card:automerge` one that only announces it). Exact key, else the part before the colon,
else DEFAULT. A key that is not in the table is silent: a new kind never rings until somebody marks it as needing the owner.

A rule is a mapping, every field optional:
    ring         SOUND or SILENT (default SILENT)
    drop_empty   an empty message (nothing in it, or a count of 0) is not sent; never for a SOUND message or one with buttons
    merge_s      seconds: a repeat of the same message in the same topic inside this window is not sent but counted into the
                 first one ("x3")
    merge_by     "text" (default: the same words, digits aside) or "kind" (any message of this key in this topic)

Pure: no I/O, no Telegram. `Merger` keeps what was sent, with an injectable clock; `notify.py` owns the one instance."""
import re
import threading
import time
from collections import namedtuple

SOUND, SILENT = "sound", "silent"

HOUR = 3600

# What needs the owner rings. Everything else is in DEFAULT's silence unless it says otherwise below.
RULES = {
    # --- a decision is asked of the owner (the panel's inbox: merge, changes, ask, confirm, conflict)
    "send_card:merge": {"ring": SOUND},               # the merge question: merge, keep the branch, look first
    "send_card:paid_consent": {"ring": SOUND},        # a first-level stage's one paid attempt waits for the owner's yes (2026-11-20)
    "send_card:verdict": {"ring": SOUND},             # the review wants changes or disagrees: hand the defects back or let it merge
    "say_conflict_card": {"ring": SOUND},             # a proposed conflict resolution: apply or reject
    "offer_confirmation": {"ring": SOUND},            # a room waits for a permission
    "offer_asked": {"ring": SOUND},                   # a room asked a question with options
    "offer_answer": {"ring": SOUND},                  # the options of a question the agent left in its summary
    # --- a real failure the rig cannot mend by itself. (A room that fell - `report_finished` - is mended by the rig and is
    # --- on the panel: silent. When it gives up it becomes a card, and a card rings.)
    "push_secrets": {"ring": SOUND},                  # a secret in a branch
    "budget_watch": {"ring": SOUND},                  # a paid allowance is nearly gone (once a day per model)
    # --- progress: the panel has it, the topic gets it without a sound, repeats fold into one
    "send_card": {"merge_s": 6 * HOUR},               # a card that asks nothing (the auto-merge announcement)
    "card_note": {"merge_s": 6 * HOUR},               # the notes under a card: merge check, preview, "daily limit reached"
    "say_conv": {"merge_s": 6 * HOUR},                # the bridge's own words in a room's topic
    "announce_orphans": {"merge_s": 2 * HOUR, "merge_by": "kind"},   # one message for the conversations nobody leads
}
DEFAULT = {"ring": SILENT, "drop_empty": True, "merge_s": 0, "merge_by": "text"}

# A severity that rings whatever the key says: a notice another host marked as critical or urgent.
LOUD_SEVERITIES = ("critical", "urgent")

# Empty is "nothing to report": no text, or a short one that is only a count of zero. Short, so a long message that says
# "0 remarks" in passing is not mistaken for an empty one. What counts as "a count of zero" in each language is catalogue
# text (`notify.empty_pattern` in rigcore/i18n/*.json: a regex), because the words are the rig's own words.
EMPTY_MAX_CHARS = 200
_EMPTY = []                                 # the compiled patterns of every catalogue language, read once

Verdict = namedtuple("Verdict", "key ring drop merge_s merge_by")


def _empty_patterns():
    if not _EMPTY:
        import rigcore.common.i18n as _i18n                       # lazily: this module stays importable with no state behind it
        for language in ("en", "uk"):
            pattern = _i18n.catalogue(language).get("notify.empty_pattern")
            if pattern:
                _EMPTY.append(re.compile(pattern, re.I))
    return _EMPTY


def rule_for(key):
    """The rule of `key`: the table's entry for the exact key, else for the part before the colon, else DEFAULT's."""
    key = str(key or "")
    entry = RULES.get(key)
    if entry is None:
        entry = RULES.get(key.split(":", 1)[0], {})
    return dict(DEFAULT, **entry)


def is_empty(text):
    """No words at all, or a short message that only says a count of zero."""
    body = " ".join(str(text or "").split())
    if not body.strip("()[]-–—·.,: "):
        return True
    return len(body) <= EMPTY_MAX_CHARS and any(pattern.search(body) for pattern in _empty_patterns())


def ring_for(key, severity=""):
    """SOUND or SILENT for a message with this key and, when the sender gives one, this severity."""
    if str(severity or "").lower() in LOUD_SEVERITIES:
        return SOUND
    return rule_for(key)["ring"]


def notice_verdict(key, text, keyboard=False, severity=""):
    """What to do with one message: `ring`, `drop` (not sent), `merge_s` and `merge_by`. A message with buttons or one that rings
    is never dropped as empty: somebody asked for the buttons, and a decision is not made less of by a number in its text."""
    rule = rule_for(key)
    ring = ring_for(key, severity)
    drop = bool(rule["drop_empty"]) and ring == SILENT and not keyboard and is_empty(text)
    return Verdict(str(key or ""), ring, drop, int(rule["merge_s"] or 0), rule["merge_by"])


def merge_key(key, merge_by, chat, thread, dedup):
    """The identity of a repeat: the same key in the same topic, and - unless `merge_by` is "kind" - the same words."""
    return (str(key), str(chat), str(thread or ""), "" if merge_by == "kind" else str(dedup or ""))


def merged_text(text, count):
    """The first message's text with how many times it was said: edited in place, so the topic holds one message."""
    import rigcore.common.i18n as _i18n
    return ("%s\n\n%s" % (str(text or "").rstrip(), _i18n.t("notify.merged", n=count)))[:4096]


class Merger:
    """What was sent, so that a repeat of it is counted instead of sent. `repeat` only looks (and counts a repeat); `remember`
    is called after a send that arrived - a message that failed to send must not hide the retry that follows it."""

    LIMIT = 200

    def __init__(self, clock=time.time):
        self.clock = clock
        self.lock = threading.Lock()
        self.seen = {}

    def repeat(self, key, window_s):
        """1 when nothing like this was sent inside the window (send it); otherwise how many times it has now been said."""
        now = self.clock()
        with self.lock:
            entry = self.seen.get(key)
            if not entry or now - entry["first"] >= window_s:
                return 1
            entry["count"] += 1
            return entry["count"]

    def remember(self, key, **sent):
        """Note the message that went out under `key` (its chat, message_id, text, parse_mode, reply_markup)."""
        now = self.clock()
        with self.lock:
            if len(self.seen) >= self.LIMIT:
                for stale in sorted(self.seen, key=lambda k: self.seen[k]["first"])[:self.LIMIT // 2]:
                    del self.seen[stale]
            self.seen[key] = dict(sent, first=now, count=1)

    def sent(self, key):
        with self.lock:
            return dict(self.seen.get(key) or {})
