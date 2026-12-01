"""`rigcore.common.taskfile` - the one entry (write) and one exit (read) of a task file, `<project>/docs/TASKS/**.md`.

A task file is hand-written YAML front matter plus a markdown body. Every reader and writer in the rig goes through
this module: `parse`/`read_task` give the front matter as a dict (a scalar is a string, a list is a list of strings),
`render_task`/`lines`/`set_fields` write it back with the quoting a YAML reader needs, `write_task` puts a file on disk, and the
enums a task may carry (`SEVERITIES`, `STATUSES`, `SOURCE_RANK`) are data here and nowhere else.

The parser is tolerant on purpose: a hand-written file with a `check:` command that holds `: ` is still a file the
dispatcher can read, where a strict YAML load would drop the whole front matter. It is stdlib-only, so the bridge's
container (no PyYAML) and the sandbox hooks read the same way the host does.
"""
import hashlib
import io
import json
import os
import re
import subprocess

import rigcore.common.filestore as _fs

# Most urgent first; the index is the rank the dispatcher sorts by. One list for the panel's add-task form, the
# dispatcher and the MCP listing - a severity one accepts and another refuses is a task that can never run.
SEVERITIES = ("critical", "major", "moderate", "minor")
SEVERITY_ALIAS = {"blocker": "critical", "urgent": "critical", "high": "major", "important": "major",
                  "medium": "moderate", "normal": "moderate", "low": "minor", "info": "minor"}
STATUSES = ("proposed", "done", "rejected", "superseded")
# Which source of a task tends to carry a checkable acceptance criterion, best first (a ranking, not a whitelist).
SOURCE_RANK = {"measurement": 0, "rig-scan": 1, "owner-report": 1, "analysis": 2, "owner-request": 3, "product": 4}


# How a task file says it wants a person rather than an agent (Ukrainian and English: the corpus is both). Calibrated against every
# open task file on the rig, 2026-09-21. THE one rule: the dispatcher (`rig-autodispatch.judge_task`) and the panel (the inbox's
# `dispatch` offer, the dispatch endpoint) both ask `person_hold`. The Ukrainian words are written as escapes.
WANTS_A_PERSON = re.compile(
    r"(?iu)(\u0440\u0456\u0448\u0435\u043d\u043d\u044f\s+\u0432\u043b\u0430\u0441\u043d\u0438\u043a|\u0432\u043b\u0430\u0441\u043d\u0438\u043a\w*\s+(?:\u0432\u0438\u0440\u0456\u0448\u0443|\u043c\u0430\u0454\s+\u0432\u0438\u0440\u0456\u0448\u0438\u0442\u0438)|\u043f\u043e\u0442\u0440\w+\s+\u0440\u0456\u0448\u0435\u043d\u043d\u044f"
    r"|decision\s+recorded|a\s+decision\s+(?:recorded|here|from)|owner'?s?\s+decision"
    r"|needs?\s+the\s+owner|owner\s+must\s+decide)")


def person_hold(fields, text=""):
    """The sentence when the task's acceptance or title asks for a decision (the owner's call, not a room's), else "".
    `fields` is the flat front matter, `text` the whole file (its first `# ` line is the title)."""
    title = (re.search(r"^#\s+(.+)$", text or "", re.M) or [None, ""])[1] if "#" in (text or "") else ""
    for where, what in (("acceptance", (fields or {}).get("acceptance")), ("title", title)):
        if WANTS_A_PERSON.search(what or ""):
            return ("its %s asks for a decision, not a change - that is the owner's call, not a room's" % where)
    return ""


def severity(value):
    """The canonical severity a task's `severity:` names (an alias maps onto it), or "" when it names none."""
    word = str(value or "").split("#")[0].strip().strip("\"'").lower()
    word = SEVERITY_ALIAS.get(word, word)
    return word if word in SEVERITIES else ""


def severity_rank(value, unknown=len(SEVERITIES)):
    """0 for the most urgent; `unknown` for a severity this does not know."""
    word = severity(value)
    return SEVERITIES.index(word) if word else unknown


# --------------------------------------------------------------------------------------------------- reading


_KEY = re.compile(r"^([A-Za-z_][\w-]*):(?:\s+(.*))?$")
_BLOCK = re.compile(r"^[>|][-+]?\d*$")
_DOUBLE = re.compile(r'^"((?:[^"\\]|\\.)*)"\s*(?:#.*)?$')
_SINGLE = re.compile(r"^'((?:[^']|'')*)'\s*(?:#.*)?$")


def _fence_end(text):
    """Where the front matter's closing `---` line starts (its newline), or -1 when the text has none: THE fence rule."""
    return text.find("\n---", 3) if text.startswith("---") else -1


def split(text):
    """`(front matter text, body)`; the front matter is None when the text has none."""
    text = str(text or "")
    end = _fence_end(text)
    if end < 0:
        return None, text
    return text[3:end], text[end + 4:].lstrip("\n")


def fence(text):
    """`(front matter with both fences, the body after it as written)`; the first part is "" when the text has none."""
    text = str(text or "")
    end = _fence_end(text)
    return (text[:end + 4], text[end + 4:]) if end >= 0 else ("", text)


def _key_of(line):
    """The top-level key a front-matter line opens, or None (a continuation, a list item, a blank or a comment)."""
    match = _KEY.match(line.rstrip())
    return match.group(1) if match else None


