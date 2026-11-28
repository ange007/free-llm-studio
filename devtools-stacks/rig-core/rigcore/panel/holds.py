"""`rigcore.panel.holds` - why the dispatcher holds a task back, in the owner's language.

rig-autodispatch writes, next to each held group's sentence in `last.json`, a reason `code` (its `HOLD_CODES` table). This is the
one dictionary that turns a code into a short line in the owner's language: `HOLD[code] = (text id, pattern)`, the catalogue text
a template over the numbers its `pattern` reads out of the dispatcher's own sentence (named groups; `n` is the count of room ids when the sentence names rooms).
The dispatcher's sentence is kept, scrubbed and cut, as `raw`, for the page to fold. A code this table does not know, or a group
that has none (a `last.json` written before the codes), says its raw text and nothing else: never a blank, never a guess.

Pure rules, no I/O.
"""
import re
import time

import rigcore.common.i18n as _i18n
import rigcore.common.scrub as _scrub

RAW_LIMIT = 200
ROOMS = r"(?P<rooms>[0-9a-f]{8}(?:, [0-9a-f]{8})*)"


class _Rendered(dict):
    """`{key: catalogue id}` that reads as the text in the language in effect: indexing (and `.get`) renders the id."""
    def __getitem__(self, key):
        return _i18n.t(dict.__getitem__(self, key))

    def get(self, key, default=None):
        return self[key] if key in self else default


HOLD = {
    "own_repo": ("panel.holds.line.own_repo", None),
    "project_busy": ("panel.holds.line.project_busy", r"working there \(limit (?P<limit>\d+)\)"),
    "project_busy_unsafe": ("panel.holds.line.project_busy_unsafe", None),
    "project_error": ("panel.holds.line.project_error", r"room (?P<room>[0-9a-f]{8}) there ended in error"),
    "project_backoff": ("panel.holds.line.project_backoff", r"(?P<left>\d+) min left"),
    "no_git": ("panel.holds.line.no_git", None),
    "git_error": ("panel.holds.line.git_error", None),
    "no_commit": ("panel.holds.line.no_commit", None),
    "room_on_it": ("panel.holds.line.room_on_it", r"room (?P<room>[0-9a-f]{8}) is on it"),
    "stage_merged": ("panel.holds.line.stage_merged", None),
    "audit_unknown": ("panel.holds.line.audit_unknown", None),
    "check_rig_unmeasured": ("panel.holds.line.check_rig_unmeasured", None),
    "fix_round_pending": ("panel.holds.line.fix_round_pending", None),
    "look_pending": ("panel.holds.line.look_pending", r"what room (?P<room>[0-9a-f]{8}) left"),
    "cooloff": ("panel.holds.line.cooloff", None),
    "on_review": ("panel.holds.line.on_review", None),
    "merge_pending": ("panel.holds.line.merge_pending", None),
    "base_red_cooloff": ("panel.holds.line.base_red_cooloff", None),
    "overlap_unknown": ("panel.holds.line.overlap_unknown", None),
    "overlap_unread": ("panel.holds.line.overlap_unread", r"room (?P<room>[0-9a-f]{8})'s"),
    "overlap": ("panel.holds.line.overlap", r"room (?P<room>[0-9a-f]{8}) already changes"),
    "verdict": ("panel.holds.line.verdict", None),
    "too_big": ("panel.holds.line.too_big", r"(?P<words>\d+) words"),
    "bad_severity": ("panel.holds.line.bad_severity", None),
    "no_front": ("panel.holds.line.no_front", None),
    "blocked": ("panel.holds.line.blocked", None),
    "umbrella": ("panel.holds.line.umbrella", r"waits for its stages: (?P<stages>[^()]+?) \(closes"),     # a split parent: its stages carry the work, it closes itself
    "no_acceptance": ("panel.holds.line.no_acceptance", None),
    "wants_person": ("panel.holds.line.wants_person", None),
    "depends": ("panel.holds.line.depends", r"waits for (?P<dep>[\w\-]+)"),
    "dep_rejected": ("panel.holds.line.dep_rejected", r"depends on (?P<dep>[\w\-.]+), which was rejected"),
    # rig-gate-2026-10-04-a-check-is-measurable-before-dispatch-and-fail-to-pass-after: held BEFORE a room is spent on it
    "check_no_runner": ("panel.holds.line.check_no_runner", None),
    "check_verb_refused": ("panel.holds.line.check_verb_refused", None),
    "rig_gap": ("panel.holds.line.rig_gap", None),
    "check_runner_absent": ("panel.holds.line.check_runner_absent", None),
    "check_green_on_base": ("panel.holds.line.check_green_on_base", None),
    "check_holds_on_base": ("panel.holds.line.check_holds_on_base", None),
    "check_measuring_on_base": ("panel.holds.line.check_measuring_on_base", None),
    "check_measure_failed": ("panel.holds.line.check_measure_failed", None),
    "stage0_carried": ("panel.holds.line.stage0_carried", None),
    "carry_conflict": ("panel.holds.line.carry_conflict", None),
    "carry_missing": ("panel.holds.line.carry_missing", None),
    "carry_stale": ("panel.holds.line.carry_stale", None),
    "check_base_unmeasured": ("panel.holds.line.check_base_unmeasured", None),
    "check_base_unrunnable": ("panel.holds.line.check_base_unrunnable", None),
    "base_broken": ("panel.holds.line.base_broken", r"its base is broken \((?P<line>.*?)\): every run"),
    "canon_dirty": ("panel.holds.line.canon_dirty", None),
    "canon_off_base": ("panel.holds.line.canon_off_base", r"on branch (?P<here>\S+), not on its base (?P<base>\S+):"),
    "base_pin": ("panel.holds.line.base_pin", None),
    "task_parked": ("panel.holds.line.task_parked", None),
    "split_person": ("panel.holds.line.split_person", r"ended with a person \((?P<why>.*?)(?:\): not asked|$)"),
    "split_refused": ("panel.holds.line.split_refused", None),      # `lifecycle.who_fixes`: a split refused for its form waits for the next rig version
    "ready_unmerged": ("panel.holds.line.ready_unmerged", None),
    "project_off": ("panel.holds.line.project_off", None),
    "not_ready": ("panel.holds.line.not_ready", r"not ready for the queue: (?P<why>.*)"),      # the readiness check (`taskready`) refuses a task already in the queue
    # resources on demand (rigcore.common.ondemand): a toolchain warming on the app host, or one that could not be prepared
    "resource_warming": ("panel.holds.line.resource_warming", r"waiting for (?P<kind>\w+) (?P<name>[\w.-]+): being prepared since (?P<since>.+?) \(typical (?P<typical>\d+) min\)"),
    "resource_failed": ("panel.holds.line.resource_failed", r"waiting for (?P<kind>\w+) (?P<name>[\w.-]+): not ready - (?P<why>.*)"),
    "project_held": ("panel.holds.line.project_held", r"project held by (?P<who>.*?) until (?P<until>.*?) UTC"),
    "project_paused": ("panel.holds.line.project_paused", r"project held by (?P<who>.*?) until released"),      # the owner's "until I resume": no end of its own
}

