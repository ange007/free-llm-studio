"""`rigcore.merge.breaker` - auto-merge stops on a consequence, not on a count.

The owner, 2026-10-18: a daily count of automatic merges slows a good merge as much as a bad one (one project hit 3 at 01:30 and merged
nothing for the rest of the day) and does not stop the first bad one. Every automatic merge already passed a green run, the review, the diff
caps and a head check; what is left to watch is what it DID to the base. So:

* after an automatic merge lands, the project's base is measured: `onbase.failures_on_base` at the base's head now - one full suite in the
  canonical checkout (the checkout the merge fast-forwarded), the same measurement and the same failing-test identities the gate uses for
  "red only where the base is red". The base's failures at the head the merge was made on (`before`, taken from the same store when the gate or the
  dispatcher had measured it, else "green" unless the gate itself accepted a red-only-where-the-base-is-red run) are the baseline: a failure
  the merge added is one whose count is higher now than it was.
* new failures, or a merge the owner reverts from its card, trip the PROJECT's breaker: auto-merge there stops, every mergeable task of the
  project is handed to the owner with the reason (`policy.automerge_hold`, kind `breaker`, which `cause.gate_of` turns into the merge card), and
  ONE notice names the merge (task, sha) and the new failures. While a merge is not yet measured, the next automatic merge into that project waits
  (a suite run), so the first bad merge is the last one.
* it resets only by the owner (`breaker_reset`: the panel's project action `automerge_reset`, rig-ops `automerge_reset`) or when the base is green
  again on a later head (`breaker_recheck`). A pre-existing red the merge did not add never trips it; a base that cannot be measured (ServerKit down,
  a checkout that does not hold the merge) trips nothing - the watch is dropped after `BREAKER_SETTLE_MAX_S`, the rig's own fault is not the project's.

One small JSON store beside the goal records (`automerge-breaker.json`, the directory the bridge and the panel both read): `{"watch": {project:
[merge, ...]}, "tripped": {project: trip}}`. The measuring runs on a daemon thread (a suite takes minutes; the auto-merge pass must not wait for it)
and is resumed by `breaker_resume` after a restart. Host-safe functions take the store's `folder`; None is the bridge's own `SNAP_DIR`.
"""
import os
import shlex
import threading
import time

import rigcore.common.waits as _waits
import rigcore.common.config as _config
import rigcore.common.filestore as _fs
import rigcore.common.i18n as _i18n
import rigcore.common.settings as _settings
import rigcore.common.cause as _cause
import rigcore.common.text as _text
from rigcore import canvas as _canvas
from rigcore import common as _common
from rigcore import git as _git
from rigcore import notify as _notify
from rigcore import onbase as _onbase
from rigcore import records as _records

BREAKER_FILE = "automerge-breaker.json"
BREAKER_SETTLE_MAX_S = 5400                  # a merge with no verdict this long after it landed is dropped from the watch (the rig could not measure it)
BREAKER_SETTLE_RETRY_S = _waits.MEASURE_AGAIN_S                 # an attempt that gave no verdict is made again after this long
BREAKER_KIND_RED, BREAKER_KIND_REVERTED = "red", "reverted"
BREAKER_NAMED_FAILURES = 5                   # failing tests the notice and the card name; the store keeps more
BREAKER_KEPT_FAILURES = 20
BREAKER_HOLD_NAMES = 2                       # failing tests a card's reason names (then "and N more"); the notice names `BREAKER_NAMED_FAILURES`
BREAKER_FLAKY_HEADS = 10                     # a failing test red on any of the project's last this-many measured base heads is a known flaky one
_BREAKER_RUNNING = set()                     # projects with a measuring thread in this process
_BREAKER_LOCK = threading.Lock()


def breaker_path(folder=None):
    return os.path.join(folder or _config.SNAP_DIR, BREAKER_FILE)


def breaker_read(folder=None):
    """`{"watch": {project: [merge]}, "tripped": {project: trip}}` as stored; an absent or unreadable store is empty."""
    data = _fs.read_status(breaker_path(folder), {}, dict)[0]
    return {"watch": dict(data.get("watch") or {}), "tripped": dict(data.get("tripped") or {})}


