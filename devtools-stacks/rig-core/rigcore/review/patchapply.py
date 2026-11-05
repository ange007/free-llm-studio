"""`rigcore.review.patchapply` - a reviewer's small, clean patch is applied by the rig instead of sent to an author round or filed as a task.

rig-review-2026-10-27-a-finding-carries-its-fix, rig-review-2026-11-02-a-project-applies-the-reviewers-own-fixes-by-default. A blocking finding and an
improvement may carry their fix as a unified diff against the head the reviewer read (`findings.clean_patch`). When a round lands with a verdict (`ok`
or `changes`), `apply_round` judges each patch of its blocking findings and of the improvements that round gave: `judge` (pure) - it writes only the
task's files (`gate.rounds.outside_task`, the round guard's own scope rule) and changes at most `review.patch_max_lines` lines; then, in the room's own
tree, it applies cleanly on the reviewed head (`git apply --check --recount`). The project's own setting `project.review_fixes` (on unless the owner
turned it off) is the one switch: on - the clean ones are applied in ONE commit of the rig's own, their findings and improvements are marked `applied`
(`findings.unapplied` leaves a finding out of the author's round and an improvement out of the improvement task) and the head moves: the gate measures
it and a re-review reads only that commit (`review.recheck`), by a reader that is not the patch's author (`findings.patch_authors`, excluded by
`independence.pick_for_task`); off - the same verdicts are recorded (`review_patch_log`, mode `shadow`) and nothing is applied. Either way every
judged round is logged. A fix may come as `edits` `[{file, find, replace}]` instead (v6 tool; rig-review-2026-11-02-a-reviewers-fix-is-a-find-and-replace-not-a-diff):
`build_edits` reads the files at the reviewed head and `findings.build_patch` builds the diff (`find` exactly once, else `find_missing` / `find_ambiguous`,
a `not_clean` verdict), and it goes the same way as a diff. The reviewer is never the fixer of record: it only wrote the diff. At most `SIDE_CAP` applied rounds a task (`fixbudget`,
kind `patch`), which also ends the loop of an approval, a commit of its improvements, a re-check with new ones.
"""
import base64
import shlex
import time

from rigcore import canvas as _canvas
from rigcore import common as _common
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.i18n as _i18n
import rigcore.common.settings as _settings
from rigcore import findings as _findings
import rigcore.review.patchguard as _guard
import rigcore.gate.refresh as _refresh
import rigcore.gate.rounds as _rounds
from rigcore import notify as _notify
from rigcore import records as _records

SETTING = "project.review_fixes"                     # per project, on by default: on applies, off only records (`mode` shadow)
LINES_SETTING = "review.patch_max_lines"
AUTHORS_KEY = _findings.PATCH_AUTHORS_KEY            # the patch's author may not read the re-check (`findings.patch_authors`)
LOG_KEY = "review_patch_log"
LOG_KEEP = 10
# What this module changes on a task's record (`_persist`).
KEYS = ("review_findings", "review_improvements", LOG_KEY, AUTHORS_KEY) + _fixbudget.COUNTER_KEYS
# A verdict per finding or improvement. `clean` is a patch that passed every rule and `git apply --check` (shadow: what would have been applied).
NO_PATCH, TOO_BIG, OUTSIDE, NOT_CLEAN, CLEAN, APPLIED = "no_patch", "too_big", "outside", "not_clean", "clean", "applied"
SCRIPT = r'''t=@T@; b=@B@; h=@H@; mode=@M@; msg=@G@
[ "$(git -C "$t" branch --show-current)" = "$b" ] || { echo "RIG_PATCH:skipped:the tree does not stand on $b"; exit 0; }
[ "$(git -C "$t" rev-parse HEAD)" = "$h" ] || { echo "RIG_PATCH:skipped:the branch is no longer at the reviewed head"; exit 0; }
[ -z "$(git -C "$t" status --porcelain --untracked-files=no)" ] || { echo "RIG_PATCH:skipped:the tree has uncommitted edits"; exit 0; }
d=$(mktemp -d)
one() {
  printf '%s' "$2" | base64 -d > "$d/$1.diff"
  if git -C "$t" apply --check --recount "$d/$1.diff" 2>"$d/$1.err"; then
    if [ "$mode" = on ]; then
      if git -C "$t" apply --recount --index "$d/$1.diff" 2>"$d/$1.err"; then echo "RIG_PATCH_ITEM:$1:applied"; else echo "RIG_PATCH_ITEM:$1:not_clean:$(tail -n 1 "$d/$1.err" | cut -c1-160)"; fi
    else echo "RIG_PATCH_ITEM:$1:clean"; fi
  else echo "RIG_PATCH_ITEM:$1:not_clean:$(tail -n 1 "$d/$1.err" | cut -c1-160)"; fi
}
@ITEMS@
if [ "$mode" = on ] && ! git -C "$t" diff --cached --quiet; then
  if git -C "$t" -c user.name=rig-review -c user.email=rig-review@local commit -q -m "$msg" >/dev/null 2>"$d/commit.err"; then echo "RIG_PATCH:committed:$(git -C "$t" rev-parse HEAD)"
  else git -C "$t" reset -q --hard "$h"; echo "RIG_PATCH:failed:the commit was refused: $(tail -n 1 "$d/commit.err" | cut -c1-160)"; fi
fi
rm -rf "$d"; echo RIG_PATCH:done'''