# What the owner or operator does to lift a hold, per code: the page prints it after the reason, so no held task is a dead end.
# "nothing" says the hold clears itself. A code with no entry prints no action (never a guess).
UNBLOCK = _Rendered({
    "own_repo": "panel.holds.unblock.own_repo",
    "project_busy": "panel.holds.unblock.project_busy",
    "project_busy_unsafe": "panel.holds.unblock.project_busy_unsafe",
    "project_error": "panel.holds.unblock.project_error",
    "project_backoff": "panel.holds.unblock.project_backoff",
    "base_red_cooloff": "panel.holds.unblock.base_red_cooloff",
    "no_git": "panel.holds.unblock.no_git",
    "git_error": "panel.holds.unblock.git_error",
    "no_commit": "panel.holds.unblock.no_commit",
    "room_on_it": "panel.holds.unblock.room_on_it",
    "stage_merged": "panel.holds.unblock.stage_merged",
    "audit_unknown": "panel.holds.unblock.audit_unknown",
    "check_rig_unmeasured": "panel.holds.unblock.check_rig_unmeasured",
    "fix_round_pending": "panel.holds.unblock.fix_round_pending",
    "look_pending": "panel.holds.unblock.look_pending",
    "cooloff": "panel.holds.unblock.cooloff",
    "on_review": "panel.holds.unblock.on_review",
    "merge_pending": "panel.holds.unblock.merge_pending",
    "overlap_unknown": "panel.holds.unblock.overlap_unknown",
    "overlap_unread": "panel.holds.unblock.overlap_unread",
    "overlap": "panel.holds.unblock.overlap",
    "verdict": "panel.holds.unblock.verdict",
    "too_big": "panel.holds.unblock.too_big",
    "bad_severity": "panel.holds.unblock.bad_severity",
    "no_front": "panel.holds.unblock.no_front",
    "blocked": "panel.holds.unblock.blocked",
    "umbrella": "panel.holds.unblock.umbrella",
    "no_acceptance": "panel.holds.unblock.no_acceptance",
    "wants_person": "panel.holds.unblock.wants_person",
    "depends": "panel.holds.unblock.depends",
    "dep_rejected": "panel.holds.unblock.dep_rejected",
    "check_no_runner": "panel.holds.unblock.check_no_runner",
    "check_verb_refused": "panel.holds.unblock.check_verb_refused",
    "rig_gap": "panel.holds.unblock.rig_gap",
    "check_runner_absent": "panel.holds.unblock.check_runner_absent",
    "check_green_on_base": "panel.holds.unblock.check_green_on_base",
    "check_holds_on_base": "panel.holds.unblock.check_holds_on_base",
    "check_measuring_on_base": "panel.holds.unblock.check_measuring_on_base",
    "check_measure_failed": "panel.holds.unblock.check_measure_failed",
    "stage0_carried": "panel.holds.unblock.stage0_carried",
    "carry_conflict": "panel.holds.unblock.carry_conflict",
    "carry_missing": "panel.holds.unblock.carry_missing",
    "carry_stale": "panel.holds.unblock.carry_stale",
    "check_base_unmeasured": "panel.holds.unblock.check_base_unmeasured",
    "check_base_unrunnable": "panel.holds.unblock.check_base_unrunnable",
    "base_broken": "panel.holds.unblock.base_broken",
    "canon_dirty": "panel.holds.unblock.canon_dirty",
    "canon_off_base": "panel.holds.unblock.canon_off_base",
    "base_pin": "panel.holds.unblock.base_pin",
    "task_parked": "panel.holds.unblock.task_parked",
    "split_person": "panel.holds.unblock.split_person",
    "split_refused": "panel.holds.unblock.split_refused",
    "ready_unmerged": "panel.holds.unblock.ready_unmerged",
    "project_off": "panel.holds.unblock.project_off",
    "not_ready": "panel.holds.unblock.not_ready",
    "resource_warming": "panel.holds.unblock.resource_warming",
    "resource_failed": "panel.holds.unblock.resource_failed",
    "project_held": "panel.holds.unblock.project_held",
    "project_paused": "panel.holds.unblock.project_paused",
})

