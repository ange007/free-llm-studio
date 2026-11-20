"""`rigcore.common.ladder` - the escalation ladder of a rejected task, as pure rules (no I/O, HOST_SAFE).

Owner decision 2026-10-12 (docs/research/2026-10-12-rejected-task-ladder.md), one ladder for every task:

    code    the first attempt runs on the code lane (fast);
    strong  after the review REJECTS the work (a counted `changes` verdict), the next attempt - the fix round or its heir - runs on
            the `strong` lane, slow or not, with a client timeout derived from that lane's measured latency (`rung_timeout`);
    split   when the strong attempt is rejected too, the task is cut into stages (the splitter, `rigcore.split`) and the work goes on
            on the stages - each stage climbs the same ladder;
    last-chance  a STAGE (never a whole task) whose code and strong attempts were both rejected gets ONE attempt on the `last-chance` lane
            (owner, 2026-10-12) - only while the money rules allow it today (the lane is listed and its daily USD ceiling is not spent; the
            gateway's gate and the paid purse's pacing refuse the rest at call time). No money, or a refused switch: it is parked at once and the
            reason is said. A lane that failed a task once never gets it again, so a rejected last-chance attempt parks too;
    park    a STAGE whose own ladder ends is not split again: it is parked for the owner (`rigcore.common.parked`).

Owner decision 2026-10-24 ("a stage that burns rooms is split again, not reopened, and not handed to the owner") amends `park`: a stage whose
ladder ends - every rung rejected, out of steps on its last rung, the action budget (`handover.end_over_action_budget`), the same finding
again (`common.attempts`, `parked.should_park`) - is cut once more into smaller stages by the same splitter, each with its own check
(`end_rung`: `split`). Bounded by the depth of the cut (`CUT_DEPTH_MAX`: a task is cut, a stage once more, a stage of a stage never), counted
on the task files' `parent:` chain (`cut_depth`, `parked.stage_depth`), never on the id: only past it, or when the splitter cannot cut the file
(`parked.cut_state`), is the stage parked for the owner.

Owner decision 2026-11-20 (independent review of the split rules, 14 days to 2026-11-20): first-level stages merged 86% (200 of 233), stages of
stages 51% (83 of 162) and took 23 of the 32 stall cuts. The depth is now ONE cut (`cut_depth_max`, setting `lifecycle.cut_depth_max`, default 1):
a first-level stage whose ladder ends - after the lane switch of `handover.switch_before_end` - is parked (the final attempt and the owner card of
`parked`), never cut again. Past the last cut a stage's ladder holds the one money rung (`money_rung`), as a stage of a stage's did.

Owner decision 2026-10-21 ("a smart ladder"), extended 2026-10-22, amends these things and leaves the rest standing:

    out of steps  a room that ends at its step limit with no result (`MaxIterationsReached`, `out_of_steps`) is a failure of the lane it ran
            on, credited like a counted rejection (`steps_out_credit`, then `credit_failures` through `lanes.rotate_worker`): the next attempt -
            heir, fix round or a new room - goes up the ladder. Not counted: a room interrupted by infra (a gateway or canvas restart, the planned
            reboot - they end on another code), one the operator stopped, one whose task merged through another room, one that already has an
            approved review. A lost tool call (`common.calltext`) is the model's fault and moves to the next link of the same lane: unchanged;
    by size  the first rung follows the work's size, from data (`rigcore.scout.work_size`: the lines of the files the task or stage must change,
            and the kind of its check): small -> `code` (as before), medium -> `strong` as the FIRST rung, large -> split (as before). The
            scout policy holds the thresholds and the lane names; the route is written into the task file as `lane:` (the scout for a task,
            the dispatcher or the splitter for a stage - never over an author's own `lane:`) and `first_rung` reads it. Money is untouched: the
            first rung is never `last-chance` or `plan-paid` (`routable`). A STAGE that starts on `strong` has no `code` rung under it, so it gets
            a second FREE strong-class attempt before its one `last-chance` one: `strong`, another free strong-class lane the gateway lists (a peer
            served by the same model is skipped), `last-chance` (`build_ladder`; owner, 2026-10-22). A stage that starts on `code` is unchanged.
    complexity  beside the size, the scout (a task) and the splitter (a stage) rate the change `low|medium|high` (`complexity:` and `complexity_why:` in the
            task file); the route is the larger of the size route and the complexity's (`scout._max_route`), and medium or high work is planned by
            a strong completion before its first room, again after each failed rung (`rigcore.roomplan`).

The rung is decided here and nowhere else: `next_step` reads the failures on record (`model_failures`, credited per lane by
`credit_failures`) and answers the lane of the next attempt, or `split`/`park` when no lane is left. The stateful half (the goal record,
`switch_and_verify`, the park) is `rigcore.lanes`; where a task STARTS is `first_rung`/`first_lane` below. Lanes are roles (`lane_roles`:
`code` ranks speed first, `strong` may be slow), never providers or models. Sizing - which tasks are split BEFORE their first dispatch -
lives in `rigcore.split.estimate`, not here.
"""
import math
import re

import rigcore.common.laneroles as _laneroles
import rigcore.common.taskfile as _taskfile
import rigcore.common.taxonomy as _taxonomy