def _store_update(folder, change):
    """The store changed under its lock: `change(data)` sees `data["watch"]` and `data["tripped"]` always present."""
    def go(data):
        data["watch"] = dict(data.get("watch") or {})
        data["tripped"] = dict(data.get("tripped") or {})
        change(data)
    return _fs.update_json(breaker_path(folder), go, default={})


def breaker_tripped(projects, folder=None):
    """The trip of the first of `projects` whose breaker is tripped, else None. Read afresh: a reset must show at once."""
    tripped = breaker_read(folder)["tripped"]
    for project in (projects or []):
        if isinstance(tripped.get(project), dict):
            return tripped[project]
    return None


def breaker_settling(projects, folder=None):
    """True while an automatic merge into one of `projects` has no verdict on the base yet: the next one waits."""
    watch = breaker_read(folder)["watch"]
    return any(watch.get(project) for project in (projects or []))


def breaker_listed(folder=None):
    """`[trip, ...]` of the tripped projects, newest first: what the panel and rig-ops show."""
    return sorted((dict(trip) for trip in breaker_read(folder)["tripped"].values() if isinstance(trip, dict)),
                  key=lambda trip: -float(trip.get("at") or 0))


def _before_of(project, base_before, vs_base):
    """The base's failures at the head the merge was made on, as the store held them (a store entry can be pruned later, so it is copied now)."""
    seen = None
    if base_before:
        try:
            seen = _onbase.failures_on_base(project, base_before, _config.BASE_FAILURES, run=False)
        except Exception:                                         # noqa: BLE001 - an unread store is an unknown baseline
            seen = None
    if isinstance(seen, dict) and (seen.get("state") == _onbase.GREEN or (seen.get("state") == _onbase.RED and isinstance(seen.get("ids"), dict))):
        return {"known": True, "ids": dict(seen.get("ids") or {}), "broken": str(seen.get("broken") or "")}
    return {"known": False, "ids": {}, "broken": "", "vs_base": bool(vs_base)}


def breaker_watch(project, cid, task, sha, base_before="", vs_base=False, folder=None, now=None):
    """Put an automatic merge (`sha`: the commit that is now the base's head, `base_before`: the head it was made on) under watch."""
    now = time.time() if now is None else now
    entry = {"cid": str(cid)[:8], "task": " ".join(str(task or "").split())[:110], "sha": str(sha or "")[:40],
             "base_before": str(base_before or "")[:40], "before": _before_of(project, base_before, vs_base), "at": now, "tries": 0, "last": 0}
    _store_update(folder, lambda data: data["watch"].setdefault(project, []).append(entry))
    return entry


def breaker_new_failures(before, after):
    """The failures a merge added: `[]` none, `[name, ...]` what is new, None when the measurement cannot tell.

    `after` is `onbase.failures_on_base`'s answer at the new head, `before` the baseline `breaker_watch` took. A failing test is new when it
    fails more times now than before (the gate's own comparison, `onbase.red_only_where_base_is_red`). A suite that does not LOAD is new
    unless it did not load before either. A red base whose report names no test, and a baseline that is unknown behind a red-only-where-the-base-
    is-red gate, say nothing: neither is a verdict, and an unproven trip would stop a project for nothing."""
    if not isinstance(after, dict):
        return None
    if after.get("state") == _onbase.GREEN:
        return []
    if after.get("state") != _onbase.RED:
        return None
    before = before if isinstance(before, dict) else {}
    broken = str(after.get("broken") or "")
    if broken:
        return [] if broken == str(before.get("broken") or "") else ["%s: %s" % (_i18n.t("automerge.breaker.not_loading"), broken[:160])]
    ids = after.get("ids")
    if not isinstance(ids, dict) or not ids:
        return None
    if before.get("known"):
        old = before.get("ids") or {}
    elif before.get("vs_base"):
        return None
    else:
        old = {}
    return sorted(str(name)[:160] for name, count in ids.items() if int(count or 0) > int((old or {}).get(name) or 0))


