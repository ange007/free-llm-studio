"""`rigcore.telegram.transport` - the one door every message of the rig goes out through.

`tg()` is the call (pacing, a 429 that waits, a migrated chat followed, the notice gate, a topic that is closed or gone reopened
or replaced); under it the markdown-to-HTML conversion and the table senders, the file senders, and `TelegramTransport`, the
chat surface `rigcore.notify.transport()` hands to every module that must not import Telegram (design section 3.2: the 31 upward
edges). It registers itself at import, as `rigcore.room` registers its conversation-gone handler.

Layer 12: everything that talks to Telegram lives in this package, and no lower module imports it.
"""
import io
import os
import re
import threading
import time

import requests

from rigcore import common as _common
import rigcore.common.budgets as _budgets
import rigcore.common.config as _config
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.scrub as _scrub
import rigcore.common.text as _text
import rigcore.common.waits as _waits
from rigcore import notify as _notify
from rigcore import records as _records
import rigcore.telegram.topics as _topics
import rigcore.telegram.stream as _stream
import rigcore.telegram.ask as _ask


TG = "https://api.telegram.org/bot" + _config.TOKEN

_TG_LOCK = threading.Lock()

_TG_SENT = {}


def _tg_pace(chat_id):
    """Wait if this chat has already had its minute's allowance. A queue beats a refusal."""
    if not chat_id:
        return
    key = str(chat_id)
    while True:
        with _TG_LOCK:
            now = time.time()
            hist = [t for t in _TG_SENT.get(key, []) if now - t < 60]
            if len(hist) < _config.TG_PER_MIN:
                hist.append(now)
                _TG_SENT[key] = hist
                return
            wait = 60 - (now - hist[0]) + 0.05
            _TG_SENT[key] = hist
        time.sleep(max(0.1, min(wait, 60)))


_SEND_METHODS = ("sendMessage", "sendPhoto", "sendDocument", "sendRichMessage")

_MOVED = {}                                    # (chat, thread) of a topic that died -> the thread revived for it


def _tg_post(method, params, quiet=(), files=None):
    """One call to Telegram with the answers every method shares: a 429 waits and retries, a group that became a
    supergroup is followed. `files` is {field: (filename, path or bytes)}, opened afresh for every attempt."""
    def post_once():
        if not files:
            return requests.post(TG + "/" + method, json=params, timeout=40).json()
        opened = {}
        try:
            for field, (name, source) in files.items():
                opened[field] = (name, open(source, "rb") if isinstance(source, str) else io.BytesIO(source))
            return requests.post(TG + "/" + method, data=params, files=opened, timeout=180).json() or {}
        finally:
            for _name, handle in opened.values():
                handle.close()

    def once():
        """A call that did not connect never reached Telegram: made again, a bounded few times, after a wait that doubles (before this, one
        network error ended the call: `tg` answered `{"ok": False}` and nothing sent it again). A timeout after the request went out is not repeated; a
        connection dropped after it went out may be, which is a message twice rather than none."""
        for attempt in range(_budgets.TG_CONNECT_RETRIES + 1):
            try:
                return post_once()
            except requests.ConnectionError as e:
                if attempt >= _budgets.TG_CONNECT_RETRIES:
                    raise
                wait = _waits.TG_CONNECT_RETRY_S * (2 ** attempt)
                _common.log("telegram", method, "-> no connection (%s), trying again in %d s" % (str(e)[:80], wait))
                time.sleep(wait)
    d = once()
    # A 429 means "later", not "no". Ignoring it meant losing messages silently.
    for _ in range(2):
        if d.get("ok") or d.get("error_code") != 429:
            break
        wait = float(((d.get("parameters") or {}).get("retry_after") or 3))
        if wait > 60:
            break
        _common.log("telegram", method, "-> 429, waiting %.0f s" % wait)
        time.sleep(wait + 0.5)
        d = once()
    if not d.get("ok"):
        new_id = ((d.get("parameters") or {}).get("migrate_to_chat_id"))
        if new_id and params.get("chat_id"):
            # the group was upgraded; move the state across and try once more
            _records.migrate_chat(params["chat_id"], new_id)
            params["chat_id"] = new_id
            return once()
        # rig-bridge-2026-09-27-topic-alive-quiet-and-cached: a caller that expects one particular
        # non-ok answer (topic_alive()'s self-rename expects TOPIC_NOT_MODIFIED) says so, and that
        # answer is not logged as a failure - it is the question being answered, not a fault.
        desc = str(d.get("description") or "")
        if not (quiet and any(s in desc for s in quiet)):
            _common.log("telegram", method, "->", desc[:200] or str(d)[:200])
    return d


