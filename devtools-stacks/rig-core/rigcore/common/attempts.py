"""`rigcore.common.attempts` - what to do with a task after its rooms were rejected, decided by the EVIDENCE the rooms left (pure rules, no I/O,
HOST_SAFE).

Measured 2026-10-18 (14 days of goal records on CT 109): a room costs ~1700 calls / ~68 M tokens, and of the tasks that needed a second
rejecting room almost none merged after the third - what they had in common was that the review kept raising the same finding in the next room. The ladder (`rigcore.common.ladder`) moves ONE room up the lanes; the caps
(`cause.ATTEMPTS_PER_SIG`, `parked.MAX_REJECTED`) count rooms and say "edit the task file". This module reads the rooms of a task TOGETHER and
answers, after `rooms.decide_after` (default 2) rooms the task's own reviews rejected:

    escalate  the same finding came back in more than one room and no room ran above its own lane yet: the next room starts on the stronger
              lane with those findings in its brief - once;
    split     the findings are spread over many files (the task is too big for one room), or - while the task can still be cut - the same
              finding survived the stronger lane or `MAX_FAILED` rooms were rejected (owner, 2026-10-24: a task or stage that burns rooms is cut
              smaller, not reopened): it is cut into stages by the existing splitter (`rigcore.split`, run by rig-autodispatch), a stage once more
              at most (`ladder.cuttable`, `parked.cut_state`);
    park      the same, for a task that cannot be cut any more: the owner is asked, with the findings that repeat and the lanes that were tried -
              never the bare "edit the task file";
    continue  not enough evidence yet: the next room opens (with the last findings in its brief, one lane up - `decision["lane"]`).

Callers hand over `facts(row, own_rounds)` of each failed room (a goal record read down to what is compared); `decide_attempts` never touches a record.
A room is a real attempt (`worked`) only when it did something: a reviewer, a duplicate, a room an infrastructure fault killed before its first
step leave none of the marks.
"""
import calendar
import re
import time

from rigcore import findings as _findings
import rigcore.common.budgets as _budgets
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
import rigcore.common.runverdict as _runverdict

DECIDE_AFTER = 2             # failed rooms before the evidence is read (setting `rooms.decide_after`)
MAX_FAILED = _budgets.MAX_FAILED               # failed rooms with no way left: the owner (`parked.MAX_REJECTED`); `backstop` raises it with the setting
SPREAD_FILES = 4             # findings over this many files: the task is bigger than one room
SHARED_WORDS = 3             # two findings on one file are one issue when they share this many content words...
SAME_SHARE = 0.5             # ...or this share of all the words either uses (Jaccard)
MINOR = ("minor", "nit", "info", "style")
CONTINUE, ESCALATE, SPLIT, PARK = "continue", "escalate", "split", "park"
SAME_END = "same_end"        # `decision["rule"]` of the loop guard: two rooms ended on one head with one failing run
DEAD_ROOMS = "dead_rooms"    # `decision["rule"]` of the dead-room guard: the newest `dead_after()` rooms ended with no file changed or cut by a budget with no green run
DEAD_AFTER = 2               # dead rooms in a row before no third one is opened the same way (setting `lifecycle.dead_rooms_after`; 0 = off)
RANK_WORK, RANK_STRONG, RANK_MONEY = 0, 1, 2
_WORD = re.compile(r"[a-z0-9_]+")
STOPWORDS = frozenset("the and for with that this from not are was were but has have its into when then than they them their there which what "
                      "will would should could does did out any all can may only also each both more most other such via per use used uses using "
                      "after before over under same here where while about because still being been make made".split())


def decide_after():
    """The setting `rooms.decide_after`, else the default. Read when asked: the dispatcher's tick and the bridge both come here."""
    try:
        import rigcore.common.settings as _settings          # at call time: a setting that cannot be read is the default
        return max(2, int(_settings.get("rooms.decide_after")))
    except Exception:                                         # noqa: BLE001
        return DECIDE_AFTER