def mode(projects):
    """`on` when the task's one project applies its reviewers' fixes (`project.review_fixes`, on unless the owner turned it off), else `shadow`: the
    verdicts are recorded and nothing is applied. A task over several projects reads `shadow` (`apply_round` skips it anyway)."""
    projects = list(projects or [])
    try:
        return "on" if len(projects) == 1 and _settings.get(SETTING, projects[0]) is True else "shadow"
    except Exception:                                             # noqa: BLE001 - an unreadable store applies nothing
        return "shadow"


def max_lines():
    try:
        return int(_settings.get(LINES_SETTING))
    except Exception:                                             # noqa: BLE001
        return int(_settings.BY_KEY[LINES_SETTING].default)


def judge(findings, row, limit, improvements=()):
    """[{index, hash, where, lines, files, verdict}] for every blocking finding, then (`improvement` true, `index` counted on past the findings) every
    improvement that carries a patch: `no_patch`, `too_big` (over `limit` changed lines), `outside` (a file the round guard would call outside the task)
    or `candidate` (to be tried with `git apply --check`). Pure."""
    best = _rounds.best_snapshot((row or {}).get("round_snapshots"))
    findings = list(findings or [])
    pool = [(index, f, False) for index, f in enumerate(findings) if isinstance(f, dict) and not f.get("kind")]
    pool += [(len(findings) + n, f, True) for n, f in enumerate(improvements or []) if isinstance(f, dict) and (f.get("patch") or f.get("edits"))]
    out = []
    for index, f, improvement in pool:
        if f.get("applied"):
            continue                                              # applied already
        item = dict({"index": index, "hash": _findings.finding_hash(f), "where": str(f.get("where") or "")[:120]},
                    **({"improvement": True} if improvement else {}), **({"edits": True} if f.get("edits") else {}))
        if f.get("edit_error"):                                   # the diff could not be built from the edits (`build_edits`): find_missing, find_ambiguous
            out.append(dict(item, verdict=NOT_CLEAN, why=str(f["edit_error"])[:160]))
            continue
        if not f.get("patch"):
            out.append(dict(item, verdict=NO_PATCH))
            continue
        stats = _findings.patch_stats(f["patch"])
        item.update(lines=stats["lines"], files=stats["files"][:5])
        if not stats["files"] or stats["lines"] > int(limit):
            item["verdict"] = TOO_BIG
        elif _rounds.outside_task(stats["files"], best, row):
            item["verdict"] = OUTSIDE
        else:
            item["verdict"] = "candidate"
        out.append(item)
    return out


def read_answer(text):
    """(state, why, commit, {index: (verdict, why)}) from the script's output; state "" when it said nothing readable."""
    state, why, commit, items = "", "", "", {}
    for line in str(text or "").splitlines():
        if line.startswith("RIG_PATCH_ITEM:"):
            bits = line.split(":", 3)
            if len(bits) >= 3 and bits[1].isdigit():
                items[int(bits[1])] = (bits[2], bits[3] if len(bits) > 3 else "")
        elif line.startswith("RIG_PATCH:"):
            kind, _, rest = line[len("RIG_PATCH:"):].partition(":")
            if kind == "committed":
                commit = rest.strip()
            elif kind in ("skipped", "failed"):
                state, why = kind, rest.strip()
            elif kind == "done" and not state:
                state = "done"
    return state, why, commit, items