def _no_general(params):
    """The answer to give INSTEAD of sending when the message names no topic in a forum chat - that is its General, and a
    message of the rig's own never lands there by accident (a person's command written in General is answered there: that
    is the telegram loop's own thread). None to go ahead."""
    chat = str(params.get("chat_id"))
    if params.get("message_thread_id") or not chat.startswith("-") or _notify._GATE["reply"] == threading.get_ident():
        return None
    if not _topics.is_forum(chat):
        return None
    return {"ok": False, "no_topic": True,
            "description": "no-topic: the chat has topics and this message named none - it would land in General"}


def _topic_answer(method, params, d, quiet, files):
    """A send into a topic that is closed or gone - the one place that knows what to do, for every send method.

    Closed (the bridge closes a finished task's topic itself): reopen it and send, unless the message is `info` - what the
    card already says - which is recorded for the panel only; a topic is not reopened for chatter. Gone: forget it, make the
    task its replacement (`revive_topic`, which reuses the task's oldest live alias before it makes a new one) and send
    there; the next message of the same call follows through `_MOVED`."""
    thread, chat, desc = params.get("message_thread_id"), params.get("chat_id"), str(d.get("description") or "")
    if not thread:
        return d
    if "TOPIC_CLOSED" in desc.upper():
        if getattr(_notify._GATE_LOCAL, "severity", "") == "info":
            return dict(d, closed=True)
        if not _tg_post("reopenForumTopic", {"chat_id": chat, "message_thread_id": int(thread)}).get("ok"):
            return dict(d, closed=True)
        _common.log("topic", thread, "was closed - reopened")
        return _tg_post(method, params, quiet, files)
    if _notify.DEAD_TOPIC.search(desc):
        # this send just proved the topic gone - a cached "alive" from a probe inside the last ten minutes must not outlive it
        _notify.TOPIC_ALIVE_CACHE.pop((str(chat), int(thread)), None)
        was_rig = _notify.rig_pair() == (int(chat), int(thread))
        _records.topic_forget(chat, thread)                                 # registry and cards: no stale pointer to a dead topic
        new_thread = _notify.rig_thread(int(chat)) if was_rig else _topics.revive_topic(chat, thread)    # the rig topic is made anew
        if not new_thread:
            if _records.drop_binding(_text.bkey(chat, thread)):
                _common.log("topic", thread, "vanished while sending - binding removed")
            return d
        _common.log("topic", thread, "vanished while sending - recreated as", new_thread)
        _MOVED[(str(chat), str(thread))] = int(new_thread)
        params["message_thread_id"] = int(new_thread)
        return _tg_post(method, params, quiet, files)
    return d


