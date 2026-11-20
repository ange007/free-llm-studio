"""`rigcore.decide` - what the rig asks the owner and what happens on the answer: the auto-merge pass,
the merge question (`ask_merge`, `maybe_offer_merge`, the re-raise), the card buttons (`card_act`,
`card_merge`) and the panel's review files (`take_reviews`). Every path to a merge still goes through
`merge.policy.merge_allowed`; this is the one module above `merge` that calls it. Design section 3.1,
step 16."""
import os
import re
import time

from rigcore import admission as _admission
from rigcore import canvas as _canvas
from rigcore import cards as _cards
from rigcore import common as _common
import rigcore.common.waits as _waits
import rigcore.common.backoff as _backoff
import rigcore.common.cause as _cause
import rigcore.common.config as _config
import rigcore.common.fixbudget as _fixbudget
import rigcore.common.holds as _holds
import rigcore.common.i18n as _i18n
import rigcore.common.mailbox as _mailbox
import rigcore.common.mergecode as _code
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.parked as _parked
import rigcore.common.places as _places
import rigcore.common.projectmode as _projectmode
import rigcore.common.settings as _settings
import rigcore.common.taskdone as _taskdone
import rigcore.common.text as _text
import rigcore.common.treelease as _treelease
from rigcore import git as _git
from rigcore import mechtrail as _mech
import rigcore.gate.readonly as _readonly
import rigcore.gate.tree as _tree
import rigcore.merge.breaker as _breaker
import rigcore.merge.finish as _finish
import rigcore.merge.passfacts as _passfacts
import rigcore.merge.policy as _policy
from rigcore import notify as _notify
from rigcore import preview as _preview
from rigcore import roomtask as _roomtask
from rigcore import records as _records
import rigcore.review.fixround as _revfixround
import rigcore.review.start as _revstart
import rigcore.review.static as _static
import rigcore.review.sweeps as _sweeps
from rigcore import room as _room


# a-panel-merge-says-what-happened: the outcome of a merge or park the panel asked for. The decision
# file is consumed either way; what makes it retryable is that nothing is recorded as done unless
# git_finish_branch() says it merged, so the owner's next press tries again.
def merge_unblock(project, state, detail):
    """What would let this merge through, in the owner's words. The bridge clears none of it itself."""
    detail = " ".join(str(detail or "").split())
    if state == _code.DIRTY:
        files = detail.split("незакомічене:", 1)[-1].strip() or detail
        return ("основна тека %s має незакомічені зміни: %s. Я її не чіпаю (не ховаю, не комічу, не "
                "чищу) - закоміть або прибери це сам(а), тоді «злити» ще раз." % (project, files))
    if state == _code.OVERLAP:
        # rig-bridge-writeup-2026-09-28: named because it is one of the design's own required
        # sentences - the merge's own files overlap something the owner edited and never committed.
        # Nothing was touched: not the branch, not the integration commit, not the owner's tree.
        # rig-bridge-2026-10-08-uncommitted-changes-say-who-made-them: only a change the ledger says a
        # person made is worded as the owner's; a room's or an unknown writer's is not "yours".
        if detail and OWNER_OVERLAP_PREFIX not in detail:
            return ("%s: %s. Гілку `%s` лишено як є. Риг сам прибирає (зберігши патч) лише доведений залишок "
                    "кімнати; цю зміну він довести не зміг - переглянь її, закоміть або прибери, тоді «злити» "
                    "ще раз." % (project, detail, _git.base_branch_name(project) or "базову гілку"))
        return ("%s: %s. Гілку `%s` лишено як є - нічого твого не займаю (не ховаю, не комічу, не "
                "чищу); закоміть або прибери це сам(а), тоді «злити» ще раз."
                % (project, detail or OWNER_OVERLAP_PREFIX, _git.base_branch_name(project) or "базову гілку"))
    if state == _code.NO_TASK:
        return "%s: %s" % (project, detail)         # `roomtask.merge_refusal` names the room, the branch and what to write
    if state == _code.NO_GREEN:
        return "%s: ворота злиття зачинені - %s." % (project, detail)
    if state == _code.CONFLICT:
        return ("%s: злиття в `%s` дає конфлікт - %s. Гілку лишено як є."
                % (project, _git.base_branch_name(project) or "базову гілку", detail))
    if state == _code.MISSING:
        return _i18n.t("merge.unblock.missing", project=project, branch=detail)
    return "%s: %s (%s)." % (project, _code.result_words(state), detail or "без подробиць")


# the-panel-is-where-a-card-lives: every action a card offers, one code path for the Telegram button and
# the panel button alike. Returns (state, text); the outcome is recorded in the card record, in
# reviews/<cid>.decision.result for the panel, and as a note under the card.
CARD_ACTIONS = ("merge", "park", "overrule", "fix", "task", "minors", "reviewer", "preview",
                "automerge_stop", "revert", "buildfix", "mark_merged", "paid_yes", "paid_no")
# Whether the answer keeps the card's preview for the next card (an overruled verdict, a merge press).
CARD_KEEP = {"merge": True, "overrule": True, "park": False, "fix": False, "task": False, "minors": False,
             "automerge_stop": True, "buildfix": False, "mark_merged": False, "paid_yes": False, "paid_no": False}
AUTOMERGE_PASS_BUDGET = 120      # seconds: past this a pass stops evaluating new rows and goes on from there next time
_closed_why = {}                 # cid -> why `merge_allowed` said no, written by `merge_ask_key` and read once by the pass
_automerge_cursor = 0           # where the unscheduled rows resume after a pass stopped at its budget


def _automerge_hand_to_owner(cid, row, projects, branch, title, key, kind, why, note):
    """Auto-merge will not act on the head `key` names: drop its schedule, record the standing reason (`policy.automerge_hold`:
    `cause.gate_of` makes it the owner's inbox card with `why` on it) and put the plain merge question in front of the owner ONCE
    per head (`merge_asked_key`), not once per pass. The Telegram note (`note`) is said when the hold is new, not while it stands.
    Without this a row that was scheduled and then refused at its due time was scheduled again by the next pass, a minute later,
    with a fresh automerge card and, half an hour after, a fresh merge card (pie-js-43, 2026-10-18: every ~34 min for 12 h)."""
    fresh = _records.recall_goal(cid) or row
    fresh_hold = _policy.automerge_hold(fresh, key, kind, why)
    changed = fresh_hold
    for field in ("automerge_at", "automerge_key"):
        if fresh.pop(field, None) is not None:
            changed = True
    ask = bool(branch) and fresh.get("merge_asked_key") != key
    if ask:
        fresh["merge_asked"] = True
        fresh["merge_asked_key"] = key
        changed = True
    if changed:
        _records.save_goal(cid, fresh)
    if ask:
        ask_merge(cid, projects, branch, title)
    if fresh_hold and note:
        _notify.card_note(cid, note)
    return fresh_hold


def _automerge_breaker_hold(cid, row, projects, branch, title, key):
    """The project's breaker is tripped (`rigcore.merge.breaker`: its base went red after an automatic merge, or the owner reverted one):
    this task is the owner's, with the trip as the reason. No note per task - the breaker said ONE notice when it tripped. A hold of kind
    `breaker` is re-read every pass, so it clears itself the moment the breaker is reset. True when the task was handed over."""
    trip = _breaker.breaker_tripped(projects)
    if not trip:
        return False
    _automerge_hand_to_owner(cid, row, projects, branch, title, key, "breaker", _breaker.breaker_hold_text(trip), "")
    return True


def _automerge_run_due(cid, row, projects, branch, title):
    """A scheduled row whose time has come: re-check every condition against the same head, then merge
    through `card_act`'s own "merge" (the path a manual press runs), or hand the task to the owner with the reason
    (`_automerge_hand_to_owner`: once per head, the inbox card says why). A tripped breaker hands it over; a merge into the same project whose
    effect on the base is not known yet makes it wait for the next pass."""
    key = (_records.recall_goal(cid) or row).get("automerge_key") or ""
    if _automerge_breaker_hold(cid, row, projects, branch, title, key):
        return
    if _breaker.breaker_settling(projects):
        return
    ok, checks = _policy.automerge_conditions(cid)
    if not ok:
        failed, detail = next(((n, d) for n, p, d in checks if not p), ("?", ""))
        _automerge_hand_to_owner(cid, row, projects, branch, title, key, "refused",
                                 _i18n.t("automerge.hold.refused", condition=failed, detail=detail),
                                 _i18n.t("automerge.note.refused", condition=failed))
        return
    if any(_treelease.busy(os.path.join(_config.projects_root(), p)) for p in projects):
        return                          # a project sync holds a tree: the row stays scheduled and the next pass tries again (rigcore.common.treelease)
    state, text = card_act(cid, "merge", source="auto")
    fresh = _records.recall_goal(cid) or row
    fresh.pop("automerge_at", None)
    fresh.pop("automerge_key", None)
    if state == "merged":
        fresh["automerge_did"] = True
        _records.save_goal(cid, fresh)
        _notify.card_note(cid, "Злито автоматично. Умови, які пройшли:" + _common.NL +
                        _common.NL.join("• %s: %s" % (n, d) for n, _p, d in checks))
        _breaker.breaker_after_merge(cid, fresh, projects, title)      # the base is measured now; red with new failures trips the project
    else:
        _records.save_goal(cid, fresh)
        detail = " ".join(str(text or "").split())[:200]
        _automerge_hand_to_owner(cid, fresh, projects, branch, title, key, "refused",
                                 _i18n.t("automerge.hold.merge_failed", detail=detail),
                                 _i18n.t("automerge.note.merge_failed", detail=detail))