READ_SCRIPT = r'''t=@T@; h=@H@
rd() { s=$(git -C "$t" cat-file -s "$h:$2" 2>/dev/null) || { echo "RIG_FILE:$1:missing"; return; }
  if [ "$s" -gt 400000 ]; then echo "RIG_FILE:$1:missing"; else echo "RIG_FILE:$1:=$(git -C "$t" show "$h:$2" | base64 | tr -d '\n')"; fi; }
@ITEMS@
echo RIG_FILE:done'''


def read_files(root, head, paths):
    """{path: text or None} of `paths` as the reviewed `head` has them (one shell round-trip; a missing or over-400 kB file is None). Raises when git did not answer."""
    paths = list(paths)
    items = "\n".join("rd %d %s" % (n, shlex.quote(p)) for n, p in enumerate(paths))
    command = READ_SCRIPT.replace("@T@", shlex.quote(root)).replace("@H@", shlex.quote(head)).replace("@ITEMS@", items)
    out = _canvas.oh_post("/bash/execute_bash_command", {"command": command, "timeout": 60}) or {}
    got, done = {}, False
    for line in str(out.get("stdout") or "").splitlines():
        if line.startswith("RIG_FILE:"):
            bits = line.split(":", 2)
            if bits[1] == "done":
                done = True
            elif bits[1].isdigit() and int(bits[1]) < len(paths) and len(bits) == 3:
                got[paths[int(bits[1])]] = base64.b64decode(bits[2][1:]).decode("utf-8", "replace") if bits[2].startswith("=") else None
    if not done:
        raise RuntimeError("no answer")
    return got


def build_edits(root, head, entries):
    """`entries` (findings or improvements) with a `patch` built from every `edits` that has none yet (`findings.build_patch` on the files of the reviewed
    `head`), or an `edit_error` (`find_missing`, `find_ambiguous`, `file_missing`, `unreadable`) when the diff could not be built."""
    need = [e for e in entries if isinstance(e, dict) and e.get("edits") and not e.get("patch") and not e.get("applied")]
    if not need:
        return list(entries)
    paths = sorted({ed["file"].replace("\\", "/") for e in need for ed in e["edits"]})
    try:
        files, err = read_files(root, head, paths), ""
    except Exception as e:                                        # noqa: BLE001
        files, err = {}, "unreadable: git did not answer: %s" % str(e)[:80]
    out = []
    for e in entries:
        if not (isinstance(e, dict) and e in need):
            out.append(e)
        elif err:
            out.append(dict(e, edit_error=err))
        else:
            patch, why = _findings.build_patch(e["edits"], files.get)
            out.append(dict(e, patch=patch) if patch else dict(e, edit_error=why))
    return out


def apply_script(root, branch, head, run_mode, patches, message):
    """The one shell round-trip: the checks on the tree, then `git apply --check` (and, `on`, the apply) of each `(index, patch)`, then one commit."""
    items = "\n".join("one %d %s" % (index, shlex.quote(base64.b64encode(patch.encode("utf-8")).decode("ascii"))) for index, patch in patches)
    return (SCRIPT.replace("@T@", shlex.quote(root)).replace("@B@", shlex.quote(branch)).replace("@H@", shlex.quote(head))
            .replace("@M@", shlex.quote(run_mode)).replace("@G@", shlex.quote(message)).replace("@ITEMS@", items))


TAKE_BACK = r'''t=@T@; h=@H@; c=@C@
if [ "$(git -C "$t" rev-parse HEAD)" = "$c" ] && git -C "$t" reset -q --hard "$h"; then echo RIG_PATCH:taken_back; else echo RIG_PATCH:kept; fi'''


