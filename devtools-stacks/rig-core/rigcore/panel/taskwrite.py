"""`rigcore.panel.taskwrite` - what the panel writes into a project's task files: a task the owner adds, a room's recorded outcome (tags
and the `## Outcome` section), the gate fields a task must carry, and the close of a task on its verdict (also for carried stage 0s).

Moved out of `devtools-stacks/host-scripts/review-server` by `rig/rigcore-move` (review-server slim 1). Every write is one commit of
its own; review-server's own globals are reached lazily through `_legacy_panel`, inside a function body. A project cut over to the
task store (design 2026-10-23, C1/W2) is written in `rigcore.common.taskstore` instead: one store commit and the copy `sync` lays
down, with the canonical index and its branch never touched."""

import os
import re
import subprocess
import time

from rigcore import outcome as _outcome
import rigcore.common.budgets as _budgets
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.taskfile as _taskfile
import rigcore.common.taskready as _taskready
import rigcore.common.taskstore as _taskstore
import rigcore.common.text as _text
import rigcore.common.treelease as _treelease
import rigcore.panel.taskclose as _taskclose
import rigcore.panel.taskedit as _taskedit
from rigcore import _legacy_panel
from rigcore import records as _records


# latinize() (a title here is Ukrainian too, and an id built only from what `[^a-z0-9]` keeps would
# lose every letter of it) is imported from `rigcore.common.text` as of step 31 - see the import block
# near the top of this file.
# `<prefix>-<n>-<slug>`: pie-js-15-..., kontrl-tariff-34-..., kontrl-ts-16e-... (a letter can trail the
# number - kontrl-ts-16e-vue-components-lang-ts is a real id) - the number is never greedy past it.
TASK_ID_PREFIX_RE = re.compile(r"^(.+?)-(\d+)[a-z]*-")


def task_slug_of(title):
    return re.sub(r"[^a-z0-9]+", "-", _text.latinize(title)).strip("-")[:60]


def existing_task_ids(project):
    """Every id this project's docs/TASKS already used - open, done or proposed - so a fresh one
    picks a number nothing already claimed."""
    ids = []
    base = os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS")
    for sub in (base, os.path.join(base, "done"), os.path.join(base, "proposed")):
        ids += [name[:-3] for name in _fs.names(sub, ".md")]
    return ids


def project_task_prefix_and_next(project):
    """The prefix this project's own ids use most, and the next free number after it - never asked
    of the owner, read off the files the way the task asks: "look at the existing ids ... to pick
    the prefix and the next number". A project with no task yet falls back to its own last path
    segment (`components/foo` -> `foo`) at number 1."""
    counts, maxn = {}, {}
    for task_id in existing_task_ids(project):
        m = TASK_ID_PREFIX_RE.match(task_id)
        if not m:
            continue
        prefix, n = m.group(1), int(m.group(2))
        counts[prefix] = counts.get(prefix, 0) + 1
        maxn[prefix] = max(maxn.get(prefix, 0), n)
    if not counts:
        return project.rsplit("/", 1)[-1], 1
    prefix = max(counts, key=lambda p: (counts[p], p))
    return prefix, maxn[prefix] + 1



EXTRA_FIELDS = ("evidence", "estimate_h", "priority", "source", "files", "new_files", "check", "check_expect", "generated_by", "steps", "assumptions")
MAX_EXTRA_ITEMS, MAX_EXTRA_TEXT = 12, 800


def task_extra_fields(given):
    """The front-matter fields beyond the form's own that a writer may give (`EXTRA_FIELDS`), each a short text or a short list of texts: an unknown key is not
    written, a long text is cut. The one filter for every writer that comes through the add-task door."""
    out = {}
    for key in EXTRA_FIELDS:
        value = (given or {}).get(key) if isinstance(given, dict) else None
        if isinstance(value, (list, tuple)):
            items = [" ".join(str(item).split())[:MAX_EXTRA_TEXT] for item in value if str(item).strip()][:MAX_EXTRA_ITEMS]
            if items:
                out[key] = items
        elif value is not None and str(value).strip():
            out[key] = " ".join(str(value).split())[:MAX_EXTRA_TEXT]
    return out


