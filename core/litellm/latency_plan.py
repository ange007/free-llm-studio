# -*- coding: utf-8 -*-
"""What a deployment's own recent latency does to its timeout and its place in a lane - the planner's rules
(as rebuilt in
model-plan by the independent review: the runtime overlay `lane_adapt` was dropped).

Owner's rule: work never stops while models exist, even slow ones; a model that is slow or times out gets more
time and a later place, and is never removed. Providers are often fast in general and slow under load, so a
fixed timeout is wrong. These are the pure rules; `model-plan` calls them and owns every write:

  * `--adapt` (every 5 minutes, from quota-replan) reads each deployment's last 30 minutes from the spend log
    (successful calls: p90 when there are at least MIN_SAMPLES, else the previous value stands; Timeout rows)
    and sets each chain row's `timeout`:  clamp(max(base, 2 x p90), base, ceiling), each timeout since the last
    change raising it x1.25 up to the ceiling, MIN_SAMPLES clean successes stepping it back /1.25 toward base.
    `base` is the row's configured timeout; `ceiling` is the lane's per-call cap, never above the chain budget
    (240 s, `lead` 900 s) or the room client's 300 s. The final cap at the chain's REMAINING budget is
    chain_deadline's `_get_timeout`, which runs after the live value is read (live_timeout.py).
  * the hang timeout (hang_timeout): per (lane, deployment) - `strong` and `strong-fb1` are one lane, a deployment
    that is fast in one lane and slow in another has a hang timeout in each - with HANG_MIN_SAMPLES successes in
    24 h in that lane, a row's timeout is also capped at max(HANG_FLOOR, HANG_K x p90), p90 the larger of the
    lane's window and 24 h value, and may sit under `base`: a fast link that hangs no longer holds the chain for
    the whole configured timeout. Timeouts do not grow it past that cap. A lane whose per-call ceiling is over
    the chain budget (`lead`: its own single-shot budget) never gets one. A lane with too few samples has none.
    The cap leaves NO trace in the spend log: the log holds one row per request, and a link cut at its hang
    timeout whose fallback answers is a success there, so the cut feeds neither GROWTH nor TIMEOUTS_TO_DEMOTE.
    chain_deadline writes one `hang-cut:` journal line per such cut instead (the evidence for the 24 h check).
    docs/research/2026-10-13-hang-timeout.md has the measurements behind the constants.
  * the time-box (`held_to`): the planner cuts the head of a lane at `model_info.adapt.box` seconds when the route's tail is a small share of its
    calls (`modelplan.evidence.timebox`) and writes the row with that timeout as its `base`. This module only holds the row there: no growth after a
    timeout, no rise with the p90, no decay under it, so a boxed row's timeout moves only when the planner writes a new box. Like the hang cap, a
    cut at the box leaves no failure row; `chain_deadline` stamps it on the answering row (`rig_box_cuts`), `model-reliability` counts those.
  * a deployment whose p90 is over SLOW_FACTOR x its own 24 h median (and over SLOW_FLOOR seconds), or that
    timed out twice in 90 minutes (TIMEOUTS_TO_DEMOTE within QUIET), is flagged `slow`; the planner's own slow-route logic (`tail_of`, `fast_second`)
    then moves it later among equally fit routes. It returns to its quality position when its p90 is back under
    CLEAR_FACTOR x median with no timeout for QUIET. Never a removal: a flag is a tie-break, nothing here
    deletes a row or a link, and a lane's last live link is untouched by construction.
  * a (lane, deployment) that answered under `answered_min` (half) of at least `min_calls` calls in the last `window` (60 minutes) is flagged `failing` on that lane
    - or, with fewer calls there than `min_calls`, whose last `streak` (two) all failed: a room pins the link that answered after a few falls, so a failing head is asked
    seldom (measured 2026-10-24: a review lane's head failed 2 calls of 2 in one reviewer while two links answered 28 and 27, and it stayed head) -
    (`adapt.failing` and `failing_at` on the rows of the lane): the spend log's rows carry the lane of a failure as they do of a success, and what counts as a failure is
    the same query's: a timeout that was not the gateway's own cut, a chain-budget cap or the head's time-box (`OWN_CUT_ROW_SQL`; a 429 or a 5xx is
    `model-health`'s rest, not this) - a row's own, or one stamped on the
    request by the link that failed before it (`rig_failed_links`) - a call this deployment held until the client hung up with nothing, and an empty
    answer to a long question (`RECENT_SQL`). Measured 2026-10-23: a lane's head timed out on 36 of 37 calls and
    another's on 27 of 28 and both stayed head all day. A head that answers half of its calls but runs out its time on many of the rest is failing too: the
    timeout leg (`timeout_max`, the Wilson lower bound of the share of calls that ran out their time with no answer; measured 2026-11-02, a review head
    answered 46 of 77 calls in three hours and ran out its 120 s on the other 31). The planner's `ordering.head_blocked` then does not let a failing route lead that lane, and `stability.step_off_failing_head` puts it
    behind the links that work - unless it is the lane's last live link. Hysteresis and dwell like the slow flag, from the same rules the planner's demotion of a head that did not
    serve reads (`modelplan.answering.head_failing_rules`; policy `head_failing:`; `adapt_cfg` takes them as `fail_rules=`, with none it marks nothing): the mark is set at once, cleared
    only after `dwell` and at `answered_min + restore_margin` of at least `min_calls` calls, and let go after `max_age` with no calls to judge it by. It shares the 30-minute reorder gap
    (`failing_at` counts in `last_reorder`) and never touches a timeout. Nothing is removed: a failing link stays in its chain, behind the ones that work.

The config row is the state: `litellm_params.timeout` plus `model_info.adapt` {base, at, p90, slow,
flag_at}. No state file, no second writer of lane order. A row is rewritten only when it changes MATERIALLY: a
timeout moves by at least MATERIAL (25%) of its value (or snaps to base / the ceiling), a flag flips - and a flag
flips at most once per REORDER_GAP, because a flag change is the only input that can reorder a lane and so the
only one that can cost a gateway restart. A timeout-only write never restarts anything (live_timeout.py reads
the row at call time; litellm-reload counts `timeout` and `model_info.adapt` as soft).
"""
import json
import math
import os
import re
import subprocess
import sys
import time