STRONG_LANE = _laneroles.STRONG
PAID_LANE = _laneroles.PAID
LAST_CHANCE_LANE = _laneroles.LAST_CHANCE      # the pay-as-you-go queue: reached only by an explicit switch, never by the automatic ladder
RUNG_KEY_WHY = "the pay-as-you-go lane runs on the ladder's own key"     # why a room provisioned onto the last-chance lane has no key of its own (`dispatch.provision_room`): its spend is on the rung key, by room
KEY_REFUSED = "key_refused"           # a goal-record field, never a tag: why a room of NO task got no key of its own (`dispatch.room_keyed_fields`); given a task later, it is keyless, never read by a guessed alias
KEY_STAMP = "key_stamp"               # a goal-record field: the room was made by a rig that writes `keyed` or `key_refused` on every room it makes; only a room WITHOUT it (older) is read by a derived alias (`budget._with_keys`)
KEY_STAMP_VERSION = 1
LEGACY_STRONG = _laneroles.LEGACY_STRONG        # what stands in for `strong` on a gateway that does not have it yet
FAILED_ROUNDS_PER_SWITCH = 1          # one counted rejection moves the next attempt up a rung
MODEL_FAIL_LIMIT = 1                  # a lane that failed the task once never gets it again
RUNG_CODE, RUNG_STRONG, RUNG_SPLIT, RUNG_PARK = "code", "strong", "split", "park"
RUNG_LAST = "last-chance"
TIMEOUT_MARGIN = 1.5                  # the strong rung's client timeout is this many times the lane's slowest measured head
TIMEOUT_CEILING = 900.0
TIMEOUT_STEP = 30                     # the timeout is rounded up to this many seconds               # never above the longest per-call cap a lane has (`lead`'s 900 s)
_STAGE_ID = re.compile(r"-s\d+(?:-|$)")


def base_lane(name):
    """A gateway lane name from whatever the canvas reports: no provider prefix, no `-fbN` link suffix."""
    return re.sub(r"-fb\d+$", "", str(name or "").split("/")[-1])


def is_stage(task):
    """Whether a task id is a stage file of the splitter (`<task>-s<N>-<slug>`): its ladder has the money rung (`build_ladder`)."""
    return bool(_STAGE_ID.search(str(task or "")))


CUT_DEPTH_MAX = 1                     # (the default of `lifecycle.cut_depth_max`) cuts above a task that still allow one more: a task (0) is cut, a stage (1) never
CUT_DEPTH_SETTING = "lifecycle.cut_depth_max"
PARENT_RECUT_DEPTH = 2                # a stage this deep (a stage of a stage, cut under the old bound of 2) re-cuts its parent once (`parked.stage_parent`)
ENDED_BY_REPEAT = "repeat"            # `ladder_state.by` of a room ended because two rooms failed the same way (`parked.should_park`), not by a rejection
CHAIN_MAX = 8                         # `parent:` links `cut_depth` follows at most (a loop in the files ends there)


def cut_depth(task, parent_of=None):
    """How many cuts of the splitter lie above `task`: `t` 0, a stage of `t` 1, a stage of that stage 2. Read from the task files' `parent:` chain:
    `parent_of(id)` answers the `parent:` a task file names ("" for none, or a file that cannot be read - `parked.stage_depth` reads them). A link is a
    cut when the child is a stage of its parent (`<parent>-s<N>-...`: what the splitter and a person cutting by hand write); any other child of a `parent:`
    (a review's `-improvements` follow-up) stands at its parent's depth. Never the `-s<N>` marks of the id itself: the planner's slug may echo its
    parent's id (`...-s5-efi-validation-errors-on-mount-s1-red-mo`, 2026-11-05: a first cut read as two). Only where the chain stops at a file with no
    `parent:` (a task, or a stage file written before the splitter wrote one) - or with no reader at all (`parent_of` None) - are that id's marks counted."""
    depth, here, seen = 0, str(task or ""), set()
    for _link in range(CHAIN_MAX if parent_of is not None else 0):
        parent = str(parent_of(here) or "").strip()
        if not parent or parent == here or parent in seen:
            break
        seen.add(here)
        depth += 1 if re.match(r"^%s-s\d+(?:-|$)" % re.escape(parent), here) else 0
        here = parent
    return depth + len(_STAGE_ID.findall(here))


def cut_depth_max():
    """The cuts above a task under which it may still be cut (setting `lifecycle.cut_depth_max`: 1 - a task is cut, its stages never; 2 - the old rule, a
    stage once more). `CUT_DEPTH_MAX` when the store cannot be read."""
    try:
        import rigcore.common.settings as _settings         # at call time: this module stays free of I/O to import
        return int(_settings.get(CUT_DEPTH_SETTING))
    except Exception:                                       # noqa: BLE001 - the default
        return CUT_DEPTH_MAX


def cuttable(task, depth=None):
    """True while the cuts above `task` (`depth`, the caller's `parked.stage_depth`; `cut_depth(task)` with no reader when not given) are under
    `cut_depth_max()`: the bound that keeps a re-split from recursing. What the FILE allows is `parked.cut_state`, which asks this first."""
    return (cut_depth(task) if depth is None else int(depth)) < cut_depth_max()


CONSENT_SETTING = "lifecycle.stage_paid_needs_consent"


def stage_paid_needs_consent():
    """True while a first-level stage's paid rung waits for the owner's yes (setting `lifecycle.stage_paid_needs_consent`, default on)."""
    try:
        import rigcore.common.settings as _settings         # at call time: this module stays free of I/O to import
        return bool(_settings.get(CONSENT_SETTING))
    except Exception:                                       # noqa: BLE001 - the default: ask
        return True


def consent_needed(task, depth=None):
    """True when the money rung of `task` is the owner's to allow (owner, 2026-11-20): a stage past the last cut that is NOT a stage of a stage - under
    the one-cut bound a first-level stage, which never had a money rung before - while the setting is on. A whole task (always cuttable) and a deeper
    stage keep the rule they had."""
    if cuttable(task, depth):
        return False
    return (cut_depth(task) if depth is None else int(depth)) < PARENT_RECUT_DEPTH and stage_paid_needs_consent()


def money_rung(task, depth=None, consent=None):
    """Whether a task's ladder holds the one `last-chance` (money) attempt: only a stage the splitter can no longer cut (`cuttable`). A stage that can
    still be cut is cut first - a task its rooms could not do is mostly too big, and the money attempt burned on it too (owner, 2026-10-24: "re-split
    first"). A first-level stage holds it only with the owner's consent (`consent_needed`; `consent` True - the caller read the owner's yes, or
    plans the ladder while the question is open). The one answer `build_ladder`'s callers, `free_lanes` and `next_step` read."""
    if cuttable(task, depth):
        return False
    return bool(consent) if consent_needed(task, depth) else True