def _automerge_rows():
    """The goal rows an automatic merge can concern: (cid, row, projects, branch, title). No canvas call.

    A row under a hold is not one (owner, 2026-10-22: a paused or held project stops auto-merge too): its project's pause, or a hold on its own task
    (`projectmode.merge_hold`). Approved work waits for the owner's merge button - the ordinary merge card is still asked - or for the end of the pause,
    and a merge it had scheduled before the pause is taken back, so its card does not promise one."""
    out = []
    for cid, row in _records.iter_goals():
        if _passfacts.row_over_why(row):                   # merged/closed/retired/parked/abandoned/review/no branch
            continue
        projects = _records.row_projects(row)
        if not projects or _records.project_policy(projects) != "auto-merge":
            continue
        if _projectmode.merge_hold(_config.SNAP_DIR, projects, row.get("task") or None):
            changed = False
            for field in ("automerge_at", "automerge_key"):
                changed = row.pop(field, None) is not None or changed
            # the skip is a standing reason too: without it the task reads "mergeable, the rig's" with neither a time nor a reason
            # (vbb-8 s4, 870 builds of `automerge_untimed`). Not sticky: it is read again every pass and cleared when the hold ends.
            why = automerge_why_not(projects, row.get("task") or None) or _i18n.t("automerge.hold.paused")
            changed = _policy.automerge_hold(row, "", "paused", why) or changed
            if changed:
                _records.save_goal(cid, row)
            continue
        branch = row.get("branch")
        out.append((cid, row, projects, branch, row.get("title") or row.get("objective") or "задача"))
    return out


def _automerge_needs_head(row):
    """Whether the pass will read this row's head: not a closed recorded gate, not a scheduled row whose time has not come."""
    at = row.get("automerge_at")
    if at and not row.get("automerge_stopped"):
        if time.time() >= float(at):
            return True                                           # due
        if row.get("automerge_key"):
            return False                                          # scheduled, not due
    return row.get("merge_ok") is not False


def _automerge_facts(rows):
    """Read the branch heads and the task-file state of `rows` once per PROJECT (one canvas call each), keep the heads for this
    pass (`passfacts`), and return (live rows, probes made, rows dropped). A row that needs a head and whose task is done on the
    base, whose branch the base already holds, or whose branch no project holds any more is dropped; a project whose call
    failed keeps its rows, and their heads are read live as before."""
    wanted = {}
    for item in rows:
        if _automerge_needs_head(item[1]):
            for project in item[2]:
                wanted.setdefault(project, []).append(item)
    dead, absent, probes = set(), {}, 0
    for project, items in wanted.items():
        known = [it for it in items if _taskdone.is_task_slug(it[1].get("task"))]
        pairs = [(it[1].get("task"), it[3]) for it in known]
        probes += 1
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": _passfacts.branches_probe("%s/%s" % (_config.CANVAS_PROJECT_ROOT, project), pairs),
                           "timeout": 60 + 5 * len(pairs)}) or {}
            heads, over = _passfacts.parse_probe(str(out.get("stdout") or out.get("output") or ""), pairs)
        except Exception as e:                                    # noqa: BLE001
            _common.log("auto-merge:", "%s: did not read the branches in one call: %s" % (project, str(e)[:100]))
            continue
        _passfacts.remember(project, heads)
        dead.update(known[k][0] for k in over)
        if heads is not None:
            for it in items:
                absent.setdefault(it[0], []).append(it[3] not in heads)
    dead.update(cid for cid, flags in absent.items() if flags and all(flags))
    live = [it for it in rows if it[0] not in dead]
    return live, probes, len(rows) - len(live)


MERGEABLE_SINCE = "mergeable_since"        # goal record: `{key, at}` - when this head (branch + gate inputs) was first seen mergeable and not scheduled
MERGEABLE_TOLD = "mergeable_told"          # goal record: the `key` the unacted notice was said for


def _forget_mergeable_since(fresh):
    fresh.pop(MERGEABLE_SINCE, None)
    return fresh


def automerge_unacted_notice(rows, now=None):
    """ONE owner notice, with the reason, for a branch that has been mergeable for `automerge.unacted_notice_h` hours without auto-merge acting
    (owner, 2026-11-21: vbb-10 - green, approved, `merge_ok`, project on auto-merge - waited 4 days; the dispatcher said "waits for the owner's merge" and
    nothing said why auto-merge never merged it). `rows`: the pass's `(cid, row, projects, branch, title)`. Mergeable = the gate's own answer
    (`parked.waits_for_merge`) and no schedule standing; the clock starts at the first pass that sees it and restarts when the head or the gate's inputs
    change. The reason is the standing refusal the pass recorded (`automerge_blocked`, `automerge_failing`), else the project's level or hold
    (`automerge_why_not`). Said once per head (`MERGEABLE_TOLD`). Returns the number of notices said. 0 hours: off."""
    try:
        hours = float(_settings.get("automerge.unacted_notice_h") or 0)
    except Exception:                                            # noqa: BLE001
        return 0
    if hours <= 0:
        return 0
    now = time.time() if now is None else now
    said = 0
    for cid, row, projects, branch, title in rows:
        mergeable = (bool(branch) and row.get("merge_ok") is True and _parked.waits_for_merge(row) and not _mergetruth.is_merged(row)
                     and not (row.get("automerge_at") and not row.get("automerge_stopped")))
        key = "%s|%s" % (branch, row.get("merge_inputs") or "")
        since = row.get(MERGEABLE_SINCE) if isinstance(row.get(MERGEABLE_SINCE), dict) else {}
        if not mergeable:
            if since:
                _records.update_goal(cid, _forget_mergeable_since)
            continue
        if since.get("key") != key:
            _records.update_goal(cid, lambda fresh, key=key: fresh.update({MERGEABLE_SINCE: {"key": key, "at": now}}) or fresh)
            continue
        if row.get(MERGEABLE_TOLD) == key or now - float(since.get("at", now)) < hours * 3600:
            continue
        why = ((row.get("automerge_blocked") or {}).get("why") or (row.get("automerge_failing") or {}).get("why")
               or automerge_why_not(projects, row.get("task") or None) or _i18n.t("automerge.unacted.no_reason"))
        text = _i18n.t("automerge.unacted.notice", task=title, cid=str(cid)[:8], hours="%.0f" % ((now - float(since["at"])) / 3600.0),
                       why=_text.trim_words(str(why), _cause.WHY_SHOWN))
        _records.update_goal(cid, lambda fresh, key=key: fresh.update({MERGEABLE_TOLD: key}) or fresh)
        _notify.say_conv(cid, text)
        _common.log("auto-merge:", "%s: mergeable %.0f h and not merged - the owner is told (%s)" % (str(cid)[:8], (now - float(since["at"])) / 3600.0, str(why)[:100]))
        said += 1
    return said


def auto_merge_pass():
    """Once per `AUTOMERGE_EVERY`: schedule, execute or cancel an automatic merge, per room.

    Order matters, because one canvas call costs seconds and a pass over ~55 rows used to take 20 minutes:
    0. Rows whose record says they cannot merge are never walked (`passfacts.row_over_why`); then ONE canvas call per project
       lists every branch head and the task-file state (`_automerge_facts`): rows whose task is in done/, whose branch the
       base holds or whose branch is gone are dropped, and `merge_ask_key` reads heads from that pass-scoped listing.
    1. Due rows first (`automerge_at` set, time reached - found from the records, no canvas call). Their head
       is compared with the key stored at scheduling time; a match means every condition is re-checked and the
       room merged, a mismatch (the branch or the gate moved) sends the row back to step 2.
    2. The other rows, within `AUTOMERGE_PASS_BUDGET` seconds, resuming where the last pass stopped. A row
       scheduled and not due needs nothing (the card shows the countdown; the head is checked when it falls
       due). A row whose recorded gate is closed costs no call. Otherwise `merge_ask_key` (one call) and, only
       when it ended `:ok`, the full conditions; the time is read per row so the card's "at HH:MM" is honest.
    3. A room auto-merge will not act on (the day's cap is used, the due-time run refused it, the owner pressed "stop") is never
       scheduled: `_automerge_hand_to_owner` records the reason (the inbox card shows it) and asks once per head. `held=` in the
       log line counts them.
    """
    _passfacts.begin_pass()
    try:
        return _auto_merge_pass()
    finally:
        _passfacts.end_pass()                              # the heads read for this pass die with it


