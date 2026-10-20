"""`rigcore.audit.keys` - A room's gateway key. One key per dispatched room, minted by the panel at dispatch; this audit deletes rooms, so it takes the key with them (`drop_room_key`), and at the
end of a pass it sweeps every key whose room is gone (`sweep_room_keys`) and tells once about a running room that has none."""
import time

import rigcore.audit.notices as _notices
import rigcore.audit.store as _store


# `room_keys` is a host library installed beside rigcore on 109, not part of the package: the script puts that directory first on `sys.path` before it imports this.
try:
    import room_keys
except Exception as _room_keys_error:                              # noqa: BLE001
    room_keys = None
    ROOM_KEYS_WHY = str(_room_keys_error)[:200]
else:
    ROOM_KEYS_WHY = ""


def drop_room_key(cid):  # a-room-speaks-with-its-own-voice
    """Revoke the key of a room that has just been deleted. Says what happened, never raises.

    Never raises on purpose: this runs after the room is already gone, and an exception here would
    abandon the re-dispatch that follows it. A key that could not be revoked is reported and then
    picked up by the sweep at the end of the run.
    """
    if room_keys is None:
        _notices.say("  key not revoked for %s: %s" % (str(cid)[:8], ROOM_KEYS_WHY))
        return []
    try:
        gone = room_keys.revoke(cid)
    except Exception as error:                                     # noqa: BLE001
        _notices.say("  [!!] key not revoked for %s: %s" % (str(cid)[:8], str(error)[:120]))
        return []
    if gone:
        _notices.say("  key revoked with the room: %s" % ", ".join(gone))
    return gone