def _scalar(text):
    """One value as written: a quoted string decoded, a plain one without its trailing comment."""
    text = text.strip()
    match = _DOUBLE.match(text)
    if match:
        try:
            return json.loads('"%s"' % match.group(1))
        except ValueError:
            return match.group(1)
    match = _SINGLE.match(text)
    if match:
        return match.group(1).replace("''", "'")
    return re.sub(r"\s+#.*$", "", text)


def _flow(inner):
    """The items of a `[a, "b, c"]` list body, split on the commas outside quotes."""
    items, current, quote = [], "", ""
    for char in inner:
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        elif char == ",":
            items.append(current)
            current = ""
            continue
        current += char
    items.append(current)
    return [_scalar(item) for item in items if item.strip()]


def _value(inline, rest):
    """The value of one key from its text after the colon and the indented lines that follow."""
    inline = inline.strip()
    if _BLOCK.match(inline):
        return ("\n" if inline[0] == "|" else " ").join(line.strip() for line in rest)
    if not inline and any(line.lstrip().startswith("-") for line in rest[:1]):
        items = []
        for line in rest:
            stripped = line.strip()
            if stripped == "-" or stripped.startswith("- "):
                items.append(stripped[1:].strip())
            elif items:
                items[-1] = (items[-1] + " " + stripped).strip()
        return [_scalar(item) for item in items]
    text = " ".join([inline] + [line.strip() for line in rest]).strip()
    if text.startswith("[") and text.endswith("]"):
        return _flow(text[1:-1])
    return _scalar(text)


def parse_head(head):
    """The front matter text as a dict. A scalar is a string and a list a list of strings (a date stays the text it
    was written as); a key given twice keeps its last value."""
    out, key, inline, rest = {}, None, "", []
    for line in str(head or "").splitlines():
        match = _KEY.match(line.rstrip())
        if match:
            if key is not None:
                out[key] = _value(inline, rest)
            key, inline, rest = match.group(1), match.group(2) or "", []
        elif key is not None and line.strip() and not line.lstrip().startswith("#"):
            rest.append(line)
    if key is not None:
        out[key] = _value(inline, rest)
    return out


def parse(text):
    """`(front matter dict, body)`; the dict is empty when the text has no front matter."""
    head, body = split(text)
    return (parse_head(head) if head is not None else {}), body


def flat(meta):
    """`meta` with every value a string: a list joined by single spaces. What a reader that only asks "what does the
    file say" wants (`evidence`, `depends_on`)."""
    return {key: " ".join(str(item) for item in value) if isinstance(value, list) else str(value)
            for key, value in (meta or {}).items()}


def field(text, key):
    """One front-matter field of a task's text as a string ("" when absent)."""
    return flat(parse(text)[0]).get(key, "").strip()


IMPROVEMENT_BY = "review-improvements"   # `generated_by:` of a review-improvement task (`review.improvements.GENERATED_BY`): THE mark the rig tells such a task by, never the id's suffix


def is_improvement_task(source):
    """True when `source` (a task's text, or its front matter dict) says `generated_by: review-improvements`. The one reading of what an improvement task is."""
    meta = source if isinstance(source, dict) else parse(str(source or ""))[0]
    return flat(meta).get("generated_by", "").strip().lower() == IMPROVEMENT_BY


# The `generated_by:` values of the rig's own writers: the splitter (`split.render_stage`) and the review's improvement tasks. Every other value - an
# operator's, an agent's, `review`, `owner`, none - is a file a person or a person's agent wrote and the owner queued: the owner's file.
RIG_WRITERS = ("split", IMPROVEMENT_BY)


def is_rig_written(source):
    """True when the task file (`source`: its text or its front matter dict) was written by the rig itself (`RIG_WRITERS`): a defect in it is the rig's
    to fix (close it, re-cut it), never an owner card. The one reading of who wrote a task file (task lifecycle plan, D1/D2)."""
    meta = source if isinstance(source, dict) else parse(str(source or ""))[0]
    return flat(meta).get("generated_by", "").strip().lower() in RIG_WRITERS


SPLIT_INTO = "split into"    # what a parent's `blocked_on:` starts with once it is split
RUN_WHOLE = "run_whole"      # the front-matter key the panel's "whole" action writes: `<ISO time> by owner`


def has_stages(tasks_dir, task):
    """True when stage files `<task>-s<N>...` already exist, open or done, or the parent already says it waits."""
    for where in (tasks_dir, os.path.join(tasks_dir, "done")):
        try:
            names = os.listdir(where)
        except OSError:
            continue
        if any(re.match(r"^%s-s\d+(?:-|\.md$)" % re.escape(task), n) for n in names):
            return True
    return False


def umbrella_stages(tasks_dir, task, blocked_on=""):
    """The ids of the stages of umbrella `task` that are still open - a file in `tasks_dir` itself, not under `done/` - ordered by stage number: the ids its
    `blocked_on:` names and any `<task>-s<N>-...` file. [] when none is open (or `tasks_dir` cannot be read)."""
    try:
        names = os.listdir(tasks_dir)
    except OSError:
        return []
    named = set(re.findall(r"[a-z0-9][a-z0-9\-]+", str(blocked_on or "")))
    own = re.compile(r"^%s-s(\d+)(?:-|$)" % re.escape(task))
    found = []
    for name in names:
        stage = name[:-3] if name.endswith(".md") else ""
        if stage and stage != task and (stage in named or own.match(stage)):
            hit = own.match(stage)
            found.append((int(hit.group(1)) if hit else 10 ** 6, stage))
    return [stage for _number, stage in sorted(found)]