def add_task_write(data):
    """Write and commit one task file, in the project's own tree, the same shape as an existing
    task's frontmatter. Returns (payload, http status). Never pushes - `git_finish_branch` in
    bridge.py is the only thing here that ever does, and this is not it."""
    project = str((data or {}).get("project") or "").strip()
    title = str((data or {}).get("title") or "").strip()
    goal = str((data or {}).get("goal") or "").strip()
    acceptance = str((data or {}).get("acceptance") or "").strip()
    severity = str((data or {}).get("severity") or "").strip()
    parent = str((data or {}).get("parent") or "").strip()
    depends_on = str((data or {}).get("depends_on") or "").strip()
    queue = bool((data or {}).get("queue"))

    if not project or project not in _legacy_panel.known_projects():
        return {"ok": False, "error": "невідомий проєкт"}, 400
    if not title:
        return {"ok": False, "error": "потрібна назва"}, 400
    if not acceptance:
        return {"ok": False, "error": "приймання обовʼязкове - одне речення, яке можна перевірити"}, 400
    severity = _taskfile.severity(severity)               # the dispatcher's own list: an alias is written as what it means
    if not severity:
        return {"ok": False, "error": "важливість має бути однією з %s" % ", ".join(_taskfile.SEVERITIES)}, 400

    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    if not os.path.isdir(os.path.join(root, ".git")):
        return {"ok": False, "error": "%s не є git-репозиторієм" % project}, 400

    slug = task_slug_of(title)
    if not slug:
        return {"ok": False, "error": "з назви не вийшло жодної літери чи цифри"}, 400
    prefix, n = project_task_prefix_and_next(project)
    tasks_dir = os.path.join(root, "docs", "TASKS")
    task_id = "%s-%d-%s" % (prefix, n, slug)
    while (os.path.exists(os.path.join(tasks_dir, task_id + ".md")) or
           os.path.exists(os.path.join(tasks_dir, "done", task_id + ".md")) or
           os.path.exists(os.path.join(tasks_dir, "proposed", task_id + ".md"))):
        n += 1
        task_id = "%s-%d-%s" % (prefix, n, slug)
    named = str((data or {}).get("id") or "").strip()           # a writer that follows its project's own naming (the rig's `rig-<area>-<date>-...`) says the id; never over an existing one
    if named:
        if not _taskedit.ID_RE.match(named):
            return _taskedit._say("bad_id")
        taken = [state for state, _rel in _taskedit.where(root, named)]
        if taken:
            return _taskedit._say("id_taken", task=named, places=", ".join(taken))
        task_id = named

    target_dir = tasks_dir if queue else os.path.join(tasks_dir, "proposed")
    target_path = os.path.join(target_dir, task_id + ".md")

    extra = task_extra_fields((data or {}).get("fields"))
    fields = [("id", task_id), ("project", project), ("source", extra.pop("source", "owner")), ("severity", severity),
              ("parent", parent), ("depends_on", depends_on),
              ("evidence", extra.pop("evidence", None) or ["the owner's own request, filed through the panel's add-task form"]),
              ("acceptance", acceptance), ("generated_by", extra.pop("generated_by", "owner")), ("proposed_on", time.strftime("%Y-%m-%d"))] + sorted(extra.items())
    body = _taskfile.render_task(fields, "# %s\n\n%s\n" % (title, goal))

    # The one door of the queue (`rigcore.common.taskready`): a task asked for the queue, or by a writer that says `strict` (the rig-ops MCP's `task_propose`), is
    # refused with every reason; the owner's own form files a draft and is told what is open. `anyway` is the owner's word past the refusal; `dry_run` answers only.
    found = _taskready.check_ready_text(root, body)
    if _taskready.refusals(found) and (queue or (data or {}).get("strict")) and not (data or {}).get("anyway"):
        return _taskedit.refuse_not_ready(found)
    rows = _taskedit.finding_rows(found)
    if (data or {}).get("dry_run"):
        return {"ok": True, "dry_run": True, "id": task_id, "path": os.path.relpath(target_path, root).replace(os.sep, "/"), "queue": queue, "findings": rows}, 200

    # (Asked after the readiness check, never before it: a dry run, and a refusal with its reasons, must not hide behind where a write could land.)
    # The commit takes the task file alone (`git commit --only -- <file>`), so other dirt in the tree - a project's live records, a
    # room's leftovers - neither blocks it nor rides along (owner, 2026-10-31: filing a task must not depend on a dirty tree). A checkout
    # on no branch is the rig's own repository, held at the installed commit by rig-ship: a commit there would hang on nothing.
    on_branch = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "symbolic-ref", "-q", "HEAD"],
                              capture_output=True, text=True, timeout=30).returncode == 0
    if not on_branch and not _taskfile.cut_over(root):   # the store is a ref of its own: a cut-over project's write needs no branch to stand on
        return {"ok": False, "error": _i18n.t("panel.taskwrite.no_branch", project=project)}, 409

    try:
        with _treelease.held(root):                    # the tree lease (design 2026-10-25, 4.3): a sync holding it makes this a 409 with the seconds left
            return _write_and_commit(root, target_path, body, task_id, queue, rows, project)
    except _treelease.TreeBusy as busy:
        return {"ok": False, "error": str(busy), "retry_after": busy.seconds}, 409