def _auto_merge_pass():
    global _automerge_cursor
    acted = keys = conds = held = 0
    started = time.monotonic()
    try:
        _breaker.breaker_resume()                              # a merge whose effect on the base is still unmeasured, a tripped base to look at again
    except Exception as e:                                    # noqa: BLE001 - the breaker's own fault never stops the pass
        _common.log("auto-merge:", "breaker: %s" % str(e)[:100])
    all_rows = _automerge_rows()
    rows, probes, dropped = _automerge_facts(all_rows)
    later = []
    for item in rows:
        cid, row, projects, branch, title = item
        at = row.get("automerge_at")
        if not (at and not row.get("automerge_stopped") and time.time() >= float(at)):
            later.append(item)
            continue
        keys += 1
        if row.get("automerge_key") != merge_ask_key(cid, projects, branch):
            later.append(item)                                    # the head moved: not ours to merge, re-evaluate
            continue
        conds += 1
        _automerge_run_due(cid, row, projects, branch, title)
        acted += 1
    over = False
    n = len(later)
    start = _automerge_cursor % n if n else 0
    done = 0
    for step in range(n):
        if time.monotonic() - started > AUTOMERGE_PASS_BUDGET:
            over = True
            break
        done += 1
        cid, row, projects, branch, title = later[(start + step) % n]
        if (row.get("automerge_at") and not row.get("automerge_stopped") and time.time() < float(row["automerge_at"])
                and row.get("automerge_key") and not _breaker.breaker_tripped(projects)):
            continue                                              # scheduled, not due (a tripped breaker takes the schedule back at once)
        if row.get("merge_ok") is False:
            if (row.get("automerge_blocked") or {}).get("kind") in ("paused", "gate_closed"):
                row.pop("automerge_blocked", None)                # a reason of a mergeable row: the task is not mergeable now, and its state must not show it
                _records.save_goal(cid, row)
            continue                                              # the recorded gate is closed: no call
        keys += 1
        key = merge_ask_key(cid, projects, branch)
        if not key.endswith(":ok"):                               # the gate is closed now: not worth the rest
            if row.get("merge_ok") is True:                       # the record says mergeable, the live gate says no: the task must say why
                changed = row.pop("automerge_failing", None) is not None
                if (row.get("automerge_blocked") or {}).get("kind") != "gate_closed":
                    changed = row.pop("automerge_blocked", None) is not None or changed       # another reason is over; ours is KEPT (its `at` is the time it began)
                closed = _closed_why.pop(str(cid), None)
                if closed is None:
                    closed = _policy.merge_allowed(cid)[1]
                changed = _policy.automerge_hold(row, "", "gate_closed", _i18n.t("automerge.hold.gate_closed", why=str(closed or "?")[:200])) or changed
            else:
                changed = _policy.automerge_clear_failure(row)
            if row.get("automerge_key"):
                row.pop("automerge_at", None)
                row.pop("automerge_key", None)
                changed = True
            if changed:
                _records.save_goal(cid, row)
            continue
        if _policy.automerge_held_for(row, key):                  # stopped, or refused at its due time, on this very head: it is the owner's
            held += 1
            continue
        if _automerge_breaker_hold(cid, row, projects, branch, title, key):   # the project's breaker is tripped: the owner's, with the trip's reason
            held += 1
            continue
        conds += 1
        ok, checks = _policy.automerge_conditions(cid)
        if not ok:
            changed = _policy.automerge_track_failure(row, key, checks)   # a standing refusal becomes the owner's card (cause.gate_of)
            if row.get("automerge_key"):                          # the head moved from what we scheduled
                row.pop("automerge_at", None)
                row.pop("automerge_key", None)
                changed = True
            if changed:
                _records.save_goal(cid, row)
            continue
        if _policy.automerge_clear_failure(row):
            _records.save_goal(cid, row)
        at = time.time() + _config.AUTOMERGE_DELAY_MINUTES * 60           # per row: the card and the schedule agree
        row["automerge_key"] = key
        row["automerge_at"] = at
        row["automerge_stopped"] = False
        _records.save_goal(cid, row)
        when = time.strftime("%H:%M", time.gmtime(at))
        text = _common.NL.join(["Умови автозлиття пройшли:", ""] +
                       ["• %s: %s" % (n_, d) for n_, _p, d in checks] +
                       ["", "Зливаю автоматично о %s UTC (за %d хв). «Зупинити» поверне звичайну картку."
                        % (when, _config.AUTOMERGE_DELAY_MINUTES)])
        keyboard = {"inline_keyboard": [[{"text": "зупинити", "callback_data": "amstop:" + cid[:8]}]]}
        _cards.send_card(cid, "automerge", text, keyboard, projects)
        acted += 1
    _automerge_cursor = (start + done) % n if (over and n) else 0
    try:
        automerge_unacted_notice(all_rows)
    except Exception as e:                                    # noqa: BLE001 - a notice never stops the pass
        _common.log("auto-merge:", "unacted notice: %s" % str(e)[:100])
    _common.log("auto-merge:", "pass rows=%d evaluated=%d head_calls=%d condition_runs=%d acted=%d held=%d dropped=%d probes=%d %.1fs%s"
        % (len(all_rows), done, keys, conds, acted, held, dropped, probes, time.monotonic() - started,
           " (budget hit)" if over else ""))
    return acted


def card_paid_consent(cid, row, yes, source):
    """The owner's answer on a first-level stage's paid-rung card (`lanes.paid_consent_gate`, 2026-11-20): kept on the goal record as `paid_consent`; the
    ladder's next look takes the paid rung (yes) or parks the stage (no). An answer already given stands: a second press changes nothing."""
    from rigcore import lanes as _lanes                          # at call time: the ladder's module, as `card_fix` reaches it
    got = row.get(_lanes.CONSENT_KEY) if isinstance(row.get(_lanes.CONSENT_KEY), dict) else {}
    if not got.get("asked_at"):
        return "refused", _i18n.t("decide.paid_consent.not_asked")
    if got.get("answer"):
        return "refused", _i18n.t("decide.paid_consent.answered", answer=got.get("answer"))
    answer = _lanes.CONSENT_YES if yes else _lanes.CONSENT_NO
    _records.update_goal(cid, lambda fresh: fresh.update({_lanes.CONSENT_KEY: dict(fresh.get(_lanes.CONSENT_KEY) or {}, answer=answer, at=time.time(),
                                                                                    by=str(source))}) or fresh)
    _mech.fire(_mech.PAID_CONSENT_YES if yes else _mech.PAID_CONSENT_NO, cid, "the owner answered %s on %s" % ("yes" if yes else "no", source))
    return "done", _i18n.t("decide.paid_consent.yes" if yes else "decide.paid_consent.no")


