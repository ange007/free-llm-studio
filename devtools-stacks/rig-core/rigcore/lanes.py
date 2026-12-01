"""`rigcore.lanes` - built by `rig/rigcore-move` (design section 4.1,
docs/research/2026-09-29-rig-core-module-design.md). Extend this docstring by hand with what
the module actually is; the tool only ever appends code below it."""
import json
import os
import re
import time
import io

from rigcore import common as _common
import rigcore.common.attempts as _attempts
import rigcore.common.clock as _clock
import rigcore.common.config as _config
import rigcore.common.editsig as _editsig
import rigcore.common.hooks as _hooks
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
import rigcore.common.laneroles as _laneroles
import rigcore.common.parked as _parked
import rigcore.common.state as _state
from rigcore import admission as _admission
from rigcore import dispatch as _dispatch
from rigcore import gateway as _gateway
from rigcore import mechtrail as _mech
from rigcore import notify as _notify
from rigcore import records as _records
from rigcore import room as _room


def next_rung(current, rows=None):
    """The next lane up from `current`, for when a loop looks like a model problem: the one escalation ladder (own lane, `strong` -
    `rigcore.common.ladder.next_lane`), skipping a rung the gateway does not list or cannot pay for. None at the top."""
    rows = rows if rows is not None else _gateway.litellm_tiers()
    target = _ladder.next_lane(current, strong_rung(rows))
    if not target or target not in usable_worker_lanes(rows, [target]):
        return None
    return target


_BUDGET_LAST = 0.0
# litellm-usage-push runs every 15 minutes; 35 gives it more than two misses before this says so.
USAGE_STALE_AFTER = 35 * 60


def budget_state():
    """[(alias, model, spent, cap)] for deployments that have a daily allowance."""
    tiers = [r for r in _gateway.litellm_tiers() if r.get("budget")]
    if not tiers:
        return []
    try:
        with io.open(_config.USAGE_JSON, encoding="utf-8") as fh:
            snap = json.load(fh)
        age_s = time.time() - os.path.getmtime(_config.USAGE_JSON)
    except (OSError, ValueError) as e:
        # Loud on purpose: a file we cannot read is "no data", not "nothing to warn about" - the old
        # bug was exactly this distinction getting lost in a value that looked like a clean zero.
        _common.log("budget: usage.json unreadable, treating as no data (not as zero spend):", str(e)[:140])
        return []
    if age_s > USAGE_STALE_AFTER:
        _common.log("budget: usage.json is %.0f min old (litellm-usage-push runs every 15) - reading it anyway"
            % (age_s / 60.0))
    rows = (snap.get("day") or {}).get("rows")
    if not isinstance(rows, list):
        _common.log("budget: usage.json day.rows is %r, not a list - treating as no data, not as zero spend"
            % type(rows).__name__)
        return []
    spent = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        alias = row.get("alias")
        if not alias:
            continue
        spent[alias] = spent.get(alias, 0.0) + float(row.get("spend") or 0)
    out = []
    for t in tiers:
        alias = t.get("alias")
        model = (t.get("model") or "").split("/", 1)[-1]
        out.append((alias, model, spent.get(alias, 0.0), float(t["budget"])))
    return out


def budget_watch():
    """Say once a day, per model, when a paid allowance is nearly gone."""
    global _BUDGET_LAST
    if time.time() - _BUDGET_LAST < _config.BUDGET_CHECK_SECONDS:
        return
    _BUDGET_LAST = time.time()
    today = _clock.owner_day()
    with _state.LOCK:
        warned = dict(_state.STATE.get("budget_warned") or {})
    changed = False
    state = budget_state()
    # The proof this ran and read real numbers, not the old silent-zero: every check leaves one line
    # here, whether or not anything crossed the threshold.
    _common.log("budget watch: %d capped tier(s) - %s"
        % (len(state),
           ", ".join("%s %.0f%%" % (a, (u / c * 100) if c else 0.0) for a, _, u, c in state) or "none"))
    for alias, model, used, cap in state:
        if not cap or used < cap * _config.BUDGET_WARN_AT:
            continue
        if warned.get(alias) == today:
            continue
        share = used / cap
        _notify.say_all(_i18n.t("lanes.budget_warn", alias=alias, model=model, pct="%.0f" % (share * 100),
                                used="%.3f" % used, cap="%.2f" % cap))
        warned[alias] = today
        changed = True
    if changed:
        with _state.LOCK:
            _state.STATE["budget_warned"] = warned
            _state.save_state(_state.STATE)


def tier_chain(alias):
    """The chain of the same tier by alias names: code, code-fb1, code-fb2 and so on."""
    base = alias.split("-fb")[0] if "-fb" in alias else alias
    tails = []
    for row in _gateway.litellm_tiers():
        name = str(row.get("alias") or "")
        if not name.startswith(base + "-fb"):
            continue
        suffix = name.split("-fb")[-1]
        if suffix.isdigit():
            tails.append((int(suffix), name))
    return [base] + [name for _n, name in sorted(tails)]


# The lanes an agent can work in (`laneroles.lanes("peer")`, the one reader of lane roles). Each is a *group* with its own chain of deployments
# across different providers, which is why a room belongs on one of these and never on a link inside one.
PEER_LANES = _laneroles.FALLBACK["peer"]


def next_tier_link(cid):
    """The next lane to try: a peer group, never a link inside this room's own chain.

    Pinning a room to `reasoning-fb1` takes it out of the gateway's chain - that alias holds a single
    deployment and has no fallbacks - so one 180-second cooldown became "No deployments available" and the
    room retried it for an hour while `reasoning` answered in four seconds. Measured on kontrl-tariff-34,
    2,818 events and nothing done.

    Going sideways keeps the router's own chain underneath us: whichever lane we land on still has its
    three or four deployments on different providers.
    """
    alias = str(_room.conversation_model(cid) or "").split("/")[-1]
    if not alias:
        return None
    base = re.sub(r"-fb\d+$", "", alias)
    # A room already pinned to a fallback goes back to its own lane first - that alone is the cure.
    if base != alias:
        return base
    # A ladder lane (`strong`, `last-chance`, ...) is no peer, but its quota ends a room like any other: measured 2026-10-11,
    # room daa18ab8 on `strong` ended `error` on a spent-quota 429 while the bridge logged "chain ended, nowhere to go" 75 times
    # in 14 h, because this returned None for it. Such a room moves to the first usable peer instead of stopping.
    order = [lane for lane in _laneroles.lanes("peer") if lane != base]
    usable = {str(row.get("alias") or "") for row in _gateway.litellm_tiers()
              if str(row.get("state") or "ok").lower() in ("ok", "slow", "")}
    for lane in order:
        if not usable or lane in usable:
            return lane
    return order[0] if order else None


def recovery_budget(key, cid):
    """How many switches have already been made for this assignment. A new commission returns the full limit."""
    try:
        stamp = _room.last_user_stamp(cid) or ""
    except Exception:                                        # noqa: BLE001
        stamp = ""
    row = _records._stage(key).get("recovery") or ""
    seen, used = (row.split("|") + ["0"])[:2] if row else ("", "0")
    if seen != stamp:
        return stamp, 0
    try:
        return stamp, int(used or 0)
    except ValueError:
        return stamp, 0