def _failures_text(failures):
    shown = [str(f) for f in (failures or [])[:BREAKER_NAMED_FAILURES]]
    rest = len(failures or []) - len(shown)
    return ", ".join(shown) + (" (+%d)" % rest if rest > 0 else "")


def _failures_detail(failures, room):
    """The detail of a card's reason, at most `room` characters and always whole: the names of at most `BREAKER_HOLD_NAMES` failures that fit, then
    "and N more"; the count alone when no name fits; nothing when not even that does. Never a name cut in the middle (the efi card ended mid-word, 2026-11-05)."""
    names = [str(f) for f in (failures or [])]
    for take in range(min(BREAKER_HOLD_NAMES, len(names)), 0, -1):
        rest = len(names) - take
        text = " - " + _i18n.t("automerge.breaker.failures", list=", ".join(names[:take]) + (_i18n.t("automerge.breaker.more", n=rest) if rest else ""))
        if len(text) <= room:
            return text
    count = " - " + _i18n.t("automerge.breaker.count", n=len(names)) if names else ""
    return count if len(count) <= room else ""


def _trip_texts(trip, fit=None):
    """The words of a trip, in the language in effect: `what` (what happened to the base) and `detail` (the new failures, or nothing). `fit`: the
    characters the whole sentence may have (a card's reason, `cause.WHY_SHOWN`): the detail shrinks to the room left, the task is shortened at a word."""
    what = _i18n.t("automerge.breaker.what.%s" % trip.get("kind"))
    texts = {"project": trip.get("project") or "?", "task": trip.get("task") or "?", "sha": str(trip.get("sha") or "?")[:12], "what": what, "detail": ""}
    if fit is None:
        failures = _failures_text(trip.get("failures"))
        texts["detail"] = (" - " + _i18n.t("automerge.breaker.failures", list=failures)) if failures else ""
        return texts
    bare = len(_i18n.t("automerge.hold.breaker", **texts))
    texts["detail"] = _failures_detail(trip.get("failures"), fit - bare)
    over = len(_i18n.t("automerge.hold.breaker", **texts)) - fit
    if over > 0:
        texts["task"] = _text.trim_words(texts["task"], max(20, len(texts["task"]) - over - 1))
    return texts


def breaker_hold_text(trip):
    """The reason an owner card carries for a task auto-merge will not merge because the project's breaker is tripped: whole, within
    `cause.WHY_SHOWN` (the full list of failures is in the notice and the breaker's store, `breaker_listed`)."""
    return _i18n.t("automerge.hold.breaker", **_trip_texts(trip, fit=_cause.WHY_SHOWN))


def breaker_trip(project, merges, kind, failures, head="", folder=None, now=None):
    """Trip the breaker of `project` for the merge(s) `merges` (`[{cid, task, sha}]`, the newest last). True when it was not tripped before:
    the ONE notice (task, sha, the new failures) is said exactly then. The project's watch ends with it."""
    now = time.time() if now is None else now
    last = (merges or [{}])[-1]
    trip = {"project": project, "kind": kind, "cid": str(last.get("cid") or "")[:8], "task": str(last.get("task") or "")[:110],
            "sha": str(last.get("sha") or "")[:40], "merges": [dict(m) for m in (merges or [])][-5:],
            "failures": list(failures or [])[:BREAKER_KEPT_FAILURES], "head": str(head or "")[:40], "at": now, "checked": now}
    fresh = [False]

    def put(data):
        data["watch"].pop(project, None)
        if not isinstance(data["tripped"].get(project), dict):
            data["tripped"][project] = trip
            fresh[0] = True
    _store_update(folder, put)
    if fresh[0]:
        _common.log("breaker:", "%s: tripped by %s (%s) %s" % (project, trip["task"][:60], trip["sha"][:12], _failures_text(failures)[:160]))
        _notify.say_all(_i18n.t("automerge.notice.breaker", **_trip_texts(trip)))
    return fresh[0]


def breaker_reset(folder, project, who="owner", now=None):
    """Reset the breaker of `project` (and forget what was still watched there). The trip that was in force, or None when there was none."""
    gone = [None]

    def put(data):
        gone[0] = data["tripped"].pop(project, None)
        data["watch"].pop(project, None)
    _store_update(folder, put)
    if gone[0]:
        _common.log("breaker:", "%s: reset by %s" % (project, str(who)[:60]))
    return gone[0]


