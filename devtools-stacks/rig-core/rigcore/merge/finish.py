"""`rigcore.merge.finish` - `git_finish_branch`, the one advance of the base (`advance_base`) and the salvage/cleanup helpers around it:
a failed fast-forward that leaves untracked, byte-identical files behind, sibling-attempt supersede,
the task-file close-move commands (design section 4.2, step 05 - the merge itself, straight after
merge.policy). The commit a merge lands is built by `merge.squash`."""
import base64
import contextlib
import json
import os
import re
import threading
import time

from rigcore import common as _common
import rigcore.common.basepingate as _basepingate
import rigcore.common.cause as _cause
import rigcore.common.checkpointref as _checkpointref
import rigcore.common.config as _config
import rigcore.common.dispatchnudge as _dispatchnudge
import rigcore.common.mergecode as _code
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.places as _places
import rigcore.common.policylock as _policylock
import rigcore.common.taskfile as _taskfile
import rigcore.common.taskstore as _taskstore
import rigcore.common.treelease as _treelease
import rigcore.common.stageclose as _stageclose
from rigcore import git as _git
import rigcore.merge.dirt as _dirt
import rigcore.merge.policy as _policy
import rigcore.merge.squash as _squash
import rigcore.gate.landing as _landing
import rigcore.common.i18n as _i18n
import rigcore.common.taskconflict as _taskconflict
from rigcore import outcome as _outcome
import rigcore.merge.conflicts as _conflicts
from rigcore import canvas as _canvas
from rigcore import records as _records
from rigcore import roomtask as _roomtask
from rigcore import notify as _notify
from rigcore import serverkit as _serverkit


def _crlf_sh_quote(path):
    """A single path, single-quoted for the shell command lines this file already builds by string
    formatting - matches git_finish_branch's own style, no new import for one call site."""
    return "'" + str(path).replace("'", "'\\''") + "'"


# rig-bridge-2026-09-28-a-failed-fast-forward-leaves-half-a-merge-in-the-owners-tree: three fixes to
# the ff-only path, all sharing one idea - an untracked file that is byte-for-byte what the merge was
# always going to write is never a reason to refuse, and is never a reason to leave a mess behind
# either. `root` and `canon` are the same repository, two mount spellings of it (see
# `test_git_finish_branch_safe_merge.py`'s own header) - either name reads the other's refs and blobs,
# so every helper below takes a single repo path, called with whichever of the two the caller already
# has in scope.
def _target_dirs_for_paths(paths):
    """The set of directories `paths` would be written into, deduplicated, `""` meaning the repo root
    itself. Pure and side-effect free on purpose (acceptance 1) - no shell, no git, so it is testable
    without either."""
    out = set()
    for p in paths or ():
        out.add(os.path.dirname(str(p).replace("\\", "/")))
    return out


def unwritable_target_dirs(repo, paths, timeout=90):
    """Directories under `repo` a merge writing `paths` would need write access to, and that this uid
    cannot write into - checked before `git merge --ff-only` ever runs (acceptance 1). Measured on
    @foundation (rig-bridge-2026-09-28): 15 directories were 0755, root-owned, while 109 writes over
    NFS as a mapped uid - `merge --ff-only` failed part-way through with `Permission denied`, already
    having written some files by the time it did.

    A directory the merge would still have to create does not itself need to already exist and be
    writable - only the nearest existing ancestor does, since that is what git actually opens to
    create the new entry. Returns a sorted list of repo-relative directories ("." for `repo` itself)
    that are not writable - empty when everything the merge would touch already is.
    """
    dirs = _target_dirs_for_paths(paths)
    if not dirs:
        return []
    repo_q = _crlf_sh_quote(repo)
    lines = ["export LC_ALL=C"]
    for d in sorted(dirs):
        rel = d if d else "."
        target = "%s/%s" % (repo, d) if d else repo
        lines.append(
            'd=%s; while [ ! -d "$d" ] && [ "$d" != %s ]; do d=$(dirname "$d"); done; '
            '[ -w "$d" ] || echo "BAD:%s"' % (_crlf_sh_quote(target), repo_q, rel))
    out = _canvas.oh_post("/bash/execute_bash_command", {"command": _common.NL.join(lines), "timeout": timeout}) or {}
    bad = []
    for line in str(out.get("stdout") or "").splitlines():
        if line.startswith("BAD:"):
            bad.append(line.split(":", 1)[1])
    return sorted(set(bad))


def _identical_untracked_paths(repo, ref, paths, timeout=90):
    """Which of `paths` are, right now, an untracked file in `repo` whose content is byte-for-byte
    `ref`'s copy of the same path - shared by both salvage points below (acceptance 2 and 3) so a path
    counts as "the incoming blob" the same way in each: compared through git (`git show ref:path`),
    never assumed from the working tree alone, so a CRLF-rewritten checkout still compares content,
    not raw bytes. A path that does not exist in `repo`, or does not exist at `ref`, or differs, is
    left out - and so is any path this call was never asked about, whatever it looks like on disk.

    A task's own `done/<slug>.md` gets one more chance, ignoring any `## Outcome (rig,` section on
    either side (`TASK_DONE_PATH_RE`) - see its own comment.
    """
    if not paths:
        return []
    lines = ["export LC_ALL=C"]
    ordered = list(paths)
    for i, p in enumerate(ordered):
        local_q = _crlf_sh_quote(os.path.join(repo, p).replace("\\", "/"))
        lines.append(
            'if [ -f %s ]; then '
            'git -C %s show %s:%s 2>/dev/null | cmp -s - %s && echo "SAME:%d"; '
            'fi' % (local_q, _crlf_sh_quote(repo), ref, _crlf_sh_quote(p), local_q, i))
        if TASK_DONE_PATH_RE.match(p):
            # `render_outcome_section()` always separates its own text from whatever came before with
            # a blank line (its own leading `""` entry) - the boundary stripped here is "the blank line,
            # then the marker" (`LN - 2`), or the file is compared whole when it has no such section at
            # all. Line-counted with `grep -n`/`head`, not a `sed` pattern-space trick, so this stays
            # portable to whichever `sh` `execute_bash_command` actually runs.
            lines.append(
                'if [ -f %s ]; then '
                'RIGT=$(mktemp -d); '
                'git -C %s show %s:%s 2>/dev/null > "$RIGT/blob.full"; '
                'LNB=$(grep -n "^## Outcome (rig," "$RIGT/blob.full" | head -1 | cut -d: -f1); '
                'if [ -n "$LNB" ]; then head -n $((LNB - 2)) "$RIGT/blob.full" > "$RIGT/blob"; '
                'else cp "$RIGT/blob.full" "$RIGT/blob"; fi; '
                'LND=$(grep -n "^## Outcome (rig," %s | head -1 | cut -d: -f1); '
                'if [ -n "$LND" ]; then head -n $((LND - 2)) %s > "$RIGT/disk"; '
                'else cp %s "$RIGT/disk"; fi; '
                'cmp -s "$RIGT/blob" "$RIGT/disk" && echo "SAME:%d"; '
                'rm -rf "$RIGT"; '
                'fi' % (local_q, _crlf_sh_quote(repo), ref, _crlf_sh_quote(p),
                        local_q, local_q, local_q, i))
    out = _canvas.oh_post("/bash/execute_bash_command", {"command": _common.NL.join(lines), "timeout": timeout}) or {}
    same_idx = set()
    for line in str(out.get("stdout") or "").splitlines():
        if line.startswith("SAME:"):
            try:
                same_idx.add(int(line.split(":", 1)[1].strip()))
            except ValueError:
                pass
    return [ordered[i] for i in sorted(same_idx)]


def _salvage_identical_untracked(repo, cid, paths, timeout=90):
    """Move `paths` (untracked in `repo`, already confirmed byte-identical to the incoming blob by
    `_identical_untracked_paths`) into a per-room salvage directory instead of leaving them to read as
    overlap (acceptance 2) - the owner never asked for these to be deleted, only for them to stop
    looking like a conflict with work they never did. Returns the paths actually moved."""
    if not paths:
        return []
    salvage_dir = "%s/.merge-salvage/%s" % (repo, str(cid)[:8])
    lines = ["export LC_ALL=C", "mkdir -p %s" % _crlf_sh_quote(salvage_dir)]
    for p in paths:
        src = _crlf_sh_quote(os.path.join(repo, p).replace("\\", "/"))
        dest = _crlf_sh_quote(os.path.join(salvage_dir, p.replace("/", "__")).replace("\\", "/"))
        lines.append('mv %s %s && echo "MOVED:%s"' % (src, dest, p))
    out = _canvas.oh_post("/bash/execute_bash_command", {"command": _common.NL.join(lines), "timeout": timeout}) or {}
    moved = []
    for line in str(out.get("stdout") or "").splitlines():
        if line.startswith("MOVED:"):
            moved.append(line.split(":", 1)[1])
    return moved