# The dispatcher refused because no link of the lane can take a room (code `lane_held`): `last.json` carries `lane` and `links`
# (`[{model, kind, until}]`, `until` an epoch or 0). Which lane, which links, until when - in the owner's language.
LANE_KIND = _Rendered({k: "panel.holds.lane_kind." + k for k in ("held", "spent", "paid_off", "purse")})
LANE_LINKS_SHOWN = 4


def lane_line(lane, links):
    """The line (in the language in effect) for a `lane_held` refusal: the lane, and each blocked link with what blocks it and until when (UTC);
    "" when the dispatcher wrote no links (the page then shows the dispatcher's own sentence)."""
    rows = [row for row in (links or []) if isinstance(row, dict)]
    if not rows:
        return ""
    parts = []
    for row in rows[:LANE_LINKS_SHOWN]:
        until = float(row.get("until") or 0)
        parts.append(_i18n.t("panel.holds.lane_link", model=_scrub.scrub(row.get("model") or "?", 60),
                             kind=LANE_KIND.get(row.get("kind"), LANE_KIND["held"]),
                             until=_i18n.t("panel.holds.lane_until", when=time.strftime("%m-%d %H:%M", time.gmtime(until))) if until else ""))
    more = len(rows) - LANE_LINKS_SHOWN
    return _i18n.t("panel.holds.lane_line", lane=_scrub.scrub(lane or "?", 40), links="; ".join(parts),
                   more=_i18n.t("panel.holds.lane_more", n=more) if more > 0 else "")


# What the queue says beside a ready task whose check cannot prove new behaviour: a bare suite or build is green on the base by nature.
CHECK_BASE_NOTE = _Rendered({"regression": "panel.holds.base_note.regression"})


def _vars(pattern, raw):
    hit = re.search(pattern, raw) if pattern else None
    out = hit.groupdict() if hit else {}
    named = re.search(ROOMS, raw)
    if named:
        out["n"] = len(named.group("rooms").split(", "))
    return out


def line(code, raw):
    """The line (in the language in effect) for a hold `code` over the dispatcher's own sentence `raw`; "" when the code is not
    known or the sentence lacks a number its line needs (the page then shows the raw text)."""
    entry = HOLD.get(str(code or ""))
    if not entry:
        return ""
    found = _vars(entry[1], str(raw or ""))
    if not _i18n.placeholders(_i18n.t(entry[0])) <= set(found):
        return ""
    return _i18n.t(entry[0], **found)


def group(row):
    """One held group as the page draws it: the dispatcher's own fields, `line` (in the owner's language, may be empty) and `raw` (the
    sentence, scrubbed and cut: the page folds it)."""
    raw = str(row.get("why") or "")
    return {"project": row.get("project"), "code": row.get("code") or "", "category": row.get("category"),
            "line": line(row.get("code"), raw), "unblock": UNBLOCK.get(str(row.get("code") or ""), ""),
            "raw": _scrub.scrub(raw, RAW_LIMIT)}