def guard_commit(cid, prow, project, judged, commit, applied, patch_of):
    """"" when the rig's commit of the patches may stay, else why it was taken back (`review.patchguard`: a duplicate attribute, a `validate_code` FAIL on
    the touched files the base does not have): the branch is reset to the reviewed head `judged`, the reason is logged and noted on the card, and the
    findings of the round stay unapplied - they go to the author. An unreadable file, a silent checker or a reset that did not happen keep the commit."""
    paths = sorted({p for i in applied for p in _findings.patch_stats(patch_of[i["index"]])["files"]})
    root = _records.task_root(cid, project)
    try:
        refused = _guard.patch_refusal(project, str(cid)[:8], read_files(root, judged, paths), read_files(root, commit, paths), paths)
    except Exception as e:                                        # noqa: BLE001 - not measured keeps the patch; the gate measures the head anyway
        _common.log("review:", "%s: the patch's commit was not checked: %s" % (str(cid)[:8], str(e)[:80]))
        return ""
    if not refused:
        return ""
    command = TAKE_BACK.replace("@T@", shlex.quote(root)).replace("@H@", shlex.quote(judged)).replace("@C@", shlex.quote(commit))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": command, "timeout": 60}) or {}
    except Exception as e:                                        # noqa: BLE001
        out = {"stdout": "", "error": str(e)}
    if "RIG_PATCH:taken_back" not in str(out.get("stdout") or ""):
        _common.log("review:", "%s: the reviewer's patch %s is refused (%s) but the branch could not be reset" % (str(cid)[:8], commit[:12], refused[:120]))
        return ""
    _common.log("review:", "%s: the reviewer's patch %s is dropped, the branch stays at %s: %s" % (str(cid)[:8], commit[:12], judged[:12], refused[:160]))
    try:
        _notify.card_note(cid, _i18n.t("review.patch.dropped", where=", ".join(i["where"] for i in applied)[:200], why=refused[:200]))
    except Exception as e:                                        # noqa: BLE001
        _common.log("review:", "%s: could not note the dropped patch on the card: %s" % (str(cid)[:8], str(e)[:80]))
    return refused


def _persist(cid, prow):
    """Write what this module changed on `prow` (`KEYS`) onto the stored record. `prow` itself is what the landing saves next, so the two agree."""
    def put(fresh):
        fresh.update({key: prow[key] for key in KEYS if key in prow})
        return fresh
    _records.update_goal(cid, put)


