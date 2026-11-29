"""`rigcore.panel.taskfile` - what the panel changes in a task file, and how it lands.

The task page (docs/research/panel-redesign-2026-10-04/design.md, 1.3 and the Review slice) lets the owner settle what
only a person can: change an assumption the scout chose, record a decision, send a task back, run a task whole instead
of split. Each is a small edit to the file's text, and each lands the way the scout's own writes do: one commit on the
project's working branch, through a commit built with a scratch index and `merge --ff-only` (`rigcore.split.commit_files`) - the owner's
checkout is never written by hand, and a file with uncommitted edits is refused by name. A project cut over to the task store
(design 2026-10-23, C1/W1) commits it in `rigcore.common.taskstore` instead: one store commit, the base branch untouched, the
blob the file was read at as the expected one.

The text edits are pure (`text -> text`, or `None` with a reason); `edit` reads the file and commits the result.
"""
import io
import os
import time

import rigcore.common.ladder as _ladder
import rigcore.common.taskfile as _taskfile
import rigcore.common.taskstore as _taskstore
from rigcore import split as _split

SPLIT_BY_PERSON = "wants a split by a person"      # the `blocked_on:` rigcore.split writes when it cannot plan the split
MAX_NOTE = 4000
MAX_ASSUMPTION = 300


def set_assumption(text, index, new):
    """`(text, "")` with the `index`-th assumption replaced by `new`; `(None, why)` when it cannot be."""
    new = " ".join(str(new or "").split())[:MAX_ASSUMPTION]
    if not new:
        return None, "the assumption is empty"
    items = _taskfile.parse(text)[0].get("assumptions")
    if not isinstance(items, list) or not items:
        return None, "the task has no assumptions"
    if not 0 <= int(index) < len(items):
        return None, "no such assumption"
    items[int(index)] = new
    return _taskfile.set_fields(text, {"assumptions": items}), ""


def clear_split_mark(text):
    """`(text, "")` without a `blocked_on: wants a split by a person ...` line; `(None, why)` when the file carries no
    such mark - another `blocked_on` is somebody else's reason and is never removed here."""
    if _taskfile.split(text)[0] is None:
        return None, "the task has no front matter"
    if str(_taskfile.parse(text)[0].get("blocked_on") or "").startswith(SPLIT_BY_PERSON):
        return _taskfile.set_fields(text, {"blocked_on": None}), ""
    return None, "the task is not waiting for a split by a person"


def mark_whole(text, at):
    """`(text, "")` with the person-mark gone AND `run_whole: <at> by owner` written, so the splitter never marks it again;
    `(None, why)` when the file carries no person-mark (the same refusal as `clear_split_mark`)."""
    new, why = clear_split_mark(text)
    if new is None:
        return None, why
    return _taskfile.set_fields(new, {_split.RUN_WHOLE: "%s by owner" % at}), ""


def unmark_whole(text):
    """`(text, "")` without the person-mark and without `run_whole:` - the owner asks for a split after all;
    `(None, why)` when there was neither."""
    meta = _taskfile.parse(text)[0]
    new, _why = clear_split_mark(text)
    if new is None and not meta.get(_split.RUN_WHOLE):
        return None, "the task has neither a split mark nor a run_whole decision"
    return _taskfile.set_fields(new if new is not None else text, {_split.RUN_WHOLE: None}), ""


def add_note(text, note, date, reopen=False):
    """`(text, "")` with the owner's note appended as its own section. `reopen` also adds an open box carrying the
    note's first line, so a task whose boxes were all ticked is open again."""
    note = str(note or "").strip()[:MAX_NOTE]
    if not note:
        return None, "the note is empty"
    section = "\n\n## Owner's note (%s)\n\n%s\n" % (date, note)
    if reopen:
        section += "\n- [ ] %s\n" % " ".join(note.split("\n")[0].split())[:160]
    return text.rstrip("\n") + section, ""


def edit(root, project, how, task, scratch_base, date="", **args):
    """Change `docs/TASKS/<task>.md` under `root` and commit it. `how`: `assume` (`index`, `text`), `whole`, `clear` (writes `cleared_on:` with `date`: the owner's lever for a park or the
    per-day cap, used once - `editsig.cleared_used`), `note` (`text`, `reopen`). Returns `(sha, "")` or `("", why)`; nothing is written when the edit is refused."""
    rel = "docs/TASKS/%s.md" % task
    store = _taskfile.cut_over(root)
    if store:
        blob, found = _taskstore.store_read(root, rel)
        text = found or ""
    else:
        blob, text = "", _taskfile.read_task(os.path.join(root, *rel.split("/")), 10 ** 8)[1]
    if not text:
        return "", "no such open task file"
    if how == "assume":
        new, why = set_assumption(text, args.get("index", -1), args.get("text"))
        message = "task: %s assumption %s changed by the owner" % (task, args.get("index"))
    elif how == "whole":
        new, why = mark_whole(text, args.get("at") or time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()))
        message = "task: %s to be run whole, the owner's decision" % task
    elif how == "unmark":
        new, why = unmark_whole(text)
        message = "task: %s to be split again, the owner's decision" % task
    elif how == "clear":
        new = _taskfile.set_fields(text, {"cleared_on": date})
        why = "" if new is not None else "the task has no front matter"
        message = "task: %s cleared by the owner (cleared_on %s)" % (task, date)
    elif how == "note":
        new, why = add_note(text, args.get("text"), date, bool(args.get("reopen")))
        message = "task: %s %s" % (task, "sent back by the owner" if args.get("reopen") else "decision recorded")
    else:
        return "", "unknown edit"
    if new is None:
        return "", why
    if store:                                                # the store is the one writer for a cut-over project (design C1/W1)
        return _taskstore.commit_copy(root, {rel: (blob or _taskstore.NEW, new)}, message, project=project)
    return _split.commit_files(root, scratch_base, "owner-%s-%s" % (how, task), {rel: new}, message)


def resplit(root, project, task, complete, scratch_base, date=""):
    """The owner asks for the split again: the person-mark goes (when there is one), then `rigcore.split.run_split`
    plans it afresh, forced. Returns run_split's answer (`status`, `why`, `stages`). A stage is split only when its ladder ended (its rooms
    burned), so its split is that ladder's next rung (`ended`): a one-stage plan becomes its next brief, not the burned one again."""
    mark, _why = edit(root, project, "unmark", task, scratch_base, date)
    out = _split.run_split(root, project, task, complete, scratch_base, write=True, force=True, role="panel", date=date,
                           ended=_ladder.is_stage(task))
    out["cleared"] = bool(mark)
    return out
