"""`rigcore.budget` - the per-run usage ledger and the per-run spend ceiling (F4).

The fl-orchestrate integration, phase F4 (docs/plans/PLAN-fl-orchestrate-integration.md). A run
(F2, `rigcore.common.runstate`) is one task's passage through the rig, and it costs money when
its rooms run on paid lanes. This module keeps the account and enforces the ceiling:

* The ledger is per-RUN, attributed by the ROOM'S OWN GATEWAY KEY. A room's key is minted at its
  creation (`room_keys.mint`, the alias `room-<8>-<task>` on the key's `key_alias`), the alias is
  stored on the room's goal record (`keyed`, a tag field), and the gateway's spend log carries it
  on every row the key makes (`metadata->>'user_api_key_alias'`, the `key_alias` column of the one
  spend reader, core `lib/spend_window.py`). That column is the fact F4 step 1 asked for, and it
  is PRESENT: the narrow route filters on it (`spend_window.serve`'s `key_alias`), and the studio
  already reads spend by it (`review.independence` pages `/spend/logs/v2?...&key_alias=`). The
  read goes through that same narrow route (rig-api `POST /spend-window`): one request per key
  alias, the window from the run's start, no database, no wide row, no second writer (I5).
* The window is the run's own: from the run record's `since` (its creation, never refreshed) to
  the read. A room is minted at its creation, so its spend cannot start before the run started;
  a room of an older run of the same task made no calls after this run's start and counts nothing
  for it. A room without a key of its own (`keyed` empty or a `no: ...` refusal: a shared key) is
  unattributed by key - the plan's per-lane `usage.json` fallback is for a spend log WITHOUT the
  column, and this log has it.
* The ceiling is one knob in USD, `AUTODISPATCH_RUNS_BUDGET_USD`, read at call time
  (`rig_setting`: environment, then /etc/rig.conf). UNSET (the default) means UNBOUNDED: no read
  is made at all and the behaviour is today's exactly (I10). Set, and the room-opening decision
  (`scouting.before_room`) reads the run's ledger before the room's first paid call and, when the
  run reached the ceiling, PARKS IT - `parked.park`, kind `budget`, the one park store - with the
  numbers in the reason (I2: the park never asks a person, the ladder is untouched, and no room
  opens on a parked task, so the check is the last word before the run's next paid call).
* The owner's `cleared_on` is the run's word over the ceiling: a `budget` park of THIS run (made
  on or after its start) with the task file's `cleared_on` dated on or after it is lifted - the
  check does not park the run again, and its rooms open as the owner released them. The lift is
  of the run, not of the knob: a re-briefed run starts AFTER the park and parks anew if it
  reaches the ceiling. While the park stands, the dispatcher's own hold (`owner_hold_detail`,
  the same reading every other park kind gets) keeps the task off the room-opening path, so the
  check runs only on the tick the park was lifted - no re-read, no re-park, no line while it holds.
* A read that does not stand (no route, a refusal, a silence, the tick's deadline) is not
  evidence: the run is parked only on spend the read PROVED (a partial read that already reached
  the ceiling parks - the floor is over; a floor under it does not), and the record's usage slot
  says why. The per-key cap the gateway puts on a room's own key (`room_keys.ROOM_MAX_BUDGET`)
  stands beneath it either way.
* The ledger lives in the run record (F2), so the gate stands where the record
  stands: a task that never had a route / plan / split commit (a `scout: skip`
  bypass, a small task dispatched as it is) has no run record and therefore no
  run ledger - its rooms are bounded only by the per-key cap. A record gains its
  start at its first commit point (`since`), and the window opens there.
* It writes only the run record (through runstate's own door: `note_usage` / `note_park`) and the
  park store (through `parked.park`). It never writes a task file, a goal record or a lane (I3/I5),
  and nothing here raises into the dispatcher: a budget that cannot be read is an absent feature
  (I10). What it found lands in the run record, and the dispatcher's own resume line
  (`runstate.say_once`) says it - `over_budget` returns the park flag only.
"""
import calendar
import json
import os
import time
import urllib.error
import urllib.request

from rigcore import common as _common
import rigcore.common.config as _config
import rigcore.common.diskcache as _diskcache
import rigcore.common.editsig as _editsig
import rigcore.common.i18n as _i18n
import rigcore.common.ladder as _ladder
import rigcore.common.places as _places
import rigcore.common.runstate as _runstate
import rigcore.common.taskfile as _taskfile
import rigcore.common.spendroute as _spendroute

# `parked` is the one writer of the park store and the one reader of "the task's own rooms". It is
# the only import here that is not importable on a host whose Python is under 3.11 (its `checkplan`
# chain takes `tomllib`): there the ledger still stands and the ceiling is said, just not enforced
# (109 runs 3.13, where this import is the one that counts).
try:
    import rigcore.common.parked as _parked
except Exception:                                                    # noqa: BLE001 - a missing writer is an absent refinement
    _parked = None

MAX_ALIASES = 10              # one request per key alias; a run's room attempts are few, and this bounds the read itself
READ_TIMEOUT_S = 10           # one request: the narrow route reads an index range, it is fast when it stands
SINCE_SKEW_S = 60             # the run's `since` against the gateway's clock: a key is minted at the room's creation
ROUTE_MAX_DAYS = 30           # the log keeps 30 days (the route serves up to 31): the window is clamped to the retention
RUNG_ALIAS = "rung-last-chance"   # the alias of the ladder's shared last-chance key (`dispatch.RUNG_KEY_PROFILE`): a room switched onto last-chance spends on IT, not on its own key
HOST_READ_DEADLINE_S = 2.5    # the whole spend read of a bridge-side question: the bridge gives up on the panel after HOST_ASK_TIMEOUT_S (3 s), so the read ends before it
TOLD_EVERY_S = 600            # a fail-closed reason is logged at most this often per kind
SETTLE_GRACE_S = 120           # a room is seen over this long before its key's total is kept (the spend log writes a little behind the call)
SETTLE_REREAD_S = 900         # a kept total is read again after this long, when a request is free (an operator resume or an owner's message can wake a room that is over)
KNOWN_KEYS_MAX = 200          # the keys a run record remembers (a room gone from the records still spent what its key spent)
ROOT_CHAIN_MAX = 12           # a `parent:` chain is followed this far (a cycle or a runaway chain stops here)
FAMILY_MAX = 40               # the stage tasks of one root a run reads rooms for
UNREAD_SLOTS = ("unread_held", "unread_lifted")     # the usage slot's record of an unread-spend hold and the owner's lift of it, kept for the window (`_merge_usage`)
_TOLD = {}                  # kind -> when it was last logged


def _say_budget_once(kind, message):
    """Log `message` at most once per TOLD_EVERY_S per `kind` (a fail-closed hold repeats every sweep; the log must not). Never raises."""
    now = time.time()
    if _TOLD.get(kind, 0.0) + TOLD_EVERY_S > now:
        return
    _TOLD[kind] = now
    try:
        _common.log("budget:", message)
    except Exception:                                               # noqa: BLE001 - the line is a courtesy
        pass


def _knob(name, default=""):
    return str(_config.rig_setting(name, default) or "").strip()


def budget_usd():
    """The run's ceiling in USD, or None when the knob is unset (unbounded: no read, no check - I10).
    A value that is not a positive number is read as unset, not as an error."""
    value = _knob("AUTODISPATCH_RUNS_BUDGET_USD", "")
    if not value:
        return None
    try:
        value = float(value)
    except ValueError:
        return None
    return value if value > 0 else None


def is_on():
    """Whether the run budget is set at all (the gate the dispatcher asks before paying for the read)."""
    return budget_usd() is not None


def _file_text(path):
    if not path:
        return ""
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def _private_token_of(path):
    """A token another user can read is not used (it would let that user read the log): refuse on 0o077."""
    if not path:
        return ""
    try:
        info = os.stat(path)
    except OSError:
        return ""
    if info.st_mode & 0o077:
        return ""
    return _file_text(path)


def _spend_route():
    """`(url, token)` of the narrow spend route, or (None, None): the URL from its own setting
    (`AUTODISPATCH_SPEND_URL`) or the route's own file (the same rig-api the assessment door uses),
    the token from a root-only file. One rig-api, one token, one LAN-only surface."""
    url = _knob("AUTODISPATCH_SPEND_URL", "") or _file_text(_spendroute.SPEND_URL_FILE)
    token = _private_token_of(_spendroute.SPEND_TOKEN_FILE)
    if not url or not token:
        return None, None
    return url, token


