"""`rigcore.gate.rounds` - the two rule-only checks a fix round is held to, no model call
(rig-bridge-2026-09-30-a-fix-round-makes-the-branch-worse-and-nothing-notices, stages s1 and s2).

s1, `round_regression_check`: after every fix round the measured run and the diff are compared with
the best earlier round; a worse round is reset to the best round's commit, in the room's own worktree
and branch only, and the room is told. s2, `pre_review_gate`: before a review round is spent the diff
itself is checked for a deleted or emptied test file and for a dependency missing from its lock file;
the blocker goes to the worker like review findings do and no reviewer is started.

Scope, used by s1 (`scope_paths`): the files the best round touched over the base, plus every path or
directory named in the task text and in the open review findings. A round that changes a file outside
that set is worse - judged on the branch's OWN changes over the base at the head, never on what a base merge
brought in. Lock files, the task files and plans, and the hygiene generated/junk set (`never_scope`) are never
counted as outside scope. A room is reset once per set of reasons (`reset_once`). Only the first project of a
multi-project task is judged.
"""
import fnmatch
import json
import re
import time
from datetime import datetime

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.checkpointref as _checkpointref
import rigcore.common.config as _config
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.i18n as _i18n
import rigcore.common.prompts as _prompts
import rigcore.common.runverdict as _runverdict
import rigcore.common.settings as _settings
import rigcore.gate.hygiene as _hygiene
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import outcome as _outcome
from rigcore import records as _records
from rigcore import room as _room

