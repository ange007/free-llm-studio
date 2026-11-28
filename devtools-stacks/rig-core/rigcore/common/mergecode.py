"""`rigcore.common.mergecode` - the codes a merge answers with, and the one place that names them.

`git_finish_branch` answers one `(project, code, detail)` per project. The code is what code reads - the merge button, the Telegram
button, the conflict-patch door, the supersede step - and `detail` is the sentence a person reads. A code is never a word of one
language: a rig whose language is English acts exactly as a Ukrainian one does. The words live in the catalogue
(`merge.result.<code>` in `rigcore/i18n/*.json`), and `result_words(code)` renders one for display.

* `MERGED` the merge landed now; `ALREADY` it landed earlier and git still proves it (the record's own head is the one merged).
* `MISSING` the branch is not visible and nothing proves it merged: a missing branch is NOT a merged one. A force-delete, a wrong
  project-root spelling or a mount the sandbox does not see all look the same from here, and each is a record to keep, not to close
  (`rigcore.common.mergetruth` is the one owner of "merged").
* `NO_GREEN` the gate refused; `NO_TASK` a task room that names no task; `NO_STATE` the tree's state could not be read.
* `DIRTY`, `OVERLAP` the owner's uncommitted work stands in the way; `CONFLICT` the merge conflicts; `NOT_MERGED` anything else that
  stopped it (the detail says what); `PATCH_FAILED` a resolver's patch did not apply; `TREE_BUSY` a project sync holds the tree's lease (nothing was
  touched: the next pass tries again, `rigcore.common.treelease`).
* `PIN_REFUSED` the base pin policy refused (design 2026-11-27): a pinned project's base could not be confirmed when the
  operation started (the store, the branch, the ref or the policy revision), or it would land on a branch the pin does not
  confirm, or the policy moved before the base advance (`basepingate`; the detail says which). Nothing was written, and a
  retry answers the same refusal until the policy or the checkout stands.

Stdlib only; `result_words` imports the catalogue when it is asked for one.
"""

import hashlib
import json

MERGED = "merged"
ALREADY = "already"
MISSING = "missing"
NO_GREEN = "no_green"
NO_TASK = "no_task"
NO_STATE = "no_state"
DIRTY = "dirty"
OVERLAP = "overlap"
CONFLICT = "conflict"
NOT_MERGED = "not_merged"
PATCH_FAILED = "patch_failed"
TREE_BUSY = "tree_busy"
PIN_REFUSED = "pin_refused"

CODES = (MERGED, ALREADY, MISSING, NO_GREEN, NO_TASK, NO_STATE, DIRTY, OVERLAP, CONFLICT, NOT_MERGED, PATCH_FAILED, TREE_BUSY, PIN_REFUSED)
LANDED = (MERGED, ALREADY)           # the work is in the base: nothing is left for the owner to do about the branch


# What the merge GATE (`merge.policy.merge_gate`) says when it refuses - the other half of the same rule: a decision reads the code, the
# sentence (`merge_why`, in the language in effect) is only shown. `NEEDS_REVIEW`: a review of this head is what is missing (never read,
# asked for changes, said nothing, an approval bound to an older head, an heir's approval). `WEAK_APPROVAL`: an `ok` from a reader the review
# lane would not lead with; the rig asks the second review itself, so the button starts none. `RED`: the run or the task's check came out
# red, the validate gate found errors in the branch's files, or the room said `done` over a red run or check. `CONSUMER`: a library change not proven on its
# consumers (`gate.consumers`: one is red, or not measured). `NO_RUN`: no valid measured run of this head (a `done` no green run backs yet included).
# `BLOCKED`: the room itself says it did not solve the task (`partial`, `blocked`, `wrong-task`) - never a `done`. `REVIEW_STALE`: the approval is of an
# older head; the rig reviews the new one itself. `UNMEASURED`: the rig could not read what the gate needs (the branch head, the owner's tree, the
# branch's files for validate) - asked again. `OWNER_TREE`: the owner's uncommitted work in the main checkout touches the branch's files - asked again,
# a person may commit or clean it. `OTHER`: any other refusal (core pin, a branch with no source change, a stage waiting for the last stage, an
# heir's approval ...); the sentence says which. `OUTSIDE`: the branch carries files outside the task (the hygiene findings: junk, a mass deletion, a
# new root file ...), named in the sentence. `OK`: the gate is open.
GATE_OK = "ok"
NEEDS_REVIEW = "needs_review"
REVIEW_STALE = "review_stale"
WEAK_APPROVAL = "weak_approval"
RED = "red"
NO_RUN = "no_run"
UNMEASURED = "unmeasured"
BLOCKED = "blocked"
OTHER = "other"
CONSUMER = "consumer"
OUTSIDE = "outside"
OWNER_TREE = "owner_tree"
GATE_CODES = (GATE_OK, NEEDS_REVIEW, REVIEW_STALE, WEAK_APPROVAL, RED, NO_RUN, UNMEASURED, BLOCKED, CONSUMER, OUTSIDE, OWNER_TREE, OTHER)
REVIEW_DUE = (NEEDS_REVIEW, REVIEW_STALE)        # a review of this head is what is missing: the merge button starts a reviewer
# What the gate decides from, on the goal record (`inputs_key`): a published refusal answered on other values than the record holds now is not the
# news - the bridge asks the gate again (`merge.policy.refusal_due_again`), and a reader does not show the old answer (`published_stale`). The branch
# head itself is not a field: a moved head moves `test_head` / `check_head` / `review_ok_head` once it is measured.
GATE_INPUTS = ("branch", "outcome", "outcome_quote_problem", "test_green", "test_head", "test_scope", "test_vs_base", "test_unmeasured_head",
               "check_cmd", "check_expect", "check_state", "check_green", "check_head", "review_verdict", "review_ok", "review_ok_head", "review_overruled",
               "review_strength", "review_strength_info", "review_second", "review_second_head", "inherit_of", "validate_ok", "validate_overruled",
               "validate_unchecked", "hygiene_head", "hygiene_findings", "hygiene_overruled", "hygiene_accepted_head", "consumer_checks")
