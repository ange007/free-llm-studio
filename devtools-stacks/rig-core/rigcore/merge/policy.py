"""`rigcore.merge.policy` - `merge_allowed`, `automerge_conditions` and everything the manual and
automatic merge gates both stand on (design section 4.2, docs/research/2026-09-29-rig-core-module-
design.md - the most-churned cluster, moved first as the owner asked). `crlf_only_dirt` is byte-
identical in review-server and moves here as a pure predicate; the panel imports it in step 31."""
import os
import re
import time

from rigcore import common as _common
import rigcore.common.waits as _waits
import rigcore.common.config as _config
import rigcore.common.cause as _cause
import rigcore.common.places as _places
import rigcore.common.text as _text
import rigcore.common.i18n as _i18n
import rigcore.common.mergecode as _code
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.runverdict as _runverdict
import rigcore.common.taskfile as _taskfile
import rigcore.common.taskconflict as _taskconflict
import rigcore.gate.followups as _followups
import rigcore.gate.consumers as _consumers
import rigcore.gate.check as _check
import rigcore.gate.hygiene as _hygiene
import rigcore.gate.readonly as _readonly
import rigcore.gate.tests as _tests
import rigcore.gate.validate as _validate
import rigcore.merge.dirt as _dirt
import rigcore.merge.finish as _finish
import rigcore.merge.heirok as _heirok
import rigcore.common.reviewstrength as _strength
import rigcore.common.refusal as _refusal
from rigcore import canvas as _canvas
from rigcore import findings as _findings
from rigcore import records as _records
from rigcore import git as _git
from rigcore import preview as _preview
from rigcore import outcome as _outcome


def merge_tree_clean(projects, branch):
    """(clean?, detail) per `git merge-tree --write-tree`, which changes nothing - None: could not tell. A conflict only in task files is clean:
    the merge takes the base's copy of them (`common.taskconflict`; with no task named, a `done/` path is never one)."""
    tasks_only = False
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        command = _git.base_branch_cmd(root) + (
            'OUT=$(git -C %s merge-tree --write-tree --name-only --no-messages "$BASE" %s 2>&1); '
            'echo "RC:$?"; echo "$OUT" | tail -n +2 | grep -v "^$" | head -40 | sed s/^/F:/' % (root, branch))
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": command, "timeout": 120}) or {}
        except Exception as e:                                    # noqa: BLE001
            return None, _i18n.t("merge.policy.tree_unchecked", project=project, error=str(e)[:80])
        rc, files = "", []
        for line in str(out.get("stdout") or "").splitlines():
            if line.startswith("RC:"):
                rc = line.split(":", 1)[1].strip()
            elif line.startswith("F:") and line[2:].strip():
                files.append(line[2:].strip())
        if rc == "1" and _taskconflict.kind(files) == _taskconflict.TASK_FILES:
            tasks_only = True                                     # the squash takes the base's copy of the task files
            continue
        if rc != "0":
            return False, _i18n.t("merge.policy.tree_conflict", project=project)
    return True, _i18n.t("merge.policy.tree_clean") + (_i18n.t("merge.policy.tree_clean_tasks") if tasks_only else "")


def automerge_runaway_cap(projects):
    """(file_cap, line_cap): the size a diff must never exceed for automerge, review coverage aside -
    default `AUTOMERGE_DIFF_FILE_CAP`/`AUTOMERGE_DIFF_LINE_CAP` (200/5000), overridable per project in
    the same `project-policy.json` entry the automation level already lives in (a dict entry's own
    `automerge_file_cap`/`automerge_line_cap`, read the same way `project_policy()` reads `level` off
    it). The strictest (smallest) cap among a room's own projects applies - "most cautious wins", the
    same rule `project_policy()` itself already uses for the automation level.
    """
    all_levels = _records.project_policy_all()
    file_cap, line_cap = _config.AUTOMERGE_DIFF_FILE_CAP, _config.AUTOMERGE_DIFF_LINE_CAP
    for project in (projects or []):
        entry = all_levels.get(project)
        if not isinstance(entry, dict):
            continue
        fc, lc = entry.get("automerge_file_cap"), entry.get("automerge_line_cap")
        if isinstance(fc, (int, float)) and fc > 0:
            file_cap = min(file_cap, int(fc))
        if isinstance(lc, (int, float)) and lc > 0:
            line_cap = min(line_cap, int(lc))
    return file_cap, line_cap


def automerge_diff_check(projects, branch, cid=None):
    """(ok?, detail): whether the review actually covered this diff, plus a runaway size cap and
    whether it touches a denied path.

    rig-bridge-2026-09-29-auto-merge-counts-lines-instead-of-asking-whether-the-review-read-them: the
    owner, "why do we need such a limit at all?" - the old hard 20-file/400-line cap stood in for a
    review that did not read the whole diff; almost no real task fit it (kontrl-tariff-34, 15 files/772
    lines, blocked; poster-gen-01, 5 files/982 lines, blocked). What it approximated is now asked
    directly: `row["review_bundle_truncated"]` (set by `run_static_review`/`land_review_round` - True
    only when the bundle handed to a reviewer was cut for space, False once any reviewer - static or
    agent - is known to have read the whole thing, None/unset when nothing has reviewed this branch
    yet, which passes this specific check the same way an unmeasured test run is a *different*
    condition's problem, not this one's). The runaway cap (`automerge_runaway_cap`, default 200
    files/5000 lines, overridable per project) still applies regardless - a review that says it read
    everything is not a licence for an unbounded diff.

    rig-bridge-2026-09-29 (operator addendum, item 3a): three dots, not two - this sizes the
    branch's own contribution, unlike `hygiene_scan_project`/`owner_merge_overlap`/the static
    reviewer's bundle, which deliberately diff against the base's *current* tip (their own comments
    explain why: a merge has to be judged against what it would actually land next to). A two-dot
    diff here counts the base's own commits made *after* the branch diverged as the branch's - measured
    live: 479478ed (vicus-prod-47, 10 real commits) and 9a721b11 (vicus-settings-59, 1 commit) reported
    almost the same size (106 files/3169 lines vs 94 files/2850 lines) because most of both diffs was
    today's `vicus` master commits (eae2c07, e0ed064), not either room's own work. `git diff A...B`
    (three dots) diffs `B` against the merge-base of `A` and `B` - exactly "what this branch itself
    changed", with no separate `merge-base` call needed.
    """
    files, lines, denied = 0, 0, []
    touched, sizes = set(), {}
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": _git.base_branch_cmd(root) +
                                      "git -C \"%s\" diff --numstat %s 2>/dev/null"
                                      % (root, _git.diff_range(branch)), "timeout": 120}) or {}
        except Exception as e:                                    # noqa: BLE001
            return False, _i18n.t("merge.policy.diff_unreadable", project=project, error=str(e)[:80])
        for line in str(out.get("stdout") or "").splitlines():
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            files += 1
            added = int(parts[0]) if parts[0].isdigit() else 0
            removed = int(parts[1]) if parts[1].isdigit() else 0
            lines += added + removed
            path = "%s/%s" % (project, parts[2])
            touched.add(path)
            sizes[path] = added + removed
            if AUTOMERGE_DENY_RE.search(path):
                denied.append(path)
    if _lockfile_with_manifest_allowed():
        travelling = [path for path in touched if lockfile_travels_with_manifest(path, touched)]
        denied = [path for path in denied if path not in travelling]
        # a generated lock file is not the branch's own writing: its lines (vbb-10: 11013 of 11901) do not count toward the runaway cap
        lines -= sum(sizes.get(path, 0) for path in travelling)
        files -= len(travelling)
    if denied:
        return False, _i18n.t("merge.policy.denied_paths", paths=", ".join(denied[:4]))
    file_cap, line_cap = automerge_runaway_cap(projects)
    if files > file_cap or lines > line_cap:
        return False, _i18n.t("merge.policy.diff_too_big", files=files, lines=lines, file_cap=file_cap, line_cap=line_cap)
    if cid is not None:
        row = _records.recall_goal(cid) or {}
        if row.get("review_bundle_truncated"):
            return False, _i18n.t("merge.policy.bundle_truncated", files=files, lines=lines)
    return True, _i18n.t("merge.policy.diff_whole", files=files, lines=lines)


def automerge_key_shape_check(projects, branch):
    """(ok?, detail): the key-shape scan against the branch's whole diff - a defence in depth beside
    the one `commit_progress` already runs on every individual commit before it lands at all.

    Three dots (rig-bridge-2026-09-29, operator addendum item 3a): the same reason
    `automerge_diff_check` just above uses them - this scans what the branch itself introduced, not
    whatever the base's own commits since divergence happen to contain (which would flag or clear
    this branch for a secret shape it never wrote).
    """
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": _git.base_branch_cmd(root) +
                                      "git -C \"%s\" diff -U0 %s 2>/dev/null" % (root, _git.diff_range(branch)),
                           "timeout": 120}) or {}
        except Exception as e:                                    # noqa: BLE001
            return None, _i18n.t("merge.policy.keys_diff_unreadable", project=project, error=str(e)[:80])
        text = str(out.get("stdout") or "")
        for shape in _git.SECRET_SHAPES:
            if re.search(shape, text):
                return False, _i18n.t("merge.policy.key_shape", project=project)
    return True, _i18n.t("merge.policy.clean")


