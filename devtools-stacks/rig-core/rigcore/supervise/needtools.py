"""`rigcore.supervise.needtools` - the pass that serves a room's `need_tools_v1` call (rig-canvas-2026-10-06-tools-on-demand, item 1).

The call itself, the sets and the once-per-task rule are `rigcore.needtools` (no I/O). Here: read the call from the room's events, decide, and
either say why not to the room (one message, the bridge's one door for model-facing text) or hand the task over to an heir on the profile
the set maps to, through `handover._hand_over` - the heir is created and confirmed first, then the predecessor stops, its work is committed
and its tree released, and the heir stands on the same branch. The heir's first message is the task block plus one line saying what was
asked for and why; its goal record carries `tools_upgrade`, which keeps it and its own heirs on the upgraded profile and refuses a second ask.
"""
import time

import rigcore.common.handover_hold as _hold
import rigcore.common.handover_note as _note
import rigcore.common.i18n as _i18n
import rigcore.common.mergetruth as _mergetruth
import rigcore.common.prompts as _prompts
import rigcore.gate.check as _check
from rigcore import canvas as _canvas
from rigcore import common as _common
from rigcore import dispatch as _dispatch
from rigcore import git as _git
from rigcore import handover as _handover
from rigcore import needtools as _needtools
from rigcore import notify as _notify
from rigcore import records as _records
from rigcore import room as _room


def _asked(events):
    """(event id, set, why) of the last `need_tools_v1` call in `events`, or None."""
    found = None
    for ev in events or []:
        got = _needtools.call_of(ev)
        if got:
            found = (str(ev.get("id") or ""), got[0], got[1])
    return found


def _current_profile(cid):
    """The canvas agent profile the room runs on (its `agentprofile` tag), "" for a room built from the settings, None when the canvas could
    not be read: "" would stand for "a profile with no sets" and the call would be refused for a reason that is not true."""
    try:
        return str((((_canvas.oh_get("/conversations/" + str(cid)) or {}).get("tags")) or {}).get("agentprofile") or "")
    except Exception:                                             # noqa: BLE001
        return None


def _refuse(key, cid, event_id, reason, name, sets):
    """One message to the room saying why it got nothing; the call is marked served only when the message went."""
    text = _i18n.tr("needtools_refused_" + reason, *((name, ", ".join(sorted(sets)) or "-") if reason == "unknown" else (name,)))
    if not _room.inject(key, cid, text):
        return False
    _records.update_goal(cid, lambda r: r.update({"tools_asked": event_id}), light=True)
    _common.log("need_tools:", "%s: %s %s - %s" % (str(cid)[:8], name, "refused", reason))
    return True


def serve(key, cid, chat_id, thread, events):
    """Serve the room's newest `need_tools_v1` call that no earlier pass served. True when it acted (a message or a handover)."""
    call = _asked(events)
    if not call:
        return False
    event_id, name, why = call
    table = _dispatch.worker_table()
    row = _records.recall_goal(cid) or {}
    if (not table.get("need_tools") or not row.get("objective") or row.get("handed_over") or _mergetruth.is_merged(row)
            or row.get("tools_asked") == event_id):
        return False
    if not _hold.ready(row, time.time())[0]:
        return False                                              # a failed attempt is not repeated every pass
    current = _current_profile(cid)
    if current is None:
        return False                                              # the canvas did not say which profile this is: not guessed, asked again next pass
    sets = _needtools.sets_of(table, current)
    target, reason = _needtools.upgrade_target(table, row, current, name)
    if target is None:
        return _refuse(key, cid, event_id, reason, name, sets)
    projects = row.get("projects") or []
    # A library task never leaves the `lib` guard (no e2e or suite of a consumer): a target whose ServerKit entry lacks it is refused whatever the data says.
    if str((projects or [""])[0]).strip("/").startswith(_dispatch.LIBRARY_TREES) and not _needtools.lib_guarded(table, target):
        return _refuse(key, cid, event_id, "unavailable", name, sets)
    if not _dispatch.agent_profile_id(target, fresh=True):
        return _refuse(key, cid, event_id, "unavailable", name, sets)
    branch = _handover.task_branch_of(cid, row, projects)
    if branch and not row.get("branch"):
        row["branch"] = branch
    if branch:
        _handover.backfill_task_from_branch(row, projects)      # a blank `task` becomes the id the branch names; saved just below
    _records.save_goal(cid, row)
    row["tools_asked"] = event_id                  # in memory: `_hand_over` saves the record only when it handed over, so a failure is retried
    block = _check.task_block_for(cid, row, worktree=_prompts.WORKTREE_SLOT)
    text = block + _common.NL + _common.NL + _i18n.tr("needtools_heir", name, why or "-") + (
        _common.NL + _common.NL + _i18n.tr("handover_task_branch", branch) if branch else "")
    ahead = None
    try:
        ahead = _git.branch_load(projects[0], branch) if projects and branch else None
    except Exception:                                             # noqa: BLE001
        _handover.backfill_task_from_branch(row, projects)      # a blank `task` becomes the id the branch names; saved just below
    extra = _note.heir_sections(_handover.open_findings(row), branch, ahead)
    if extra:
        text += _common.NL + _common.NL + extra
    carry = {k: row[k] for k in _handover.CARRY_KEYS if k in row}
    carry["objective"] = carry["task_block"] = block
    carry[_needtools.USED_KEY] = {"set": name, "profile": target, "from": current, "why": why}
    notice = _i18n.t("needtools.notice", set=name, profile=target, heir="%s")
    heir = _handover._hand_over(key, cid, chat_id, thread, row, projects, branch, text, notice, carry=carry, agent_profile=target)
    if not heir:
        return False
    try:
        _notify.card_note(heir, _i18n.t("needtools.card", set=name, profile=target, why=why or "-"))
    except Exception as e:                                        # noqa: BLE001 - the notice already went
        _common.log("need_tools:", "card note: %s" % str(e)[:100])
    _common.log("need_tools:", "%s -> %s on %s (%s)" % (str(cid)[:8], str(heir)[:8], target, name))
    return True
