"""`rigcore.common.text` - plain text helpers with no state of their own: trimming, transliteration,
ANSI stripping, the "front-matter" mini-parser used for hand-written docs, binding keys
(`bkey`/`split_bkey`), a local-time formatter and `_trim_note` (also used, byte-identical, by
`review-server` and later by `rigcore.outcome` - design 3.3/3.1's "Duplicates with review-server")."""
import re
from datetime import datetime, timedelta, timezone

import rigcore.common.config as _config
import rigcore.common.i18n as _i18n
import rigcore.common.taskfile as _taskfile


def clean_title(c):
    """Titles come from the first message and keep its newlines; flatten them."""
    return re.sub(r"\s+", " ", (c.get("title") or "")).strip()


def _split_frontmatter(text):
    """Return (frontmatter lines, body); a missing block is no lines. The one parser is `rigcore.common.taskfile`."""
    head, body = _taskfile.split(text)
    return (head.strip(chr(10)).splitlines() if head is not None else []), body


def _parse_frontmatter(lines):
    """The front-matter lines as a dict (`rigcore.common.taskfile.parse_head`)."""
    return _taskfile.parse_head(chr(10).join(lines))


def local_hm(stamp=None):
    """The time as HH:MM in Kyiv time — either from the event's stamp, or now."""
    try:
        if stamp:
            when = datetime.fromisoformat(str(stamp)[:26].replace("Z", ""))
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
        else:
            when = datetime.now(timezone.utc)
    except Exception:                                             # noqa: BLE001
        return ""
    try:
        from zoneinfo import ZoneInfo
        return when.astimezone(ZoneInfo(_config.DISPLAY_TZ)).strftime("%H:%M")
    except Exception:                                             # noqa: BLE001
        # without the timezone tables in the image, the offset given by the setting remains
        return (when + timedelta(hours=_config.DISPLAY_OFFSET)).strftime("%H:%M")


def trim_words(text, limit):
    """Cut to `limit` at a word boundary, marking the cut. Mid-word cuts read as typos, not as trims."""
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    space = cut.rfind(" ")
    if space > limit * 0.6:
        cut = cut[:space]
    return cut.rstrip(" ,;:—-") + "…"


def latinize(text):
    """A latin name: transliteration first, then the filter."""
    return "".join(_i18n.CYR.get(ch, ch) for ch in (text or "").lower())


def strip_ansi(text):
    """The text without colour escape sequences — so that searching for the markers works."""
    out, i, body = [], 0, str(text or "")
    while i < len(body):
        ch = body[i]
        if ch == chr(27):
            j = i + 1
            while j < len(body) and body[j] not in "mK":
                j += 1
            i = j + 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def both_languages(text_id, **named):
    """`{"uk": ..., "en": ...}`: one catalogue text in each language, for panel data that carries both and lets the page
    pick (a choice's label, a setting's name). `t()` renders only the language in effect; this renders the two."""
    out = {}
    for language in ("uk", "en"):
        text = _i18n.catalogue(language).get(text_id) or _i18n.catalogue("en").get(text_id) or text_id
        try:
            out[language] = text.format(**named)
        except (KeyError, IndexError, ValueError):
            out[language] = text
    return out


def summary_head(line):
    """The first line of a run's summary without the JSON surroundings, in which somebody else's word gets caught."""
    text = str(line or "").replace("\\n", chr(10)).replace("\\r", " ")
    head = text.split(chr(10))[0]
    for cut in ("\"", "}", "]", "тривалість", "Duration"):
        if cut in head:
            head = head.split(cut)[0]
    return " ".join(head.split())


def _trim_note(note, max_lines=15):
    lines = [ln.rstrip() for ln in str(note or "").splitlines()]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines[:max_lines]).strip()


def _hhmm(stamp):
    stamp = str(stamp or "")
    return stamp[11:16] if len(stamp) >= 16 else (stamp or "?")


def bkey(chat_id, thread=None):
    """One binding per topic, so several conversations can stream into one group."""
    return "%s:%s" % (chat_id, thread) if thread else str(chat_id)


def split_bkey(key):
    if ":" in key:
        chat, thread = key.split(":", 1)
        return chat, thread
    return key, None


def _dashed(text):
    """`hex` without dashes -> the usual uuid form; anything else is returned as it is."""
    raw = str(text or "").strip()
    if len(raw) == 32 and all(c in "0123456789abcdefABCDEF" for c in raw):
        return "%s-%s-%s-%s-%s" % (raw[:8], raw[8:12], raw[12:16], raw[16:20], raw[20:])
    return raw


FENCE = chr(96) * 3             # used by the rendering helpers below

__all__ = ['FENCE', '_dashed', '_hhmm', '_parse_frontmatter', '_split_frontmatter', '_trim_note', 'bkey', 'clean_title', 'latinize', 'local_hm', 'split_bkey', 'strip_ansi', 'summary_head', 'trim_words']