def automerge_conditions(cid):
    """Every condition an automatic merge needs, all of them - (ok, [(name, passed, detail), ...]).

    `merge_allowed` already is the manual gate (green+measured run, review approved-or-overruled,
    scope-aware) - reused as a floor, never loosened. On top of it: not overruled, and no finding above
    minor, which `merge_allowed` alone does not check (an overruled verdict still reads `review_ok`).
    """
    row = _records.recall_goal(cid) or {}
    projects = _records.row_projects(row)
    branch = row.get("branch")
    checks = []
    allowed, why = merge_allowed(cid)
    checks.append((_i18n.t("merge.policy.check_gate"), bool(allowed), why))
    findings = row.get("review_findings") or []
    has_major_plus = any(_findings.sev_key(f) in ("blocker", "major") for f in findings)
    strict_ok = (row.get("review_verdict") == _findings.VERDICT_OK and not row.get("review_overruled")
                 and not has_major_plus)
    checks.append((_i18n.t("merge.policy.check_verdict"), strict_ok,
                   _i18n.t("merge.policy.verdict_overruled") if row.get("review_overruled") else
                   (_i18n.t("merge.policy.verdict_findings") if has_major_plus else
                    (_i18n.t("merge.policy.verdict_ok") if strict_ok
                     else (row.get("review_verdict") or _i18n.t("merge.policy.verdict_none"))))))
    # a-branch-carries-junk-and-nobody-checks: named here too, though `merge_allowed` above already
    # requires it - auto-merge needs an empty list the same way it needs a green run, and this is
    # where the card shows which condition actually failed.
    hyg_ok, hyg_why = _hygiene.hygiene_gate(cid, row)
    checks.append((_i18n.t("merge.policy.check_hygiene"), hyg_ok, hyg_why))
    if not branch or not projects:
        checks.append((_i18n.t("merge.policy.check_branch"), False, _i18n.t("merge.policy.no_branch")))
        return False, checks
    tree_ok, tree_why = merge_tree_clean(projects, branch)
    checks.append(("git merge-tree", bool(tree_ok), tree_why))
    # rig-bridge-writeup-2026-09-28: "the main checkout has nothing uncommitted" (`main_tree_clean`)
    # replaced by "the merge does not touch a file the owner has real, uncommitted work in"
    # (`owner_merge_overlap`) - the owner's own unrelated edits no longer block a ready room.
    overlap_ok, overlap_why = owner_merge_overlap(projects, branch)
    checks.append((_i18n.t("merge.policy.check_overlap"), bool(overlap_ok), overlap_why))
    diff_ok, diff_why = automerge_diff_check(projects, branch, cid=cid)
    checks.append((_i18n.t("merge.policy.check_diff"), bool(diff_ok), diff_why))
    keys_ok, keys_why = automerge_key_shape_check(projects, branch)
    checks.append((_i18n.t("merge.policy.check_keys"), bool(keys_ok), keys_why))
    for project in projects:
        demo = _git.project_demo(project, row)
        if demo:
            built, why = _preview.preview_merge_check(cid, project, row)
            checks.append((_i18n.t("merge.policy.check_preview", project=project), built, why))
    ok = all(bool(passed) for _n, passed, _d in checks)
    return ok, checks


AUTOMERGE_BLOCK_AFTER_S = 1800        # a failing automerge condition this long, on the same head, is a standing block: the owner is asked


def automerge_track_failure(row, key, checks, now=None):
    """Remember, on the goal `row`, that auto-merge keeps refusing a room whose own gate is open. True when the row changed.

    A refusal on the same `key` (head + gate) for `AUTOMERGE_BLOCK_AFTER_S` becomes `automerge_blocked` - the fact `cause.gate_of`
    reads to put the task in the owner's inbox (live 2026-10-18: a preview that could never be built held a green, approved room
    on an auto-merge project for two days, and "waits for the owner" had no card). A shorter one (a preview still building) is only
    `automerge_failing`: it clears itself the moment the conditions pass or the head moves."""
    now = time.time() if now is None else now
    why = "; ".join("%s: %s" % (n, d) for n, p, d in checks if not p)[:300] or "?"
    seen = row.get("automerge_failing") or {}
    if seen.get("key") != key:
        seen = {"key": key, "since": now}
    seen["why"] = why
    before = (row.get("automerge_failing"), row.get("automerge_blocked"))
    row["automerge_failing"] = seen
    if now - float(seen["since"]) >= AUTOMERGE_BLOCK_AFTER_S:
        held = row.get("automerge_blocked") or {}
        row["automerge_blocked"] = {"key": key, "why": why, "at": held.get("at") if held.get("key") == key else now}
    else:
        row.pop("automerge_blocked", None)
    return before != (row.get("automerge_failing"), row.get("automerge_blocked"))


def automerge_clear_failure(row):
    """Forget `automerge_track_failure`'s marks (the conditions pass, or the gate closed). True when the row changed."""
    gone = [row.pop(k, None) for k in ("automerge_failing", "automerge_blocked")]
    return any(g is not None for g in gone)


AUTOMERGE_STICKY_HOLDS = ("stopped", "refused")   # a hold that lasts until the head or the gate moves; the rest are re-read every pass


def automerge_hold(row, key, kind, why, now=None):
    """Record, at once, that auto-merge will not act on the head named by `key` (head + gate, `merge_ask_key`), and why. True when
    the row changed.

    It is the same `automerge_blocked` fact a standing condition refusal writes, so `cause.gate_of` turns it into the owner's merge
    card with `why` on it, with no waiting period: a refusal at the moment of merging and a "stop" press are
    decisions already taken. `kind`: `breaker` (re-read every pass; it clears itself when the breaker is reset), `stopped`
    or `refused` (sticky: the pass does not schedule the same head again, `automerge_held_for`)."""
    now = time.time() if now is None else now
    held = row.get("automerge_blocked") or {}
    same = held.get("key") == key and held.get("kind") == kind
    new = {"key": key, "kind": kind, "why": _text.trim_words(why or "?", _cause.WHY_SHOWN), "at": held.get("at") if same else now}
    if kind in AUTOMERGE_STICKY_HOLDS:
        new["sticky"] = True
    if held == new:
        return False
    row["automerge_blocked"] = new
    return True


def automerge_held_for(row, key):
    """The sticky hold (`automerge_hold`) the row carries for this very head and gate, else None."""
    held = row.get("automerge_blocked") or {}
    return held if held.get("sticky") and held.get("key") == key else None


def room_outcome_blocks(row, head=None, read_only=False):
    """Why the room's own outcome bars a merge, or "" when it does not. Any recorded state but `done`
    (`blocked`, `partial`, `wrong-task`) is the room saying it did not solve the task; no state at all
    is not a claim and blocks nothing. `done` blocks only over a red run or one that never reached the
    task's own package (rig-bridge-2026-09-30-a-re-dispatched-task-inherits-the-broken-branch). `head`: the branch's current head - a
    green run vouches for a `done` whose quote is no result only for the head it measured (`outcome.gate_green`). The answer is a
    `mergecode.GateWhy`: `blocked` for a room that says it did not solve the task, `red` / `no_run` for a `done` (`outcome.done_claim_code`)."""
    state = str((row or {}).get("outcome") or "").strip().lower()
    if state == "done" and read_only:
        return ""                       # a read-only room has no run to back its `done`: the report is its proof (`gate.readonly`)
    if state == "done":
        problem = _outcome.done_claim_problem(row, head)
        return _code.GateWhy(_i18n.t("merge.policy.room_said_done", problem=problem), _outcome.done_claim_code(row, head)) if problem else ""
    if not state:
        return ""
    note = " ".join(str(row.get("outcome_note") or "").split())[:160]
    return _code.GateWhy(_i18n.t("merge.policy.room_says", state=state, note=" - " + note if note else ""), _code.BLOCKED)


