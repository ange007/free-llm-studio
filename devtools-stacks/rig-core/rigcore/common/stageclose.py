"""`rigcore.common.stageclose` - which open parent tasks are finished because every one of their stages is in `done/`.

A split parent (`blocked_on: split into <stage ids>`) is never run on its own, so when its last stage merges nothing
else closes it. The stages of a parent are the ids its `split into` line names (singly or as a range
`<prefix>-s05..s14`) and every task, open or done, whose `parent:` names it. A parent closes when it has at least one
stage and each of them is under `done/`; the rule then repeats upward, so a parent that is itself a stage closes its own
parent in the same pass. Reading only: the callers (`review-server`'s `move_task_file_committed`, the merge shell fragment
in `rigcore.merge.finish`, the sweep) do the moving, each through its one commit path.

The rule works on `({open id: front matter}, {done id: front matter})`. `scan_tasks` reads that from a tasks directory;
`task_facts_script` and `read_task_facts` do the same through a shell, for the bridge, which sees a project only through the sandbox.
"""
import os
import re

import rigcore.common.taskfile as _taskfile

STAGES_DONE_NOTE = "Closed: all its stages merged (%s)."
_SPLIT = "split into"
_RANGE = re.compile(r"([a-z0-9][a-z0-9\-]*?)-s(\d+)\.\.s(\d+)")
_WORD = re.compile(r"[a-z0-9][a-z0-9\-]+")
_MARK = "@@@ "


def scan_tasks(tasks_dir):
    """`({open id: meta}, {done id: meta})` of the task files directly in `tasks_dir` and in its `done/`."""
    tasks_dir = str(tasks_dir).rstrip("/")
    out = []
    for where in (tasks_dir, tasks_dir + "/done"):
        found = {}
        try:
            names = sorted(name[:-3] for name in os.listdir(where) if name.endswith(".md"))
        except OSError:
            names = []
        for name in names:
            meta, _text = _taskfile.read_flat("%s/%s.md" % (where, name))
            found[name] = meta or {}
        out.append(found)
    return out[0], out[1]


def task_facts_script():
    """A shell fragment, run in a project's root, that prints every task file's front matter after a `@@@ <path>` line."""
    return ('for f in docs/TASKS/*.md docs/TASKS/done/*.md; do [ -f "$f" ] || continue; echo "%s$f"; '
            "awk 'NR==1&&$0!=\"---\"{exit} NR>1&&$0==\"---\"{exit} NR>1{print}' \"$f\"; done" % _MARK)


def read_task_facts(text):
    """`({open id: meta}, {done id: meta})` from what `task_facts_script` printed."""
    heads, current = {}, None
    for line in str(text or "").splitlines():
        if line.startswith(_MARK):
            current = line[len(_MARK):].strip()
            heads[current] = []
        elif current is not None:
            heads[current].append(line)
    open_tasks, done_tasks = {}, {}
    for path, rows in heads.items():
        parts = path.split("/")
        if len(parts) < 3 or not parts[-1].endswith(".md"):
            continue
        meta = _taskfile.flat(_taskfile.parse_head("\n".join(rows)))
        (done_tasks if "done" in parts[:-1] else open_tasks)[parts[-1][:-3]] = meta
    return open_tasks, done_tasks


def _split_named(blocked_on, own, ids):
    """The ids among `ids` a `split into ...` line names, singly or as a range of stage numbers."""
    text = str(blocked_on or "")
    if not text.strip().startswith(_SPLIT):
        return set()
    named = {word for word in _WORD.findall(text) if word in ids and word != own}
    for prefix, low, high in _RANGE.findall(text):
        for other in ids:
            hit = re.match(r"^%s-s(\d+)(?=-|$)" % re.escape(prefix), other)
            if hit and int(low) <= int(hit.group(1)) <= int(high) and other != own:
                named.add(other)
    return named


def finished_in(open_tasks, done_tasks, closing=None):
    """`[(parent id, [stage ids])]`: the open parents whose stages are all done, a parent listed after the stages it closes through.

    With `closing` (ids being moved to `done/` right now, not yet moved; their open stages go with them) only the parents
    reached upward from them are listed - the one a closing task completes, then its parent, and so on. Without it every
    finished parent is listed (the sweep)."""
    ids = set(open_tasks) | set(done_tasks)
    stages = {}
    for task, meta in list(open_tasks.items()) + [(k, v) for k, v in done_tasks.items() if k not in open_tasks]:
        parent = str(meta.get("parent") or "").strip().strip("\"'")
        if parent and parent != task:
            stages.setdefault(parent, set()).add(task)
    for task, meta in open_tasks.items():
        found = _split_named(meta.get("blocked_on"), task, ids)
        if found:
            stages.setdefault(task, set()).update(found)
    virtual = set(closing or ())
    queue = list(virtual)
    while queue:                                                 # a closing task takes its open stages with it
        head = queue.pop()
        for stage in stages.get(head, ()):
            if stage in open_tasks and stage not in virtual and str(open_tasks[stage].get("parent") or "").strip().strip("\"'") == head:
                virtual.add(stage)
                queue.append(stage)
    done_ids = set(done_tasks) | virtual
    touched = set(virtual) if closing is not None else None
    out, again = [], True
    while again:
        again = False
        for parent in sorted(open_tasks):
            mine = stages.get(parent)
            if parent in done_ids or not mine or not mine <= done_ids:
                continue
            if touched is not None and not (mine & touched):
                continue
            out.append((parent, sorted(mine)))
            done_ids.add(parent)
            if touched is not None:
                touched.add(parent)
            again = True
    return out


def finished_parents(tasks_dir, closing=None):
    """`finished_in` over a tasks directory."""
    open_tasks, done_tasks = scan_tasks(tasks_dir)
    return finished_in(open_tasks, done_tasks, closing)


def with_stages_note(text, stage_ids):
    """`text` with the one-line note that all its stages merged appended; unchanged when a note of that kind is already there."""
    base = text or ""
    if STAGES_DONE_NOTE.split("(")[0] in base:
        return base
    return base + ("" if base.endswith(chr(10)) else chr(10)) + chr(10) + STAGES_DONE_NOTE % ", ".join(stage_ids) + chr(10)


__all__ = ["STAGES_DONE_NOTE", "task_facts_script", "finished_in", "finished_parents", "read_task_facts", "scan_tasks", "with_stages_note"]