def tg(method, quiet=(), general=False, files=None, thread=None, **params):
    """The one place every message of the rig goes out. Beyond the call itself (pacing, 429, a migrated chat):
    a send into a forum chat with no topic is refused unless `general` says it is meant for General; a topic that is
    closed or gone is reopened or replaced (`_topic_answer`); what the send did is recorded beside its notice row
    (`gate_receipt`). Files are `files=`, not a separate sender. `thread=` is the topic to say it in: the Telegram
    field message_thread_id is set here and by the topic-management calls."""
    if thread:
        params["message_thread_id"] = int(thread)
    for field in ("text", "caption"):                                  # the last guard: no key leaves in a message (rigcore.common.secretmask)
        if isinstance(params.get(field), str):
            params[field] = _scrub.mask_known(params[field], _config.held_secret_values())
    if str(params.get("chat_id")) == _config.ROOM_CHAT:               # every-room-is-supervised
        return {"ok": False, "description": "a panel room has no chat"}
    if _notify.telegram_off():
        _notify.tg_off_record(method, params)
        return {"ok": False, "description": "telegram is off on this rig"}
    _notify._GATE_LOCAL.nid, _notify._GATE_LOCAL.severity = None, getattr(_notify._GATE_LOCAL, "spool_severity", "")    # a spooled notice carries its own
    if not files:                                              # a file is not a notice: the gate holds text
        gated = _notify.notice_gate(method, params)
        if gated is not None:
            return gated
    sends = method in _SEND_METHODS
    if sends:
        moved = _MOVED.get((str(params.get("chat_id")), str(params.get("message_thread_id"))))
        if moved:
            params["message_thread_id"] = moved                # the topic this chat's thread died as: say it where it lives now
        refused = None if general else _no_general(params)
        if refused is not None:
            _notify.gate_receipt(method, params, refused)
            return refused
    _tg_pace(params.get("chat_id"))
    try:
        d = _tg_post(method, params, quiet, files)
        if sends and not d.get("ok"):
            d = _topic_answer(method, params, d, quiet, files)
        if sends:
            _notify.gate_receipt(method, params, d)
        return d
    except Exception as e:
        _common.log("telegram", method, "failed:", str(e)[:160])
        return {"ok": False}


def strip_inline_md(cell):
    """Markdown markers a table cell cannot render, removed but for the words they wrapped."""
    cell = re.sub(r"\[([^\]]+)\]\([^)\s]*\)", r"\1", cell)
    cell = re.sub(r"\*\*(.+?)\*\*", r"\1", cell)
    cell = re.sub(r"__(.+?)__", r"\1", cell)
    cell = re.sub(r"~~(.+?)~~", r"\1", cell)
    cell = re.sub(r"(?<![\w*])\*([^*\n]+?)\*(?![\w*])", r"\1", cell)
    cell = cell.replace(chr(96), "").replace("\\|", "|")
    cell = re.sub(r"<br\s*/?>", " ", cell)
    return cell.strip()


def tables_to_blocks(text, keep):
    """Markdown tables -> aligned monospace blocks.

    Telegram has no table markup, so columns are padded by hand and the result goes into a
    <pre> block. Handled before any other conversion and stashed like code, so pipes and
    dashes are never taken for emphasis.
    """
    lines = text.split("\n")
    out, i = [], 0
    sep = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")

    def cells(line):
        line = line.strip()
        if line.startswith("|"):
            line = line[1:]
        if line.endswith("|"):
            line = line[:-1]
        return [strip_inline_md(c) for c in line.split("|")]

    while i < len(lines):
        line = lines[i]
        looks_like_row = line.count("|") >= 2
        has_separator = i + 1 < len(lines) and sep.match(lines[i + 1]) and "-" in lines[i + 1]
        if not (looks_like_row and has_separator):
            out.append(line)
            i += 1
            continue
        rows = [cells(line)]
        i += 2                     # header and separator
        while i < len(lines) and lines[i].count("|") >= 2:
            rows.append(cells(lines[i]))
            i += 1
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        cols = [max(len(r[c]) for r in rows) for c in range(width)]
        rendered = []
        for n, r in enumerate(rows):
            rendered.append("  ".join(r[c].ljust(cols[c]) for c in range(width)).rstrip())
            if n == 0:
                rendered.append("  ".join("-" * cols[c] for c in range(width)))
        out.append(keep("\n".join(rendered)))
    return "\n".join(out)


