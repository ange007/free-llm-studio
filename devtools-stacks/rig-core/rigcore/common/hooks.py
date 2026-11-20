"""`rigcore.common.hooks` - the late-bound hooks that keep the module graph acyclic (design section
3.2, docs/research/2026-09-29-rig-core-module-design.md). A lower-level module never imports a
higher-level one directly; it calls a hook here instead, and the higher module registers its real
function at import time. Registering nothing is safe - a hook with no registration is a no-op, which
is what every test that imports a leaf module in isolation gets.

`on_conversation_gone`: the one non-Telegram upward edge the design's own measurement found
(`canvas.fetch_events -> room.conversation_gone`, section 3.2's "1 is..." bullet). `rigcore.canvas`
calls it when the canvas app server says a conversation no longer exists. `rigcore.room` registers
the real function at import once it moves (step 10); until then, `bridge.py` itself registers its own
`conversation_gone` (still defined there), so behaviour is unchanged - see bridge.py's own comment
next to the registration call.

`set_transport`/`get_transport()` (step 09): the same shape, for the 31 upward edges into Telegram
the design's section 3.2 names. Named `get_transport` rather than the bare `transport` the design's
own text uses, because `rigcore.notify` needs that exact name for its own callers
(`test_every_name_defined_once_across_bridge_and_rigcore` refuses two rigcore modules defining the
same name) - `notify.transport()` is what section 3.2 means; this is its plumbing. `bridge.py`
registers its `TelegramTransport` once, at import time, next to its `set_on_conversation_gone`
registration. `rigcore.notify` (L3) calls `get_transport()` for its own 14 edges; `rigcore.canvas`
(L1) calls it directly for the one it already reached through bridge.py's own globals before notify
existed to own it -
canvas may not import notify (L3 is not a level L1 may import, design section 3.2), so the safe
default below has to live here, at L0, rather than in notify's own `NullTransport` (which still
exists, for the *shape* of the interface - see notify.py - but is never what a caller actually
reaches through this function). Unlike `on_conversation_gone`'s bare `None`, a transport call is
never optional to skip, so `get_transport()` here never returns `None` itself - `_NullTransport`
(below) answers every method with the same "nothing sent, recorded instead" shape `NullTransport`
documents in full.
"""

_on_conversation_gone = None
_transport = None


def set_transport(t):
    """Called once, by whichever module owns the chat surface - bridge.py today. Safe to call again
    (a test re-registering its own stub, or a rare runtime re-pairing)."""
    global _transport
    _transport = t


class _NullTransport:
    """The default before anything registers a real transport - every method a safe, side-effect-
    free stand-in (never a network call, never a raised exception), so a caller reaches the same
    shape of answer whether or not a transport has been registered yet. `rigcore.notify`'s own
    `NullTransport` is the documented, full version of this same shape (it also records to the notice
    feed via `tg_off_record`, which lives in `notify` and cannot be reached from here, L0) - this one
    exists only so `rigcore.canvas` (L1, may not import `notify`) has something safe to call too."""

    def api(self, method, **params):
        return {"ok": False, "description": "no transport registered"}

    def send(self, chat_id, text, quiet=False, thread=None):
        return self.api("sendMessage", chat_id=chat_id, text=text)

    def format(self, md):
        return md

    def clean_markup(self, text):
        return text

    def split_tables(self, text):
        return [("text", text)]

    def send_rich_table(self, chat_id, rows, thread=None):
        return False

    def md_to_html_table_fallback(self, rows):
        return "\n".join(" | ".join(str(c) for c in row) for row in rows)

    def revive_topic(self, chat_id, thread):
        return None

    def room_topic(self, chat_id, title):
        return None

    def bubbles_clear(self, key, chat_id, keep_summary=True):
        return None

    def offer_retry(self, key, chat_id, mid):
        return None

    def send_document(self, chat_id, path, *args, **kwargs):
        return None

    def can_manage_topics(self, chat_id):
        return False

    def create_topic(self, chat_id, name):
        return None

    def ensure_topic(self, chat_id, thread, name, complain=True):
        return None

    def bind(self, chat_id, cid, last_ts=None, thread=None, named=False):
        return None

    def kb_retry(self):
        return {"inline_keyboard": []}

    def tools_apply(self, key, chat_id, thread, events, **kwargs):
        return 0

    def tools_forget(self, key):
        return None

    def panel_answers_ask(self, cid, payload):
        return "refused", "no chat surface is registered"