def dead_after():
    """The setting `lifecycle.dead_rooms_after` (owner, 2026-11-21: vbb-8 s6-s1 had three no-change rooms in a row, pie-js-87 s4 was re-parked at 206 actions of 187),
    else the default; 0 switches the guard off."""
    try:
        import rigcore.common.settings as _settings          # at call time: a setting that cannot be read is the default
        return max(0, int(_settings.get("lifecycle.dead_rooms_after")))
    except Exception:                                         # noqa: BLE001
        return DEAD_AFTER


def backstop(after=None):
    """Failed rooms with no way left: `MAX_FAILED`, and always one more than the decision point (a higher `rooms.decide_after` must leave room
    for the escalation and the continue step before the plain count parks the task)."""
    return max(MAX_FAILED, (decide_after() if after is None else int(after)) + 1)


def lane_rank(lane):
    """0 for a work lane, 1 for the strong one (`strong`, or `reasoning` on a gateway without it), 2 for money (`last-chance`, the paid lane)."""
    lane = _ladder.base_lane(lane)
    if lane in (_ladder.LAST_CHANCE_LANE, _ladder.PAID_LANE):
        return RANK_MONEY
    return RANK_STRONG if lane in (_ladder.STRONG_LANE, _ladder.LEGACY_STRONG) else RANK_WORK


def lanes_run(row):
    """The lanes a room ran on, in the order the record says: its own lane first, then every lane it was switched onto. An heir is CARRIED its
    predecessor's switches and fix rounds (`handover.CARRY_KEYS`): of those only entries dated after the heir was made are its own (`created`).
    The ladder (`model_ladder`, `model_failures`) is not carried any more: an heir's is its own (`ladder.split_record`); a record made before
    that, an heir holding the ladder it was carried, has no `ladder_history` and its ladder is not its own."""
    row = row or {}
    made = _made_epoch(row.get("created"))
    heir = bool(row.get("inherit_of"))
    mine = _ladder.split_record(row)[0]

    def own(entry):
        return isinstance(entry, dict) and (not heir or float(entry.get("at") or 0) > made)
    ladder = mine.get("model_ladder") if isinstance(mine.get("model_ladder"), dict) else {}
    out = [str(ladder.get("own") or "")]
    out += [str(s.get("to") or "") for s in row.get("model_switches") or [] if own(s) and not s.get("failed")]
    out += [str(h.get("lane") or "") for h in row.get("fix_rounds_history") or [] if own(h)]
    out += [str(k) for k in (mine.get("model_failures") or {})]
    seen, ordered = set(), []
    for lane in out:
        lane = _ladder.base_lane(lane)
        if lane and lane not in seen:
            seen.add(lane)
            ordered.append(lane)
    return ordered


def cut_short(row):
    """True when the rig ended the room before any review of its own and credited its lane with a failure: the calls ceiling cut it
    (`ceiling_cut`) or it ran out of steps (`steps_out`, `ladder.steps_out_credit`). Such a room is a failed attempt like a rejected one."""
    return bool((row or {}).get("ceiling_cut") or (row or {}).get(_ladder.STEPS_OUT_KEY))


def dead_end(row):
    """`""` or the sentence of how a room died, for a room that ended with NO file changed (`action_budget_cut` `no_change`, or a cut with no first
    change and no checkpoint) or was cut by a budget (the action budget, the calls ceiling, the step limit) with no green run of its own head. Such a room
    leaves nothing a next room of the same brief can build on. A room whose own check is green is not one (it goes to review and merge)."""
    row = row or {}
    cut = row.get("action_budget_cut") if isinstance(row.get("action_budget_cut"), dict) else {}
    steps = int(cut.get("steps") or row.get("actions") or 0)
    budget = int(cut.get("budget") or 0)
    green = row.get("check_green") is True or (not row.get("check_cmd") and row.get("test_green") is True)
    changed = bool(row.get("first_change_at_call") or row.get("checkpoint_heads") or row.get("left_work_heads"))
    if green:
        return ""
    if cut.get("no_change") or (cut and not changed):
        return _i18n.t("common.attempts.dead_no_change", steps=steps)
    if cut or row.get("ceiling_cut") or row.get(_ladder.STEPS_OUT_KEY):
        return _i18n.t("common.attempts.dead_cut", steps=steps, budget=budget or "?", first=row.get("first_change_at_call") or "-")
    return ""