def _cleanup_failed_ff(repo, ref, paths, timeout=90):
    """After a `git merge --ff-only` that did not succeed, remove files it had already written into
    `repo` that are still untracked there and byte-identical to `ref`'s copy (acceptance 3) - a
    partial ff-only leaves exactly these behind (evidence: template-project/'s 13 files, byte for
    byte the branch's blob, refused the next attempt as "yours, uncommitted"). A real edit of the
    owner's is never both untracked *and* identical to what the merge would have written, so it is
    never touched here. Returns the paths actually removed."""
    same = _identical_untracked_paths(repo, ref, paths, timeout=timeout)
    if not same:
        return []
    lines = ["export LC_ALL=C"]
    for p in same:
        target = _crlf_sh_quote(os.path.join(repo, p).replace("\\", "/"))
        lines.append("rm -f %s && echo REMOVED:%s" % (target, p))
    out = _canvas.oh_post("/bash/execute_bash_command", {"command": _common.NL.join(lines), "timeout": timeout}) or {}
    removed = []
    for line in str(out.get("stdout") or "").splitlines():
        if line.startswith("REMOVED:"):
            removed.append(line.split(":", 1)[1])
    return removed


# rig-panel-2026-09-27-a-merged-task-leaves-the-open-list: move a task's docs/TASKS file into done/ the moment its merge really lands,
# instead of leaving it to review-server's best-effort catch, which needs a still-live canvas
# conversation carrying the right tags - and a merged room is routinely gone by the time anything
# next asks (imgcrop-01-crlf-drift and jqmd-01-crlf-drift were merged 2026-09-26 and stayed open).
def _task_file_slug_for(cid, project):
    """The `docs/TASKS/<slug>.md` this room's own task names in `project`, or "" - lets
    `git_finish_branch`'s safe-ff path (rig-bridge-writeup-2026-09-28) and `apply_conflict_patch`'s
    own integration-worktree build (rig-bridge-2026-09-28) both name that file as one of "the
    merge's own files" *before* building anything, then move it inside their own integration
    worktree as a follow-up commit - never a direct write against the owner's tree.

    The task is read from the room's own record and from the rooms it continues first (`roomtask.of_room`): an heir's record can lack
    `task` and its canvas tag is gone with the room (pie-js-40, 2026-10-18: merged by an heir, the task file stayed open); the canvas tag
    is the fallback for a room whose records say nothing."""
    row = _records.recall_goal(cid) or {}
    slug = _roomtask.of_room(cid, row)
    if slug and project in (_records.row_projects(row) or []):
        return "" if "/" in slug or ".." in slug else slug
    try:
        conv_tags = (_canvas.oh_get("/conversations/" + str(cid)) or {}).get("tags") or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("merge:", "%s: теги для задачі не прочитались: %s" % (project, str(e)[:100]))
        return ""
    task_slug = str(conv_tags.get("task") or "")
    task_project = str(conv_tags.get("project") or "")
    if not task_slug or task_project != project or "/" in task_slug or ".." in task_slug:
        return ""
    return task_slug


def parents_closed_by(task_slug, checkout):
    """`[(parent id, [stage ids])]`: the open parents the move of `task_slug` into `done/` completes, read in `checkout` (the
    scratch directory `merge.squash` wrote `docs/TASKS` into, before the move) through the sandbox shell - the bridge sees no project directly. `[]` when the
    probe fails: the carried-close thread and the sweep (`review-server --close-finished-parents`) catch what this misses."""
    try:
        out = _canvas.oh_post("/bash/execute_bash_command",
                              {"command": "cd %s && %s" % (checkout, _stageclose.task_facts_script()), "timeout": 60}) or {}
    except Exception as e:                                        # noqa: BLE001
        _common.log("merge:", "%s: task states for the parent close were not read: %s" % (task_slug, str(e)[:100]))
        return []
    open_tasks, done_tasks = _stageclose.read_task_facts(out.get("stdout"))
    if task_slug not in open_tasks:
        return []
    return _stageclose.finished_in(open_tasks, done_tasks, [task_slug])


def _task_close_move_commands(task_slug, ident, message, outcome_text="", parents=(), into=""):
    """The shell fragment `git_finish_branch()` and `apply_conflict_patch()` both use to move a task
    file into `done/` inside the scratch index and directory they already built (`merge.squash`) - appending
    an `## Outcome` section (base64-piped, never a heredoc, so the room's own closing note can hold any
    quote or backtick without breaking the script) into the same commit when `outcome_text` is given,
    and never twice (`grep` against the marker first, same idempotence rule `append_outcome_section()`
    (review-server) keeps). `into`: the shell word of a message file - the move is staged, not committed, and `message` is added to that
    file as a line (the squashed merge commit carries the move, `merge.squash`); without it the move is its own commit."""
    lines = [
        "if [ -f docs/TASKS/%s.md ]; then" % task_slug,
        "  mkdir -p docs/TASKS/done",
        "  git %s mv docs/TASKS/%s.md docs/TASKS/done/%s.md" % (ident, task_slug, task_slug),
    ]
    if outcome_text.strip():
        b64 = base64.b64encode(outcome_text.encode("utf-8")).decode("ascii")
        lines += [
            "  if ! grep -q '^## Outcome (rig,' docs/TASKS/done/%s.md; then" % task_slug,
            "    echo %s | base64 -d >> docs/TASKS/done/%s.md" % (b64, task_slug),
            "    git %s add docs/TASKS/done/%s.md" % (ident, task_slug),
            "  fi",
        ]
    # the open stages whose `parent:` names this task go with it, in the same commit (`taskfile.open_stages_of` does the same
    # for review-server; here it is shell, because this runs in the sandbox - one level, which is what a split makes)
    note = _taskfile.STAGE_CLOSED_NOTE % task_slug
    lines += [
        "  for stage in docs/TASKS/*.md; do",
        "    if [ -f \"$stage\" ] && grep -E -q '^parent:[[:space:]]*.?%s.?[[:space:]]*$' \"$stage\"; then" % task_slug,
        "      mv_to=docs/TASKS/done/$(basename \"$stage\")",
        "      git %s mv \"$stage\" \"$mv_to\" && printf '\\n%%s\\n' '%s' >> \"$mv_to\" && git %s add \"$mv_to\"" % (ident, note, ident),
        "    fi",
        "  done",
    ]
    # the parents whose last open stage this was (`parents_closed_by`) go with it, each with the note that all its stages merged
    for parent, stage_ids in parents:
        lines += [
            "  if [ -f docs/TASKS/%s.md ]; then" % parent,
            "    git %s mv docs/TASKS/%s.md docs/TASKS/done/%s.md && printf '\\n%%s\\n' '%s' >> docs/TASKS/done/%s.md && git %s add docs/TASKS/done/%s.md"
            % (ident, parent, parent, _stageclose.STAGES_DONE_NOTE % ", ".join(stage_ids), parent, ident, parent),
            "  fi",
        ]
    if into:
        lines.append("  printf '\\n%%s\\n' %s >> %s" % (_crlf_sh_quote(message), into))
    else:
        lines.append("  git %s commit -q -m \"%s\"" % (ident, message))
    lines += [
        "  echo ЗАДАЧА-ПЕРЕНЕСЕНА",
        "fi",
    ]
    return lines


# rig-panel-2026-09-27: "it is not clear what to merge in which order" (owner). Exactly one attempt
# of a task must ever land - so the instant *any* of the paths that call `git_finish_branch()`
# (the panel's own button, the automatic review-to-fix loop, auto-merge) actually merges a branch,
# every other still-open attempt of the same task becomes obsolete at once. `task` is the goal
# record's own field (mirrored to/from the conversation's tags by `TAG_FIELDS`, so it is there for
# a panel-dispatched room too, not only a Telegram-dispatched one).
#
# This is legacy-facing: the owner's 2026-09-27 "one branch per task" rule means a *fresh*
# duplicate should no longer be created (`existing_task_branch()`/`continue_task_branch()`,
# review-server, continue the one branch that already exists) - what this still has to catch is
# the fleet's existing pairs, like pie-js-15's 902c23b8/0c6429f5, and the reset path ("з нуля")
# that intentionally starts a new head under the same task id.
def sibling_attempts(cid, row):
    """Other rooms whose own goal record names the same project and task, on a different branch,
    still open - read off disk directly (`*.goal.json`), not off the canvas, so a room that is
    slow to answer or already gone still counts. Never the branch this cid itself holds - that is
    this attempt's own continuation, not a sibling."""
    task = str((row or {}).get("task") or "")
    branch = str((row or {}).get("branch") or "")
    projects = set(_records.row_projects(row) or [])
    if not task or not projects:
        return []
    out = []
    for other_cid, other in _records.iter_goals():
        if other_cid == str(cid):
            continue
        if other.get("review_of"):
            continue                                                # a reviewer room, not an attempt
        if str(other.get("task") or "") != task:
            continue
        if not (set(_records.row_projects(other) or []) & projects):
            continue
        other_branch = str(other.get("branch") or "")
        if not other_branch or other_branch == branch:
            continue                                                # this attempt's own branch, not a sibling
        if _mergetruth.is_merged(other) or _places.superseded_why(other):
            continue
        out.append((other_cid, other))
    return out