def card_act(cid, action, source="panel", payload=None, message_id=None):
    """Do what the card's button says. The same function behind Telegram and the panel."""
    row = _records.recall_goal(cid) or {}
    branch = row.get("branch")
    projects = _records.row_projects(row)
    title = row.get("title") or row.get("objective") or "задача"
    if action in CARD_KEEP:
        try:
            _cards.card_resolved(cid, {"merge": "merge-pressed", "overrule": "overruled"}.get(action, action),
                          CARD_KEEP[action], message_id)
        except Exception as e:                                   # noqa: BLE001
            _common.log("картка:", "відповідь не записав: %s" % str(e)[:100])
    state, text = "done", ""
    if action == "merge":
        state, text = card_merge(cid, row, projects, branch, title, source=source)
    elif action == "park":
        if not branch:
            state, text = "refused", "Гілки в цієї задачі немає - лишати нічого."
        else:
            done, freed = _git.detach_branch(cid, projects)
            row = _records.recall_goal(cid) or row
            row["parked"] = branch
            row.pop("branch", None)
            _records.save_goal(cid, row)
            state = "parked"
            text = ("Гілку `%s` лишила як є — робота в ній збережена. Дерево на %s (%s), проект відпущено "
                    "(%s), тож наступні задачі можуть починати."
                    % (branch, _git.merge_target(projects), ", ".join("%s -> %s" % p for p in done),
                       ", ".join(freed) or "нічого"))
    elif action == "overrule":
        row["review_ok"] = True
        row["review_overruled"] = True
        row["review_overruled_by"] = source
        # a-branch-carries-junk-and-nobody-checks: the one existing "let me merge anyway" button also
        # clears the hygiene condition - a second, separate override was not asked for, and this is
        # the only path `merge_allowed` already treats as the owner speaking.
        had_hygiene = bool(row.get("hygiene_findings"))
        row["hygiene_overruled"] = True
        _records.save_goal(cid, row)
        text = "Записав: вердикт перекрито тобою, злиття розблоковано.%s Гілка `%s`." % (
            " Сміття в гілці теж перекрито." if had_hygiene else "", branch or "-")
    elif action == "fix":
        state, text = card_fix(cid, row, projects, branch)
    elif action == "buildfix":
        # rig-panel-2026-09-27-no-dead-ends: the card's own "did not build" text used to end with "so
        # there is no button" - measured on pie-js-15 (902c23b8), a `changes` verdict was never
        # recorded (the room never got that far) so the ordinary `fix` action was never offered
        # either. This is the same hand-off (`deliver_review`/`set_goal`, review_text's own path), fed
        # the preview's own build errors instead of a reviewer's findings, and it counts as a fix
        # round the same way `auto_fix_round()` does - a build failure the owner sent back is not a
        # free retry, it is the owner spending one of the room's bounded chances at this the same as
        # a review's `changes` would.
        pv = _records.card_load(cid).get("preview") or {}
        errors_text = _common.NL.join([str(e) for e in (pv.get("errors") or []) if str(e).strip()])
        if not errors_text.strip():
            state, text = "refused", "Прев'ю не лишило помилок збірки - віддавати нічого."
        elif not branch:
            state, text = "refused", "Гілки в цієї задачі немає - віддавати нічого."
        elif not _room.deliver_review(cid, branch, _revfixround.build_fix_note(errors_text)):
            state, text = "refused", "Не вдалось передати помилки збірки задачі."
        else:
            fresh = _records.recall_goal(cid) or row
            n = _fixbudget.bump(fresh, "build")
            _records.save_goal(cid, fresh)
            text = ("Віддав помилки збірки задачі. Вона працює над ними; рахую це як раунд правок збірки (%d)." % n)
    elif action == "task":
        heir = _revfixround.findings_task(cid)
        if heir:
            text = ("Завів окрему задачу з знахідок рев'ю (%s). План ляже у файл, тож сторож рахуватиме "
                    "пункти як звичайну роботу." % str(heir)[:8])
        else:
            state = "refused"
            text = "Задачу не завів: або знахідок немає в памʼяті, або проект зайнятий - тоді вона в черзі."
    elif action == "minors":
        minors = _revfixround.review_minors(cid)
        smells = list(row.get("merge_smells") or [])
        _room.deliver_review(cid, branch, _revfixround.minors_fix_note(minors, smells))
        row = _records.recall_goal(cid) or row
        row["merge_asked"] = False
        row["merge_asked_key"] = ""
        _records.save_goal(cid, row)
        text = ("Віддав задачі %d пункт(ів) на розбір. Питання про злиття повернеться, коли гілка "
                "зміниться." % (len(minors) + len(smells)))
    elif action == "reviewer":
        if not branch:
            state, text = "refused", "Гілки в цієї задачі немає - рев'ювати нічого."
        elif row.get("review_cid"):
            text = "Незалежний рев'ювер уже читає гілку `%s` (%s) - чекаю вердикт." % (
                branch, str(row.get("review_cid"))[:8])
        else:
            stop = _revstart.review_refused(cid, projects, branch)
            rcid = None if stop else _revstart.start_reviewer(cid, projects, branch, title)
            if rcid:
                row = _records.recall_goal(cid) or row
                row["review_cid"] = str(rcid)
                _records.save_goal(cid, row)
                text = ("Поставив незалежного рев'ювера на гілку `%s` - окрема розмова, читає дифф з нуля, "
                        "не та, що робила задачу. Вердикт повернеться сюди ж." % branch)
            else:
                state = "refused"
                text = "Рев'ювера не ставлю: %s." % (stop or "не вдалось запустити - спробуй ще раз пізніше")
    elif action == "preview":
        pv = _records.card_load(cid).get("preview") or {}
        if not pv.get("stack"):
            state, text = "refused", "Для цієї кімнати прев'ю немає."
        elif pv.get("state") in ("wanted", "building"):
            text = "Прев'ю вже збирається - посилання прийде під карткою."
        else:
            head = ""
            try:
                head = str(_git.branch_head(cid, pv.get("project")) or "")
            except Exception:                                    # noqa: BLE001
                head = ""

            def change(st):
                p = st.get("preview") or {}
                p.update({"state": "wanted", "head": head or p.get("head") or "", "forced": True})
                p.pop("keep", None)
                st["preview"] = p
            _records.card_update(cid, change)
            _preview._CARD_TICK[0] = 0.0
            text = "Піднімаю прев'ю - посилання прийде під карткою."
    elif action == "automerge_stop":
        # The stop is a hold on THIS head (`policy.automerge_hold`, sticky): popping the schedule alone let the next pass, a minute
        # later, schedule the same head again and send a new automerge card. The key is the scheduled one, else read now.
        key = row.get("automerge_key") or (merge_ask_key(cid, projects, branch) if branch else "")
        row["automerge_stopped"] = True
        row.pop("automerge_at", None)
        row.pop("automerge_key", None)
        if key:
            _policy.automerge_hold(row, key, "stopped", _i18n.t("automerge.hold.stopped"))
            row["merge_asked"] = True
            row["merge_asked_key"] = key
        _records.save_goal(cid, row)
        text = "Зупинив автозлиття."
        if branch:
            try:
                ask_merge(cid, projects, branch, title)
            except Exception as e:                                # noqa: BLE001
                _common.log("автозлиття:", "звичайну картку не надіслав: %s" % str(e)[:100])
    elif action == "mark_merged":
        state, text = card_mark_merged(cid, row, projects, source)
    elif action in ("paid_yes", "paid_no"):
        state, text = card_paid_consent(cid, row, action == "paid_yes", source)
    elif action == "revert":
        if not _mergetruth.is_merged(row):
            state, text = "refused", "Ця задача ще не злита - відкочувати нічого."
        elif not _mergetruth.row_merge_commits(row):
            state, text = "refused", _i18n.t("decide.revert.not_the_rigs")
        else:
            commits = dict(row.get("merged_commits") or {})
            if not commits and row.get("merged_commit"):
                commits = {(projects or ["?"])[0]: row.get("merged_commit")}
            results = []
            for project, sha in commits.items():
                if not sha:
                    results.append((project, False, "немає запису про коміт"))
                    continue
                root = "%s/%s" % (_config.CANVAS_PROJECT_ROOT, project)
                # Exit code, not word-sniffing: piping the revert's own output through `tail` would
                # have handed `$?` tail's exit status instead (always 0), the same way a bad revision
                # ("fatal: bad revision") says neither "CONFLICT" nor "error" and would have read as
                # success under the wording check this replaces.
                script = (_git.base_branch_cmd(root) +
                         'git -C %s checkout "$BASE" >/dev/null 2>&1; '
                         'git -C %s -c user.name=agent -c user.email=agent@local revert --no-edit %s; '
                         'echo REVERTRC:$?' % (root, root, sha))
                out = _canvas.oh_post("/bash/execute_bash_command", {"command": script, "timeout": 180}) or {}
                said = str(out.get("stdout") or "") + str(out.get("stderr") or "")
                rc = re.search(r"REVERTRC:(\d+)", said)
                ok_one = bool(rc and rc.group(1) == "0")
                results.append((project, ok_one, said[:400]))
            failed = [p for p, ok_one, _d in results if not ok_one]
            if failed or not results:
                state = "refused"
                text = ("Відкат не вдався для %s - подивись руками, конфлікт міг лишитись у дереві."
                        % (", ".join(failed) or "усіх проектів"))
            else:
                row["reverted"] = True
                _records.save_goal(cid, row)
                _breaker.breaker_after_revert(cid, row, projects, title)     # an automatic merge the owner took back trips its project's breaker
                text = ("Відкатив злиття в %s: додав revert-коміт(и), історію не переписав."
                        % _git.merge_target(projects))
    else:
        state, text = "refused", "Невідома дія картки: %s." % action
    _common.log("картка:", "%s: %s (%s) -> %s: %s" % (str(cid)[:8], action, source, state, " ".join(text.split())[:140]))
    _records.card_record_outcome(cid, action, state, text, source, payload)
    note_kb = None
    if action == "merge" and state == "merged":
        note_kb = {"inline_keyboard": [[{"text": "скасувати злиття", "callback_data": "amrevert:" + cid[:8]}]]}
    elif action == "merge" and state == "refused" and (_records.recall_goal(cid) or {}).get("merge_missing"):
        note_kb = {"inline_keyboard": [[{"text": _i18n.t("merge.mark.button"), "callback_data": "mkmrg:" + cid[:8]}]]}
    if not _notify.card_note(cid, text, note_kb):
        _notify.say_conv(cid, text, note_kb)
    return state, text


