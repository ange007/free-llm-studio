"""`rigcore.panel.taskfix` - "suggest a fix" for a draft the readiness check refuses (the owner, 2026-11-02).

A not-ready draft (`rigcore.common.taskready`: no check, evidence a room cannot open, a path into another repository...) has no "queue" on the panel. This
asks the gateway's `lead` lane (`split.gateway_complete`, the client the split and the scout use) for an edited `acceptance` / `evidence` / `files` / `check`
that passes the same check. The model is given the draft, its findings and the facts of the project's tree the check reads: a new test file the project's
runner collects and the command that runs it (`scout.make_stage0`, the scout's own rule), the test files the tree has, and for an evidence path that is not
there the files of the same name that are.

The answer is turned into the file as `taskedit.apply` would write it (`taskedit.fields_text`, the one writer) and checked again here; a second round is
asked with what is still wrong while the time allows. The page gets the diff, the fields to send and the findings left ([] when ready). This WRITES
NOTHING: the owner's "apply" is a `POST /api/dash/task-edit` with those fields, the edit door with its own refusals. Never offered, and refused, for a draft
of a tree the panel commits nothing in (`taskedit.tree_held`: the rig's own) and for a task that is not a draft.
"""
import difflib
import json
import os
import re
import time

import rigcore.common.measure as _measure
import rigcore.common.taskfile as _taskfile
import rigcore.common.taskready as _taskready
import rigcore.panel.taskedit as _taskedit
from rigcore import _legacy_panel
from rigcore import scout as _scout
from rigcore import split as _split

FIELDS = ("acceptance", "evidence", "files", "check")
CALLER = "panel-task-fix"                 # names this call in the gateway's spend log
DEADLINE_S = 240                          # the whole suggestion, every round; the page says it may take minutes
ROUND_MIN_S = 60                          # a second round starts only with this much of the deadline left
ROUNDS = 2
MAX_TOKENS = 8000
MAX_TEXT = 12000                          # characters of the draft the model reads
MAX_TESTS = 60
MAX_NAMESAKES = 5


def ask_lead(system, user, task="", deadline=None):
    """ONE completion on the `lead` lane through the gateway the panel is configured with. Raises on any failure. A test replaces this function."""
    return _split.gateway_complete(_legacy_panel.LITELLM, _legacy_panel.litellm_key(), system, user, task=task, lane=_split.LANE,
                                   max_tokens=MAX_TOKENS, timeout=DEADLINE_S, caller=CALLER, deadline=deadline)


def _draft(project, task):
    """`(root, rel, text, None)` of a draft the panel may fix, or `(..., (code, named))` for why not."""
    if project not in _legacy_panel.known_projects() or not _taskedit.ID_RE.match(str(task or "")):
        return "", "", "", ("bad_ref", {})
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    found = _taskedit.where(root, task)
    if not found:
        return root, "", "", ("no_task", {})
    if _taskedit.tree_held(root):
        return root, "", "", ("held", {"project": project})
    if len(found) > 1:
        return root, "", "", ("duplicate", {"names": ", ".join("%s (%s)" % item for item in found)})
    state, rel = found[0]
    if state != _taskedit.PROPOSED:
        return root, rel, "", ("not_draft", {"state": state})
    text = _taskfile.read_task(os.path.join(root, *rel.split("/")), 10 ** 7)[1]
    if not _taskfile.split(text)[0]:
        return root, rel, text, ("no_front", {})
    return root, rel, text, None


def offer(project, task):
    """Whether the task page offers "suggest a fix": a draft of a tree the panel commits in, which the readiness check refuses."""
    try:
        root, _rel, text, why = _draft(project, task)
        return not why and bool(_taskready.refusals(_taskready.check_ready_text(root, text)))
    except Exception:                                    # noqa: BLE001 - a page never fails on its offer
        return False


# ------------------------------------------------------------------------------------------------------- what the model is told


def draft_facts(root, project, task, text, found):
    """The lines about the project's tree the model needs for these findings. Best effort: a fact that cannot be read is left out."""
    meta = _taskfile.parse(text)[0] or {}
    named = _taskedit.file_items(meta.get("files"))
    lines = []
    try:
        stage = _scout.make_stage0(root, project, task, {"files": named}, text)
        if stage.get("spec") and stage.get("check") and not stage.get("setup") and not stage.get("refused"):
            lines.append("A NEW test file the project's runner collects for this task: %s ; the command that runs it: %s" % (stage["spec"], stage["check"]))
    except Exception:                                    # noqa: BLE001
        pass
    try:
        scripts = sorted((_measure.runner_facts(root) or {}).get("scripts") or [])
        if scripts:
            lines.append("package.json scripts: %s" % ", ".join(scripts[:30]))
    except Exception:                                    # noqa: BLE001
        pass
    files = _taskready.tracked_files(root)
    near = {path.rsplit("/", 1)[0] for path in named if "/" in path}
    tests = sorted((path for path in files if _taskready.is_test_file(path)), key=lambda path: (not any(path.startswith(d + "/") for d in near), path))
    if tests:
        lines.append("Test files the tree has (%d; these exist, so a check that runs only them passes before any work): %s" % (len(tests), ", ".join(tests[:MAX_TESTS])))
    by_name = {}
    for path in files:
        by_name.setdefault(path.rsplit("/", 1)[-1], []).append(path)
    for item in found:
        if item["code"] == "evidence_missing":
            cited = re.sub(r"(?::\d+.*|#L\d+.*)$", "", item["detail"].get("path", ""))
            same = by_name.get(cited.rsplit("/", 1)[-1], [])[:MAX_NAMESAKES]
            lines.append("Evidence path %s is not in the tree; files of the same name that are: %s" % (cited, ", ".join(same) if same else "none (state the fact in words, without the path)"))
    return lines