def supersede_sibling_attempts(cid, row):
    """Mark every sibling attempt of `cid`'s task obsolete: the card says which room replaced it,
    the project claim it may still hold is freed (dispatch is never blocked by a room nobody will
    return to), a room still running is stopped - and its branch is kept, never deleted, exactly
    like `park`, so an operator who disagrees can still open it. Returns the cids marked.
    """
    cid8 = str(cid)[:8]
    done = []
    for sib_cid, sib_row in sibling_attempts(cid, row):
        try:
            sib_branch = sib_row.get("branch") or ""
            sib_row["superseded_by"] = cid8
            sib_row.pop("branch", None)
            sib_row["parked"] = sib_branch
            _records.save_goal(sib_cid, sib_row)
            _records.card_record_outcome(
                sib_cid, "superseded", "superseded",
                "Замінено спробою %s: її гілка злилась першою. Гілку `%s` лишено як є."
                % (cid8, sib_branch), "bridge")
            try:
                status = (_canvas.oh_get("/conversations/" + sib_cid) or {}).get("execution_status")
            except Exception:                                      # noqa: BLE001
                status = None
            if status in ("running", "idle", "paused", "stuck", "waiting_for_confirmation"):
                try:
                    _canvas.agent_control(sib_cid, "stop")
                except Exception as e:                              # noqa: BLE001
                    _common.log("спроби:", "%s не зупинилась: %s" % (sib_cid[:8], str(e)[:80]))
            freed = _git.release_claims(sib_cid)
            done.append(sib_cid)
            _common.log("спроби:", "%s замінено спробою %s (%s відпущено)"
                % (sib_cid[:8], cid8, ", ".join(freed) or "нічого"))
        except Exception as e:                                      # noqa: BLE001
            _common.log("спроби:", "%s не позначилась замінником: %s" % (sib_cid[:8], str(e)[:100]))
    return done