def branch_without_source_change(cid, projects, branch):
    """(True, why) when every path the branch changes is test-runner junk or a generated file, so it
    holds no source change; (False, "") when any path is real; (None, "") when the diff was not read.
    Junk is the hygiene set (`git.hygiene_junk_lines`); generated is `hygiene.path_is_generated`,
    including the project's own `.freellm/readignore` as it stands on the BASE - never the branch's: a room that adds a
    readignore line cannot hide its own files from this check (a diff that touches `.freellm/` is flagged by the
    hygiene gate instead)."""
    if not branch:
        return None, ""
    seen = 0
    skipped = []
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        probe = (_git.base_branch_cmd(root) +
                 "git -C \"%s\" diff --name-only %s 2>/dev/null || echo NEMAE; "
                 "echo ===READIGNORE===; git -C \"%s\" show \"$BASE\":.freellm/readignore 2>/dev/null"
                 % (root, _git.diff_range(branch), root))
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": probe, "timeout": 60}) or {}
        except Exception as e:                                    # noqa: BLE001
            _common.log("diff:", "could not read the file list: %s" % str(e)[:80])
            return None, ""
        said = str(out.get("stdout") or out.get("output") or "")
        names, _sep, ignore = said.partition("===READIGNORE===")
        if "NEMAE" in names:
            return None, ""
        readignore = [ln.strip() for ln in ignore.splitlines() if ln.strip() and not ln.strip().startswith("#")]
        junk = _git.hygiene_junk_lines(project=project, cid=cid)
        for line in names.splitlines():
            name = line.strip()
            if not name:
                continue
            seen += 1
            if _hygiene.path_is_junk(name, junk) or _hygiene.path_is_generated(name, readignore):
                skipped.append(name)
            else:
                return False, ""
    if not seen:
        return None, ""
    return True, _i18n.t("merge.policy.no_code_changes", seen=seen, skipped=", ".join(skipped[:3]))


def _pin_tree(text):
    """The `tree <40 hex>` line of a core.pin text (also `tree: x`, `tree=x`), or "". Same reading as rig-ship's parse_core_pin."""
    for line in (text or "").splitlines():
        m = re.match(r"^\s*tree\s*[:=\s]\s*([0-9a-f]{40})\s*$", line)
        if m:
            return m.group(1)
    return ""


def core_pin_problem(changes, base_has_pin, branch_tree="", branch_pin=""):
    """Why a branch may not merge for what it does to a pinned copy, or "": what it does to core/ and core.pin in its own diff
    (`_core_pin_diff_problem`), then whether the branch's core.pin names the branch's core/. `branch_tree` is git's tree hash of the
    branch's `core/` and `branch_pin` the text of its `core.pin` ("" when it has none, or the caller did not read them): a core.pin whose
    tree is not the branch's core/ is the same breach as a core/ edited without the pin (rig-ship would refuse the ship later, here it
    never merges). The first pin included: a pin that names another tree is no pin."""
    why = _core_pin_diff_problem(changes, base_has_pin)
    if why:
        return why
    pinned = _pin_tree(branch_pin)
    if pinned and branch_tree != pinned:
        return _i18n.t("merge.core_pin_tree", have=(branch_tree or "none")[:12], pinned=pinned[:12])
    return ""


def _core_pin_diff_problem(changes, base_has_pin):
    """The diff half of `core_pin_problem`. A repository that pins a copy of another repository (`core/`, with `core.pin` beside it - rig/core-pin writes both) holds that copy
    read-only: the code is changed where it lives and pinned again. So a branch that changes anything under `core/` must change
    `core.pin` in the same diff, and must not delete it. The rule reads the diff and the base only - no project name - and applies where
    the base has a `core.pin` at all, so another project with a directory called `core/` is not touched. The first pin (the branch that
    adds core/ and core.pin together) changes the pin, so it passes."""
    if not base_has_pin:
        return ""
    status = {}
    for st, path in changes:
        status[path] = st
    if status.get("core.pin") == "D":
        return _i18n.t("merge.core_pin_deleted")
    touched = sorted(p for p in status if p.startswith("core/"))
    if touched and "core.pin" not in status:
        return _i18n.t("merge.core_pin_unpinned", files=", ".join(touched[:3]) + (", ..." if len(touched) > 3 else ""))
    return ""


def core_pin_gate(projects, branch):
    """(ok?, why): `core_pin_problem` over each project's branch diff against its base. Unreadable is not a refusal here (the test
    `tests/test_core_pin.py` is the second line: a core/ that is not the pinned tree turns the run red)."""
    if not branch:
        return True, ""
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        probe = (_git.base_branch_cmd(root) +
                 "git -C \"%s\" diff --name-status --no-renames %s 2>/dev/null || echo NEMAE; "
                 "echo ===BASEPIN===; git -C \"%s\" cat-file -e \"$BASE\":core.pin 2>/dev/null && echo HASPIN; "
                 "echo ===BRTREE===; git -C \"%s\" rev-parse -q --verify \"%s\":core 2>/dev/null; "
                 "echo ===BRPIN===; git -C \"%s\" show \"%s\":core.pin 2>/dev/null; true"
                 % (root, _git.diff_range(branch), root, root, branch, root, branch))
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": probe, "timeout": 60}) or {}
        except Exception as e:                                    # noqa: BLE001
            _common.log("core.pin:", "could not read the branch diff: %s" % str(e)[:80])
            continue
        said = str(out.get("stdout") or out.get("output") or "")
        names, _sep, base = said.partition("===BASEPIN===")
        base, _sep, rest = base.partition("===BRTREE===")
        br_tree, _sep, br_pin = rest.partition("===BRPIN===")
        if "NEMAE" in names:
            continue
        changes = []
        for line in names.splitlines():
            parts = line.split("\t", 1)
            if len(parts) == 2 and parts[0].strip():
                changes.append((parts[0].strip()[0], parts[1].strip()))
        why = core_pin_problem(changes, "HASPIN" in base, br_tree.strip(), br_pin)
        if why:
            return False, "%s: %s" % (project, why)
    return True, ""


def review_approval_stale(cid, row=None):
    """Why a recorded approval no longer counts, or "" when it still does.

    rig-bridge-2026-10-03: `review_ok` was set once and never cleared when the branch moved, so a change made
    after the approval merged unreviewed. The approval is bound to `review_ok_head` (the branch head the
    reviewer judged, written beside `review_ok`). It reads false when the head differs - this includes the
    bridge's own commit of left work, whose diff goes back through a review. An owner's overrule is the owner
    speaking and is not bound. A record with no `review_ok_head` predates the binding and is not touched.
    A bound approval whose head cannot be read is refused: unknown is not approved. A refusal is a `mergecode.GateWhy`: `review_stale` (the rig
    reviews the new head itself) or `unmeasured` (the head was not read; asked again).
    """
    row = row if row is not None else (_records.recall_goal(cid) or {})
    if not row.get("review_ok") and not row.get("review_overruled"):
        # owner 2026-11-20: an approval the rig dropped because the branch moved is the same stale approval, not "nobody reviewed":
        # on a head other than the dropped one the rig reviews again by itself (`review.landing.drop_stale_approval` restores it on the same head).
        dropped = _refusal.dropped_approval(row)
        if not dropped:
            return ""
        try:
            now = str(_git.branch_head(cid, (_records.row_projects(row) or [None])[0]) or "")
        except Exception:                                        # noqa: BLE001
            now = ""
        if now and now != dropped:
            return _code.GateWhy(_i18n.t("merge.review_ok_stale", rounds=int(row.get("review_rounds") or 0)), _code.REVIEW_STALE)
        return ""
    if not row.get("review_ok") or row.get("review_overruled"):
        return ""
    bound = str(row.get("review_ok_head") or "")
    if not bound:
        return ""
    projects = _records.row_projects(row)
    try:
        now = str(_git.branch_head(cid, (projects or [None])[0]) or "")
    except Exception:                                            # noqa: BLE001
        now = ""
    if not now:
        return _code.GateWhy(_i18n.t("merge.policy.head_unread"), _code.UNMEASURED)
    if now != bound:
        return _code.GateWhy(_i18n.t("merge.policy.approval_stale", bound=bound[:8], now=now[:8]), _code.REVIEW_STALE)
    return ""


def _shut_with(code, why):
    """`(False, why)` where `why` carries `code` (`common.mergecode.GateWhy`): the one place a refusal gets its code, so no reader has to
    find a word in a sentence in the language in effect."""
    return False, _code.GateWhy(why, code)


def review_changes_rounds(row):
    """How many counted rounds of the task answered `changes`: a round with another verdict (ok - weak, re-asked or not - or a void one) never was a request for
    changes. Read from `review_round_log` (every counted round), else from the kept history; 0 when the record names none."""
    log = [e[1] for e in (row or {}).get("review_round_log") or [] if isinstance(e, (list, tuple)) and len(e) >= 2]
    if not log:
        log = [h.get("verdict") for h in (row or {}).get("review_rounds_history") or [] if isinstance(h, dict) and not h.get("void")]
    return sum(1 for v in log if v == _findings.VERDICT_CHANGES)


def _with_words(allowed, why):
    """`(allowed, why)` where a refusal always has a sentence and a code: a sub-gate that said no without words (2026-11-08: ten finished rooms
    published `merge_ok` false and no `merge_why`) gets the catalogue's line `merge.no_reason`, under the code it came with (`OTHER` when none)."""
    if allowed or str(why or "").strip():
        return allowed, why
    return False, _code.GateWhy(_i18n.t("merge.no_reason"), getattr(why, "code", "") or _code.OTHER)


def merge_gate(cid):
    """`_gate_answer` with every refusal worded (`_with_words`): the one door, so the button, the command, the watchdog and the published gate
    all read a sentence."""
    return _with_words(*_gate_answer(cid))