def end_rung(task, depth=None):
    """The rung a task's ladder ends on: `split` while a cut is allowed (`cuttable`: a task, or a stage whose rooms burned - owner 2026-10-24),
    `park` past that - which is the owner's card only after its parent was cut once more (owner, 2026-11-03: `parked.recut_state`, `lanes.end_ladder`).
    The one answer `next_step` and the room endings of `handover` give."""
    return RUNG_SPLIT if cuttable(task, depth) else RUNG_PARK


_LANE_RE = re.compile(r"^[a-z][a-z0-9]{1,20}$")
_NEVER_ROUTED = (PAID_LANE, LAST_CHANCE_LANE, "lead")      # money and the presiding lane are never a scout's pick


def routable(lane):
    """`lane` as a lane a first attempt may be routed to, or "": a plain lane name that is not the paid, last-chance or presiding lane
    (money is never a first rung, whoever asks) and that the planner's published roles do not refuse (`laneroles.not_routable`: `rooms: false`
    or `paid_by_design: true`, so a lane such as `vision` is out by what it IS, not by its name). The name denylist stays as the answer when
    guard.json is unreadable or does not publish the lane. The one test of it: `routed_lane` and the scout policy's lane names both ask it."""
    lane = str(lane or "").strip().lower()
    if not _LANE_RE.match(lane) or lane in _NEVER_ROUTED or _laneroles.not_routable(lane):
        return ""
    return lane


def routed_lane(text):
    """The lane a scout wrote into the task's front matter (`lane: fast`), or "". Only a routable lane (`routable`); the caller still
    checks the gateway serves it."""
    return routable(_taskfile.field(text, "lane"))


def first_rung(text):
    """(lane, why): the lane a task's first attempt runs on - a lane the task file routes it to (`lane:` in the front matter: the scout's
    route for a medium task, the dispatcher's or the splitter's for a medium stage, by the size of the work - `rigcore.scout.work_size`), else
    the code lane. A large task is not a reason for a stronger first rung: it is split before its first dispatch (`rigcore.split`)."""
    routed = routed_lane(text)
    if routed:
        return routed, "the task file routes this task to lane %s" % routed
    if _taxonomy.heavy_first(_taskfile.parse(text)[0] if str(text or "").lstrip().startswith("---") else {}) and routable(STRONG_LANE):
        # the shared taxonomy's `difficulty: heavy` (`common.taxonomy.heavy_first`): an author's heavy or one measured from facts starts on the strong rung; a heavy only the scout model said (`difficulty_source: model`) changes no lane;
        # light and normal keep today's rules above. The lane the file routes to wins (an author's `lane:` is explicit), and the reason is kept for the card.
        return STRONG_LANE, "the task is heavy (difficulty: heavy): first attempt on the %s lane" % STRONG_LANE
    return DEFAULT_WORK_LANE, "first attempt on the %s lane (rung %s)" % (DEFAULT_WORK_LANE, RUNG_CODE)


STRONG_CLASS = (STRONG_LANE, LEGACY_STRONG)       # the free lanes of the strong rung (`attempts.lane_rank`)


# ---------------------------------------------------------------------------------------------- the one reader of a price class
#
# What a call may cost is the planner's word, stamped on each deployment (`model_info.price_class`, core `identity.price_class`: free | included | priced |
# unknown) - never the name of a provider or of a lane. This is the ONE rig reader of it; `gateway.litellm_tiers` (every row's `price_class`, `free`, `paid`),
# `lane_is_free`, `laneread.router_lane_is_free` and the money guards of the ladder, the heir, the reviewer, an agent's switch and Telegram all read it here.
# For a MONEY rule only `free` is free: `included` is a subscription's purse (paced, few high-value calls - not a room's step lane), `priced` is money and
# `unknown` is read as money (an unsure answer must not be taken for a free one).
FREE, INCLUDED, PRICED, UNKNOWN = "free", "included", "priced", "unknown"
PRICE_CLASSES = (FREE, INCLUDED, PRICED, UNKNOWN)


def deployment_class(info):
    """`free` | `included` | `priced` | `unknown` of a deployment, from its `model_info` as the gateway lists it (`/model/info`) or the router config holds it.

    The stamp is the word: `model_info.price_class`, when it is one of `PRICE_CLASSES`. A row with no stamp (written before the planner stamped, or by hand) is
    read by what it says positively: a price above zero in its cost fields is `priced`, `model_info.free` true is `free`; anything else is `unknown` - zero cost
    fields alone prove nothing, an included (subscription) row and a pay-as-you-go one are written at zero too. The name of a provider is no evidence either way."""
    info = info if isinstance(info, dict) else {}
    stamped = info.get("price_class")
    if isinstance(stamped, str) and stamped in PRICE_CLASSES:
        return stamped
    costs = [info.get(key) for key in ("input_cost_per_token", "output_cost_per_token")]
    if any(isinstance(c, (int, float)) and not isinstance(c, bool) and c > 0 for c in costs):
        return PRICED
    return FREE if info.get("free") is True else UNKNOWN


def deployment_is_free(info):
    """True only when a deployment is `free` by `deployment_class`: the planner's stamp, or its positive `free` flag. Included, priced and unknown are money."""
    return deployment_class(info) == FREE


def row_class(row):
    """`deployment_class` of a `gateway.litellm_tiers` row: its `price_class`; a row made before that key existed (or by hand) is `free` only when its `free` flag is
    true and it is not flagged `costs`, else `unknown`."""
    row = row if isinstance(row, dict) else {}
    stamped = row.get("price_class")
    if isinstance(stamped, str) and stamped in PRICE_CLASSES:
        return stamped
    return FREE if row.get("free") is True and not row.get("costs") else UNKNOWN


