"""`rigcore.audit.question` - A room that ended by asking a question: it runs unattended, so nobody answers. `answer_once` sends the one answer (decide it yourself, write the assumption down)
and runs the room again, once per room, after the panel's gate has said the room may work."""
import time

import rigcore.audit.canvasapi as _canvasapi
import rigcore.audit.config as _config
import rigcore.audit.notices as _notices
import rigcore.audit.store as _store


ASKING = ("please provide", "could you", "can you provide", "let me know", "should i",
          "which one", "do you want", "confirm whether", "if you have it")
ANSWERED = """Nobody is on the other side of this conversation - it runs unattended, and a question ends it
with the work undone. Whatever you were about to ask, decide it yourself: look for the answer in the
repository (`find`, `grep`, the package's own README), and if it genuinely is not there, write down the
assumption you are proceeding on and its reason in the task file, then carry on.

Continue from where you stopped. The task file is what closes this task: the command you ran, its printed
output, and the file:line you changed. Do not commit."""


def looks_like_a_question(closing):
    """Did the room end by asking rather than by finishing?"""
    text = (closing or "").strip().lower()
    if not text:
        return False
    return text.endswith("?") or any(phrase in text for phrase in ASKING)


def answer_once(cid, known):
    """Send the one answer nobody else is going to send, and run the room again."""
    asked = known.setdefault("answered", {})
    if asked.get(cid):
        return False
    ok, why = _canvasapi.panel_admits(cid)
    if not ok:
        _notices.say("  %s waits to be answered: %s" % (cid[:8], why))
        return False
    try:
        _canvasapi.call(_config.CANVAS + "/api/conversations/%s/events" % cid, "POST",
             {"role": "user", "content": [{"type": "text", "text": ANSWERED}]}, timeout=180)
        _canvasapi.call(_config.CANVAS + "/api/conversations/%s/run" % cid, "POST", {}, timeout=180)
    except Exception as error:                                    # noqa: BLE001
        _notices.say("  [!!] could not answer %s: %s" % (cid[:8], str(error)[:80]))
        return False
    asked[cid] = int(time.time())
    _store.save(known)
    _notices.say("  it ended on a question - answered once and resumed")
    return True


__all__ = ['ANSWERED', 'ASKING', 'answer_once', 'looks_like_a_question']