# Gentle at first - a reload applied at once is the common case - then flat, so an hour of waiting
# costs about a dozen calls rather than a hundred.
LANE_WAIT_STEPS = (30.0, 60.0, 120.0, 240.0, 480.0)


def lane_of_error(detail, cid=None):
    """The alias the router refused. The message names it; the conversation is the fallback."""
    found = re.search(r"model=([A-Za-z0-9._/-]+)", str(detail or ""))
    if found:
        return found.group(1).rstrip(".,").split("/")[-1]
    if cid is None:
        return ""
    try:
        return str(_room.conversation_model(cid) or "").split("/")[-1]
    except Exception:                                            # noqa: BLE001
        return ""


def lane_now(cid, fallback=""):
    """The lane the room is pinned to *now*, so a cure applied by hand is noticed as well.

    The alias in the error text is the one that was refused; the room may since have been moved onto
    another lane by an operator's `/tier` or by the ladder. Waiting on the refused name alone would
    ignore that and keep the room parked on a name that is never coming back.
    """
    try:
        got = str(_room.conversation_model(cid) or "").split("/")[-1]
    except Exception:                                            # noqa: BLE001
        got = ""
    return got or fallback


def _lane_wait(cid):
    return dict((_state.STATE.get("lane_wait") or {}).get(str(cid)) or {})


def _save_lane_wait(cid, row):
    with _state.LOCK:
        _state.STATE.setdefault("lane_wait", {})[str(cid)] = row
        _state.save_state(_state.STATE)


def _clear_lane_wait(cid):
    """Forget the wait. Called on progress too, so a room that recovers starts a fresh hour later."""
    with _state.LOCK:
        if (_state.STATE.get("lane_wait") or {}).pop(str(cid), None) is not None:
            _state.save_state(_state.STATE)
            return True
    return False