def sweep_room_keys(rooms, known):
    """The key sweep at the end of a pass: a key whose room is gone is revoked, and a running room with no key of its own is told once."""
    # Whatever deleted a room, its key does not survive this run. Four places delete a room today and
    # a fifth will not know about keys; a sweep against the live list is what makes an orphaned key
    # impossible rather than remembered. `rooms` is *not* safe to reuse here: it was fetched at the top
    # of `main`, and `replace_stranded()` above (and the lane-mismatch redispatch in the `finished` loop
    # before it) can each have created a brand-new room since then - a reap keyed off that stale list
    # revokes the key it just minted for its own new room.
    #
    # Measured live, 2026-09-15 03:28:32-03:28:51 UTC: this function replaced a stranded room with a
    # fresh one (`replaced: 7e5d05e0 on plan`), and the *same run* then swept it straight back out
    # (`swept 1 key(s) whose room is gone: room-7e5d05e0-vicus-e2e-60-twenty-eight-red-after-yesterdays-
    # work`) because `rooms` still held only the room list from before the replacement. `room_keys.mint()`
    # had already round-tripped the key through `/key/info` and found it real - this was not the mint
    # racing a gateway restart that `MINT_VERIFY_ATTEMPTS` guards against, it was this function revoking
    # its own room's key a second later. The room's first real call then died with
    # `401 ... Unable to find token in cache or LiteLLM_VerificationTokenTable`, classified `auth,
    # retryable: false` by canvas - exactly the unrecoverable-looking failure this task exists to sort
    # `resume_transient()` never touches (retryable is false) and `replace_stranded()` never touches
    # again (`replaced[task]` is already set), so it would otherwise sit dead until a person noticed.
    #
    # A fresh fetch, right before the sweep, is what keeps this comment's original claim - "this is
    # never asked with a short list" - actually true instead of assuming nothing created a room since
    # the top of `main`. Skipped rather than falling back to the stale `rooms` on a refetch failure:
    # reaping against a list already proven to go stale mid-run is the bug being fixed here, not a
    # fallback worth keeping.
    if room_keys is not None:
        # The WHOLE list, paged (`room_keys.live_rooms`): `reap` revokes the key of every room not in what it is handed, and the canvas holds
        # more rooms than one page of 30 (97 on 2026-10-07), so a keyed room older than the newest 30 lost its key while it ran. None when the
        # canvas would not list every conversation: a partial list is not a list.
        live_now = room_keys.live_rooms()
        if live_now is None:
            _notices.say("[!!] the room-key sweep did not run: the canvas would not list all its conversations")
        if live_now is not None:
            cids_now = sorted(live_now)
            try:
                spared = []
                swept = room_keys.reap(cids_now, spared=spared)
                if swept:
                    _notices.say("swept %d key(s) whose room is gone: %s" % (len(swept), ", ".join(swept)))
                if spared:
                    # Not noise: a key young enough to be spared means the room list this run was
                    # handed did not yet contain a room that exists, which is the exact race that
                    # killed `7e5d05e0` for 14 h 31 m. The grace makes it harmless; saying so is
                    # what stops it being invisible when it happens for a new reason.
                    _notices.say("spared %d key(s) too young to be stale: %s" % (len(spared), ", ".join(spared)))
            except Exception as error:                            # noqa: BLE001
                _notices.say("[!!] the room-key sweep did not run: %s" % str(error)[:140])
            # And the question no row in the spend log can answer: is a room the canvas still holds
            # calling without a key of its own? A refused call cannot name its room (the proxy
            # resolves the alias by looking the token up, and the lookup is what failed), so the
            # 27 refusals `7e5d05e0` collected between 03:29:43 and 18:00:19 on 2026-09-15 named
            # nobody and nothing looked. This asks it from the other side - the live list against
            # `/key/list` - once per run, so the answer is at most one 15-minute cycle old.
            try:
                # Only a room at work can be calling without a key: a finished, paused or errored room's key is
                # reaped on purpose, and asking about every room the canvas holds named 54 of them at once
                # (2026-10-10, the first run after the crash above was fixed).
                lost = room_keys.keyless([str(room.get("id") or "") for room in rooms
                                          if str(room.get("execution_status") or "").lower() == "running"])
            except Exception as error:                            # noqa: BLE001
                _notices.say("[!!] could not check which rooms hold a key: %s" % str(error)[:140])
                lost = []
            # One notice per room, not one per run: this fires every 15 minutes for as long as the
            # state lasts, and a room legitimately running on the shared key (a mint that failed at
            # dispatch) would otherwise repeat forever. Rooms that recover - or that go away - drop
            # out of the record, so a second occurrence is told again.
            told_keyless = known.setdefault("told_keyless", {})
            # `live_now` is a set of eight-character ids, not rooms: reading it as rooms crashed every run from
            # 2026-10-07 (AttributeError 'str'.get, 335 failed runs). The full id for the link comes from `rooms`.
            full_of = {str(room.get("id") or "").replace("-", "")[:8]: str(room.get("id") or "")
                       for room in rooms}
            for cid8 in lost:
                _notices.say("[!!] room %s is running without a key of its own" % cid8)
                if told_keyless.get(cid8):
                    continue
                told_keyless[cid8] = int(time.time())
                _notices.tell("*A room is running without a key of its own.*\n"
                     "`%s` is a room the canvas still holds, and the gateway has no `room-%s-…` key "
                     "for it. Either its key was revoked under it - in which case every call it "
                     "makes is being refused right now and it needs deleting and re-dispatching - "
                     "or it was dispatched when the mint failed and is running on the shared key, "
                     "in which case it works and its spend is filed under the wrong alias. Its own "
                     "state says which.\n\n%s"
                     % (cid8, cid8,
                        "http://canvas.local/canvas/conversations/" + (full_of.get(cid8) or cid8)),
                     kind="no_key:%s" % cid8, room=full_of.get(cid8) or cid8)
            for cid8 in list(told_keyless):
                if cid8 not in lost:
                    told_keyless.pop(cid8, None)
            _store.save(known)


__all__ = ['ROOM_KEYS_WHY', 'drop_room_key', 'room_keys', 'sweep_room_keys']
