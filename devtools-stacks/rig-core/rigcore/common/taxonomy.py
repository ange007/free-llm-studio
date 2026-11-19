"""`rigcore.common.taxonomy` - the shared task vocabulary (free-llm core `docs/contract.md` 1d), one place, no I/O (HOST_SAFE).

A task has a `kind` (what the work is), `writes` (whether the room may change code) and a `difficulty` (how heavy it is). The scout
fills them in the same model call that plans the task (`rigcore.scout`), the splitter copies them onto every stage, the panel shows them,
and a task that does not write runs as a READ-ONLY room: the room changes no code and hands in one report file at `report_path(task)`;
the gate (`rigcore.gate.readonly`) accepts a diff of that file alone, once `report_missing` finds every section of its kind.

An author may set any of the three by hand in the task's front matter: the rig never overwrites a value it finds there. Where the studio
differs from the plugin: the scout takes assumptions and never asks the owner (`assumptions:`), so a missing or invalid value is defaulted
and said, never put to a person.
"""
import re

KINDS = ("research", "review", "plan", "debug", "change")
DIFFICULTIES = ("light", "normal", "heavy")
DEFAULT_KIND = "change"
READ_ONLY_KINDS = ("research", "review", "plan")      # these never write; `debug` writes unless the task says `writes: false` (a diagnosis without a fix)
NEVER_LIGHT = ("plan", "review", "debug")             # a planner, a reviewer and a debugger always have real work to do
HEAVY_FILES = 10                                      # more files than this affected makes any task heavy
ROUTE_DIFFICULTY = {"small": "light", "medium": "normal", "large": "heavy"}   # what the scout's own route says, the default difficulty
COMPLEXITY_DIFFICULTY = {"low": "light", "medium": "normal", "high": "heavy"}  # a stage's `complexity` read as a difficulty (`stage_fields`)

REPORT_DIR = "docs/reports"                           # where a read-only room's report lives: the one place (`report_path`)

# The headings each kind's report must hold (matched case-insensitively at the start of a heading's text, each with some text under it).
SECTIONS = {
    "research": ("Findings", "Sources"),
    "review": ("Findings",),
    "plan": ("Steps", "Risks", "Verification"),
    "debug": ("Root cause", "Evidence", "Proposed fix"),
}
SECTION_HINTS = {
    "research": "Findings: what you found, one point each. Sources: the files (path:line), commands and documents each finding rests on.",
    "review": "Findings: one line each as `severity path:line - what is wrong - the fix` (severity: blocker, major, minor or nit); say `no findings` when there are none.",
    "plan": "Steps: numbered, each naming the file and the change. Risks: what could go wrong. Verification: the commands that prove it works.",
    "debug": "Root cause: one paragraph. Evidence: the commands you ran and what they printed, with path:line. Proposed fix: the change you would make, file by file (do not make it).",
}

