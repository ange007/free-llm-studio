"""rig-host-2026-11-03: a resume the rig owes a room is not dropped because the canvas answered slowly once.

Measured on CT 109 (journal, UTC): the first canvas-lane-follow pass after each of the night's boots logged
`[!!] could not list rooms for infra auto-resume: timed out` (21:47:56, 22:37:10) - the 100-room list did not answer within 90 s
while the canvas was loading - and the pass went on without it; the 20-room list of the same pass answered at once. And goal-watch's
one resume of c9f38cdb (a turn that ended without finishing) got `POST .../events -> 500 ... Profile store lock acquisition timed out`
at 23:16:05; "asked again next pass" never came - goal-watch served 59 rooms an hour among every unmerged record, c9f38cdb was not
served again, and the audit read it "not judged yet" until its task was closed.

(1) a list a resume needs is asked again in the same pass (`list_rooms`: LIST_TRIES, LIST_RETRY_S apart); a canvas that does not answer
any try is said once and the later lists of the pass try once; (2) a failed infra resume POST is counted, the second failure in a row is
said once as a notice, a resume that takes clears the count; (3) a no-finish resume message the canvas refused marks the room due, so the
next goal-watch tick serves it again; the second refusal is said and left to the room's normal turn.
"""
import types

import rigcore.common.due as due


def _guard():
    return {"usable_lanes": ["code"], "recommended_unfit": False, "paused_until": 0}


def _room(cid, status="error", task="t1"):
    return {"id": cid, "execution_status": status, "tags": {"task": task}}


def _infra(module, verdicts):
    module.infra_fault = types.SimpleNamespace(infra_fault=lambda cid: verdicts.get(cid, (False, "")))


def _slow_canvas(module, rooms, fails):
    """`req` that times out `fails` times on the room list, then answers `rooms`. Returns the list of paths asked."""
    asked = []

    def req(path, method="GET", body=None):
        asked.append(path)
        if path.startswith("/conversations/search") and len([p for p in asked if p.startswith("/conversations/search")]) <= fails:
            raise TimeoutError("timed out")
        return {"items": rooms}
    module.req = req
    module.LIST_RETRY_S = 0
    return asked


def _said(module):
    lines = []
    module.say = lambda text: lines.append(text)
    return lines


# ------------------------------------------------------------------------------------------ (1) the list is asked again in the pass

def test_a_list_that_timed_out_once_is_asked_again_and_the_room_is_resumed_in_the_same_pass(canvas_lane_follow):
    module = canvas_lane_follow
    asked = _slow_canvas(module, [_room("7db54611xxxx", task="vbb-tests")], fails=1)
    _infra(module, {"7db54611xxxx": (True, "interrupted-by-host")})
    runs = []
    module._run_room = lambda cid: runs.append(cid) or {"ok": True}
    module.tell = lambda text, room="": None
    lines = _said(module)

    started = module.resume_infra_error_rooms(_guard(), {})

    assert runs == ["7db54611xxxx"], lines
    assert started == [("7db54611", "vbb-tests", "interrupted-by-host")]
    assert len(asked) == 2 and all(p == "/conversations/search?limit=100" for p in asked)
    assert not any("[!!]" in line for line in lines), "a list that answered on the second try is not a failure"


def test_a_canvas_that_never_answers_is_said_once_and_the_later_lists_of_the_pass_try_once(canvas_lane_follow):
    module = canvas_lane_follow
    asked = _slow_canvas(module, [], fails=99)
    _infra(module, {})
    module._run_room = lambda cid: {"ok": True}
    lines = _said(module)

    assert module.resume_infra_error_rooms(_guard(), {}) == []
    assert len(asked) == module.LIST_TRIES == 3
    assert [line for line in lines if "[!!]" in line] == ["  [!!] could not list rooms for infra auto-resume after 3 tries: timed out"]

    assert module.list_rooms(20, "the canvas-restart resume") is None
    assert len(asked) == 4, "after one list failed every try, the canvas is down: the next list tries once (the unit's timeout)"


class _Answer:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b'{"ok": true}'


def test_the_pause_lift_resume_asks_its_list_again(canvas_lane_follow, monkeypatch, tmp_path):
    """The pause file is gone before `resume_held_rooms` lists: a list it lost was never asked again by any pass."""
    module = canvas_lane_follow
    _slow_canvas(module, [_room("held0001xxxx", status="paused", task="t9")], fails=2)
    _said(module)
    called = []
    monkeypatch.setattr(module.urllib.request, "urlopen", lambda request, timeout=0: called.append(request.full_url) or _Answer())
    module.PANEL_TOKEN_FILE = str(tmp_path / "no-panel-token")

    started = module.resume_held_rooms()

    assert started == [("held0001", "t9")] and len(called) == 1


# ------------------------------------------------------------------------------------------ (2) a failed resume POST is counted and said