def _gate_answer(cid):
    """What the gate would say if every room were mergeable alone: the old `merge_allowed`, kept whole. A stage-0 room that passes it is
    approved to be CARRIED to the last stage (`merge_verdict`), not merged. Returns (may, reason); a refusal's reason is a
    `common.mergecode.GateWhy`: the sentence, with the code (`.code`) of what refused.

    The gate stands here rather than in the question to a person, because four different paths do the merging: the
    button, the command, the watchdog and my own scripts. A condition placed before the question is bypassed by
    pressing an old button — that is exactly how a branch went into master on a question asked before the review existed.
    """
    row = _records.recall_goal(cid) or {}
    head = _git.row_head(cid, row) if str(row.get("outcome") or "").strip().lower() == "done" else ""
    read_only = bool(_readonly.read_only_task_kind(cid, row))
    blocked = room_outcome_blocks(row, head, read_only=True) if read_only else room_outcome_blocks(row, head)
    if blocked:
        return False, _code.GateWhy(blocked, getattr(blocked, "code", "") or _code.BLOCKED)   # blocked, or red / no_run for a done
    if not row.get("review_ok"):
        dropped_stale = review_approval_stale(cid, row)         # owner 2026-11-20: a dropped approval on a moved head is review_stale (the rig asks again), not needs_review
        if dropped_stale:
            return False, _code.GateWhy(dropped_stale, getattr(dropped_stale, "code", "") or _code.NEEDS_REVIEW)
        rounds = int(row.get("review_rounds") or 0)
        if rounds:
            # rig-bridge-50: a reviewer that finished and called no verdict tool made no claim at all
            # - it is not the same thing as one that read the diff and asked for changes, and this is
            # exactly the distinction that sent a person a phantom "review asked for changes" for a
            # review that never happened.
            if row.get("review_verdict") == _findings.VERDICT_NONE:
                return _shut_with(_code.NEEDS_REVIEW, _i18n.t("merge.policy.review_void", rounds=rounds))
            if row.get("review_verdict") != _findings.VERDICT_CHANGES:
                # the last counted verdict was not `changes` (an `ok` whose approval was dropped, a diagnosis): nobody asked for changes
                return _shut_with(_code.NEEDS_REVIEW, _i18n.t("merge.review_ok_stale", rounds=rounds))
            return _shut_with(_code.NEEDS_REVIEW, _i18n.t("merge.review_changes", rounds=max(review_changes_rounds(row), 1)))
        return _shut_with(_code.NEEDS_REVIEW, _i18n.t("merge.policy.review_not_run"))
    stale = review_approval_stale(cid, row)
    if stale:
        return False, _code.GateWhy(stale, getattr(stale, "code", "") or _code.NEEDS_REVIEW)    # review_stale, or unmeasured: a head not read
    # rig-review-2026-10-19: an heir's approval counts only when a review of its own approved this head, and never over a head or tree that a
    # room of its lineage had rejected (`merge.heirok`). Read here, so the button, the command and the watchdog all meet it.
    heir_why = _heirok.approval_refusal(cid, row)
    if heir_why:
        return _shut_with(_code.NEEDS_REVIEW, heir_why)
    # rig-review-2026-10-20: an approval from a reviewer rated under the review lane's floor, or not rated, is not merged on alone - a second
    # review on a strong model or the owner's word (`common.reviewstrength`; the owner's overrule is read there, as for the heir).
    weak_why = _strength.weak_refusal(row)
    if weak_why:
        return _shut_with(_code.WEAK_APPROVAL, weak_why)
    # A pinned copy (core/ + core.pin) changes only through its own tool: a branch that edits core/ without core.pin never merges.
    pin_ok, pin_why = core_pin_gate(_records.row_projects(row), row.get("branch"))
    if not pin_ok:
        return _shut_with(_code.OTHER, pin_why)
    # a READ-ONLY room (the task says `writes: false`, `rigcore.common.taxonomy`) is judged by its report, not by tests: the diff holds only the report and
    # the report has its sections (`gate.readonly`); the owner's own work in the tree still counts. It has no test run or check of its own to wait for.
    if read_only:
        ro_ok, ro_why, ro_code = _readonly.readonly_gate(cid, row)
        if not ro_ok:
            return _shut_with(ro_code or _code.OTHER, ro_why)
        ov_ok, ov_why = owner_merge_overlap(_records.row_projects(row), row.get("branch"))
        if not ov_ok:
            return False, _code.GateWhy(ov_why, getattr(ov_why, "code", "") or _code.OTHER)
        return True, ro_why
    # rig-bridge-2026-09-29-changed-files-are-not-checked-before-review: a `validate_code` FAIL on the
    # branch's own changed files blocks a merge exactly the way a red test run does - checked here, for
    # every branch, not only the no-test libraries `component_gate_fallback()` already covered. See
    # `validate_gate`'s own docstring for the two measured cases a green *test* run said nothing about.
    val_ok, val_why = _validate.validate_gate(cid, row)
    if not val_ok:
        # errors in the branch's files are red, as a red run is; "validate saw no file of the branch" is the rig's unmeasured
        return _shut_with(_code.RED if row.get("validate_ok") is False else _code.UNMEASURED, val_why)
    no_src, no_src_why = branch_without_source_change(cid, _records.row_projects(row), row.get("branch"))
    if no_src is True:
        return _shut_with(_code.OTHER, no_src_why)
    # rig-bridge-2026-10-03-a-stage-is-done-when-its-check-passes: a task that declares `check:` merges only on a
    # green run of it on the current head - whatever the suite, the reviewer or a docs-only diff says. No `check:`:
    # this returns (True, "") without reading anything else.
    chk_ok, chk_why = _check.check_gate(cid, row)
    if not chk_ok:
        # red only when the check was measured and failed (`check_gate`'s own order); not measured, not run yet, run on another head: no run
        red = row.get("check_state") != "unmeasured" and row.get("check_green") is False
        return _shut_with(_code.RED if red else _code.NO_RUN, chk_why)
    row = _records.recall_goal(cid) or row                # `check_gate` read the task file and kept `check_cmd`/`check_expect` on the record
    # a scout found the task had no runnable check, so its stage 0 ("make the check") adds a test that is red ON
    # PURPOSE until the later stages land. `check_gate` already measured that the command ran and reported tests
    # (`check_expect: runs`); a red suite is that very test, so for this stage ONLY the suite's own verdict is not asked.
    # The review, the validate gate, hygiene and the owner's overlap rule still stand.
    if row.get("check_cmd") and row.get("check_expect") == _check.EXPECT_RUNS and row.get("check_green") is True:
        hyg_ok, hyg_why = _hygiene.hygiene_gate(cid, row)
        if not hyg_ok:
            return _shut_with(_code.OUTSIDE, hyg_why)
        ov_ok, ov_why = owner_merge_overlap(_records.row_projects(row), row.get("branch"))
        if not ov_ok:
            return False, _code.GateWhy(ov_why, getattr(ov_why, "code", "") or _code.OTHER)
        return True, _i18n.t("merge.policy.stage0", line=str(row.get("check_line") or "")[:120])
    if row.get("test_green") is True:
        fresh, stale = _tests.run_still_valid(cid, row)
        if not fresh:
            return _shut_with(_code.NO_RUN, stale)
        # Four tests say nothing about the remaining two hundred. That is exactly how a branch passed the gate on
        # "Tests: 4 passed" — green, the same head, the gate opened.
        if row.get("test_scope") == "частковий":
            return _shut_with(_code.NO_RUN, _i18n.t("merge.policy.run_narrowed", line=_findings.clean_test_line(row.get("test_line")) or _i18n.t("merge.policy.no_details")))
        # rig-gate-2026-10-25: a library change is also proven on its consumers' unit and type suites, run with the library at this branch
        # (`gate.consumers`, setting `consumer_checks`): a red consumer, or one not measured on this head, holds the merge; `off` and `shadow` hold nothing.
        cons_ok, cons_why = _consumers.consumer_hold(row, str(row.get("test_head") or ""))
        if not cons_ok:
            return _shut_with(_code.CONSUMER, cons_why)
        # a-project-without-a-test-suite-can-never-merge: "лише білд"/"лише синтаксис" are never the
        # string "частковий" above, on purpose - a project with no suite at all is not "a suite run
        # partially", and the rule for one that has a suite is unchanged. Named here so the merge
        # button's own text says which one ran, not just "green".
        scope = str(row.get("test_scope") or "")
        ok_line = _findings.clean_test_line(row.get("test_line")) or _i18n.t("merge.policy.green_run")
        if scope and scope not in ("повний", "частковий"):
            ok_line += _i18n.t("merge.policy.no_suite", scope=scope)
        # The gate read a red run against the dispatch base and found no new failure (`gate.tests.base_red_line`).
        if row.get("test_vs_base"):
            ok_line += " - %s" % row["test_vs_base"]
        # a stage that leaves a named follow-up no task carries says so (`gate.followups`); it holds nothing
        if row.get("test_follow_ups"):
            ok_line += " - %s" % _followups.line_for(list(row["test_follow_ups"]))
        # a-branch-carries-junk-and-nobody-checks: a non-empty list is its own merge condition,
        # right beside the run and the review - the owner can still overrule it (`hygiene_overruled`).
        hyg_ok, hyg_why = _hygiene.hygiene_gate(cid, row)
        if not hyg_ok:
            return _shut_with(_code.OUTSIDE, hyg_why)
        # rig-bridge-writeup-2026-09-28: the main checkout being merely dirty is no longer a reason to
        # refuse - only a file both the branch and the owner's own uncommitted work touch is
        # (`owner_merge_overlap`); `git merge --ff-only` in the main checkout enforces the identical
        # rule, file for file, when the merge actually runs (`git_finish_branch`).
        ov_ok, ov_why = owner_merge_overlap(_records.row_projects(row), row.get("branch"))
        if not ov_ok:
            return False, _code.GateWhy(ov_why, getattr(ov_why, "code", "") or _code.OTHER)
        return True, ok_line
    if row.get("test_green") is False:
        return _shut_with(_code.RED, _i18n.t("merge.policy.last_red", line=_findings.clean_test_line(row.get("test_line")) or _i18n.t("merge.policy.no_details")))
    # A suite that does not exist for this project is not "unknown" — it is inapplicable. But that is decided not by
    # the project's name but by the diff itself: no file with code, no way to break a run.
    docs_only = diff_is_docs_only(_records.row_projects(row), row.get("branch"))
    if docs_only is True:
        hyg_ok, hyg_why = _hygiene.hygiene_gate(cid, row)
        if not hyg_ok:
            return _shut_with(_code.OUTSIDE, hyg_why)
        ov_ok, ov_why = owner_merge_overlap(_records.row_projects(row), row.get("branch"))
        if not ov_ok:
            return False, _code.GateWhy(ov_why, getattr(ov_why, "code", "") or _code.OTHER)
        return True, _i18n.t("merge.policy.docs_only")
    # an `ok` review is not an approval on its own: the run on this head is what is missing, and the gate says why
    why = " ".join(str(row.get("test_unmeasured") or "").split())[:200]
    return _shut_with(_code.NO_RUN, _i18n.t("merge.policy.no_measured_run", why=" (%s)" % why if why else ""))