# The refusals the OWNER'S own merge press answers (the card's, the task page's, the Telegram card's "merge"): the refusal hands the decision to the owner,
# so the press is that decision (`decide.card_merge` -> `reviewstrength.owner_accepts`). The merge button is live on them (`panel.taskpage.decide_of`);
# auto-merge never presses it for the owner. Files outside the task stop only the automatic merge (owner, 2026-10-27): the card shows them and the
# owner's press merges them.
OWNER_DECIDES = (WEAK_APPROVAL, OUTSIDE)


class GateWhy(str):
    """A gate refusal sentence that carries its code (`.code`): it is the sentence everywhere a sentence is read, and the one
    place that produces it (`merge_gate`) says why in a code at the same time. A sentence that lost its code (a stub, a copy, a record
    from before) reads as `OTHER`: nothing is decided from its words."""

    def __new__(cls, text="", code=OTHER):
        self = super().__new__(cls, text)
        self.code = code
        return self


def gate_code(allowed, why):
    """The code of a `merge_allowed` answer `(allowed, why)`: `GATE_OK` when open, else the code its sentence carries (`OTHER` when none)."""
    return GATE_OK if allowed else (getattr(why, "code", "") or OTHER)


def inputs_key(row):
    """The gate's inputs on the goal record `row` (`GATE_INPUTS`) as one short string: written beside a published answer (`merge_inputs`)."""
    row = row or {}
    blob = json.dumps([row.get(name) for name in GATE_INPUTS], sort_keys=True, default=str, ensure_ascii=True)
    return hashlib.sha1(blob.encode("ascii")).hexdigest()[:16]


def published_stale(row, unknown=False):
    """True when `row`'s published REFUSAL was answered on other inputs than the record holds now and the gate is read on its inputs (setting
    `gate.on_read`): its code is history, the bridge asks the gate again. A refusal published before the inputs were kept beside it answers `unknown`:
    a reader trusts its code (False), the bridge asks it again once (True). An open gate is never stale here."""
    row = row or {}
    if row.get("merge_ok") is not False:
        return False
    import rigcore.common.settings as _settings          # at call time: this module stays standard-library-only to import
    if not _settings.get("gate.on_read"):
        return False
    return bool(unknown) if not row.get("merge_inputs") else row["merge_inputs"] != inputs_key(row)


def landed(code):
    """True when the result `code` says the work is in the base (it just landed, or it had landed before)."""
    return code in LANDED


def result_words(code):
    """The words for `code` in the language in effect, for display only; an unknown code is returned as it came."""
    import rigcore.common.i18n as _i18n
    code = str(code or "")
    return _i18n.t("merge.result.%s" % code) if code in CODES else code


__all__ = ["GATE_OK", "NEEDS_REVIEW", "REVIEW_STALE", "WEAK_APPROVAL", "RED", "NO_RUN", "UNMEASURED", "BLOCKED", "OTHER", "CONSUMER", "OUTSIDE",
           "OWNER_TREE", "GATE_CODES", "REVIEW_DUE", "GATE_INPUTS", "OWNER_DECIDES", "GateWhy", "gate_code", "inputs_key", "published_stale",
           "CODES", "LANDED","MERGED", "ALREADY", "MISSING", "NO_GREEN", "NO_TASK", "NO_STATE", "DIRTY", "OVERLAP", "CONFLICT",
           "NOT_MERGED", "PATCH_FAILED", "TREE_BUSY", "PIN_REFUSED", "landed", "result_words"]