def _drop_task_caches():
    """The pages that list tasks read the new file at once, whichever path wrote it."""
    _legacy_panel._CACHE.pop("dash_tasks", None)
    _legacy_panel._CACHE.pop("dash_proposed", None)             # `panel.proposed.CACHE_KEY`: a new draft shows on the Proposals page at once
    _legacy_panel._CACHE.pop("panel_now", None)                 # `/api/now` carries the badge (`pageactions.panel_now`, 15 s warm): it must not show the count from before this


def _write_and_commit(root, target_path, body, task_id, queue, rows, project):
    """The task file's write and its commit, inside the tree lease."""
    if _taskfile.cut_over(root):                       # design C1/W2: the store commits it; the base branch and its index are not touched
        return _commit_in_store(root, target_path, body, task_id, queue, rows, project)
    try:
        _taskfile.write_task(target_path, body)
    except OSError as error:
        return {"ok": False, "error": "не записав файл: %s" % str(error)[:160]}, 500

    rel = os.path.relpath(target_path, root)
    added = subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "add", "--", rel],
                          capture_output=True, text=True, timeout=30)
    if added.returncode != 0:
        return {"ok": False, "error": "git add відмовив: %s" % (added.stderr or "").strip()[:160]}, 500
    committed = subprocess.run(
        ["git", "-c", "safe.directory=" + root, "-C", root,
         "-c", "user.name=owner", "-c", "user.email=owner@panel",
         "commit", "-q", "--only", "-m", "task: %s" % task_id, "--", rel],
        capture_output=True, text=True, timeout=30)
    if committed.returncode != 0:
        # a failed commit must not leave the file staged: a staged canonical index holds the whole project (canon_dirty)
        subprocess.run(["git", "-c", "safe.directory=" + root, "-C", root, "reset", "-q", "--", rel],
                       capture_output=True, text=True, timeout=30)
        return {"ok": False, "error": "git commit відмовив: %s" % (committed.stderr or "").strip()[:160]}, 500
    _drop_task_caches()
    return {"ok": True, "id": task_id, "path": rel.replace(os.sep, "/"), "queue": queue, "findings": rows}, 200


def _commit_in_store(root, target_path, body, task_id, queue, rows, project):
    """The task file's write in the task store (design C1/W2): ONE store commit of the new path, and the copy `sync` lays down.
    The base branch, its index and the checkout's own dirt are never touched, and no branch is needed to stand on - the store's
    own lock is the writer's guard. A refusal answers 409 with the store's own words and writes nothing."""
    rel = os.path.relpath(target_path, root).replace(os.sep, "/")
    sha, why = _taskstore.commit_copy(root, {rel: (_taskstore.NEW, body)}, "task: %s" % task_id,
                                      author=_taskedit.AUTHOR, project=project)
    if not sha:
        return {"ok": False, "error": _i18n.t("panel.taskwrite.store_refused", why=(why or "")[:160])}, 409
    _drop_task_caches()
    return {"ok": True, "id": task_id, "path": rel, "queue": queue, "findings": rows}, 200