def fix_door_attempts(cid, task):
    """`{task: cid}` of the current attempts (the panel's `/api/tasks`) to judge room `cid` by: the cached reading, and when that says `cid`
    is not its task's current attempt, a fresh one - a refusal is never made on a reading older than the card the owner pressed."""
    recommended = _sweeps.recommended_attempt_cids_cached()
    if _admission.not_current_attempt(cid, task, recommended):
        recommended = _sweeps.recommended_attempt_cids_fresh() or recommended
    return recommended


def card_fix(cid, row, projects, branch):
    """The owner's "fix" on a card: `(state, text)`. It acts on THIS card's room, or it refuses and says why - never "done" for a fix that
    no pass would send (2026-10-26: 859ef521's fix answered "done", then waited behind a park and a "not the recommended attempt" skip).
    Refused: the room is not its task's current attempt (`admission.not_current_attempt`, the fix sweep's own reading), the task is done
    on the base, there is no branch. Accepted: the findings go to the room as a note marked as the owner's, which the mailbox pass wakes
    with the owner's authority (`may_resume(operator=True)`: a park or an operator stop does not hold a person's own act; the park stays for
    the rig's own rooms and the text says so). `done` when the room may resume now, `queued` with the reason (lanes, places, its tree)
    when it must wait - the same gate the pass asks."""
    task = str(row.get("task") or "")
    recommended = fix_door_attempts(cid, task)
    if _admission.not_current_attempt(cid, task, recommended):
        return "refused", _i18n.t("decide.fix.not_current", room=str(cid)[:8], task=task, current=str(recommended.get(task) or "?")[:8])
    done_why = _admission.task_done_refusal(projects, task, replaces=cid)
    if done_why:
        return "refused", _i18n.t("decide.fix.task_done", why=done_why[:200])
    if not branch:
        return "refused", _i18n.t("decide.fix.no_branch")
    if not _room.deliver_review(cid, branch, _revfixround.review_fix_note(row), owner=True):
        return "refused", _i18n.t("decide.fix.not_delivered")
    _kind, park_why = _admission.parked_hold(projects, task, continuing=cid)
    over_park = _i18n.t("decide.fix.over_park", why=park_why[:200]) if park_why else ""
    may, wait_why = _admission.may_resume(cid, grant=False, operator=True)
    if not may:
        return "queued", _i18n.t("decide.fix.waits", why=str(wait_why)[:200]) + over_park
    return "done", _i18n.t("decide.fix.handed") + over_park


def card_merge(cid, row, projects, branch, title, source=""):
    """The merge button: git_finish_branch()'s own results decide what is recorded and said. A person's press on a refusal that is the owner's
    to decide (a weak approval) is that decision (`policy.owner_merge_allowed`)."""
    if not branch:
        return "refused", "Гілки в цієї задачі немає - зливати нічого."
    allowed, why = _policy.owner_merge_allowed(cid, source)
    if not allowed and _code.gate_code(allowed, why) in _code.REVIEW_DUE:
        # Unchanged from the Telegram button: a missing review is a step, not a dead end.
        rcid = row.get("review_cid")
        if not rcid:
            rcid = _revstart.start_reviewer(cid, projects, branch, title)
            if rcid:
                row = _records.recall_goal(cid) or row
                row["review_cid"] = str(rcid)
                _records.save_goal(cid, row)
        if rcid:
            return "refused", ("Не зливаю: %s.\n\nПоставив незалежного рев'ювера на `%s` - він читає дифф з "
                               "нуля. Спитаю про злиття, коли буде вердикт." % (why, branch))
        return "refused", ("Не зливаю: %s.\n\nІ рев'ювера не ставлю: %s. Вердикту сам собою не буде - або дай "
                           "гілці коміт, або перекрий вердикт." % (why, _revstart.review_refused(cid, projects, branch)
                                                                    or "не створився"))
    results = _finish.git_finish_branch(cid, projects, branch, " ".join(str(title).split())[:110], source=source)
    merged = [(p, d) for p, s, d in results if s == _code.MERGED]
    already = [p for p, s, _d in results if s == _code.ALREADY]
    stuck = [(p, s, d) for p, s, d in results if not _code.landed(s)]
    if stuck or not results:
        missing = bool(stuck) and any(s == _code.MISSING for _p, s, _d in stuck)
        if missing:
            # a branch the rig cannot see did not "remain as it was": the same words as `merge_failure_text`, and the way out the card offers
            lines = [_i18n.t("merge.missing_note", branch=branch), ""]
            _offer_mark_merged(cid)
        else:
            lines = ["Злиття НЕ відбулось - гілка `%s` лишилась як була, запис не позначено злитим; після "
                     "виправлення натисни «злити» ще раз." % branch, ""]
        lines += ["• " + merge_unblock(p, s, d) for p, s, d in stuck] or ["• у записі немає проектів - зливати нічого"]
        if merged:
            lines += ["", "Частково злито: %s." % ", ".join("%s %s" % pd for pd in merged)]
        return "refused", _common.NL.join(lines)
    fresh = _records.recall_goal(cid) or {}
    fresh["committed"] = True
    fresh["merged"] = True
    if already and not merged:                       # `stuck` is empty here: every project's work is in the base
        fresh.pop("branch", None)
    _records.save_goal(cid, fresh)
    try:
        _cards.card_resolved(cid, "merged")
        # an-auto-merge-project-merges-a-rooms-branch-by-itself: the panel's own button bar (`c.actions`)
        # is not recomputed once a card is only resolved, not re-sent - without this a merged card kept
        # showing "fix"/"overrule" from before the merge, and "revert" (manual or automatic alike) had
        # no button anywhere but a Telegram note.
        _records.card_update(cid, lambda st: st.update({"actions": ["revert"]}))
    except Exception:                                            # noqa: BLE001
        pass
    return "merged", ("Злито в %s: %s. Гілку видалено, проект відпущено."
                      % (_git.merge_target(projects), ", ".join("%s %s" % pd for pd in merged)
                         or "уже було злито раніше (%s)" % ", ".join(already)))


def _offer_mark_merged(cid):
    """Put "mark merged" on the card's own button bar (the panel reads `actions` of the card record) beside what it already offers. A card
    record that has no bar yet is left alone: the panel offers the button from `merge_missing` on the room row (`panel.inbox`)."""
    def add(st):
        if st.get("actions") is not None and "mark_merged" not in st["actions"]:
            st["actions"] = list(st["actions"]) + ["mark_merged"]
    try:
        _records.card_update(cid, add)
    except Exception:                                            # noqa: BLE001 - a button that cannot be added is not a reason to lose the answer
        pass


def card_mark_merged(cid, row, projects, source=""):
    """The owner says a branch the rig cannot see was merged (`merge_missing` on the record): the record says so too, with who and when
    (`merged_via` `owner`, `merged_by`, `merged_at`), and the task's other attempts are superseded as after any merge. Refused when nothing is
    missing, or when the record is merged already - the button is for a branch nothing could prove, not a second way to merge."""
    if _mergetruth.is_merged(row):
        return "refused", _i18n.t("merge.mark.already")
    branch = str(row.get("merge_missing") or "")
    if not branch:
        return "refused", _i18n.t("merge.mark.not_missing")
    now = time.time()

    def mark(fresh):
        fresh.update(merged=True, committed=True, merged_via="owner", merged_by=str(source or "panel"), merged_at=now)
        fresh.pop("merge_missing", None)
        fresh.pop("merge_missing_at", None)
    _records.update_goal(cid, mark)
    try:
        _finish.supersede_sibling_attempts(cid, _records.recall_goal(cid) or row)
    except Exception as e:                                       # noqa: BLE001
        _common.log("attempts:", "%s: superseding the other attempts failed - %s" % (str(cid)[:8], str(e)[:100]))
    try:
        _cards.card_resolved(cid, "merged")
        _records.card_update(cid, lambda st: st.update({"actions": []}))
    except Exception:                                            # noqa: BLE001
        pass
    _common.log("merge:", "%s: branch %s marked merged by the owner (%s)" % (str(cid)[:8], branch, source or "panel"))
    return "merged", _i18n.t("merge.mark.done", branch=branch, who=str(source or "panel"))


_REVIEW_WAIT = _backoff.Backoff()    # review file name -> when a waiting fix round is looked at again
NOTE_GIVE_UP_S = 2 * 86400           # a fix note whose room cannot be read for this long is for a room that is gone: moved to failed/


