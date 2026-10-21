"""`rigcore.panel.stages` - which task is an umbrella and which tasks are its stages.

An umbrella is a task the rig split into stages: its file says `blocked_on: split into stages ... do not dispatch this file
itself`, and it is never run, reviewed or merged on its own. It is judged by its stages (`states.task_state` answers `waiting`,
reason `umbrella`; this module counts the stages for it), and every page asks this one function for who belongs to whom.

A stage names its umbrella in three ways, tried in this order for each task:

    1. a stated `parent_task:` that is an open task                  (the split of 2026-10-02 and later)
    2. the umbrella's `blocked_on` names it: by id, or by a range    (`pie-js-24-s05..s14`)
    3. its id: `<umbrella prefix>-s<N>-...`, the prefix being the umbrella's own id up to a number (`pie-js-12-s2-...` is a stage
       of `pie-js-12-a-template-is-not-a-document`); an umbrella that is itself a stage (`pie-js-24-s15-...`) is never the
       umbrella of its siblings (`pie-js-24-s13-...`)

The third is what the older splits rely on: their stage files carry no `parent:`. Pure rules, no I/O.
"""
import re

from rigcore import split as _split

SPLIT_INTO = _split.SPLIT_INTO
_MARK = re.compile(r"-s\d+(?=-|$)")                   # a stage marker inside an id: `-s2`
_RANGE = re.compile(r"([a-z0-9][a-z0-9\-]*?)-s(\d+)\.\.s(\d+)")
_WORD = re.compile(r"[a-z0-9][a-z0-9\-]+")


def is_umbrella(blocked_on):
    """True when the task's `blocked_on:` says it was split into stages."""
    return str(blocked_on or "").strip().startswith(SPLIT_INTO)


def _named(umbrella, ids):
    """The ids among `ids` that the umbrella's `blocked_on` names, singly or as a range of stage numbers."""
    text = str(umbrella.get("blocked_on") or "")
    out = {word for word in _WORD.findall(text) if word in ids and word != umbrella.get("id")}
    for prefix, low, high in _RANGE.findall(text):
        for other in ids:
            hit = re.match(r"^%s-s(\d+)(?=-|$)" % re.escape(prefix), other)
            if hit and int(low) <= int(hit.group(1)) <= int(high):
                out.add(other)
    return out


def _by_id(task, umbrellas):
    """The umbrella whose prefix this stage's id carries, the longest prefix first; None when none does."""
    for hit in reversed(list(_MARK.finditer(task))):
        prefix = task[:hit.start()]
        for umbrella in umbrellas:
            if umbrella == task:
                continue
            if umbrella == prefix or (umbrella.startswith(prefix + "-") and not _MARK.match("-" + umbrella[len(prefix) + 1:])):
                return umbrella
    return None


def carriers(rows):
    """`{stage-0 id: [ids of the open rows whose `carried_from:` names it]}`: the later stages a stage 0's red test is carried to. Such a
    stage 0 is never merged on its own (`merge.policy.merge_verdict`); it reaches the base with the stage that carries it."""
    out = {}
    for row in rows:
        zero = str(row.get("carried_from") or "").strip()
        if zero and row.get("id"):
            out.setdefault(zero, []).append(row["id"])
    return out


def parents(rows, extra=()):
    """`{task id: umbrella id}` for the open `rows` of one project and for `extra` ids (closed tasks: the stages already
    merged). Only an open umbrella is a parent: a stage whose umbrella is closed stands alone."""
    rows = [r for r in rows if r.get("id")]
    ids = {r["id"] for r in rows}
    universe = ids | set(extra)
    umbrellas = [r for r in rows if is_umbrella(r.get("blocked_on"))]
    named = {}
    for umbrella in umbrellas:
        for stage in _named(umbrella, universe):
            named.setdefault(stage, umbrella["id"])
    out = {}
    for task in universe:
        row = next((r for r in rows if r["id"] == task), {})
        stated = str(row.get("parent_task") or "")
        if stated and stated in ids and stated != task:
            out[task] = stated
        elif task in named:
            out[task] = named[task]
        else:
            found = _by_id(task, sorted(r["id"] for r in umbrellas))
            if found:
                out[task] = found
    return out


def children(parent_of):
    """`{umbrella id: [stage ids]}` from `parents()`."""
    out = {}
    for stage, umbrella in sorted(parent_of.items()):
        out.setdefault(umbrella, []).append(stage)
    return out


LABELS_SHOWN = 8


def label(task):
    """The stage's own number in its id, `s3` for `<umbrella>-s3-<title>`; the id itself when it carries no stage marker."""
    hits = _MARK.findall(str(task or ""))
    return hits[-1][1:] if hits else str(task or "")


def labels(tasks):
    """The stages' numbers in order, `s1, s2, s3` (the first `LABELS_SHOWN`, then `…`): how an umbrella says which stages it waits for."""
    ordered = sorted(tasks, key=lambda t: [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", label(t))])
    return ", ".join(label(t) for t in ordered[:LABELS_SHOWN]) + (", …" if len(ordered) > LABELS_SHOWN else "")


def progress(stage_states):
    """The umbrella's reason vars from its open stages' states: how many are open, how many the rig gave up on, the first of
    those. `stage_states` is `{stage id: state}`; the reason code is `umbrella_stuck` when a stage is given up, else `umbrella`."""
    stuck = sorted(k for k, v in stage_states.items() if v == "gaveup")
    code = "umbrella_stuck" if stuck else "umbrella"
    return code, {"n": len(stage_states), "stuck": len(stuck), "first": stuck[0] if stuck else ""}