_NULL_TRANSPORT = _NullTransport()


def get_transport():
    """The registered transport, or a safe no-op default (`_NullTransport` above) when nothing has
    registered one yet - never `None`, so every caller (`rigcore.canvas` included, which cannot reach
    `rigcore.notify`'s own richer `NullTransport`) can call a method on the result unconditionally."""
    return _transport if _transport is not None else _NULL_TRANSPORT


def set_on_conversation_gone(fn):
    """Called once, by whichever module currently owns `conversation_gone` - bridge.py today,
    `rigcore.room` from step 10. Safe to call again (a test re-registering its own stub)."""
    global _on_conversation_gone
    _on_conversation_gone = fn


def on_conversation_gone(cid):
    """No-op until something registers - never raises, so a leaf-module test that never wires up
    the hook still exercises `canvas.fetch_events`'s 404 path cleanly."""
    if _on_conversation_gone is not None:
        return _on_conversation_gone(cid)
    return None


_clean_round = None


def set_clean_round(fn):
    """`rigcore.handover` registers its `clean_round` at import (s4: `review.fixround` is one level
    below `handover` and reaches it only through this hook)."""
    global _clean_round
    _clean_round = fn


def request_clean_round(parent, note, switched, lane):
    """The heir's id when the round was moved to a fresh room, None when it stays in this one - also None
    when nothing is registered or the call raises: a clean round never blocks the fix round."""
    if _clean_round is None:
        return None
    try:
        return _clean_round(parent, note, switched, lane)
    except Exception:                                            # noqa: BLE001
        return None


_task_done = None


def set_task_done(fn):
    """`rigcore.git` registers `task_done_why` at import: `rigcore.admission` (the one start/resume gate, a lower level)
    asks "is this task already done on the base branch" through `task_done_why` below."""
    global _task_done
    _task_done = fn


def task_done_why(projects, task, branch="", root=""):
    """"" when a room may work `task` in `projects`, else the sentence saying the task is already done on the base
    branch (`common.taskdone`). "" too when nothing is registered or the probe raises: this never stops a start by
    failing. `root`: the projects root on this host, for a caller that has the repositories (the panel, the dispatcher)
    rather than the canvas shell."""
    if _task_done is None:
        return ""
    try:
        return str((_task_done(projects, task, branch, root) if root else _task_done(projects, task, branch)) or "")
    except Exception:                                            # noqa: BLE001
        return ""


_room_gate = None


def set_room_gate(fn):
    """`rigcore.gate.tree` registers its `room_may_run` at import: `rigcore.admission` (the one resume gate, a lower level) asks
    "may this room work at all - is its card open and its tree there" through `room_gate` below."""
    global _room_gate
    _room_gate = fn


def room_gate(cid, row=None, tags=None, operator=False):
    """(ok, why). (True, "") when nothing is registered or the check raises: a gate that cannot read refuses nothing - the
    watchers (`gate.tree.fail_closed`) stop a room that runs without its tree anyway."""
    if _room_gate is None:
        return True, ""
    try:
        ok, why = _room_gate(cid, row, tags, operator=operator)
        return bool(ok), str(why or "")
    except Exception:                                            # noqa: BLE001
        return True, ""


_before_resume = None


def set_before_resume(fn):
    """`rigcore.gate.refresh` registers its `before_round` at import: `rigcore.room.resume_or_push` (a lower level) brings the base into a
    stale branch before it wakes the room, through `before_resume` below."""
    global _before_resume
    _before_resume = fn


