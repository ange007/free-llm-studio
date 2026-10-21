"""`rigcore.common.calltext` - a tool call the model wrote as prose: the signs, and whether a room ended on one. Pure rules, standard library only.

A step the agent meant as a call arrives as text (`<tool_call>`, `<function=...>`, or the history's own rendering `(tool_use) name=Bash id=... input={...}` that a
model copies when it imitates its spoiled past output), and the harness sees a message with no action: the room reads as done. That is the MODEL's fault,
never the task's. The bridge's `nudge_lost_call` asks for the call again while the room is polled; this module is the one reading of "is this text one", shared
with the dispatcher, which reads a room that ended on it as a model fault, not a bad ending the failure breaker counts (bf193345, 2026-10-21: north-mini-code
wrote `(tool_use) name=Bash ...` and the room finished with 0 commits).
"""
import re

import rigcore.common.lastevent as _lastevent

CALL_AS_TEXT = re.compile(r"</?(tool_call|function_calls|function|invoke|parameter)\b[^>]*>|<unk>|\(tool_use\)\s*name=", re.IGNORECASE)


def call_leaked(text):
    """Whether the text holds a tool call instead of a real call."""
    if not isinstance(text, str) or ("<" not in text and "(tool_use)" not in text):
        return False
    return bool(CALL_AS_TEXT.search(text))


def agent_text_of(event):
    """The text of a `MessageEvent`'s `llm_message` (its text parts joined); "" for anything else."""
    parts = ((event or {}).get("llm_message") or {}).get("content")
    if isinstance(parts, str):
        return parts
    return "\n".join(str(p.get("text") or "") for p in parts or [] if isinstance(p, dict) and p.get("type", "text") == "text")


def ended_on_call_text(events):
    """True when the room's last meaningful event (`events` newest first; state noise and hooks do not count) is an agent message holding a tool call
    written as text: the room's last word was a step that was lost. A room that moved on after it, or ended on anything else, is not."""
    last = _lastevent.last_event(events)
    if not last or str(last.get("kind") or "") != "MessageEvent" or str(last.get("source") or "") != "agent":
        return False
    return call_leaked(agent_text_of(last))


__all__ = ["CALL_AS_TEXT", "call_leaked", "ended_on_call_text", "agent_text_of"]