def room_outcome(cid):
    """(state, acceptance_quote, notes) a room submitted through the tool, or None if it never did.

    The window is the same forty events the bridge reads, and for the same reason: the call is meant to
    be the last thing a room does, so a deeper scan buys little and costs a page load.
    """
    try:
        answer = _legacy_panel.canvas("/api/conversations/%s/events/search?limit=40&sort_order=TIMESTAMP_DESC" % cid,
                        timeout=45) or {}
    except Exception:                                              # noqa: BLE001 - a card without it still draws
        return None
    items = answer.get("items") if isinstance(answer, dict) else answer
    for event in (items or []):
        got = _outcome.outcome_tool_call(event)
        if got:
            return got
    return None


# The canvas refuses a tag value longer than this, and it refuses the **whole** PATCH when one is:
# measured on 109, 2026-09-13 -
#   422 {"detail":[{"msg":"Value error, Tag value for 'outcomenote' exceeds maximum length of 256
#        characters"}]}
# - which threw the `outcome` enum away in the same request, so a room that had reported read on the
# page as a room that had said nothing. The note is the field that reaches it: a room writes two
# sentences about what it did. The bridge's own `tags_mirror` still trims to 400 and carries the same
# latent fault - it has not been hit there only because the notes written through it so far were short.
OUTCOME_TAG_MAX = 256


def record_outcome(cid, tags):
    """Put a panel-dispatched room's claim where the page and the audit already look: its own tags.

    The bridge does this for the rooms **it** creates. It cannot do it for these, and not by oversight:
    `canvas_rows()` above records that a panel dispatch "tags the conversation and writes no goal
    record", and the bridge's mirror copies a goal row into tags - with no row there is nothing to
    mirror. So the panel records its own rooms, under the bridge's key names (`TAG_FIELDS`: `outcome`,
    `outcomenote`), which is what keeps `room-outcome-audit`, the bridge and this page reading one place.

    Only rooms this panel dispatched: a write here to a room the bridge owns would race its own
    `tags_mirror`, which rebuilds the whole map from its goal row.

    Returns the tags to display, whether or not this call was the one that wrote them.
    """
    have = {str(k): str(v) for k, v in (tags or {}).items()}
    if have.get("outcome"):
        return have                # already recorded - do not re-read forty events on every refresh
    if have.get("source") != "panel-dispatch":
        return have
    got = room_outcome(cid)
    if not got:
        return have                # a room that said nothing stays visibly different from one that did
    state, quote, notes = got
    want = dict(have)
    want["outcome"] = state
    if notes:
        want["outcomenote"] = _legacy_panel.tag_fit(notes)
    if quote:
        # Not one of the bridge's mirrored fields, and additive on purpose: the quote is the evidence a
        # review verdict is checked against, and a tag nobody reads costs nothing.
        want["outcomequote"] = _legacy_panel.tag_fit(quote)
    try:
        # PATCH replaces the whole map rather than merging it - the bridge learned that by erasing a tag
        # it had just written - so everything that was there is carried along.
        _legacy_panel.post_json(_legacy_panel.CANVAS + "/api/conversations/%s" % cid, {"tags": want}, method="PATCH", timeout=30)
        _legacy_panel.note_action("room outcome", str(cid)[:8], "%s: %s" % (state, notes[:120]))
    except Exception as error:                                     # noqa: BLE001
        _legacy_panel.note_action("room outcome NOT written", str(cid)[:8], str(error)[:160])
        return have
    return want


