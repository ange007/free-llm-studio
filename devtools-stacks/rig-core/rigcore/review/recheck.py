"""`rigcore.review.recheck` - a re-review after a fix round is a check of the fix, not a second full review.

rig-bridge-2026-10-06-review-calibration (independent review of dd910a25 and b76e8411): every round read the whole
branch again, so a branch that had been judged kept collecting new blockers from a reader who had not seen the old
ones, and a task was reviewed 10 times. Rule: once a verdict has landed on a head, the next round (only possible
because the head moved) is told the previous findings and the range `<last reviewed head>..<branch>` and nothing
else; a finding it raises must sit in that range or in a file the previous findings named. Pure functions, no I/O.
"""
import re

from rigcore import findings as _findings
import rigcore.review.anchors as _anchors

_SHA = re.compile(r"^[0-9a-fA-F]{7,40}$")
PRIOR_CHARS = 400


def reviewed_head(row):
    """The head the last landed verdict judged, or "" when there is none (or it is not a plain commit id)."""
    row = row or {}
    if not int(row.get("review_rounds") or 0):
        return ""
    # `review_last_head` is set only by a landed ok/changes/diagnosis verdict. Records from before it existed: the
    # approved head, or the head of a `changes` verdict - never `review_head` of a void round, which nobody judged.
    head = str(row.get("review_last_head") or row.get("review_ok_head")
               or (row.get("review_head") if row.get("review_verdict") == "changes" else "") or "")
    return head if _SHA.match(head) else ""


def state(row, head=None):
    """{"since": head, "prior": [findings]} for a round that follows a landed verdict on another head, else None.
    `head` is the head being reviewed now; equal to the reviewed head means there is nothing to re-check."""
    since = reviewed_head(row)
    # One head is recorded per task and it belongs to the first project: a task over several projects is reviewed in
    # full rather than scoped by a range that is wrong for the others.
    if len((row or {}).get("projects") or []) > 1:
        return None
    if not since or (head and str(head) == since):
        return None
    prior = [f for f in ((row or {}).get("review_findings") or []) if isinstance(f, dict)]
    # ... and the improvements the rig applied in the commit this re-check reads (`review.patchapply`): the reader checks those lines too
    by = (row or {}).get(_findings.PATCH_AUTHORS_KEY)
    commit = str(by.get("commit") or "") if isinstance(by, dict) else ""
    prior += [i for i in ((row or {}).get("review_improvements") or []) if commit and isinstance(i, dict) and i.get("applied") == commit]
    # After an `ok` the approval stands for everything that was judged: a later round may block only on the change
    # since it (`scope`), never on a file the minor notes of that approval happened to name.
    return {"since": since, "prior": prior, "approved": (row or {}).get("review_verdict") == "ok"}


def prior_text(prior):
    """The previous findings, one per line; one whose patch the rig applied (`review.patchapply`) says in which commit, so the re-check judges that diff."""
    return "\n".join("- %s | %s | %s%s" % (f.get("severity") or f.get("kind") or "?", f.get("where") or "?",
                                           " ".join(str(f.get("what") or "").split())[:PRIOR_CHARS],
                                           " (the rig applied the reviewer's patch in %s: check that it fixes this and breaks nothing)"
                                           % str(f["applied"])[:12] if f.get("applied") else "")
                     for f in (prior or [])) or "(none - the last verdict had no findings)"


def brief_block(st, branch):
    """The paragraph a reviewer brief gets in a re-review."""
    return ("RE-REVIEW. This branch was judged at %(since)s and has changed since. Do not review it again from "
            "scratch.\n1. Check each previous finding below: fixed, or still there.\n2. Read only "
            "`git diff %(since)s..%(branch)s` for anything new; a new finding must sit on a line of that diff. Code "
            "unchanged since %(since)s was already judged: it is not a finding now.\nPrevious findings:\n%(prior)s"
            % {"since": st["since"], "branch": branch, "prior": prior_text(st["prior"])})


def scope(findings, since_lines, prior, approved=False):
    """(kept, dropped): of anchored `findings`, those on a line of the since-diff (`since_lines`, from
    `anchors.diff_lines`) or in a file a previous finding named - a previous finding still unfixed. With no readable
    since-diff (`since_lines` None) nothing is dropped. After an approval (`approved`) only the since-diff counts: the
    approved head's own minor notes name no file that stays open."""
    if since_lines is None:
        return list(findings or []), 0
    files = set()
    for item in ([] if approved else (prior or [])):
        path = _anchors.parse_where(item.get("where"))[0]
        if path:
            files.add(path)
    kept = []
    for item in (findings or []):
        path = _anchors.parse_where(item.get("where"))[0]
        in_prior = bool(path) and any(path == f or f.endswith("/" + path) or path.endswith("/" + f) for f in files)
        if in_prior or _anchors.is_anchored(item.get("where"), since_lines):
            kept.append(item)
    return kept, len(findings or []) - len(kept)


__all__ = ["brief_block", "prior_text", "reviewed_head", "scope", "state"]