def _created_epoch_of(stamp):
    """The fallback's copy of `parked._parks_epoch`: an epoch from a number or an ISO stamp; 0.0 when it
    is neither (the fallback host cannot import the one it mirrors)."""
    try:
        return float(stamp)
    except (TypeError, ValueError):
        pass
    try:
        return calendar.timegm(time.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return 0.0


def _ledger_projects_of(row):
    return {str(p) for p in [row.get("project")] + list(row.get("projects") or []) if p}


def _ledger_rooms(rows, project, tasks):
    """The rooms the run's ledger counts, oldest first: every room of the run's tasks (`tasks`: the root task and its stages, or the one task) in
    `project`, REVIEWER rooms included (a reviewer's calls are the run's money too), and a reviewer that names a counted room (`review_of`) even
    when its own record names no task. Not `parked.task_rooms` (it drops reviewers on purpose, for another question)."""
    tasks = {str(t) for t in tasks}
    pool = [r for r in (rows or ()) if isinstance(r, dict) and str(project) in _ledger_projects_of(r)]
    mine = [r for r in pool if str(r.get("task") or "") in tasks]
    ids = {str(r.get("_cid") or "") for r in mine} - {""}
    mine += [r for r in pool if r not in mine and r.get("review_of") and str(r.get("review_of")) in ids]
    return sorted(mine, key=lambda r: _created_epoch_of(r.get("created")))


def _all_key_aliases(rooms):
    """The distinct `keyed` aliases of `rooms`, oldest room first. A room without a key of its own is not attributed: its `keyed` is empty or a
    `no: ...` refusal."""
    order = []
    for row in rooms:
        alias = str((row or {}).get("keyed") or "").strip()
        if not alias or alias.startswith("no:") or alias in order:
            continue
        order.append(alias)
    return order


def _key_aliases(rows, project, task, tasks=None):
    """`(aliases, cut)`: the run's room keys the read asks for - the NEWEST `MAX_ALIASES` of them (paid rungs are late rooms), oldest first among
    those - and whether any alias was left out. A cut read is a floor, never the whole: the caller marks it incomplete."""
    order = _all_key_aliases(_ledger_rooms(rows, project, tasks or {task}))
    kept = order[-MAX_ALIASES:]
    return kept, len(kept) < len(order)


def _rung_rooms(rooms):
    """The ids of the ledger rooms that were moved onto the shared last-chance key (their goal record's `model_switches` name it) or made on it (`_on_rung_key`),
    or the empty set. Such a room's spend after the switch is on `RUNG_ALIAS`, not on its own key."""
    out = set()
    for row in rooms:
        if _on_rung_key(row):
            out.add(str((row or {}).get("_cid") or ""))
        for switch in (row or {}).get("model_switches") or []:
            if isinstance(switch, dict) and _ladder.base_lane(switch.get("to")) == _ladder.LAST_CHANCE_LANE:
                out.add(str(row.get("_cid") or ""))
    return out - {""}


def _room_ended(row):
    """Whether room `row` is over for good (its goal record says merged, closed or retired - `places.ended_reason` - or carries a mark that its work was handed on, superseded
    or abandoned: `places.OVER_FLAGS`, `task_parked` apart - a parked task can be cleared and its room woken - or the record was set aside because the canvas forgot the
    room: `_gone`, `records.retire_gone_record`): it makes no more calls of its own."""
    try:
        return bool((row or {}).get("_gone")) or bool(_places.ended_reason(row)) or any((row or {}).get(flag) for flag in _places.OVER_FLAGS if flag != "task_parked")
    except Exception:                                               # noqa: BLE001 - not proven over is live
        return False


END_STAMPS = ("merged_at", "closed_at", "retired_at")      # a goal record's own "it ended then" stamps


def _stamps_of(entries, key="at"):
    return [_created_epoch_of(e.get(key)) for e in (entries or []) if isinstance(e, dict)]


def _record_mtime(row, records_dir):
    """When `row`'s record file (`<cid>.goal.json`, or the `.gone` copy a retired one was moved to) was last written, 0.0 when it cannot be told."""
    cid = str((row or {}).get("_cid") or "")
    if not cid or not records_dir:
        return 0.0
    for name in ((cid + ".goal.json.gone", cid + ".goal.json") if (row or {}).get("_gone") else (cid + ".goal.json", cid + ".goal.json.gone")):
        try:
            return float(os.stat(os.path.join(records_dir, name)).st_mtime)
        except OSError:
            continue
    return 0.0


def _ended_at(row, by_cid=None, records_dir=None):
    """When ended room `row` stopped spending, as far as its record can tell, 0.0 when it cannot: its own end stamps (`END_STAMPS`, the newest merge of its
    `merge_records` - a normal merge stamps only those), the creation of the room it was handed over to or superseded by (`by_cid`: the ledger's rows by id),
    and - only when none of those says - the last write of its record file (`_record_mtime`: the end mark is a write, so nothing after it came from the room)."""
    row = row or {}
    ends = [_created_epoch_of(row.get(key)) for key in END_STAMPS] + _stamps_of(row.get("merge_records"))
    for flag in ("handed_over", "superseded_by"):
        after = (by_cid or {}).get(str(row.get(flag) or "")) if row.get(flag) else None
        if isinstance(after, dict):
            ends.append(_created_epoch_of(after.get("created")))
    ends = [v for v in ends if v > 0]
    if not ends:
        ends = [v for v in [float(row.get("_written_at") or 0) or _record_mtime(row, records_dir)] if v > 0]
    return max(ends) if ends else 0.0


def _ended_before(row, since, by_cid=None, records_dir=None):
    """Whether room `row` is KNOWN to have ended before `since` (`_ended_at`; its last activity - `last_try`, a lane switch, a fix round - before it too): it made no call in
    the run, and neither its key nor a missing one is the run's concern. A room whose end cannot be dated is not dropped - its key is read (the window is the run's, so a
    room that ended earlier reads nothing)."""
    if not _room_ended(row):
        return False
    end = _ended_at(row, by_cid, records_dir)
    if end <= 0:
        return False
    row = row or {}
    last = max([end, _created_epoch_of(row.get("last_try"))] + _stamps_of(row.get("model_switches")) + _stamps_of(row.get("fix_rounds_history")))
    return last < since - SINCE_SKEW_S


ROOM_ALIAS_PREFIX = "room-"           # `room_keys.ALIAS_PREFIX`: a room key's alias is `room-<first eight of the uuid>-<task id>` (`room_keys.alias_for`, host-scripts)
ROOM_ALIAS_MAX = 150                  # ...cut to what the gateway accepts


def _derived_alias(cid, task):
    """The alias `room_keys.alias_for` gave the key of room `cid` minted for `task` (a room made before its record carried `keyed`: an heir, a fix round, a reviewer and a
    resolver are minted with the task they serve, `dispatch.start_conversation`), "" without both."""
    stem = str(cid or "").replace("-", "")[:8]
    if len(stem) < 8 or not task:
        return ""
    return (ROOM_ALIAS_PREFIX + stem + "-" + str(task))[:ROOM_ALIAS_MAX]


def _with_keys(rooms, by_cid):
    """`rooms` with a `keyed` each: a room whose record carries none (made before every room carried one) is given the alias its key was minted under
    (`_derived_alias` of its task, a reviewer's the task of the room it reviews); one whose task cannot be told is left without (keyless: incomplete). Only a room
    PROVEN older than the stamping is given one: a record that carries a mint refusal (`ladder.KEY_REFUSED`: a room of no task whose mint failed, given a task
    later) or the stamp of a rig that writes `keyed` on every room it makes (`ladder.KEY_STAMP`) and still names no key had none minted - it stays keyless."""
    out = []
    for row in rooms:
        if str(row.get("keyed") or "").strip() or row.get(_ladder.KEY_REFUSED) or row.get(_ladder.KEY_STAMP):
            out.append(row)
            continue
        task = str(row.get("task") or "") or str(((by_cid or {}).get(str(row.get("review_of") or "")) or {}).get("task") or "")
        alias = _derived_alias(row.get("_cid"), task)
        out.append(dict(row, keyed=alias) if alias else row)
    return out


def _keyless(row):
    """A room of the run whose spend cannot be told by key: its `keyed` is a refusal (`no: ...`, a shared key) or missing - a record whose mint was refused
    (`ladder.KEY_REFUSED`) is never given a derived alias (`_with_keys`), so it is one. A room put on the last-chance lane at its creation
    (`ladder.RUNG_KEY_WHY`) is not one: it spends on the rung key, by room (`_rung_rooms`)."""
    return not _has_own_key(row) and not _on_rung_key(row)


def _on_rung_key(row):
    row = row or {}
    return str(row.get("keyed") or row.get(_ladder.KEY_REFUSED) or "").strip() == "no: " + _ladder.RUNG_KEY_WHY


def _has_own_key(row):
    alias = str((row or {}).get("keyed") or "").strip()
    return bool(alias) and not alias.startswith("no:")


def _usage_slot(cur, since, name):
    """The `name` slot of the run record's usage (`settled`, `known`) when it was written for THIS window (`since` agrees), else {}."""
    got = ((cur or {}).get("usage") or {}).get(name) if isinstance(cur, dict) else None
    if not isinstance(got, dict) or abs(float(got.get("since") or 0) - float(since or 0)) > 1.0 or not isinstance(got.get("keys"), dict):
        return {}
    return got["keys"]


def _settled_of(cur, since):
    """The totals of FINISHED rooms' keys the run record already holds (`usage.settled`, written by an earlier read of the same window): `{alias: [spend, calls, settled_at]}`
    (`settled_at` 0 for a total kept before it was stamped). A record of another window (`since` differs) holds none."""
    out = {}
    for alias, v in _usage_slot(cur, since, "settled").items():
        if isinstance(v, (list, tuple)) and len(v) in (2, 3):
            try:
                out[str(alias)] = [float(v[0]), int(v[1]), float(v[2]) if len(v) == 3 else 0.0]
            except (TypeError, ValueError):
                continue
    return out


def _known_of(cur, since):
    """`{alias: when its room was first seen over (0 while it was live)}` of every key an earlier read of this window met (`usage.known`): a key stays on the ledger after its
    room's record is gone (a reviewer's is deleted at its retire, a gone room's is swept), the money it spent is still the run's."""
    out = {}
    for alias, v in _usage_slot(cur, since, "known").items():
        try:
            out[str(alias)] = float(v or 0)
        except (TypeError, ValueError):
            continue
    return out


def _known_to_keep(aliases, seen_over, ended):
    """The `known` slot to keep (`{alias: when its room was first seen over, 0 while live}`), at most `KNOWN_KEYS_MAX`: a key whose room is OVER is kept first - its
    record is retired or swept, and the slot is the one trace of its spend - and a live room's key, which its record still names, is the one cut."""
    over = [a for a in aliases if ended.get(a)][-KNOWN_KEYS_MAX:]
    room = KNOWN_KEYS_MAX - len(over)
    live = [a for a in aliases if not ended.get(a)][-room:] if room > 0 else []
    kept = set(over) | set(live)
    return {a: (seen_over.get(a) or 0.0) for a in aliases if a in kept}


def _same_window(a, b):
    try:
        return abs(float(a or 0) - float(b or 0)) <= 1.0
    except (TypeError, ValueError):
        return False


def _merge_usage(old, new):
    """The usage slot written over `old` (the record's own, read under its lock by `runstate.note_usage`): `new`, plus the `settled` totals and `known` keys of `old`
    that `new` does not carry, when both are of the same window (`since`): two readers writing at once, or a read that could not reach the spend log, lose
    nothing an earlier read kept. A kept total is never lowered; `known` stays within `KNOWN_KEYS_MAX` (the new read's keys first). A settled total the new read
    put aside because its room is live again (`reopened`: an operator's resume) is NOT carried over: it is read live now, and a total kept from before the resume
    would stand in for the whole spend once the room ends again. The owner's lift of an unread hold (`unread_held`, `unread_lifted`) is kept for the window."""
    new = dict(new or {})
    old = old if isinstance(old, dict) else {}
    reopened = {str(a) for a in (new.get("reopened") or ())}
    for name in UNREAD_SLOTS:
        was = old.get(name)
        if name not in new and isinstance(was, dict) and _same_window(was.get("since"), new.get("since")):
            new[name] = was
    for name in ("settled", "known"):
        was = old.get(name)
        if not (isinstance(was, dict) and isinstance(was.get("keys"), dict) and _same_window(was.get("since"), new.get("since"))):
            continue
        slot = new.get(name) if isinstance(new.get(name), dict) and isinstance(new[name].get("keys"), dict) else {"since": new.get("since"), "keys": {}}
        keys = dict(slot["keys"])
        for alias, value in was["keys"].items():
            if name == "settled" and alias in reopened and alias not in keys:
                continue                                            # its room is live again: read afresh, never the total kept before
            if alias not in keys:
                keys[alias] = value
            elif name == "settled":
                try:
                    if float(value[0]) > float(keys[alias][0]):
                        keys[alias] = value
                except (TypeError, ValueError, IndexError, KeyError):
                    pass
        if name == "known" and len(keys) > KNOWN_KEYS_MAX:
            keys = dict(list(slot["keys"].items())[-KNOWN_KEYS_MAX:] + [kv for kv in keys.items() if kv[0] not in slot["keys"]][:max(0, KNOWN_KEYS_MAX - len(slot["keys"]))])
        if keys:
            new[name] = {"since": slot.get("since") or was.get("since"), "keys": keys}
    return new


def _meta_of(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def _rung_spend_of(doc, cids, project="", tasks=()):
    """`(spend, calls, attributed)` of the shared last-chance key's rows that belong to the rooms `cids` (the row's `spend_logs_metadata` names the
    `room` - or the `parent` room of a sub-agent - that made the call). `attributed` False when a row of the key names no room, or the answer has no
    metadata column: the share of this run in the rung's spend cannot be told, so the read is incomplete. A row that names no room but names ANOTHER project (or a
    task outside `tasks`) is not this run's: it does not make the read incomplete."""
    names = doc.get("columns") or []
    if "spend" not in names or "key_alias" not in names:
        return 0.0, 0, False
    i_spend, i_alias = names.index("spend"), names.index("key_alias")
    i_meta = names.index("spend_logs_metadata") if "spend_logs_metadata" in names else None
    spend, calls, attributed = 0.0, 0, True
    for values in doc.get("rows") or []:
        if not isinstance(values, (list, tuple)) or len(values) <= max(i_spend, i_alias) or values[i_alias] != RUNG_ALIAS:
            continue
        meta = _meta_of(values[i_meta]) if i_meta is not None and len(values) > i_meta else {}
        room = str(meta.get("room") or meta.get("parent") or "")
        if not room:
            if (project and meta.get("project") and str(meta["project"]) != str(project)) or (tasks and meta.get("task") and str(meta["task"]) not in tasks):
                continue                                            # another project's or task's call: this run's rooms did not make it
            attributed = False
            continue
        if room not in cids:
            # a room the ledger has no entry for (a heir moved to the rung with no `model_switches` entry): the row names a task of THIS run (and no other project) - it is this run's money
            if not (tasks and meta.get("task") and str(meta["task"]) in tasks and (not project or not meta.get("project") or str(meta["project"]) == str(project))):
                continue
        calls += 1
        try:
            spend += float(values[i_spend] or 0)
        except (TypeError, ValueError):
            pass
    return spend, calls, attributed


def _parent_of_text(text):
    return _taskfile.field(text, "parent").strip().strip("\"'") if text else ""


def root_task(project, task, text, read_task, problems=None):
    """The ROOT task of `task`: follow the task files' `parent:` chain (`read_task(project, name)` gives a file's text, "" when it cannot be read)
    to the task that names none. A cycle or a runaway chain: `task` itself is the root. A parent that cannot be read: the last task that could be
    is the root - and it is said once. Each of those is also appended to `problems` (a list, when given): the root is then a guess, and a
    read built on it is incomplete (`run_budget_scope`)."""
    seen, here, here_text = [str(task)], str(task), text
    for _ in range(ROOT_CHAIN_MAX):
        parent = _parent_of_text(here_text)
        if not parent or parent == here:
            return here
        if parent in seen:
            _say_budget_once("cycle:%s/%s" % (project, task), "%s/%s: its `parent:` chain loops at %s - the task itself is its root" % (project, task, parent))
            if problems is not None:
                problems.append("the `parent:` chain of %s loops at %s" % (task, parent))
            return str(task)
        parent_text = read_task(project, parent) if read_task else ""
        if not parent_text:
            _say_budget_once("parent:%s/%s" % (project, parent), "%s/%s: its parent %s cannot be read - %s is taken as the root of the run's budget" % (project, task, parent, here))
            if problems is not None:
                problems.append("the parent %s of %s cannot be read" % (parent, here))
            return here
        seen.append(parent)
        here, here_text = parent, parent_text
    _say_budget_once("chain:%s/%s" % (project, task), "%s/%s: its `parent:` chain is longer than %d - the task itself is its root" % (project, task, ROOT_CHAIN_MAX))
    if problems is not None:
        problems.append("the `parent:` chain of %s is longer than %d" % (task, ROOT_CHAIN_MAX))
    return str(task)


def _stage_of(root, name):
    """Whether `name` is a stage id the splitter gave a stage of `root` (`<root>-s<N>` then `-slug` or the end): `api-server-x` is not a stage of `api`."""
    return name.startswith(root + "-s") and bool(_ladder._STAGE_ID.match(name[len(root):]))


def run_budget_scope(project, task, rows, text="", read_task=None, deadline=None, margin_s=0):
    """The run's scope for the budget: `{"root", "tasks", "since", "incomplete"}`. The budget is per ROOT task: a stage, or a re-cut stage, bills against the task
    it was split from, so the ceiling is judged on the spend of the root's rooms and of every descendant task's since the ROOT run's start. The
    descendants are the tasks the rooms name that are stages of the root (`_stage_of`: the id a split gives its stages) and whose `parent:` chain
    reaches the root (a stage whose file cannot be read counts: its name says it is one). `since` is the root run's own start (its record; never refreshed by a
    re-cut), else the earliest start of the family's records. `incomplete` is "" or why the scope is a guess (a parent file that cannot be read, a
    cut family, task files not read before `deadline`): a read on it is not the whole run's, so a paid rung is held. `deadline` bounds the task-file reads
    (no read starts past it; what was not read makes the scope incomplete)."""
    problems = []

    def bounded(proj, name):
        if deadline is not None and time.time() >= deadline - margin_s:
            problems.append("the task files were not all read before the deadline (%s)" % name)
            return ""
        return read_task(proj, name)

    reader = bounded if read_task else None
    root = root_task(project, task, text, reader, problems)
    tasks = {str(task), root}
    seen = []
    for row in rows or ():
        name = str((row or {}).get("task") or "") if isinstance(row, dict) else ""
        if name and name not in tasks and name not in seen and _stage_of(root, name) and str(project) in _ledger_projects_of(row):
            seen.append(name)
    if len(seen) > FAMILY_MAX:
        problems.append("the run has more than %d stage tasks; the rest were not read" % FAMILY_MAX)
    for name in sorted(seen)[:FAMILY_MAX]:
        body = reader(project, name) if reader else ""
        if not body or root_task(project, name, body, reader, problems) == root:
            tasks.add(name)
    since = float(_runstate.read_run(project, root).get("since") or 0) if root != str(task) else 0.0
    if since <= 0:
        starts = [float(_runstate.read_run(project, name).get("since") or 0) for name in tasks]
        starts = [v for v in starts if v > 0]
        since = min(starts) if starts else 0.0
    return {"root": root, "tasks": tasks, "since": since, "incomplete": "; ".join(dict.fromkeys(problems))[:200]}


def _call_route(url, token, alias, since, timeout):
    """`(doc, why)` of one narrow read (the route's `spend_window.serve` answer, or None with a short
    reason). The request is the alias and its window only; the route's own token rides it."""
    columns = ["spend", "key_alias"] + (["spend_logs_metadata"] if alias == RUNG_ALIAS else [])    # the shared rung key: the metadata names the room
    body = json.dumps({"columns": columns, "since": since, "until": None, "key_alias": alias}).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"X-Rig-Api-Token": token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            raw = answer.read()
            status = getattr(answer, "status", None) or answer.getcode()
    except urllib.error.HTTPError as error:
        raw, status = error.read(), error.code
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return None, "the spend route did not answer (%s)" % error.__class__.__name__
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, "the spend route did not answer in JSON"
    if status != 200 or not isinstance(doc, dict) or not doc.get("ok"):
        return None, "the spend route answered %s" % status
    return doc, ""


def _spend_of(doc, alias):
    """`(spend, calls)` of one alias out of a serve answer: the rows the alias names, its `spend` in
    USD summed (a null spend is a free call, counted in `calls`). A row whose alias is not this one
    (a null included) counts for no read - the route filters, and a filter that did not run must not
    be double-counted across the run's keys."""
    names = doc.get("columns") or []
    if "spend" not in names or "key_alias" not in names:
        return 0.0, 0
    i_spend, i_alias = names.index("spend"), names.index("key_alias")
    spend, calls = 0.0, 0
    for values in doc.get("rows") or []:
        if not isinstance(values, (list, tuple)) or len(values) <= max(i_spend, i_alias):
            continue
        if values[i_alias] != alias:
            continue
        calls += 1
        try:
            spend += float(values[i_spend] or 0)
        except (TypeError, ValueError):
            pass
    return spend, calls


def _route_post(url, token, alias, since, timeout):
    return _call_route(url, token, alias, since, timeout)


def _lifted_by_owner(root, project, task, since, text="", readonly=False):
    """The owner's `cleared_on` lifted THIS run's budget park: the park store holds a `budget` park
    of the task made in this run (on or after its start) and the task file's `cleared_on` is dated
    on or after it (`parked.lifted`, the same reading the dispatcher's hold uses). When it stands,
    the owner already decided this run's ceiling is accepted and the check does not park again for
    it; a park OLDER than the run's start is of an older run (its task file edited since: the
    dispatcher's `park_over` already does not hold on it) and parks anew. Never raises; the park
    store unreadable reads as empty, and an over-budget answer then stands until the store stands
    again and the park can be lifted (the room does not open, nothing is asked).

    The clearance is read through `editsig.cleared_used` like every other park kind's: a `cleared_on` value is used ONCE, dated when it first reached the
    rig, so a same-day clearance the owner wrote for another park (and that was seen before this one) lifts nothing here. `text` is the task file's
    text when the caller has it (the bridge reads the file through the canvas shell); else the file under `root`."""
    try:
        if _parked is None or not (root or text) or not since:
            return False
        entry = (_parked.read_parks(_config.goal_dir()) or {}).get("%s/%s" % (project, task)) or {}
        if str(entry.get("kind") or "") != "budget" or float(entry.get("at") or 0) < float(since):
            return False
        if not text:
            with open(os.path.join(root, "docs", "TASKS", str(task) + ".md"), encoding="utf-8") as handle:
                text = handle.read(200000)
        cleared = _editsig.cleared_used(_config.goal_dir(), project, task, _taskfile.field(text, "cleared_on"), write=not readonly)
        return bool(_parked.lifted(entry, cleared))
    except Exception:                                               # noqa: BLE001
        return False


def _next_lane(cur, text=""):
    """The lane the run's next room starts on, as far as the record and the file say: the ladder's next rung (the run record's `next`), else the
    plan's lane, else the task file's own `lane:`. "" when none says."""
    cur = cur if isinstance(cur, dict) else {}
    return str((cur.get("next") or {}).get("lane") or (cur.get("plan") or {}).get("lane") or _taskfile.field(text, "lane") or "").strip()


def _held_unread(cur, text, why, lane_free, lane=""):
    """The hold sentence when the spend read did not stand and the next rung would be PAID, else "". A free rung proceeds (I10: toward free and the
    old behaviour); a lane that is not named, or that `lane_free` cannot answer for, is not proven free. Without `lane_free` (a caller that cannot tell
    a paid lane from a free one) nothing is held - today's behaviour. `lane` is the lane the caller actually asks for; only without it does the
    record's own next rung (`_next_lane`) stand in."""
    if lane_free is None:
        return ""
    lane = str(lane or "").strip() or _next_lane(cur, text)
    try:
        free = bool(lane) and bool(lane_free(lane))
    except Exception:                                               # noqa: BLE001 - not proven free is paid
        free = False
    if free:
        return ""
    return ("the run budget is set and its spend could not be read (%s); the next rung%s may cost money, so no room opens on it this tick"
            % (str(why or "no answer")[:120], " (lane %s)" % lane if lane else ""))


def _unread_held_at(cur, since):
    """When THIS window (`since`) was first held for a read that did not stand (`usage.unread_held`), None when it never was."""
    got = ((cur.get("usage") or {}).get("unread_held") if isinstance(cur, dict) else None)
    if not (isinstance(got, dict) and _same_window(got.get("since"), since)):
        return None
    try:
        return float(got.get("at") or 0) or None
    except (TypeError, ValueError):
        return None


def _unread_baseline(cur):
    """Whether the unread hold kept in the run record was begun with a readable clearance baseline; a hold written before the flag existed counts as one."""
    got = ((cur.get("usage") or {}).get("unread_held") if isinstance(cur, dict) else None)
    return not (isinstance(got, dict) and got.get("baseline") is False)


def _cleared_seen(root, project, task, text="", readonly=False):
    """`(readable, cleared)`: whether the task file could be read at all, and the epoch its `cleared_on:` first reached the rig (`editsig.cleared_used`, the
    reading every park kind's lift uses) - None when it names no date or the file cannot be read. `readonly` dates nothing. Never raises."""
    try:
        if not text and root:
            text = _budget_task_text(root, project, task)
        if not text:
            return False, None
        return True, _editsig.cleared_used(_config.goal_dir(), project, task, _taskfile.field(text, "cleared_on"), write=not readonly)
    except Exception:                                               # noqa: BLE001 - a clearance that cannot be read lifts nothing
        return False, None


def _unread_verdict(project, task, cur, usage, text, why, lane_free, lane, root, since, readonly):
    """The hold of a read that did not stand (`_held_unread`) - unless the OWNER lifted it for this run: the same `cleared_on` that lifts a `budget` park
    (`_lifted_by_owner`), first seen AFTER this window was first held (`unread_held`, kept in the run record's usage slot for the window). A clearance already in
    the file when the hold began lifts nothing (it is dated before it). The lift is recorded in `usage` (`unread_lifted`: when, the clearance, the reason and
    the catalogue sentence) and said once; the hold sentence tells the owner how to lift it. Writes into `usage` only (the caller writes the slot). "" or the hold.
    A hold begun while the task file could not be read has no clearance baseline (`baseline` False): a `cleared_on` that was already in the file would be
    "first seen" only on the first readable look, after the hold - so that look sets the baseline (the hold's `at` moves past the clearance it finds) and
    lifts nothing; only a value first seen after a readable hold can lift it."""
    hold = _held_unread(cur, text, why, lane_free, lane)
    if not hold:
        return ""
    readable, cleared = _cleared_seen(root, project, task, text, readonly)
    first = _unread_held_at(cur, since)
    now = time.time()
    # Known limit: a genuine clearance dated by ANOTHER reader while this reader was blind cannot lift a hold begun blind (the hold's baseline moves past it): the
    # owner lifts it with a NEW date (`budget.unread_hint` says so).
    if first is None:                                               # the first hold of this window: a clearance already there predates it
        usage["unread_held"] = {"since": since, "at": max(now, (cleared or 0.0) + 1.0), "baseline": readable}
        return hold + " " + _i18n.t("budget.unread_hint")
    if not _unread_baseline(cur):                                   # held with no readable clearance yet: this read is the baseline, if it can be read
        usage["unread_held"] = ({"since": since, "at": max(first, now, cleared or 0.0), "baseline": True} if readable
                                else {"since": since, "at": first, "baseline": False})
        return hold + " " + _i18n.t("budget.unread_hint")
    usage["unread_held"] = {"since": since, "at": first, "baseline": True}
    if cleared is None or cleared <= first:
        return hold + " " + _i18n.t("budget.unread_hint")
    said = _i18n.t("budget.unread_lifted", project=project, task=task, why=str(why or "no answer")[:160])
    usage["unread_lifted"] = {"since": since, "at": time.time(), "cleared": cleared, "why": str(why or "")[:200], "said": said[:400]}
    _say_budget_once("unread-lifted:%s/%s" % (project, task), said)
    return ""


def over_budget(project, task, rows, cur, deadline=None, post=None, root="", text="", lane_free=None, readonly=False, scope=None, lane="", margin_s=5, records_dir=None):
    """The run's budget check, at the room-opening decision (`scouting.before_room`): read the run's
    ledger (its rooms' own keys, the spend log since the run's start) into the run record, and park
    the run when it reached the ceiling. Returns `(parked, hold)`: `parked` True when this call
    parked it (the dispatcher opens no room; the record's own report line says the fact, and the
    dispatcher's resume line carries it); `hold` a sentence when nothing was parked but no room
    may open THIS tick (see below), else "".

    Never raises. Unset knob, no run record, no room key: `(False, "")` - today's behaviour (I10).
    A read that does not stand is not evidence: the run parks only on spend the read proved, and
    the record's usage slot says why. Nor is it a licence to spend: with a budget set and a read that
    did not stand, a room whose next rung (`lane_free` says which lanes are free; `_next_lane`) is not
    proven free is HELD for this tick (`hold`), and a free rung proceeds. Without `lane_free` nothing is
    held. `text` is the task file's text when the caller has it. The owner's `cleared_on` over this run's budget park lifts it
    for the run (see `_lifted_by_owner`), and the same `cleared_on`, first seen after the run was first held for an unread spend, lifts that hold for
    the run (`_unread_verdict`: a run held by a room whose spend cannot be told goes on when the owner says so; recorded in the usage slot). `deadline` (an absolute time, the tick's end) stops the
    read early: what was read then is a floor, and a floor at or over the ceiling parks, under it
    does not.

    The ledger is the run's own: with a `scope` (`run_budget_scope`: the ROOT task, its stages and the root run's start) the spend of every room of the root and of
    its descendant tasks counts, since the root run's start; without one, the one task. It counts the rooms' own keys (the NEWEST `MAX_ALIASES`; a cut
    read is incomplete), the shared last-chance key's rows of those rooms (read when a room's record says it was moved there; rows that name no room make
    the read incomplete), and reviewer rooms. `lane` is the lane the caller asks for (it outranks the record's next rung when a read did not stand).
    A failure of the check itself holds a paid rung the same way a read that did not stand does. `margin_s` is what is kept of `deadline`."""
    cur = cur if isinstance(cur, dict) else {}
    try:
        budget = budget_usd()
        if budget is None:
            return False, ""
        scope = scope if isinstance(scope, dict) and scope.get("tasks") else None
        tasks = set(scope["tasks"]) if scope else {str(task)}
        since = float(cur.get("since") or cur.get("at") or 0)
        if since <= 0:
            return False, ""                                        # no run record with a start: nothing to budget
        if scope and float(scope.get("since") or 0) > 0:
            since = float(scope["since"])                           # the ROOT run's start: a stage's own start is later
        incomplete = str((scope or {}).get("incomplete") or "")     # the scope itself is a guess (an unreadable parent, a cut family, files not read in time)
        by_cid = {str(r.get("_cid") or ""): r for r in rows or () if isinstance(r, dict) and r.get("_cid")}
        # a room KNOWN to have ended before the run began made no call in it (`_ended_before`); a room made before every record carried `keyed` is read by the alias
        # its key was minted under (`_with_keys`)
        rooms = _with_keys([r for r in _ledger_rooms(rows, project, tasks) if not _ended_before(r, since, by_cid, records_dir)], by_cid)
        keyless = [r for r in rooms if _keyless(r)]
        if keyless:                                                 # a room on the shared key (its key request failed: `no: ...`, or no alias can be told): its spend cannot be told from the log
            incomplete = incomplete or "a room of the run has no key of its own (%s): its spend cannot be told" % str(keyless[0].get("_cid") or "?")[:8]
        now = time.time()
        known = _known_of(cur, since)                               # every key an earlier read of this window met: a room's record can be gone, its key's spend is still the run's
        ended = {}
        for row in rooms:
            if _has_own_key(row):
                alias = str(row.get("keyed")).strip()
                ended[alias] = ended.get(alias, True) and _room_ended(row)
        room_aliases = _all_key_aliases(rooms)
        gone = [a for a in known if a not in ended and a not in room_aliases]
        for alias in gone:
            ended[alias] = True                                     # no room of the records holds it any more: over
        all_aliases = gone + room_aliases
        seen_over = {a: (known.get(a) or now) for a in all_aliases if ended.get(a)}      # when a key's room was first seen over
        all_settled = _settled_of(cur, since)
        settled = {a: v for a, v in all_settled.items() if ended.get(a, True)}         # a room live again (an operator's resume) is read again
        reopened = sorted(a for a in all_settled if a not in settled)  # ...and its old total is not merged back from the record (`_merge_usage`)
        stale =sorted((a for a, v in settled.items() if now - v[2] >= SETTLE_REREAD_S), key=lambda a: settled[a][2])
        todo = [a for a in all_aliases if a not in settled]
        live = [a for a in todo if not ended.get(a)]
        finished = [a for a in todo if ended.get(a)]
        aliases = live[-MAX_ALIASES:]
        if len(aliases) < MAX_ALIASES:
            aliases += finished[-(MAX_ALIASES - len(aliases)):]
        cut = len(aliases) < len(todo)
        rereads = stale[:max(0, MAX_ALIASES - len(aliases))]       # a kept total is read again when a request is free: spend that came after it was kept (a late write, a woken room) is found
        rung_cids = _rung_rooms(rooms)
        if not aliases and not rung_cids and not settled and not incomplete:
            return False, ""                                        # no room key of its own: the ledger has nothing to attribute
        keep_known = _known_to_keep(all_aliases, seen_over, ended)
        url, token = _spend_route()
        if not url or not token:
            usage = {"at": time.time(), "since": since, "spend": None, "calls": 0, "budget": budget,
                     "aliases": aliases, "complete": False, "why": "no route to the spend log"}
            if settled:                                             # what is already kept stays kept (`_merge_usage` keeps the rest under the record's lock)
                usage["settled"] = {"since": since, "keys": dict(settled)}
            if keep_known:
                usage["known"] = {"since": since, "keys": keep_known}
            if reopened:
                usage["reopened"] = reopened
            hold = _unread_verdict(project, task, cur, usage, text, usage["why"], lane_free, lane, root, since, readonly)
            if not readonly:
                _runstate.note_usage(project, task, usage, merge=_merge_usage)
            return False, hold
        floor_since = max(since - SINCE_SKEW_S, now - ROUTE_MAX_DAYS * 86400)
        post = post or _route_post
        spend, calls, why, aliases_read, rung_read = 0.0, 0, incomplete, [], False
        for got_spend, got_calls, _at in settled.values():
            spend += got_spend
            calls += got_calls
        newly = {}
        reads = [(alias, False) for alias in aliases] + ([(RUNG_ALIAS, True)] if rung_cids else []) + [(alias, False) for alias in rereads]
        for alias, is_rung in reads:
            again = alias in rereads
            left = None if deadline is None else deadline - margin_s - time.time()
            if left is not None and left <= 0:                      # no floor past the deadline: what is not read is not read, and the read says so
                if not again:
                    why = why or "the tick's deadline cut the read"
                break
            timeout = READ_TIMEOUT_S if left is None else min(READ_TIMEOUT_S, left)
            doc, call_why = post(url, token, alias, floor_since, timeout)
            if is_rung:
                rung_read = True
            elif not again:
                aliases_read.append(alias)
            if doc is None:
                if not again:                                       # a kept total that could not be read again stands as it was
                    why = why or call_why
                continue
            if is_rung:
                got, got_calls, attributed = _rung_spend_of(doc, rung_cids, project, tasks)
                if not attributed:
                    why = why or "the last-chance key's rows do not all name their room"
            else:
                got, got_calls = _spend_of(doc, alias)
                if again:                                           # replaces the kept total, never lowers it
                    kept = settled[alias]
                    got, got_calls = max(got, kept[0]), max(got_calls, kept[1])
                    spend -= kept[0]
                    calls -= kept[1]
                    newly[alias] = [got, got_calls, now]
                elif ended.get(alias) and now - seen_over.get(alias, now) >= SETTLE_GRACE_S:
                    newly[alias] = [got, got_calls, now]            # a finished room's key stands once its end is a while behind (the log writes late): kept in the record
            spend += got
            calls += got_calls
            if spend >= budget:
                break                                               # proven: the rest of the run's keys add spend, not subtract it
        if cut:
            why = why or "the run has more than %d room keys to read at once; the rest are read on the next ask" % MAX_ALIASES
        complete = not why and len(aliases_read) == len(aliases) and (rung_read or not rung_cids) and not cut
        usage = {"at": now, "since": since, "spend": spend, "calls": calls, "complete": complete,
                 "budget": budget, "aliases": aliases, "read": aliases_read, "why": why}
        if settled or newly:
            usage["settled"] = {"since": since, "keys": dict(settled, **newly)}
        if keep_known:
            usage["known"] = {"since": since, "keys": keep_known}
        if scope:
            usage["root"] = str(scope.get("root") or "")
        if reopened:
            usage["reopened"] = reopened
        # the spend is unknown, and under the ceiling only as far as it was read: a paid rung is held, unless the owner lifted the hold for this run
        hold = _unread_verdict(project, task, cur, usage, text, why, lane_free, lane, root, since, readonly) if spend < budget and not complete else ""
        if not readonly:
            _runstate.note_usage(project, task, usage, merge=_merge_usage)
        if spend >= budget:
            if _lifted_by_owner(root, project, task, since, text, readonly=readonly):
                return False, ""                                    # the owner's `cleared_on` is this run's word over the ceiling
            reason = ("run budget of $%.2f reached: $%.2f spent in %d call(s) on %s since the run started"
                      % (budget, spend, calls, ", ".join(aliases_read)[:120]))
            if why:
                reason += "; the read did not stand in full (%s) - the proven part already reached the ceiling" % why[:120]
            if readonly:
                return False, reason                                # a read-only question parks nothing: the sentence is the hold
            if _parked is not None:
                _parked.park(_config.goal_dir(), project, task, "budget", reason)
            _runstate.note_park(project, task, "budget", reason)
            return True, ""
        return False, hold
    except Exception as error:                                      # noqa: BLE001 - the budget is evidence, not the door; but a check that failed proves no spend
        return False, held_on_failure(project, task, error, lane_free=lane_free, cur=cur, text=text, lane=lane)


def held_on_failure(project, task, error, lane_free=None, cur=None, text="", lane=""):
    """The hold sentence for a budget check that RAISED: with the budget on, a paid rung (`lane_free` cannot prove the lane free) is held exactly like an
    unread spend log, a free one goes on; said once per TOLD_EVERY_S. "" when the budget is off, or the caller cannot tell paid from free. Never raises."""
    try:
        if not is_on():
            return ""
        why = "the budget check failed: %s" % error.__class__.__name__ if isinstance(error, BaseException) else str(error or "the budget check failed")[:120]
        _say_budget_once("failure", "%s/%s: %s - a paid rung is held" % (project, task, why))
        return _held_unread(cur if isinstance(cur, dict) else {}, text, why, lane_free, lane)
    except Exception:                                               # noqa: BLE001
        return ""


def _budget_task_text(root, project, task):
    """The task file's text under `root` (`<root>/docs/TASKS/<task>.md`, else `done/<task>.md`), "" when it cannot be read."""
    for sub in ("", "done"):
        try:
            with open(os.path.join(root, "docs", "TASKS", sub, str(task) + ".md"), encoding="utf-8") as handle:
                return handle.read(200000)
        except (OSError, TypeError):
            continue
    return ""


def ensure_budget_run(project, task, root="", text=""):
    """The run record exists before a room opens (the budget's lazy start, B2): a task no route/plan/split commit ever touched - a `scout: skip`
    bypass, a stage that already carries its `lane:`, a task run whole - has no record, and the budget is read from the record's start. Only when a
    budget is set (unset: nothing is written, I10). An existing record of the same version is left as it is. Never raises."""
    try:
        if not is_on():
            return False
        return _runstate.ensure_run(project, task, text or _budget_task_text(root, project, task))
    except Exception:                                               # noqa: BLE001
        return False


GONE_SUFFIX = ".goal.json.gone"      # `records.retire_gone_record`: the record of a room the canvas forgot, set aside
_GONE_MEMO = {}                       # path -> (mtime, row): a set-aside record is read once (they only accumulate)
GONE_MEMO_MAX = 2000                  # entries `_GONE_MEMO` keeps: a long-lived process may be handed more than one spelling or folder


def _gone_rows(folder):
    """The set-aside goal records in `folder` (`*.goal.json.gone`) as ledger rows (`_cid`, `_gone`): a short-lived reviewer is swept between two reads of the ledger, and the
    money its key spent is still the run's. Each file is read once per change of its mtime (`_GONE_MEMO`, keyed by the folder without a trailing slash, so
    a file that went is forgotten however the folder was spelled, and bounded by `GONE_MEMO_MAX`). [] when the folder cannot be listed. Never raises."""
    try:
        folder = str(folder).rstrip("/" + os.sep) or str(folder)
        names = [n for n in os.listdir(folder) if n.endswith(GONE_SUFFIX)]
    except (OSError, TypeError):
        return []
    out, seen = [], set()
    for name in names:
        path = os.path.join(folder, name)
        seen.add(path)
        try:
            mtime = os.stat(path).st_mtime
            kept = _GONE_MEMO.get(path)
            if not kept or kept[0] != mtime:
                with open(path, encoding="utf-8") as handle:
                    row = json.load(handle)
                kept = _GONE_MEMO[path] = (mtime, row if isinstance(row, dict) else None)
        except (OSError, ValueError):
            continue
        if kept[1] is not None:
            out.append(dict(kept[1], _cid=name[:-len(GONE_SUFFIX)], _gone=True, _written_at=kept[0]))
    for path in [p for p in _GONE_MEMO if p not in seen and os.path.dirname(p) == folder]:
        _GONE_MEMO.pop(path, None)
    if len(_GONE_MEMO) > GONE_MEMO_MAX:                              # another folder's entries go first, then all but this read's
        for path in [p for p in _GONE_MEMO if p not in seen]:
            _GONE_MEMO.pop(path, None)
    return out


def _with_gone(rows, folder):
    """`rows` and the set-aside records of `folder` whose room the rows do not hold (`_gone_rows`)."""
    rows = [r for r in rows or () if isinstance(r, dict)]
    held = {str(r.get("_cid") or "") for r in rows}
    return rows + [r for r in _gone_rows(folder) if r["_cid"] not in held]


def admit_run(project, task, rows, cur=None, root="", text="", deadline=None, lane_free=None, post=None, readonly=False, read_task=None, lane="", margin_s=5,
              records_dir=None):
    """`(hold, why)`: may a room open on this task now, as far as the run's budget says. THE one entry for every room-opening path - the dispatcher's
    pick (`dispatcher.scouting.run_gate`) and the bridge's own starts (`admission.may_start`: heir and fix rooms, resumes) - so no path opens a room
    the budget would have held. With no budget set: `(False, "")`, nothing read, nothing written (I10). Otherwise the run record is started if it is
    missing (`ensure_budget_run`), the ledger is read and the run parked when it reached the ceiling (`over_budget`), and a read that did not stand holds a
    paid rung (B3). `why` is the sentence for the refusal. Never raises.

    The budget is per ROOT task (`run_budget_scope`): `read_task(project, name)` gives the text of another task's file (default: under `root`), so the `parent:`
    chain can be followed. `lane` is the lane the caller asks for; `deadline` / `margin_s` bound the whole read. `records_dir` is the goal-records folder the `rows`
    were read from (default `config.goal_dir()`): its set-aside records (`_gone_rows`) count too, and an ended room is dated by its record's last write."""
    try:
        if not is_on():
            return False, ""
        records_dir = records_dir or _config.goal_dir()
        rows = _with_gone(rows, records_dir)
        text = text or _budget_task_text(root, project, task)
        if text and not readonly:
            _runstate.ensure_run(project, task, text)
        cur = _runstate.read_run(project, task) or (cur if isinstance(cur, dict) else {})
        if read_task is None and root:
            def read_task(proj, name):
                return _budget_task_text(root, proj, name)
        if not text and read_task is not None:
            text = read_task(project, task) or ""
            if text and not readonly:
                _runstate.ensure_run(project, task, text)
            cur = _runstate.read_run(project, task) or cur
        try:
            scope = run_budget_scope(project, task, rows, text, read_task, deadline=deadline, margin_s=margin_s)
        except Exception as error:                                  # noqa: BLE001 - a scope that cannot be told leaves the one task: said, and the read is incomplete
            _say_budget_once("scope", "%s/%s: the run's root task could not be told (%s)" % (project, task, error.__class__.__name__))
            scope = {"root": str(task), "tasks": {str(task)}, "since": 0.0, "incomplete": "the run's root task could not be told"}
        is_parked, hold = over_budget(project, task, rows, cur, deadline=deadline, post=post, root=root, text=text, lane_free=lane_free, readonly=readonly,
                                      scope=scope, lane=lane, margin_s=margin_s, records_dir=records_dir)
        if is_parked:
            return True, str((_runstate.read_run(project, task) or {}).get("parked_detail") or "the run's budget is spent")
        return (True, hold) if hold else (False, "")
    except Exception as error:                                      # noqa: BLE001
        held = held_on_failure(project, task, error, lane_free=lane_free, text=text, lane=lane)
        return (True, held) if held else (False, "")


HOST_ASK_TIMEOUT_S = 3        # the bridge's question to the panel: short, the moves it guards are retried on the next sweep
HOST_ASK_CACHE_S = 30         # an answer kept per (project, task, next lane, paid, readonly)
HOST_ASK_FAIL_CACHE_S = 5     # a failure kept just long enough that one sweep does not wait 3 s per room
HOST_PROBE_FAIL_KEEP_S = 60   # a panel that did not answer whether a budget is set is not asked again for this long, by ANY process of the host (kept in the state folder: goal-watch is a process per room per pass) - with no budget and the panel down, a room operation costs at most one bounded ask per this, never one per move
CONFIGURED_CACHE = "run-budget-configured:"     # the `common.diskcache` name of the panel's last word on whether a budget is set (+ the panel's url; never the token)
HOST_LAST_ON_KEEP_S = 6 * 3600   # the panel's last DEFINITE "a budget is set" is kept this long, by every process of the host: while it holds, an ask that failed means "on"
#                                  (a paid move is held) and a kept failure never reads as "known off" (`_last_on_fresh`); the panel's definite "no budget" ends it
LAST_ON_CACHE = "run-budget-last-on:"           # its `common.diskcache` name (+ the panel's url)
HOST_ASK_CACHE = {}         # key -> (until, hold, reason)
HOST_ASK_CACHE_MAX = 200      # entries kept: a long-lived bridge asks about many tasks
COULD_NOT_ASK = "the run budget could not be asked"


def reads_locally():
    """Whether THIS process can read the budget's own configuration: the knob is set here (environment), or `/etc/rig.conf` is readable here (the
    host: the panel, the dispatcher, the watchdogs - then an unset knob really is "off"). The bridge container has neither, so its `is_on()` says
    nothing and the answer is the host's (`ask_host`)."""
    if is_on():                                                     # also puts the rigconf directories on sys.path (`config._setting`)
        return True
    try:
        import importlib.util
        return importlib.util.find_spec("rigconf") is not None
    except Exception:                                               # noqa: BLE001
        return False


BRIDGE_FLAG = "RUN_BUDGET_CONFIGURED"     # what the host tells the bridge container (compose env, filled by `rig-stack-env` from rig.conf): "on" when the ceiling is set there


def bridge_knows_budget_on():
    """Whether the host told THIS process that a run budget is configured (`BRIDGE_FLAG`). The bridge has no `/etc/rig.conf`: this is its only knowledge of the knob.
    Unset or "off": the budget is not known to be on, and a paid move is not held for want of a channel (I10: the old behaviour)."""
    return _knob(BRIDGE_FLAG, "").lower() in ("on", "1", "true", "yes")


def bridge_knows_budget_off():
    """Whether the host told THIS process the budget is OFF (`BRIDGE_FLAG` set to off/0/false/no): then nothing is asked and nothing is held (I10). Unset says nothing: the bridge may still ask."""
    return _knob(BRIDGE_FLAG, "").lower() in ("off", "0", "false", "no")


def _panel_door():
    """`(url, token)` of the panel the bridge asks, or ("", "") when this process has no channel to one."""
    url = str(_config.PANEL_BASE_URL or "").rstrip("/")
    if not url:
        return "", ""
    try:
        with open(_config.PANEL_TOKEN_FILE, encoding="utf-8") as handle:
            return url, handle.read().strip()
    except OSError:
        return url, ""


def _ask_panel(url, token, body):
    """The panel's answer dict for `POST /api/run-budget`, or None when it did not stand (no answer, a refusal, a body that is not the answer)."""
    request = urllib.request.Request(url + "/api/run-budget", data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "X-Panel-Token": token})
    try:
        with urllib.request.urlopen(request, timeout=HOST_ASK_TIMEOUT_S) as response:
            got = json.loads(response.read().decode("utf-8") or "{}")
    except Exception:                                               # noqa: BLE001
        return None
    return got if isinstance(got, dict) and isinstance(got.get("hold"), bool) else None


_CONFIGURED = {}              # (panel url, token) -> (until, on): the panel's last word on whether a budget is configured (on None: the last ask failed - the flag decides)


def _note_configured(door, on, now, keep):
    """Keep the panel's word `on` (True, False, or None for an ask that failed) for `keep` seconds: in this process, and in the state folder for every other
    process of the host (`common.diskcache`: goal-watch is a fresh process per room per pass, and its memory dies with it)."""
    if len(_CONFIGURED) >= HOST_ASK_CACHE_MAX:
        _CONFIGURED.clear()
    _CONFIGURED[door] = (now + keep, on)
    try:
        _diskcache.keep(CONFIGURED_CACHE + str(door[0]), {"on": on, "until": now + keep})
    except Exception:                                               # noqa: BLE001 - the memory still holds it
        pass
    if on is not None:                                              # a definite word: "on" is kept long (`HOST_LAST_ON_KEEP_S`), "off" ends it
        try:
            _diskcache.keep(LAST_ON_CACHE + str(door[0]), {"at": now} if on else {})
        except Exception:                                           # noqa: BLE001
            pass


BRIDGE_FLAG_AT = "RUN_BUDGET_CONFIGURED_AT"   # when `rig-stack-env` last WROTE the flag (epoch seconds, written with it, only when its value changed): how a flag is judged newer than the panel's last "on"


def _flag_off_is_newer(at):
    """Whether the host's flag says OFF and was written AFTER `at` (the panel's last definite "on"): the owner turned the budget off, recreated the bridge, and the panel
    is down - the kept "on" is stale then. A flag with no stamp (an older host) is never judged newer, and a stale "off" written BEFORE the last "on" never wins
    (the owner set the budget again and did not recreate the bridge). Never raises."""
    try:
        return bridge_knows_budget_off() and float(_knob(BRIDGE_FLAG_AT, "") or 0) > float(at)
    except (TypeError, ValueError):
        return False


def _last_on_fresh(door, now):
    """Whether the panel's last DEFINITE word on the budget (not a failed ask) was "on", less than `HOST_LAST_ON_KEEP_S` ago (the state folder: every process
    of the host) and not older than a flag that says off (`_flag_off_is_newer`). While it is, a failed ask means the budget is on. Never raises."""
    try:
        got = _diskcache.disk_cached(LAST_ON_CACHE + str(door[0]), HOST_LAST_ON_KEEP_S, lambda: None)
        if not (isinstance(got, dict) and 0 <= now - float(got.get("at") or 0) < HOST_LAST_ON_KEEP_S):
            return False
        return not _flag_off_is_newer(got.get("at"))
    except Exception:                                               # noqa: BLE001 - nothing kept
        return False


def _failed_means_on(door, now):
    """What a failed ask (now, or one kept) says about the budget: on when the host's flag says so (`bridge_knows_budget_on`) or the panel's last definite
    word was "on" (`_last_on_fresh`); otherwise not known on (I10)."""
    return bridge_knows_budget_on() or _last_on_fresh(door, now)


def _kept_configured(door, now):
    """`(found, on)`: the panel's last word on whether a budget is set while it is still kept (this process's memory, else the state folder), with `on` None
    for an ask that failed; `(False, None)` when nothing is kept. Never raises."""
    kept = _CONFIGURED.get(door)
    if kept and kept[0] > now:
        return True, kept[1]
    try:
        got = _diskcache.disk_cached(CONFIGURED_CACHE + str(door[0]), max(HOST_PROBE_FAIL_KEEP_S, HOST_ASK_CACHE_S), lambda: None)
        if isinstance(got, dict) and float(got.get("until") or 0) > now:
            on = None if got.get("on") is None else bool(got.get("on"))
            _CONFIGURED[door] = (float(got["until"]), on)
            return True, on
    except Exception:                                               # noqa: BLE001 - nothing kept
        pass
    return False, None


def known_off(now=None):
    """True only when THIS process knows, WITHOUT asking anyone now, that no run budget is configured (I10: a guard asks this first and costs nothing then):
    where the configuration is readable, the knob is unset; in the bridge, the panel's last kept word says off, or its last ask failed and neither the host's
    flag nor the panel's last definite word (`_failed_means_on`) says on, or there is no panel and the flag does not say on - exactly the cases in which
    `ask_host` / `admission.budget_hold` would hold nothing. A bridge that has asked nothing yet does not know (False). Never raises."""
    try:
        if reads_locally():
            return not is_on()
        url, token = _panel_door()
        if not url:
            return not bridge_knows_budget_on()
        now = time.time() if now is None else now
        found, on = _kept_configured((url, token), now)
        if not found:
            return False
        return (not _failed_means_on((url, token), now)) if on is None else not on
    except Exception:                                               # noqa: BLE001 - not known
        return False


def configured(ask=None, now=None):
    """Whether a run budget is configured, as far as THIS process can know: where the configuration is readable (`reads_locally`: the host, the panel, the
    dispatcher) the knob itself (`is_on`). In the bridge container, which reads no rig.conf, the PANEL is asked (`POST /api/run-budget`, `probe`; its answer
    kept `HOST_ASK_CACHE_S`, and every task answer `ask_host` gets refreshes it): its `budget_on` is the answer, and a panel that says "no budget" changes nothing
    (I10). The host's flag (`BRIDGE_FLAG`) decides only what a FAILED ask means - or no panel at all: on, the budget is taken as configured (a paid move that cannot
    be judged is held); off or unset, it is not (the old behaviour). A failed ask is kept `HOST_PROBE_FAIL_KEEP_S` across the host's processes. Never raises."""
    try:
        if reads_locally():
            return is_on()
        now = time.time() if now is None else now
        url, token = _panel_door()
        if not url:
            return bridge_knows_budget_on()
        found, on = _kept_configured((url, token), now)
        if found:
            return _failed_means_on((url, token), now) if on is None else bool(on)
        got = (ask or _ask_panel)(url, token, {"probe": True, "project": "", "task": "", "next_lane": "", "paid": False, "readonly": True}) if token else None
        if isinstance(got, dict) and isinstance(got.get("hold"), bool):
            _note_configured((url, token), bool(got.get("budget_on")), now, HOST_ASK_CACHE_S)
            return bool(got.get("budget_on"))
        _note_configured((url, token), None, now, HOST_PROBE_FAIL_KEEP_S)
        return _failed_means_on((url, token), now)
    except Exception:                                               # noqa: BLE001
        try:
            return bridge_knows_budget_on()
        except Exception:                                           # noqa: BLE001
            return False


def ask_host(project, task, next_lane="", paid=False, readonly=False, ask=None, now=None):
    """The run budget's answer from the HOST, for a process that cannot read the budget's configuration (the bridge): `(asked, hold, reason)`.
    `asked` False: this process has no channel to a panel at all (no URL set) - the caller decides by the host's flag. Otherwise `hold` and `reason` are
    the panel's (`rigcore.panel.dispatching.run_budget_action`, which runs `admit_run` where rig.conf, the runs dir and the spend token are), or, when
    the panel did not answer, a PAID move is held with `COULD_NOT_ASK` (money that cannot be asked about is not a yes) when the host said a budget is set (`bridge_knows_budget_on`), else - and for a free one - it goes on (I10).
    The panel is asked whatever the flag says (a flag the bridge was started with can be stale: the owner set the budget and did not recreate the bridge); the flag
    only decides what a FAILED ask does. Kept `HOST_ASK_CACHE_S` per (project, task, next_lane, paid, readonly). The panel's last kept word on whether a budget is
    set comes first (`_kept_configured`): off, nothing is asked (I10); an ask that failed within `HOST_PROBE_FAIL_KEEP_S` is not repeated - the answer is the one a
    failed ask gives - so a panel that is down costs one bounded ask per that window, not one per move. Never raises."""
    try:
        url, token = _panel_door()
        if not url:
            return False, False, ""
        now = time.time() if now is None else now
        found, on = _kept_configured((url, token), now)
        if found and on is False:
            return True, False, ""                                  # the panel said a moment ago that no budget is set (I10)
        if found and on is None:                                    # the panel did not answer a moment ago: not asked again yet
            hold_it = bool(paid) and _failed_means_on((url, token), now)
            return True, hold_it, (COULD_NOT_ASK if hold_it else "")
        key = (str(project), str(task), str(next_lane or ""), bool(paid), bool(readonly))
        kept = HOST_ASK_CACHE.get(key)
        if kept and kept[0] > now:
            return True, kept[1], kept[2]
        body = {"project": str(project), "task": str(task), "next_lane": str(next_lane or ""), "paid": bool(paid), "readonly": bool(readonly)}
        got = (ask or _ask_panel)(url, token, body) if token else None
        if not (isinstance(got, dict) and isinstance(got.get("hold"), bool)):
            # the panel did not answer: a paid move is held only when a budget is known to be set - the host's flag, or the panel's own word a moment ago or its
            # last definite word within `HOST_LAST_ON_KEEP_S` (I10)
            hold_it = bool(paid) and (bool(found and on) or _failed_means_on((url, token), now))
            result, keep = (hold_it, COULD_NOT_ASK if hold_it else ""), HOST_ASK_FAIL_CACHE_S
            if not (found and on):                                  # a budget the panel just said is on stays known on: the next move asks again
                _note_configured((url, token), None, now, HOST_PROBE_FAIL_KEEP_S)
        elif not got.get("budget_on"):
            result, keep = (False, ""), HOST_ASK_CACHE_S            # I10: the budget is off on the host, nothing held
            _note_configured((url, token), False, now, HOST_ASK_CACHE_S)
        else:
            result, keep = (bool(got["hold"]), str(got.get("reason") or "the run budget holds this task") if got["hold"] else ""), HOST_ASK_CACHE_S
            _note_configured((url, token), True, now, HOST_ASK_CACHE_S)
        if len(HOST_ASK_CACHE) >= HOST_ASK_CACHE_MAX:               # bounded: the expired answers go, then the oldest
            for old in [k for k, v in HOST_ASK_CACHE.items() if v[0] <= now] or sorted(HOST_ASK_CACHE, key=lambda k: HOST_ASK_CACHE[k][0])[:HOST_ASK_CACHE_MAX // 2]:
                HOST_ASK_CACHE.pop(old, None)
        HOST_ASK_CACHE[key] = (now + keep, result[0], result[1])
        return True, result[0], result[1]
    except Exception:                                               # noqa: BLE001 - the budget is evidence, not the door
        return False, False, ""


__all__ = ["BRIDGE_FLAG", "bridge_knows_budget_on", "configured", "MAX_ALIASES", "READ_TIMEOUT_S", "SINCE_SKEW_S", "HOST_READ_DEADLINE_S", "RUNG_ALIAS", "admit_run", "ask_host", "bridge_knows_budget_off", "budget_usd", "ensure_budget_run", "held_on_failure",
           "over_budget", "is_on", "known_off", "reads_locally", "root_task", "run_budget_scope"]