_HEADING = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+(.+?)[ \t#]*$", re.M)


def report_path(task):
    """Where the report of read-only task `task` lives in the project: `docs/reports/<task>.md`."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", str(task or "").strip()).strip("-") or "task"
    return "%s/%s.md" % (REPORT_DIR, slug)


def clean_kind(value):
    """A kind from whatever was written, else "" (never a refusal here: `read_fields` says what was wrong)."""
    value = str(value or "").strip().lower()
    return value if value in KINDS else ""


def clean_difficulty(value):
    value = str(value or "").strip().lower()
    return value if value in DIFFICULTIES else ""


def clean_writes(value):
    """True or False from a bool or the words a model or a person writes (`true`, `no` ...); None when it says nothing readable."""
    if isinstance(value, bool):
        return value
    word = str(value if value is not None else "").strip().lower()
    if word in ("true", "yes", "1"):
        return True
    if word in ("false", "no", "0"):
        return False
    return None


def default_writes(kind):
    """What `writes` is when only the kind is known: a research, a review and a plan do not write."""
    return kind not in READ_ONLY_KINDS


def read_fields(raw):
    """`(kind, writes, difficulty, problems)` from a dict that carries `kind`, `writes` and `difficulty` (a model's answer). A missing field is
    "" / None (the caller defaults it); a field that is there and not in its closed set is a problem to ask the model again about (`problems`).
    `kind` read-only forces `writes` false: such a kind never writes."""
    raw = raw if isinstance(raw, dict) else {}
    problems = []
    kind = clean_kind(raw.get("kind"))
    if str(raw.get("kind") or "").strip() and not kind:
        problems.append("kind must be one of %s" % "|".join(KINDS))
    difficulty = clean_difficulty(raw.get("difficulty"))
    if str(raw.get("difficulty") or "").strip() and not difficulty:
        problems.append("difficulty must be one of %s" % "|".join(DIFFICULTIES))
    writes = clean_writes(raw.get("writes"))
    if raw.get("writes") not in (None, "") and writes is None:
        problems.append("writes must be true or false")
    if kind in READ_ONLY_KINDS:
        writes = False
    elif kind in ("change", "debug") and writes is False:
        writes = True                           # a change that does not write is no change; a model's debug always fixes (only an author may say `writes: false`)
    return kind, writes, difficulty, problems


def settle_difficulty(kind, difficulty, files=0, route=""):
    """The difficulty to keep: the model's (`difficulty`), else the one today's route says (`ROUTE_DIFFICULTY`), else `normal`; a planner, a
    reviewer and a debugger are never `light`; more than `HEAVY_FILES` files makes it `heavy`."""
    got = clean_difficulty(difficulty) or ROUTE_DIFFICULTY.get(route) or "normal"
    if got == "light" and kind in NEVER_LIGHT:
        got = "normal"
    if int(files or 0) > HEAVY_FILES:
        got = "heavy"
    return got


def task_values(meta):
    """`(kind, writes, difficulty)` of a task from its front matter (`meta`, a dict): what the room, the gate and the panel act on. The kind
    defaults to `change`; `writes` to what the kind says (a research, a review and a plan do not write) unless the file says it; `difficulty` is
    "" when the file has none (`settle_difficulty` has the rule)."""
    meta = meta if isinstance(meta, dict) else {}
    writes = clean_writes(meta.get("writes"))
    kind = clean_kind(meta.get("kind")) or ("research" if writes is False else DEFAULT_KIND)      # an author's `writes: false` alone is a read-only research
    if kind in READ_ONLY_KINDS:
        writes = False
    elif writes is None or kind == "change":
        writes = True                           # a change always writes; a debug writes unless the file says `writes: false` (a diagnosis only)
    return kind, writes, clean_difficulty(meta.get("difficulty"))


def is_read_only(meta):
    """True when the task's room must change no code (`task_values`)."""
    return not task_values(meta)[1]


def stage_fields(parent, stage):
    """`{"kind", "writes", "difficulty"}` of one split stage. A stage of a change task is a `change` that writes, and so is a stage 0 (it makes
    the check: `check_expect`); a stage of another kind keeps the parent's (a read-only task is not split, but a hand-made stage may say so).
    The difficulty reads the stage's own `complexity` (low, medium, high), else the parent's, else `normal`; more than `HEAVY_FILES` files is heavy."""
    kind, writes, parent_difficulty = task_values(parent)
    if stage.get("check_expect") or kind == "change":
        kind, writes = DEFAULT_KIND, True
    difficulty = COMPLEXITY_DIFFICULTY.get(str(stage.get("complexity") or "").strip().lower()) or parent_difficulty or "normal"
    files = len(stage.get("files") or []) + len(stage.get("new_files") or [])
    return {"kind": kind, "writes": writes, "difficulty": settle_difficulty(kind, difficulty, files)}


def front_fields(kind, writes, difficulty, source=""):
    """The three front-matter fields as `set_fields` writes them (`writes` as the word `true` or `false`); `difficulty_source: model` too when the
    difficulty is a heavy that only the scout model said (`heavy_first`)."""
    fields = {"kind": kind, "writes": "true" if writes else "false", "difficulty": difficulty}
    if difficulty == "heavy" and source == MODEL_BASIS:
        fields["difficulty_source"] = source
    return fields


MODEL_BASIS = "model"                       # `difficulty_source:` of a heavy that only the scout model said: recorded, never a reason to change the first lane


def heavy_first(meta):
    """True when the task's `difficulty: heavy` moves its first attempt to the strong lane: an author's heavy (no `difficulty_source:` in the file) or one
    measured from facts (`difficulty_source: measured`, or none). A heavy only the scout model said (`difficulty_source: model`) changes no lane."""
    meta = meta if isinstance(meta, dict) else {}
    return clean_difficulty(meta.get("difficulty")) == "heavy" and str(meta.get("difficulty_source") or "").strip().lower() != MODEL_BASIS


def report_missing(text, kind):
    """The sections of a `kind` report that `text` lacks (a heading that starts with the section's name, with some text under it): [] when it holds
    them all; a kind with no sections (change) has nothing to lack. An empty text lacks them all."""
    needed = SECTIONS.get(kind, ())
    text = str(text or "")
    found = list(_HEADING.finditer(text))
    have = set()
    for at, hit in enumerate(found):
        stop = found[at + 1].start() if at + 1 < len(found) else len(text)
        if text[hit.end():stop].strip():
            have.add(hit.group(1).strip().lower())
    return [name for name in needed if not any(h.startswith(name.lower()) for h in have)]


def outside_report(paths, task, also=()):
    """The changed `paths` that are not the task's report: what a read-only room was told not to write. Not counted: the room's own notes in its task
    file (`docs/TASKS/**/<task>.md`) and the paths in `also` (its plan file): the rig's own bookkeeping, never code."""
    mine = report_path(task)
    notes = "/%s.md" % task
    return [p for p in (str(x).strip() for x in paths or ())
            if p and p != mine and p not in also and not (p.startswith("docs/TASKS/") and p.endswith(notes))]


def read_only_rule(kind, task):
    """The words a read-only room is told (one text for its brief, its task block and its reviewer): no code, one report, its sections."""
    path = report_path(task)
    return ("READ-ONLY TASK (kind: %s). Change no code and no other file (your notes in the task file are fine). Write ONE report file, `%s`, with a `## ` heading per section: %s. %s "
            "The rig checks that only that file changed and that every section has text; there is no test to run. Then call the outcome tool with state=done "
            "and quote the report's first heading in acceptance_quote."
            % (kind, path, ", ".join(SECTIONS.get(kind) or ("Findings",)), SECTION_HINTS.get(kind, "")))


def review_rule(kind, task):
    """What a reviewer is told about a read-only room: it reads the report, not code."""
    return ("This is a READ-ONLY %s task: the room was to change no code and hand in only the report `%s` (sections: %s). Review the REPORT: "
            "is it true to the code, complete for its kind, and specific (paths and lines, not generalities)? A change to any other file is a major finding. "
            "Do not ask for tests or for code." % (kind, report_path(task), ", ".join(SECTIONS.get(kind) or ("Findings",))))


__all__ = ["COMPLEXITY_DIFFICULTY", "DEFAULT_KIND", "DIFFICULTIES", "HEAVY_FILES", "KINDS", "NEVER_LIGHT", "READ_ONLY_KINDS", "REPORT_DIR", "ROUTE_DIFFICULTY",
           "SECTIONS", "SECTION_HINTS", "MODEL_BASIS", "heavy_first", "clean_difficulty", "clean_kind", "clean_writes", "default_writes", "task_values", "front_fields", "is_read_only",
           "outside_report", "read_fields", "read_only_rule", "report_missing", "report_path", "review_rule", "settle_difficulty", "stage_fields"]