# rig-panel-34 clause (c). Two signals, and neither of them is the room writing to the file it is
# judged by:
#   * `outcome` - the room's own claim, read out of its `submit_task_outcome_v1` call by
#     `record_outcome()` above and written into the conversation's tags by this process;
#   * `mergeok` - `merge_allowed()`'s answer, computed in `bridge.py` (the only place in this rig that
#     encodes what "passing" means - the review's approval and a fresh, full green run, or the
#     docs-only escape) and published into the same tags by its `publish_merge_gate()`.
# The move below is this process's own act, on those two facts. The room is given no path into
# `docs/TASKS` here and needs none; `rig-canvas-28` measured that it has none today either.
CLOSING_OUTCOME = "done"
# rig-panel-49. The fields the gate pill and the review button are computed from, in one place.
# They were a dict literal inside `dash_tasks()` and reachable only through the plural endpoint, which
# is why the task detail modal - served by the singular one - could show a room's claim and offer no
# way to act on it. `room_gate()` computes them from a room's tags; `room_gate_of()` selects the same
# names back out of a row `dash_tasks()` already built, so the second endpoint carries the first one's
# answer rather than a second calculation that can drift from it.
#
# rig-panel-82: `status` is in this list because `gateBits()` - the one renderer all three views share -
# reads it, and it was the one field it read that this list did not carry. The modal's room object was
# therefore always status-less, `gateBits()`'s deliberate "unset means still working" fail-safe always
# fired, and the review button could never appear in the modal however finished the room was - while the
# row for the same task, one endpoint over, offered it. The fail-safe is right and stays; what was wrong
# is that the modal could never get past it. A field the shared renderer reads belongs in the shared
# payload, or the payload is not shared.
GATE_EMPTY = {"room_id": "", "branch": "", "merge_ok": False, "merge_why": "", "merge_code": "", "merge_missing": "", "reviewed": False, "carried_ok": False,
              "check_state": "", "check_line": "",
              "status": ""}


def room_gate_of(room):
    """The same fields, taken out of a row `dash_tasks()` built - never recomputed here."""
    room = room or {}
    return {name: room.get(name, blank) for name, blank in GATE_EMPTY.items()}


def gate_fields_missing():
    """The fields `gateBits()` reads that `GATE_EMPTY` does not carry - normally none.

    rig-panel-82 was this list being wrong by one: the renderer read six fields, the payload carried
    five, and the missing one was `status`, the field the review button turns on. The button could
    therefore never appear in the task modal, for any room in any state, and nothing said so - a
    fallback that fires looks exactly like a fallback that was not needed.

    The two lists are written in two languages in one file and cannot be made into one literal, so they
    are compared instead, at startup, out of the page's own source. Read-only and advisory: a panel must
    not refuse to start over a renderer it could still draw, but it must not keep quiet either.
    """
    dash_page = _legacy_panel.page("dash")
    start = dash_page.find("function gateBits(")
    if start < 0:
        return ["gateBits() is not in pages/dash.html at all"]
    body = dash_page[start:dash_page.find("\n}", start) + 2]
    reads = set(re.findall(r"\br\.([A-Za-z_][A-Za-z0-9_]*)", body))
    if not reads:
        return ["gateBits() reads no field off its room object - the check itself is broken"]
    return sorted(reads - set(GATE_EMPTY))


def task_file_of(tags):
    """The `docs/TASKS` file a room was dispatched against, or "" when a room names none.

    Only a panel dispatch names one: `dispatch_task` writes `task` and `project` into the
    conversation's tags, and the file is `<PROJECTS_ROOT>/<project>/docs/TASKS/<task>.md` - the same
    path `dash_tasks()` read the task out of, in whichever project's repository that is, which is
    usually not this one. A Telegram-dispatched room has no such link at all (`grep -c 'docs/TASKS'`
    in `bridge.py` is 0, measured in rig-panel-34's own evidence), so nothing is guessed for one.
    """
    have = {str(k): str(v) for k, v in (tags or {}).items()}
    if have.get("source") != "panel-dispatch":
        return ""
    task, project = have.get("task") or "", have.get("project") or ""
    if not task or not project or "/" in task or ".." in task or ".." in project:
        return ""
    return os.path.join(_legacy_panel.PROJECTS_ROOT, project, "docs", "TASKS", task + ".md")