def worked(row, own_review=False):
    """True when the room did something on the task (a real attempt): its own review, a recorded outcome, work the bridge checkpointed or found
    left in the tree, a fix round, a test run of its head, or a cut short by the calls ceiling or the step limit. A room that was made and removed leaves none of these."""
    row = row or {}
    return bool(own_review or row.get("outcome") or cut_short(row) or row.get("checkpoint_heads") or row.get("left_work_heads")
                or row.get("fix_rounds_history") or row.get("test_head") or row.get("review_rounds"))


def _normal_finding(finding):
    where = " ".join(str(finding.get("where") or finding.get("file") or "").split())
    what = " ".join(str(finding.get("what") or finding.get("text") or "").split())
    return {"file": where.split(":")[0], "where": where, "what": what, "hash": _findings.finding_hash({"where": where, "what": what}),
            "severity": str(finding.get("severity") or "").lower()}


def _made_epoch(stamp):
    try:
        return float(stamp)
    except (TypeError, ValueError):
        pass
    try:
        return float(calendar.timegm(time.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return 0.0


def facts(row, own_rounds=None, own_review=False):
    """What `decide_attempts` compares of a failed room (a goal record): `{"cid", "findings", "lanes", "rank"}`. `findings` are the room's OWN
    review's findings that block (a minor one is no ground for a decision): the rounds it was rejected in (`own_rounds`: the history entries
    from after the room was made - an heir is carried its predecessor's), else the findings of its last verdict - but only when the room HAS a
    review of its own (`own_review`): a room cut before its first review holds only what it was carried, which is the predecessor's evidence,
    not a second room raising it."""
    rounds = [h for h in (own_rounds or []) if isinstance(h, dict) and str(h.get("verdict") or "changes") in ("changes", "diagnosis")]
    raw = [f for h in rounds for f in (h.get("findings") or [])] or (list((row or {}).get("review_findings") or []) if own_review else [])
    found, seen = [], set()
    for item in raw:
        if not isinstance(item, dict) or not str(item.get("what") or item.get("text") or "").strip():
            continue
        item = _normal_finding(item)
        if item["severity"] in MINOR or item["hash"] in seen:
            continue
        seen.add(item["hash"])
        found.append(item)
    lanes = lanes_run(row)
    return {"cid": str((row or {}).get("_cid") or "")[:8], "findings": found, "lanes": lanes,
            "rank": max([lane_rank(l) for l in lanes] or [RANK_WORK]), "end": end_state(row), "dead": dead_end(row)}


_TIMES = re.compile(r"\b\d+(?:\.\d+)?\s*(?:ms|s|sec|seconds|m|min)\b")


def end_state(row):
    """`{"head", "red"}` of how a room ended when its last run on its head was RED - the head and the failing run's line with the noise taken off
    (times); None when the room ended on no red run of a head (green, unmeasured, or no head recorded). The task's own check outranks the suite."""
    row = row or {}
    for green, head, line in ((row.get("check_green"), row.get("check_head"), row.get("check_line")), (row.get("test_green"), row.get("test_head"), row.get("test_line"))):
        if green is False and str(head or "").strip():
            red = " ".join(_TIMES.sub(" ", str(line or "").lower()).split())[:160]
            if red:
                return {"head": str(head).strip(), "red": red}
            return None
    return None


def same_end(failed):
    """`{"head", "red", "rooms"}` when the two newest failed rooms ended on the SAME head with the SAME failing run (an identical tree, an identical red
    check output: the second room did nothing the first had not), else None. `failed` are `facts`, oldest first."""
    if len(failed) < 2:
        return None
    one, two = failed[-2].get("end"), failed[-1].get("end")
    if not one or not two or one["red"] != two["red"] or not _same_head(one["head"], two["head"]):
        return None
    return {"head": two["head"], "red": two["red"], "rooms": [failed[-2]["cid"], failed[-1]["cid"]]}


def _same_head(a, b):
    return _runverdict.same_head(a, b)


def _finding_words(text):
    """The content words of a finding: no stopwords, none of three letters or fewer."""
    return {w for w in _WORD.findall(str(text or "").lower()) if len(w) > 3 and w not in STOPWORDS}


def same_issue(a, b):
    """Two findings are one issue when the arbiter's hash agrees (`findings.finding_hash`: the file without its line, the first words of the
    message), or they sit in the same file and share `SHARED_WORDS` content words or `SAME_SHARE` of all the content words either uses."""
    if a.get("hash") and a.get("hash") == b.get("hash"):
        return True
    if not a.get("file") or a.get("file") != b.get("file"):
        return False
    one, two = _finding_words(a.get("what")), _finding_words(b.get("what"))
    shared = len(one & two)
    return bool(shared and (shared >= SHARED_WORDS or shared / float(len(one | two)) >= SAME_SHARE))


def repeated(failed):
    """The findings of the newest failed room that an earlier failed room had raised too: `[(finding, [cids that raised it])]`."""
    if len(failed) < 2:
        return []
    out = []
    for finding in failed[-1]["findings"]:
        rooms = [f["cid"] for f in failed[:-1] if any(same_issue(finding, g) for g in f["findings"])]
        if rooms:
            out.append((finding, rooms + [failed[-1]["cid"]]))
    return out


def spread(failed):
    """The files the failed rooms' open findings sit in (each room's own last findings), sorted."""
    return sorted({g["file"] for f in failed for g in f["findings"] if g["file"]})


def _lanes_tried(failed):
    names = []
    for f in failed:
        for lane in f["lanes"]:
            if lane not in names:
                names.append(lane)
    return ", ".join(names) or "?"


def _finding_brief(finding, size=90):
    where = finding.get("where") or "?"
    return "%s: %s" % (where, finding.get("what", "")[:size])


def dead_summary(rooms):
    """What each dead room tried and where it stopped, one line per room (`facts` with `dead`): the owner's card and the splitter's brief read it."""
    return "; ".join("%s on %s: %s" % (f.get("cid") or "?", ", ".join(f.get("lanes") or []) or "?", f.get("dead") or "?") for f in rooms)


def _attempt_answer(action, why="", lane="", findings=(), rule=""):
    return {"action": action, "why": why[:400], "lane": lane, "findings": list(findings), "rule": rule}


def decide_attempts(failed, after=None, can_cut=False, strong=_ladder.STRONG_LANE):
    """`{"action", "why", "lane", "findings"}` for a task whose failed rooms (`facts`, oldest first) are `failed`.

    Fewer than `after` failed rooms: `continue` (the ladder alone decides). Then: the same finding returned and no failed room ran above its own
    lane yet - `escalate` (once: it is offered only for the room right after the decision point); findings over `SPREAD_FILES` files and a task
    that CAN be cut (`can_cut`, a bool or a callable the caller answers from the task file: `parked.cut_possible`) - `split`; the same finding
    returned after the stronger lane, or `backstop()` failed rooms - `split` too while the task can be cut (the rooms burned on this brief: a
    smaller one, never the same again), else `park` with the findings and lanes in the sentence; anything else - `continue`, the next room one
    lane up with the last findings in its brief."""
    after = decide_after() if after is None else max(2, int(after))
    n = len(failed)
    stuck = same_end(failed)
    if stuck and failed[-1]["rank"] == RANK_WORK:
        # the loop guard: two rooms ended on one head with one failing run - another room on the same rung would end there too. One rung up, at once.
        return _attempt_answer(ESCALATE, _i18n.t("common.attempts.same_end", head=stuck["head"][:12], red=stuck["red"][:100], rooms=", ".join(stuck["rooms"]), lane=strong),
                               strong, failed[-1]["findings"], SAME_END)
    stop = dead_after()
    if stop and n >= stop and all(f.get("dead") for f in failed[-stop:]):
        # the dead-room guard (owner, 2026-11-21): the newest `stop` rooms changed no file or were cut by a budget with no green run - a room on the same brief
        # would end the same way. A task that can be cut is cut again with what each room tried; one that cannot is the owner's, with the same summary and a
        # narrower brief to write. Never a third room the same way.
        tail = failed[-stop:]
        said = dead_summary(tail)
        if can_cut() if callable(can_cut) else can_cut:
            return _attempt_answer(SPLIT, _i18n.t("common.attempts.split_dead", n=len(tail), summary=said), "", failed[-1]["findings"], DEAD_ROOMS)
        return _attempt_answer(PARK, _i18n.t("common.attempts.park_dead", n=len(tail), summary=said), "", failed[-1]["findings"], DEAD_ROOMS)
    if n < after:
        return _attempt_answer(CONTINUE)
    again = repeated(failed)
    files = spread(failed)
    escalated = any(f["rank"] >= RANK_STRONG for f in failed) or n > after
    last_rank = failed[-1]["rank"]
    lift = strong if last_rank == RANK_WORK else ""
    if again and not escalated:
        what = "; ".join(_finding_brief(f, 70) for f, _rooms in again[:2])
        return _attempt_answer(ESCALATE, _i18n.t("common.attempts.escalate", n=n, what=what, lane=strong), strong, [f for f, _r in again])
    spent = bool(again) or bool(stuck) or n >= backstop(after)
    if (len(files) >= SPREAD_FILES or spent) and (can_cut() if callable(can_cut) else can_cut):
        if len(files) >= SPREAD_FILES:
            return _attempt_answer(SPLIT, _i18n.t("common.attempts.split", n=n, files=len(files), names=", ".join(files[:4])), "", failed[-1]["findings"])
        what = "; ".join(_finding_brief(f, 70) for f, _rooms in again[:2]) or "; ".join(_finding_brief(f, 70) for f in failed[-1]["findings"][:2]) or "?"
        return _attempt_answer(SPLIT, _i18n.t("common.attempts.split_burned", n=n, what=what, lanes=_lanes_tried(failed)), "",
                               [f for f, _r in again] or failed[-1]["findings"])
    if stuck and not again:
        return _attempt_answer(PARK, _i18n.t("common.attempts.park_same_end", head=stuck["head"][:12], red=stuck["red"][:100], rooms=", ".join(stuck["rooms"]),
                                             lanes=_lanes_tried(failed)), "", failed[-1]["findings"], SAME_END)
    if again:
        what = "; ".join(_finding_brief(f, 70) for f, _rooms in again[:2])
        return _attempt_answer(PARK, _i18n.t("common.attempts.park_repeat", n=n, what=what, lanes=_lanes_tried(failed), cids=", ".join(again[0][1])),
                     "", [f for f, _r in again])
    if n >= backstop(after):
        last = "; ".join(_finding_brief(f, 70) for f in failed[-1]["findings"][:2]) or "?"
        return _attempt_answer(PARK, _i18n.t("common.attempts.park_other", n=n, lanes=_lanes_tried(failed), last=last, files=len(files)), "", failed[-1]["findings"])
    return _attempt_answer(CONTINUE, _i18n.t("common.attempts.again", n=n, lane=lift or "its own"), lift, failed[-1]["findings"])


__all__ = ["DEAD_AFTER", "DEAD_ROOMS", "dead_after", "dead_end", "dead_summary", "CONTINUE", "DECIDE_AFTER", "ESCALATE", "MAX_FAILED", "backstop", "PARK", "SPLIT", "SPREAD_FILES", "cut_short", "decide_after", "decide_attempts", "SAME_END", "end_state", "same_end",
           "facts", "lane_rank", "lanes_run", "repeated", "same_issue", "spread", "worked"]