def _landed(project, sha):
    """True when the canonical checkout of `project` holds the commit `sha` (the merge fast-forwarded it); a checkout the merge never reached
    cannot say anything about the merge, and a probe that failed is not a yes."""
    if not sha:
        return False
    command = "git -C %s merge-base --is-ancestor %s HEAD; echo RC:$?" % (shlex.quote(_records.project_on_host(project)), shlex.quote(sha))
    try:
        out = _canvas.oh_post("/bash/execute_bash_command", {"command": command, "timeout": 60}) or {}
    except Exception:                                             # noqa: BLE001
        return False
    return "RC:0" in str(out.get("stdout") or "")


def _mark_attempt(folder, project, now):
    def put(data):
        for entry in data["watch"].get(project) or []:
            entry["tries"] = int(entry.get("tries") or 0) + 1
            entry["last"] = now
    _store_update(folder, put)


def breaker_settle(project, folder=None, now=None):
    """Measure the base of `project` once and judge the automatic merges still on watch there. Returns `idle` (nothing watched), `dropped` (no
    verdict within `BREAKER_SETTLE_MAX_S`), `unmeasured` (try again later), `green` (nothing new fails) or `tripped`. The suite run can take minutes."""
    now = time.time() if now is None else now
    pending = breaker_read(folder)["watch"].get(project) or []
    if not pending:
        return "idle"
    if now - float(pending[0].get("at") or now) > BREAKER_SETTLE_MAX_S:
        breaker_forget(project, folder)
        _common.log("breaker:", "%s: no verdict on the base after %d s - the merge is no longer watched" % (project, BREAKER_SETTLE_MAX_S))
        return "dropped"
    _mark_attempt(folder, project, now)
    head = _git.branch_head(None, project)
    if not head or not _landed(project, pending[-1].get("sha")):
        return "unmeasured"
    try:
        after = _onbase.failures_on_base(project, head, _config.BASE_FAILURES)
    except Exception as e:                                        # noqa: BLE001
        _common.log("breaker:", "%s: the base was not measured: %s" % (project, str(e)[:100]))
        return "unmeasured"
    new = breaker_new_failures(pending[0].get("before"), after)
    if new is None:
        return "unmeasured"
    if new and _settings.get("breaker.ignore_flaky"):
        new = breaker_without_flaky(project, head, new, folder)
    if new and _settings.get("breaker.remeasure_red"):
        new = breaker_confirm(project, head, pending[0], new)
        if new is None:
            return "unmeasured"
    if not new:
        breaker_forget(project, folder)
        return "green"
    breaker_trip(project, pending, BREAKER_KIND_RED, new, head=head, folder=folder, now=now)
    return "tripped"


def breaker_flaky_ids(project, head, store=None):
    """The failing-test ids that were red on any of the project's last `BREAKER_FLAKY_HEADS` measured base heads, not counting `head` (the one under
    judgement: its own red is the question, not the evidence). Read from the base-failures store, so it is the rig's own record, for any project."""
    seen = _fs.read_json(store or _config.BASE_FAILURES, default={}, want=dict) or {}
    mine = [(float(v.get("at") or 0), v) for k, v in seen.items() if k.startswith(project + "|") and isinstance(v, dict)
            and str(v.get("head") or k.split("|", 1)[1]) != str(head)]
    flaky = set()
    for _at, entry in sorted(mine, key=lambda item: -item[0])[:BREAKER_FLAKY_HEADS]:
        if entry.get("state") == _onbase.RED and isinstance(entry.get("ids"), dict):
            flaky.update(str(name)[:160] for name in entry["ids"])
    return flaky