def generated_paths_for(project):
    """The repo-relative paths this project's merges resolve automatically instead of ever starting a
    resolver room over: `GENERATED_PATHS_DEFAULT`, plus one path per line of
    `<project>/.freellm/generated` - read the same defensive way `hygiene_project_overrides()` reads
    `.freellm/hygiene` (a missing file is not an error, a read failure is not either)."""
    out = list(GENERATED_PATHS_DEFAULT)
    if not project:
        return out
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    try:
        read = _canvas.oh_post("/bash/execute_bash_command",
                       {"command": "cat %s/.freellm/generated 2>/dev/null || true" % root,
                        "timeout": 30}) or {}
    except Exception:                                              # noqa: BLE001
        return out
    for raw in str(read.get("stdout") or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line not in out:
            out.append(line)
    return out


MANIFESTS = ("composer.json", "package.json")
REFRESH_DELAY_S = 30      # the app host reads this tree over a mount: let it see the merged manifest before it hashes it
NOTHING_TO_DO = "nothing for refresh-deps to do"      # sk-run's answer for a library whose lock is committed (or has none)


def refresh_failure(got):
    """Why a `refresh_deps` answer is a failure, or "" when it is not: the app host did not answer, or ran and exited non-zero.
    A library whose lock is committed is refused there as "nothing for refresh-deps to do" - recognised by that text, not by a
    `denied` flag that holds only when the output happens to start with `DENIED:` - and that is not a failure."""
    if got is None:
        return "the app host did not answer"
    text = " ".join(str(got.get("error") or got.get("output") or "").split())
    if NOTHING_TO_DO in text:
        return ""
    if got.get("denied") or got.get("exit_code") != 0:
        return text[-240:] or "exit code %s" % got.get("exit_code")
    return ""


def refresh_deps_after_merge(project, files):
    """A merge into `project` has landed: when it changed the root manifest of a library (components/*, libs/*) the checkout's own
    ignored dependencies are stale.
    * composer.json: have the app host refresh the checkout's `vendor/` with the resolver and image `install` uses for a slot
      (`sk-run refresh-deps`: it keeps the owner's composer.lock as it was and refuses a tree with uncommitted manifest edits or off
      its base branch; a call with an unchanged manifest does nothing there). On a thread, like `follow_demos_after_merge`: the
      install takes minutes and a merge must not wait for it. A failure is ONE notice, never a silent red base.
    * package.json: ONE notice and nothing run. An install re-resolves the canonical `node_modules` every room links to and rewrites
      the owner's lock; that is the owner's by hand.
    Returns the thread, or None when nothing was started (no manifest, or only package.json)."""
    if not _records.is_library_project(project):
        return None
    changed = [name for name in MANIFESTS if name in (files or [])]
    if not changed:
        return None
    leaf = _records.project_leaf(project)
    if "package.json" in changed:
        _notify.say_all("Merge into %s changed its package.json: its canonical node_modules is stale. Refresh it by hand "
                        "(manifest changed in %s; the rig does not touch an owner's lock or the dependencies every room links to)."
                        % (project, leaf))
    if "composer.json" not in changed:
        return None

    def _go():
        time.sleep(REFRESH_DELAY_S)
        why = refresh_failure(_serverkit.sk_post("/refresh-deps", {"app": leaf}, timeout=1900))
        if why:
            _common.log("deps:", "%s: canonical dependencies not refreshed: %s" % (project, why[:160]))
            _notify.say_all("Merge into %s changed its composer.json, but the canonical dependencies could not be refreshed (%s): "
                            "its base run may read red until `sk-run refresh-deps %s` succeeds." % (project, why[:160], leaf))
        else:
            _common.log("deps:", "%s: canonical dependencies are current" % project)
    thread = threading.Thread(target=_go, name="refresh-deps", daemon=True)
    thread.start()
    return thread


def after_merge_landed(project, files, save):
    """What follows a merge that has landed, in the one order that cannot lose it: `save()` writes the goal record (`merged`, the
    head, the ledger line), THEN the dependency refresh is started. Neither may raise: the commit is already on the base, and an
    exception here would be read by the caller as a merge that failed."""
    try:
        save()
    except Exception as e:                                        # noqa: BLE001
        _common.log("merge:", "запис про злиття не зберігся: %s" % str(e)[:80])
    _dispatchnudge.nudge("merge landed")        # the project's lock is free and a task just closed: never raises, never waits on the network
    try:
        refresh_deps_after_merge(project, files)
    except Exception as e:                                        # noqa: BLE001
        _common.log("deps:", "%s: залежності не оновлені: %s" % (project, str(e)[:80]))


def record_merge(row, cid, project, path, shas, why, reason="", base_before=""):
    """Write the merge's ledger line and keep the last few in the goal `row` (`merge_records`); a ledger that cannot be written
    is logged and never undoes a merge that already landed. `base_before`: the base's head the merge was made on."""
    task = _roomtask.of_room(cid, row)
    if not task and _roomtask.is_task_room(row):
        # The refusal (`task_refusal`) stops this before the merge; a room that got here anyway is the loud case, never a quiet success.
        _common.log("merge:", "ERROR %s: merged branch `%s` with no task - its task file stays open" % (str(cid)[:8], row.get("branch")))
    try:
        line = _mergetruth.write_line(_config.MERGE_LEDGER, cid, project, path, shas, row, why, reason, base_before, task=task)
    except Exception as e:                                        # noqa: BLE001
        _common.log("merge:", "%s: запис про злиття не записався: %s" % (str(cid)[:8], str(e)[:80]))
        return None
    row["merge_records"] = (list(row.get("merge_records") or []) + [line])[-5:]
    return line


def gone_branch_result(cid, project, branch, row):
    """`(code, detail)` for a branch the canvas view of `project` does not show. A missing branch is NOT a merged one: `ALREADY` only when
    `common.mergetruth` proves the work is in the base (`git.room_merged_proof`: the branch or a measured head is, or the rig's own merge
    commit is, or a recorded head the room made is), else `MISSING` - the record is kept, no sibling attempt is superseded, and the owner is
    told why (`decide.merge_unblock`) and may say it was merged (`decide` action `mark_merged`). A probe that could not run is `MISSING` too:
    what cannot be shown is not assumed. The one thing that needs no probe is the merge step's own record: a record whose `merged` flag the
    rig's merge set (or git's answer written beside it, `merged_git`) IS the proof - a probe that cannot be answered now (a timeout, an
    unresolved base, a record from before `merged_commit`) must not turn it into a branch that is "missing"."""
    if _mergetruth.is_merged(row):
        _common.log("merge:", "%s: branch %s is gone and the record says it was merged - already merged" % (project, branch))
        _note_missing(cid, "", row)
        return _code.ALREADY, branch
    merged, how = _git.room_merged_proof(project, dict(row or {}, branch=branch), cid)
    if merged:
        _common.log("merge:", "%s: branch %s is gone and the base holds its work (%s) - already merged" % (project, branch, how))
        _note_missing(cid, "", row)
        return _code.ALREADY, branch
    _common.log("merge:", "%s: branch %s is not visible and nothing proves it merged (%s) - kept as missing, not merged"
                % (project, branch, "git said no" if merged is False else "git could not be asked"))
    _note_missing(cid, branch)
    return _code.MISSING, branch


def _note_missing(cid, branch, row=None):
    """Write on the goal record that the owner has a branch to account for (`merge_missing`: its name; "" clears it): the panel and the
    Telegram card read it to offer the "mark merged" action, and `decide.card_act` reads it to refuse that action when nothing is missing."""
    def change(fresh):
        if branch:
            fresh.update(merge_missing=branch, merge_missing_at=time.time())
        else:
            fresh.pop("merge_missing", None)
            fresh.pop("merge_missing_at", None)
    try:
        if branch or (row or {}).get("merge_missing"):
            _records.update_goal(cid, change)
    except Exception as e:                                        # noqa: BLE001 - a note about a missing branch must not hide the answer
        _common.log("merge:", "%s: merge_missing not written: %s" % (str(cid)[:8], str(e)[:80]))


MERGE_ATTEMPTS = 3        # builds of one merge on a base that keeps moving under it (another rig writer committing into it) before it says so
BASE_MOVED = "base_moved"  # `advance_base`'s answer when the base is no longer the head the commit was built on: built again, never shown


def base_head(root, base_name):
    """The base branch's head in `root` (the checkout the advance writes), "" when it cannot be read."""
    out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": "git -C %s rev-parse --verify -q %s 2>/dev/null" % (root, base_name), "timeout": 60}) or {}
    return (str(out.get("stdout") or "").split() or [""])[0]


def _ff_overlap(text):
    """The files git's refused `merge --ff-only` names as "would be overwritten" (tracked-and-modified or untracked), in its order."""
    files, capture = [], False
    for line in str(text or "").splitlines():
        if "would be overwritten" in line:
            capture = True
            continue
        if capture:
            stripped = line.strip()
            if not stripped or stripped.startswith(("Please commit", "Please move", "Aborting")):
                capture = False
                continue
            files.append(stripped)
    return files


def advance_base(project, root, canon, base_name, here, final_sha, old_target, write_targets, cid, branch, note="merge fast-forward", pin=None):
    """Move the base from `old_target` (the head the commit was built on) to `final_sha`, the one advance of both doors (`git_finish_branch`,
    `conflicts.apply_conflict_patch`). `(code, detail)`: `MERGED`; `BASE_MOVED` when the base is no longer `old_target` (the caller builds
    again); `OVERLAP` for a person's uncommitted edit git would overwrite (a room's or the rig's own leftover is saved and cleared, `dirt`);
    `PIN_REFUSED` when the base pin policy no longer confirms this advance (below); `NOT_MERGED` otherwise - including a base pin policy
    LOCK not free within its wait (below), which is not a policy move: the advance is refused with the holder's name, no ref written, and
    the next merge pass gates and advances again. Not checked out: a
    compare-and-swap on the ref. Checked out: `merge --ff-only` in the owner's checkout, which keeps every non-overlapping local edit byte
    for byte.

    `pin`, when given, is the gate's receipt (`basepingate.gate`'s answer: the confirmed pin's facts - the branch and the policy
    revision the merge's landing gate confirmed - or, with the gate on, the confirmed UNPINNED receipt, `{"branch": "", "revision"}`).
    For ANY receipt the advance holds the project's base pin POLICY lock (`rigcore.common.policylock`) from the recheck (below) to the
    ref it writes - the same per-project lock the pin's own CAS (`basepinstore.pin`/`unpin`) holds around its read-modify-write of the
    settings store - so a policy move cannot land between the advance's re-read of the store and its ref write, and the advance's
    write cannot land between the policy's read and its write. The advance takes it INSIDE the merge's tree lease (the merge holds the
    tree lease for its whole run), and the CAS never takes a tree lease: every path takes the locks in one order - the tree lease first,
    this one second, the settings store's writer lock last - and there is no cycle to deadlock on. An EMPTY `pin` is the gate's answer
    for OFF only - explicit off stays the legacy advance (the store not even read, the lock not taken); a confirmed unpinned project
    carries its receipt, and the advance rechecks the revision it carries before it writes (a pin that landed between the gate and the
    write is a refusal)."""
    if not pin:
        return _advance_unlocked(project, root, canon, base_name, here, final_sha, old_target,
                                 write_targets, cid, branch, note, pin)
    try:
        with _policylock.policy_held(project, minutes=_policylock.ADVANCE_HOLD_FOR):
            return _advance_unlocked(project, root, canon, base_name, here, final_sha, old_target,
                                     write_targets, cid, branch, note, pin)
    except _policylock.PolicyBusy as error:
        _common.log("merge:", "%s: the base pin policy lock is held (%s) - the advance is refused, the next pass retries"
                    % (project, str(error.holder)[:60]))
        return _code.NOT_MERGED, "the base pin policy is locked (%s) - the advance is refused, it is tried again on the next merge pass" % str(error.holder)[:60]


def _advance_unlocked(project, root, canon, base_name, here, final_sha, old_target, write_targets, cid, branch, note, pin):
    """The advance itself - its caller `advance_base` holds the project's policy lock for a confirmed pin (the module says the order it
    keeps with the tree lease and why the lock matters), and asks nothing else.

    `pin`, when given, is the gate's receipt (the confirmed pin's facts, or the confirmed UNPINNED receipt - `{"branch": "", "revision"}`).
    Immediately before the advance writes, `basepingate.recheck` re-reads the store fresh and refuses (`PIN_REFUSED`, nothing written, no
    retry) when the policy moved in the meantime - a re-pin, another branch, an unpin, a pin that landed over a receipt that confirmed
    unpinned, a store that no longer reads clean. That is a POLICY move, not a base move: `BASE_MOVED` (the ref itself moved, answered by
    the compare-and-swap below and rebuilt on) is what the advance retries; a policy move is what it refuses. An EMPTY `pin` is the gate's
    answer for OFF only - there is no policy to recheck, and the advance is the legacy one (the store not even read)."""
    if pin:
        ok, why = _basepingate.recheck(project, base_name, pin)
        if not ok:
            _common.log("merge:", "%s: base pin recheck refused the advance: %s" % (project, why))
            return _code.PIN_REFUSED, why
    if here and here != base_name:
        adv = _canvas.oh_post("/bash/execute_bash_command",
                              {"command": "export LC_ALL=C; git -C %s update-ref refs/heads/%s %s %s 2>&1; echo \"RC:$?\""
                               % (canon, base_name, final_sha, old_target), "timeout": 60}) or {}
        atext = str(adv.get("stdout") or "") + str(adv.get("stderr") or "")
        if "RC:0" in atext.split():
            return _code.MERGED, "update-ref, %s не в чекауті" % base_name
        now = base_head(root, base_name)
        if now and now != old_target:
            return BASE_MOVED, now
        return _code.NOT_MERGED, "update-ref не пройшов: %s" % " ".join(atext.split())[:160]
    now = base_head(root, base_name)
    if now and now != old_target:
        return BASE_MOVED, now
    # a directory this uid cannot write into is refused by name before git writes anything (@foundation, 2026-09-28: 0755 root-owned
    # directories over NFS, and a fast-forward that failed half way)
    bad_dirs = unwritable_target_dirs(root, write_targets)
    if bad_dirs:
        return _code.NOT_MERGED, "каталоги без права запису: %s" % ", ".join(bad_dirs[:12])
    # the advance writes these files into the owner's checkout: the ledger says so first, so a half-done advance's leftovers read as the
    # rig's own (`tool`), saved and cleared - never as somebody's edit
    _dirt.record_writes(project, sorted(write_targets), "tool", cid=cid, note=note)

    def _run_ff():
        out = _canvas.oh_post("/bash/execute_bash_command",
                              {"command": "export LC_ALL=C; git -C %s %s merge --ff-only %s 2>&1; echo \"RC:$?\""
                               % (root, _squash.IDENT, final_sha), "timeout": 180}) or {}
        text = str(out.get("stdout") or "") + str(out.get("stderr") or "")
        return ("RC:0" in text.split()), text

    done, ftext = _run_ff()
    overlap_files = []
    if not done:
        # One retry, after the files git named are dealt with: an untracked file that is byte for byte the incoming one is moved to the
        # salvage directory; a room's or the rig's own leftover is saved as a patch and cleared; a person's change ends it here.
        overlap_files = _ff_overlap(ftext)
        same = _identical_untracked_paths(root, final_sha, overlap_files) if overlap_files else []
        moved = _salvage_identical_untracked(root, cid, same) if same else []
        if moved:
            _common.log("merge:", "%s: ff-only назвав untracked %s, ідентичні гілці - прибрано в salvage" % (project, ", ".join(moved)))
        remaining = sorted(set(overlap_files) - set(moved))
        if overlap_files and (not remaining or _dirt.clear_blocked(project, root, cid, branch, remaining)):
            done, ftext = _run_ff()
            overlap_files = _ff_overlap(ftext) if not done else []
        else:
            overlap_files = remaining
    if done:
        return _code.MERGED, ""
    if overlap_files:
        return _code.OVERLAP, _dirt.say_dirt(project, _dirt.attribute_dirt(project, root, overlap_files, cid, branch), overlap_files)
    # whatever the failed attempt already wrote, still untracked and byte for byte the incoming copy, goes: the next attempt sees the tree as
    # it was (template-project/, 13 files, 2026-09-28)
    removed = _cleanup_failed_ff(root, final_sha, write_targets)
    if removed:
        _common.log("merge:", "%s: після невдалого ff-only прибрано залишені файли: %s" % (project, ", ".join(removed)))
    now = base_head(root, base_name)
    if now and now != old_target:
        return BASE_MOVED, now
    return _code.NOT_MERGED, " ".join(ftext.split())[:200]


def _conflict_result(cid, project, branch, title, conflict_files):
    """`(code, detail)` for a squash that conflicts on `conflict_files`: the resolver room is asked once per (branch, base) key - an entry
    already in hand answers - and when none starts the room's reconcile round takes it (`cause.open_merge_conflicts`). The branch stays."""
    bconf = " ".join(conflict_files)
    key = _conflicts.conflict_dispatch_key(project, branch)
    fresh_row = _records.recall_goal(cid) or {}
    conflicts = dict(fresh_row.get("conflicts") or {})
    entry = dict(conflicts.get(project) or {})
    # a `pending` entry with no resolver room is NOT "still working" (2e79ccc0, 2026-10-24): it is asked again
    if entry.get("key") == key and (_cause.conflict_in_hand(entry) or entry.get("state") == "rejected"):
        state_word = {"pending": "розв'язувач ще працює", "proposed": "пропозиція вже чекає",
                      "rejected": "пропозицію вже відхилено"}[entry["state"]]
        _common.log("merge:", "%s конфлікт у %s, стан %s - не дублюю" % (project, bconf, entry["state"]))
        return _code.CONFLICT, "розійшлись: %s (%s)" % (bconf, state_word)
    if _landing.conflict_state(fresh_row, project, conflict_files, "") == _taskconflict.TASK_DONE_STATE:
        # the task is done on the base already (its own done/ file conflicts): nothing to resolve - no resolver, no round; the task-done sweep
        # (`superseded.run_done`) closes the room and keeps its branch
        conflicts[project] = {"key": key, "files": list(conflict_files), "state": _taskconflict.TASK_DONE_STATE}
        _records.update_goal(cid, lambda fresh: fresh.update(conflicts=dict(fresh.get("conflicts") or {}, **{project: conflicts[project]})) or fresh)
        _common.log("merge:", "%s: conflict in %s - the task is already done on the base: no resolver, the branch is closed as done" % (project, bconf))
        return _code.CONFLICT, _i18n.t("merge.conflict_task_done", files=bconf)
    conflicts[project] = {"key": key, "files": list(conflict_files), "state": "pending"}
    fresh_row["conflicts"] = conflicts
    _records.save_goal(cid, fresh_row)
    rcid = _conflicts.dispatch_conflict_resolver(cid, project, branch, title, list(conflict_files), key)

    def mark(fresh):
        held = dict(fresh.get("conflicts") or {})
        held[project] = dict(held.get(project) or {}, **({"rcid": rcid} if rcid else {"state": "unstarted"}))
        fresh["conflicts"] = held
    _records.update_goal(cid, mark)
    if rcid:
        _common.log("merge:", "%s конфлікт у %s - розв'язувач %s поставлений" % (project, bconf, str(rcid)[:8]))
        return _code.CONFLICT, "розійшлись: %s - поставив розв'язувача %s" % (bconf, str(rcid)[:8])
    _common.log("merge:", "%s: conflict in %s, the resolver did not start - the branch stays, the room gets a reconcile round" % (project, bconf))
    return _code.CONFLICT, "розійшлись: %s" % bconf


def _land_squash(cid, project, root, canon, branch, base_name, here, title, why, row, task_slug, diffstat, write_targets, pin=None):
    """Build the task's ONE squashed commit on the base's head as it is now and advance the base to it (`merge.squash`: a scratch index, no
    checkout); a base that moved meanwhile is built on again, `MERGE_ATTEMPTS` times. `pin` is the landing gate's confirmed pin facts,
    carried to the advance's own recheck (`advance_base`). `{code, detail, sha, branch_head, base, autogen}`; the scratch directory is
    removed."""
    generated = generated_paths_for(project)
    store = _taskfile.cut_over(canon)                        # design C5: a cut-over project's bookkeeping stays in the store
    strip = (["docs/TASKS", "docs/plans/PLAN-%s*" % task_slug] if store and task_slug else (["docs/TASKS"] if store else ()))
    scratch = _squash.scratch_dir("merge", cid, project)

    def prune():
        _canvas.oh_post("/bash/execute_bash_command", {"command": _squash.prune_script(scratch), "timeout": 60})

    moved_to = ""
    for attempt in range(1, MERGE_ATTEMPTS + 1):
        old_target = base_head(root, base_name)
        if not old_target:
            return {"code": _code.NOT_MERGED, "detail": "не визначив голову базової гілки (%s)" % base_name}
        built = _canvas.oh_post("/bash/execute_bash_command",
                                {"command": _squash.build_script(canon, scratch, old_target, branch, generated, task_slug, strip=strip), "timeout": 300}) or {}
        btext = str(built.get("stdout") or "") + str(built.get("stderr") or "")
        got = _squash.read_build(btext)
        if got["added"] != "0":
            prune()
            _common.log("merge:", "%s: інтеграційне дерево не створилось: %s" % (project, " ".join(btext.split())[:160]))
            return {"code": _code.NOT_MERGED, "detail": "інтеграційне дерево не створилось: %s" % " ".join(btext.split())[:180]}
        if got["conflicts"]:
            prune()
            code, detail = _conflict_result(cid, project, branch, title, [f for f in got["conflicts"].split() if f])
            return {"code": code, "detail": detail}
        if not got["done"] or not got["head"]:
            prune()
            return {"code": _code.NOT_MERGED, "detail": "squash не зібрався: %s" % " ".join(btext.split())[:160]}
        if got["autogen"]:
            _common.log("merge:", "%s: конфлікт лише у згенерованих файлах або файлах задач (копія бази), розв'язав автоматично: %s" % (project, got["autogen"]))
        ref = _squash.archive_ref(task_slug, branch, cid)
        rooms = [str(cid)] + ([str(row.get("inherit_of"))] if row.get("inherit_of") else [])
        text = _squash.message(task_slug or _policy.readable_subject(cid, branch, title), title, rooms, branch, got["head"], ref, why)
        move = []
        outcome_fields = None
        if task_slug:
            outcome_fields = {
                "how": "merged as one squashed commit; the room's commits are kept as %s" % ref,
                "target_branch": base_name, "rooms": [r[:8] for r in rooms], "diffstat": diffstat, "test_summary": why,
                "review_verdict": row.get("review_verdict") or "", "reviewer": row.get("review_verdict_model") or "",
                "closing_note": row.get("outcome_note") or "",
            }
            outcome_text = _outcome.render_outcome_section(outcome_fields)
        if task_slug and not store:                         # a cut-over project's close is a store commit (C5), not a move on the base
            move = _task_close_move_commands(task_slug, _squash.IDENT, _squash.MERGED_LINE % task_slug, outcome_text,
                                             parents_closed_by(task_slug, _squash.scratch_tree(scratch)), into='"$RIGMSG"')
        committed = _canvas.oh_post("/bash/execute_bash_command",
                                    {"command": _squash.commit_script(canon, scratch, old_target, text, move), "timeout": 120}) or {}
        ctext = str(committed.get("stdout") or "") + str(committed.get("stderr") or "")
        final_sha = _squash.read_commit(ctext)
        if not final_sha:
            prune()
            return {"code": _code.NOT_MERGED, "detail": "коміт злиття не створився: %s" % " ".join(ctext.split())[:160]}
        if "ЗАДАЧА-ПЕРЕНЕСЕНА" in ctext:
            _common.log("merge:", "%s: задачу %s перенесено в done/ (в тому ж коміті)" % (project, task_slug))
        code, detail = advance_base(project, root, canon, base_name, here, final_sha, old_target, write_targets, cid, branch, pin=pin)
        prune()
        if code == BASE_MOVED:
            moved_to = detail
            _common.log("merge:", "%s: %s moved %s -> %s while the merge was built - building again (%d of %d)"
                        % (project, base_name, old_target[:8], str(detail)[:8], attempt, MERGE_ATTEMPTS))
            continue
        if code != _code.MERGED:
            _common.log("merge:", "%s: the advance refused: %s" % (project, " ".join(str(detail).split())[:160]))
            return {"code": code, "detail": detail}
        archived = _canvas.oh_post("/bash/execute_bash_command",
                                   {"command": "git -C %s update-ref %s %s 2>&1; echo \"RC:$?\"" % (canon, ref, got["head"]), "timeout": 60}) or {}
        if "RC:0" not in str(archived.get("stdout") or "").split():
            _common.log("merge:", "%s: the branch head %s was NOT archived as %s: %s"
                        % (project, got["head"][:12], ref, " ".join(str(archived.get("stdout") or "").split())[:120]))
        else:
            _checkpointref.drop_checkpoints(_checkpointref.canvas_runner(canon, _canvas.oh_post), cid)       # the task is done: its checkpoint refs go
        _common.log("merge:", "%s: %s landed as %s on %s (one commit; the branch kept as %s)" % (project, branch, final_sha[:12], base_name, ref))
        out = {"code": _code.MERGED, "detail": detail, "sha": final_sha, "branch_head": got["head"], "base": old_target,
               "autogen": got["autogen"]}
        if store and task_slug:                             # C5: merge and close are two ref updates; the store's is this one
            close_sha, close_why = _taskstore.close_task(canon, project, task_slug, branch=branch, merge_sha=final_sha, cid=cid,
                                                    outcome=outcome_fields, base=base_name)
            if not close_sha:
                _common.log("merge:", "%s: the task %s merged, but its store close did not go: %s "
                            "(the state model reads it as merged; the sweep closes it)" % (project, task_slug, close_why[:160]))
            else:
                out["closed"] = close_sha[:12]
                _common.log("merge:", "%s: task %s closed in the store (%s)" % (project, task_slug, close_sha[:12]))
        return out
    return {"code": _code.NOT_MERGED,
            "detail": "%s рухалась під час злиття %d рази поспіль (тепер %s) - натисни «злити» ще раз" % (base_name, MERGE_ATTEMPTS, str(moved_to)[:12])}


@_records.rig_step("merge", ttl_s=1800)      # its calls total a few minutes: a stamp that outlives a dead process by half an hour at most
def git_finish_branch(cid, projects, branch, title, source=""):
    """Merge the task's branch into its base as ONE squashed commit (`merge.squash`: the work and the task file's move, the room's commits
    kept as `refs/rig/merged/<task>/<cid8>`) and release the project. We do not "fix" a conflict: the branch is kept and the resolver
    room (or the room's reconcile round) is asked - pulling somebody else's changes apart by guesswork is worse than stopping. A conflict
    only in paths `generated_paths_for()` names takes the base's copy. A base that moves while the commit is built is built on again.

    THE merge function: the panel button, the Telegram button, auto-merge and the fix loop all end here (`source` names which),
    the gate (`merge_allowed`) is asked here, and every merge that lands leaves one line in the merge ledger and in the goal
    record (`rigcore.common.mergetruth`) - the gate state it passed, its head, its commits. `apply_conflict_patch` is the one
    other door and asks the same gate and writes the same line.

    Every project's canonical tree is leased for the whole merge (`rigcore.common.treelease`, design 2026-10-25, 4.3): a project sync that holds
    it is not waited for - the result is `TREE_BUSY` with the seconds left, nothing was touched, and the next pass (the automatic merge's, or the
    owner's next press) tries again.
    """
    with contextlib.ExitStack() as leases:
        for project in sorted(set(projects or [])):
            try:
                leases.enter_context(_treelease.held(os.path.join(_config.projects_root(), project), minutes=MERGE_LEASE_FOR))
            except _treelease.TreeBusy as busy:
                _common.log("merge:", "%s: %s" % (project, busy))
                return [(p, _code.TREE_BUSY, str(busy)) for p in (projects or [])]
        return _git_finish_branch_locked(cid, projects, branch, title, source)


MERGE_LEASE_FOR = 30                # a merge's lease if its process dies; the merge step's own stamp lives 1800 s (rig_step above)


class _Merge:
    """What `_git_finish_branch_locked` hands to the function that finishes one project: the call's own arguments, what the gate and the record
    said (`why`, `row_now`, `head_now`), the answer list and the set of merged projects it fills, and `room_stopped` - one stop per room per
    merge, however many projects it has (None not asked, else the canvas's confirmed answer)."""

    def __init__(self, cid, branch, title, source, why, row_now, head_now, results, merged_projects, room_stopped):
        self.cid, self.branch, self.title, self.source, self.why = cid, branch, title, source, why
        self.row_now, self.head_now, self.results, self.merged_projects, self.room_stopped = row_now, head_now, results, merged_projects, room_stopped
        self.root = self.canon = self.base_name = self.here = self.dirty = self.crdiff_ok = self.crdiff_cached_ok = self.crlf_note = None
        self.bhead = self.final_sha = self.merge_files = self.old_target = self.short_sha = None


def _read_tree(d, project):
    """The first step of one project: the branch is looked for (a missing one is answered by `gone_branch_result`), the tree's state, its base and its
    uncommitted work are read, and CR-only drift is restored. None when the project's answer is given (appended to `d.results`), else `d` with `root`,
    `canon`, `base_name`, `here`, `dirty`, `crdiff_ok`, `crdiff_cached_ok` and `crlf_note` on it."""
    cid, branch, row_now, results = d.cid, d.branch, d.row_now, d.results
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    canon = _records.project_on_host(project)
    # The branch may be gone because it was merged earlier (then the base proves it) or because something removed it - a
    # force-delete, a wrong project-root spelling, a mount the sandbox does not see. Only the first is "already merged".
    try:
        alive = _canvas.oh_post("/bash/execute_bash_command",
                        {"command": "git -C %s rev-parse --verify --quiet %s >/dev/null 2>&1 && echo yes || echo no" % (root, branch), "timeout": 60}) or {}
        exists = "yes" in str(alive.get("stdout") or "")
    except Exception:                                        # noqa: BLE001
        exists = True
    if not exists:
        code, detail = gone_branch_result(cid, project, branch, row_now)
        results.append((project, code, detail))
        return
    # rig-bridge-writeup-2026-09-28: the merge is built away from the owner's tree - a scratch index of our own
    # (`merge.squash`, no checkout), never the main checkout. We only read `root` here
    # (its base branch, its current branch, its uncommitted state) - nothing in it is switched,
    # reset or stashed at this stage.
    crlf_note = ""
    try:
        state = _canvas.oh_post("/bash/execute_bash_command",
                        {"command": _common.NL.join([
                            "export LC_ALL=C",
                            "cd %s" % root,
                            _git.base_branch_cmd(root),
                            'echo "БАЗА:$BASE"',
                            'echo "ТУТ:$(git branch --show-current)"',
                            'echo "СТАТУС-СТАРТ"',
                            "git status --porcelain",
                            'echo "СТАТУС-КІНЕЦЬ"',
                            'git diff --ignore-cr-at-eol --quiet; echo "CRDIFF:$?"',
                            'git diff --cached --ignore-cr-at-eol --quiet; echo "CRDIFFCACHED:$?"',
                        ]), "timeout": 90}) or {}
        here, base_name, dirty, crdiff_ok, crdiff_cached_ok, in_status = "", "", [], False, False, False
        for line in str(state.get("stdout") or "").splitlines():
            if line.startswith("БАЗА:"):
                base_name = line.split(":", 1)[1].strip()
            elif line.startswith("ТУТ:"):
                here = line.split(":", 1)[1].strip()
            elif line.strip() == "СТАТУС-СТАРТ":
                in_status = True
            elif line.strip() == "СТАТУС-КІНЕЦЬ":
                in_status = False
            elif line.startswith("CRDIFF:"):
                crdiff_ok = line.split(":", 1)[1].strip() == "0"
            elif line.startswith("CRDIFFCACHED:"):
                crdiff_cached_ok = line.split(":", 1)[1].strip() == "0"
            elif in_status and line.strip():
                dirty.append(line)
    except Exception as e:                                   # noqa: BLE001
        # Failing to read the tree's state is not "the tree is clean" - the unknown does not count as safe.
        results.append((project, _code.NO_STATE, str(e)[:80]))
        _common.log("merge:", "%s стан дерева не прочитався: %s" % (project, str(e)[:80]))
        return
    if not base_name:
        results.append((project, _code.NOT_MERGED, "базової гілки не визначив"))
        _common.log("merge:", "%s: базової гілки не визначив" % project)
        return
    # CR-only drift (rig-apphost-2026-09-27) is restored here, before anything is measured against
    # it - a stray line-ending rewrite must not itself look like an overlap with the branch, nor
    # like a real refusal at the ff-only step below. A real edit is never touched: it stays the
    # owner's, in their own tree, whatever this merge decides.
    if dirty:
        safe, restore_paths = _policy.crlf_only_dirt(dirty, crdiff_ok, crdiff_cached_ok)
        if safe and restore_paths:
            quoted = " ".join(_crlf_sh_quote(p) for p in restore_paths)
            fix = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": "cd %s && git checkout -- %s && git status --porcelain"
                           % (root, quoted), "timeout": 60}) or {}
            still_dirty = [r for r in str(fix.get("stdout") or "").splitlines() if r.strip()]
            if still_dirty:
                detail = ("дерево на %s, незакомічене: %s"
                         % (here or "?", ", ".join(d.strip()[:40] for d in still_dirty)))
                _common.log("merge:", "%s відмова (CR-відновлення не дало чистого дерева): %s" % (project, detail))
                results.append((project, _code.DIRTY, detail))
                return
            crlf_note = "crlf-only відновлено: %s" % ", ".join(restore_paths)
        elif safe:
            crlf_note = "лише реген. untracked-файли (CR-only)"
        if crlf_note:
            _common.log("merge:", "%s %s" % (project, crlf_note))
    d.root, d.canon, d.base_name, d.here, d.dirty = root, canon, base_name, here, dirty
    d.crdiff_ok, d.crdiff_cached_ok, d.crlf_note = crdiff_ok, crdiff_cached_ok, crlf_note
    return d