def stage_label(task, stage):
    """`s4` for stage `<task>-s4-...` of umbrella `task`, else the stage's id cut to 40 characters."""
    hit = re.match(r"^%s-(s\d+)(?:-|$)" % re.escape(task), str(stage))
    return hit.group(1) if hit else str(stage)[:40]


def owner_runs_whole(text):
    """True when the task file carries the owner's `run_whole:` decision. THE one predicate: the size split, the scout, the
    split-before-dispatch path and every writer of `blocked_on` ask it, and none of them cuts or marks such a task."""
    return bool(str(parse(text or "")[0].get(RUN_WHOLE) or "").strip())


def says_split(text):
    """True when the task file's own `blocked_on:` says it was split into stages: it is never split again."""
    return str(parse(text)[0].get("blocked_on") or "").strip().startswith(SPLIT_INTO)


def read_task(path, limit=200000):
    """`(front matter dict, whole text)` of the file at `path`; the dict is None when the file cannot be read or has
    no front matter."""
    try:
        with io.open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read(limit)
    except OSError:
        return None, ""
    head, _body = split(text)
    return (parse_head(head) if head is not None else None), text


def read_flat(path, limit=200000):
    """`read_task`, with every value a string."""
    meta, text = read_task(path, limit)
    return (flat(meta) if meta is not None else None), text


# --------------------------------------------------------------------------------------------------- writing


_PLAIN = re.compile(r"^[A-Za-z0-9_./][A-Za-z0-9_./@ =&,+-]*$")
_RESERVED = {"true", "false", "null", "yes", "no", "on", "off", "~"}


def quote(value):
    """`value` as a YAML scalar: plain when a YAML reader returns the same text, else double-quoted."""
    text = str(value)
    if _PLAIN.match(text) and text == text.strip() and text.lower() not in _RESERVED:
        return text
    return json.dumps(text, ensure_ascii=False)


def lines(key, value):
    """The front-matter lines of one field: `key: value`, or `key:` and one quoted `  - item` per list item. None and
    an empty string or list give no lines (the field is absent)."""
    if value is None or value == [] or value == "":
        return []
    if isinstance(value, (list, tuple)):
        return ["%s:" % key] + ["  - %s" % json.dumps(str(item).strip(), ensure_ascii=False) for item in value]
    return ["%s: %s" % (key, quote(str(value).strip()))]


def render_task(fields, body=""):
    """A whole task file: `fields` (a dict, or `(key, value)` pairs in order) as front matter, then `body`."""
    pairs = fields.items() if hasattr(fields, "items") else fields
    head = [line for key, value in pairs for line in lines(key, value)]
    return "\n".join(["---"] + head + ["---"]) + "\n" + ("\n" + body if body else "")


def set_fields(text, fields, overwrite=True):
    """`text` with each `key: value` of `fields` set in its front matter - the field's own lines replaced (a None or
    empty value removes the field), or added at the end when absent. With `overwrite` false a field the file already
    has is left as it is (an author's own value is never overwritten). None when the text has no front matter."""
    head, _body = split(text)
    if head is None:
        return None
    rows = head.split("\n")
    for key, value in fields.items():
        new = lines(key, value)
        start = next((i for i, row in enumerate(rows) if _key_of(row) == key), None)
        if start is None:
            rows += new
        elif overwrite:
            stop = start + 1
            while stop < len(rows) and _key_of(rows[stop]) is None:
                stop += 1
            while stop > start + 1 and not rows[stop - 1].strip():
                stop -= 1
            rows[start:stop] = new
    return text[:3] + "\n".join(rows) + text[_fence_end(text):]


def write_task(path, text):
    """Put a task file on disk: the whole text or nothing, through `filestore.atomic_write`. The one place a task
    file is written to a path - a commit through `rigcore.split.commit_files` writes its own copy in a scratch
    worktree."""
    _fs.atomic_write(path, text)


def _named_paths(texts, tasks_dir):
    """The paths `texts` name, read by the one path reader of the readiness check (`taskready.named_paths`: backticked or plain,
    `:line` dropped, no glob, fraction or URL); a directory without an extension counts when the project (the parent of
    `<root>/docs/TASKS`) has it. Imported at call time: `taskready` imports this module."""
    import rigcore.common.taskready as _ready
    root = os.path.dirname(os.path.dirname(os.path.abspath(str(tasks_dir))))
    return _ready.named_paths(texts, _ready.project_tree(root))


def evidence_paths(tasks_dir, task, _seen=()):
    """The files a task claims to touch, for the parallel-room overlap check - [] means "unknown", which the caller must
    count as an overlap. Its own `evidence:` and title (paths as the readiness check reads them), plus its `files:` list. A split stage names
    its own `files:` (or none, for a stage that only adds tests), so a task with nothing of its own inherits its
    `parent:`'s paths: one reader for hand-made and generated stages alike, nothing copied into the stage files."""
    meta, text = read_flat("%s/%s.md" % (str(tasks_dir).rstrip("/"), task))
    if meta is None:
        return []
    title = (re.search(r"^#\s+(.+)$", split(text)[1] or "", re.M) or [None, ""])[1]
    out = _named_paths([meta.get("evidence", ""), title], tasks_dir)
    out += [p.strip("`'\"") for p in re.split(r"[,\s]+", meta.get("files", "")) if "/" in p or "." in p]
    out = list(dict.fromkeys(p for p in out if p))
    parent = meta.get("parent", "").strip()
    if not out and parent and parent != task and parent not in _seen:
        return evidence_paths(tasks_dir, parent, _seen + (task,))
    return out


