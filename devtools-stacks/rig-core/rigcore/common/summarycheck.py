"""`rigcore.common.summarycheck` - did the condenser's summary keep what the room cannot rebuild from the disk?

rig-canvas-2026-10-04-the-weakest-model-decides-what-the-room-remembers: a condensation replaces the room's history
with a summary written by a model. Four things must come through it unchanged: the task id, the DONE WHEN check, the
task branch and the open plan items. A summary that restated the task in its own words once sent a room after a
different job. Stdlib only, so the bridge (`supervise.nudges.goal_after_condense`) and the offline comparison
(`rig/condense-summary-eval.py`) judge a summary by the same rules.
"""
import math
import re

_TASK_ID = re.compile(r"\bTASK\s+([A-Za-z0-9][A-Za-z0-9._-]*)\s*:")
# DONE WHEN runs to the next field of the task block or to the rule sentences the brief appends after the calls. A call line is indented and
# starts with the call's lower-case name (`  run_unit_spec(`); a rule line is indented and starts with a capital (`  Run these exact calls`,
# `  Copy acceptance_quote`, a stage-0 or measuring rule): matched by that shape, so a reworded rule (b906fc09, 2026-11-20, "Run them yourself" ->
# "Run these exact calls yourself") does not pull the rules into the check.
_DONE_END = re.compile(r"\n\s*\n|\bFILES:|\bPlan file:|\bTask branch:|\bRun (?:them|it) yourself|\bNothing else counts|\n## |\n[ \t]+[A-Z]")
_CALL = re.compile(r"\b([a-z][a-z0-9_]*)\(((?:[^()]|\([^()]*\))*)\)")
_ARG = re.compile(r'(\w+)="([^"]*)"')
_TICKED = re.compile(r"`([^`]{3,200})`")
_GENERIC_ARGS = frozenset({"app", "worktree"})
_ITEM_SHARE = 0.6                                  # the share of an item's words that must survive for the item to count as kept
MAX_ITEMS = 12


def block_facts(block, branch="", open_items=()):
    """What a good summary must contain, read from the room's task block (`prompts.task_block`), its branch and its
    open plan items. Every key is empty when the room has no such fact (a chat task has no id and no DONE WHEN)."""
    block = str(block or "")
    found = _TASK_ID.search(block)
    head = block.strip().split("\n", 1)[0] if found else ""
    done = block.find("DONE WHEN:")
    check = ""
    if done >= 0:
        rest = block[done:]
        end = _DONE_END.search(rest, len("DONE WHEN:"))
        check = (rest[:end.start()] if end else rest[:600]).strip()
    items = [" ".join(str(i).split()) for i in (open_items or ()) if str(i).strip()]
    return {"task": found.group(1) if found else "", "task_line": head, "check": check,
            "anchors": _check_anchors(check), "branch": str(branch or "").strip(), "items": items[:MAX_ITEMS]}


def _check_anchors(check):
    """The strings of a DONE WHEN that identify it: a call's own arguments (not the app and the tree, which every call
    shares), else the call's name; a backticked command. The first three, in order."""
    out = []
    for name, args in _CALL.findall(check):
        own = [v for k, v in _ARG.findall(args) if k not in _GENERIC_ARGS and v]
        out.extend(own or [name])
    out.extend(_TICKED.findall(check))
    return list(dict.fromkeys(out))[:3]


def _item_words(text):
    return set(re.findall(r"[a-z0-9_]{4,}", str(text).lower()))


def _item_kept(item, summary_words):
    want = _item_words(item)
    return not want or len(want & summary_words) >= math.ceil(_ITEM_SHARE * len(want))


def _anchor_kept(anchor, summary):
    """Verbatim, except that a path may lose its directories: the file name still finds it."""
    return anchor in summary or ("/" in anchor and anchor.rsplit("/", 1)[-1] in summary)


def lost(summary, facts):
    """What the summary dropped: {kind: [the facts, as the record has them]} for kind in task, check, branch, items.
    Only the kinds that are missing are present; {} is a summary that kept everything the room has on record."""
    summary = str(summary or "")
    facts = facts or {}
    gone = {}
    if facts.get("task") and facts["task"] not in summary:
        gone["task"] = [facts.get("task_line") or facts["task"]]
    if facts.get("anchors") and not all(_anchor_kept(a, summary) for a in facts["anchors"]):
        gone["check"] = [facts["check"]]
    if facts.get("branch") and facts["branch"] not in summary:
        gone["branch"] = [facts["branch"]]
    words = _item_words(summary)
    items = [i for i in facts.get("items") or [] if not _item_kept(i, words)]
    if items:
        gone["items"] = items
    return gone


def tracker_items(evs):
    """The titles of the room's own task-tracker plan that are not done yet, from the last `task_tracker` plan call in `evs`."""
    for event in reversed(evs or []):
        if str(event.get("kind")) != "ActionEvent" or event.get("tool_name") != "task_tracker":
            continue
        action = event.get("action") or {}
        tasks = action.get("task_list") if isinstance(action, dict) else None
        if tasks:
            return [str(t.get("title") or "").strip() for t in tasks
                    if isinstance(t, dict) and str(t.get("status") or "") != "done" and str(t.get("title") or "").strip()]
    return []


def open_lines(text):
    """The unchecked `- [ ]` items of a plan file's text, without the box."""
    return [m.group(1).strip() for m in re.finditer(r"^\s*- \[ \]\s*(.+)$", str(text or ""), re.M)]


def restore_text(gone):
    """The lines that give back what a summary dropped, in the order the task block has them; "" when nothing is missing."""
    lines = []
    for kind, label in (("task", "TASK"), ("check", ""), ("branch", "Task branch"), ("items", "Open plan items")):
        values = gone.get(kind)
        if not values:
            continue
        if kind == "items":
            lines.append("%s:\n%s" % (label, "\n".join("- [ ] " + v for v in values)))
        else:
            lines.append(("%s: %s" % (label, values[0])) if label else values[0])
    return "\n".join(lines)


_LABELS = {"task": "the task id", "check": "the DONE WHEN check", "branch": "the task branch", "items": "open plan items"}


def lost_names(gone):
    """`the task id and the task branch` - what is missing, in words for the message."""
    names = [_LABELS[k] for k in ("task", "check", "branch", "items") if k in gone]
    return ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else "".join(names)
