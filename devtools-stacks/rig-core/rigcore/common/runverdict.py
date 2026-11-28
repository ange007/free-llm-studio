"""`rigcore.common.runverdict` - the one rule for "does this recorded run still count, and for which head".

A test run (or a task's own check) measures ONE head. It counts for that head, and for a later head only when everything that changed in
between is documentation by a POSITIVE list (`DOC_EXT`, `DOC_NAMES`): every other file type is code, a `.tsx`, a `.json`, a `.css` and a
file nobody has heard of included. A run with no recorded head is stale, and so is one whose current head cannot be read: unknown is not
green. kontrl-tariff-34 merged on a run measured at another head (rig-gate-2026-10-12-how-a049dad-merged-with-a-parse-error), because the
old rule named the files that ARE code (a short list with no `.tsx`/`.jsx`/`.json`/`.css`), took an empty head for valid and let the reviewer's
brief and `outcome.gate_green` skip the comparison altogether.

Pure rules, no I/O: the caller reads the head and (when it wants the docs-only exemption) the changed file names. Without the names a
moved head is simply stale - the exact-head rule. Readers: `gate.tests.run_still_valid` (the merge gate, the re-gate sweep),
`gate.check.check_gate`, `outcome.gate_green`, `review.brief.check_measured` (so the reviewer's packet), `panel.worktrees` (the base a
re-dispatched task starts from).
"""
import os

GREEN, RED, STALE, UNMEASURED = "green", "red", "stale", "unmeasured"

# What cannot change a test's outcome: text read by people. Anything else a diff touches is code.
DOC_EXT = (".md", ".markdown", ".txt", ".rst", ".adoc")
DOC_NAMES = ("license", "licence", "notice", "authors", "contributors", "changelog", "codeowners")

# Why a run is stale (`run_verdict`'s second answer): the words the callers map to their own sentences.
NO_HEAD, HEAD_UNREADABLE, MOVED, CODE_CHANGED = "no_head", "head_unreadable", "moved", "code"
MIN_PREFIX = 7                       # an abbreviated sha shorter than this is not a head


def is_docs_path(path):
    """True when `path` (a repository-relative name from a diff) is documentation by the positive list, never because it is unknown."""
    name = str(path or "").strip().strip('"').lower()
    if not name:
        return True                  # an empty line is no file: it changes nothing
    base = os.path.basename(name)
    return name.endswith(DOC_EXT) or base in DOC_NAMES


def code_files(names):
    """The names among `names` that are not documentation: what a run measured before them cannot vouch for."""
    return [str(n).strip() for n in names or () if str(n).strip() and not is_docs_path(n)]


def same_head(a, b):
    """True when two shas name one commit: equal, or one is an abbreviation (at least `MIN_PREFIX` characters) of the other. Empty is never the same."""
    a, b = str(a or "").strip(), str(b or "").strip()
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= MIN_PREFIX and long_.startswith(short)


def run_verdict(green, head_then, head_now, changed=None):
    """`(state, why, files)` for a run that measured `head_then` with outcome `green` (True / False / None), judged against `head_now`.

    `state` is GREEN or RED when the run counts for `head_now`, STALE when it does not, UNMEASURED when `green` says nothing was measured.
    `why` is "" or one of NO_HEAD, HEAD_UNREADABLE, MOVED (the head moved and the caller did not say what changed: the exact-head rule),
    CODE_CHANGED (`files`: the first code files that changed since). `changed`: the file names that differ between the two heads, or None."""
    if green is None:
        return UNMEASURED, "", []
    verdict = GREEN if green else RED
    if not str(head_then or "").strip():
        return STALE, NO_HEAD, []
    if not str(head_now or "").strip():
        return STALE, HEAD_UNREADABLE, []
    if same_head(head_then, head_now):
        return verdict, "", []
    if changed is None:
        return STALE, MOVED, []
    code = code_files(changed)
    return (STALE, CODE_CHANGED, code) if code else (verdict, "", [])


def suite_verdict(row, head_now, changed=None):
    """`run_verdict` of the last test run a goal record holds (`test_green`, `test_head`)."""
    row = row or {}
    return run_verdict(row.get("test_green") if isinstance(row.get("test_green"), bool) else None, row.get("test_head"), head_now, changed)


def task_check_verdict(row, head_now, changed=None):
    """`run_verdict` of the task's own check on a goal record (`check_green`, `check_head`)."""
    row = row or {}
    return run_verdict(row.get("check_green") if isinstance(row.get("check_green"), bool) else None, row.get("check_head"), head_now, changed)


def acceptance_proven(row, head):
    """Only a runner-attested execution of the declared check may substitute for a quote."""
    row = row or {}
    cmd = row.get("check_cmd")
    proof = row.get("check_evidence")
    if (not cmd or not isinstance(proof, dict) or proof.get("command") != cmd
            or not head or proof.get("requested_head") != head or proof.get("verdict") != GREEN
            or task_check_verdict(row, head)[0] != GREEN):
        return False
    steps = proof.get("steps")
    expected_red = row.get("check_expect") in ("runs", "measures")
    return isinstance(steps, list) and bool(steps) and all(
        isinstance(step, dict) and step.get("tested_head") == head and type(step.get("exit")) is int
        and ((step.get("verdict") == GREEN and step["exit"] == 0)
             or (expected_red and step.get("verdict") == RED and step["exit"] != 0))
        for step in steps)


__all__ = ["CODE_CHANGED", "DOC_EXT", "DOC_NAMES", "GREEN", "HEAD_UNREADABLE", "MOVED", "NO_HEAD", "RED", "STALE", "UNMEASURED", "task_check_verdict",
           "code_files", "is_docs_path", "run_verdict", "same_head", "suite_verdict"]