# --------------------------------------------------------------------------------------------------- stages and their parent


NL = chr(10)
STAGE_CLOSED_NOTE = "Closed: its parent %s merged whole."


def parent_of(path):
    """The `parent:` a task file at `path` names, "" for none or an unreadable file."""
    meta, _text = read_flat(path)
    return (meta or {}).get("parent", "").strip().strip("\"'")


def open_stages_of(tasks_dir, parent):
    """The ids of the open tasks in `tasks_dir` (files directly in it, not `done/`) whose `parent:` names `parent`, and the
    stages of those in turn. The one place that says which tasks a closing parent takes with it."""
    tasks_dir = str(tasks_dir).rstrip("/")
    try:
        names = sorted(name[:-3] for name in os.listdir(tasks_dir) if name.endswith(".md"))
    except OSError:
        return []
    parents = {name: parent_of("%s/%s.md" % (tasks_dir, name)) for name in names}
    found, queue = [], [str(parent)]
    while queue:
        head = queue.pop(0)
        for name in names:
            if parents[name] == head and name != str(parent) and name not in found:
                found.append(name)
                queue.append(name)
    return found


def with_closed_note(text, parent):
    """`text` with the one-line note that its parent merged whole appended; unchanged when the note is already there."""
    note = STAGE_CLOSED_NOTE % parent
    if note in (text or ""):
        return text
    base = text or ""
    return base + ("" if base.endswith(NL) else NL) + NL + note + NL


def parent_in_done(tasks_dir, fields, task=""):
    """The id of the parent a task names when that parent is under `done/` (and not open), else "": a stage whose parent
    already merged whole is pointless, and no room is made on it (`parked.file_hold`)."""
    parent = str((fields or {}).get("parent") or "").strip().strip("\"'")
    if not parent or parent == task or "/" in parent or ".." in parent:
        return ""
    tasks_dir = str(tasks_dir).rstrip("/")
    if os.path.isfile("%s/done/%s.md" % (tasks_dir, parent)) and not os.path.isfile("%s/%s.md" % (tasks_dir, parent)):
        if open_at_close(tasks_dir, parent, task) is False:
            return ""                      # a follow-up made after the parent closed: nothing was made obsolete
        return parent
    return ""


