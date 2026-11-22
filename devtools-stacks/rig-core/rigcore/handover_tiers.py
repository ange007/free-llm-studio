"""`rigcore.handover_tiers` - the tier ladder of a room: its rungs with the events that earned them (moved out of handover.py, statements unchanged)."""
from rigcore import common as _common
import rigcore.common.i18n as _i18n
from rigcore import dispatch as _dispatch
from rigcore import lanes as _lanes
from rigcore import notify as _notify
from rigcore import records as _records
from rigcore import room as _room


def tier_ladder(key, cid, chat_id, thread, evs):
    """Move a finished conversation to the tier its next step needs. Returns True if it acted.

    Driven here rather than asked of the agent, and expressed as messages inside the conversation, so a
    browser-started conversation gets the same behaviour as one from `/new`.
    """
    if _records.binding_tier(key):
        return False
    # rig-prompts-2026-10-04-injected-hints-contradict-the-brief: a panel task's room has no ask tool, no
    # task_tracker, and an independent reviewer after it - the ladder's "ask me and wait", "duplicate into
    # task_tracker" and "review yourself" all contradict its brief. 5 of 6 such rooms ended their turn on it.
    if _room.is_panel_room(cid):
        return False
    stage = _records._stage(key)
    model = _room.conversation_model(cid)

    if model == "plan":
        items = _records.saved_plan_items(cid, key)
        if items:
            if stage.get("to_code"):
                return False
            moved = ""
            if _lanes.paid_switch_hold(cid, "code"):
                return False                                     # a paid lane the run's budget holds: the chat ladder waits (an owner's chat is never held)
            try:
                r = _dispatch.switch_profile(cid, "code")
                moved = str((r or {}).get("model") or "code").split("/")[-1]
            except Exception as e:
                _common.log("ladder to code:", str(e)[:120])
                return False
            _records._set_stage(key, to_code=True)
            _room.inject(key, cid, _i18n.tr("ladder_to_code", items))
            _notify.say(chat_id, "🪜 План готовий (%d пунктів) — перемкнув на **%s** і попросив агента "
                         "спитати, чи починати." % (items, moved or "code"), thread=thread)
            return True

        if stage.get("detail"):
            return False
        if not _records.looks_like_plan(_room.last_agent_text(cid, evs)):
            return False
        _records._set_stage(key, detail=True)
        _room.inject(key, cid, _i18n.tr("ladder_save_plan"))
        _notify.say(chat_id, "🪜 План обговорено — попросив розписати його у файл і трекер, доки модель "
                     "розумна.", thread=thread)
        return True

    if model == "code":
        if stage.get("review") or not _room.wrote_files(evs):
            return False
        moved = ""
        if _lanes.paid_switch_hold(cid, "review"):
            return False                                         # a paid lane the run's budget holds: the chat ladder waits (an owner's chat is never held)
        try:
            r = _dispatch.switch_profile(cid, "review")
            moved = str((r or {}).get("model") or "review").split("/")[-1]
        except Exception as e:
            _common.log("ladder to review:", str(e)[:120])
            return False
        _records._set_stage(key, review=True)
        _room.inject(key, cid, _i18n.tr("ladder_to_review"))
        _notify.say(chat_id, "🪜 Код написано — перемкнув на **%s** і відправив на самоперевірку."
                     % (moved or "review"), thread=thread)
        return True

    return False