CARRY_NAMES_TTL_S = 30
_carry_names_seen = {}


def _canvas_say(command, timeout=60):
    """The stdout of `command` through the canvas shell, or None when it could not be asked."""
    try:
        return str((_canvas.oh_post("/bash/execute_bash_command", {"command": command, "timeout": timeout}) or {}).get("stdout") or "")
    except Exception as e:                                        # noqa: BLE001
        _common.log("carry:", "canvas shell refused: %s" % str(e)[:80])
        return None


def _carry_names(project):
    """`parked.is_carried`'s `names` for `project`: the stage-0 ids an open task file of the base branch names in `carried_from:`, read through
    the canvas shell (this process has no projects tree) and kept `CARRY_NAMES_TTL_S`. None when it could not be read."""
    hit = _carry_names_seen.get(project)
    if hit and time.time() - hit[0] < CARRY_NAMES_TTL_S:
        return hit[1]
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    # read at `taskfile.place_rev` (`$TREV`); a revision that does not resolve prints no CARRY_READ_OK: unread, which is never "carries nothing"
    said = _canvas_say(_git.base_branch_cmd(root) + 'R="%s"; ' % root + _taskfile.rev_sh(root)
                       + '[ -n "$TREV_OK" ] && { git -C "$R" grep -h -E "^carried_from:" "$TREV" -- ":(glob)docs/TASKS/*.md" 2>/dev/null; echo CARRY_READ_OK; }')
    if said is None or "CARRY_READ_OK" not in said:
        return None
    names = _parked.carried_from_names(said)
    _carry_names_seen[project] = (time.time(), names)
    return names


def _carry_probe(project, stage0, sha, branch):
    """`{"open": stage 0's task file is open on the base, "in": "1" | "0" | "gone" | ""}`: whether `sha` (the approved stage-0 head; "" when there
    is none, then `in` is "") is a commit that exists and is an ancestor of `branch`. None when it could not be asked (or a name is not a safe word)."""
    if not (re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{1,120}", stage0 or "") and (not sha or re.fullmatch(r"[0-9a-f]{7,40}", sha))
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,200}", branch or "")):
        return None
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    held = ('if git -C "%(r)s" cat-file -e %(s)s^{commit} 2>/dev/null; then '
            'git -C "%(r)s" merge-base --is-ancestor %(s)s %(b)s 2>/dev/null && echo CARRY_IN:1 || echo CARRY_IN:0; else echo CARRY_IN:gone; fi'
            if sha else "echo CARRY_IN:-")
    # stage 0's file is read at `taskfile.place_rev`; a revision that does not resolve says no CARRY_OPEN line: None, "could not be asked"
    said = _canvas_say(_git.base_branch_cmd(root) + (
        'R="%(r)s"; ' + _taskfile.rev_sh(root)
        + '[ -n "$TREV_OK" ] && { git -C "$R" cat-file -e "$TREV:docs/TASKS/%(t)s.md" 2>/dev/null && echo CARRY_OPEN:1 || echo CARRY_OPEN:0; }; ' + held)
        % {"r": root, "t": stage0, "s": sha, "b": branch})
    found = dict(re.findall(r"^CARRY_(OPEN|IN):(\S+)$", said or "", re.M))
    return {"open": found.get("OPEN") == "1", "in": found.get("IN", "").strip("-")} if "OPEN" in found else None


def carried_stage0(cid, row, facts):
    """True when this room is a stage 0 that is carried: `check_expect: runs` (from the record, else from its task file: the record gets it only
    once `declared_check` has read the file) and an open task file of its project names it in `carried_from:`. A project whose task files
    could not be read is carried too: a red test is never merged on a guess."""
    expect = str(row.get("check_expect") or facts.get("check_expect") or "").strip().lower()
    if expect != _parked.STAGE0_EXPECT:
        return False
    names = _carry_names((_records.row_projects(row) or [""])[0])
    return names is None or _parked.is_carried(dict(row, check_expect=expect, task=row.get("task") or facts.get("task")), names)


def carry_hold(cid, row, facts):
    """The refusal sentence for the LAST stage of a split (`carried_from:`) whose branch does not contain the CURRENT approved head of its stage 0,
    else "". Stage 0 may have been redone, or lost its approval, since the branch took a head in; the merge must carry exactly the test that was
    approved. A stage 0 that is no longer open is already in the base. When the check passes the stage-0 head it contained is recorded on the
    row (`carried_merged_sha`, `carried_merged_from`): the close of stage 0 relies on it for a merge that is no ancestor (a squash patch)."""
    stage0 = str(facts.get("carried_from") or "").strip()
    if not stage0:
        return ""
    project = (_records.row_projects(row) or [""])[0]
    room = _parked.carried_room(_parked.load_rows(_config.SNAP_DIR), project, stage0, names={stage0})
    sha = _parked.carried_sha(room) if room else ""
    probe = _carry_probe(project, stage0, sha, str(row.get("branch") or ""))
    if probe is not None and not probe["open"]:
        return ""
    if probe is not None and (not sha or probe["in"] == "gone"):
        return _i18n.t("merge.carry_missing", stage0=stage0)
    if probe is None and not sha:
        return _i18n.t("merge.carry_missing", stage0=stage0)
    if probe is None or probe["in"] != "1":
        return _i18n.t("merge.carry_stale", stage0=stage0, sha=sha[:12])
    if row.get("carried_merged_sha") != sha or row.get("carried_merged_from") != stage0:
        _records.update_goal(cid, lambda r: r.update(carried_merged_sha=sha, carried_merged_from=stage0) or r)
    return ""


def merge_verdict(cid):
    """`(may merge, reason, carried_ok)`. A stage-0 room (`check_expect: runs` and named by a `carried_from:` of an open task: a test red on
    purpose) is never merged on its own - it would put a red suite into the project base for every later room. When it passes the gate it is
    `carried_ok`: its branch stays, the LAST stage of its split merges the approved head (`review_ok_head`) into its own branch, and the two reach
    the base together, already green (docs/research/2026-10-14-role-contracts.md P7 (b)). The last stage itself is refused unless its branch holds
    the CURRENT approved head (`carry_hold`). The stages between merge as any stage does and never need that test. A stage 0 nobody carries
    (a split made before `carried_from:` existed) merges as it always did. When the last stage fails or is abandoned, the stage-0 room stays
    approved and unmerged, and nothing lands."""
    allowed, why = merge_gate(cid)
    if not allowed:
        return False, why, False
    row = _records.recall_goal(cid) or {}                 # after the gate: it read the task file and kept `check_expect` on the record
    facts = _check.task_facts(cid, row)
    if carried_stage0(cid, row, facts):
        return False, _code.GateWhy(_i18n.t("merge.carried", why=why), _code.OTHER), True
    held = carry_hold(cid, row, facts)
    return (False, _code.GateWhy(held, _code.OTHER), False) if held else (True, why, False)