def _first_commit(tasks_dir, path):
    """The oldest commit that ADDED `path` (relative to `tasks_dir`) in the repository holding it: its hash, "" when none (never
    committed), None when git cannot say (no repository, git missing, the store the project's history is read from is missing). The history is read
    at `history_rev` (HEAD until the project's history is read from the store)."""
    root = os.path.dirname(os.path.dirname(os.path.normpath(str(tasks_dir))))
    rev = history_rev(root, "HEAD")
    if uses_store(rev) and not rev_resolves(root, rev):
        return None
    try:
        done = subprocess.run(["git", "-C", tasks_dir, "log", rev, "--no-renames", "--diff-filter=A", "--format=%H", "--", path],
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return (done.stdout.split() or [""])[-1]


def open_at_close(tasks_dir, parent, task):
    """Whether `task` was open when `parent` was closed (moved under `done/`): True when its file was added at or before the commit
    that put the parent in `done/`, False when it was added after (a follow-up: it is not a stage the close made obsolete), None when
    git cannot tell - a caller then keeps the old reading (obsolete). THE one reading `parent_in_done` (the dispatcher's and the panel's
    refusal) shares with the close itself, which closes exactly the stages open at that moment (`open_stages_of`). A task with no commit
    of its own yet was made after every close."""
    closed = _first_commit(tasks_dir, "done/%s.md" % parent)
    if closed is None or not closed:
        return None
    made = _first_commit(tasks_dir, "%s.md" % task)
    if made is None:
        return None
    if not made:
        return False
    try:
        later = subprocess.run(["git", "-C", tasks_dir, "merge-base", "--is-ancestor", made, closed], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if later.returncode in (0, 1):
        return later.returncode == 0
    return None


# --------------------------------------------------------------------------------------------------- the brief's identity


BRIEF_KEYS = ("title", "files", "check", "check_expect", "acceptance", "assumptions", "steps", "carried_from", "depends_on")
_OUTCOME_HEAD = "## Outcome (rig,"
_H2 = re.compile(r"^## ", re.M)


def strip_outcome_section(body):
    """`body` without its `## Outcome (rig, ...)` section: cut from that heading up to the NEXT `## ` heading, not to the end of
    the file, so a note an owner appended after the section still counts as part of the brief."""
    rest, out = str(body or ""), []
    while True:
        at = rest.find(_OUTCOME_HEAD)
        if at < 0:
            out.append(rest)
            return "".join(out)
        if at and rest[at - 1] != "\n":                     # the marker inside a line is not a heading: keep it, look past it
            out.append(rest[:at + len(_OUTCOME_HEAD)])
            rest = rest[at + len(_OUTCOME_HEAD):]
            continue
        out.append(rest[:at])
        after = _H2.search(rest, at + len(_OUTCOME_HEAD))
        if not after:
            return "".join(out)
        rest = rest[after.start():]


def brief_sig(text):
    """A hash of what a room is briefed with, from an ALLOW-list: the body (without the rig's Outcome section, up to the next `## `
    heading) and the front-matter keys `BRIEF_KEYS`. `lane`, `scouted`, `cleared_on`, `blocked_on` and anything else are not part of it.
    Whitespace does not count. "" for an empty text."""
    return _sig_of(text, False)


def run_sig(text):
    """The key of a RUN (`rigcore.common.runstate`, the run budget's window): `brief_sig` without what the rig itself writes into the file between
    rungs - the `## Plan` section a re-plan rewrites after every failed rung (the stamps `planned` and `plan_failed` are not in `BRIEF_KEYS` to begin
    with) and the `run_whole:` the splitter writes when its plan came back as one stage. An owner's edit of the body or of a brief key still changes it; a re-plan never does, so one task keeps one run and one `since`.
    `brief_sig` itself is unchanged for its other readers (the assessment cache, the re-cut and split waits, the owner-edit watch)."""
    return _sig_of(text, True)


def _sig_of(text, rig_written_out):
    text = str(text or "")
    if not text.strip():
        return ""
    meta, body = parse(text)
    parts = []
    for key in BRIEF_KEYS:
        value = meta.get(key)
        if isinstance(value, (list, tuple)):
            value = " ".join(str(item) for item in value)
        parts.append("%s=%s" % (key, " ".join(str(value or "").split())))
    if str(meta.get("run_whole") or "").strip() and not rig_written_out:   # the owner's "run it whole": an owner edit for the brief's readers; only added when
        parts.append("run_whole=1")                    # set, so no existing hash moves. NOT a run's key: the splitter writes it itself when a plan is one stage
    body = strip_outcome_section(body)
    if rig_written_out:
        body = _PLAN_SECTION.sub("", body)             # the planner's `## Plan` is the rig's own text, not an owner edit
    parts.append(" ".join(body.split()))
    return hashlib.sha1("\n".join(parts).encode("utf-8", "replace")).hexdigest()[:16]


# --------------------------------------------------------------------------------------------------- where a task is
#
# THE one answer to "is this task open, proposed, done or rejected": the folder it sits in (`docs/TASKS/`, `proposed/`, `done/`, `rejected/`) and,
# where the folder is not the whole story, its front-matter `status:`. Readers: `task_in_done` (the working tree), `common.taskdone` (the
# base branch, through git - it asks `place_of` for the same rules in shell form), the dispatcher's `depends_on` check and the panel's
# row of a dependent. A task in `rejected/` is REJECTED, never DONE: nothing was done, and what waits for it can never be released.
OPEN, PROPOSED, DONE, REJECTED, GONE, BOTH = "open", "proposed", "done", "rejected", "gone", "both"
PLACES = (OPEN, PROPOSED, DONE, REJECTED, GONE, BOTH)
PLACE_FOLDERS = ((OPEN, ""), (PROPOSED, "proposed"), (DONE, "done"), (REJECTED, "rejected"))
CLOSING_STATUSES = ("rejected", "superseded")           # a `status:` that closes a task without doing it, whatever folder holds the file
TASK_ID_NEW_MAX = 151        # the longest id the rig WRITES (a stage, a re-cut, an improvement task): `capped_id`, `split.stage_id`, `review.improvements.improvement_task_id`
TASK_ID_MAX = 200            # the longest id the doors READ and edit: an id written before the cap (two stage ids of 156 and 158 characters) stays editable; a file name is 255 with `.md`, a git ref part 255 without `.lock`
TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,%d}$" % (TASK_ID_MAX - 1))   # a task id (a file name without `.md`): the one validity rule


def id_hash(text):
    """Six hex characters that depend only on `text`: the stable tail of an id cut short, so two long ids never meet on the same cut."""
    return hashlib.sha1(str(text).encode("utf-8")).hexdigest()[:6]


def capped_id(head, tail):
    """`head + tail` within `TASK_ID_NEW_MAX`: as it is when it fits; otherwise `head` is shortened and `-<hash of the whole>` put before `tail`, so the id
    stays unique, stable, and safe as a file name and a git ref. `tail` itself is cut only when it alone does not fit."""
    head, tail = str(head), str(tail)
    whole = head + tail
    if len(whole) <= TASK_ID_NEW_MAX:
        return whole
    mark = "-" + id_hash(whole)
    tail = tail[:TASK_ID_NEW_MAX - len(mark) - 4]
    return head[:TASK_ID_NEW_MAX - len(mark) - len(tail)].rstrip("-._") + mark + tail


def is_task_id(value):
    """Whether `value` is a task id: safe to be a file name and to put in a shell word."""
    return bool(TASK_ID_RE.match(str(value or "")))


def closing_status(value):
    """True when a front-matter `status:` says the task was closed without being done (`rejected`, `superseded`; a first word, so
    `superseded by x-1` counts)."""
    word = re.match(r"[a-z]+", str(value or "").strip().strip("\"'").lower())
    return bool(word) and word.group(0) in CLOSING_STATUSES


def place_of(copies):
    """The place a task is, from `copies`: `{folder place: its front-matter status}` for each folder (OPEN, PROPOSED, DONE, REJECTED) that
    holds a file of it. A file in the queue AND a file closed (`done/`, `rejected/`) is BOTH: the task was re-opened, and a re-opened task is
    open. A proposal left beside a closed copy is stale and the closed copy says (5 such pairs live, 2026-10-22: the proposal was carried out).
    Otherwise the folder says, except that a `status:` that closes without doing (`CLOSING_STATUSES`) makes the file REJECTED wherever it
    sits; any other `status:` ("open", "proposed" in a `done/` file) is a note and never moves a file out of its folder. No copy: GONE."""
    copies = copies or {}
    closed = [p for p in (DONE, REJECTED) if p in copies]
    if OPEN in copies and closed:
        return BOTH
    if OPEN in copies:
        place = OPEN
    elif closed:
        place = closed[0]
    elif PROPOSED in copies:
        place = PROPOSED
    else:
        return GONE
    return REJECTED if place in (DONE, OPEN, PROPOSED) and closing_status(copies.get(place)) else place


def task_place(tasks_dir, task):
    """The place of `task` read from the files under `tasks_dir` (`<project>/docs/TASKS`, the working tree): see `place_of`."""
    tasks_dir = str(tasks_dir).rstrip("/")
    if not is_task_id(task):
        return GONE
    copies = {}
    for place, folder in PLACE_FOLDERS:
        path = "%s/%s%s.md" % (tasks_dir, folder + "/" if folder else "", task)
        if os.path.isfile(path):
            copies[place] = (read_flat(path, 20000)[0] or {}).get("status", "")
    return place_of(copies)


def task_in_done(tasks_dir, task):
    """True when task `task` sits under `<tasks_dir>/done/` and is not also open or proposed, and does not say it was rejected: its work is over,
    no room has anything left to do for it."""
    return task_place(tasks_dir, task) == DONE


def depends_ids(value):
    """The task ids a `depends_on` value names (a list, or a string split on commas and spaces, each without the brackets or quotes a hand-written
    file may carry), in order, without repeats. THE one reading: the dispatcher's hold, the panel's row and the edit form share it. An id is
    whatever the file names - validity (`is_task_id`) is the caller's to ask, so that an id it cannot use is reported rather than dropped."""
    items = value if isinstance(value, (list, tuple)) else re.split(r"[,\s]+", str(value or ""))
    names = (str(item).strip().strip("[]\"'").strip() for item in items)
    return list(dict.fromkeys(name for name in names if name))


def rejected_deps(tasks_dir, depends_on):
    """The ids in a `depends_on` value whose task is REJECTED (`task_place`): what waits for them can never be released."""
    return [dep for dep in depends_ids(depends_on) if task_place(tasks_dir, dep) == REJECTED]


PLAN_HEADING = "## Plan"
_PLAN_SECTION = re.compile(r"^## Plan[ \t]*\n(.*?)(?=^## |\Z)", re.M | re.S)


def _body_at(text):
    return len(fence(text)[0])


def plan_section(text):
    """The text under a `## Plan` heading of a task file's body (up to the next `## ` heading), "" when there is none: what the planner wrote
    for the room before it started (`rigcore.roomplan`) and the worker brief carries."""
    text = str(text or "")
    found = _PLAN_SECTION.search(text, _body_at(text))
    return found.group(1).strip() if found else ""


def with_plan(text, plan):
    """`text` with its `## Plan` section set to `plan` - replaced where it stands, else added at the end of the body. Nothing else moves."""
    text, block = str(text or ""), "%s\n\n%s\n" % (PLAN_HEADING, str(plan or "").strip())
    found = _PLAN_SECTION.search(text, _body_at(text))
    if found:
        return text[:found.start()] + block + ("\n" if found.end() < len(text) else "") + text[found.end():]
    return text.rstrip("\n") + "\n\n" + block


# --------------------------------------------------------------------------------------------------- where the store is
#
# The bookkeeping design (docs/research/2026-10-23-rig-bookkeeping-off-project-branches-design.md): a project's task files may live in the git
# reference `refs/rig/tasks` of its own repository (`rigcore.common.taskstore` is the one writer) instead of on the base branch. THIS module
# owns "which revision does a reader ask": `place_rev` (where is the task NOW) and `history_rev` (when did the file move). Every reader that
# asks git for a task file takes the revision from here, so the cut-over of one project changes one function, not a dozen readers.
#
# HOW a project says it is on the store has TWO doors and ONE reader, and no project ever has both, so there is nothing to keep in step:
#   * the project's OWN declaration: `.freellm/taskstore`, a TRACKED file whose first line is the word `store` (2026-11-30, what a NEW project
#     starts with). It is read from the base's COMMITTED tree - `git show HEAD:<path>` of the main tree - and never from the working copy: a
#     MEGA sync, a restore, a stray `rm` or a room's uncommitted edit must not decide where the project's tasks are written, and a file nobody
#     committed says nothing. It travels with the repository itself (every clone, push, mirror and restic backup carries it, because it is an
#     ordinary tracked file - the door the hygiene, e2e and readignore lists already ride). It is read from the MAIN tree, so a room worktree's
#     own copy of it does not move the project. Reversed by taking the file out again (`rig-taskstore rollback`), in the same base commit that
#     puts `docs/TASKS` back. A git `config` entry was refused for this: it does not ride clone or mirror, so a restored project would land on
#     the branch with its tasks in the store.
#   * the rig's list: `RIG_TASKS_STORE_PROJECTS` in /etc/rig.conf, the one door of that file, written by `rig-taskstore cutover` for a project
#     that lived on its branch first. Reversed by taking the name out of the list.
# Neither door infers anything: the store ref's existence says nothing on its own (an inert store is steps 1-4), and `docs/TASKS`' absence from
# the branch says nothing either. A project is on the store when it SAYS it is, in one of those two places, and in no other case.
TASKS_REF ="refs/rig/tasks"                          # the store: not a branch, so clone, `push --all` and `branch` never see it
MARKER = (".freellm", "taskstore")                    # the project's own declaration that its tasks live in the store (tracked: it rides git)
MARKER_WORD = "store"                                 # the first line that says so; any other first line says nothing
STORE_PATHS = ("docs/TASKS/",)                        # the paths the store holds (its `rig/shamap/` part never goes on disk)
DERIVED = ("docs/TASKS/index.json",)                  # written by the project's own tools from the task files: stays on disk, never stored
STORE_PROJECTS_KEY = "RIG_TASKS_STORE_PROJECTS"       # the projects whose tasks are READ from the store: data (names, comma or space), not a rule
HISTORY_PROJECTS_KEY = "RIG_TASKS_HISTORY_PROJECTS"   # the projects whose history is READ from the store (once its replay equals the base's)


def is_task_path(path):
    """True for a path under `docs/TASKS/` - a task file, never a source file a room changes (owner, 2026-11-20: eight efi `-improvements` tasks named the
    task file of the stage they followed in `files:`; that file had moved to `done/`, so the readiness check refused each of them for good)."""
    return str(path or "").replace("\\", "/").lstrip("./").startswith(STORE_PATHS)


def in_store(rel):
    """Whether the repository path `rel` is one the store holds (a derived file is not)."""
    rel = str(rel or "").lstrip("/")
    return rel.startswith(STORE_PATHS) and rel not in DERIVED


def _main_tree(root):
    """The project's MAIN tree - the common git dir's parent - or `root` when git cannot answer: a room worktree's own branch never answers for
    the project (the rule `basebranch` reads `.freellm/branch` by, for the same reason)."""
    try:
        done = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):                          # noqa: BLE001 - an unreadable tree is its own root
        return str(root)
    common = (done.stdout or "").strip() if done.returncode == 0 else ""
    return (os.path.dirname(common.rstrip("/")) or str(root)) if common else str(root)