# rig-bridge-2026-09-27-a-lane-wait-outlives-its-own-hour: `wait_for_lane()` only re-checks its own
# `LANE_WAIT_MAX` bound when something asks about the room again - a poll cycle over its binding, a
# webhook, `stall_watch()`'s walk of `all_conversations()`. A room that leaves every one of those lists
# (deleted from the canvas outright, or never carrying a goal record for `sweep_gone_records()` to
# retire) is simply never asked about again, and its `lane_wait` row then sits past the hour it
# promises forever - not a longer cooldown, no cooldown at all, because nothing is left to apply the
# one that already exists.
#
# Measured live 2026-09-27: one conversation (its room id is private, so it lives in the rig's own
# task file rather than here) - `GET
# /conversations/<cid>` answers 404, no goal record of any kind exists for it (so
# `sweep_gone_records()` never had anything to retire) - still carried a `lane_wait` row with
# `since` 2026-09-22 11:54:16 UTC, five days past `LANE_WAIT_MAX` (3600 s). `wait_for_lane()` was
# simply never called again for that cid once it dropped out of the lists that drive it.
#
# So this applies the identical, already-agreed bound to every recorded wait directly, rather than only
# to the ones something else still happens to be polling - the same idea `sweep_gone_records()` applies
# to goal records, at the one other place a room's bookkeeping can otherwise outlive the room itself.
def reap_stale_lane_waits():
    """Clear a `lane_wait` row whose own `LANE_WAIT_MAX` has elapsed, whether or not anything else is
    still asking about that room. Returns how many were cleared."""
    now = time.time()
    dropped = []
    for cid, row in list((_state.STATE.get("lane_wait") or {}).items()):
        since = row.get("since") if isinstance(row, dict) else None
        try:
            since = float(since)
        except (TypeError, ValueError):
            since = now                          # an unreadable timestamp is not a reason to wait forever
        if now - since > _config.LANE_WAIT_MAX:
            dropped.append(cid)
    for cid in dropped:
        _clear_lane_wait(cid)
    if dropped:
        _common.log("lane wait:", "%d entries waited longer than their own hour (%d min) and were removed: %s"
            % (len(dropped), int(_config.LANE_WAIT_MAX // 60), ", ".join(str(c)[:8] for c in dropped)))
    return len(dropped)


def _lane_backoff(tries):
    step = LANE_WAIT_STEPS[tries] if tries < len(LANE_WAIT_STEPS) else _config.LANE_WAIT_CAP
    return min(float(step), _config.LANE_WAIT_CAP)


def wait_for_lane(key, cid, chat_id, thread, detail):
    """Hold the room open while its lane is missing, and resume it when the lane comes back.

    Returns True while the room is still being waited for - which is what keeps `report_finished`
    from announcing a death - and False once the bound is spent, so the ordinary failure notice
    takes over. The bookkeeping lives in `STATE` rather than in a module global on purpose: a wait
    that a bridge restart forgets would hand the room straight to the failure notice it was meant to
    prevent, and this bridge is restarted often.
    """
    now = time.time()
    row = _lane_wait(cid)
    alias = str(row.get("alias") or "") or lane_of_error(detail, cid)
    if not row:
        row = {"since": now, "tries": 0, "next": now + _lane_backoff(0), "alias": alias,
               "resumes": 0}
        _save_lane_wait(cid, row)
        _common.log("lane wait:", "%s: lane %s is missing from the router - waiting up to %d min"
            % (str(cid)[:8], alias or "?", int(_config.LANE_WAIT_MAX // 60)))
        _notify.say2(chat_id, thread, _i18n.tr("lane_wait_started", alias or "?", cid[:8],
                                 int(_config.LANE_WAIT_MAX // 60)))
        return True

    waited = now - float(row.get("since") or now)
    if waited > _config.LANE_WAIT_MAX:
        _clear_lane_wait(cid)
        _common.log("lane wait:", "%s: lane %s did not come back in %d min - handing over to the ordinary failure report"
            % (str(cid)[:8], alias or "?", int(waited // 60)))
        _notify.say2(chat_id, thread, _i18n.tr("lane_wait_gave_up", alias or "?", int(waited // 60),
                                 int(row.get("resumes") or 0)))
        return False
    if now < float(row.get("next") or 0):
        return True                                  # still inside this step of the backoff

    row["tries"] = int(row.get("tries") or 0) + 1
    row["next"] = now + _lane_backoff(row["tries"])
    alias = lane_now(cid, alias)
    row["alias"] = alias
    live = _gateway.lane_in_router(alias)
    if live is False:
        _save_lane_wait(cid, row)
        _common.log("lane wait:", "%s: %s is still not in the router (%d min)"
            % (str(cid)[:8], alias or "?", int(waited // 60)))
        return True
    # Back, or unknowable - either way the room is worth one call rather than another silent minute.
    try:
        _room.resume_or_push(cid)
    except Exception as e:                                       # noqa: BLE001
        _save_lane_wait(cid, row)
        _common.log("lane wait:", "%s: could not continue: %s" % (str(cid)[:8], str(e)[:100]))
        return True
    row["resumes"] = int(row.get("resumes") or 0) + 1
    _save_lane_wait(cid, row)
    _common.log("lane wait:", "%s: %s is back in the router (%s) - continuing, attempt %d"
        % (str(cid)[:8], alias or "?", "confirmed" if live else "not checked",
           row["resumes"]))
    _notify.say2(chat_id, thread, _i18n.tr("lane_wait_resumed", alias or "?", int(waited // 60),
                             int(row["resumes"])))
    return True


def switch_and_verify(cid, name, tries=2, rung="", key=None):
    """`switch_profile` (switch_llm), read back - not trusted on its status code alone.

    rig-canvas-2026-09-22-switch-llm-answers-200-and-does-nothing: measured three times on three
    disposable rooms, `POST .../switch_llm` answers 200 on a room in `error` and the model is
    unchanged afterwards. A caller that trusted the status code (this quota branch, below) reported a
    successful re-lane, resumed the room on the same exhausted lane, and spent one of `RECOVERY_LIMIT`
    attempts doing it - so a quota event could burn the whole recovery budget against a lane that was
    never changed, then die with a message saying it had been moved. Only `error` was measured; a
    room in `running`/`paused`/`idle` may take the switch cleanly - this verifies every time regardless,
    which costs one extra read and is correct in both cases.

    Returns True only once `conversation_model(cid)` actually reports the new name - one retry, since
    the failure mode measured was inside `error`, not a network blip.
    """
    for attempt in range(tries):
        try:
            # `rung` and `key` are only passed when there is one: `rung` names the ladder step on the spend row of the
            # pay-as-you-go lane, `key` is the shared gateway key of a caller (the panel) whose own configuration has none; every
            # other switch keeps the two-argument call it always had.
            extra = dict(({"rung": rung} if rung else {}), **({"key": key} if key else {}))
            _dispatch.switch_profile(cid, name, **extra)
        except Exception as e:                                    # noqa: BLE001
            _common.log("switch:", "%s -> %s did not answer: %s" % (cid[:8], name, str(e)[:100]))
            return False
        if str(_room.conversation_model(cid) or "").split("/")[-1] == name:
            return True
        _common.log("switch:", "%s -> %s did not stick (attempt %d/%d)" % (cid[:8], name, attempt + 1, tries))
    return False


def record_switch(cid, was, to, why, kind, row=None):
    """Append a forced switch to the goal record's `model_switches` (last 10 - and every last-chance entry, `cap_switches`), the same list the ladder writes."""
    row = row if row is not None else (_records.recall_goal(cid) or {})
    switches = list(row.get("model_switches") or [])
    switches.append({"at": time.time(), "kind": kind, "from": was, "to": to, "why": why,
                     "model_after": str(_room.conversation_model(cid) or "")})
    _save_rotation(cid, row, model_switches=cap_switches(switches))


def note_last_chance_attempt(cid, was, why):
    """Write the move of room `cid` onto the last-chance lane to its `model_switches` BEFORE the switch is made (as failed), exactly as `rotate_worker` does: the call
    may land on the gateway and a switch that fails or dies half-way must stay in the record - the budget's ledger finds the rooms that spent on the shared rung
    key by these entries (`budget._rung_rooms`). A heir the handover puts on the last-chance rung (`ceiling` heir) gets its entry here. `confirm_last_chance_attempt`
    settles it once the switch stuck."""
    row = _records.recall_goal(cid) or {}
    switches = list(row.get("model_switches") or [])
    switches.append({"at": time.time(), "from": was, "to": _ladder.LAST_CHANCE_LANE, "model_after": "", "why": why, "failed": True})
    _save_rotation(cid, row, model_switches=cap_switches(switches))


def confirm_last_chance_attempt(cid):
    """The entry `note_last_chance_attempt` wrote is confirmed in place (no longer `failed`, `model_after` read back) once the switch stuck."""
    row = _records.recall_goal(cid) or {}
    switches = list(row.get("model_switches") or [])
    for entry in reversed(switches):
        if _to_last_chance(entry) and entry.get("failed") and not entry.get("model_after"):
            entry.pop("failed", None)
            entry["model_after"] = str(_room.conversation_model(cid) or "")
            _save_rotation(cid, row, model_switches=cap_switches(switches))
            return


def _to_last_chance(switch):
    return isinstance(switch, dict) and _ladder.base_lane(switch.get("to")) == _ladder.LAST_CHANCE_LANE


def cap_switches(switches, keep=10, keep_rung=None):
    """`switches` cut to the last `keep` entries, except that - with a run budget configured (`keep_rung`; None asks `admission.budget_configured`) - every move
    onto the last-chance lane stays (failed ones too): the budget's ledger finds the rooms that spent on the shared last-chance key by them (`budget._rung_rooms`),
    and a long ladder history must not push the entry out. With no budget the record is cut as it always was (I10: `attempts.lanes_run` reads the same list)."""
    switches = list(switches or [])
    first_kept = max(0, len(switches) - keep)
    if keep_rung is None:
        keep_rung = _admission.budget_configured()
    return [s for i, s in enumerate(switches) if i >= first_kept or (keep_rung and _to_last_chance(s))]


def paid_switch_hold(cid, name, rows=None):
    """The run budget's word on moving room `cid` onto lane `name` (the same `budget.admit_run` every other room-opening path asks, via
    `admission.room_budget_hold`): a sentence when the move must not be made now, else "". A lane the gateway lists as free in EVERY deployment
    (`ladder.lane_is_free`) needs no check; any other - the last-chance rung, or a `code`/`strong` lane with a paid tail deployment, a sideways peer, a gateway
    that cannot be read - is a PAID rung: over the ceiling the run is parked, and a spend that cannot be read holds the move (money that cannot be read is not a
    yes). The room's task and project are read the one way (`admission.room_task_subject`: its record, the rooms it continues, its canvas tags - a
    panel-dispatched room has no record file): a room KNOWN to have no task is no run's money; one whose task or project cannot be told is held. No budget
    configured: "" (I10)."""
    try:
        if _admission.budget_surely_off():
            return ""                                             # I10 where it is known here: nothing is read, nothing held
        rows = rows if rows is not None else _gateway.litellm_tiers(max_age=60.0)
        if _ladder.lane_is_free(rows, name):
            return ""
        return _admission.room_budget_hold(cid, lane=str(name or ""))
    except Exception as error:                                    # noqa: BLE001 - the budget is evidence, not the door; but a paid move is not made blind
        return _admission.unjudged_hold(error, paid=True)


def switch_for_outage(cid, name, why):
    """Move a room off a lane that is down (quota, refusals) onto `name`: switched and read back, recorded in
    `model_switches` (kind "outage"), and the round restarted in a fresh room through the s4 clean-round hook,
    so the new model starts from the handover note and not from another model's transcript. Returns
    `(took, heir)`: `took` False when the switch did not stick (nothing is recorded); `heir` the new room's id,
    or None when the room stays where it is - the caller then resumes it, as before."""
    was = _ladder.base_lane(_room.conversation_model(cid)) or "?"
    held = paid_switch_hold(cid, name)
    if held:                                                      # a sideways move onto a lane with a paid tail spends the run's money: the budget decides first
        _common.log("switch:", "%s: not moved to %s - %s" % (str(cid)[:8], name, held))
        return False, None
    if not switch_and_verify(cid, name):
        return False, None
    try:
        record_switch(cid, was, name, why, "outage")
    except Exception as e:                                        # noqa: BLE001 - the record never blocks the move
        _common.log("switch:", "%s: the switch was not recorded: %s" % (str(cid)[:8], str(e)[:80]))
    return True, _hooks.request_clean_round(cid, "", True, name)


def strong_rung(rows):
    """The lane that fills the `strong` rung: `strong` when the gateway lists it, else the old escalation
    lane `reasoning`, so a bridge installed before the gateway changes exactly as it did (and a gateway
    that cannot be read is not mistaken for one without `strong`)."""
    if not rows:
        return _ladder.LEGACY_STRONG
    return _ladder.STRONG_LANE if any(str(r.get("alias") or "") == _ladder.STRONG_LANE
                                      for r in rows) else _ladder.LEGACY_STRONG


def usable_worker_lanes(rows, ladder):
    """The ladder lanes a round may be moved onto now: listed on the gateway (a paid one only with a real
    budget, the rule `escalation_lane` already had). A gateway that cannot be read makes only the strong rung
    usable - the paid reserve is never assumed."""
    by_alias = {str(r.get("alias") or ""): r for r in (rows or [])}
    out = set()
    for lane in ladder:
        row = by_alias.get(lane)
        if row is None:
            if not rows and lane in (_ladder.STRONG_LANE, _ladder.LEGACY_STRONG):
                out.add(lane)
            continue
        if str(row.get("state") or "ok").lower() not in ("ok", "slow", ""):
            continue
        if row.get("costs") and row.get("budget") is not None and float(row.get("budget") or 0) <= 0:
            continue
        out.add(lane)
    return out


def last_chance_money(rows):
    """`(ok, why)`: whether the stage's one money attempt may be made TODAY, by the rules that already exist.

    The lane must be listed and in a working state, and the daily USD ceiling of its deployments (`budget_state`: what the gateway spent
    today against each deployment's `max_budget`) must not be spent. The rung key's own daily cap (`usd_day`, `last-chance-key`) and the paid
    purse's daily ration and pacing (`quota_gate`) are the gateway's, enforced on every call: when they refuse, the switch onto the lane does
    not take (`rotate_worker` parks the stage then). Never raises: money that cannot be read is not a yes."""
    mine = [r for r in rows or [] if _ladder.base_lane(r.get("alias")) == _ladder.LAST_CHANCE_LANE]
    if not mine:
        return False, "the last-chance lane is not on the gateway"
    live = [r for r in mine if str(r.get("state") or "ok").lower() in ("ok", "slow", "")]
    if not live:
        return False, "the last-chance lane is not in a working state"
    try:
        spent = {alias: (used, cap) for alias, _model, used, cap in budget_state()}
    except Exception as e:                                        # noqa: BLE001
        return False, "today's spend could not be read (%s)" % str(e)[:60]
    capped = [r for r in live if r.get("budget") is not None]
    open_rows = [r for r in capped if float(r.get("budget") or 0) > spent.get(r.get("alias"), (0.0, 0))[0]]
    if capped and len(capped) == len(live) and not open_rows:      # every working deployment has a daily ceiling and every one is spent
        used = sum(spent.get(r.get("alias"), (0.0, 0))[0] for r in capped)
        return False, "the daily USD ceiling of the last-chance lane is spent (%.2f of %.2f)" % (used, sum(float(r.get("budget") or 0) for r in capped))
    return True, ""


def _save_rotation(cid, fallback, **fields):
    fresh = _records.recall_goal(cid) or fallback or {}
    fresh.update(fields)
    _records.save_goal(cid, fresh)
    return fresh


# ------------------------------------------------------------------------------------------- the owner's yes to a first-level stage's paid rung (2026-11-20)
#
# Under the one-cut bound (`ladder.CUT_DEPTH_MAX` 1) a first-level stage is past its last cut, so its ladder holds the one money rung a stage of a stage
# had. The owner decided that rung is taken only with their consent (`ladder.consent_needed`, setting `lifecycle.stage_paid_needs_consent`): the room's
# card asks (`cards.send_card`, kind `paid_consent`, buttons `paid_yes` / `paid_no` - `decide.card_act`, the panel and Telegram alike), the answer is kept
# on the goal record as `paid_consent`, and the ladder waits for it (`rotate_worker` answers `wait`, the sweep asks again). A no, no answer within
# `waits.PAID_CONSENT_WAIT_S`, or a card that cannot be sent parks the stage. A whole task and a stage of a stage keep their rule.
CONSENT_KEY = "paid_consent"           # goal record: `{asked_at, answer: yes|no|none, at, by, why}`
CONSENT_YES, CONSENT_NO = "yes", "no"


def paid_consent_answer(row):
    """The owner's answer on the room's paid-rung card: `yes`, `no` (a press, or `none` - no answer in time, or a card that could not be sent - read
    as no), "" while it is open or was never asked."""
    got = (row or {}).get(CONSENT_KEY) if isinstance((row or {}).get(CONSENT_KEY), dict) else {}
    answer = str(got.get("answer") or "")
    return CONSENT_YES if answer == CONSENT_YES else CONSENT_NO if answer in (CONSENT_NO, "none") else ""


def paid_consent_gate(cid, row, why, now=None):
    """`("wait", sentence)` while the owner's answer on the paid-rung card is open (the card sent now when it was not yet), else `("park", sentence)`: the
    owner said no, nobody answered within `waits.PAID_CONSENT_WAIT_S`, or the card could not be sent. Never `yes`: the caller asks only without one."""
    import rigcore.common.waits as _waits
    now = time.time() if now is None else float(now)
    asked = (row or {}).get(CONSENT_KEY) if isinstance((row or {}).get(CONSENT_KEY), dict) else {}
    if paid_consent_answer(row) == CONSENT_NO:
        return "park", _i18n.t("lanes.paid_consent_declined")
    if asked.get("asked_at"):
        if now - float(asked["asked_at"]) < _waits.PAID_CONSENT_WAIT_S:
            return "wait", _i18n.t("lanes.paid_consent_waiting")
        _records.update_goal(cid, lambda fresh: fresh.update({CONSENT_KEY: dict(fresh.get(CONSENT_KEY) or {}, answer="none", at=now)}) or fresh)
        _mech.fire(_mech.PAID_CONSENT_TIMEOUT, cid, "no answer in %d h: the stage is parked" % int(_waits.PAID_CONSENT_WAIT_S // 3600))
        return "park", _i18n.t("lanes.paid_consent_unanswered", hours=int(_waits.PAID_CONSENT_WAIT_S // 3600))
    text = _i18n.t("lanes.paid_consent_ask", task=str((row or {}).get("task") or "?"), why=why)
    keyboard = {"inline_keyboard": [[{"text": _i18n.t("lanes.paid_consent_btn_yes"), "callback_data": "paidok:" + str(cid)[:8]},
                                     {"text": _i18n.t("lanes.paid_consent_btn_no"), "callback_data": "paidno:" + str(cid)[:8]}]]}
    try:
        _hooks.request_card(cid, "paid_consent", text, keyboard, _records.row_projects(row or {}))       # the card layer sits above the ladder: through the hook
    except Exception as error:                                   # noqa: BLE001 - a question that cannot be asked is no consent
        _records.update_goal(cid, lambda fresh: fresh.update({CONSENT_KEY: {"answer": "none", "at": now, "why": "unsent: %s" % str(error)[:120]}}) or fresh)
        _mech.fire(_mech.PAID_CONSENT_UNSENT, cid, "the card could not be sent, the stage is parked: %s" % str(error)[:100])
        return "park", _i18n.t("lanes.paid_consent_unsent", error=str(error)[:120])
    _records.update_goal(cid, lambda fresh: fresh.update({CONSENT_KEY: {"asked_at": now, "why": str(why)[:200]}}) or fresh)
    _mech.fire(_mech.PAID_CONSENT_RAISED, cid, "task %s: %s" % ((row or {}).get("task") or "?", str(why)[:120]))
    _common.log("fixes:", "%s: the stage's paid rung waits for the owner's yes on its card" % str(cid)[:8])
    return "wait", _i18n.t("lanes.paid_consent_waiting")


def task_cut_depth(row):
    """`parked.stage_depth` of a room's task: the cuts above it on its task files' `parent:` chain, read where the tree is (this host has none:
    `hooks.task_file_read`). What the room's ladder (`ladder.money_rung`, `ladder.end_rung`) and its burned end (`handover._end_burned`) read."""
    project = str((_records.row_projects(row or {}) or [(row or {}).get("project") or ""])[0])
    return _parked.stage_depth(_config.CANVAS_PROJECT_ROOT, project, str((row or {}).get("task") or ""))


def rotate_worker(cid, row, rounds, tiers=None, record_only=False):
    """Decide the next attempt of a rejected task, switch the room to its lane, and record it. Returns `(status, lane)`.

    `record_only` decides and records the rung but never switches (the fix budget is spent: the ladder must still reach `split`/`park`).
    `wait` is the answer when the next rung's lane is not usable now and the room's own lane already failed the task: the round is not sent
    on the failed lane and no budget is spent; the hourly sweep asks again. `rounds` is the REVIEW fix rounds so far (`fixbudget.review_rounds`: a hygiene note or a regression reset is not the model failing);
    the room's first attempt was a failed round too, so `rounds + 1` rounds have been rejected. The rung is `ladder.next_step`'s call
    (own lane -> `strong` -> split -> park); a lane that failed the task once is never chosen again. Status: `stay` (already on it, or the
    rung's lane is not usable now), `switched` (confirmed by `switch_and_verify`), `switch_failed`, `split` (every lane rejected the task:
    it is cut into stages - `end_ladder`), `park` (the same for a stage of a stage, `ladder.end_rung`: the owner decides). Failures are credited to the lane the room
    was on, and land in the goal record as `model_ladder`, `model_failures`, `model_switches` and `ladder_state` (rung, lane, why).

    An heir decides on its OWN rejections: the rounds its predecessors' ladders already answered for (`ladder_history`) are not counted, its
    ladder starts on its own lane, and the failures it credits are its own. The history is read only to never take a lane again that already
    failed the task and never to take a rung served by a model that already failed it."""
    rows = tiers if tiers is not None else _gateway.litellm_tiers()
    # A lane the canvas will not name is still a room that has been rejected: it holds the "?" rung, so the first round
    # stays and the switch to the next rung is still tried (and verified).
    current = _ladder.base_lane(_room.conversation_model(cid)) or "?"
    strong = strong_rung(rows)
    # An heir counts its OWN rejections: its ladder, failures and credited rounds start empty and the predecessors' are `history`
    # (`ladder.split_record`). The history still speaks where a lane must not be taken again - a lane that failed the task, a model that
    # already failed it - but it never moves the rung.
    own_rec, history = _ladder.split_record(row)
    known = own_rec.get("model_ladder") if isinstance(own_rec.get("model_ladder"), dict) else {}
    own = str(known.get("own") or "")
    stage = _ladder.is_stage(row.get("task"))
    # the free strong-class lanes the gateway lists: a stage that starts on the strong rung gets one of them as its second free attempt (`build_ladder`)
    peers = [lane for lane in _ladder.STRONG_CLASS if _ladder.lane_is_free(rows, lane)]          # every deployment free: money is never a second free attempt
    depth = task_cut_depth(row)                          # the cuts above the task, from its files' `parent:` chain - never its id
    asks = _ladder.consent_needed(row.get("task"), depth)                   # a first-level stage's money rung is the owner's to allow (2026-11-20)
    consent = paid_consent_answer(row) != CONSENT_NO if asks else None    # while the question is open the rung stays planned; a no drops it
    money = _ladder.money_rung(row.get("task"), depth, consent)   # the money attempt only past the last cut (`ladder.money_rung`)
    if not own or current not in _ladder.build_ladder(own, strong, stage, peers, money):
        own = current
    ladder = _ladder.build_ladder(own, strong, stage, peers, money)
    # a review that raised an earlier round's finding again says this rung cannot fix it: each such round moves the ladder a rung (`common.ladder`)
    counted = _ladder.failed_with_repeats(int(rounds) + 1, row.get("repeat_escalations"))
    before = int(history.get("model_attributed") or 0)                  # rounds the predecessors' ladders already answered for
    failed = max(0, counted - before)
    own_failures, attributed = _ladder.credit_failures(own_rec.get("model_failures"), max(int(own_rec.get("model_attributed") or 0), before),
                                                       counted, current)
    failures = dict(own_failures)
    for lane, n in (history.get("model_failures") or {}).items():
        failures[lane] = failures.get(lane, 0) + int(n or 0)
    avoid = [f for f in history.get("model_failed_families") or [] if f]
    usable = usable_worker_lanes(rows, ladder) | {current}
    money_why = ""
    if _ladder.LAST_CHANCE_LANE in ladder and current != _ladder.LAST_CHANCE_LANE:
        money_ok, money_why = last_chance_money(rows)
        if not money_ok:
            usable.discard(_ladder.LAST_CHANCE_LANE)                # the money rules say no today: next_step parks the stage with the reason
    # which model mostly serves each lane (24 h, from the gateway's spend log; only a lane with enough calls and share counts): a rung served by the
    # model the room is failing on is not an escalation. The model the room failed on is the one that answered most of ITS calls when its own record
    # says (`served_models`); the lane's figure stands in for it only without that record.
    try:
        served = dict(_gateway.lane_served())
        if isinstance(row.get("served_models"), dict) and row["served_models"]:
            mine = _gateway.room_served_family(row["served_models"])
            if mine:
                served[current] = mine
            else:
                served.pop(current, None)                    # the room's calls name no single model: nothing to compare a rung with
    except Exception:                                        # noqa: BLE001 - no evidence = the ladder as before
        served = {}
    step = _ladder.next_step(ladder, failures, failed, usable, task=row.get("task"), money_why=money_why, served=served, current=current,
                             avoid=avoid, depth=depth, consent=consent)
    # what the ladder would have done on the lane names alone: the skip is recorded only when it changed the pick
    plain = _ladder.next_step(ladder, failures, failed, usable, task=row.get("task"), money_why=money_why, depth=depth, consent=consent)
    skipped = ([lane for lane in ladder if _ladder.same_served_model(served, lane, current, avoid)]
               if (step["rung"], step["lane"]) != (plain["rung"], plain["lane"]) else [])
    target = step["lane"]
    why = "%d counted rejection(s); %s failed this task %d time(s)" % (failed, current, failures.get(current, 0))
    record = {"own": own, "lanes": ladder,
              "why": "own lane, then %s; then the task is split" % strong}
    if skipped:
        record["skipped_same_model"] = skipped
        _common.log("fixes:", "%s: %s is not taken - the same model (%s) serves it and %s, which the round failed on"
                    % (str(cid)[:8], ", ".join(skipped), served.get(current, "?"), current))
    new_state = _ladder.state_record(step, failed, time.time())
    prior = own_rec.get("ladder_state") if isinstance(own_rec.get("ladder_state"), dict) else {}
    if prior.get("told") and prior.get("rung") == new_state["rung"] and int(prior.get("rejections") or 0) == failed:
        new_state["told"] = True               # the same end of the ladder is told once, however many times it is decided again
    families = list(own_rec.get("model_failed_families") or [])
    if served.get(current) and served[current] not in families:
        families.append(served[current])       # an heir's predecessors' failed models (`history`) are not taken again (`same_served_model`)
    state = {"model_ladder": record, "model_failures": own_failures, "model_attributed": attributed, "ladder_state": new_state,
             "model_failed_families": families}
    if history:
        state[_ladder.HISTORY_KEY] = history   # an heir made before the split is written its history now: its old keys were the carried ones
    if step["rung"] in (_ladder.RUNG_SPLIT, _ladder.RUNG_PARK):
        _save_rotation(cid, row, **state)
        _common.log("fixes:", "%s: every rung of the ladder was rejected (%s) - %s" % (str(cid)[:8], ", ".join("%s=%d" % kv for kv in sorted(failures.items())), step["rung"]))
        return step["rung"], ""
    if asks and target == _ladder.LAST_CHANCE_LANE and paid_consent_answer(row) != CONSENT_YES:
        # (owner, 2026-11-20) a first-level stage's one paid attempt waits for the owner's yes on its card: asked once, waited for, else parked - also on a record-only
        # decision (the step limit, the calls ceiling: an heir would be opened on the rung it records)
        gate, gate_why = paid_consent_gate(cid, row, why)
        if gate == "wait":
            _save_rotation(cid, row, **state)
            return "wait", gate_why
        ended = {"rung": _ladder.RUNG_PARK, "lane": "", "why": gate_why}
        state.update(ladder_state=_ladder.state_record(ended, failed, time.time()))
        _save_rotation(cid, row, **state)
        _common.log("fixes:", "%s: the paid rung is not taken - %s" % (str(cid)[:8], gate_why))
        return _ladder.RUNG_PARK, ""
    if not target and failures.get(current, 0) >= _ladder.MODEL_FAIL_LIMIT:
        _save_rotation(cid, row, **state)
        return "wait", ""                       # the next rung is not usable now and `current` has failed: never re-send on the failed lane
    if record_only:
        _save_rotation(cid, row, **state)
        return "stay", "" if current == "?" else current
    if not target or target == current:
        _save_rotation(cid, row, **state)
        return "stay", "" if current == "?" else current
    held = paid_switch_hold(cid, target, rows)
    if held:                                  # the run's budget (B2, 4c): a move onto a paid rung asks it, like every room that opens - nothing is sent, the sweep asks again
        _save_rotation(cid, row, **state)
        _common.log("fixes:", "%s: %s is not taken now - %s" % (str(cid)[:8], target, held))
        return "wait", held                    # the second value of a "wait" is the budget hold's sentence (the caller says why); "" for a rung that is simply not usable
    switches = list(row.get("model_switches") or [])
    entry = None
    keep_rung = _admission.budget_configured()
    if target == _ladder.LAST_CHANCE_LANE:
        if keep_rung:
            # the entry is written BEFORE the switch (as failed): the call may land on the gateway, and a switch that fails or dies half-way must stay in the record -
            # the ledger counts every last-chance entry (`budget._rung_rooms`), so the shared rung key's rows of this room are read whatever came of the switch.
            # With no budget the record is written after the switch, as it always was (I10)
            entry = {"at": time.time(), "failed_rounds": failed, "from": current, "to": target, "model_after": "", "why": why, "failed": True}
            switches.append(entry)
            _save_rotation(cid, row, model_switches=cap_switches(switches, keep_rung=keep_rung))
        took = switch_and_verify(cid, target, rung=_ladder.rung_label(ladder, target))
    else:
        took = switch_and_verify(cid, target)
    if not took and target == _ladder.LAST_CHANCE_LANE:
        # the gateway's own gate (the key's daily cap, the purse's pacing) or a missing rung key refused the switch: the stage is NOT sent on
        # the lane that already failed it - its ladder ends (`ladder.end_rung`: cut once more, or the owner), and the card says why
        end = _ladder.end_rung(row.get("task"), depth)
        ended = {"rung": end, "lane": "", "why": "the last-chance lane refused the stage's one money attempt today (daily ceiling, purse pacing or no "
                                                 "rung key): %s" % ("it is cut into smaller stages" if end == _ladder.RUNG_SPLIT else "parked, not split again")}
        if entry is None:
            switches.append({"at": time.time(), "failed_rounds": failed, "from": current, "to": target, "model_after": "", "why": why, "failed": True})
        state.update(ladder_state=_ladder.state_record(ended, failed, time.time()), model_switches=cap_switches(switches, keep_rung=keep_rung))
        _save_rotation(cid, row, **state)
        return end, ""
    if not took:
        # Recorded, so the card shows it; `failed` keeps it from counting as "the room moved onto `target`".
        switches.append({"at": time.time(), "failed_rounds": failed, "from": current, "to": target,
                         "model_after": "", "why": why, "failed": True})
        state["model_switches"] = cap_switches(switches, keep_rung=keep_rung)
        _save_rotation(cid, row, **state)
        return "switch_failed", target
    after = str(_room.conversation_model(cid) or "")
    done = {"at": time.time(), "failed_rounds": failed, "from": current, "to": target,
            "model_after": after, "why": why,
            "served_from": served.get(current, ""), "served_to": served.get(target, "")}
    if entry is not None:
        entry.clear()
        entry.update(done)                                        # the entry written before the switch is confirmed in place
    else:
        switches.append(done)
    state["model_switches"] = cap_switches(switches, keep_rung=keep_rung)
    _save_rotation(cid, row, **state)
    _common.log("fixes:", "%s: %s -> %s (%s)" % (str(cid)[:8], current, target, why))
    return "switched", target


STUCK_SWITCH_KIND = "no_change"        # `model_switches[].kind` of a room moved up its ladder because it changed no file (`handover.switch_before_end`)


def lane_families(rows, lanes, guard=None):
    """{lane: the model family that heads it}: the lane card guard.json publishes (`lanes.<lane>.served`, the model the planner saw serve it), else the
    gateway's head deployment (`laneroles.lane_head`); named by `laneroles.model_family` (the maker's name, so two providers of one model
    are one family). A lane neither names is left out: no family is no reason to prefer or avoid it."""
    cards = (guard or {}).get("lanes") if isinstance((guard or {}).get("lanes"), dict) else {}
    out = {}
    for lane in lanes or []:
        card = cards.get(lane) if isinstance(cards.get(lane), dict) else {}
        model = str(card.get("served") or "") or _laneroles.lane_head(rows, lane)
        if model:
            out[lane] = _laneroles.model_family(model)
    return out


def lane_contexts(info, lanes):
    """{lane: the input window, in tokens, of the deployment that heads it (highest weight)}, from the gateway's own `/model/info` (`model_info.max_input_tokens`);
    a lane whose head does not say it is left out."""
    out = {}
    for lane in lanes or []:
        best, best_weight = None, None
        for entry in info or []:
            if not isinstance(entry, dict) or str(entry.get("model_name") or "") != lane:
                continue
            try:
                weight = float((entry.get("litellm_params") or {}).get("weight") or 1.0)
            except (TypeError, ValueError):
                weight = 1.0
            if best_weight is None or weight > best_weight:
                best, best_weight = entry, weight
        try:
            window = int(((best or {}).get("model_info") or {}).get("max_input_tokens") or 0)
        except (TypeError, ValueError):
            window = 0
        if window > 0:
            out[lane] = window
    return out


def stuck_rung(cid, row, want_context=False, rows=None, info=None, guard=None):
    """`(lane, pick, ladder, current)`: where a task room that changed no file moves before it is ended (`handover.switch_before_end`) - the next rung of the
    ladder `rotate_worker` would build for it (own lane, `strong`, a stage's free peers, the money rung only past the last cut), by `ladder.switch_rung`: not a
    lane that failed the task (its own record and its predecessors'), only one usable now (`usable_worker_lanes`) that a room may run on (`ladder.routable`;
    `last-chance` is the ladder's own rung), a free lane first, then a clearly larger context when `want_context`, then another model family (`lane_families`),
    then the ladder's order. A paid rung is taken only by the ladder's own money rules (`last_chance_money`, `paid_switch_hold`): one they refuse is dropped and
    the next is picked. ("", why, ladder, current) when no rung is left, or the gateway or the room's lane cannot be read (no rung is chosen blind)."""
    rows = rows if rows is not None else _gateway.litellm_tiers(max_age=60.0)
    if not rows:
        return "", "the gateway's lanes cannot be read", [], ""
    current = _ladder.base_lane(_room.conversation_model(cid))
    if not current:
        return "", "the canvas does not name the room's lane", [], current
    strong = strong_rung(rows)
    own_rec, history = _ladder.split_record(row)
    known = own_rec.get("model_ladder") if isinstance(own_rec.get("model_ladder"), dict) else {}
    own = str(known.get("own") or "")
    stage = _ladder.is_stage(row.get("task"))
    peers = [lane for lane in _ladder.STRONG_CLASS if _ladder.lane_is_free(rows, lane)]
    depth = task_cut_depth(row)
    consent = paid_consent_answer(row) == CONSENT_YES if _ladder.consent_needed(row.get("task"), depth) else None   # only a yes already given (2026-11-20)
    money = _ladder.money_rung(row.get("task"), depth, consent)
    if not own or current not in _ladder.build_ladder(own, strong, stage, peers, money):
        own = current
    ladder = _ladder.build_ladder(own, strong, stage, peers, money)
    failures = {}
    for part in (own_rec.get("model_failures"), history.get("model_failures")):
        for lane, n in (part or {}).items():
            failures[str(lane)] = failures.get(str(lane), 0) + int(n or 0)
    usable = {lane for lane in usable_worker_lanes(rows, ladder) if _ladder.routable(lane) == lane or lane == _ladder.LAST_CHANCE_LANE}
    paid = [lane for lane in ladder if not _ladder.lane_is_free(rows, lane)]
    families = lane_families(rows, ladder, guard if guard is not None else _independence_guard())
    contexts = lane_contexts(info if info is not None else (_gateway.model_info(max_age=60.0) or []), ladder) if want_context else {}
    refused = []
    while True:
        lane, pick = _ladder.switch_rung(ladder, current, failures, usable, families, contexts, want_context, paid)
        if not lane or lane not in paid:
            break
        held = ""
        if lane == _ladder.LAST_CHANCE_LANE:
            ok, held = last_chance_money(rows)
            held = "" if ok else held
        held = held or paid_switch_hold(cid, lane, rows)
        if not held:
            break
        refused.append("%s: %s" % (lane, held))
        usable.discard(lane)
    if not lane and refused:
        pick = "%s; a paid rung the money rules refuse (%s)" % (pick, "; ".join(refused))
    return lane, pick, ladder, current


def _independence_guard():
    return _laneroles.read_doc()


def note_stuck_switch(cid, row, was, to, why, ladder, written=False):
    """Write on room `cid`'s goal record that it was moved from lane `was` to `to` because it changed no file: the switch in `model_switches` (kind
    `STUCK_SWITCH_KIND`; `written` when the money rung's entry was written before the switch, `note_last_chance_attempt`), and `was` as a lane that FAILED this
    task - one failure in the room's own `model_failures`, its `model_ladder` when it had none, and the model family that served the room's calls in
    `model_failed_families` when its record names one - so neither this room's next rung nor the task's next room (`ladder.reached_lane`, `rotate_worker`,
    `attempts.lanes_run`) takes it again. An heir's predecessors stay its `ladder_history`, as `rotate_worker` writes it."""
    fresh = _records.recall_goal(cid) or row or {}
    own, history = _ladder.split_record(fresh)
    failures = {str(k): int(v or 0) for k, v in (own.get("model_failures") or {}).items()}
    failures[was] = failures.get(was, 0) + 1
    fields = {"model_failures": failures}
    if not (isinstance(own.get("model_ladder"), dict) and own["model_ladder"].get("own")):
        fields["model_ladder"] = {"own": was, "lanes": list(ladder), "why": "own lane, then %s; then the task is split" % (ladder[1] if len(ladder) > 1 else "nothing")}
    families = list(own.get("model_failed_families") or [])
    try:
        served = _gateway.room_served_family(fresh["served_models"]) if isinstance(fresh.get("served_models"), dict) else ""
    except Exception:                                             # noqa: BLE001 - no evidence of the model: the lane is enough
        served = ""
    if served and served not in families:
        families.append(served)
        fields["model_failed_families"] = families
    if history and _ladder.HISTORY_KEY not in fresh:
        fields[_ladder.HISTORY_KEY] = history
    if not written:
        switches = list(fresh.get("model_switches") or [])
        switches.append({"at": time.time(), "kind": STUCK_SWITCH_KIND, "from": was, "to": to, "why": why,
                         "model_after": str(_room.conversation_model(cid) or "")})
        fields["model_switches"] = cap_switches(switches)
    return _save_rotation(cid, fresh, **fields)


def end_ladder(cid, row, status):
    """Act once on the end of a rejected task's ladder (`rotate_worker` answered `split` or `park`): the card says what happens next.

    `split`: the goal record already carries `ladder_state` rung `split`; rig-autodispatch reads it (`parked.ladder_end`) and cuts the task - or the
    stage whose rooms burned, once more (`ladder.end_rung`) - into smaller stages before any new room opens on it. A STAGE whose file the splitter
    cannot cut (`parked.cut_state` "no": a stage-0 carry, `run_whole`, the splitter off) is the owner's instead, said here so the card does not promise a
    cut. `park`: a stage of a stage - it goes to the owner through the one park store (`parked.park`, kind `ladder`) with what the rooms repeated
    (`common.attempts`), the record says `task_parked`, and no round follows. Returns True the first time, False when this room already said it."""
    fresh = _records.recall_goal(cid) or row or {}
    state = dict(fresh.get("ladder_state") or {})
    if state.get("told"):
        return False
    state["told"] = True
    fresh["ladder_state"] = state
    project = str((_records.row_projects(fresh) or [fresh.get("project") or ""])[0])
    task, branch = str(fresh.get("task") or ""), str(fresh.get("branch") or "")
    root = _config.CANVAS_PROJECT_ROOT
    if status == _ladder.RUNG_SPLIT and _ladder.is_stage(task) and _parked.cut_state(root, project, task) == "no":
        status, state["rung"] = _ladder.RUNG_PARK, _ladder.RUNG_PARK
        state["why"] = "%s; %s" % (state.get("why") or "", _i18n.t("lanes.stage_not_cut"))
    elif status == _ladder.RUNG_PARK:
        try:                                                      # the park says what repeated (`common.attempts`), not only "every rung rejected"
            found = _parked.attempt_decision(_parked.load_rows(_config.SNAP_DIR), project, task, since=_parked.brief_since(_config.SNAP_DIR, project, task), root=root)
        except Exception:                                         # noqa: BLE001 - the ladder's own reason stands
            found = None
        if found and found["action"] == _attempts.PARK:
            state["why"] = found["why"]
    recut = status == _ladder.RUNG_PARK and _parked.recut_state(_config.SNAP_DIR, root, project, task) == _parked.RECUT_DUE
    if recut:
        # owner, 2026-11-03: a stage of a stage that burned is not the owner's card on its first end - the dispatcher re-cuts its PARENT once, with what is
        # done (`parked.recut_state`, `dispatcher.picking`); the ladder still ends here (no room goes on), but nothing is parked
        state["recut_parent"] = _parked.stage_parent(root, project, task)
        fresh["ladder_state"] = state
    version = _editsig.version_tag(_editsig.read_sig_store(_config.SNAP_DIR).get(_editsig.sig_key(project, task)))
    final = _parked.final_state(_config.SNAP_DIR, project, task, version) if status == _ladder.RUNG_PARK and not recut else ""
    if final == _parked.FINAL_DUE:
        # owner, 2026-11-11: the re-cut is spent (or none is possible), but the rig still has one move - ONE final room on the strongest lane over the
        # floor (`panel.attemptlane.final_lane`), once per version of the file (`parked.final_state`); nothing is parked, the dispatcher opens it
        state["final_due"] = True
        fresh["ladder_state"] = state
    elif status == _ladder.RUNG_PARK and not recut:
        fresh["task_parked"] = "ladder"
    _records.save_goal(cid, fresh)
    why = str(state.get("why") or "")
    # what ended the room when it was not a rejection (`handover._end_burned`): the action budget (`actions`), the same failure in two rooms (`repeat`)
    by = str(state.get("by") or "")
    if recut:
        text = _i18n.t("lanes.recut_parent", why=why, parent=state["recut_parent"] or "?")
    elif final == _parked.FINAL_DUE:
        text = _i18n.t("lanes.final_attempt", why=why)
    elif status == _ladder.RUNG_PARK:
        why += _parked.final_sentence(_parked.final_entry(_config.SNAP_DIR, project, task, version))
        _parked.park(_config.SNAP_DIR, project, task, "ladder", why, cid, branch)
        try:
            depth = int(task_cut_depth(fresh))
            if not _ladder.cuttable(task, depth):                 # the park the one-cut bound makes: a stage past its last cut (`ladder.end_rung`)
                _mech.fire(_mech.CUT_DEPTH_PARK, cid, "cut depth %d, max %d: %s" % (depth, _ladder.cut_depth_max(), why[:120]))
        except Exception as error:                                # noqa: BLE001 - the trail never changes the ladder's end
            _common.log("mech:", "%s: the cut-depth park was not traced: %s" % (str(cid)[:8], str(error)[:100]))
        text = _i18n.t("lanes.action_budget_park" if by == "actions" else "lanes.ladder_exhausted", why=why, branch=branch or "?")
    else:
        text = _i18n.t({"actions": "lanes.action_budget_split", _ladder.ENDED_BY_REPEAT: "lanes.repeat_split"}.get(by, "lanes.ladder_split"), why=why)
    try:
        _notify.card_note(cid, text)
    except Exception as e:                                        # noqa: BLE001 - the state stands whether or not it was told
        _common.log("fixes:", "%s: the end of the ladder was not announced: %s" % (str(cid)[:8], str(e)[:100]))
    return True


# The tier a conversation starts on. Not the strongest one available: the strongest free model we have measured
# (GLM-5.2 through Mistral, agentic 81.4, 0.53 s per solved bench task) is what `code` already routes to, and a
# conversation that needs more climbs the ladder on evidence.
DEFAULT_WORK_TIER = _ladder.DEFAULT_WORK_LANE


def auto_tier(key, cid, text):
    """Put a conversation on the working tier. Returns the new model, or None when nothing moved.

    It used to pick the tier by matching 277 word stems in the request — «figure it out» meant thinking, «do it» meant
    coding. The word is in the request; the work is not, and by the time the work showed its shape the tier was
    already chosen. Measured consequence: `plan` ran the weakest agentic model in our lineup (27.3) on tasks that
    turned out to be ordinary edits, because they were phrased as questions.

    So the tier is no longer guessed. It starts here and moves on evidence that already exists elsewhere: five
    tool-schema rejections in a row (`escalate_broken_tools`), a stall (`stuck` handling), the agent's own
    `conversation_switch_model`, or `/tier` pinned by hand.
    """
    if _records.binding_tier(key):
        return None
    tier = DEFAULT_WORK_TIER
    if _room.conversation_model(cid) == tier:
        return None
    held = paid_switch_hold(cid, tier)
    if held:                                                      # the working tier may be a paid lane: the run's budget decides first (an owner's chat is never held)
        _common.log("auto-tier:", "%s: %s" % (str(cid)[:8], _i18n.t("lanes.escalation_held", lane=tier, held=held)))
        return None
    try:
        r = _dispatch.switch_profile(cid, tier)
    except Exception as e:
        _common.log("auto-tier:", str(e)[:140])
        return None
    return (r or {}).get("model") or tier


__all__ = ['CONSENT_KEY', 'CONSENT_NO', 'CONSENT_YES', 'paid_consent_answer', 'paid_consent_gate', 'DEFAULT_WORK_TIER', 'LANE_WAIT_STEPS', 'PEER_LANES', 'USAGE_STALE_AFTER', '_BUDGET_LAST', '_clear_lane_wait', '_lane_backoff', '_lane_wait', '_save_lane_wait', 'auto_tier', 'budget_state', 'budget_watch', 'lane_now', 'lane_of_error', 'next_tier_link', 'reap_stale_lane_waits', 'recovery_budget', 'record_switch', 'end_ladder', 'rotate_worker', 'task_cut_depth', 'strong_rung', 'next_rung', 'switch_and_verify', 'switch_for_outage', 'tier_chain', 'usable_worker_lanes', 'wait_for_lane',
           'STUCK_SWITCH_KIND', 'lane_contexts', 'lane_families', 'note_stuck_switch', 'stuck_rung']