def lane_is_free(rows, lane):
    """True when the gateway lists `lane` (`rows`: `gateway.litellm_tiers`, one row per deployment, a fallback link is `<lane>-fbN`) and EVERY one of its
    deployments is `free` (`row_class`). A lane is free for a money rule only when everything it can reach is: one included, priced or unknown row among free ones
    is a lane a call can still fall through to money on."""
    own = [r for r in rows or [] if base_lane(r.get("alias")) == base_lane(lane)]
    return bool(own) and all(row_class(r) == FREE for r in own)


def build_ladder(own, strong=STRONG_LANE, stage=False, peers=(), money=None):
    """The lanes a task's worker moves along: its own (first) lane, then `strong`; when `money` (`money_rung(task)`: a stage the splitter can no
    longer cut; `None` reads `stage`) then `last-chance`, the one money attempt (owner, 2026-10-12; only past the last cut since 2026-10-24). A
    whole task, and a stage that can still be cut, never has it: what follows `strong` there is the split, then the owner.

    A STAGE whose first rung is already the strong rung (the size or the complexity of its work routed it there, owner 2026-10-21/22) has no `code`
    rung under it, so it gets a second FREE attempt before the money one: the other strong-class lanes in `peers` (the caller passes the ones the gateway
    lists, free and different from `own`; a peer served by the model the first rung failed on is skipped by `pick_lane` as no escalation):
    `strong`, a peer, then `last-chance`. A stage that starts on `code` keeps `code`, `strong`, `last-chance`."""
    own = base_lane(own)
    if own in (PAID_LANE, LAST_CHANCE_LANE):
        return [own]                          # a room put there by hand has nothing above it
    lanes = [own] if own == strong or not strong else [lane for lane in (own, strong) if lane]
    if stage and own == strong:
        lanes += [base_lane(p) for p in peers if base_lane(p) in STRONG_CLASS and base_lane(p) not in lanes]
    return lanes + [LAST_CHANCE_LANE] if (stage if money is None else money) else lanes


def free_lanes(lanes, task="", depth=None, consent=None):
    """`lanes` of an old or a new record without the pay-as-you-go ones - except `last-chance` where it is a rung (`money_rung`)."""
    keep_last = money_rung(task, depth, consent)
    return [l for l in lanes or [] if l not in (PAID_LANE, LAST_CHANCE_LANE) or (keep_last and l == LAST_CHANCE_LANE)]


def rung_label(lanes, target):
    """`code>strong>last-chance`: the rungs walked to reach `target`, for the gateway's spend row of the money lane."""
    lanes = list(lanes or [])
    return ">".join(lanes[:lanes.index(target) + 1]) if target in lanes else str(target)


def credit_failures(failures, attributed, failed_total, lane):
    """(failures, attributed) after crediting every failed round not yet credited to `lane` - the lane the
    room was on, because only `rotate_worker` ever changes it, so all uncredited rounds ran there."""
    failures = {k: int(v) for k, v in (failures or {}).items()}
    fresh = max(0, int(failed_total) - int(attributed or 0))
    if lane and fresh:
        failures[lane] = failures.get(lane, 0) + fresh
    return failures, max(int(attributed or 0), int(failed_total))


STEPS_OUT_KEY = "steps_out"           # the goal record's stamp: this room ended at its step limit and the lane it ran on was credited with a failure


STEPS_OUT_SKIPPED = "steps_out_skipped"       # the stamp of a room whose end was judged an infra end (`common.infraend`): no failure credited, not judged again


def steps_out_credit(row, task_done=False, infra=""):
    """`(counts, why)`: whether a room that ended at its step limit with no result (`MaxIterationsReached`: the caller has read that, from the
    room's own last error) is a failure of the lane it ran on, credited like a counted rejection (owner, 2026-10-21). `row` is its goal record;
    `task_done` is the caller's word that the task is over (its file is under done/, or another room merged AFTER this room began); `infra` is the
    sentence `common.infraend` gave when the room's end was its lane's or the gateway's fault (a dead lane, a room the audit holds, mostly LLM errors), else "".

    The one reading of that ending: heir, fix round and new room all start from the record this credit writes (`lanes.rotate_worker`). Not counted:
    a room already credited (`steps_out`) or cut by the calls ceiling (`ceiling_cut`, credited the same way); a merged room or a finished task;
    one the operator stopped (`operator_stopped`); one handed over (its heir carries the task) or whose task is parked; one whose own review
    approved it (`review_ok`: it has a result). An end caused by infra (a gateway or canvas restart, the planned reboot) is never this one - it
    ends on another error code - and a tool call written as text (`common.calltext`) is the model's fault and moves to the next link of the same lane."""
    row = row or {}
    if infra:
        return False, infra
    for key, why in ((STEPS_OUT_KEY, "already credited"), (STEPS_OUT_SKIPPED, "judged an infra end already"), ("ceiling_cut", "cut by the calls ceiling, credited as such"), ("merged", "merged"),
                     ("operator_stopped", "stopped by the operator"), ("handed_over", "handed over to its heir"),
                     ("task_parked", "its task is parked for the owner"), ("review_ok", "its own review approved it")):
        if row.get(key):
            return False, why
    if task_done:
        return False, "its task is over (merged through another room, or in done/)"
    return True, "the room ran out of steps with no result"


HISTORY_KEY = "ladder_history"
LADDER_KEYS = ("model_ladder", "model_failures", "model_attributed", "ladder_state", "model_failed_families")


def split_record(row):
    """`(own, history)`: the ladder record of a goal record, as the room's OWN (`LADDER_KEYS` of the room itself) and the HISTORY of the rooms
    before it. An heir starts with an empty ladder of its own; what its predecessors' ladders held is kept under `ladder_history` (same keys,
    failures summed along the chain), shown by the panel and read where the TASK's record is wanted (`task_view`), and never counted as the
    heir's own rejections (2026-10-18, pie-js-32-s2: a carried `changes` and carried failures spent the last-chance rung and parked the task
    on a rejection the heir never got).

    A record made before the split has no `ladder_history`: an heir (`inherit_of`) with ladder keys holds them because it was CARRIED them,
    so they are its history and its own ladder is empty - read as such with no migration script. The first decision on it writes the history."""
    row = row or {}
    keys = {k: row[k] for k in LADDER_KEYS if row.get(k)}
    hist = row.get(HISTORY_KEY)
    if isinstance(hist, dict):
        return keys, hist
    if row.get("inherit_of"):
        return {}, keys
    return keys, {}