def _committed(root, rev, rel):
    """The bytes of the tracked file `rel` at the commit `rev` in the repository at `root`, or None when git cannot answer (no repository, no
    such path in that commit). A COMMITTED read: a working copy is what a sync, a restore, a hand edit or a room's uncommitted change holds at
    the moment of the read, and none of those may decide where a project's tasks are written."""
    try:
        done = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(root), "show", "%s:%s" % (rev, str(rel).lstrip("/"))],
                              capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):                          # noqa: BLE001 - an unreadable tree has no committed answer
        return None
    return done.stdout if done.returncode == 0 else None


def marked_store(root):
    """True when the project at `root` declares the store itself: the `.freellm/taskstore` its MAIN tree tracks at its checked-out commit says
    the word `store` on its first line.

    Two things make this a durable door rather than a file that happens to lie around:
      * it is read from a COMMIT (`git show HEAD:<path>` of the main tree), never from the working copy - a MEGA sync, a restore of an older
        copy, a stray `rm` or a room's uncommitted edit cannot move the project, and neither can a file nobody ever committed;
      * it is read from the MAIN tree, whose own checkout stands on the base branch, so a room worktree's copy of the file says nothing.
    The declaration is explicit - an empty file, another word, a path absent from the commit is not one - and it is reversed by taking the file
    out and committing that (`rig-taskstore rollback`), in the same base commit that puts `docs/TASKS` back."""
    text = _committed(_main_tree(root), "HEAD", "/".join(MARKER))
    if text is None:
        return False
    lines = text.decode("utf-8", "replace").splitlines()
    return bool(lines) and lines[0].strip() == MARKER_WORD