def work_landed_in_base(project, have):
    """`(sha, why)`: the commit proving this room's work is in the project's base branch, or `("", why)`.

    rig-review-2026-10-12-a-task-is-closed-for-a-branch-nobody-merged: the one rule for "this work is in
    the base". The base is `base_branch()` - the same working-branch rule every other reader here uses -
    and the proof is git's, never a tag's or a room's word: the room's branch head (the live ref, else the
    `mergedhead` the bridge recorded) is an ancestor of the base, or - for a squash merge, where the branch
    head never becomes one - the `mergedcommit` the bridge recorded is. A `merged` tag alone proves nothing.
    """
    base = _legacy_panel.base_branch(project)
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    if not base:
        return "", "no base branch found for %s" % project
    candidates = []
    branch = have.get("branch") or ""
    if branch and re.match(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,200}$", branch):
        live = _legacy_panel.git_in(root, "rev-parse", "--verify", "--quiet", "refs/heads/" + branch).strip()
        if live:
            candidates.append(live)
    for key in ("mergedhead", "mergedcommit"):
        value = have.get(key) or ""
        if re.match(r"^[0-9a-f]{7,40}$", value):
            full = _legacy_panel.git_in(root, "rev-parse", "--verify", "--quiet", value + "^{commit}").strip()
            if full:
                candidates.append(full)
    for sha in candidates:
        if _legacy_panel.git_ok_in(root, "merge-base", "--is-ancestor", sha, base):
            return sha, ""
    if str(have.get("mergedvia") or "") == "git:same":
        # a squash (or a cherry-pick, a rebase merge) leaves no head in the base: `mergetruth.merged_in_git` found the work under other ids, and
        # `merge.seen` wrote that answer of git's; the proof named is the base as it stands
        tip = _legacy_panel.git_in(root, "rev-parse", "--verify", "--quiet", base + "^{commit}").strip()
        if tip:
            return tip, ""
    if not candidates:
        return "", "no branch head or merge commit is on record to check against %s" % base
    return "", "the branch is not contained in %s" % base


DONE_COPY_MARK = "done_copy_handled"        # the room's goal record: {"fp": <hash of both copies>, "at": <epoch>, "state": ...}


def _handle_task_in_done_once(cid, project, task):
    """rig-panel-2026-11-19-a-task-already-in-done-is-reported-once-not-every-tick: the task's open copy stands beside its `done/` copy.
    Handled once per state of the two files, not once per tick (7,500 "already in done/" lines a day measured):

    - the open copy adds nothing to the done copy (every non-empty line of it is in the done copy): it is removed by a commit
      (`taskclose.remove_open_copy_committed`, built like `move_task_file_committed`), and the action says "open copy removed";
    - it has lines the done copy lacks: nothing is touched, and the line is written once;
    - the removal was refused for good (a copy not committed in HEAD): said once, with why; refused for a reason that may pass (a race with
      another commit, an owner edit in the way): silent, counted in the mark, retried up to `budgets.DONE_COPY_REMOVE_TRIES` passes, then said once;
    - the project's tree is busy (a sync holds the lease): nothing is said or marked, the next pass tries again.

    "Once" is a mark on the room's goal record (`DONE_COPY_MARK`, like `improvements_filed`), keyed on a hash of both files' bytes, so
    it survives a panel restart and a change of either file makes the pair worth a new look."""
    fingerprint = _taskclose.copies_fingerprint(project, task)
    record = _records.peek_goal(cid) if cid else None            # no record: nothing is marked (update_goal would make a stub row of it)
    mark = (record or {}).get(DONE_COPY_MARK)
    tries = 0
    if fingerprint and isinstance(mark, dict) and mark.get("fp") == fingerprint:
        if mark.get("state") != "retry":
            return
        tries = int(mark.get("tries") or 0)
    state, why = _taskclose.remove_open_copy_committed(
        project, task, "file: %s open copy removed, its done/ copy holds all of it" % task, name="agent", email="agent@local")
    if state == "busy":
        return

    def put(state_now, tries_now=0):
        if record is not None:
            mark_now = {"fp": fingerprint, "at": time.time(), "state": state_now, "tries": tries_now}
            _records.update_goal(cid, lambda row: row.update({DONE_COPY_MARK: mark_now}) or row, light=True)

    if state == "retry":
        tries += 1
        if tries < _budgets.DONE_COPY_REMOVE_TRIES or record is None:
            put("retry", tries)                                  # a transient refusal: no line, the next pass tries again
            return
        state = "refused"
    short = str(cid)[:8]
    if state == "removed":
        _legacy_panel.note_action("task NOT closed", short, "%s is already in done/ - open copy removed (it adds nothing to the done/ copy)" % task)
    elif state == "differs":
        _legacy_panel.note_action("task NOT closed", short,
                    "%s is already in done/ and the open copy differs from it - both left where they are" % task)
    else:
        _legacy_panel.note_action("task NOT closed", short,
                    "%s is already in done/ - open copy left where it is: %s" % (task, why))
    put(state, tries)