def breaker_without_flaky(project, head, new, folder=None):
    """`new` without the known-flaky failures (`breaker_flaky_ids`). They are logged, and named in ONE notice per project and test (the store keeps
    `flaky`: what was told), so the operator sees each once and can file the test."""
    try:
        flaky = breaker_flaky_ids(project, head)
    except Exception as e:                                        # noqa: BLE001 - an unread store is no evidence: the failures stay
        _common.log("breaker:", "%s: the flaky tests were not read: %s" % (project, str(e)[:100]))
        return new
    known = [name for name in new if name in flaky]
    if not known:
        return new
    _common.log("breaker:", "%s: not the merge's - red on other recent base heads too (flaky): %s" % (project, _failures_text(known)[:300]))
    told = []

    def put(data):
        book = data["flaky"] if isinstance(data.get("flaky"), dict) else {}
        said = list(book.get(project) or [])
        told.extend(name for name in known if name not in said)
        book[project] = (said + told)[-BREAKER_KEPT_FAILURES:]
        data["flaky"] = book
    _store_update(folder, put)
    for name in told:
        _notify.say_all(_i18n.t("automerge.notice.flaky", project=project, name=name))
    return [name for name in new if name not in flaky]


def breaker_confirm(project, head, entry, new):
    """The failures of `new` that a second look still calls the merge's: `after` measured once more (`failures_on_base(fresh=True)`: a flapping base
    test is red once and green the next run, 2026-11-03 efi) and the baseline read again from the store (the base before the merge may have been measured
    since the watch began). A failure stays only when it is new in both looks. None when the second measurement gave no verdict (asked again later);
    `breaker.remeasure_red` off skips this and trusts the first look."""
    try:
        after = _onbase.failures_on_base(project, head, _config.BASE_FAILURES, fresh=True)
    except Exception as e:                                        # noqa: BLE001
        _common.log("breaker:", "%s: the base was not measured again: %s" % (project, str(e)[:100]))
        return None
    entry = entry or {}
    before = _before_of(project, entry.get("base_before"), (entry.get("before") or {}).get("vs_base"))
    if not before.get("known"):
        before = entry.get("before")                              # the store no longer says: the baseline taken at the merge stands
    again = breaker_new_failures(before, after)
    if again is None:
        return None
    kept = [name for name in new if name in again]
    if len(kept) != len(new):
        _common.log("breaker:", "%s: %d of %d new failures did not repeat or are red on the base before the merge - not the merge's" % (project, len(new) - len(kept), len(new)))
    return kept


def breaker_forget(project, folder=None):
    """End the watch of `project` without a verdict or a trip."""
    _store_update(folder, lambda data: data["watch"].pop(project, None))


def breaker_recheck(project, folder=None, now=None):
    """A tripped project whose base has a LATER head: measure it, and reset the breaker when it is green. Returns `idle`, `same` (no later head),
    `green` (reset), `red` or `unmeasured`."""
    now = time.time() if now is None else now
    trip = breaker_read(folder)["tripped"].get(project)
    if not isinstance(trip, dict):
        return "idle"

    def checked(data):
        if isinstance(data["tripped"].get(project), dict):
            data["tripped"][project]["checked"] = now
    _store_update(folder, checked)
    head = _git.branch_head(None, project)
    if not head or head == trip.get("head"):
        return "same"
    try:
        after = _onbase.failures_on_base(project, head, _config.BASE_FAILURES)
    except Exception as e:                                        # noqa: BLE001
        _common.log("breaker:", "%s: the base was not measured: %s" % (project, str(e)[:100]))
        return "unmeasured"
    state = (after or {}).get("state")
    if state == _onbase.GREEN:
        breaker_reset(folder, project, who="the base is green again on %s" % head[:12])
        return "green"
    return "red" if state == _onbase.RED else "unmeasured"


def breaker_spawn(project, work):
    """Run `work(project)` on a daemon thread unless this process already has one for `project`. The thread, or None."""
    with _BREAKER_LOCK:
        if project in _BREAKER_RUNNING:
            return None
        _BREAKER_RUNNING.add(project)

    def go():
        try:
            work(project)
        except Exception as e:                                    # noqa: BLE001
            _common.log("breaker:", "%s: %s" % (project, str(e)[:120]))
        finally:
            with _BREAKER_LOCK:
                _BREAKER_RUNNING.discard(project)
    thread = threading.Thread(target=go, name="automerge-breaker", daemon=True)
    thread.start()
    return thread