def _listed(key, root):
    """Whether the project at `root` is named in the data list `key` (the environment, then /etc/rig.conf, the one resolver of every
    rig setting). A name matches the project's path under the projects root (`components/vue-edit-form-inputs`) or its last segment's tail."""
    try:
        import rigcore.common.config as _config
        raw = _config.rig_setting(key) or ""
    except Exception:                                                        # noqa: BLE001 - a setting that cannot be read lists nobody
        return False
    names = [name.strip("/") for name in re.split(r"[\s,]+", str(raw)) if name.strip("/")]
    if not names or not root:
        return False
    here = os.path.normpath(str(root)).replace(os.sep, "/").rstrip("/")
    try:
        import rigcore.common.dirtledger as _ledger
        project = _ledger.project_of(root)
    except Exception:                                                        # noqa: BLE001
        project = ""
    return any(name == project or here == name or here.endswith("/" + name) for name in names)


def cut_over(root):
    """True when the project at `root` reads its tasks from the store: its own `.freellm/taskstore` says so (a project that STARTS on the
    store, 2026-11-30) or it is listed in `RIG_TASKS_STORE_PROJECTS` (`rig-taskstore cutover`, a project that LEFT its branch). One reader,
    two doors, no project with both - see the note above."""
    return marked_store(root) or _listed(STORE_PROJECTS_KEY, root)