def merge_allowed(cid):
    """Whether it can be merged: a green run AND the review's approval are both needed. Returns (may, reason).

    The gate stands here rather than in the question to a person, because four different paths do the merging: the
    button, the command, the watchdog and my own scripts. A condition placed before the question is bypassed by
    pressing an old button - so a stage-0 room is refused here (`merge_verdict`), whichever path asks."""
    allowed, why, _carried = merge_verdict(cid)
    return allowed, why


OWNER_SOURCES = ("panel", "telegram", "telegram-command")     # where a PERSON pressed or typed "merge"; `auto` (the auto-merge pass) never speaks for the owner


def owner_merge_allowed(cid, source):
    """`merge_allowed` for a merge a PERSON asked for (`source` in `OWNER_SOURCES`: the panel's card or task page, the Telegram card, `/merge`). A refusal
    that hands the decision to the owner (`mergecode.OWNER_DECIDES`: a weak approval) is answered by that very press: the owner's word is recorded on the
    approved head (`reviewstrength.owner_accepts`), the gate is published again and asked again - every other gate (run, validate, hygiene, overlap ...)
    still stands. Any other source, or any other refusal, is `merge_allowed` unchanged. 2026-10-26: "merge" on 5f91db9d's and 1e09d3a4's weak-approval cards
    was refused by the same weak clause that asked the owner to decide; the card stayed and the task page's merge stayed disabled.
    Files outside the task (`OUTSIDE`, the hygiene findings the card names) are accepted the same way, for the head they were measured on
    (`hygiene_accepted_head`): they stop the automatic merge only (owner, 2026-10-27)."""
    allowed, why = merge_allowed(cid)
    for _decision in _code.OWNER_DECIDES:                 # each kind the press decides is accepted once, then the gate is asked again
        code = _code.gate_code(allowed, why)
        if allowed or source not in OWNER_SOURCES or code not in _code.OWNER_DECIDES:
            return allowed, why
        row = _records.recall_goal(cid) or {}
        if code == _code.OUTSIDE:
            head = str(row.get("hygiene_head") or "")
            _records.update_goal(cid, lambda fresh: fresh.update(hygiene_accepted_head=head, hygiene_accepted_by=source))
            _common.log("merge:", "%s: the owner's merge (%s) accepts the files outside the task at head %s" % (str(cid)[:8], source, head[:8] or "?"))
        else:
            head = str(row.get("review_ok_head") or "")
            _records.update_goal(cid, lambda fresh: _strength.owner_accepts(fresh, head, source, time.time()))
            _common.log("merge:", "%s: the owner's merge (%s) accepts the weak approval of head %s" % (str(cid)[:8], source, head[:8] or "?"))
        publish_merge_gate(cid)
        allowed, why = merge_allowed(cid)
    return allowed, why


def publish_merge_gate(cid):
    """Write `merge_allowed`'s own answer into the task's record, so another process can read the gate.

    rig-panel-34 (c) asks for a task file to reach `done/` on a recorded outcome **plus** a review
    verdict. The outcome is already published on both dispatch paths (`capture_outcome` here,
    `record_outcome` in `review-server`). The verdict is not: it lives in `review_ok`/`test_green`
    inside this file's own goal record, and the only process allowed to move a file under `docs/TASKS`
    is `review-server` - which runs on the host and cannot import this module, because the
    `studio-bridge` container mounts `/canvas`, `/data`, `/subagents` and `bridge.py`, and neither
    `/usr/local/lib/free-llm` nor the projects tree.

    So the gate is computed here, by the single function that owns what "passing" means. Re-deciding
    that rule on the other side is exactly the drift `outcome_tool_drift()` exists to catch, and this
    rule is far larger than a tool declaration: the review's approval, the run's freshness against the
    branch head, its scope, and the docs-only escape. The answer is mirrored into the conversation's
    tags by `save_goal` -> `tags_mirror`, beside the claim it will be weighed against.

    Returns the answer, or None when it could not be computed - which is not "no", and writes nothing.
    """
    try:
        allowed, why, carried = merge_verdict(cid)
    except Exception as e:                                       # noqa: BLE001
        _common.log("gate:", "%s: could not compute - %s" % (str(cid)[:8], str(e)[:100]))
        return None
    row = _records.recall_goal(cid) or {}
    code = _code.gate_code(allowed, why)
    inputs = _code.inputs_key(row)        # what this answer was decided on (`gate.on_read`): a refusal whose inputs move is asked again
    if (row.get("merge_ok") == bool(allowed) and row.get("merge_why") == why and row.get("merge_code") == code
            and bool(row.get("carried_ok")) == carried and row.get("merge_inputs") == inputs):
        return allowed                    # already written - do not rewrite the tags every cycle
    row["merge_ok"] = bool(allowed)
    row["merge_why"] = str(why)
    row["merge_code"] = code              # what the sentence is about, as a code: the panel and the buttons decide from it, never from the words
    row["carried_ok"] = carried           # a stage-0 room approved to be carried to the last stage (`merge_verdict`)
    row["merge_inputs"] = inputs
    _records.save_goal(cid, row)
    _common.log("gate:", "%s: %s - %s" % (str(cid)[:8], "allowed" if allowed else "not allowed", str(why)[:90]))
    return allowed


def republish_unpublished_gates():
    """One pass at bridge start: ask `publish_merge_gate` again for every open room whose gate was published BEFORE the gate carried a code
    (`merge_ok` on the record, no `merge_code`). The panel reads the code and nothing else, so such a room would read as waiting for a review
    until something else republished it. An OPEN gate is asked again too: it was judged by the rules of the code that ran then, and a rule
    added since (2026-10-25: a run or check must name the head it measured) left two efi rooms "mergeable" on the panel for 42 h while the
    bridge refused them. A refusal whose inputs moved since it was written (`mergecode.published_stale`, setting `gate.on_read`: also one written
    before the inputs were kept beside it) is asked again as well. A merged room, a reviewer, a room with no branch is not asked. Returns how many it asked."""
    asked = 0
    for cid, row in list(_records.iter_goals()):
        if "merge_ok" not in row or (row.get("merge_code") and row.get("merge_ok") is not True and not _code.published_stale(row, unknown=True)) or not row.get("branch") or row.get("review_of") or _mergetruth.is_merged(row):
            continue
        if row.get("merge_ok") is True and not _git.row_head(cid, row):
            continue                                              # a canvas not up yet is no verdict: an open gate is not closed on "unread"
        try:
            publish_merge_gate(cid)
            asked += 1
        except Exception as e:                                       # noqa: BLE001 - one room's gate must not stop the others
            _common.log("gate:", "%s: gate code not published: %s" % (str(cid)[:8], str(e)[:80]))
    return asked


def merge_failure_text(results, branch):
    """Why it did not merge, not only that it did not merge.

    "The branch remains" without a reason is not a report but a question mark: a conflict, a dirty directory and a
    failed switch all look the same, though each needs something different done about it.
    """
    parts, missing = [], False
    for project, state, detail in (results or []):
        if _code.landed(state):
            continue
        missing = missing or state == _code.MISSING
        text = "%s: %s" % (project, _code.result_words(state))
        if detail and str(detail) != branch:
            text += " (%s)" % " ".join(str(detail).split())[:120]
        parts.append(text)
    said = _i18n.t("merge.policy.merge_failed", parts="; ".join(parts) or _i18n.t("merge.policy.no_details"))
    # a branch the rig cannot see did not "remain": say what is known (nothing proves a merge) and what to check
    return "%s\n\n%s" % (said, _i18n.t("merge.missing_note", branch=branch)) if missing else _i18n.t("merge.policy.branch_remains", said=said, branch=branch)


SUBJECT_MAX = 72        # the owner's rule (2026-10-23): one short line with the essence; cut at a word, never mid-word


def _cut_subject(text):
    """`text` cut to SUBJECT_MAX at the last word that fits."""
    if len(text) <= SUBJECT_MAX:
        return text
    head = text[:SUBJECT_MAX + 1]
    if ' ' not in head:
        return text[:SUBJECT_MAX]                           # one long word: no word boundary to cut at
    cut = head.rsplit(' ', 1)[0].rstrip(' ,.;:-')
    return cut or text[:SUBJECT_MAX]


def readable_subject(cid, branch, title):
    """A commit subject that can be read a month later.

    The order: the task's name -> the conversation's name from canvas -> the branch's slug in words. An identifier is
    not a subject: two commits in kontrl's master are called `45fae35b` and `044bc96e`, and what is in them is
    visible only from inside. That happens when a task's record lost its name and the subject was taken from it blind.
    """
    subject = ' '.join(str(title or '').split())
    short = str(cid or '')[:8]
    looks_like_id = bool(re.fullmatch(r'[0-9a-f]{6,40}', subject)) or subject == short

    if subject and not looks_like_id:
        return _cut_subject(subject)

    try:
        for c in _canvas.sandbox_conversations():
            if c.get('id') == str(cid).replace('-', '') and c.get('title'):
                got = ' '.join(str(c['title']).split())
                if got and not re.fullmatch(r'[0-9a-f]{6,40}', got):
                    return _cut_subject(got)
    except Exception:                                        # noqa: BLE001
        pass

    # The branch's slug: `task/spohad-pro-kontrl-45fae35b` -> `spohad pro kontrl`.
    slug = str(branch or '').split('/')[-1]
    slug = re.sub(r'-[0-9a-f]{6,}$', '', slug).replace('-', ' ').strip()
    return _cut_subject(slug or _i18n.t("merge.policy.task_work"))


