"""`rigcore.audit.deps` - What the audit needs from the rest of rigcore, and does without when it will not import. `_records` is None and every cause module is None then: nothing is
deleted (`judge.work_not_secured` says the unknown is not "nothing there") and every ended room reads `unknown`. The names are read once at import by the modules that
need them (`_cause = _deps._cause`)."""


try:
    import rigcore.records as _records
except Exception:                                                  # noqa: BLE001 - without it nothing is deleted
    _records = None


# retry-by-cause-not-by-timer (docs/research/2026-10-15): what a finished room that left its task file alone LEFT is read by
# `rigcore.common.cause.classify_end` from git facts (`rigcore.common.endfacts`) and the bridge's own look at the tree - never from the branch
# tip alone, and never before the look was recorded. No mark is written for work that exists or that the owner threw away.
try:
    import rigcore.common.cause as _cause
    import rigcore.common.editsig as _editsig
    import rigcore.common.endfacts as _endfacts
    import rigcore.common.ladder as _ladder
    import rigcore.common.parked as _parked
    import rigcore.common.roomburn as _roomburn
    import rigcore.git as _rgit
    import rigcore.gate.hygiene as _hygiene
except Exception as _cause_error:                                  # noqa: BLE001 - without them every ended room reads `unknown`
    _cause = _editsig = _endfacts = _ladder = _parked = _roomburn = _rgit = _hygiene = None
    CAUSE_WHY = str(_cause_error)[:200]
else:
    CAUSE_WHY = ""


__all__ = []