for _base in (os.path.dirname(os.path.abspath(__file__)), "/usr/local/lib/free-llm", "/etc/litellm"):
    if os.path.isfile(os.path.join(_base, "provider_map.py")):
        sys.path.insert(0, _base)
        break
import provider_map                                                # noqa: E402

WINDOW = 1800.0                 # seconds of spend log one planner run reads: "recent"
MIN_SAMPLES = 5                 # successful calls in the window before a p90 is believed
GROWTH = 1.25                   # each timeout raises the row's timeout x1.25 (and a decay step divides by it)
DECAY_AFTER = 5                 # clean successes per decay step
MATERIAL = 0.25                 # a timeout is rewritten only when it moves by this share of its value
HANG_K = 3.0                    # a call still unanswered after this x the deployment's own p90 is a hang, not a slow answer
HANG_FLOOR = 60.0               # ... but never judged a hang before this many seconds (a long answer, however fast the link)
HANG_MIN_SAMPLES = 50           # successes in 24 h before the hang timeout may take a row UNDER its configured base
SLOW_FACTOR = 2.0               # p90 above this x the deployment's own 24 h median: slow
CLEAR_FACTOR = 1.5              # ... and back under this x median (with no timeout for a window): recovered
SLOW_FLOOR = 10.0               # a p90 under this many seconds is never "slow", whatever the median says
MEDIAN_MIN = 20                 # successes in 24 h before a median is believed
SLOW_MIN_SAMPLES = 10           # calls in the window before a p90 may MARK a deployment slow (the timeout uses 5)
SLOW_MAX_AGE = 6 * 3600.0       # a mark with no evidence either way is let go after this
DWELL = 2 * 3600.0              # one deployment's mark does not flip again sooner than this after it last flipped
# At most one latency-driven change of a deployment's PLACE (a slow flag flipping) per this many seconds. A flag
# is the only latency input that can reorder a lane, and a reorder is the only one that can cost a gateway
# restart (litellm-reload sees a changed lane): so this is the "at most one latency-driven reload per 30 minutes".
REORDER_GAP = 1800.0
CHAIN_SECONDS = 240.0           # chain_deadline.CHAIN_SECONDS: the room's patience minus margins
LEAD_SECONDS = 900.0            # chain_deadline.LEAD_SECONDS
CLIENT_SECONDS = 300.0          # the room client's own timeout (openhands-sdk, `timeout: 300`)
HEAD_SHARE = 0.5                # a head group's worst case (timeout x (1 + TIMEOUT_RETRIES)) may take this share of the chain budget
TIMEOUT_RETRIES = 0             # config.yaml router_settings.retry_policy.TimeoutErrorRetries (modelplan.settings.TIMEOUT_RETRIES is the planner's copy)
QUIET = 3 * WINDOW              # no timeout for this long before a slow mark is cleared; the demotion's evidence
TIMEOUTS_TO_DEMOTE = 2          # timeouts within QUIET that mark a deployment slow (one in 90 minutes is noise)
TIMEOUT_CLASSES = ("Timeout", "APITimeoutError", "ReadTimeout", "TimeoutError")
TIMEOUT_CLASSES_SQL = ", ".join("'%s'" % name for name in TIMEOUT_CLASSES)     # the same, as an SQL list
LINK = re.compile(r"-fb\d+$")
ENV_FILE = os.environ.get("LATENCY_PLAN_ENV", "/etc/litellm/.env")
# The contract between `model-plan --adapt` and its caller `quota-replan`, written here once: the exit code of a run in which a failing mark
# moved (a lane order may change, so the caller plans the lanes of those marks; a slow flag moving asks for nothing), and the line that names those lanes.
ADAPT_REPLAN = 10
ADAPT_LANES_LINE = "adapt: re-plan lanes "


def percentile(values, fraction):
    """The `fraction` quantile with linear interpolation (PostgreSQL's percentile_cont); None for no values."""
    data = sorted(float(v) for v in values)
    if not data:
        return None
    where = (len(data) - 1) * fraction
    low, high = int(math.floor(where)), int(math.ceil(where))
    return data[low] + (data[high] - data[low]) * (where - low)


def chained_heads(cfg):
    """The groups of `cfg` that have a `fallbacks` entry: the only heads a timeout costs a fallback's turn."""
    rows = ((cfg.get("router_settings") or {}).get("fallbacks") or []) if isinstance(cfg, dict) else []
    return {str(head) for row in rows if isinstance(row, dict) for head in row}