def close_task_on_verdict(cid, tags):
    """Move the room's task file into `done/` once its work is really in the project's base branch.
    Returns the new path or "".

    The rule (rig-review-2026-10-12-a-task-is-closed-for-a-branch-nobody-merged): the bridge recorded the
    branch as merged (`merged`) AND `work_landed_in_base()` finds the room's branch head (or the recorded
    merge commit) contained in the base. Nothing else closes a task. "The room reported `done` and the gate
    said yes" is a request to merge, not a merge: pie-js-12-s4 (room 4301e134) was closed twice on exactly
    that, its branch was never in `future`, and since a task file in `done/` stops every room on it, the
    false close blocked the redo. That state is left alone (it reads as "ready to merge").

    `merged` alone is not enough either: it is a tag, and a tag whose branch is not contained in the base
    is noted as "task NOT closed" and left for a person.

    rig-panel-2026-09-27-a-merged-task-leaves-the-open-list: pie-js-19's room 0b043ca4 was `merged: true`
    with `mergeok: false` and its file stayed open forever, because an older rule only looked at the gate;
    `merged` stays the signal, now backed by git.

    rig-panel-2026-09-28: moves the file as a commit through `move_task_file_committed()`, the same
    scratch-integration-worktree path `close_task_by_hand()` now uses - the old plain `os.replace()`
    here left the move uncommitted in the owner's own tree (measured on pie-js-19, repo-35, jqfsm-01),
    and that uncommitted move then blocked the next merge into the same project.
    """
    have = {str(k): str(v) for k, v in (tags or {}).items()}
    source = task_file_of(have)
    if not source:
        return ""
    merged = _mergetruth.tags_merged(have)
    # a stage-0 room is never merged on its own: it is closed when the last stage has carried its approved head into the base
    carried = (not merged) and str(have.get("carriedok") or "").strip().lower() in _legacy_panel.TRUE_TAGS
    if not merged and not carried:
        return ""                          # done + gate open is "ready to merge", never a close
    if not os.path.isfile(source):
        return ""                          # closed by hand already, or never there
    task, project = have.get("task") or "", have.get("project") or ""
    # a stage-0 room is judged by the head its approval recorded (what the last stage merged), not by its branch, which may have moved or gone
    landed_sha, landed_why = work_landed_in_base(project, dict(have, branch="", mergedhead=have.get("reviewokhead") or "", mergedcommit="")
                                                 if carried else have)
    if carried and not landed_sha:
        # a conflict-resolved or squashed last stage never makes the approved head an ancestor of the base: the proof is then the last stage's
        # own merge record, which names the stage-0 head it contained (`carried_merged_sha`, `parked.merged_carries`)
        landed_sha, landed_why = have.get("carriedlanded") or "", "the last stage merged it"
    if carried and not landed_sha:
        return ""                          # the last stage has not reached the base (or failed the ladder): nothing to close, nothing to say
    if not landed_sha:
        _legacy_panel.note_action("task NOT closed", str(cid)[:8],
                    "%s: marked merged, but %s - file left in place" % (task, landed_why))
        return ""
    why_merged = ("its approved head was carried into the base by the last stage of its split" if carried
                  else "the bridge recorded this branch as merged and it is contained in the base")
    message = "file: %s %s at %s, task moved to done/" % (task, "carried into the base" if carried else "merged", landed_sha[:12])
    # rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done: everything below is read
    # off `have` (tags already fetched by the caller - no extra canvas call) and off `root`'s own git
    # state, which by now already carries the real merge (`git_finish_branch()` runs before this ever
    # sees `merged: true`) - so `HEAD` here *is* the merge commit, not a guess at one.
    root = os.path.join(_legacy_panel.PROJECTS_ROOT, project)
    outcome = {
        "how": "carried" if carried else "merged",
        "test_summary": have.get("mergewhy") or "",
        "review_verdict": have.get("reviewverdict") or "",
        "reviewer": have.get("reviewmodel") or have.get("reviewcid") or "",
        "closing_note": have.get("outcomenote") or "",
        "rooms": [str(cid)[:8]] + ([str(have["inheritof"])[:8]] if have.get("inheritof") else []),
    }
    head = _legacy_panel.git_in(root, "rev-parse", "HEAD").strip()
    if head:
        outcome["merged_sha"] = head
        outcome["target_branch"] = _legacy_panel.git_in(root, "rev-parse", "--abbrev-ref", "HEAD").strip()
        diffstat = _taskclose._merge_diffstat(root, head)
        if diffstat:
            outcome["diffstat"] = diffstat
    done_rel, why = _taskclose.move_task_file_committed(project, task, message, name="agent", email="agent@local",
                                             outcome=outcome)
    if not done_rel:
        if why == "already in done/":
            _handle_task_in_done_once(cid, project, task)
        else:
            _legacy_panel.note_action("task NOT closed", str(cid)[:8], "%s: %s" % (task, why))
        return ""
    target = os.path.join(_legacy_panel.PROJECTS_ROOT, project, *done_rel.split("/"))
    _legacy_panel.note_action("task closed", str(cid)[:8],
                "%s -> done/ (%s)"
                % (task, why_merged + ((": %s" % have["mergewhy"][:120]) if have.get("mergewhy") else "")))
    return target