def fold_history(row, cid=""):
    """The `ladder_history` of an heir of the room `row`: the predecessor's own ladder record added to the history it already had. Failures are
    summed per lane, the credited-rounds mark is the larger (it is a running total), the ladder and the state are the newest known, the
    families of the models that failed the task are collected. `cid` names the predecessor."""
    own, hist = split_record(row)
    failures = {}
    for part in (hist.get("model_failures"), own.get("model_failures")):
        for lane, n in (part or {}).items():
            failures[str(lane)] = failures.get(str(lane), 0) + int(n or 0)
    families = []
    for fam in list(hist.get("model_failed_families") or []) + list(own.get("model_failed_families") or []):
        if fam and fam not in families:
            families.append(fam)
    out = {"model_failures": failures, "model_attributed": max(int(own.get("model_attributed") or 0), int(hist.get("model_attributed") or 0)),
           "model_failed_families": families, "from": str(cid or "")[:8]}
    for key in ("model_ladder", "ladder_state"):
        if own.get(key) or hist.get(key):
            out[key] = own.get(key) or hist.get(key)
    return out


def task_view(row):
    """`row` as the TASK's ladder record: the failures of its predecessors and its own added up, the credited rounds the larger, the ladder and
    state its own when it has them, else the history's. For readers that ask where the task stands (`reached_lane`, `state_of`, the dispatcher's
    start lane); the decision after a rejection (`lanes.rotate_worker`) counts the room's own ladder only. A room with no history is returned as is."""
    own, hist = split_record(row)
    if not hist:
        return row
    merged = fold_history(row)
    view = dict(row or {})
    view.update({k: merged[k] for k in ("model_failures", "model_attributed") if k in merged})
    for key in ("model_ladder", "ladder_state"):
        if key in merged:
            view[key] = merged[key]
    return view


def failed_with_repeats(failed, bumps):
    """The failed-round count the ladder reads when `bumps` review rounds came back with a finding an earlier round already raised: a repeat
    means the current rung cannot fix that finding, so each one counts as one more failed round (`FAILED_ROUNDS_PER_SWITCH` rounds are a rung)."""
    return int(failed) + max(0, int(bumps or 0)) * FAILED_ROUNDS_PER_SWITCH


def same_served_model(served, lane, current, avoid=()):
    """True when `lane` is not the lane the room is on and the model that mostly serves it (24 h, from the gateway's spend log:
    `served` is {lane: model family}) is the model that mostly serves `current` - or one of `avoid`, the model families the room's
    PREDECESSORS failed the task on (`history_of(row)["model_failed_families"]`: an heir does not carry their ladder, but a rung served
    by the model that already failed the task is still no escalation).

    A rung is judged by its lane name, but a lane is only a name for a chain: the escalation lane of a gateway can be served by the very
    model that served the lane the room failed on (measured: `strong` 96% one model that also served `code`, `reasoning` and `review`), so a
    room "escalated" from a model to itself. Unknown on either side is not a match: with no evidence a rung is still tried."""
    if not served or not lane or lane == current:
        return False
    failed = {str(served.get(current) or "")} | {str(f or "") for f in avoid or ()}
    theirs = str(served.get(lane) or "")
    return bool(theirs) and theirs in failed


def room_family(counts, families, min_share):
    """The model family that answered most of one room's successful calls (`counts`: {model: calls}; `families`: {deployment string: family},
    the gateway's own naming), or '' when no model has `min_share` of them or the model's name is not in `families`.

    A lane's 24 h figure says who mostly serves the lane; the room's own count says which model the room actually failed on. A model is named
    as the gateway names it, so it is matched exactly, then by the provider-less tail of a deployment string that names it (one match only)."""
    counts = {str(k): int(v or 0) for k, v in (counts or {}).items() if isinstance(v, (int, float)) and v > 0}
    total = sum(counts.values())
    if not total:
        return ""
    top, calls = max(counts.items(), key=lambda kv: (kv[1], kv[0]))
    if calls / float(total) < float(min_share):
        return ""
    families = families or {}
    if top in families:
        return str(families[top])
    found = {fam for known, fam in families.items() if str(known).endswith("/" + top) or top.endswith("/" + str(known))}
    return str(found.pop()) if len(found) == 1 else ""