def crlf_only_dirt(dirty_lines, unstaged_ignoring_cr_clean, staged_ignoring_cr_clean):
    """Tell a real uncommitted edit apart from a working tree that MEGA/Windows rewrote to CRLF
    between rooms (rig-apphost-2026-09-27: the main checkout drifts to CRLF outside git - no git
    setting on the Linux side explains it, and the write's source is outside this rig, so the merge
    gate has to see past it instead of waiting on a fix upstream).

    `dirty_lines` is full `git status --porcelain` output, one entry per line - unlike the `head -5`
    this replaced, every line is seen, so real dirt past the fifth file cannot hide. A tree is safe to
    treat as clean when every line is either:
      * a tracked file's plain "modified" (` M`, `M `, `MM` - never A/D/R/C/U in either column) *and*
        both `git diff --ignore-cr-at-eol` (worktree vs index) and `git diff --cached
        --ignore-cr-at-eol` (index vs HEAD) see nothing at all - so the only difference anywhere in
        the tree, staged or not, is CR-at-EOL noise; or
      * an untracked file this rig itself regenerates on every room (PROJECT-MAP.md).
    Anything else - a real content change, a rename, a delete, an untracked file nobody named - is not
    safe, and the caller refuses exactly as it did before this existed.

    Returns (safe, [tracked paths worth a `git checkout --`]); `restore` is empty when the only dirt
    was allow-listed untracked noise, and the caller does not need to touch those.
    """
    if not dirty_lines:
        return True, []
    if not (unstaged_ignoring_cr_clean and staged_ignoring_cr_clean):
        return False, []
    restore = []
    for raw in dirty_lines:
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        code, path = line[:2], line[3:].strip()
        if code == "??":
            if path not in _CRLF_ALLOWLISTED_UNTRACKED:
                return False, []
            continue
        if (set(code) - set(" M")) or "M" not in code:
            return False, []
        restore.append(path)
    return True, restore


def owner_real_dirt(dirty_lines, unstaged_ignoring_cr_clean, staged_ignoring_cr_clean):
    """Every path in `dirty_lines` that is real, uncommitted work of the owner's - not CR-only drift
    (rig-apphost-2026-09-27) and not PROJECT-MAP.md's own regenerated noise. Same classification as
    `crlf_only_dirt`, but names the paths instead of collapsing them into one yes/no - so a merge can
    be refused for exactly the files it actually shares with the owner's edits, not for the mere
    presence of *any* dirt (rig-bridge-writeup-2026-09-28: "основна тека vicus має незакомічені
    зміни" fired on 93 entries, 79 of them the owner's own real work the branch never touched at all -
    a green, reviewed room could not merge because of files it never went near).
    """
    if not dirty_lines:
        return []
    all_crlf_safe = bool(unstaged_ignoring_cr_clean and staged_ignoring_cr_clean)
    real = []
    for raw in dirty_lines:
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue
        code, path = line[:2], line[3:].strip()
        if code == "??":
            if path not in _CRLF_ALLOWLISTED_UNTRACKED:
                real.append(path)
            continue
        if not all_crlf_safe:
            real.append(path)
            continue
        if (set(code) - set(" M")) or "M" not in code:
            real.append(path)
    return real


# The refusals the rig asks again on a later pass by their CODE (`merge_code`), never by their words: no measured run of this head (it runs it itself),
# a read that failed (the head, the owner's tree), files outside the task (the hygiene clean-up may lift them) and the owner's uncommitted work (a
# person may commit or clean it). Any other refusal is asked again when the record's gate inputs move (`mergecode.published_stale`, `gate.on_read`).
REMEASURABLE_CODES = (_code.NO_RUN, _code.UNMEASURED, _code.OUTSIDE, _code.OWNER_TREE)
MEASURE_RETRY_S = _waits.MEASURE_UNKNOWN_AGAIN_S        # a measurement that said "unknown" is not repeated more often than this per head
_BUSY_STATES = _places.HANDS_ON


def self_heal_refusal(cid, why, force=False, code=None):
    """Do what a refusal is waiting for, once: `no_run` starts the measured run (`gate_run`, which also brings a
    released tree back), `outside` (files outside the task) runs the hygiene auto-clean (`hygiene_check` -> `hygiene_clean_branch`).
    "Unknown is not green" stays: this only measures, the gate then judges what it measured. True when it measured.

    Throttled per branch head (`merge_heal_head`/`merge_heal_ts`, MEASURE_RETRY_S) so a run that cannot be measured is
    not started on every pass; `force` (a person pressed merge) skips the throttle and the busy-room guard.
    `code` is the refusal's gate code (a `GateWhy` carries its own); its words are never read.
    """
    code = code or getattr(why, "code", "")
    why = str(why or "")
    kind = "run" if code == _code.NO_RUN else "junk" if code == _code.OUTSIDE else ""
    if not kind:
        return False
    row = _records.recall_goal(cid) or {}
    if _mergetruth.is_merged(row) or not row.get("branch") or row.get("parked"):
        return False
    projects = _records.row_projects(row)
    head = str((projects and _git.branch_head(cid, projects[0])) or "")
    if not force:
        if (row.get("merge_heal_head") == head and row.get("merge_heal_kind") == kind
                and time.time() - float(row.get("merge_heal_ts") or 0) < MEASURE_RETRY_S):
            return False
        try:
            if _canvas.conversation_status(cid) in _BUSY_STATES:
                return False                      # never race a room's own turn
        except Exception:                                            # noqa: BLE001
            pass

    def mark(fresh):
        fresh["merge_heal_head"], fresh["merge_heal_kind"], fresh["merge_heal_ts"] = head, kind, time.time()
        if kind == "junk":                        # forces `hygiene_check` to scan again and spend a clean-up try
            fresh["hygiene_head"], fresh["hygiene_clean_tries"] = "", 0
        return fresh
    _records.update_goal(cid, mark)
    try:
        if kind == "run":
            _tests.gate_run(cid)
            _check.check_gate_run(cid)        # the task's own `check:` is a run too (cached per head: no second run when it is fresh)
        else:
            _check.restore_retired_tree(cid, row, head)       # the clean-up works in the room's own tree
            _hygiene.hygiene_check(cid)
    except Exception as e:                                           # noqa: BLE001
        _common.log("gate:", "%s: could not measure for the merge (%s): %s" % (str(cid)[:8], kind, str(e)[:100]))
        return False
    _common.log("gate:", "%s: \"%s\" - measured it myself (%s), judging again" % (str(cid)[:8], why[:40], kind))
    return True


def refusal_due_again(row):
    """True when the record's published refusal is to be asked again now: its code is one the rig measures or reads again
    (`REMEASURABLE_CODES`), or the gate's inputs moved since it was written (`mergecode.published_stale`: setting `gate.on_read`).
    2026-11-03: 030d9a39 kept "done, but no acceptance quote" for days after its quote problem was gone - green, strongly approved."""
    row = row or {}
    if _mergetruth.is_merged(row) or row.get("merge_ok") is not False:
        return False
    return row.get("merge_code") in REMEASURABLE_CODES or _code.published_stale(row, unknown=True)


def republish_remeasurable_refusal(cid):
    """Ask the merge gate again for a room whose recorded refusal is due again (`refusal_due_again`); what the rig can measure or clean
    itself is done first (`self_heal_refusal`). True when it asked."""
    row = _records.recall_goal(cid) or {}
    if not refusal_due_again(row):
        return False
    self_heal_refusal(cid, row.get("merge_why"), code=row.get("merge_code"))
    publish_merge_gate(cid)
    return True


