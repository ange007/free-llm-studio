"""`rigcore.common.fixbudget` - how many automatic fix rounds a room has had, counted per KIND (pure rules, HOST_SAFE).

Research 2026-10-04 (why the review never approves): one counter, `auto_fix_rounds`, was spent by the hygiene
note, the pre-review blockers, a regression reset, a refused `done`, a build-error hand-off and the review's own
fix alike. The two review rounds the loop was designed for never happened (8 of 13 rooms), and the lane ladder
read every hygiene note as a failure of the model.

Now `auto_fix_rounds` counts REVIEW fix rounds only - the field keeps its name because the panel, the
conversation tags and the handover already carry it - and `AUTO_FIX_ROUNDS_MAX` caps it. Every other kind has a
field and a small cap of its own (`SIDE_FIELDS`, `SIDE_CAP`). The lane ladder reads `review_rounds()`.

State migration, with no script: a record that has no `MARK` is a pre-split record whose `auto_fix_rounds`
summed every kind. A review fix round (and an escalated one) leaves an entry in `fix_rounds_history`; the others
never did. So such a record reads as `min(auto_fix_rounds, len(fix_rounds_history))` review rounds - 0 when no
review fix round was ever sent - and the first `bump()` writes that value together with the `MARK`.
"""
import rigcore.common.budgets as _budgets
import rigcore.common.config as _config

REVIEW = "review"
SIDE_CAP = _budgets.SIDE_CAP
SIDE_FIELDS = {"hygiene": "hygiene_rounds", "regression": "regression_rounds", "prereview": "prereview_rounds", "check": "check_fix_rounds",
               "done_refused": "done_refused_rounds", "build": "build_fix_rounds", "patch": "patch_rounds"}
MARK = "rounds_split"
# Every goal-record key of the budget - what a handover to a fresh room must carry.
COUNTER_KEYS = ("auto_fix_rounds", MARK, "fix_rounds_refunded") + tuple(SIDE_FIELDS.values())


def _legacy_review(row):
    return min(int(row.get("auto_fix_rounds") or 0), len(row.get("fix_rounds_history") or []))


def review_rounds(row):
    """Review fix rounds sent so far (the `Round N of M` number, and what the lane ladder counts)."""
    row = row or {}
    return int(row.get("auto_fix_rounds") or 0) if row.get(MARK) else _legacy_review(row)


def side_rounds(row, kind):
    return int((row or {}).get(SIDE_FIELDS[kind]) or 0)


def spent(row, kind=REVIEW):
    """True when `kind` has used its cap: `AUTO_FIX_ROUNDS_MAX` for the review, `SIDE_CAP` for the others."""
    if kind == REVIEW:
        return review_rounds(row) >= _config.AUTO_FIX_ROUNDS_MAX
    return side_rounds(row, kind) >= SIDE_CAP


def total(row):
    """Rounds of every kind that went out - the index of a round snapshot, as the shared counter used to be."""
    row = row or {}
    if not row.get(MARK):
        return int(row.get("auto_fix_rounds") or 0)
    return review_rounds(row) + sum(side_rounds(row, k) for k in SIDE_FIELDS)


def bump(row, kind=REVIEW):
    """Count one round of `kind` on `row`, in place (migrating a pre-split record first). Returns the new count."""
    if not row.get(MARK):
        row["auto_fix_rounds"] = _legacy_review(row)
        row[MARK] = 1
    field = "auto_fix_rounds" if kind == REVIEW else SIDE_FIELDS[kind]
    row[field] = int(row.get(field) or 0) + 1
    return row[field]


def refund(row, counted=True):
    """Give back one review fix round that never ran (its heir did not start, or the branch head did not move), in place.

    True when given back. At most `SIDE_CAP` refunds a task: a room that keeps spending rounds without a commit still runs
    out of them, only not at once. The record keeps the count (`fix_rounds_refunded`, carried to an heir).

    `counted` False is a round that was never the room's to fail (the BASE does not load its suite): given back whatever the cap
    says and not counted against it - a room is not punished for the base, however long the base stays broken."""
    if (counted and int(row.get("fix_rounds_refunded") or 0) >= SIDE_CAP) or review_rounds(row) <= 0:
        return False
    if not row.get(MARK):
        row["auto_fix_rounds"] = _legacy_review(row)
        row[MARK] = 1
    row["auto_fix_rounds"] = max(0, int(row.get("auto_fix_rounds") or 0) - 1)
    if counted:
        row["fix_rounds_refunded"] = int(row.get("fix_rounds_refunded") or 0) + 1
    return True


__all__ = ["COUNTER_KEYS", "MARK", "REVIEW", "SIDE_CAP", "SIDE_FIELDS", "bump", "refund", "review_rounds", "side_rounds",
           "spent", "total"]