def _landing_pin(project, base_name, results):
    """Check the canonical checkout before any writes and keep the policy receipt for the final advance."""
    pin_ok, pin_why, pin = _basepingate.gate(project, os.path.join(_config.projects_root(), project))
    if pin_ok:
        pin_ok, pin_why = _basepingate.target_check(project, base_name, pin)
    if not pin_ok:
        _common.log("merge:", "%s: base pin refusal: %s" % (project, pin_why))
        results.append((project, _code.PIN_REFUSED, pin_why))
    return pin_ok, pin


def _land_project(d, project):
    """Check for overlapping owner edits, squash the task onto the base, and append the result."""
    cid, branch, title, why, row_now, results, merged_projects = d.cid, d.branch, d.title, d.why, d.row_now, d.results, d.merged_projects
    root, canon, base_name, here, dirty = d.root, d.canon, d.base_name, d.here, d.dirty
    crdiff_ok, crdiff_cached_ok, crlf_note = d.crdiff_ok, d.crdiff_cached_ok, d.crlf_note
    pin_ok, pin = _landing_pin(project, base_name, results)
    if not pin_ok:
        return
    # rig-bridge-writeup-2026-09-28: main-tree cleanliness is no longer a merge condition by
    # itself - only a file both the branch and the owner's own real, uncommitted work touch is.
    # `owner_merge_overlap` already asked this before we got here (`merge_allowed`); this re-asks
    # it against the current tree, so a race between that check and this run still refuses named,
    # not silently. Nothing has been built yet - refusing here touches nothing at all.
    real_dirty = _policy.owner_real_dirt(dirty, crdiff_ok, crdiff_cached_ok)
    task_slug = _task_file_slug_for(cid, project)
    diffed = _canvas.oh_post("/bash/execute_bash_command",
                     {"command": _common.NL.join([
                         "export LC_ALL=C",
                         "git -C %s diff --name-only %s 2>/dev/null" % (root, _git.diff_range(branch, base_name)),
                         'echo "===БАЗА-SHA==="',
                         "git -C %s rev-parse %s 2>/dev/null" % (canon, base_name),
                         'echo "===СТАТИСТИКА==="',
                         # rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done: the
                         # same "N files changed, +A/-D" line the Outcome section below reports -
                         # one extra `echo` in a round trip this call already makes, not a new one.
                         "git -C %s diff --shortstat %s 2>/dev/null" % (root, _git.diff_range(branch, base_name)),
                     ]), "timeout": 90}) or {}
    raw = str(diffed.get("stdout") or "")
    files_part, _, rest = raw.partition("===БАЗА-SHA===")
    sha_part, _, stat_part = rest.partition("===СТАТИСТИКА===")
    merge_files = [ln.strip() for ln in files_part.splitlines() if ln.strip()]
    old_target = (sha_part.strip().split() or [""])[0]
    merge_diffstat = stat_part.strip()
    if not old_target:
        results.append((project, _code.NOT_MERGED, "не визначив голову базової гілки (%s)" % base_name))
        _common.log("merge:", "%s: голову %s не визначив" % (project, base_name))
        return
    candidate_files = set(merge_files)
    if task_slug:
        candidate_files.add("docs/TASKS/%s.md" % task_slug)
    overlap = sorted(set(real_dirty) & candidate_files)
    if overlap:
        # acceptance 2 (rig-bridge-2026-09-28): an untracked file at one of these paths whose
        # content is already the branch's own copy is not overlap - it is moved aside into a
        # salvage directory (never deleted: the owner never asked for it to go away, only for it
        # to stop blocking a merge it was never in conflict with) and the merge proceeds.
        untracked = {ln[3:].strip() for ln in dirty if ln[:2] == "??"}
        untracked_overlap = [p for p in overlap if p in untracked]
        if untracked_overlap:
            same = _identical_untracked_paths(root, branch, untracked_overlap)
            if same:
                moved = _salvage_identical_untracked(root, cid, same)
                if moved:
                    _common.log("merge:", "%s: untracked, ідентичні гілці %s, прибрано в salvage: %s"
                        % (project, branch, ", ".join(moved)))
                overlap = sorted(set(overlap) - set(moved))
    if overlap:
        # rig-bridge-2026-10-08-uncommitted-changes-say-who-made-them: name who wrote each file; what a
        # room or tool left behind is saved as a patch and cleared (never discarded unsaved), only what a
        # person - or nobody we can name - wrote still waits, with the writer in the sentence.
        writers = _dirt.attribute_dirt(project, root, overlap, cid, branch)
        freed, _kept = _dirt.free_agent_leftovers(project, root, cid, branch, overlap, writers,
                                                  _dirt.dirt_codes(dirty))
        overlap = sorted(set(overlap) - set(freed))
        if overlap:
            detail = _dirt.say_dirt(project, writers, overlap[:12])
            results.append((project, _code.OVERLAP, detail))
            _common.log("merge:", "%s відмова (перетин): %s" % (project, detail))
            return
    _git.git_commit_task([project], title, cid=cid, extra="Гілка %s. Прогін: %s" % (branch, why))
    # The task lands as ONE squashed commit on the base as it is now (`merge.squash`), built with a scratch index and no checkout: the
    # owner's checkout is never switched, reset or stashed. A base that moved before the advance (another rig writer committed into it)
    # is not a refusal: the commit is built again on the new head, at most MERGE_ATTEMPTS times.
    write_targets = set(candidate_files) | ({"docs/TASKS/done/%s.md" % task_slug} if task_slug else set())
    landed = _land_squash(cid, project, root, canon, branch, base_name, here, title, why, row_now, task_slug,
                          merge_diffstat, write_targets, pin=pin)
    if landed["code"] != _code.MERGED:
        results.append((project, landed["code"], landed["detail"]))
        return
    final_sha, bhead, old_target, bautogen = landed["sha"], landed["branch_head"], landed["base"], landed["autogen"]
    short_sha = final_sha[:12]
    detail_out = short_sha
    if crlf_note:
        detail_out = "%s (%s)" % (detail_out, crlf_note)
    if bautogen:
        detail_out = "%s (згенеровані файли розв'язано автоматично: %s)" % (detail_out, bautogen)
    if landed["detail"]:
        detail_out = "%s (%s)" % (detail_out, landed["detail"])
    results.append((project, _code.MERGED, detail_out))
    merged_projects.add(project)
    d.bhead, d.final_sha, d.merge_files, d.old_target, d.short_sha = bhead, final_sha, merge_files, old_target, short_sha
    return d