def _note_age(name):
    """Seconds since the review note `name` was written (claimed or not: a claim renames it and keeps its time); 0 when it cannot be read."""
    for path in (os.path.join(_config.REVIEW_DIR, name + _mailbox.CLAIMED), os.path.join(_config.REVIEW_DIR, name)):
        try:
            return int(time.time() - os.path.getmtime(path))
        except OSError:
            continue
    return 0


def take_reviews(only=None):
    """Carry out the comments and decisions the review page left: the files named in `only` (a lane of `rigcore.presses` passes its
    one), else every waiting file in this thread. Returns how many it did.

    A file is CLAIMED before it is read (`rigcore.common.mailbox`: renamed, atomic), worked on for as long as it takes,
    then settled. What the panel posts meanwhile goes into a new file for the next pass; it used to be lost to the
    removal at the end of this one. A file that cannot be dealt with yet is put back, merged with what came since.
    """
    if not os.path.isdir(_config.REVIEW_DIR):
        return 0
    done = 0
    for name in (_mailbox.waiting(_config.REVIEW_DIR) if only is None else list(only)):
        payload, unreadable = _mailbox.take(_config.REVIEW_DIR, name)
        if payload is None:
            if unreadable:
                _common.log("рев'ю:", "%s не читається: %s" % (name, unreadable))
            continue
        cid = str(payload.get("cid") or "")
        if not cid:
            _mailbox.finish(_config.REVIEW_DIR, name)
            continue
        try:
            if name.endswith(".reviewer.json"):
                # rig-panel-34 (c): the panel asking for the independent reviewer rig-canvas-25 built.
                # Its only trigger so far was the `revsub:` button on `ask_merge`'s keyboard, which a
                # panel-dispatched room can never reach - it has no topic behind it. This is the same
                # `start_reviewer`, asked for through the directory the review page already uses to
                # reach this loop, rather than a second review mechanism built on the other side.
                row = _records.recall_goal(cid) or {}
                branch = payload.get("branch") or row.get("branch")
                projects = [str(p) for p in (payload.get("projects") or _records.row_projects(row)) if p]
                if not branch:
                    _common.log("рев'ю:", "%s: гілки немає - рев'ювера не ставлю" % str(cid)[:8])
                elif row.get("review_cid"):
                    _common.log("рев'ю:", "%s: рев'ювер %s уже читає"
                        % (str(cid)[:8], str(row.get("review_cid"))[:8]))
                else:
                    rcid = _revstart.start_reviewer(cid, projects, branch, payload.get("title"))
                    if rcid:
                        # The reviewer took minutes to start (a canvas call): the record read above may be stale by now,
                        # so the three fields this branch owns go onto a fresh read under the lock, nothing else.
                        def _reviewer_asked(fresh, branch=branch, projects=projects, rcid=rcid):
                            fresh["branch"] = branch
                            if projects:
                                fresh["projects"] = projects
                            fresh["review_cid"] = str(rcid)
                        _records.update_goal(cid, _reviewer_asked)
                        _common.log("рев'ю:", "%s: рев'ювера %s поставив на прохання панелі"
                            % (str(cid)[:8], str(rcid)[:8]))
            elif name.endswith(".decision.json"):
                action = payload.get("action")
                row = _records.recall_goal(cid) or {}
                branch = payload.get("branch") or row.get("branch")
                projects = row.get("projects") or []
                # the-panel-is-where-a-card-lives: every card action the panel offers, through the same
                # card_act the Telegram buttons call.
                if action in CARD_ACTIONS:
                    card_act(cid, action, source="panel", payload=payload)
            elif name.endswith(".ask.json"):
                # rig-panel-2026-09-30 (the inbox): the panel's answer to a room's question, the same delivery the
                # Telegram `r:`/`m:done` buttons use, and the Telegram message says it was answered in the panel.
                state, text = _notify.transport().panel_answers_ask(cid, payload)
                _records.decision_result(cid, dict(payload or {}, action="ask"), state, text)
                _common.log("рев'ю:", "%s: відповідь на питання з панелі - %s" % (str(cid)[:8], state))
            elif name.endswith(".confirm.json"):
                # rig-panel-confirm: the panel's own path to `respond_confirmation()` - a room in
                # `waiting_for_confirmation` was Telegram-only before this, and without Telegram it
                # waited forever, silently (measured on 61d5eee1, components/pie-js, 2026-09-27).
                # `respond_confirmation()` needs `sandbox_for()`, which only this process can resolve,
                # so the panel leaves this file the same way it leaves `.decision.json` for a merge.
                accept = bool(payload.get("accept"))
                reason = str(payload.get("reason") or "")
                try:
                    _canvas.respond_confirmation(cid, accept, reason)
                except Exception as e:                            # noqa: BLE001
                    state, text = "refused", "Не вдалось відповісти: %s" % str(e)[:200]
                else:
                    state = "confirmed" if accept else "refused"
                    text = ("✅ Дозволено з панелі." if accept
                            else "🚫 Відмовлено з панелі%s."
                            % ((": " + reason) if reason else ""))
                    # Mirror: whatever Telegram prompt is still live for this room is cleared the same
                    # way a `/yes`/`/no` or the `c:yes`/`c:no` button already clears it - a stale
                    # keyboard offering a decision already made is worse than none.
                    key = _records.binding_key_for(cid)
                    if key:
                        chat_id, _thread = _text.split_bkey(key)
                        try:
                            chat_id = int(chat_id)
                        except (TypeError, ValueError):
                            pass
                        _canvas.clear_pending(key, chat_id, text)
                _records.decision_result(cid, dict(payload or {}, action=("confirm" if accept else "confirm_refuse")),
                                 state, text)
                _common.log("рев'ю:", "%s: підтвердження з панелі - %s" % (str(cid)[:8], state))
            else:
                # A goal, not a message: a message buys one turn, and the task makes a step and stops — which is
                # exactly how two tasks sat there with defects handed to them and no work. A goal holds it until
                # the fixes are made.
                # rig-prompts-2026-10-04-a-fix-round-forgets-the-task-and-restates-old-fixes: the goal is the task
                # block plus this round's items, replacing the last one - never appended to it.
                # A note for a room that is not its task's current attempt any more (a heir took its branch over, a newer attempt replaced
                # it) never goes out: it is moved aside once and the card says so, the same reading the fix sweep and the door use.
                row = _records.recall_goal(cid) or {}
                task = str(row.get("task") or "")
                recommended = fix_door_attempts(cid, task)
                if task and _admission.not_current_attempt(cid, task, recommended):
                    _mailbox.finish(_config.REVIEW_DIR, name, into=os.path.join(_config.REVIEW_DIR, "failed"))
                    _records.card_record_outcome(cid, "fix", "refused", _i18n.t("decide.fix.not_current", room=str(cid)[:8], task=task,
                                                 current=str(recommended.get(task) or "?")[:8]), "bridge")
                    _common.log("review:", "%s: the fix note is for an attempt that is not its task's current one (%s) - moved to failed/"
                                % (str(cid)[:8], str(recommended.get(task) or "?")[:8]))
                    continue
                tree_ok, tree_why = _tree.room_tree_ready(cid)
                if not tree_ok:
                    _mailbox.put_back(_config.REVIEW_DIR, name)   # the file stays: the fix goes out once the tree is back
                    continue            # (room_tree_ready says why)
                # A room that cannot be read is asked again after a growing wait (72a17170: 8,354 lines, each a
                # canvas request). A refusal for want of a free place is asked every pass - the place may be
                # free now and a new dispatch must not take it first - and, like the other, logged when its
                # reason changes, not on every pass.
                if not _REVIEW_WAIT.due(name):
                    _mailbox.put_back(_config.REVIEW_DIR, name)   # the file stays; its wait is not over
                    continue
                # a fix goal wakes the room: the one gate; the owner's own fix (`card_fix`) with a person's authority, as the door told him
                place_ok, place_why = _admission.may_resume(cid, operator=bool(payload.get("owner")))
                if not place_ok:
                    age = _note_age(name)
                    if place_why == _admission.UNREADABLE and age > NOTE_GIVE_UP_S:
                        # a room unreadable for days is gone (deleted from the canvas): its note would be re-taken forever (16 such notes, 2-7 days
                        # old, 2026-11-01) - it is moved aside once and the card says so, as a note for a superseded attempt is
                        _mailbox.finish(_config.REVIEW_DIR, name, into=os.path.join(_config.REVIEW_DIR, "failed"))
                        _records.card_record_outcome(cid, "fix", "refused", _i18n.t("decide.fix.room_gone", room=str(cid)[:8]), "bridge")
                        _common.log("review:", "%s: the fix note waited %d h for a room that cannot be read - moved to failed/"
                                    % (str(cid)[:8], age // 3600))
                        continue
                    if place_why == _admission.UNREADABLE:
                        _REVIEW_WAIT.miss(name, place_why)
                    if _REVIEW_WAIT.changed("said:" + name, place_why):
                        _common.log("рев'ю:", "%s: правки чекають - %s" % (str(cid)[:8], place_why))
                    if payload.get("owner") and _admission.lanes_full(place_why):
                        # the owner's fix goes first to the next free lane: it waits in the owner-start queue the dispatcher serves before its own picks
                        _admission.queue_owner_resume(cid, place_why, fix=True)
                    _mailbox.put_back(_config.REVIEW_DIR, name)   # the file stays, like for a broken tree
                    continue
                _REVIEW_WAIT.clear(name)
                _REVIEW_WAIT.clear("said:" + name)
                fresh = _revfixround.fix_round_objective(cid, payload)
                outcome = None
                try:
                    outcome = _records.set_goal(cid, fresh, iterations=30)
                except Exception as e:                           # noqa: BLE001
                    _common.log("рев'ю:", "ціль не поставилась: %s" % str(e)[:120])
                if outcome is not True:
                    _canvas.send_message(cid, fresh)                     # хоч би повідомленням
                # The fix round is this cycle's one model-facing message: no hint lands on top of it.
                _room.mark_spoken(_records.binding_key_for(cid), cid)
                count = len(payload.get("comments") or [])
                _notify.say_conv(cid, "Передала в задачу %d зауваж%s із рев'ю - вона за них узялась."
                         % (count, "ення" if count == 1 else "ень"))
            done += 1
        except Exception as e:                                    # noqa: BLE001
            # rig-panel-2026-09-28-a-note-sent-to-a-superseded-attempt-says-ok-and-goes-nowhere: a
            # conversation the canvas answers 404 for is never coming back for this file to reach -
            # measured, dd27b3bd, six 404s in two minutes while the file sat here after every one,
            # because this branch used to `continue` without ever removing or moving it. Moved aside
            # once, said once, rather than retried on every tick forever - the same "404" detection
            # `gone_404_bump()`/`active_tasks()` already use elsewhere in this file, so a transient
            # failure (still worth retrying) is never mistaken for a conversation that is really gone.
            if "404" in str(e) or "not found" in str(e).lower():
                try:
                    _mailbox.finish(_config.REVIEW_DIR, name, into=os.path.join(_config.REVIEW_DIR, "failed"))
                    _common.log("рев'ю:", "%s: розмова зникла (404) - %s перенесено в failed/, більше не повторюю"
                        % (str(cid)[:8], name))
                except OSError as move_err:
                    _mailbox.put_back(_config.REVIEW_DIR, name)
                    _common.log("рев'ю:", "%s: розмова зникла, файл лишився на місці: %s"
                        % (str(cid)[:8], str(move_err)[:100]))
                continue
            _mailbox.put_back(_config.REVIEW_DIR, name)
            _common.log("рев'ю:", "%s не застосувалось: %s" % (name, str(e)[:120]))
            continue
        _mailbox.finish(_config.REVIEW_DIR, name)
    return done


# The phrase named in the design (rig-bridge-writeup-2026-09-28) for the one thing that still refuses
# a merge on the owner's account: a file both the branch and the owner's own uncommitted work touch.
# Shared between the advisory pre-check below and git_finish_branch()'s own live refusal (git's real
# `merge --ff-only` message), so the card always says the same sentence for the same fact.
OWNER_OVERLAP_PREFIX = "злиття торкається файлів, які ти змінив і не закомітив"


def merge_ask_key(cid, projects, branch):
    """What exactly we asked about: the branch's head plus the state of the gate.

    `merge_asked` only answered "have we already pulled at the person", so a branch that became mergeable **after**
    a refusal was left with no live question — which is exactly what happened with vicus: the run green, the review
    approving, and nothing to press.
    """
    head = ""
    for project in (projects or []):
        seen = _passfacts.cached_head(project, branch)     # read once for the whole auto-merge pass
        if seen is not None:
            head += seen
            continue
        try:
            out = _canvas.oh_post("/bash/execute_bash_command",
                          {"command": "git -C %s/%s rev-parse --short %s 2>/dev/null"
                                      % (_config.CANVAS_PROJECT_ROOT, project, branch), "timeout": 60}) or {}
            head += str(out.get("stdout") or "").strip()
        except Exception:                                        # noqa: BLE001
            pass
    allowed, why = _policy.merge_allowed(cid)
    _closed_why[str(cid)] = "" if allowed else str(why or "")        # the pass reads the reason of a closed gate from here: one `merge_allowed` per row, not two
    return "%s:%s" % (head or "?", "ok" if allowed else "no")


def automerge_why_not(projects, task=None):
    """Why the rig does not merge a room on `projects` by itself, as the owner reads it, or "" when it does: the projects' level is not `auto-merge`
    (`records.project_policy`, the reader the auto-merge pass uses) or a pause or hold stops the automatic merge (`projectmode.merge_hold`, the same).
    2026-10-26: c843943a's merge card said the gate was open and nothing more; its project's level was `auto-review` and the owner waited for auto-merge."""
    projects = list(projects or [])
    level = _records.project_policy(projects)
    if level != _projectmode.AUTOMERGE:
        return _i18n.t("automerge.ask.level", project=", ".join(projects) or "?", level=level)
    held = _projectmode.merge_hold(_config.SNAP_DIR, projects, task or None)
    if held:
        return _i18n.t("automerge.ask.held", project=", ".join(projects), why=_holds.sentence(held))
    return ""


def ask_merge(cid, projects, branch, title):
    """Ask about merging into master. Buttons, because this is a decision about master, not about an agent's step. None for an attempt another one
    replaced (`places.superseded_why`): its branch is kept, nobody is asked to merge it (9ac107fb got a merge card 8 days after it was replaced)."""
    over = _places.superseded_why(_records.recall_goal(cid) or {})
    if over:
        _common.log("merge:", "%s: no merge card - %s" % (str(cid)[:8], over))
        return None
    # A room whose own outcome is blocked/partial/wrong-task did not close the plan (merge gate, same rule).
    try:
        goal = _records.recall_goal(cid) or {}
        head = _git.row_head(cid, goal)
        not_closed = _policy.room_outcome_blocks(goal, head, read_only=True) if _readonly.read_only_task_kind(cid, goal) else _policy.room_outcome_blocks(goal, head)      # a report-only room is judged by its report
    except Exception:                                         # noqa: BLE001
        not_closed = ""
    parts = [
        ("Задача НЕ закрила план (%s): **%s**" % (not_closed, (title or "без назви")[:90])) if not_closed
        else "Задача закрила план: **%s**" % (title or "без назви")[:90],
        "",
        ("Гілка `%s` не готова до злиття. Що в ній:" if not_closed else "Гілка `%s` готова. Що в ній:") % branch,
        _git.branch_summary(projects, branch, cid),
    ]
    # The signs are in the same message where the decision is taken: otherwise they remain something that can be
    # found instead of something that is seen.
    try:
        marks = _static.diff_smells(projects, branch)
    except Exception as e:                                        # noqa: BLE001
        _common.log("ознаки:", str(e)[:100])
        marks = []
    # Empty is an answer too: otherwise "there is nothing to look at" never displaces "there is something to look
    # at", and the button lives on after its reason is gone.
    try:
        row = _records.recall_goal(cid) or {}
        row["merge_smells"] = list(marks[:6])
        row["merge_asked_at"] = time.time()          # `maybe_reraise_merge_card` counts the owner's silence from here
        _records.save_goal(cid, row)
    except Exception:                                        # noqa: BLE001
        pass
    if marks:
        parts.append("")
        parts.append("Варто глянути:")
        for mark in marks[:6]:
            parts.append("• %s" % mark)

    # An approval with minor items is not the same as an approval without them: the remarks travel into the
    # question rather than staying in memory. And they have an answer of their own, so that "take a look" does
    # not mean "either merge or nothing".
    minors = []
    try:
        minors = _revfixround.review_minors(cid)
    except Exception as e:                                        # noqa: BLE001
        _common.log("рев'ю:", str(e)[:100])
    if minors:
        parts.append("")
        parts.append("Рев'ю прийняло, але зауважило:")
        for line in minors:
            parts.append("• %s" % line)
    parts.append("")
    # a-room-is-cut-from-the-working-branch: the card names the branch it would merge into.
    into = "/".join(sorted(set(n for n in (_git.base_branch_name(p) for p in (projects or [])) if n))) or "master"
    # a-room-ends-with-a-card-the-owner-can-open: the gate's answer on the card, not only behind the button.
    try:
        allowed, why = _policy.merge_allowed(cid)
        parts.append("Ворота злиття: %s - %s" % ("відкриті" if allowed else "зачинені", why))
        manual = automerge_why_not(projects, (_records.recall_goal(cid) or {}).get("task")) if allowed else ""
        if manual:                                               # an open gate the rig will not merge by itself: say why it is the owner's
            parts.append(manual)
    except Exception as e:                                       # noqa: BLE001
        _common.log("картка:", "ворота не порахував: %s" % str(e)[:80])
    parts.append("Злити в %s і видалити гілку?" % into)
    text = _common.NL.join(parts)
    # Into the task's own topic: a decision about its branch is read where it is visible what it did.
    # The numbers in the message cannot be answered honestly, and the diff is one touch away from here.
    # As above: no review page, no review button, and the rest of the keyboard still goes out.
    keyboard = []
    if _config.REVIEW_URL:
        keyboard.append([{"text": "переглянути зміни",
                          "url": "%s/?cid=%s" % (_config.REVIEW_URL.rstrip("/"), cid[:8])}])
    keyboard += [
        # rig-canvas-25: an independent review subagent, on demand - a separate conversation
        # (start_reviewer, the same function the merge button's own review-missing fallback
        # already calls), not the one that did the work, reading this branch's real diff.
        [{"text": "незалежний рев'ювер", "callback_data": "revsub:" + cid[:8]}],
        [{"text": "злити в %s" % into, "callback_data": "mrg:" + cid[:8]},
         {"text": "лишити гілку", "callback_data": "nomrg:" + cid[:8]}],
    ]
    # A third answer is needed when there is something to look at — no matter where from: the review's minor items
    # or the signs in the diff. An approving review often writes no minor items at all (sometimes exactly
    # "VERDICT: accept"), and the signs are there anyway — and without the button it came out as "merge or nothing".
    if minors or marks:
        label = "спершу дрібниці" if minors else "розібратись із цим"
        # Directly under the review button, or first when there is none - the index is relative to
        # whether that button was added at all, not the constant 1 it used to be.
        keyboard.insert(1 if _config.REVIEW_URL else 0,
                        [{"text": label, "callback_data": "rvmin:" + cid[:8]}])
    return _cards.send_card(cid, "merge", text, {"inline_keyboard": keyboard}, projects)


RERAISE_MERGE_AFTER_S = _waits.RERAISE_MERGE_AFTER_S


def maybe_reraise_merge_card(cid):
    """Put the merge card of a green, review-approved, unmerged branch in front of the owner ONCE more, when the owner has not
    answered it for `RERAISE_MERGE_AFTER_S`. rig-autodispatch holds such a task (`rigcore.common.parked.ready_unmerged`: no further
    attempt), so the card is the only way left to move it - and it was asked once, long ago, in a topic nobody was reading
    (poster-gen-01: 6 attempts, foundation-test-12: 4, e2e-60: 3 more after 2 approved ones). Once per branch (`merge_reraised`)."""
    row = _records.recall_goal(cid) or {}
    branch = row.get("branch")
    if (not branch or _mergetruth.is_merged(row) or row.get("parked") or row.get("review_of") or _places.superseded_why(row)
            or row.get("handed_over") or row.get("task_parked")
            or row.get("merge_reraised") == branch or not row.get("merge_asked") or not _parked.waits_for_merge(row)):
        return False
    if time.time() - float(row.get("merge_asked_at") or 0) < RERAISE_MERGE_AFTER_S:
        return False                                              # a card with no stamp is from before this rule: old enough
    projects = _records.row_projects(row)
    if not projects or _policy.publish_merge_gate(cid) is not True:          # the gate is asked afresh: a card for a branch it refuses is noise
        return False
    row = _records.recall_goal(cid) or row
    row["merge_reraised"] = branch
    _records.save_goal(cid, row)
    ask_merge(cid, projects, branch, row.get("title") or row.get("objective") or "задача")
    _common.log("злиття:", "%s: картку про гілку %s піднято ще раз - власник мовчить, задача чекає на нього" % (cid[:8], branch))
    return True


def maybe_offer_merge(key, cid, chat_id, thread):
    """Ask about merging once the plan is closed - but only when there is something real to merge.

    `maybe_redrive_goal` answers "plan_closed" for exactly one reason: the plan has no open `- [ ]` items
    left. That used to be where nothing happened at all - `ask_merge` sat in this file with zero callers
    (confirmed by grep across the whole file, and by `git log -p --all -S "ask_merge("`, which shows one
    commit ever touching it: the one that introduced it). Wiring the two together unconditionally would
    have been wrong on its own terms: `rig-canvas-19` measured that every one of that night's seven canvas
    rooms showed `ahead: 0` - no real, isolated worktree ever got created for them, so a room's edits, if
    any, landed in the shared checkout instead of its own branch - and a "merge?" card over an empty branch
    teaches a person that the button is decoration.

    So the branch is checked here, with `branch_is_empty` (already in the file, next to `branch_summary` -
    the same `rev-list --count master..<branch>` accounting `branch_summary`'s own commit line already
    uses), not with the panel's `dirty`/`merged_into_base`, which `rig-canvas-19` found are computed
    against the *shared* checkout project-wide and are not a trustworthy signal for one specific room.

    Fires once per branch head - `merge_ask_key` (also already in the file, also with zero callers before
    this), which folds in the branch's own commit hash and `merge_allowed`'s gate state, so a branch that
    changes (a new commit, review flips) gets asked about again on its own, without a poll-interval timer.
    The "nothing to merge yet" notice keeps its own key (`nomerge_told_key`) apart from
    `merge_asked`/`merge_asked_key`: `waits_for_person` already reads `row["merge_asked"]` to mean "the
    real card is up, a person owes a decision", and folding the empty-branch notice into that field would
    make every such room look like it were waiting on a person who in fact has nothing to press.
    """
    row = _records.recall_goal(cid) or {}
    if not row:
        return False
    branch = row.get("branch")
    if not branch:
        # No task branch at all (a bridge-created room that never got one, or a review conversation
        # itself, which carries `review_of` rather than a branch of its own) - nothing to ask about.
        return False
    projects = _records.row_projects(row)
    if not projects:
        return False
    empty = _git.branch_is_empty(cid, projects, branch, fresh=True)
    if empty is None:
        # Could not read the branch's own state this cycle (a bash call failed) - try again next poll
        # rather than guess, in either direction.
        _common.log("злиття:", "%s: не порахував стан гілки %s - питання відкладаю" % (str(cid)[:8], branch))
        return False
    ask_key = merge_ask_key(cid, projects, branch)
    # rig-panel-34 (c): the other place this rig already weighs a room's finished-and-reviewed state.
    # `merge_ask_key` has just asked `merge_allowed` the same question for its own key, so this costs
    # the record a write and nothing else, and it keeps a bridge-dispatched room's gate published too.
    _policy.publish_merge_gate(cid)
    title = row.get("title") or row.get("objective") or "задача"
    if empty:
        if row.get("nomerge_told_key") == ask_key:
            return False
        row["nomerge_told_key"] = ask_key
        _records.save_goal(cid, row)
        _notify.say2(chat_id, thread,
             "План закрито, але в гілці `%s` немає жодного справжнього коміту - зливати нічого. Це "
             "очікувано зараз: ізоляція дерева (worktree) для кімнат ще не полагоджена (rig-canvas-19), "
             "тож роботі й справді нема куди лягти окремо від спільного дерева." % branch)
        return True
    if row.get("merge_asked_key") == ask_key:
        return False
    # Set before sending, same order as `fatal_told` above: a send that raises after this must not repeat
    # forever, and the goal row is the durable copy of "already asked", not the in-memory poll state.
    row["merge_asked"] = True
    row["merge_asked_key"] = ask_key
    _records.save_goal(cid, row)
    ask_merge(cid, projects, branch, title)
    return True


__all__ = ['MERGEABLE_SINCE', 'MERGEABLE_TOLD', 'automerge_unacted_notice', 'AUTOMERGE_PASS_BUDGET', 'CARD_ACTIONS', 'CARD_KEEP', 'OWNER_OVERLAP_PREFIX', 'RERAISE_MERGE_AFTER_S', '_REVIEW_WAIT', '_auto_merge_pass', '_automerge_cursor', '_automerge_breaker_hold', '_automerge_facts', '_automerge_hand_to_owner', '_automerge_needs_head', '_automerge_rows', '_automerge_run_due', 'ask_merge', 'automerge_why_not', 'auto_merge_pass', 'card_act', 'card_merge', 'maybe_offer_merge', 'maybe_reraise_merge_card', 'merge_ask_key', 'merge_unblock', 'take_reviews']
