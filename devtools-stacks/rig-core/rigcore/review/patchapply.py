"""`rigcore.review.patchapply` - a reviewer's small, clean patch is applied by the rig instead of sent to an author round.

rig-review-2026-10-27-a-finding-carries-its-fix. A finding may carry its fix as a unified diff against the head the reviewer read
(`findings.clean_patch`). When a round that asks for changes lands, `apply_round` judges each patch: `judge` (pure) - it writes only the
task's files (`gate.rounds.outside_task`, the round guard's own scope rule) and changes at most `review.patch_max_lines` lines; then, in the
room's own tree, it applies cleanly on the reviewed head (`git apply --check --recount`). The setting `review.patch_apply` says what follows:
`off` - nothing is judged; `shadow` - the verdicts are recorded (`review_patch_log`) and nothing is applied; `on` - the clean ones are applied in
one commit of the rig's own, their findings are marked `applied` (`findings.unapplied` leaves them out of the author's round) and the head moves:
the room's ending pass runs the gate and a re-review that reads only that commit (`review.recheck`), by a reader that is not the patch's author
(`findings.patch_authors`, excluded by `independence.pick_for_task`). At most `SIDE_CAP` such rounds a task (`fixbudget`, kind `patch`).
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
import rigcore.gate.refresh as _refresh
import rigcore.gate.rounds as _rounds
from rigcore import notify as _notify
from rigcore import records as _records

MODE_SETTING = "review.patch_apply"                  # off | shadow | on
LINES_SETTING = "review.patch_max_lines"
AUTHORS_KEY = _findings.PATCH_AUTHORS_KEY            # the patch's author may not read the re-check (`findings.patch_authors`)
LOG_KEY = "review_patch_log"
LOG_KEEP = 10
# A verdict per finding. `clean` is a patch that passed every rule and `git apply --check` (shadow: what would have been applied).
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


def mode():
    """The setting in force: `off`, `shadow` or `on` (an unreadable store reads as the registry's default)."""
    try:
        return str(_settings.get(MODE_SETTING))
    except Exception:                                             # noqa: BLE001
        return "off"


def max_lines():
    try:
        return int(_settings.get(LINES_SETTING))
    except Exception:                                             # noqa: BLE001
        return int(_settings.BY_KEY[LINES_SETTING].default)


def judge(findings, row, limit):
    """[{index, hash, where, lines, files, verdict}] for every blocking finding: `no_patch`, `too_big` (over `limit` changed lines), `outside` (a file
    the round guard would call outside the task) or `candidate` (to be tried with `git apply --check`). Pure."""
    best = _rounds.best_snapshot((row or {}).get("round_snapshots"))
    out = []
    for index, f in enumerate(findings or []):
        if not isinstance(f, dict) or f.get("kind") or f.get("applied"):
            continue                                              # an improvement, or a finding already applied
        item = {"index": index, "hash": _findings.finding_hash(f), "where": str(f.get("where") or "")[:120]}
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


def apply_script(root, branch, head, run_mode, patches, message):
    """The one shell round-trip: the checks on the tree, then `git apply --check` (and, `on`, the apply) of each `(index, patch)`, then one commit."""
    items = "\n".join("one %d %s" % (index, shlex.quote(base64.b64encode(patch.encode("utf-8")).decode("ascii"))) for index, patch in patches)
    return (SCRIPT.replace("@T@", shlex.quote(root)).replace("@B@", shlex.quote(branch)).replace("@H@", shlex.quote(head))
            .replace("@M@", shlex.quote(run_mode)).replace("@G@", shlex.quote(message)).replace("@ITEMS@", items))


def _log(cid, entry):
    _records.update_goal(cid, lambda fresh: fresh.update({LOG_KEY: (list(fresh.get(LOG_KEY) or []) + [entry])[-LOG_KEEP:]}) or fresh)


def apply_round(cid, prow, judged, authors, round_no):
    """Judge (and, `on`, apply) the patches of a landed `changes` round. Returns the log entry, or None when nothing was judged (the setting is `off`, no
    finding carries a patch). The record keeps the entry (`review_patch_log`); on `on`, a commit marks its findings `applied`, names the patch's authors
    (`review_patch_by`) and counts one `patch` round. A whole round is skipped, with the reason, when the task spans several projects, the room is
    working, its tree is off the branch, dirty or past the reviewed head, or the task's patch rounds are spent; then everything goes to the author."""
    run_mode = mode()
    findings = list((prow or {}).get("review_findings") or [])
    if run_mode not in ("shadow", "on") or not any(isinstance(f, dict) and f.get("patch") and not f.get("kind") for f in findings):
        return None
    items = judge(findings, prow, max_lines())
    entry = {"round": round_no, "head": str(judged or ""), "mode": run_mode, "at": time.time(), "items": items, "state": "", "why": "", "commit": ""}
    projects = _records.row_projects(prow)
    candidates = [i for i in items if i["verdict"] == "candidate"]
    why = ""
    if len(projects) != 1 or not prow.get("branch") or not prow.get("worktree"):
        why = "the task has no tree of its own on one project"
    elif run_mode == "on" and _fixbudget.spent(prow, "patch"):
        why = "the task's rounds of applied patches are spent"
    elif not judged:
        why = "the reviewed head is not known"
    elif candidates and _refresh.working_now(cid, prow):
        why = "the room is working"
    if why or not candidates:
        entry.update(state="skipped" if why else "none", why=why)
        _log(cid, entry)
        return entry
    message = "review: the reviewer's patch for %s (round %s)" % (", ".join(i["where"] for i in candidates)[:120], round_no)
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": apply_script(_records.task_root(cid, projects[0]), str(prow["branch"]), str(judged),
                                                                                run_mode, [(i["index"], findings[i["index"]]["patch"]) for i in candidates],
                                                                                message), "timeout": 180}) or {}
        state, why, commit, answers = read_answer(out.get("stdout"))
    except Exception as e:                                        # noqa: BLE001
        state, why, commit, answers = "failed", "git did not answer: %s" % str(e)[:100], "", {}
    for item in candidates:
        verdict, said = answers.get(item["index"], (NOT_CLEAN, why or "no answer"))
        item["verdict"] = verdict if verdict in (CLEAN, APPLIED, NOT_CLEAN) else NOT_CLEAN
        if said:
            item["why"] = said[:160]
    if commit and not any(i["verdict"] == APPLIED for i in candidates):
        commit = ""
    entry.update(state=state or "failed", why=why, commit=commit)
    # what the author round would have been spared: every blocking finding clean (shadow) or applied (on)
    entry["author_round_saved"] = bool(items) and all(i["verdict"] in (CLEAN, APPLIED) for i in items)
    if run_mode == "on" and commit:
        applied = {i["index"] for i in candidates if i["verdict"] == APPLIED}

        def mark(fresh):
            marked = list(fresh.get("review_findings") or [])
            for index in applied:
                if index < len(marked) and isinstance(marked[index], dict):
                    marked[index] = dict(marked[index], applied=commit)
            fresh["review_findings"] = marked
            fresh[AUTHORS_KEY] = {"models": [m for m in dict.fromkeys(authors or []) if m], "commit": commit, "head": str(judged)}
            fresh[LOG_KEY] = (list(fresh.get(LOG_KEY) or []) + [entry])[-LOG_KEEP:]
            _fixbudget.bump(fresh, "patch")
            return fresh
        _records.update_goal(cid, mark)
        rest = _findings.unapplied((_records.recall_goal(cid) or {}).get("review_findings"))
        _common.log("review:", "%s: applied the reviewer's patch for %d finding(s) in %s; %d left for the author"
                    % (str(cid)[:8], len(applied), commit[:12], len(rest)))
        try:
            _notify.card_note(cid, _i18n.t("review.patch.applied", n=len(applied), commit=commit[:12],
                                           where=", ".join(i["where"] for i in candidates if i["verdict"] == APPLIED)[:200],
                                           rest=_i18n.t("review.patch.rest") if rest else ""))
        except Exception as e:                                    # noqa: BLE001
            _common.log("review:", "%s: could not note the applied patch on the card: %s" % (str(cid)[:8], str(e)[:80]))
        return entry
    _log(cid, entry)
    _common.log("review:", "%s: patches %s - %s" % (str(cid)[:8], run_mode, ", ".join("%s=%s" % (i["where"], i["verdict"]) for i in items)[:300]))
    return entry


__all__ = ["APPLIED", "AUTHORS_KEY", "CLEAN", "LINES_SETTING", "LOG_KEEP", "LOG_KEY", "MODE_SETTING", "NOT_CLEAN", "NO_PATCH", "OUTSIDE", "SCRIPT", "TOO_BIG",
           "apply_round", "apply_script", "judge", "max_lines", "mode", "read_answer"]