def _record_and_remove(d, project):
    """The last step of one project: the merge recorded with the head that was merged, the room stopped before its tree goes, and the tree, the
    branch and the claim removed (the checkout is really gone, or the owner hears it is not). `d.room_stopped` is written back."""
    cid, branch, source, why, head_now, room_stopped = d.cid, d.branch, d.source, d.why, d.head_now, d.room_stopped
    root, bhead, final_sha, merge_files, old_target, short_sha = d.root, d.bhead, d.final_sha, d.merge_files, d.old_target, d.short_sha
    # We record the head that was merged and master's commit — without them the next press has nothing to
    # tell "done" from "it did not work" by.
    def _save_merged(project=project, head_now=head_now, short_sha=short_sha, bhead=bhead, final_sha=final_sha, old_target=old_target):
        done_row = _records.recall_goal(cid) or {}
        done_row["merged"] = True
        done_row.pop("merge_missing", None)                    # a branch that was missing and is merged now is not missing any more
        done_row["merged_head"] = head_now or _git.branch_head(cid, project)
        done_row["merged_commit"] = short_sha
        done_row.setdefault("merged_commits", {})[project] = short_sha
        record_merge(done_row, cid, project, source or "bridge", [bhead, final_sha], why, base_before=old_target)
        _records.save_goal(cid, done_row)
    after_merge_landed(project, merge_files, _save_merged)
    # After a squash git does not see the merge, so `-d` will refuse. We delete with `-D`, but only after
    # master has really moved — otherwise this is destroying work.
    # We release the tree first and only then delete the branch: `branch -D` refuses while the branch is
    # checked out somewhere, and the deletion used to come first — so master moved, the work landed, and the
    # branch stayed and looked like a failed merge.
    # The test database is cleaned up by `sk-worktree gc` on the application host — there is no docker here.
    # rig-bridge-55: `worktree` is written in exactly one place - inside `if rebased:` on the
    # native-tree creation path - so a room whose rebase never ran, or whose row predates that
    # write, carries no such key, and this release used to be skipped outright: `branch -D`
    # below then refused "used by" against a tree still registered and checked out, the same
    # symptom fc85911 closed for the other of the two ways the tree is found.
    # drop_empty_branch() needs no such field - the server always names a task's tree
    # WORKTREE_ROOT/<cid>, which is not a guess, it is how the tree was made. Same derivation,
    # used here as the fallback; the goal record's own field, where present, is still preferred.
    # Measured live: room 14d01450 (pie-js-15) has exactly this gap - a registered worktree,
    # confirmed via `git worktree list`, and no `worktree` key in its goal record.
    home = (_records.recall_goal(cid) or {}).get("worktree") or ("%s/%s" % (_config.WORKTREE_ROOT, cid))
    cleanup = []
    # stop-before-remove (2026-10-14): the merged room is stopped BEFORE its tree goes. Its conversation used to run on over a
    # deleted working_dir, every hook failed to start, and it wrote the project's canonical tree. rig-room-2026-10-19: and a stop the
    # canvas does not confirm keeps the tree (`room_stopped` False): the work has landed, the tree can wait for `rig-worktree-gc`.
    if home and room_stopped is None:
        room_stopped = _canvas.stop_before_removal(cid, who="merge")
    if home and not room_stopped:
        _common.log("merge:", "%s: room %s still running after the stop - its tree %s is kept" % (project, str(cid)[:8], home))
        home = ""
    if home:
        # Through CANON_ROOT rather than through the canvas directory: a tree is bound to the repository by two
        # absolute paths, and they are written canonically. The same directory under another string, and git
        # refuses: "does not point back to .git/worktrees/...", and branch -D refuses after it.
        canon = _records.project_on_host(project)
        # rig-bridge-43: the checkout by its own name. `home` is the tree's ROOT and the
        # directory inside it is the project's last segment, not the whole project name.
        # rig-bridge-45: and in the spelling git wrote down. `home` is a WORKTREE_ROOT
        # (`/workspace/...`) path while the registration names CANON_ROOT; git matches a
        # worktree by the string it recorded, so this used to answer "is not a working tree"
        # for every project, slashed or not, and the `branch -D` below then refused with
        # "used by" - the merged work landed and its branch stayed behind looking like a
        # failure. Measured on probe rooms f4983ff8 (libs/@foundation) and 985a9339 (vicus).
        host_home = _records.worktree_on_host(str(home).rstrip("/"))
        cleanup.append(_git.unlock_tree_script(canon, _records.tree_checkout(host_home, project)).strip())
        cleanup.append("git -C %s worktree remove --force %s 2>&1 | tail -1"
                       % (canon, _records.tree_checkout(host_home, project)))
        # rig-host-2026-09-29-a-prune-from-one-path-view-kills-another-views-worktrees: never a
        # bare `git worktree prune` on `canon` - see rigcore.git.safe_prune_command's own
        # docstring.
        cleanup.append(_git.safe_prune_command(canon))
        # `worktree remove` takes the checkout, not the tree root above it, so the room's own
        # directory would stay behind - holding nothing but `sk-worktree`'s note about a tree
        # that no longer exists. That note is written so that `sk-worktree gc` can identify a
        # tree the bridge deregistered but could not delete; it is removed there together with
        # the checkout, in a loop over checkouts, so once the removal really works the note
        # outlives everything that would ever look at it. Measured on probe room 8a6bed56:
        # the checkout went, `.sk-worktree-vicus` stayed and kept the directory alive. The test
        # database is untouched by this - `gc` drops it on the absence of the checkout.
        # `rmdir` still refuses a root that holds another project's checkout, which is exactly
        # the wanted behaviour for a multi-project room.
        if host_home.startswith(_config.CANON_ROOT + "/.worktrees/"):
            cleanup.append("rm -f %s/.sk-worktree-* 2>/dev/null || true" % host_home)
            cleanup.append("rmdir %s 2>/dev/null || true" % host_home)
    cleanup.append("git -C %s branch -D %s 2>&1 | tail -1" % (root, branch))
    gone = _canvas.oh_post("/bash/execute_bash_command",
                   {"command": "; ".join(cleanup), "timeout": 90}) or {}
    _common.log("merge:", "%s злито, прибирання: %s" % (project, " ".join(str(gone.get("stdout") or "").split())[:200]))
    # a-merged-room-tree-is-removed: the checkout is really gone, or the owner hears that it is not.
    if home:
        try:
            _git.tree_teardown(cid, project, host_home, stopped=True)
        except Exception as e:                               # noqa: BLE001
            _common.log("merge:", "%s: дерево не перевірив - %s" % (project, str(e)[:100]))
    d.room_stopped = room_stopped