SYSTEM = (
    "You repair a task file so that the rig's readiness check accepts it. The task is carried out by a weaker model in a room that sees ONLY this "
    "project's tree. You may change only these front-matter fields:\n"
    "- acceptance: ONE checkable sentence that names the test file and the test's name (or the exact command) that fails before the change and passes "
    "after it, and says the rest of that test file stays green;\n"
    "- evidence: a list of strings, each a fact that is true now plus where to see it, as a path relative to the project root (path or path:line). Never "
    "a path outside the project, into another repository, on a host, or in a .scratch folder: keep the fact and drop such a path, or use the real path "
    "from the facts given;\n"
    "- files: the project-relative files the change touches, the new test file included;\n"
    "- check: one command that runs the named test (it fails before the change, passes after). It must name a NEW test file in a place the runner "
    "collects - a test file that already exists passes before any work.\n"
    "Keep the task's meaning and language; do not invent facts; keep every field that is not wrong. Answer with ONE JSON object and nothing else, its keys "
    "among acceptance, evidence, files, check; leave a key out to keep that field as it is.")


def fix_prompt(project, text, found, lines, still=None):
    """The user message: the draft, what the check says of it (in English), the facts, and - on a second round - what the first answer still left."""
    said = _taskedit.finding_rows(found)
    parts = ["Project: %s" % project, "The task file:\n```\n%s\n```" % text[:MAX_TEXT],
             "The readiness check refuses it for:\n" + "\n".join("- %s: %s" % (row["code"], row["text"]["en"]) for row in said if not row["note"])]
    if lines:
        parts.append("Facts of the project's tree:\n" + "\n".join("- " + line for line in lines))
    if still:
        parts.append("Your previous answer still fails: " + "; ".join(still) + ". Answer again with the whole JSON object.")
    return "\n\n".join(parts)


def answer_fields(answer):
    """The fields of a model's answer: the first JSON object in it, only the keys in `FIELDS`. None when it holds none."""
    raw = str(answer or "")
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw[start:end + 1])
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    out = {key: data[key] for key in FIELDS if key in data and isinstance(data[key], (str, list))}
    if isinstance(out.get("acceptance"), list):
        out["acceptance"] = " ".join(str(item) for item in out["acceptance"])
    return out or None


def draft_diff(rel, old, new):
    return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "a/" + rel, "b/" + rel, n=1))


# ------------------------------------------------------------------------------------------------------- the endpoint


def suggest(data, complete=None, now=time.time):
    """`POST /api/dash/task-fix-suggest` (`project`, `task`): `(answer, http status)`. Writes nothing. The answer: `fields` (what to send to the edit door
    on "apply"), `changed`, `diff`, `findings` (what the check still says of the edited file: [] when ready), `ready`, and `was` (the findings before)."""
    project, task = str((data or {}).get("project") or ""), str((data or {}).get("task") or "")
    root, rel, text, why = _draft(project, task)
    if why:
        return _taskedit._say(why[0], **why[1])
    before = _taskready.check_ready_text(root, text)
    if not _taskready.refusals(before):
        return {"ok": True, "project": project, "task": task, "path": rel, "fields": {}, "changed": [], "diff": "", "findings": _taskedit.finding_rows(before),
                "ready": True, "was": _taskedit.finding_rows(before), "already": True}, 200
    ask = complete or ask_lead
    lines = draft_facts(root, project, task, text, before)
    deadline = now() + DEADLINE_S
    best, still, last = None, None, ("fix_none", {"why": "-"})
    for _round in range(ROUNDS):
        if best is not None and deadline - now() < ROUND_MIN_S:
            break
        try:
            answer = ask(SYSTEM, fix_prompt(project, text, before, lines, still), task, deadline)
        except Exception as error:                       # noqa: BLE001 - the lane's failure is told, never raised to the page
            if best is None:
                return _taskedit._say("fix_unavailable", why=str(error)[:200])
            break
        fields = answer_fields(answer)
        if fields is None:
            last, still = ("fix_unreadable", {}), ["the answer held no JSON object"]
            continue
        new, changed, refused = _taskedit.fields_text(root, task, text, fields)
        if refused or not changed:
            last = ("fix_none", {"why": refused[0] if refused else "unchanged"})
            still = ["the edit door refused it (%s)" % refused[0] if refused else "it changed nothing"]
            continue
        after = _taskready.check_ready_text(root, new)
        if best is None or len(_taskready.refusals(after)) <= len(_taskready.refusals(best[2])):
            best = (new, changed, after)
        if not _taskready.refusals(after):
            break
        still = ["%s: %s" % (row["code"], row["text"]["en"]) for row in _taskedit.finding_rows(_taskready.refusals(after))]
    if best is None:
        return _taskedit._say(last[0], **last[1])
    new, changed, after = best
    meta = _taskfile.parse(new)[0] or {}
    sent = {key: (_taskedit.evidence_items(meta.get(key)) if key == "evidence" else meta.get(key) if key == "files" else _taskfile.flat(meta).get(key, ""))
            for key in changed}
    return {"ok": True, "project": project, "task": task, "path": rel, "fields": sent, "changed": changed, "diff": draft_diff(rel, text, new),
            "findings": _taskedit.finding_rows(after), "ready": not _taskready.refusals(after), "was": _taskedit.finding_rows(before)}, 200


__all__ = ["CALLER", "DEADLINE_S", "FIELDS", "SYSTEM", "answer_fields", "ask_lead", "draft_diff", "draft_facts", "fix_prompt", "offer", "suggest"]
