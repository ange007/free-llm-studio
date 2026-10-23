"""`rigcore.common.lanepause` - whether the gateway has a lane that answers: ONE reading of `lane-pause.json`, which
`canvas-lane-follow` writes. The panel's Now page and Run button and the dispatcher's start gate each had a private copy of this
read, so a rule changed in one would have let the other start rooms into dead lanes.

Not knowing is not "no pause": a file that is there but unreadable is a short pause, because starting a room into dead lanes is the
costly mistake and waiting one pass is not.
"""
import time

import rigcore.common.filestore as _fs
import rigcore.common.waits as _waits

UNKNOWN_PAUSE_S = _waits.UNKNOWN_PAUSE_S


def current(path, now=None):
    """`{"until": epoch, "reason": str}` while the gateway has no lane that answers, else `{}` (no file means no pause)."""
    now = time.time() if now is None else now
    data, status = _fs.read_status(path, {}, dict)
    if status in ("corrupt", "unreadable"):
        return {"until": int(now) + UNKNOWN_PAUSE_S,
                "reason": "lane-pause.json is %s - treated as paused until it reads again" % status}
    return data if int(data.get("until") or 0) > now else {}