def _finish_one_project(d, project):
    """One project of the merge, in three steps (`_read_tree`, `_land_project`, `_record_and_remove`): each answers None when the project's
    answer is already given, and the next project goes on."""
    if _read_tree(d, project) is not d:
        return
    if _land_project(d, project) is not d:
        return
    _record_and_remove(d, project)


def _git_finish_branch_locked(cid, projects, branch, title, source=""):
    # The gate: a tick in the plan is written by the same one whose work it judges, so it cannot be the criterion.
    allowed, why = _policy.merge_allowed(cid)
    if not allowed and _policy.self_heal_refusal(cid, why, force=True):
        allowed, why = _policy.merge_allowed(cid)        # the refusal waited for a measurement the rig can make itself
    if not allowed:
        _common.log("злиття відмовлено:", "%s: %s" % (str(cid)[:8], why))
        return [(p, _code.NO_GREEN, why) for p in (projects or [])]
    # Pressing again on the same head is not a merge but the question "already?". We answer with a fact: the merge
    # is recorded together with the head that was merged.
    row_now = _records.recall_goal(cid) or {}
    head_now = _git.branch_head(cid, (_records.row_projects(row_now) or [None])[0])
    if _mergetruth.is_merged(row_now) and head_now and row_now.get("merged_head") == head_now:
        _common.log("merge:", "%s: голова %s уже злита - другий раз не зливаю"
            % (str(cid)[:8], str(head_now)[:8]))
        return [(p, _code.ALREADY, str(row_now.get("merged_commit") or head_now)[:12])
                for p in (projects or [])]
    # A room made for a task that names no task would merge with an empty name and leave the task file open (pie-js-40, 2026-10-18): an
    # error with the room named, on every door - never a quiet success.
    no_task = _roomtask.merge_refusal(cid, row_now, branch)
    if no_task:
        _common.log("merge:", "ERROR %s: refused, no task: %s" % (str(cid)[:8], no_task))
        return [(p, _roomtask.NO_TASK, no_task) for p in (projects or [])]
    results = []
    merged_projects = set()
    room_stopped = None                                            # one stop per room per merge, however many projects it has: None not asked, else the canvas's confirmed answer
    d = _Merge(cid, branch, title, source, why, row_now, head_now, results, merged_projects, room_stopped)
    for project in (projects or []):
        _finish_one_project(d, project)
    freed = _git.release_claims(cid)
    if freed:
        _common.log("claim:", "відпущено %s" % ", ".join(freed))
    # rig-panel-2026-09-27: this cid's branch just landed (or was already found landed) in at
    # least one project - either way its task is settled, so every other still-open attempt of it
    # is superseded now, from here, whichever of the three callers of this function it was
    # (`card_merge`'s manual button, the fix-loop's re-attempt, or auto-merge).
    if any(_code.landed(status) for _p, status, _d in results):
        try:
            superseded = supersede_sibling_attempts(cid, row_now or _records.recall_goal(cid) or {})
            if superseded:
                _common.log("спроби:", "%s: %d інших спроб позначено заміненими"
                    % (str(cid)[:8], len(superseded)))
        except Exception as e:                                      # noqa: BLE001
            _common.log("спроби:", "%s: заміна інших спроб не пройшла - %s" % (str(cid)[:8], str(e)[:100]))
    # The project's demo stack follows its base branch: this merge moved it, so the app host is asked to rebuild
    # the demos that are behind (fire and forget; its own timer is the backstop for merges done by hand).
    try:
        _serverkit.follow_demos_after_merge(merged_projects)
    except Exception as e:                                          # noqa: BLE001
        _common.log("демо:", "%s: не вдалось попросити app host підтягнути демо - %s" % (str(cid)[:8], str(e)[:100]))
    return results


