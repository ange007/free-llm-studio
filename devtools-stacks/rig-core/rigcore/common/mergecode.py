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
  stopped it (the detail says what); `PATCH_FAILED` a resolver's patch did not apply.

Stdlib only; `result_words` imports the catalogue when it is asked for one.
"""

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

CODES = (MERGED, ALREADY, MISSING, NO_GREEN, NO_TASK, NO_STATE, DIRTY, OVERLAP, CONFLICT, NOT_MERGED, PATCH_FAILED)
LANDED = (MERGED, ALREADY)           # the work is in the base: nothing is left for the owner to do about the branch


def landed(code):
    """True when the result `code` says the work is in the base (it just landed, or it had landed before)."""
    return code in LANDED


def result_words(code):
    """The words for `code` in the language in effect, for display only; an unknown code is returned as it came."""
    import rigcore.common.i18n as _i18n
    code = str(code or "")
    return _i18n.t("merge.result.%s" % code) if code in CODES else code


__all__ = ["CODES", "LANDED", "MERGED", "ALREADY", "MISSING", "NO_GREEN", "NO_TASK", "NO_STATE", "DIRTY", "OVERLAP", "CONFLICT",
           "NOT_MERGED", "PATCH_FAILED", "landed", "result_words"]