def pick_lane(ladder, failures, failed_total, usable, served=None, current="", avoid=()):
    """The lane the next round runs on, or None when every lane is spent.

    The wanted rung is `failed_total // FAILED_ROUNDS_PER_SWITCH` along the ladder (capped at the last).
    From there it looks down the ladder, then back up it, skipping a lane that already failed this task
    `MODEL_FAIL_LIMIT` times, any lane not in `usable`, and (when `served` is given) any other lane whose dominant served model is the one
    that served the lane the room is on and failed (`same_served_model`).
    """
    if not ladder:
        return None
    rung = min(int(failed_total) // FAILED_ROUNDS_PER_SWITCH, len(ladder) - 1)
    for lane in list(ladder[rung:]) + list(reversed(ladder[:rung])):
        if int(failures.get(lane, 0)) >= MODEL_FAIL_LIMIT:
            continue
        if lane not in usable:
            continue
        if same_served_model(served, lane, current, avoid):
            continue
        return lane
    return None


def reached_lane(row, usable):
    """The rung a task's earlier room had reached, read from its goal record (`model_ladder`, `model_failures`): the lane
    `pick_lane` gives for the failed rounds on record, among `usable` - or "" when the record has no ladder (the room never failed
    a round on one) or the answer is the ladder's own first rung, which a new room starts on anyway. The rejecting review itself is
    a failed round `rotate_worker` had not yet credited, so the count is the larger of the credited ones and the review rounds."""
    row = task_view(row)
    record = (row or {}).get("model_ladder")
    lanes = [l for l in free_lanes(record.get("lanes") if isinstance(record, dict) else [], (row or {}).get("task")) if l != LAST_CHANCE_LANE]
    if not lanes:
        return ""
    failures = {str(k): int(v) for k, v in ((row or {}).get("model_failures") or {}).items()}
    rounds = len([h for h in ((row or {}).get("review_rounds_history") or []) if isinstance(h, dict)])
    failed = max(int((row or {}).get("model_attributed") or 0), sum(failures.values()), rounds)
    lane = pick_lane(lanes, failures, failed, set(usable or ()))
    if not lane and all(failures.get(l, 0) >= MODEL_FAIL_LIMIT for l in lanes):
        return RUNG_SPLIT                      # every lane on the record failed: the answer is "the ladder ended", never "" (that is the first rung)
    return lane if lane and lanes.index(lane) > 0 else ""


def start_lane(first, reached, row):
    """(lane, why): where a new attempt starts when the task's earlier room `row` had reached a rung (`reached`, from `reached_lane`)
    above the task file's `first` one - never below it; ("", "") when `first` stands. The ladder orders the two; a `first` that is not
    on it (a scout's routing) is below any rung the ladder reached. A `reached` of `split` (every lane failed) starts the new room on the
    highest rung on record, never back on the first."""
    row = task_view(row)
    lanes = list(((row or {}).get("model_ladder") or {}).get("lanes") or [])
    free = [l for l in lanes if l not in (PAID_LANE, LAST_CHANCE_LANE)]
    if reached == RUNG_SPLIT and free:
        reached = free[-1]
    if reached and reached != first and (first not in lanes or lanes.index(reached) > lanes.index(first)):
        failed = sum(int(v) for v in ((row or {}).get("model_failures") or {}).values())
        return reached, ("room %s of this task was rejected on the ladder %s (%d failed round(s) on record) - the new room starts on %s, "
                         "not below it" % (str((row or {}).get("_cid") or "?")[:8], ">".join(lanes), failed, reached))
    return "", ""


def retry_lane(own, strong=STRONG_LANE, empties=1):
    """The lane the retry of a room that left NOTHING starts on, or "" when the owner is next (retry-by-cause, docs/research/2026-10-15).

    An empty is not a rejected round, so it never moves `model_failures`, `ladder_state` or `model_ladder` (a recorded failure on the strong rung would
    say `split` and send the task to the splitter instead of the owner). It has its own count, `empties` (the rooms of this version of the task
    file that left nothing, the one being judged included): the first empty on `own` retries on `strong`; an empty on `strong` itself, a second
    empty, or a room that ran on a paid lane is the owner's. Never a paid lane and never `last-chance`: a stage's money rung is not spent on an empty."""
    own, strong = base_lane(own), base_lane(strong)
    if not strong or int(empties) > 1 or strong in (PAID_LANE, LAST_CHANCE_LANE):
        return ""
    if own in (PAID_LANE, LAST_CHANCE_LANE, STRONG_LANE, LEGACY_STRONG, strong):
        return ""
    return strong


def links_collapsed(own_links, strong_links):
    """True when a retry on `strong` would be the same attempt: the two lanes resolve to the same links (`[(alias, service)]` chains are compared by
    their services), or `strong` resolves to none at all. Unknown own links are not a collapse."""
    mine = sorted(str(link[-1]) if isinstance(link, (tuple, list)) else str(link) for link in own_links or [])
    theirs = sorted(str(link[-1]) if isinstance(link, (tuple, list)) else str(link) for link in strong_links or [])
    return (not theirs) or (bool(mine) and mine == theirs)


# ---------------------------------------------------------------------------------------------- the one lane owner
#
# Every decision about which lane a room runs on is made here and nowhere else: where a task starts (`first_lane`), where its heir
# continues (`heir_lane`), where it goes next (`next_lane`, the one escalation ladder: own lane, `strong`), and how a
# lane name becomes a model string (`lane_model`). The stateful half (the goal record, `switch_and_verify`) is `rigcore.lanes`.
GATEWAY_PREFIX = "litellm_proxy"         # the provider prefix every gateway lane carries in a model string
DEFAULT_WORK_LANE = _laneroles.DEFAULT_WORK      # where a conversation starts when nothing routed it elsewhere
RESOLVER_LANE = _laneroles.RESOLVER             # where a conflict resolver proposes its patch: a real reasoning lane, not the cheapest


def lane_model(model, lane):
    """The model string that puts a room on `lane`: the room's own provider prefix and the lane as the last path segment
    (`litellm_proxy/code` and `strong` give `litellm_proxy/strong`); a bare name gains the gateway prefix. A fallback link
    (`-fbN`) is never a place for a room to live, so it is cut."""
    head = str(model or "").rsplit("/", 1)[0] if "/" in str(model or "") else GATEWAY_PREFIX
    return head + "/" + base_lane(lane)


def first_lane(text, served=None):
    """(lane, why): the lane a new task room starts on - the task file's routing, else the code lane (`first_rung`); ("", why) - the
    profile's own lane - when the gateway does not serve it right now (`served`, the aliases it lists; None when it could not be read),
    and never an error."""
    lane, why = first_rung(text or "")
    if not lane:
        return "", why
    if served is None:
        return "", "gateway lanes unreadable - default rung"
    if lane not in set(served):
        return "", "%s is not on the gateway - default rung" % lane
    return lane, why


def heir_lane(model, served=None, paid=(), text=""):
    """The lane an heir continues on: its predecessor's own, as the canvas reports it - when that is a lane the heir may start on. Money is
    the exception: neither the pay-as-you-go lane nor any lane the gateway marks paid (`paid`, the aliases) is inherited; they are spent only
    by an explicit switch (`switch_and_verify` with a rung label). And the lane must be one the gateway serves right now (`served`, the
    aliases it lists; None when it could not be read), checked the way `first_lane` checks its own. Else the heir takes `first_lane`'s answer
    for its brief (`text`): the scout's routing or the default rung."""
    lane = base_lane(model)
    if lane in (LAST_CHANCE_LANE, PAID_LANE) or lane in set(paid or ()):
        lane = ""
    if lane and served is not None and lane in set(served):
        return lane
    return first_lane(text, served)[0]


def next_lane(current, strong=STRONG_LANE):
    """The next lane after `current` on the one escalation ladder (own lane, `strong`), or "" at the top. The pay-as-you-go lanes are not on
    the ladder at all (`build_ladder`): a stuck room or a broken-tools escalation must not walk into money."""
    lanes = build_ladder(current, strong)
    own = base_lane(current)
    return lanes[1] if own and len(lanes) > 1 and lanes[0] == own else ""


# ---------------------------------------------------------------------------------------------- the state machine
def rung_of(lane, ladder):
    """The rung name of `lane` on `ladder`: the first lane is `code` (whatever the room's own lane is called), every later one `strong`; a
    ladder of one lane that is the strong lane is `strong`."""
    lane, lanes = base_lane(lane), list(ladder or [])
    if lane == LAST_CHANCE_LANE:
        return RUNG_LAST
    if lane in lanes and lanes.index(lane) > 0:
        return RUNG_STRONG
    return RUNG_STRONG if lane in (STRONG_LANE, LEGACY_STRONG) else RUNG_CODE


def next_step(ladder, failures, failed_total, usable, task="", money_why="", served=None, current="", avoid=(), depth=None, consent=None):
    """What the next attempt of a rejected task is: `{"rung", "lane", "why"}`.

    `rung` is `code` or `strong` with the `lane` the attempt runs on; when every lane of the ladder has failed the task, `end_rung`: `split` (the
    task, or a stage, is cut into smaller stages) or `park` for a stage of a stage (the owner decides). A lane that did not fail but is not `usable`
    now (down, cooling off) is not a failure of the task: the answer is that rung with `lane` "" - wait, do not escalate past a lane that was never
    tried. The one exception is the money rung of a stage: when the only lane left is `last-chance` and it is not usable, the money rules said no
    today (`money_why`): the ladder ends at once, with that reason."""
    if task and not money_rung(task, depth, consent):
        ladder = [l for l in ladder or [] if l != LAST_CHANCE_LANE]     # a ladder written before the money attempt waited for the last cut
    lane = pick_lane(ladder, failures, failed_total, usable, served, current, avoid)
    if lane:
        return {"rung": rung_of(lane, ladder), "lane": lane,
                "why": "%d counted rejection(s); the next attempt runs on %s" % (int(failed_total), lane)}
    same = [l for l in ladder or [] if same_served_model(served, l, current, avoid)]      # served by the model the room failed on: spent, not waited for
    left = [l for l in ladder or [] if int((failures or {}).get(l, 0)) < MODEL_FAIL_LIMIT and l not in same]
    end = end_rung(task, depth)
    after = "it is cut into smaller stages" if end == RUNG_SPLIT else "parked: a stage of a stage is not split again"
    if left == [LAST_CHANCE_LANE] and money_rung(task, depth, consent):
        return {"rung": end, "lane": "",
                "why": "no money for the stage's one last-chance attempt today (%s): %s" % (money_why or "the lane is not usable", after)}
    if left:
        return {"rung": rung_of(left[0], ladder), "lane": "",
                "why": "%s has not failed the task but is not usable now" % left[0]}
    done = ", ".join("%s=%d" % (l, int((failures or {}).get(l, 0))) for l in ladder or []) or "no lane"
    if same:
        done += "; %s not taken: served by the model %s failed on" % (", ".join(same), current)
    return {"rung": end, "lane": "", "why": "every rung rejected %s (%s): %s" % ("this stage" if is_stage(task) else "the task", done, after)}


CONTEXT_GAIN = 1.5                    # a rung has a "clearly larger" context when its head's input window is at least this many times the room's own
PICK_CONTEXT, PICK_FAMILY, PICK_NEXT = "context", "family", "next"


def switch_rung(ladder, current, failures, usable, families=None, contexts=None, want_context=False, money=()):
    """`(lane, pick)`: the rung a task room that changed no file moves to before it is ended (owner, 2026-11-20: switch the model first, end only after) - a lane
    ABOVE `current` on its `ladder` that has not failed the task (`failures`, `MODEL_FAIL_LIMIT`) and is `usable` now; `("", why)` when none is left.

    Among those: a free lane before one in `money` (the caller checks the money rules for the one picked); then, when the room hit context trouble
    (`want_context`), a lane whose head's input window (`contexts`: {lane: tokens}) is at least `CONTEXT_GAIN` times the room's own; then a lane whose head model
    family (`families`: {lane: family}) differs from the room's; then the ladder's order. `pick` names the reason that decided (`PICK_CONTEXT`, `PICK_FAMILY`,
    `PICK_NEXT`). A family or a window that is not known is never a reason: the next rung stands."""
    lanes = [base_lane(lane) for lane in ladder or []]
    current = base_lane(current)
    if current not in lanes:
        return "", "the room's lane %s is not on its ladder" % (current or "?")
    above = lanes[lanes.index(current) + 1:]
    failures = {str(k): int(v or 0) for k, v in (failures or {}).items()}
    left = [lane for lane in above if failures.get(lane, 0) < MODEL_FAIL_LIMIT and lane in set(usable or ())]
    if not left:
        return "", "no rung above %s is left (%s)" % (current, ">".join(lanes))
    families, contexts = families or {}, contexts or {}
    mine_family, mine_window = str(families.get(current) or ""), int(contexts.get(current) or 0)

    def bigger(lane):
        return bool(want_context and mine_window and int(contexts.get(lane) or 0) >= CONTEXT_GAIN * mine_window)

    def other(lane):
        return bool(mine_family and families.get(lane) and str(families[lane]) != mine_family)
    lane = sorted(left, key=lambda l: (l in set(money or ()), not bigger(l), not other(l), above.index(l)))[0]
    return lane, (PICK_CONTEXT if bigger(lane) else PICK_FAMILY if other(lane) else PICK_NEXT)


def state_record(step, failed, at):
    """The `ladder_state` the goal record, the panel and the dispatcher read: the rung of the NEXT attempt, its lane, why, and when."""
    return {"rung": step["rung"], "lane": step["lane"], "why": step["why"], "rejections": int(failed), "at": at}


def state_of(row, task="", depth=None):
    """The ladder state of a goal record - what the panel shows and the dispatcher acts on - for a task already mid-ladder.

    A record written by `rotate_worker` carries `ladder_state`: that stands. An older one (a ladder with the pay-as-you-go rung, failed
    rounds counted two to a switch) is read under the CURRENT rules without any migration script: the pay-as-you-go lanes are dropped from its
    `model_ladder`, the failed rounds on record (credited per lane, else the review rounds) are the rejections, and `next_step` says where
    the task stands - so a task whose `strong` attempt was rejected reads `split` the next time anyone looks. {} when the record has no ladder."""
    if (row or {}).get("review_ok"):
        return {}                              # an approved room has no rejection to climb from (its older rounds are history)
    row = task_view(row)                       # an heir that has not been rejected yet stands where its predecessors left the task
    state = (row or {}).get("ladder_state")
    if isinstance(state, dict) and state.get("rung"):
        return state
    record = (row or {}).get("model_ladder")
    lanes = free_lanes(record.get("lanes") if isinstance(record, dict) else [], task or (row or {}).get("task"), depth)
    if not lanes:
        return {}
    failures = {str(k): int(v) for k, v in ((row or {}).get("model_failures") or {}).items()}
    history = [h for h in ((row or {}).get("review_rounds_history") or []) if isinstance(h, dict)]
    # an `ok`, a void round or a round over a run the base broke (`base_broken`) is no rejection
    rejected = [h for h in history if str(h.get("verdict") or "changes") == "changes" and not h.get("base_broken")]
    failed = max(int((row or {}).get("model_attributed") or 0), sum(failures.values()), len(rejected))
    step = next_step(lanes, failures, failed, set(lanes), task or (row or {}).get("task"), depth=depth)
    at = max([float(h.get("at") or 0) for h in history] or [0.0])
    return dict(state_record(step, failed, at), derived=True)


def rung_timeout(rows, lane, base, margin=TIMEOUT_MARGIN, ceiling=TIMEOUT_CEILING, step=TIMEOUT_STEP):
    """The client timeout (seconds) of a room on `lane`, from the lane's own measured latency and limits - never a constant for a lane.

    `rows` are the gateway's deployments (`rigcore.gateway.litellm_tiers`: `alias`, `p95`/`p90` what the planner measured over the recent
    successful calls - today `model-plan --adapt` writes only `p90` - and `timeout`, the per-call limit of that link). A call on the lane may
    land on ANY link of its chain, so what it may need is `margin` times the larger of the slowest measured head and the longest link
    timeout. Rounded up to `step` seconds (so the SDK registry id does not change with every new measurement), never below `base` (the room
    client's usual timeout) and never above `ceiling`; a lane the gateway does not list, or an unreadable gateway, gets `base`."""
    own = [r for r in rows or [] if isinstance(r, dict) and base_lane(r.get("alias")) == base_lane(lane)]
    measured = max([float(r.get("p95") or r.get("p90") or 0) for r in own] or [0.0])
    limit = max([float(r.get("timeout") or 0) for r in own] or [0.0])
    want = math.ceil(margin * max(measured, limit) / step) * step
    return int(min(max(float(base), float(want)), max(float(ceiling), float(base))))


__all__ = ['CHAIN_MAX', 'CONSENT_SETTING', 'consent_needed', 'stage_paid_needs_consent', 'CUT_DEPTH_MAX', 'CUT_DEPTH_SETTING', 'PARENT_RECUT_DEPTH', 'cut_depth_max', 'ENDED_BY_REPEAT','cut_depth', 'cuttable', 'end_rung', 'DEFAULT_WORK_LANE', 'FAILED_ROUNDS_PER_SWITCH', 'FREE', 'GATEWAY_PREFIX', 'INCLUDED', 'PRICED', 'PRICE_CLASSES', 'UNKNOWN', 'LAST_CHANCE_LANE', 'RUNG_KEY_WHY', 'KEY_REFUSED', 'KEY_STAMP', 'KEY_STAMP_VERSION', 'LEGACY_STRONG', 'MODEL_FAIL_LIMIT', 'PAID_LANE',
           'RESOLVER_LANE', 'RUNG_CODE', 'RUNG_LAST', 'RUNG_PARK', 'RUNG_SPLIT', 'RUNG_STRONG', 'STEPS_OUT_KEY', 'STEPS_OUT_SKIPPED', 'STRONG_CLASS', 'STRONG_LANE', 'TIMEOUT_CEILING', 'TIMEOUT_MARGIN', 'TIMEOUT_STEP',
           'base_lane', 'build_ladder', 'credit_failures', 'deployment_class', 'deployment_is_free', 'failed_with_repeats', 'first_lane', 'free_lanes', 'first_rung', 'heir_lane', 'is_stage',
           'lane_is_free', 'lane_model', 'links_collapsed', 'next_lane', 'next_step', 'pick_lane', 'reached_lane', 'retry_lane', 'routable', 'row_class', 'rung_label', 'rung_of', 'room_family', 'rung_timeout', 'same_served_model', 'start_lane', 'state_of', 'state_record', 'steps_out_credit',
           'CONTEXT_GAIN', 'PICK_CONTEXT', 'PICK_FAMILY', 'PICK_NEXT', 'switch_rung']