CARRIED_CLOSE_EVERY = 60


def close_carried_stage0s_once():
    """Close every approved stage-0 room whose test has reached the base, from the goal records alone: no canvas listing, so a room that
    fell out of the newest 40 conversations is closed all the same (`dash_tasks` only sees those). A stage 0 is closed when its approved head
    (`review_ok_head`) is an ancestor of the base, or when the last stage that merged recorded that head as contained (`parked.merged_carries`:
    a conflict-resolved or squashed last stage never makes it an ancestor). The move itself is `close_task_on_verdict`'s. Returns the count."""
    rows = _parked.load_rows(_legacy_panel.SNAP_DIR)
    landed = _parked.merged_carries(rows)
    closed = 0
    for row in rows:
        sha, task = _parked.carried_sha(row), str(row.get("task") or "")
        project = str(row.get("project") or (row.get("projects") or [""])[0] or "")
        if (not task or not project or not sha or row.get("carried_ok") is not True or not _parked.is_carried(row, {task})
                or _mergetruth.is_merged(row) or _places.superseded_why(row) or row.get("review_of")):
            continue
        tags = {"source": "panel-dispatch", "task": task, "project": project, "carriedok": "true", "reviewokhead": sha,
                "mergewhy": str(row.get("merge_why") or ""), "reviewverdict": str(row.get("review_verdict") or ""),
                "reviewmodel": str(row.get("review_verdict_model") or ""), "reviewcid": str(row.get("review_cid") or ""),
                "outcomenote": str(row.get("outcome_note") or ""), "carriedlanded": landed.get((project, task, sha)) or ""}
        try:
            if close_task_on_verdict(str(row.get("_cid") or ""), tags):
                closed += 1
        except Exception as error:                                 # noqa: BLE001
            print("carried-close: %s/%s: %s" % (project, task, str(error)[:120]), flush=True)
    return closed


def carried_close_loop():
    """Daemon thread, started from __main__ - see profile_sweep_loop for the same shape."""
    while True:
        try:
            close_carried_stage0s_once()
        except Exception as error:                                 # noqa: BLE001
            print("carried-close: %s" % str(error)[:160], flush=True)
        time.sleep(CARRIED_CLOSE_EVERY)


__all__ = ['CARRIED_CLOSE_EVERY', 'CLOSING_OUTCOME', 'GATE_EMPTY', 'OUTCOME_TAG_MAX', 'TASK_ID_PREFIX_RE', 'add_task_write', 'carried_close_loop', 'close_carried_stage0s_once', 'close_task_on_verdict', 'existing_task_ids', 'gate_fields_missing', 'project_task_prefix_and_next', 'record_outcome', 'room_gate_of', 'room_outcome', 'task_file_of', 'task_slug_of', 'work_landed_in_base']