def before_resume(cid, row=None):
    """The state the registered step reached ("" when it tried nothing). "" too when nothing is registered or it raises: a resume never
    depends on it."""
    if _before_resume is None:
        return ""
    try:
        return str(_before_resume(cid, row) or "")
    except Exception:                                            # noqa: BLE001
        return ""


_task_file_reader = None


def set_task_file_reader(fn):
    """A process that has no projects tree of its own (the bridge's container: `/workspace` is the canvas's) registers how it reads a task
    file elsewhere (`admission.task_file_remote`, through the canvas shell): `parked.cut_state` asks `task_file_read` below when the tree is not on
    this host. Registered by the bridge's `loop.main`, never at import, so a test or a host process reads its own tree as before."""
    global _task_file_reader
    _task_file_reader = fn


def has_task_file_reader():
    """True when this process registered a reader of task files kept elsewhere: it has no projects tree of its own."""
    return _task_file_reader is not None


def task_file_read(project, task):
    """`(text, has_stages)` of `<project>/docs/TASKS/<task>.md` read where the tree is (`text` None: no such file), or None when nothing is
    registered or the read failed - unknown, never "no file"."""
    if _task_file_reader is None:
        return None
    try:
        got = _task_file_reader(project, task)
    except Exception:                                            # noqa: BLE001
        return None
    return got if isinstance(got, tuple) and len(got) == 2 else None


_task_sig_reader = None


def set_task_sig_reader(fn):
    """The same process registers how it hashes a task file elsewhere (`admission.task_sig_remote`): `parked.task_sig` asks `task_sig_read` when the tree is
    not on this host, so a park tied to the file's version (`parked.FILE_KINDS`) is judged by the bridge exactly as the dispatcher judges it."""
    global _task_sig_reader
    _task_sig_reader = fn


def task_sig_read(project, task):
    """`parked.task_sig` of the file read where the tree is; "" when nothing is registered, the file is not there or the read failed."""
    if _task_sig_reader is None:
        return ""
    try:
        return str(_task_sig_reader(project, task) or "")
    except Exception:                                            # noqa: BLE001
        return ""


_assessment_knobs = None
_assessment_say = None


def set_assessment_host(knobs, say_line):
    """The dispatcher registers what `rigcore.assessment` (a lower level) needs of it: its knobs module (`ASSESS_MODE`, `ASSESS_RETRY_H`,
    `ASSESS_KEEP`, read at call time) and its `say_line` callable. Nothing registered -> the assessment is off and says nothing."""
    global _assessment_knobs, _assessment_say
    _assessment_knobs = knobs
    _assessment_say = say_line


def assessment_knob(name, default):
    """One of the dispatcher's assessment knobs, or `default` when the dispatcher has registered none."""
    return getattr(_assessment_knobs, name, default) if _assessment_knobs is not None else default


def assessment_say(text):
    """Say a line through the dispatcher's `say_line`; a no-op when none is registered or it fails (evidence only)."""
    if _assessment_say is None:
        return
    try:
        _assessment_say(text)
    except Exception:                                            # noqa: BLE001
        pass


_card_sender = None


def set_card_sender(fn):
    """`rigcore.cards` registers its `send_card` at import: `lanes.ask_paid_consent` (a lower level) puts the owner's yes/no question on a card through
    `request_card` below."""
    global _card_sender
    _card_sender = fn


def request_card(*args, **kwargs):
    """What the registered sender answers. Raises when nothing is registered (a caller that cannot send says so and does not pretend it asked)."""
    if _card_sender is None:
        raise RuntimeError("no card sender registered")
    return _card_sender(*args, **kwargs)


__all__ = ["set_assessment_host", "assessment_knob", "assessment_say", "set_task_sig_reader", "task_sig_read", "set_on_conversation_gone", "on_conversation_gone", "set_transport", "get_transport",
           "set_clean_round", "request_clean_round", "set_task_done", "task_done_why", "set_room_gate", "room_gate",
           "set_before_resume", "before_resume", "set_card_sender", "request_card", "set_task_file_reader", "has_task_file_reader", "task_file_read"]