def owner_merge_overlap(projects, branch):
    """(ok?, why): whether `branch`'s own changes touch any file the owner has real, uncommitted work
    in, in the project's main checkout - CR-only drift and PROJECT-MAP.md regeneration never count
    (`owner_real_dirt` shares `crlf_only_dirt`'s own classification).

    This is the condition that replaced "the main checkout must be perfectly clean" (`main_tree_clean`,
    rig-bridge-writeup-2026-09-28): a real edit of the owner's that the branch never goes near is not a
    reason to refuse a ready room's merge - only a file both sides touch is, and `git merge --ff-only`
    in the main checkout enforces the identical rule, file for file, when the merge actually runs
    (`git_finish_branch`) - this only says so before that, so the gate and the card agree with what
    will really happen, without ever building anything first.

    Never returns None: a read that fails is refused, the same way an unmeasured test run is - the
    unknown does not count as safe. A refusal is a `mergecode.GateWhy`: `unmeasured` (the tree was not read), `owner_tree` (the
    owner's work touches the branch's files), `other` (no branch or project).
    """
    if not branch or not projects:
        return False, _i18n.t("merge.policy.no_branch")
    overlap_all, auto_notes = [], []
    for project in projects:
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        script = _common.NL.join([
            "export LC_ALL=C",
            _git.base_branch_cmd(root),
            "cd %s" % root,
            'echo "СТАТУС-СТАРТ"',
            "git status --porcelain",
            'echo "СТАТУС-КІНЕЦЬ"',
            'git diff --ignore-cr-at-eol --quiet; echo "CRDIFF:$?"',
            'git diff --cached --ignore-cr-at-eol --quiet; echo "CRDIFFCACHED:$?"',
            'echo "ДИФФ-СТАРТ"',
            'git diff --name-only %s 2>/dev/null' % _git.diff_range(branch),
            'echo "ДИФФ-КІНЕЦЬ"',
        ])
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 90}) or {}
        except Exception as e:                                    # noqa: BLE001
            return False, _code.GateWhy(_i18n.t("merge.policy.overlap_failed", project=project, what=_i18n.t("merge.policy.overlap_unmeasured"), error=str(e)[:80]), _code.UNMEASURED)
        dirty, merge_files = [], []
        crdiff_ok = crdiff_cached_ok = False
        in_status = in_diff = False
        for line in str(out.get("stdout") or "").splitlines():
            stripped = line.strip()
            if stripped == "СТАТУС-СТАРТ":
                in_status = True
                continue
            if stripped == "СТАТУС-КІНЕЦЬ":
                in_status = False
                continue
            if stripped == "ДИФФ-СТАРТ":
                in_diff = True
                continue
            if stripped == "ДИФФ-КІНЕЦЬ":
                in_diff = False
                continue
            if line.startswith("CRDIFF:"):
                crdiff_ok = line.split(":", 1)[1].strip() == "0"
            elif line.startswith("CRDIFFCACHED:"):
                crdiff_cached_ok = line.split(":", 1)[1].strip() == "0"
            elif in_status and stripped:
                dirty.append(line)
            elif in_diff and stripped:
                merge_files.append(stripped)
        real = owner_real_dirt(dirty, crdiff_ok, crdiff_cached_ok)
        hit = sorted(set(real) & set(merge_files))
        if hit:
            # acceptance 2 (rig-bridge-2026-09-28): an untracked file whose content is already the
            # branch's own copy is not a real overlap - it is the same file this merge would have
            # written anyway. This advisory read never moves anything (it decides only whether to
            # let the room's merge be *attempted* at all); the actual move into a salvage directory
            # happens inside `git_finish_branch`, which is the only path that ever touches the tree.
            untracked = {ln[3:].strip() for ln in dirty if ln[:2] == "??"}
            untracked_hit = [p for p in hit if p in untracked]
            if untracked_hit:
                same = _finish._identical_untracked_paths(root, branch, untracked_hit)
                hit = sorted(set(hit) - set(same))
        if hit:
            # rig-bridge-2026-10-08-uncommitted-changes-say-who-made-them: the sentence names the writer, and a
            # machine's leftover is not a reason to wait - `git_finish_branch` saves it as a patch and clears it.
            codes = _dirt.dirt_codes(dirty)
            writers = _dirt.attribute_dirt(project, root, hit, _dirt.room_of_branch(branch), branch)
            cid_of = _dirt.room_of_branch(branch)
            mine = [p for p in hit if _dirt.resolvable(writers[p], codes.get(p, ""))]
            # a front-matter-only edit of the room's own task file is COMMITTED by the merge (`dirt.free_agent_leftovers`), the same answer it asks here
            committed = [p for p in hit if p not in mine and _dirt.settles_by_commit(project, root, cid_of, p, codes.get(p, ""), writers[p])]
            if committed:
                auto_notes.append(_i18n.t("merge.front_matter_committed", project=project, files=", ".join(committed[:8])))
            rest = [p for p in hit if p not in mine and p not in committed]
            if mine:
                auto_notes.append(_i18n.t("merge.policy.owner_leftover", project=project, files=", ".join(mine[:8])))
            if rest:
                overlap_all.append(_dirt.say_dirt(project, writers, rest))
    if overlap_all:
        return False, _code.GateWhy("; ".join(overlap_all), _code.OWNER_TREE)
    return True, "; ".join(auto_notes) or _i18n.t("merge.policy.no_overlap")


def diff_is_docs_only(projects, branch):
    """Whether the branch's diff holds no code file at all. None means we did not find out, and that is not "yes".

    Needed where the suite cannot be run at all: a package without a stack will never turn "green", and the merge
    button would refuse forever. But a branch of one markdown file cannot break the tests — and saying so plainly
    is more honest than either weakening the gate or keeping the work in a branch forever.
    """
    if not branch:
        return None
    seen_any = False
    for project in (projects or []):
        root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
        probe = (_git.base_branch_cmd(root) +
                 "git -C %s diff --name-only %s 2>/dev/null || echo NEMAE"
                 % (root, _git.diff_range(branch)))
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": probe, "timeout": 60}) or {}
        except Exception as e:                                    # noqa: BLE001
            _common.log("diff:", "could not read the file list: %s" % str(e)[:80])
            return None
        said = str(out.get("stdout") or out.get("output") or "")
        if "NEMAE" in said:
            return None
        for line in said.splitlines():
            name = line.strip()
            if not name:
                continue
            seen_any = True
            if not _runverdict.is_docs_path(name):
                return False
    return True if seen_any else None


AUTOMERGE_DENY_RE = re.compile(
    r"(^|/)migrations?/|(^|/)\.github/|(^|/)\.gitlab-ci|(^|/)Dockerfile|(^|/)docker-compose|"
    r"(^|/)deploy/|(^|/)\.freellm/|(^|/)compose\.demo\.yaml$|"
    r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|composer\.lock|pubspec\.lock|go\.sum)$", re.I)
LOCKFILE_MANIFESTS = {"package-lock.json": "package.json", "yarn.lock": "package.json", "pnpm-lock.yaml": "package.json",
                      "composer.lock": "composer.json", "pubspec.lock": "pubspec.yaml", "go.sum": "go.mod"}
LOCKFILE_SETTING = "automerge.lockfile_with_manifest"


def lockfile_travels_with_manifest(path, touched):
    """True when `path` is a lock file and the same diff changes the manifest beside it (`LOCKFILE_MANIFESTS`): a dependency change reviewed with its
    lock is one change, and a green, approved branch of it waited 4 days for the owner's merge (2026-11-20: vbb-10 moved the linter to ESLint 9, package.json
    and package-lock.json together, refused every pass for "touched forbidden paths: package-lock.json"). A lock file alone (nobody changed the manifest)
    stays denied: that is a dependency drift nobody asked for. Other denied paths (migrations, CI, Docker, deploy) are never lifted."""
    folder, _, name = str(path).rpartition("/")
    manifest = LOCKFILE_MANIFESTS.get(name.lower())
    return bool(manifest) and ((folder + "/" if folder else "") + manifest) in touched


def _lockfile_with_manifest_allowed():
    try:
        import rigcore.common.settings as _settings
        return bool(_settings.get(LOCKFILE_SETTING))
    except Exception:                                             # noqa: BLE001 - the default is on
        return True


# rig-apphost-2026-09-27: allow-listed regenerated files a room's own tooling drops into a
# project root without ever being asked to - PROJECT-MAP.md is rebuilt on demand and carries no
# edit worth blocking a merge over.
_CRLF_ALLOWLISTED_UNTRACKED = ("PROJECT-MAP.md",)

def __getattr__(name):
    """: the sentence for an unread owner tree, in the language in effect when it is read (not at import)."""
    if name == "OVERLAP_UNMEASURED":
        return _i18n.t("merge.policy.overlap_unmeasured")
    raise AttributeError("module %r has no attribute %r" % (__name__, name))


__all__ = ['LOCKFILE_MANIFESTS', 'lockfile_travels_with_manifest', 'AUTOMERGE_BLOCK_AFTER_S', 'AUTOMERGE_DENY_RE', 'AUTOMERGE_STICKY_HOLDS', 'MEASURE_RETRY_S', 'OVERLAP_UNMEASURED', 'REMEASURABLE_CODES', '_CRLF_ALLOWLISTED_UNTRACKED', 'automerge_clear_failure', 'automerge_conditions', 'automerge_diff_check', 'automerge_held_for', 'automerge_hold', 'automerge_key_shape_check', 'automerge_runaway_cap', 'automerge_track_failure', 'branch_without_source_change', 'carried_stage0', 'carry_hold', 'core_pin_gate', 'core_pin_problem', 'crlf_only_dirt', 'diff_is_docs_only', 'merge_allowed', 'owner_merge_allowed', 'OWNER_SOURCES', 'merge_failure_text', 'merge_gate', 'merge_tree_clean', 'merge_verdict', 'owner_merge_overlap', 'owner_real_dirt', 'publish_merge_gate', 'readable_subject', 'refusal_due_again', 'republish_remeasurable_refusal', 'review_approval_stale', 'room_outcome_blocks', 'self_heal_refusal']