def test_a_failed_resume_is_said_once_on_the_second_failure_in_a_row_and_cleared_when_it_takes(canvas_lane_follow):
    module = canvas_lane_follow
    _slow_canvas(module, [_room("c9f38cdbxxxx", task="efi-perf")], fails=0)
    _infra(module, {"c9f38cdbxxxx": (True, "LLMServiceUnavailableError")})
    told, lines = [], _said(module)
    module.tell = lambda text, room="": told.append((room, text))
    answer = {"raise": True}

    def run(cid):
        if answer["raise"]:
            raise OSError("HTTP Error 500: Internal Server Error")
        return {"ok": True}
    module._run_room = run
    known = {}

    assert module.resume_infra_error_rooms(_guard(), known) == []
    assert told == [] and known["infra_resume_failed"]["c9f38cdbxxxx"]["n"] == 1, "the first failure: a journal line, the next pass retries"
    assert any("failure 1 in a row" in line for line in lines)

    assert module.resume_infra_error_rooms(_guard(), known) == []
    assert len(told) == 1 and told[0][0] == "c9f38cdbxxxx" and "refused twice" in told[0][1] and "500" in told[0][1]

    module.resume_infra_error_rooms(_guard(), known)
    assert len(told) == 1, "said once per run of failures, not every pass"

    answer["raise"] = False
    assert module.resume_infra_error_rooms(_guard(), known) == [("c9f38cdb", "efi-perf", "LLMServiceUnavailableError")]
    assert "c9f38cdbxxxx" not in known["infra_resume_failed"]
    assert len(known["infra_resumes"]["c9f38cdbxxxx"]) == 1, "only a resume that took counts against INFRA_RESUME_LIMIT"


# ------------------------------------------------------------------------------------------ (3) the no-finish resume is asked again soon

def _nofinish_world(monkeypatch, tmp_path, fail_times):
    from rigcore.supervise import nofinish
    monkeypatch.setenv("GOAL_WATCH_DUE_DIR", str(tmp_path / "due"))
    store, sent = {"c9f38cdb-62b7": {"branch": "task/x"}}, []

    def update(cid, fn, light=False):
        store[cid] = fn(dict(store.get(cid) or {})) or store[cid]
        return store[cid]

    def send(cid, text):
        if len(sent) < fail_times:
            sent.append(None)
            raise RuntimeError('POST /conversations/%s/events -> 500 {"detail":"Internal Server Error","exception":"Profile store lock '
                               'acquisition timed out"}' % cid)
        sent.append(text)
    monkeypatch.setattr(nofinish._records, "update_goal", update)
    monkeypatch.setattr(nofinish._admission, "may_resume", lambda cid, **kw: (True, ""))
    monkeypatch.setattr(nofinish._lanes, "lane_now", lambda cid, fallback="": "strong")
    monkeypatch.setattr(nofinish._lanes, "tier_chain", lambda alias: ["strong"])
    monkeypatch.setattr(nofinish._lanes, "switch_and_verify", lambda cid, name, **kw: True)
    monkeypatch.setattr(nofinish._canvas, "send_message", send)
    return nofinish, store, sent


def test_a_refused_no_finish_resume_marks_the_room_due_and_the_retry_takes(monkeypatch, tmp_path):
    nofinish, store, sent = _nofinish_world(monkeypatch, tmp_path, fail_times=1)
    cid = "c9f38cdb-62b7"

    said = nofinish.resume_once(cid, store[cid], nofinish.MESSAGE)
    assert "not resumed" in said and "next tick" in said
    assert due.due_names() == [cid], "the next goal-watch tick serves this room first, not after every other record"
    assert store[cid][nofinish.KEY]["fails"] == 1 and store[cid][nofinish.KEY]["resumed"] is False
    assert nofinish.eligible(store[cid])

    due.clear_due(cid)                                            # the next job of this room starts: goal-watch clears the mark
    said = nofinish.resume_once(cid, store[cid], nofinish.MESSAGE)
    assert "resumed once" in said and store[cid][nofinish.KEY]["resumed"] is True
    assert due.due_names() == []


def test_a_second_refusal_is_said_and_not_marked_due_again(monkeypatch, tmp_path):
    nofinish, store, sent = _nofinish_world(monkeypatch, tmp_path, fail_times=2)
    cid = "c9f38cdb-62b7"

    nofinish.resume_once(cid, store[cid], nofinish.MESSAGE)
    due.clear_due(cid)
    said = nofinish.resume_once(cid, store[cid], nofinish.MESSAGE)

    assert said.startswith("[!!] not resumed, refused 2 times in a row") and "Profile store lock" in said
    assert due.due_names() == [], "said, and left to its normal turn: no loop of early passes"
    assert store[cid][nofinish.KEY]["fails"] == 2 and nofinish.eligible(store[cid])