LOCK_NAMES = ("composer.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "pubspec.lock", "go.sum")
# manifest -> (lock files that must know its packages, sections whose keys are packages)
MANIFESTS = {
    "composer.json": (("composer.lock",), ("require", "require-dev")),
    "package.json": (("package-lock.json", "pnpm-lock.yaml", "yarn.lock"),
                     ("dependencies", "devDependencies", "optionalDependencies")),
}
TEST_DIRS = ("tests", "test", "__tests__", "spec", "specs")
TEST_NAMES = ("*test.php", "test_*.py", "*_test.py", "*.test.*", "*.spec.*", "*_spec.*")
SNAPSHOTS_KEPT = 12


# ------------------------------------------------------------------ pure helpers
def failed_count(line, green=None):
    """Failed tests named by a run summary ("Tests: 6 failed, 301 passed"); 0 for a green run with no
    such count; None when the run cannot be read (an unmeasured round is never called worse by tests).
    One copy, `rigcore.outcome.run_failed_count`, also read by the host's dispatch."""
    return _outcome.run_failed_count(line, green)


def is_test_path(path):
    """A test file by name or directory: `tests/`-like directory segment, or a conventional test name."""
    parts = [p for p in str(path).replace("\\", "/").lower().split("/") if p]
    if not parts:
        return False
    if any(p in TEST_DIRS for p in parts[:-1]):
        return True
    return any(fnmatch.fnmatch(parts[-1], pat) for pat in TEST_NAMES)


def parse_diff(name_status, sizes=""):
    """`git diff --name-status` text (renames detected: `R<n>\\told\\tnew`) plus `<bytes>\\t<path>` size rows of the modified
    test-like files -> {"changed": [...], "deleted_tests": [...], "emptied_tests": [...], "added_tests": [...]}. Emptied = still there,
    0 bytes. A moved test is not a deleted one; both of its paths are changed. Added = a test file the round created (`A`)."""
    changed, deleted, emptied, added = [], [], [], []
    for line in str(name_status or "").splitlines():
        bits = line.split("\t")
        if len(bits) < 2:
            continue
        if bits[0][:1] == "R" and len(bits) >= 3:
            changed.append(bits[1])
        changed.append(bits[-1])
        if bits[0][:1] == "D" and is_test_path(bits[-1]):
            deleted.append(bits[-1])
        if bits[0][:1] == "A" and is_test_path(bits[-1]):
            added.append(bits[-1])
    for line in str(sizes or "").splitlines():
        size, _, path = line.partition("\t")
        if size.strip() == "0" and path and is_test_path(path):
            emptied.append(path)
    return {"changed": changed, "deleted_tests": deleted, "emptied_tests": emptied, "added_tests": added}


def task_named(row):
    """Path-like tokens (`app/Foo.php`, `src/`) from the task text and the open review findings."""
    text = " ".join(str(row.get(k) or "") for k in ("objective", "task", "title"))
    for f in (row.get("review_findings") or []):
        text += " " + str((f or {}).get("where") or "")
    toks = set(re.findall(r"[\w][\w./-]*\.[A-Za-z0-9]{1,6}\b", text))
    toks |= set(re.findall(r"[\w][\w./-]*/", text))
    return {t.strip(".,;:") for t in toks}


def path_named(path, names):
    """Whether `path` is one of the named files, sits under a named directory, or shares a named basename."""
    path = str(path)
    base = path.rsplit("/", 1)[-1]
    for n in names:
        if n.endswith("/"):
            if path.startswith(n) or ("/" + n) in ("/" + path):
                return True
        elif path == n or path.endswith("/" + n) or base == n:
            return True
    return False


def own_doc(path, row):
    """Whether `path` is the room's own task file or plan file - `docs/TASKS/[<dir>/]<task>*.md`,
    `docs/plans/PLAN-<task>*.md` (where the branch kept plans until the project was cut over) or
    `docs/TASKS/plans/PLAN-<task>*.md` (`prompts.PLAN_DIR`, design C1). The rig tells the room to write its evidence and
    its out-of-scope list there, so editing them is never "outside the task" (c262813d was reset, and lost its round, for exactly that)."""
    task = re.sub(r"[^A-Za-z0-9._-]+", "-", str(row.get("task") or "").strip()).strip("-")
    if not task:
        return False
    pat = (r"docs/(?:TASKS(?:/[\w-]+)?/%s"
           r"|plans/PLAN-%s"
           r"|TASKS/plans/PLAN-%s)[\w.-]*\.md" % (re.escape(task), re.escape(task), re.escape(task)))
    return re.fullmatch(pat, str(path)) is not None


def scope_paths(best, row):
    """(files the best round touched, names from the task text and open findings) - see module docstring."""
    return set((best or {}).get("files") or []), task_named(row)


def never_scope(path):
    """A path no round is ever judged on (`rounds.scope_own_over_base`): the task files and plans (`docs/TASKS/`, `prompts.PLAN_DIR` - the room's own
    notes and evidence live there, 10 resets of room 1d29941e were its `room-notes-s3.md`) and what hygiene owns - the generated and junk set (`node_modules`, `dist`,
    `examples/*.js` bundles, `.freellm/obs/`, test-runner artefacts): hygiene removes it or holds the merge, a round is never reset for it."""
    rel = "/".join(p for p in str(path or "").replace("\\", "/").split("/") if p)
    if rel.startswith("docs/TASKS/") or _prompts.is_plan_dir(rel):
        return True
    return _hygiene.path_is_generated(rel) or _hygiene.path_is_junk(rel, _git.HYGIENE_JUNK_DEFAULT)


def outside_task(paths, best, row):
    """The paths of `paths` outside the task: not touched by the best round (`best`, a snapshot, None: none yet), not named by the task text or
    an open finding, not a lock file, not a `never_scope` path (switch off: only the room's own task or plan file). The one scope rule of a round: the
    round guard (`worse_reasons`) and the rig's own application of a reviewer's patch (`review.patchapply`) both ask it."""
    files, names = scope_paths(best, row)
    own = _settings.get("rounds.scope_own_over_base")
    return [p for p in (paths or []) if p not in files and not path_named(p, names)
            and p.rsplit("/", 1)[-1] not in LOCK_NAMES and not (never_scope(p) if own else own_doc(p, row))]


def reason_key(reasons):
    """A set of round-guard reasons made comparable: the counts dropped (`files outside the task (2)`, `more failing tests: 6 against 4`), the files of a
    reason sorted, lower case. Two resets of one room with the same key are the same reset."""
    out = set()
    for reason in (reasons or []):
        text = " ".join(str(reason).lower().split())
        if text.startswith("more failing tests"):
            out.add("more failing tests")
            continue
        head, sep, tail = re.sub(r"\(\d+\)", "", text).partition(": ")
        out.add(head.strip() + sep + ", ".join(sorted(p.strip() for p in tail.split(",") if p.strip())))
    return frozenset(out)


def already_reset_for(row, reasons_en):
    """True when `row` already records a reset (`round_regressions`) for the same reasons: the room is not reset a second time for them. Never for a reason
    set that holds a test reason (more failing tests, a deleted or emptied test file): those reset every time, as before - a worse test run is a worse
    round, not a loop over a file."""
    key = reason_key(reasons_en)
    if any(k.startswith(("more failing tests", "test files deleted or emptied")) for k in key):
        return False
    return bool(key) and any(reason_key(e.get("reasons_en")) == key for e in (row.get("round_regressions") or []) if isinstance(e, dict))


def best_snapshot(snaps):
    """The best round so far: fewest failed tests among rounds not judged worse, an unmeasured round
    ranking last, ties going to the later round (it carries the review fixes)."""
    ok = [s for s in (snaps or []) if not s.get("worse")]
    if not ok:
        return None
    return min(ok, key=lambda s: (s["failed"] if s.get("failed") is not None else 10 ** 6,
                                  -(s.get("round") or 0)))


def worse_reasons(best, current, round_facts, row, lang="uk"):
    """Why `current` is worse than `best` - [] when it is not. `round_facts` is parse_diff of best..current.
    A test the round deleted or emptied counts only when the base has it (`current`'s own diff over the base says it is
    gone or empty): a test the branch itself added and then removed is the branch's to remove (vbb-tests-schema-roundtrip-fixtures).
    `lang="en"` gives the same reasons for the room (model-facing); the default is the card's words."""
    en = lang == "en"
    reasons = []
    bf, cf = best.get("failed"), current.get("failed")
    if bf is not None and cf is not None and cf > bf:
        reasons.append("more failing tests: %d against %d" % (cf, bf) if en
                       else _i18n.t("gate.rounds.more_failing", now=cf, was=bf))
    gone, empty = set(current.get("deleted_tests") or ()), set(current.get("emptied_tests") or ())
    dead = ([p for p in round_facts.get("deleted_tests") or [] if p in gone]
            + [p for p in round_facts.get("emptied_tests") or [] if p in empty])
    if dead:
        reasons.append("test files deleted or emptied: " + ", ".join(dead[:5]) if en
                       else _i18n.t("gate.rounds.tests_deleted", files=", ".join(dead[:5])))
    # A test file the round CREATED adds proof and touches nothing else: never "outside the task" (2026-10-27, room 2c5428a0: round 2 added the
    # e2e and unit tests its review asked for, ran green - 1211 unit, 50 e2e - and was reset to round 0 for packages/element/e2e/panel-zoom.spec.ts).
    added = set(round_facts.get("added_tests") or ())
    # The branch's OWN changes over the base at this head (`current["files"]`, the three-dot diff `scan_branch` took) minus the best round's files, not the two-dot
    # `best..head` round diff: that one lists what a merge of the base brought into the branch (10 resets of room 1270df07 undid the rig's own refresh merge).
    own_over_base = _settings.get("rounds.scope_own_over_base") and current.get("files") is not None
    changed = current["files"] if own_over_base else round_facts.get("changed") or []
    outside = [p for p in outside_task(changed, best, row) if p not in dead and p not in added]
    if outside:
        reasons.append("files outside the task (%d): %s" % (len(outside), ", ".join(outside[:5])) if en
                       else _i18n.t("gate.rounds.files_outside", n=len(outside), files=", ".join(outside[:5])))
    return reasons


def manifest_packages(text, sections):
    """Package names a composer.json / package.json declares; {} for text that is not JSON."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return set()
    out = set()
    for sec in sections:
        for name in ((data or {}).get(sec) or {}):
            if name == "php" or name.startswith(("ext-", "lib-")):
                continue
            out.add(name)
    return out


def in_lock(pkg, lock_text):
    """Whether a lock file's text names `pkg` (composer: `"name": "x"`; npm/pnpm/yarn: `x@`, `x:`, `node_modules/x`)."""
    pat = r"""(?<![\w@.-])%s(?=["'@:\s]|$)""" % re.escape(pkg)
    return bool(re.search(pat, lock_text or "", re.M))


# ------------------------------------------------------------------ git access
def _sh(script, timeout=150):
    out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": timeout}) or {}
    return str(out.get("stdout") or "")


def _sections(text, marks):
    found = {}
    for i, mark in enumerate(marks[:-1]):
        start = text.find(mark)
        if start < 0:
            continue
        start += len(mark)
        end = text.find(marks[i + 1], start)
        found[mark] = text[start:end if end >= 0 else None].strip("\n")
    return found


def _range_block(root, rng):
    return ('git -C "%s" diff -M --name-status %s 2>/dev/null; echo ===SIZES===; '
            'git -C "%s" diff --no-renames --name-only --diff-filter=M %s 2>/dev/null | grep -iE "test|spec" | '
            'while read -r p; do printf "%%s\\t%%s\\n" "$(git -C "%s" cat-file -s "@BR@:$p" 2>/dev/null)" "$p"; done; '
            % (root, rng, root, rng, root))


def scan_branch(cid, project, branch, since=None):
    """(diff over the base, diff since `since`) as parse_diff dicts; the second is {} without `since`.
    One shell round-trip, two-dot ranges like every other diff check here."""
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    body = "echo ===BASE===; " + _range_block(root, _git.diff_range("@BR@"))
    if since:
        body += "echo ===ROUND===; " + _range_block(root, '"@SINCE@".."@BR@"')
    body += "echo ===END==="
    script = _git.base_branch_cmd(root) + body.replace("@BR@", branch).replace("@SINCE@", str(since or ""))
    text = _sh(script)
    parts = re.split(r"===(?:BASE|ROUND)===\n?", text.split("===END===")[0])[1:]
    out = []
    for part in parts:
        ns, _, sizes = part.partition("===SIZES===")
        out.append(parse_diff(ns, sizes))
    return out[0] if out else {}, out[1] if len(out) > 1 else {}


def _manifest_dirs(changed):
    dirs = {}
    for p in changed:
        parts = p.split("/")
        if parts[-1] in MANIFESTS and not {"vendor", "node_modules"} & set(parts):
            dirs["/".join(parts[:-1])] = parts[-1]
    return dirs


def scan_dependencies(cid, project, branch, changed):
    """Blockers for packages a changed manifest adds that no lock file of the branch knows."""
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    blockers = []
    for d, mname in sorted(_manifest_dirs(changed).items()):
        rel = (d + "/" if d else "") + mname
        locks, sections = MANIFESTS[mname]
        script = (_git.base_branch_cmd(root)
                  + 'echo ===B===; git -C "%s" show "$BASE:%s" 2>/dev/null; echo ===H===; '
                    'git -C "%s" show "%s:%s" 2>/dev/null; echo ===E===' % (root, rel, root, branch, rel))
        sec = _sections(_sh(script, 60), ("===B===", "===H===", "===E==="))
        added = sorted(manifest_packages(sec.get("===H===", ""), sections)
                       - manifest_packages(sec.get("===B===", ""), sections))
        if not added:
            continue
        lock_paths = [(d + "/" if d else "") + name for name in locks]
        pats = " ".join("-e '%s'" % p.replace("'", "") for p in added)
        cmds = "".join('echo "===L %s==="; git -C "%s" cat-file -e "%s:%s" 2>/dev/null && echo EXISTS && '
                       'git -C "%s" show "%s:%s" | grep -F %s; '
                       % (lp, root, branch, lp, root, branch, lp, pats) for lp in lock_paths)
        text = _sh(cmds + "echo ===LEND===", 60)
        known, have_lock = set(), False
        for chunk in re.split(r"===L ", text)[1:]:
            body = chunk.split("===", 1)[1] if "===" in chunk else ""
            if "EXISTS" not in body:
                continue
            have_lock = True
            for pkg in added:
                if in_lock(pkg, body):
                    known.add(pkg)
        if not have_lock:
            continue                                      # no lock file at all: nothing to be missing from
        for pkg in added:
            if pkg not in known:
                blockers.append({"kind": "dep_not_locked", "path": rel, "package": pkg,
                                 "what": _i18n.t("gate.rounds.dep_not_locked", pkg=pkg, manifest=mname,
                                                 locks=", ".join(locks))})
    return blockers


def _reset_to(cid, row, branch, sha, head):
    """Reset the room's own worktree to `sha`; refuse (False) unless it stands on `branch` and `sha` is
    an ancestor of `head`. Never pushes, never touches another branch."""
    home = _git.task_home(cid, row)
    if not home or not sha:
        return False
    script = ('H="%s"; [ "$(git -C "$H" symbolic-ref --short HEAD 2>/dev/null)" = "%s" ] || { echo RIG_NOBRANCH; exit 0; }; '
              'git -C "$H" merge-base --is-ancestor %s %s || { echo RIG_NOANC; exit 0; }; '
              'git -C "$H" reset --hard %s >/dev/null 2>&1 && echo RIG_RESET_OK || echo RIG_RESET_FAIL'
              % (home, branch, sha, head, sha))
    return "RIG_RESET_OK" in _sh(script, 120)


def _set_checkpoint(cid, project, sha):
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    _sh('git -C "%s" update-ref refs/rig/best/%s %s' % (root, cid, sha), 60)


def _keep_checkpoint(cid, project, sha):
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    return _checkpointref.keep_head(_checkpointref.canvas_runner(root, _canvas.oh_post), cid, sha)


def checkpoint_sha(cid, project):
    """The commit `refs/rig/best/<cid>` names, "" when there is none yet."""
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    out = _sh('git -C "%s" rev-parse --verify -q refs/rig/best/%s 2>/dev/null' % (root, cid), 60).strip()
    return out if re.fullmatch(r"[0-9a-f]{7,40}", out) else ""


def copy_checkpoint(src, dst, project):
    """Point the best-checkpoint ref of a clean round's new room at the same commit as the old one's, so
    the s1 comparison in the new room still measures against the best round so far. Returns the sha or ""."""
    sha = checkpoint_sha(src, project)
    if sha:
        _set_checkpoint(dst, project, sha)
    return sha


def paths_on_branch(project, branch, paths):
    """The subset of `paths` present on `branch`: as a full path, or as a trailing path (`Foo.php` for
    `app/Foo.php`). One shell round-trip; paths are restricted to [\\w./-] before they touch a shell."""
    safe = [p for p in dict.fromkeys(paths) if re.fullmatch(r"[\w][\w./-]*", p)]
    if not safe:
        return set()
    root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
    script = ('L=$(git -C "%s" ls-tree -r --name-only "%s" 2>/dev/null); for p in %s; do '
              'printf "%%s\\n" "$L" | awk -v p="$p" \'$0==p || substr($0, length($0)-length(p)) == "/" p {f=1} '
              'END{exit !f}\' && echo "RIG_HAS $p"; done'
              % (root, branch, " ".join('"%s"' % p for p in safe)))
    found = {ln.split(" ", 1)[1] for ln in _sh(script, 120).splitlines() if ln.startswith("RIG_HAS ")}
    return found


# ------------------------------------------------------------------ s1
def _snapshot(row, head, rounds, base_facts, worse):
    measured = _runverdict.same_head(row.get("test_head"), head)
    return {"round": rounds, "head": head, "at": datetime.utcnow().isoformat(), "worse": bool(worse),
            "failed": failed_count(row.get("test_line"), row.get("test_green")) if measured else None,
            "line": str(row.get("test_line") or "")[:160] if measured else "",
            "files": (base_facts.get("changed") or [])[:300],
            "deleted_tests": base_facts.get("deleted_tests") or [], "emptied_tests": base_facts.get("emptied_tests") or []}


def _revert_message(n, m, reasons, sha):
    """The fix item after a reset to a better round (English, model-facing; `reasons` are the rig's own words)."""
    return _prompts.numbered([
        "Round %d was worse than round %d (%s). The rig reset the branch to round %d's commit %s; your round %d "
        "changes are gone. Start from this commit and fix the findings one by one. Do not delete or empty tests, "
        "do not touch files outside the task, add no dependency without the lock file."
        % (n, m, "; ".join(str(r) for r in reasons), m, str(sha)[:7], n)])


def round_regression_check(cid):
    """s1: compare the round that just ended with the best earlier one; reset to the best when worse.

    Returns True when the branch was reset (the caller should let the room work, not go on to review).
    Once per branch head. The checkpoint ref `refs/rig/best/<cid>` follows the best round's commit; the
    event lands in the goal record as `round_regressions`, on the card as one note, and in the room's
    next message.
    """
    row = _records.recall_goal(cid) or {}
    branch = row.get("branch")
    projects = _records.row_projects(row)
    if not branch or not projects:
        return False
    project = projects[0]
    head = str(_git.branch_head(cid, project) or "")
    snaps = list(row.get("round_snapshots") or [])
    if not head or any(s.get("head") == head for s in snaps):
        return False
    rounds = _fixbudget.total(row)                       # the index of this round, whatever kind sent it
    best = best_snapshot(snaps)
    base_facts, round_facts = scan_branch(cid, project, branch, best["head"] if best else None)
    reasons, reasons_en = [], []
    if best:
        current = _snapshot(row, head, rounds, base_facts, False)
        reasons = worse_reasons(best, current, round_facts, row)
        reasons_en = worse_reasons(best, current, round_facts, row, lang="en")
    row = _records.recall_goal(cid) or row
    # One reset per (room, set of reasons) (`rounds.reset_once`): 80 of 192 resets in 14 days were the same reset again (room 1d29941e, 10 times in 11 h for its own
    # notes file). A repeat keeps the head and its snapshot, the room goes on to review, and the reviewer's brief names what the guard saw (`brief.guard_block`).
    repeat = bool(reasons) and _settings.get("rounds.reset_once") and already_reset_for(row, reasons_en)
    snap = _snapshot(row, head, rounds, base_facts, bool(reasons) and not repeat)
    snaps.append(snap)
    snaps = snaps[-SNAPSHOTS_KEPT:]
    row["round_snapshots"] = snaps
    if repeat:
        row["round_guard"] = {"head": head, "round": rounds, "reasons": reasons_en, "at": time.time()}
        _records.save_goal(cid, row)
        top = best_snapshot(snaps)
        if top and top["head"] == head:
            _set_checkpoint(cid, project, head)
        _common.log("rounds:", "%s: round %d: the same reasons as an earlier reset - kept, not reset again (%s)" % (str(cid)[:8], rounds, "; ".join(reasons_en)[:200]))
        return False
    if not reasons:
        _records.save_goal(cid, row)
        top = best_snapshot(snaps)
        if top and top["head"] == head:
            _set_checkpoint(cid, project, head)
        return False
    _keep_checkpoint(cid, project, head)                 # the head the reset throws away stays reachable (`checkpointref`)
    if not _reset_to(cid, row, branch, best["head"], head):
        snap["worse"] = False                            # could not undo it: do not call the head bad
        _records.save_goal(cid, row)
        _common.log("rounds:", "%s: round %d is worse, but the branch was not reset - %s" % (str(cid)[:8], rounds, "; ".join(reasons)))
        return False
    event = {"round": rounds, "best_round": best["round"], "reasons": reasons, "reasons_en": reasons_en, "from": head,
             "to": best["head"], "at": time.time()}
    row["round_regressions"] = (list(row.get("round_regressions") or []) + [event])[-10:]
    row["test_head"] = ""                                # the tree changed under the last measurement
    if not _fixbudget.spent(row, "regression") and _room.deliver_review(
            cid, branch, _revert_message(rounds, best["round"], reasons_en, best["head"])):
        _fixbudget.bump(row, "regression")
    _records.save_goal(cid, row)
    line = _i18n.t("gate.rounds.regressed", round=rounds, best=best["round"])
    try:
        _records.card_update(cid, lambda st: st.__setitem__("round_regression", dict(event, line=line)))
        _notify.card_note(cid, "%s (%s)." % (line, "; ".join(reasons)))
    except Exception as e:                                # noqa: BLE001
        _common.log("rounds:", "%s: could not update the card: %s" % (str(cid)[:8], str(e)[:80]))
    _common.log("rounds:", "%s: %s - %s" % (str(cid)[:8], line, "; ".join(reasons)))
    return True


# ------------------------------------------------------------------ s2
def pre_review_blockers(cid, project, branch, row):
    """The blockers found in the branch's own diff: deleted or emptied test files (always: naming a
    test in the task is no licence to delete it) and new dependencies missing from the lock file."""
    facts, _ = scan_branch(cid, project, branch)
    out = []
    out += [{"kind": "test_deleted", "path": p, "what": _i18n.t("gate.rounds.test_deleted")}
            for p in facts.get("deleted_tests") or []]
    out += [{"kind": "test_emptied", "path": p, "what": _i18n.t("gate.rounds.test_emptied")}
            for p in facts.get("emptied_tests") or []]
    out.extend(scan_dependencies(cid, project, branch, facts.get("changed") or []))
    return out


def pre_review_fix_note(blockers, base=""):
    """The room's fix items for the pre-review blockers (R9), each with a command the git hook allows."""
    items = []
    for b in (blockers or []):
        if b.get("kind") in ("test_deleted", "test_emptied"):
            items.append(_prompts.deleted_test_item(b.get("path"), base))
        elif b.get("kind") == "dep_not_locked":
            items.append(_prompts.dependency_item("%s: new dependency `%s` is not in the lock file"
                                                  % (b.get("path"), b.get("package") or "?")))
        else:
            items.append("%s: %s" % (b.get("path"), b.get("what")))
    return _prompts.numbered(items)


def pre_review_gate(cid):
    """s2: True when a reviewer must not be started for this head because the rig itself found a blocker.

    The blocker goes to the worker once per head, the way review findings do (bounded by the same
    `AUTO_FIX_ROUNDS_MAX`), and is shown on the card as `prereview`. No reviewer round is spent.
    """
    row = _records.recall_goal(cid) or {}
    branch = row.get("branch")
    projects = _records.row_projects(row)
    if not branch or not projects:
        return False
    head = str(_git.branch_head(cid, projects[0]) or "")
    if head and row.get("prereview_head") == head:
        blockers = row.get("prereview_blockers") or []
    else:
        blockers = pre_review_blockers(cid, projects[0], branch, row)
        row = _records.recall_goal(cid) or row
        row["prereview_head"], row["prereview_blockers"] = head, blockers
        _records.save_goal(cid, row)
        line = "; ".join("%s: %s" % (b["path"], b["what"]) for b in blockers) or _i18n.t("gate.rounds.clean")
        try:
            _records.card_update(cid, lambda st: st.__setitem__(
                "prereview", {"ok": not blockers, "line": line, "items": blockers}))
        except Exception as e:                            # noqa: BLE001
            _common.log("pre-review:", "%s: could not update the card: %s" % (str(cid)[:8], str(e)[:80]))
    if not blockers:
        return False
    if row.get("prereview_sent_head") == head or _fixbudget.spent(row, "prereview"):
        return True
    if _room.deliver_review(cid, branch, pre_review_fix_note(blockers, _git.base_branch_name(projects[0]))):
        row = _records.recall_goal(cid) or row
        _fixbudget.bump(row, "prereview")
        row["prereview_sent_head"] = head
        _records.save_goal(cid, row)
        try:
            _notify.card_note(cid, _i18n.t("gate.rounds.prereview_note", n=len(blockers)))
        except Exception:                                 # noqa: BLE001
            pass
    return True


__all__ = ['already_reset_for', 'never_scope', 'reason_key', 'pre_review_fix_note','best_snapshot', 'outside_task', 'checkpoint_sha', 'copy_checkpoint', 'paths_on_branch', 'failed_count', 'in_lock', 'is_test_path', 'manifest_packages', 'parse_diff',
           'path_named', 'pre_review_blockers', 'pre_review_gate', 'round_regression_check', 'scan_branch',
           'scan_dependencies', 'scope_paths', 'task_named', 'worse_reasons']