def apply_round(cid, prow, judged, authors, round_no):
    """Judge (and, with the project's `project.review_fixes` on, apply) the patches of a landed round: its blocking findings' and the improvements this
    round gave (`round` == `round_no`). Changes `prow` in place and on the stored record (`_persist`). Returns the log entry, or None when no finding and
    no improvement of the round carries a patch. The record keeps the entry (`review_patch_log`); on `on`, a commit marks its findings and improvements
    `applied`, names the patch's authors (`review_patch_by`) and counts one `patch` round. An improvement's patch text is dropped once judged (it
    served this round only). A whole round is skipped, with the reason, when the task spans several projects, the room is working, its tree is off the
    branch, dirty or past the reviewed head, or the task's patch rounds are spent; then the findings go to the author and the improvements are filed."""
    run_mode = mode(_records.row_projects(prow))
    findings = list((prow or {}).get("review_findings") or [])
    # an improvement's patch is for the round that gave it: an older one (a round that failed half-way) is judged never again
    pending = [i if not isinstance(i, dict) or int(i.get("round") or 0) == int(round_no) else _findings.without_patch(i)
               for i in (prow or {}).get("review_improvements") or []]
    if not any(isinstance(f, dict) and (f.get("patch") or f.get("edits")) and not f.get("kind") for f in findings) \
            and not any(isinstance(i, dict) and (i.get("patch") or i.get("edits")) for i in pending):
        return None
    projects = _records.row_projects(prow)
    if len(projects) == 1 and prow.get("branch") and prow.get("worktree") and judged:
        root = _records.task_root(cid, projects[0])               # the diff of an `edits` fix is built from the reviewed head's own files
        findings, pending = build_edits(root, str(judged), findings), build_edits(root, str(judged), pending)
    items = judge(findings, prow, max_lines(), pending)
    entry = {"round": round_no, "head": str(judged or ""), "mode": run_mode, "at": time.time(), "items": items, "state": "", "why": "", "commit": ""}
    candidates = [i for i in items if i["verdict"] == "candidate"]
    patch_of = {i["index"]: (pending[i["index"] - len(findings)] if i.get("improvement") else findings[i["index"]])["patch"] for i in candidates}
    why = ""
    if len(projects) != 1 or not prow.get("branch") or not prow.get("worktree"):
        why = "the task has no tree of its own on one project"
    elif run_mode == "on" and _fixbudget.spent(prow, "patch"):
        why = "the task's rounds of applied patches are spent"
    elif not judged:
        why = "the reviewed head is not known"
    elif candidates and _refresh.working_now(cid, prow):
        why = "the room is working"
    state, commit, answers = "", "", {}
    if why or not candidates:
        state = "skipped" if why else "none"
    else:
        message = "review: the reviewer's patch for %s (round %s)" % (", ".join(i["where"] for i in candidates)[:120], round_no)
        try:
            out = _canvas.oh_post("/bash/execute_bash_command", {"command": apply_script(_records.task_root(cid, projects[0]), str(prow["branch"]), str(judged),
                                                                                    run_mode, sorted(patch_of.items()), message), "timeout": 180}) or {}
            state, why, commit, answers = read_answer(out.get("stdout"))
        except Exception as e:                                    # noqa: BLE001
            state, why = "failed", "git did not answer: %s" % str(e)[:100]
        for item in candidates:
            verdict, said = answers.get(item["index"], (NOT_CLEAN, why or "no answer"))
            item["verdict"] = verdict if verdict in (CLEAN, APPLIED, NOT_CLEAN) else NOT_CLEAN
            if said:
                item["why"] = said[:160]
        if commit and not any(i["verdict"] == APPLIED for i in candidates):
            commit = ""
        state = state or "failed"
        if commit:
            refused = guard_commit(cid, prow, projects[0], str(judged), commit, [i for i in candidates if i["verdict"] == APPLIED], patch_of)
            if refused:                                           # the branch is back at the reviewed head; the findings stay the author's
                for item in candidates:
                    if item["verdict"] == APPLIED:
                        item.update(verdict=NOT_CLEAN, why=("the check refused the commit: " + refused)[:160])
                state, why, commit = "dropped", refused[:200], ""
    entry.update(state=state, why=why, commit=commit)
    # what the author round would have been spared: every blocking finding clean (shadow) or applied (on); improvements never had an author round
    blocking = [i for i in items if not i.get("improvement")]
    entry["author_round_saved"] = bool(blocking) and all(i["verdict"] in (CLEAN, APPLIED) for i in blocking)
    applied = {i["index"] for i in candidates if i["verdict"] == APPLIED} if run_mode == "on" and commit else set()
    # a finding keeps the diff built from its edits (the author's round reads it) and not the edits themselves
    prow["review_findings"] = [dict({k: v for k, v in f.items() if k != "edits"}, **({"applied": commit} if n in applied else {})) if isinstance(f, dict) else f
                               for n, f in enumerate(findings)]
    prow["review_improvements"] = [_findings.without_patch(dict(i, applied=commit) if len(findings) + n in applied else i) if isinstance(i, dict) else i
                                   for n, i in enumerate(pending)]
    prow[LOG_KEY] = (list(prow.get(LOG_KEY) or []) + [entry])[-LOG_KEEP:]
    if applied:
        prow[AUTHORS_KEY] = {"models": [m for m in dict.fromkeys(authors or []) if m], "commit": commit, "head": str(judged)}
        _fixbudget.bump(prow, "patch")
    _persist(cid, prow)
    if not applied:
        _common.log("review:", "%s: patches %s - %s" % (str(cid)[:8], run_mode, ", ".join("%s=%s" % (i["where"], i["verdict"]) for i in items)[:300]))
        return entry
    fixed = [i for i in candidates if i["index"] in applied]
    n_found = sum(1 for i in fixed if not i.get("improvement"))
    rest = _findings.unapplied(prow["review_findings"])
    _common.log("review:", "%s: applied the reviewer's patch for %d finding(s) and %d improvement(s) in %s; %d finding(s) left for the author"
                % (str(cid)[:8], n_found, len(fixed) - n_found, commit[:12], len(rest)))
    try:
        _notify.card_note(cid, _i18n.t("review.patch.applied", n=n_found, m=len(fixed) - n_found, commit=commit[:12],
                                       where=", ".join(i["where"] for i in fixed)[:200], rest=_i18n.t("review.patch.rest") if rest else ""))
    except Exception as e:                                        # noqa: BLE001
        _common.log("review:", "%s: could not note the applied patch on the card: %s" % (str(cid)[:8], str(e)[:80]))
    return entry


__all__ = ["APPLIED", "AUTHORS_KEY", "CLEAN", "KEYS", "LINES_SETTING", "LOG_KEEP", "LOG_KEY", "NOT_CLEAN", "NO_PATCH", "OUTSIDE", "READ_SCRIPT", "SCRIPT", "SETTING", "TOO_BIG",
           "apply_round", "guard_commit", "TAKE_BACK", "apply_script", "build_edits", "judge", "max_lines", "mode", "read_answer", "read_files"]