# rig-panel-2026-09-28-a-closed-task-says-nothing-about-what-was-done: a task's own `docs/TASKS/done/
# <slug>.md` now carries a freshly-stamped `## Outcome (rig, <date>)` section that a genuine leftover
# (an earlier, incomplete attempt - possibly under older code with no such section, or the same code
# on a different day, with a different sha) will never byte-match exactly - measured live the moment
# this landed (`test_untracked_task_file_identical_to_the_incoming_blob_is_salvaged_and_the_merge_lands`
# started failing: the leftover fixture had no Outcome section, the incoming blob now does).
# "Identical" for salvage purposes only ever needed everything *before* that section to agree - scoped
# to exactly this one path shape so no other file's salvage comparison changes at all.
TASK_DONE_PATH_RE = re.compile(r"^docs/TASKS/done/[^/]+\.md$")
# rig-bridge-2026-09-28-a-regenerated-file-conflicts-on-every-merge: pie-js-18's merge into `future`
# conflicted only on PROJECT-MAP.md (`project-map`, devtools-stacks/host-scripts/project-map, commits
# "project map: regenerated") - a resolver room started for it (8b930ce0) even though neither side's
# edit was one a person needed to arbitrate: the target's own copy is always an acceptable answer for a
# file nothing but a generator ever hand-edits. `GENERATED_PATHS_DEFAULT` is that default; a project
# extends it with its own `.freellm/generated`, one repo-relative path per non-empty, non-comment line
# - the same convention `.freellm/hygiene` already uses (`hygiene_project_overrides()`).
GENERATED_PATHS_DEFAULT = ("PROJECT-MAP.md",)

__all__ = ['GENERATED_PATHS_DEFAULT', 'MANIFESTS', 'TASK_DONE_PATH_RE', 'BASE_MOVED', 'MERGE_ATTEMPTS', '_cleanup_failed_ff', '_crlf_sh_quote', '_identical_untracked_paths', '_salvage_identical_untracked', '_target_dirs_for_paths', '_task_close_move_commands', '_task_file_slug_for', 'advance_base', 'after_merge_landed', 'base_head', 'generated_paths_for', 'git_finish_branch', 'parents_closed_by', 'record_merge', 'refresh_deps_after_merge', 'refresh_failure', 'sibling_attempts', 'supersede_sibling_attempts', 'unwritable_target_dirs']