def breaker_after_merge(cid, row, projects, title="", folder=None, now=None):
    """An automatic merge of the room `cid` (goal record `row`) has landed in `projects`: put each project's merge under watch (the ledger line
    `record_merge` left in `merge_records` names the commit and the head it was made on) and start measuring the base. Never raises."""
    now = time.time() if now is None else now
    watched = []
    try:
        lines = [line for line in (row.get("merge_records") or []) if isinstance(line, dict) and line.get("path") == "auto"
                 and now - float(line.get("at") or 0) < 3600]
        for project in (projects or []):
            mine = [line for line in lines if line.get("project") == project and line.get("shas")]
            if mine:
                line = mine[-1]
                breaker_watch(project, cid, line.get("task") or title, line["shas"][-1], line.get("base_before") or "",
                              bool(row.get("test_vs_base")), folder=folder, now=now)
                watched.append(project)
        for project in watched:
            breaker_spawn(project, breaker_settle)
    except Exception as e:                                        # noqa: BLE001 - the merge is on the base; a watch that failed to start is a log line
        _common.log("breaker:", "%s: the merge is not watched: %s" % (str(cid)[:8], str(e)[:100]))
    return watched


def breaker_after_revert(cid, row, projects, title="", folder=None, now=None):
    """The owner reverted an AUTOMATIC merge from its card: that is a verdict on the merge, so the projects' breakers trip (no suite run needed).
    The head recorded is the base's after the revert: a later head that is green resets it. Returns the projects tripped now."""
    if not row.get("automerge_did"):
        return []
    commits = dict(row.get("merged_commits") or {})
    tripped = []
    for project in (projects or list(commits)):
        sha = commits.get(project) or row.get("merged_commit") or ""
        merge = {"cid": str(cid)[:8], "task": " ".join(str(title or row.get("title") or row.get("objective") or "").split())[:110], "sha": sha}
        if breaker_trip(project, [merge], BREAKER_KIND_REVERTED, [], head=_git.branch_head(None, project) or "", folder=folder, now=now):
            tripped.append(project)
    return tripped


def breaker_resume(folder=None, now=None):
    """Called by every auto-merge pass: start (again) the measuring of a watched merge whose last attempt is older than `BREAKER_SETTLE_RETRY_S` (a
    restart lost its thread, or the attempt gave no verdict), and the recheck of a tripped project's base. Returns how many threads were started."""
    now = time.time() if now is None else now
    state = breaker_read(folder)
    started = 0
    for project, entries in state["watch"].items():
        if entries and now - max(float(entries[-1].get("last") or 0), float(entries[-1].get("at") or 0)) >= BREAKER_SETTLE_RETRY_S:
            started += 1 if breaker_spawn(project, breaker_settle) else 0
    for project, trip in state["tripped"].items():
        if isinstance(trip, dict) and now - float(trip.get("checked") or trip.get("at") or 0) >= BREAKER_SETTLE_RETRY_S:
            started += 1 if breaker_spawn(project, breaker_recheck) else 0
    return started


__all__ = ['BREAKER_FILE', '_BREAKER_LOCK', '_BREAKER_RUNNING', '_before_of', '_failures_text', '_landed', '_mark_attempt', '_store_update', '_trip_texts', 'BREAKER_KEPT_FAILURES', 'BREAKER_KIND_RED', 'BREAKER_KIND_REVERTED', 'BREAKER_NAMED_FAILURES', 'BREAKER_SETTLE_MAX_S', 'BREAKER_SETTLE_RETRY_S', 'breaker_after_merge',
           'breaker_after_revert', 'breaker_confirm', 'breaker_flaky_ids', 'breaker_forget', 'breaker_hold_text', 'breaker_listed', 'breaker_new_failures', 'breaker_path', 'breaker_read',
           'breaker_recheck', 'breaker_reset', 'breaker_resume', 'breaker_settle', 'breaker_settling', 'breaker_spawn', 'breaker_trip',
           'breaker_tripped', 'breaker_watch', 'breaker_without_flaky']