def place_rev(root, base="$BASE"):
    """The revision a reader asks "where is the task NOW": `base` (the project's base branch: the shell word `$BASE` for a script, a branch name
    or sha for Python) until the project is cut over, then `TASKS_REF`. A reader that prints UNKNOWN when the revision does not resolve
    asks `rev_resolves` / `REV_OK_SH` first: a missing store is never "open" and never "done"."""
    return TASKS_REF if cut_over(root) else base


def history_rev(root, base="HEAD"):
    """The revision a reader asks "when did the file move" (`git log` of a task path): `base` until the project's history is read from the
    store (listed in `RIG_TASKS_HISTORY_PROJECTS`, after its replay equals the base's), then `TASKS_REF`. A cut-over project always reads
    its history from the store, so a rollback never leaves a reader on a history that stopped."""
    return TASKS_REF if (cut_over(root) or _listed(HISTORY_PROJECTS_KEY, root)) else base


def uses_store(rev):
    """Whether a revision a `place_rev` / `history_rev` call returned is the store's."""
    return str(rev or "") == TASKS_REF


def rev_resolves(root, rev, timeout=30):
    """Whether `rev` names a commit in the repository at `root` (the Python twin of `REV_OK_SH`): False for an empty rev and for a missing ref."""
    if not rev:
        return False
    try:
        done = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(root), "rev-parse", "--verify", "--quiet", str(rev) + "^{commit}"],
                              capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0 and bool(done.stdout.strip())


def rev_sh(root, var="TREV", kind="place", base_var="BASE"):
    """The shell lines that put the revision a script reads task files at into `$<var>`, and say whether it resolves in `$<var>_OK`
    (`1` or empty). `kind` is `place` or `history`. Not cut over: `refs/heads/$BASE` (the old test of `taskdone`, so a base that is not a local
    branch is still UNKNOWN). Cut over: the store ref. A script that sets `R` (the repository) first can then print UNKNOWN on `$<var>_OK` empty."""
    rev = (place_rev if kind == "place" else history_rev)(root, "")
    pick = "%s=%s; " % (var, rev) if rev else '%s=; [ -n "$%s" ] && %s="refs/heads/$%s"; ' % (var, base_var, var, base_var)
    return pick + '%s_OK=; [ -n "$%s" ] && git -C "$R" rev-parse --verify --quiet "$%s^{commit}" >/dev/null 2>&1 && %s_OK=1; ' % (var, var, var, var)


def is_task_project(root):
    """Whether the project at `root` keeps tasks: its store ref exists or its `docs/TASKS` folder does (the ref alone answers while the PC
    copy is missing, the folder alone before the store exists). THE one predicate of project discovery. It reads the files git keeps, not git:
    the state model asks it of every directory of the projects root on each build."""
    root = str(root)
    if os.path.isdir(os.path.join(root, "docs", "TASKS")):
        return True
    git_dir = os.path.join(root, ".git")
    if os.path.isfile(os.path.join(git_dir, *TASKS_REF.split("/"))):
        return True
    try:
        with io.open(os.path.join(git_dir, "packed-refs"), encoding="utf-8", errors="replace") as handle:
            return any(line.rstrip("\n").endswith(" " + TASKS_REF) for line in handle)
    except OSError:
        return False


def show_script(base_cmd, root, rel):
    """The shell script that prints the task file `docs/TASKS/<rel>` as the project's `place_rev` holds it (the base branch until the project is
    cut over, then the store), and prints NOTHING when the revision does not resolve or the file is not there: a reader of this treats empty as "not
    known", never as "no such task". `base_cmd` is `git.base_branch_cmd(root)`. THE one script of the readers that show one task file through git."""
    import shlex
    return "%sR=%s; %s[ -n \"$TREV_OK\" ] && git -C \"$R\" show \"$TREV:docs/TASKS/%s\" 2>/dev/null" % (base_cmd, shlex.quote(str(root)), rev_sh(root), rel)


__all__ = ["IMPROVEMENT_BY", "is_improvement_task", "RIG_WRITERS", "is_rig_written", "BOTH", "BRIEF_KEYS", "CLOSING_STATUSES", "DONE", "GONE", "OPEN", "PLACES", "PLACE_FOLDERS", "PLAN_HEADING", "PROPOSED", "REJECTED", "TASK_ID_RE", "TASK_ID_MAX", "TASK_ID_NEW_MAX", "capped_id", "id_hash", "brief_sig", "run_sig", "closing_status", "depends_ids", "is_task_id", "place_of", "rejected_deps", "task_place", "plan_section", "with_plan", "strip_outcome_section", "task_in_done", "SEVERITIES", "SEVERITY_ALIAS", "SOURCE_RANK", "STATUSES", "STAGE_CLOSED_NOTE", "WANTS_A_PERSON", "evidence_paths", "field", "flat", "lines", "open_stages_of", "parent_in_done", "parent_of", "open_at_close", "parse", "parse_head",
           "person_hold", "quote", "read_flat", "read_task", "render_task", "set_fields", "severity", "severity_rank", "split", "fence",
           "stage_label", "umbrella_stages", "with_closed_note", "write_task",
           "DERIVED", "HISTORY_PROJECTS_KEY", "MARKER", "MARKER_WORD", "STORE_PATHS", "STORE_PROJECTS_KEY", "TASKS_REF", "cut_over", "history_rev", "in_store",
           "is_task_project", "marked_store", "place_rev", "rev_resolves", "rev_sh", "show_script", "uses_store"]