def ceiling_for(group, tier_timeout=None, chained=None, budget=None):
    """The most a row of `group` may be given: the lane's per-call cap (`lead`'s own tier timeout), never above
    the lane's chain budget or the room client's limit. A head group is further held to HEAD_SHARE of the chain budget over its attempts
    (timeout x (1 + timeout retries)) - a head at the whole budget leaves no time for any fallback (`strong`, 2026-10-13). A row's
    configured `base` above that stays: the cap only stops the growth (a lane that waits for its answer is written with its head bound as the head row's `base`: `lane_roles.head_timeout`). `chained` (`chained_heads(cfg)`) names the groups with a
    fallbacks entry; a group with none (`code-local`, `image-pro`, `transcribe`) has no fallback to leave time for and is not
    held to that share. None = unknown: every group without `-fbN` counts as a head. `budget`: the lane's own chain budget (`model_info.chain_budget`,
    `lane_budgets`) where it is SHORTER than the gateway's - a lane a person's client waits on (`lane_roles.hurries`): its rows never grow past it, and its head
    never past HEAD_SHARE of it, so a slow head is still handed over in time (a longer budget changes nothing here: those rows' base stands)."""
    lane = LINK.sub("", str(group or ""))
    if lane == "lead":
        return min(LEAD_SECONDS, CLIENT_SECONDS, float(tier_timeout or CLIENT_SECONDS))
    chain = min(CHAIN_SECONDS, float(budget)) if isinstance(budget, (int, float)) and not isinstance(budget, bool) and budget > 0 else CHAIN_SECONDS
    if lane == str(group or "") and (chained is None or lane in chained):   # a head group with fallbacks: a timeout there costs them their turn
        return min(chain, CLIENT_SECONDS, HEAD_SHARE * chain / (1 + TIMEOUT_RETRIES))
    return min(chain, CLIENT_SECONDS)


def lane_budgets(cfg):
    """`{lane: chain budget}` of the lanes whose rows carry `model_info.chain_budget` (the planner's, `lane_roles.chain_budget`), read by the gateway's
    own reader (`live_timeout.budgets_of`): one reading of that field. {} when the module cannot be found."""
    try:
        import live_timeout
    except ImportError:
        return {}
    return live_timeout.budgets_of(cfg)


def material(prev, new):
    return abs(float(new) - float(prev)) >= MATERIAL * float(prev) - 1e-9


def hang_timeout(p90, p90_24, n24):
    """The longest a call of this deployment IN THIS LANE is worth waiting for: max(HANG_FLOOR, HANG_K x p90),
    where p90 is the larger of the lane's window and 24 h p90 (the window follows load; the 24 h value keeps a quiet
    half hour from hiding a normal tail). None - today's behaviour - when fewer than HANG_MIN_SAMPLES successes in
    24 h in the lane or no p90."""
    known = [float(v) for v in (p90, p90_24) if v is not None]
    if not known or int(n24 or 0) < HANG_MIN_SAMPLES:
        return None
    return max(HANG_FLOOR, HANG_K * max(known))


def held_to(hang, box):
    """The cap a row's timeout is held to: its hang timeout and/or its time-box (`model_info.adapt.box`, the planner's decision that this lane's head
    is cut at that many seconds: `modelplan.evidence.timebox`), the lower of the two. Neither: None. A box is not a hang: `next_timeout` takes
    it as the value the row may neither grow past nor decay under (the row's `base` is the box), so latency moves nothing of a boxed row."""
    caps = [float(v) for v in (hang, box) if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0]
    return min(caps) if caps else None


def lane_hang(found, lane, now, ceiling):
    """`hang_timeout` for one lane of one deployment (`found` = its stats, `lane` = the group without `-fbN`).
    None for a lane whose ceiling is over the chain budget (`lead`: a hang there is cheap, it has its own budget)
    and for a lane the spend log has no samples of."""
    if float(ceiling) > CHAIN_SECONDS:
        return None
    info = ((found or {}).get("lanes") or {}).get(lane)
    if not info:
        return None
    window = [d for t, d in (info.get("ok") or []) if now - WINDOW <= t <= now]
    p90 = percentile(window, 0.90) if len(window) >= MIN_SAMPLES else None
    return hang_timeout(p90, info.get("p90_24"), info.get("n24"))