def split_tables(text):
    """Split into ("text", str) and ("table", rows) parts, in order.

    rows is a list of rows of plain strings; the first row is treated as the header, which is
    how Markdown writes them.
    """
    lines = text.split(_common.NL)
    parts, buf, i = [], [], 0
    sep = re.compile(r"^\s*\|?[\s:|-]+\|?\s*$")

    def cells_of(line):
        line = line.strip()
        if line.startswith("|"):
            line = line[1:]
        if line.endswith("|"):
            line = line[:-1]
        return [strip_inline_md(c) for c in line.split("|")]

    def flush():
        if buf:
            parts.append(("text", _common.NL.join(buf)))
            buf.clear()

    while i < len(lines):
        line = lines[i]
        if line.count("|") >= 2 and i + 1 < len(lines) and sep.match(lines[i + 1]) \
                and "-" in lines[i + 1]:
            rows = [cells_of(line)]
            i += 2
            while i < len(lines) and lines[i].count("|") >= 2:
                rows.append(cells_of(lines[i]))
                i += 1
            width = max(len(r) for r in rows)
            rows = [r + [""] * (width - len(r)) for r in rows]
            flush()
            parts.append(("table", rows))
            continue
        buf.append(line)
        i += 1
    flush()
    return parts


def send_rich_table(chat_id, rows, thread=None):
    """One markdown table -> one native Telegram table. Returns False to fall back."""
    cells = []
    for n, row in enumerate(rows):
        out = []
        for value in row:
            cell = {"text": re.sub(r"\s+", " ", value)[:300]}
            if n == 0:
                cell["is_header"] = True
            out.append(cell)
        cells.append(out)
    body = {"chat_id": chat_id, "rich_message": {"blocks": [{"type": "table", "cells": cells}]}}
    return bool(tg("sendRichMessage", thread=thread, **body).get("ok"))