def next_timeout(prev, base, ceiling, p90, timeouts, successes, hang=None):
    """The timeout a row should have now, before the materiality test.

    prev: its current value; base: its configured value; p90: the window's p90 or None (too few samples: it
    raises nothing - the value only moves by growth, decay or the hang cap); timeouts: Timeout rows since the last change; successes: clean successes since;
    hang: `hang_timeout` or None. With a hang timeout the row follows its own latency in both directions: it may
    sit under `base`, and growth after timeouts stops at it (a hang is not slowness; real slowness shows in p90,
    which raises the hang timeout itself). It only ever lowers a row: a hang timeout above `base` changes nothing
    about the way up, so the chain budget is never asked for more than before."""
    ceiling = max(float(ceiling), float(base))
    low = float(base) if hang is None else min(float(base), float(hang))
    value = float(prev)
    if timeouts:
        value = min(ceiling, value * GROWTH ** int(timeouts))
    elif successes >= DECAY_AFTER:
        value = max(low, value / GROWTH ** (int(successes) // DECAY_AFTER))
    if p90 is not None:
        value = max(value, max(low, 2.0 * float(p90)))
    if hang is not None:
        value = min(value, float(hang))
    return max(low, min(ceiling, value))


def slow_verdict(was_slow, p90, samples, median, timeouts_recent, age=0.0, usual=None):
    """Slow or not, with hysteresis and only on evidence.

    In: p90 over SLOW_FACTOR x the 24 h median (from at least SLOW_MIN_SAMPLES calls - a p90 of five calls is
    noise) and, where the deployment's own 24 h p90 (`usual`) is known, over that too - a heavy-tailed model
    (kimi-k3: p90 3.4 x its median) is not "degrading" every time it behaves as usual; its chronic tail is the
    planner's p95 rule (`tail_of`) - or TIMEOUTS_TO_DEMOTE timeouts in the last QUIET seconds.
    Out: positive evidence - p90 known and under CLEAR_FACTOR x median - and no timeout at all in QUIET.
    No evidence either way (too few calls: a demoted deployment is asked less) keeps the mark, until it is
    SLOW_MAX_AGE old: then it is let go so the deployment gets a fresh look. Between the two factors it stays
    as it was - a value that bounces around a threshold does not flap."""
    ratio_bad = bool(p90 is not None and samples >= SLOW_MIN_SAMPLES and median and p90 >= SLOW_FLOOR
                     and p90 > SLOW_FACTOR * median and (usual is None or p90 > usual))
    if timeouts_recent >= TIMEOUTS_TO_DEMOTE or ratio_bad:
        return True
    if not was_slow:
        return False
    if timeouts_recent:
        return True
    if p90 is None:
        return age < SLOW_MAX_AGE
    calm = bool(median and p90 < CLEAR_FACTOR * median) or (usual is not None and p90 <= usual)   # as symmetric as entering
    return not calm


def wilson_lower(successes, trials, z=1.96):
    """The lower bound of a proportion, so a small sample cannot produce a confident verdict.

    Five broken out of five is 100% observed and 48% at the bound; 337 out of 1,027 is 33% observed and 30%
    at the bound. That difference is the point: the first version's smoothing made five failures cost 3.9
    times more score than 337. (`model-health` reads its blame through this one.)
    """
    if trials <= 0:
        return 0.0
    p = successes / float(trials)
    denominator = 1 + z * z / trials
    centre = p + z * z / (2 * trials)
    spread = z * math.sqrt((p * (1 - p) + z * z / (4 * trials)) / trials)
    return max(0.0, (centre - spread) / denominator)


def failing_verdict(was_failing, answered, failed, rules, age=0.0, outcomes=None, timeouts=None, spell=None):
    """Failing on a lane or not, with hysteresis and only on evidence. `answered` / `failed`: the deployment's calls on that lane in the window (a failure: a timeout that
    was not a chain cap); `rules`: `modelplan.answering.head_failing_rules`; `age`: seconds since the mark last flipped; `outcomes`: the same calls in time order, True for
    an answer (None: the streak below is not read); `timeouts`: how many of the failures ran out the call's time with no answer (a stream with no first token by its
    row's timeout, a timeout, a call held until the client hung up - not an empty answer; None: not counted).
    `spell`: `(timeouts, calls)` of the same lane over `rules["timeout_window"]` (hours, not the one hour; None: no longer window).

    In: at least `min_calls` calls and a share that answered under `answered_min` - at once; or, with `min_calls` calls in the hour or in the longer window (`spell`), a share of timeouts whose Wilson lower bound
    (`wilson_lower`, so a thin hour cannot do it) is over `timeout_max`. A head that answers 55% of its calls and runs out its 120 s on the rest costs every call
    on the lane a minute on average before the next link answers: measured 2026-11-02 on one gateway, a review head answered 17 of 33, 18 of 29 and 11 of 15 in three
    hours (the share leg never fired) and ran out its 120 s on the other 31 of those 77 calls. Out: a mark that has stood `dwell`, with at least `min_calls` calls,
    `answered_min + restore_margin` of them answered and timeouts on no more than `timeout_max` of them, in the hour and in the longer window (the observed share: entering needs the bound over it, so the
    band between the two is the hysteresis). A lane the route is asked seldom on (a room pins the link that answered after a few falls, so a failing head gets two
    or three calls an hour) is judged by its last `streak` calls when it has fewer than `min_calls`: all of them failed and the window under `answered_min` marks it, all of
    them answered and the window at the restore share clears it after `dwell`. A lane with `min_calls` calls is judged by its shares alone, so a busy head's two failures in
    a row do not flip it. With too few calls to judge (a stepped-off head is asked less) the mark stays until it is `max_age` old, then it is let go so the deployment gets
    a fresh look; between the two shares it stays as it was, so a share on the line does not flap."""
    calls = int(answered) + int(failed)
    share = answered / float(calls) if calls else 0.0
    late = min(int(timeouts or 0), int(failed))
    limit = float(rules.get("timeout_max") or 0.0)
    spell_late, spell_calls = (int(spell[0]), int(spell[1])) if spell else (0, 0)
    late_ok = limit <= 0 or (late <= limit * calls and (spell_calls < rules["min_calls"] or spell_late <= limit * spell_calls))
    if limit > 0 and calls >= 1 and spell_calls >= rules["min_calls"] and wilson_lower(spell_late, spell_calls) > limit:
        return True                                  # the longer window's evidence: a head asked a few times an hour on a lane is judged by the hours it was asked in (a call in the window itself says it is still asked: old evidence alone marks nothing)
    if calls >= rules["min_calls"]:
        if share < rules["answered_min"] or (limit > 0 and wilson_lower(late, calls) > limit):
            return True
        if not was_failing:
            return False
        return not (share >= rules["answered_min"] + rules["restore_margin"] and late_ok and age >= rules["dwell"])
    streak = int(rules.get("streak") or 0)
    last = list(outcomes or [])[-streak:] if streak and calls >= streak else []
    if last and len(last) == streak:
        if not any(last) and share < rules["answered_min"]:
            return True
        if was_failing and all(last) and share >= rules["answered_min"] + rules["restore_margin"] and late_ok and age >= rules["dwell"]:
            return False
    return bool(was_failing) and age < rules["max_age"]


def adaptive_rows(cfg):
    """The rows this module may touch: a chain row with a numeric `timeout`, not a local model."""
    for row in (cfg or {}).get("model_list") or []:
        params = (row or {}).get("litellm_params") if isinstance(row, dict) else None
        if not isinstance(params, dict):
            continue
        value = params.get("timeout")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            continue
        if provider_map.is_local(params.get("model"), params.get("api_base")):
            continue
        yield row


def _adapt(row):
    info = row.get("model_info") if isinstance(row.get("model_info"), dict) else {}
    found = info.get("adapt")
    return found if isinstance(found, dict) else {}


def flags(cfg):
    """{litellm model: True} for every deployment the config marks slow: the planner's input to `tail_of`."""
    out = {}
    for row in adaptive_rows(cfg):
        if _adapt(row).get("slow"):
            out[str(row["litellm_params"].get("model") or "")] = True
    return out


def failing(cfg):
    """{(lane, litellm model): True} for every deployment the config marks failing on a lane: the planner's input to `head_blocked` (`modelplan.answering.head_failing`)."""
    return {(lane_of(row.get("model_name")), str(row["litellm_params"].get("model") or "")): True
            for row in adaptive_rows(cfg) if _adapt(row).get("failing")}


def lane_of(group):
    """`code` for `code` and `code-fb3`."""
    return LINK.sub("", str(group or ""))


def last_reorder(cfg):
    """Epoch of the last latency-driven flag change (a slow flag or a failing mark) anywhere in the config (0 when none)."""
    return max([float(_adapt(row).get(field) or 0) for row in adaptive_rows(cfg) for field in ("flag_at", "failing_at")] or [0.0])


def _set_adapt(row, **fields):
    info = row.get("model_info") if isinstance(row.get("model_info"), dict) else {}
    adapt = dict(_adapt(row))
    adapt.update(fields)
    info["adapt"] = adapt
    row["model_info"] = info


def _note_hang(row, hang):
    """Keep `model_info.adapt.hang` equal to the lane's current hang timeout (dropped when there is none). A row
    with no adapt state yet gets one only when it has a hang timeout."""
    state = _adapt(row)
    if hang is None:
        state.pop("hang", None)
    elif state:
        state["hang"] = int(round(hang))
    else:
        _set_adapt(row, hang=int(round(hang)))


def failing_marks(rows, found, model, now, rules, gap_open, report):
    """{lane: failing} for the lanes of one deployment's `rows` whose mark flips in this run (`failing_verdict` over the deployment's calls on that lane in
    `rules["window"]`). A flip waits for the reorder gap like the slow flag's (`gap_open`; the lane is then listed in `report["held"]`); a flip made is
    listed in `report["failing"]`."""
    out = {}
    for lane in sorted({lane_of(row.get("model_name")) for row in rows}):
        info = (found.get("lanes") or {}).get(lane) or {}
        seen = sorted([(t, True) for t, _d in info.get("ok") or [] if now - rules["window"] <= t <= now]
                      + [(t, False) for t in info.get("fail") or [] if now - rules["window"] <= t <= now])
        answered = len([1 for _t, ok in seen if ok])
        failed = len(seen) - answered
        late = len([1 for t in info.get("timeouts") or [] if now - rules["window"] <= t <= now])
        horizon = max(rules["window"], rules.get("timeout_window") or 0.0)         # the timeout leg reads a longer window: an hour of a lane's calls is too few to be sure of a share
        spell = (len([1 for t in info.get("timeouts") or [] if now - horizon <= t <= now]),
                 len([1 for t, _d in info.get("ok") or [] if now - horizon <= t <= now]) + len([1 for t in info.get("fail") or [] if now - horizon <= t <= now]))
        on =[row for row in rows if lane_of(row.get("model_name")) == lane]
        was = any(_adapt(row).get("failing") for row in on)
        age = now - max([float(_adapt(row).get("failing_at") or 0) for row in on])
        verdict = failing_verdict(was, answered, failed, rules, age, [ok for _t, ok in seen], late, spell)
        if verdict == was:
            continue
        if gap_open:
            out[lane] = verdict
            report["failing"].append((lane, model, verdict))
        else:
            report["held"].append(model)
    return out


def adapt_cfg(cfg, stats, now, tier_timeouts=None, fail_rules=None):
    """Apply one run to `cfg` in place. `stats[litellm model]` = {"ok": [(epoch, seconds)], "timeouts": [epoch],
    "median24": seconds or None, "n24": int, "p90_24": seconds, "lanes": {lane: {"ok": [(epoch, seconds)],
    "n24": int, "p90_24": seconds, "fail": [epoch]}}} (`lanes`: the same deployment's successes per lane, for the hang timeout, and its timeouts, for the failing mark).
    `fail_rules`: `modelplan.answering.head_failing_rules` (None: no failing mark is set or cleared). Returns {"timeouts": [(group, model, old, new)], "flags":
    [(model, slow)], "failing": [(lane, model, failing)], "held": [model], "changed": bool}."""
    tier_timeouts = tier_timeouts or {}
    chained = chained_heads(cfg)
    budgets = lane_budgets(cfg)
    report = {"timeouts": [], "flags": [], "failing": [], "held": [], "changed": False}
    by_model = {}
    for row in adaptive_rows(cfg):
        by_model.setdefault(str(row["litellm_params"].get("model") or ""), []).append(row)
    gap_open = now - last_reorder(cfg) >= REORDER_GAP
    for model, rows in sorted(by_model.items()):
        found = stats.get(model) or {}
        recent = [(t, d) for t, d in (found.get("ok") or []) if now - WINDOW <= t <= now]
        quiet_timeouts = [t for t in (found.get("timeouts") or []) if now - QUIET <= t <= now]
        recent_timeouts = [t for t in quiet_timeouts if t >= now - WINDOW]
        p90 = percentile([d for _t, d in recent], 0.90) if len(recent) >= MIN_SAMPLES else None
        median = found.get("median24") if int(found.get("n24") or 0) >= MEDIAN_MIN else None
        was_slow = any(_adapt(row).get("slow") for row in rows)
        flipped = None
        age = now - max([float(_adapt(row).get("flag_at") or 0) for row in rows])
        slow = slow_verdict(was_slow, p90, len(recent), median, len(quiet_timeouts), age, found.get("p90_24"))
        if slow != was_slow:
            if gap_open and age >= DWELL:            # every flip of one run is one batch: one reorder
                flipped = slow
            else:
                slow = was_slow
                report["held"].append(model)
        marks = failing_marks(rows, found, model, now, fail_rules, gap_open, report) if fail_rules else {}
        for row in rows:
            params, state = row["litellm_params"], _adapt(row)
            group = str(row.get("model_name") or "")
            if lane_of(group) in marks:
                _set_adapt(row, failing=marks[lane_of(group)], failing_at=now)
                report["changed"] = True
            prev = float(params["timeout"])
            base = float(state.get("base") or prev)
            since = max(float(state.get("at") or 0), now - WINDOW)
            new_timeouts = len([t for t in recent_timeouts if t > since])
            successes = 0 if new_timeouts else len([1 for t, _d in recent if t > since])
            ceiling = ceiling_for(group, tier_timeouts.get(LINK.sub("", group)), chained, budgets.get(LINK.sub("", group)))
            hang = lane_hang(found, LINK.sub("", group), now, ceiling)
            target = int(round(next_timeout(prev, base, ceiling, p90, new_timeouts, successes, held_to(hang, state.get("box")))))
            moved = target != int(round(prev)) and (
                material(prev, target) or target == int(round(base)) or target == int(round(max(ceiling, base))))
            if moved:
                params["timeout"] = target
                report["timeouts"].append((group, model, int(round(prev)), target))
            if moved or flipped is not None:
                fields = {"base": int(round(base)), "at": now, "slow": bool(slow)}
                if p90 is not None:
                    fields["p90"] = round(p90, 1)
                if flipped is not None:
                    fields["flag_at"] = now
                _set_adapt(row, **fields)
                report["changed"] = True
            # `hang` is kept current on every pass, in memory: only `report["changed"]` makes the caller write the
            # config, so refreshing it forces no write by itself (it goes out with the next real change), and a
            # regenerated lane row (`restore`) finds the latest value even when this row did not move.
            _note_hang(row, hang)
        if flipped is not None:
            report["flags"].append((model, flipped))
    return report


def snapshot(cfg):
    """{(model_name, litellm model): (timeout, adapt dict)} of the rows that carry latency state - taken
    before the planner regenerates its lane rows, so `restore` can carry the state across."""
    out = {}
    for row in adaptive_rows(cfg):
        out[(str(row.get("model_name") or ""), str(row["litellm_params"].get("model") or ""))] = (
            row["litellm_params"]["timeout"], dict(_adapt(row)))
    return out


def restore(cfg, before):
    """Give regenerated rows the timeout and state their previous version had. The row's fresh timeout is its
    new `base`; the carried value is kept inside [base, ceiling]. Returns the number of rows carried."""
    carried = 0
    chained = chained_heads(cfg)
    budgets = lane_budgets(cfg)
    for row in adaptive_rows(cfg):
        key = (str(row.get("model_name") or ""), str(row["litellm_params"].get("model") or ""))
        if key not in before:
            continue
        timeout, state = before[key]
        if not state:
            continue
        base = float(row["litellm_params"]["timeout"])
        ceiling = max(ceiling_for(row.get("model_name"), chained=chained, budget=budgets.get(lane_of(row.get("model_name")))), base)
        box = _adapt(row).get("box")                            # the planner's own decision for this row, written with it (`writer.box_head`)
        low = min(base, float(state.get("hang") or base))      # a row the hang timeout took under its base stays there
        carried_timeout = max(low, min(ceiling, float(timeout)))
        if box:                                                # a boxed row is cut at its box, whatever the previous row's timeout was
            carried_timeout = min(carried_timeout, float(box))
        elif state.get("box"):                                 # the box is gone: the row starts from its own timeout, not from the box it had
            carried_timeout = base
        row["litellm_params"]["timeout"] = int(round(carried_timeout))
        merged = dict(state, base=int(round(base)))
        merged.pop("box", None)                                # the previous row's box and cut are not this row's (a fresh one stays: `_set_adapt` merges)
        merged.pop("cut", None)
        _set_adapt(row, **merged)
        carried += 1
    return carried


# --- the spend log ----------------------------------------------------------------------------------------

def database_url(path=None):
    """DATABASE_URL from the gateway's environment file, or None. Never printed."""
    try:
        with open(path or ENV_FILE, encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("DATABASE_URL="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return None


# `startTime` is naive UTC (the proxy writes UTC; the database session runs local time), so every window is
# anchored to `now() at time zone 'UTC'`. Only rows that name a deployment (`model_id`) and a provider route
# (`model` has a `/`): the log also holds alias rows. A failure row has no usable duration, so successes
# carry the latency and only Timeout-class failures are counted.
# One answering link's own seconds. `chain_deadline` stamps `spend_logs_metadata.rig_link_start` (epoch) on every attempt; the row's
# `startTime` is the request's, so without it a fallback's time includes every link before it. A row with no stamp (older rows,
# a call that bypassed the router) falls back to the request's duration; a stamp that reads longer than the request is ignored.
# `<link>` in the queries below is this expression. model-reliability's `_latency` query carries the same one.
LINK_SECONDS = (
    r"""least(extract(epoch from ("endTime" - "startTime")), coalesce(case when metadata->'spend_logs_metadata'->>'rig_link_start' ~ '^[0-9]+([.][0-9]+)?$' """
    r"""then greatest(0, extract(epoch from "endTime") - (metadata->'spend_logs_metadata'->>'rig_link_start')::float8) end, """
    r"""extract(epoch from ("endTime" - "startTime"))))""")
# A "success" that is no answer. LiteLLM (1.99) logs a streamed call whose client hung up as status `success` with error class `ClientDisconnected`
# (499) and the tokens it had: measured 2026-10-26 on one gateway, 735 such rows in 7 days with 3 tokens or fewer, the room's client gone at ~300 s. Who
# is to blame is the link that HELD the call: the row's deployment when its own seconds (<link>) are at least HANG_FLOOR and HUNG_SHARE of the request's
# (it was open for most of the wait and gave nothing: a hang, counted as a timeout); otherwise an earlier link spent the clock - in those 735 rows the
# row's link had been open 13 s of 305 s on average, opened when the head's 300 s timeout ran out - and the row says nothing about this deployment, so it
# is no sample at all (`rig_failed_links` names the link that did spend it). A completed answer of 3 tokens or fewer to a question of 2000 or more,
# from a text model, is EMPTY (measured the same week: one route returned 0 tokens to 152 room-sized questions in a few seconds each). The markers of a
# model whose answers are not text are model-health's (`NON_CHAT`). So is a completed answer that is a tool call written as text instead of `tool_calls`
# (`strip_thinking` stamps the row `rig_text_tool_call`): whatever its size, it left the caller nothing to run.
HUNG_SHARE = 0.5
TEXT_CALL_SQL = "coalesce(metadata->'spend_logs_metadata'->>'rig_text_tool_call', '') = 'true'"
NON_CHAT = ("whisper", "transcribe", "embed", "image", "rerank", "tts", "audio")
GONE_EMPTY_SQL = ("""(coalesce(metadata->'error_information'->>'error_class', '') = 'ClientDisconnected' """
                  """and coalesce(completion_tokens, 0) <= 3)""")
HELD_SQL = ("""((<link>) >= %g and (<link>) >= %g * extract(epoch from ("endTime" - "startTime")))"""
            % (HANG_FLOOR, HUNG_SHARE)).replace("<link>", LINK_SECONDS)
EMPTY_SQL = ("""((coalesce(completion_tokens, 0) <= 3 and coalesce(prompt_tokens, 0) >= 2000 or %s) and model !~* '(%s)' """
             """and coalesce(metadata->'error_information'->>'error_class', '') <> 'ClientDisconnected')""" % (TEXT_CALL_SQL, "|".join(NON_CHAT)))
# The attempts that failed before the one that ended a request (`chain_deadline._stamp_failed_link`), one row each.
FAILED_LINKS_FROM = (""""LiteLLM_SpendLogs", jsonb_array_elements(case when jsonb_typeof(metadata::jsonb->'spend_logs_metadata'->'rig_failed_links') = 'array' """
                     """then metadata::jsonb->'spend_logs_metadata'->'rig_failed_links' else '[]'::jsonb end) link""")
# A timeout the gateway made itself is no failure of the deployment: the chain's budget had shortened the attempt's timeout (`rig_capped` on the row,
# `capped` on a stamped link), or the planner's time-box cut the lane's head (`rig_box_cuts` on the request names the model). The box is a trade the
# planner chose - lose the tail, reach the next link sooner - and `evidence.timebox` already weighs its cuts; counted again as failures here they marked
# the boxed head failing and rested its route (measured 2026-10-25..31 on one gateway: 459 box cuts of one head, every one also a failed link; the
# replay of the week gave its strong lane 12 h failing and the route 10.5 h resting; without the gateway's own cuts, 0 h and 0.5 h). One rule for
# `latency_plan` (the failing mark, the slow flag) and `model-health` (the rest): they measure the deployment's answers.
BOX_CUTS_OF_ROW = ("""jsonb_array_elements(case when jsonb_typeof(metadata::jsonb->'spend_logs_metadata'->'rig_box_cuts') = 'array' """
                   """then metadata::jsonb->'spend_logs_metadata'->'rig_box_cuts' else '[]'::jsonb end)""")
OWN_CUT_ROW_SQL = ("""(coalesce(metadata->'spend_logs_metadata'->>'rig_capped', '') = 'true' """
                   """or exists (select 1 from %s cut where cut->>'model' = model))""" % BOX_CUTS_OF_ROW)
OWN_CUT_LINK_SQL = ("""(coalesce(link->>'capped', '') = 'true' """
                    """or exists (select 1 from %s cut where cut->>'model' = link->>'model'))""" % BOX_CUTS_OF_ROW)
RECENT_SQL = """
select coalesce(json_agg(json_build_array(model, at, seconds, lane, kind)), '[]'::json) from (
  select model, extract(epoch from "startTime")::float8 at,
         case when status = 'success' and not <gone> and not <empty> then (<link>)::float8 end seconds,
         regexp_replace(coalesce(model_group, ''), '-fb[0-9]+$', '') lane,
         case when status = 'success' and <empty> then 'empty' when status = 'success' and not <gone> then 'ok' else 'timeout' end kind
  from "LiteLLM_SpendLogs"
  where "startTime" > (now() at time zone 'UTC') - interval '%(seconds)d seconds'
    and coalesce(model_id, '') <> '' and position('/' in model) > 0
    and ((status = 'success' and not (<gone> and not <held>))      -- a client gone while another link held the call is no sample
         or (metadata->'error_information'->>'error_class' in (%(classes)s)
             and not <own_cut_row>))                                -- not a chain-budget cap, not a cut at the box
  union all
  select link->>'model', extract(epoch from "startTime")::float8, null::float8,
         regexp_replace(coalesce(link->>'group', ''), '-fb[0-9]+$', ''), 'timeout'
  from <failed_links>
  where "startTime" > (now() at time zone 'UTC') - interval '%(seconds)d seconds'
    and link->>'error' in (%(classes)s) and not <own_cut_link> and position('/' in coalesce(link->>'model', '')) > 0
) t
""".replace("<gone>", GONE_EMPTY_SQL).replace("<held>", HELD_SQL).replace("<empty>", EMPTY_SQL).replace(
    "<failed_links>", FAILED_LINKS_FROM).replace("<own_cut_row>", OWN_CUT_ROW_SQL).replace("<own_cut_link>", OWN_CUT_LINK_SQL).replace(
    "<link>", LINK_SECONDS)
MEDIAN_SQL = """
select coalesce(json_object_agg(model, json_build_array(n, med, p90)), '{}'::json) from (
  select model, count(*) n,
         percentile_cont(0.5) within group (order by <link>) med,
         percentile_cont(0.9) within group (order by <link>) p90
  from "LiteLLM_SpendLogs"
  where "startTime" > (now() at time zone 'UTC') - interval '24 hours' and status = 'success' and not <gone> and not <empty>
    and coalesce(model_id, '') <> '' and position('/' in model) > 0
  group by 1) t
""".replace("<gone>", GONE_EMPTY_SQL).replace("<empty>", EMPTY_SQL).replace("<link>", LINK_SECONDS)
# The same successes per (deployment, lane): the lane is the request's `model_group` without its `-fbN` link suffix,
# so `strong` and `strong-fb1` ... are one. A deployment is fast in one lane and slow in another (its hang timeout is
# per lane), and a row carries no lane in the log's `model` column. `-- per-lane` marks the query for the golden stub.
LANE_SQL = """-- per-lane
select coalesce(json_object_agg(model, lanes), '{}'::json) from (
  select model, json_object_agg(lane, json_build_array(n, p90)) lanes from (
    select model, regexp_replace(model_group, '-fb[0-9]+$', '') lane, count(*) n,
           percentile_cont(0.9) within group (order by <link>) p90
    from "LiteLLM_SpendLogs"
    where "startTime" > (now() at time zone 'UTC') - interval '24 hours' and status = 'success' and not <gone> and not <empty>
      and coalesce(model_id, '') <> '' and position('/' in model) > 0 and coalesce(model_group, '') <> ''
    group by 1, 2) t
  group by 1) u
""".replace("<gone>", GONE_EMPTY_SQL).replace("<empty>", EMPTY_SQL).replace("<link>", LINK_SECONDS)


def _psql(url, sql):
    # The URL carries the password: it goes to psql through the environment (PG*), never on the command line, where
    # `ps` would show it to every user of the host.
    from urllib.parse import unquote, urlparse
    parts = urlparse(url)
    env = dict(os.environ)
    for name, value in (("PGHOST", parts.hostname), ("PGPORT", parts.port), ("PGUSER", unquote(parts.username or "")),
                        ("PGPASSWORD", unquote(parts.password or "")), ("PGDATABASE", (parts.path or "/").lstrip("/"))):
        if value:
            env[name] = str(value)
    done = subprocess.run(["psql", "-X", "-At", "-c", sql], capture_output=True, text=True, timeout=60, env=env)
    if done.returncode != 0:
        raise RuntimeError("psql failed (exit %d)" % done.returncode)       # the message could carry the URL
    return json.loads(done.stdout.strip() or "null")


def build_stats(recent_rows, medians, lanes=None):
    """stats for `adapt_cfg` from the queries' rows: [model, epoch, seconds-or-null, lane, kind] (lane and kind optional),
    {model: [n, med, p90]} and {model: {lane: [n, p90]}}. `kind` `empty` (an answer of 3 tokens or fewer to a long question) is a failure of the
    lane's failing mark, never a timeout: it does not grow the row's timeout or mark the route slow."""
    stats = {}
    for entry in recent_rows or []:
        model, epoch, seconds = entry[0], entry[1], entry[2]
        row = stats.setdefault(str(model), {"ok": [], "timeouts": [], "median24": None, "n24": 0})
        info = row.setdefault("lanes", {}).setdefault(str(entry[3]), {"ok": [], "fail": []}) if len(entry) > 3 and entry[3] else None
        if seconds is None:
            empty = len(entry) > 4 and entry[4] == "empty"
            if not empty:
                row["timeouts"].append(float(epoch))
            if info is not None:                     # the lane of a failure is kept too: the failing mark is per (lane, deployment)
                info.setdefault("fail", []).append(float(epoch))
                if not empty:                        # ...and which of them ran out the call's time (the mark's timeout leg)
                    info.setdefault("timeouts", []).append(float(epoch))
        else:
            row["ok"].append((float(epoch), float(seconds)))
            if info is not None:
                info["ok"].append((float(epoch), float(seconds)))
    for model, by_lane in (lanes or {}).items():
        row = stats.setdefault(str(model), {"ok": [], "timeouts": [], "median24": None, "n24": 0})
        for lane, pair in (by_lane or {}).items():
            info = row.setdefault("lanes", {}).setdefault(str(lane), {"ok": []})
            info["n24"] = int(pair[0])
            info["p90_24"] = float(pair[1]) if pair[1] is not None else None
    for model, pair in (medians or {}).items():
        row = stats.setdefault(str(model), {"ok": [], "timeouts": [], "median24": None, "n24": 0})
        row["n24"], row["median24"] = int(pair[0]), (float(pair[1]) if pair[1] is not None else None)
        row["p90_24"] = float(pair[2]) if len(pair) > 2 and pair[2] is not None else None
    return stats


def load_stats(url=None, now=None, run=_psql, window=0):
    """The last QUIET seconds (or `window`, when longer) and the 24 h medians from the spend log. Read-only; raises on any failure so the
    caller leaves the config exactly as it was."""
    url = url or database_url()
    if not url:
        raise RuntimeError("no DATABASE_URL in %s" % ENV_FILE)
    classes = TIMEOUT_CLASSES_SQL
    recent = run(url, RECENT_SQL % {"seconds": int(max(QUIET, window)) + 60, "classes": classes})     # `window`: the failing mark's, when a policy makes it longer than the slow flag's evidence
    return build_stats(recent, run(url, MEDIAN_SQL), run(url, LANE_SQL))