def md_to_html(text):
    """Markdown -> the subset of HTML Telegram accepts."""
    import html as _html

    stash = []

    def keep(match, wrap):
        return keep_raw(match.group(1), wrap)

    def keep_raw(body, wrap):
        stash.append((wrap, body))
        return "\x00%d\x00" % (len(stash) - 1)

    # tables first: their pipes and dashes must not be read as emphasis, and the
    # rendered block is stashed before anything else touches it
    text = tables_to_blocks(text, lambda body: keep_raw(body, "pre"))

    # code first: whatever is inside must survive untouched
    text = re.sub(r"```[a-zA-Z0-9_+-]*\n?(.*?)```", lambda m: keep(m, "pre"), text, flags=re.S)
    text = re.sub(r"`([^`\n]+)`", lambda m: keep(m, "code"), text)

    text = _html.escape(text, quote=False)

    # headings become bold lines; Telegram has no heading tag
    text = re.sub(r"(?m)^\s{0,3}#{1,6}\s*(.+?)\s*$", r"<b>\1</b>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text, flags=re.S)
    text = re.sub(r"__(.+?)__", r"<b>\1</b>", text, flags=re.S)
    text = re.sub(r"~~(.+?)~~", r"<s>\1</s>", text, flags=re.S)
    # single-asterisk italics only when clearly delimited; underscores are left alone
    # because snake_case identifiers are everywhere in this project
    text = re.sub(r"(?<![\w*])\*([^*\n]+?)\*(?![\w*])", r"<i>\1</i>", text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', text)
    # markdown horizontal rules read as noise in a chat
    text = re.sub(r"(?m)^\s*([-*_])\1{2,}\s*$", "—", text)

    def restore(m):
        wrap, body = stash[int(m.group(1))]
        body = _html.escape(body, quote=False)
        return ("<pre>%s</pre>" if wrap == "pre" else "<code>%s</code>") % body

    return re.sub(r"\x00(\d+)\x00", restore, text)


# The markup of tool calls that sometimes leaks into a model's text. It means nothing to a reader, so it
# must not reach the chat. The gateway cleans the source; this is the second layer — for text that did not
# come through it: composed by the agent server or replayed from old events.
TOOL_MARKUP = re.compile(r"</?(tool_call|tool_calls|function_calls|function|invoke|parameter)\b[^>]*>",
                         re.IGNORECASE)

# The start of a call written as text. Everything from it to the end is not speech to a person but an
# unexecuted call: the command, `security_risk`, the description. We used to strip the tags and keep this
# content, so a fragment from nowhere appeared in the chat.
TOOL_BLOCK = re.compile(r"<(?:function|invoke|tool_call|function_calls)[ =>]", re.IGNORECASE)

# A fragment in the middle of a block: the model starts with the closing tag because the previous turn ate the start.
TOOL_TAIL = re.compile(r"</(?:parameter|function|invoke|tool_call)[ >]", re.IGNORECASE)

# The risk label that stays as a separate line after the block is cut.
RISK_LINE = re.compile(r"(?im)^[ 	]*(LOW|MEDIUM|HIGH)[ 	]*$")


def clean_markup(text):
    """The text without calls written as text. Ordinary `<` and `>` are left alone: `5 < 7` is `5 < 7`."""
    if not isinstance(text, str) or "<" not in text:
        return text
    opened = TOOL_BLOCK.search(text)
    if opened:
        # Before the opening of a block there is sometimes real speech — that we keep.
        text = text[:opened.start()]
    elif TOOL_TAIL.search(text):
        # Only a closing tag, with no opening: the text begins in the middle of a call, i.e. it is the tail of
        # a command, not an address to a person. Keeping it means showing a shell fragment instead of a message.
        return ""
    text = TOOL_MARKUP.sub("", text)
    text = RISK_LINE.sub("", text)
    return text.strip()


def md_to_html_table_fallback(rows):
    """Monospace table, for when the API refuses a rich one."""
    cols = [max(len(r[c]) for r in rows) for c in range(len(rows[0]))]
    out = []
    for n, r in enumerate(rows):
        out.append("  ".join(r[c].ljust(cols[c]) for c in range(len(cols))).rstrip())
        if n == 0:
            out.append("  ".join("-" * cols[c] for c in range(len(cols))))
    fence = chr(96) * 3
    return fence + _common.NL + _common.NL.join(out) + _common.NL + fence


# The Transport interface `rigcore.notify`, `rigcore.canvas`, `rigcore.merge.conflicts` and every module above `notify` call
# instead of importing Telegram (design section 3.2). Every method is a pure pass-through to the one function that does the
# work: this class changes WHERE a call is made from, never what it does, and keeps every guard that function has (`tg()`'s own
# `telegram_off()` check included).
class TelegramTransport(_notify.Transport):
    def api(self, method, **params):
        return tg(method, **params)

    def send(self, chat_id, text, quiet=False, thread=None):
        return tg("sendMessage", chat_id=chat_id, text=text, disable_notification=quiet,
                  thread=thread)

    def format(self, md):
        return md_to_html(md)

    def clean_markup(self, text):
        return clean_markup(text)

    def split_tables(self, text):
        return split_tables(text)

    def send_rich_table(self, chat_id, rows, thread=None):
        return send_rich_table(chat_id, rows, thread)

    def md_to_html_table_fallback(self, rows):
        return md_to_html_table_fallback(rows)

    def revive_topic(self, chat_id, thread):
        return _topics.revive_topic(chat_id, thread)

    def is_forum(self, chat_id):
        return _topics.is_forum(chat_id)

    def room_topic(self, chat_id, title):
        """`room_topic_target()`'s own compound condition (group/quiet-hours/platform) is checked by
        the caller, in `rigcore.notify`, before this is ever reached - unchanged from before this
        step. Only the three calls that actually talk to Telegram (`is_forum`, `can_manage_topics`,
        `create_topic`) moved into this one method."""
        if _topics.is_forum(chat_id) and _topics.can_manage_topics(chat_id):
            return _topics.create_topic(chat_id, title)
        return None

    def bubbles_clear(self, key, chat_id, keep_summary=True):
        return _stream.tools_clear(key, chat_id, keep_summary=keep_summary)

    def offer_retry(self, key, chat_id, mid):
        return _ask.retry_offered(key, chat_id, mid)

    def send_document(self, chat_id, path, *args, **kwargs):
        return send_document(chat_id, path, *args, **kwargs)

    def can_manage_topics(self, chat_id):
        return _topics.can_manage_topics(chat_id)

    def create_topic(self, chat_id, name):
        return _topics.create_topic(chat_id, name)

    def ensure_topic(self, chat_id, thread, name, **kwargs):
        return _topics.ensure_topic(chat_id, thread, name, **kwargs)

    def bind(self, chat_id, cid, **kwargs):
        return _topics.bind(chat_id, cid, **kwargs)

    def kb_retry(self):
        return _ask.kb_retry()

    def tools_apply(self, key, chat_id, thread, events, **kwargs):
        return _stream.tools_apply(key, chat_id, thread, events, **kwargs)

    def tools_forget(self, key):
        return _stream.tools_forget(key)

    def panel_answers_ask(self, cid, payload):
        return _ask.panel_answers_ask(cid, payload)


IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")

MEDIA_MAX_BYTES = 45 * 1024 * 1024          # Telegram's own ceiling for a bot upload is 50 MB


def send_document(chat_id, path, caption="", thread=None):
    """Send a file from disk as a document. Images go through send_photo instead — Telegram shows them inline."""
    try:
        size = os.path.getsize(path)
    except OSError as e:
        _common.log("send_document:", str(e)[:120])
        return False
    if size > MEDIA_MAX_BYTES:
        _notify.say2(chat_id, thread, _i18n.t("tg.transport.file_too_big", name=os.path.basename(path),
                                              size="%.1f" % (size / 1048576.0)))
        return False
    params = {"chat_id": str(chat_id), "caption": (caption or os.path.basename(path))[:900]}
    return bool(tg("sendDocument", files={"document": (os.path.basename(path), path)}, thread=thread, **params).get("ok"))


def send_file_to_chat(chat_id, path, caption="", thread=None):
    """Photo for an image, document for everything else — the difference is only how Telegram displays it."""
    if str(path).lower().endswith(IMAGE_EXT):
        params = {"chat_id": str(chat_id), "caption": (caption or os.path.basename(path))[:900]}
        got = tg("sendPhoto", files={"photo": (os.path.basename(path), path)}, thread=thread, **params)
        if got.get("ok"):
            return True
        if got.get("no_topic") or got.get("closed"):
            return False                                     # nowhere to say it: a document would be refused the same way
    return send_document(chat_id, path, caption, thread)


def send_photo(chat_id, data_b64, caption="", thread=None):
    import base64

    params = {"chat_id": str(chat_id), "caption": caption[:900]}
    return tg("sendPhoto", files={"photo": ("shot.png", base64.b64decode(data_b64))}, thread=thread, **params)


def tg_file(file_id):
    """Download a Telegram file. Returns (filename, bytes) or (None, None)."""
    d = tg("getFile", file_id=file_id)
    path = ((d.get("result") or {}).get("file_path"))
    if not path:
        return None, None
    url = "https://api.telegram.org/file/bot%s/%s" % (_config.TOKEN, path)
    try:
        r = requests.get(url, timeout=90)
        if not r.ok:
            _common.log("getFile download ->", r.status_code)
            return None, None
        return path.rsplit("/", 1)[-1], r.content
    except Exception as e:
        _common.log("getFile:", str(e)[:140])
        return None, None


_hooks.set_transport(TelegramTransport())


__all__ = ['IMAGE_EXT', 'MEDIA_MAX_BYTES', 'RISK_LINE', 'TG', 'TOOL_BLOCK', 'TOOL_MARKUP', 'TOOL_TAIL', 'TelegramTransport', '_MOVED', '_SEND_METHODS', '_TG_LOCK', '_TG_SENT', '_no_general', '_tg_pace', '_tg_post', '_topic_answer', 'clean_markup', 'md_to_html', 'md_to_html_table_fallback', 'send_document', 'send_file_to_chat', 'send_photo', 'send_rich_table', 'split_tables', 'strip_inline_md', 'tables_to_blocks', 'tg', 'tg_file']
