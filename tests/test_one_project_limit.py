"""One project limit: every path that starts or resumes a room asks `rigcore.common.places.admit`.

2026-10-04, libs/@foundation (limit 1): the stale-`changes` sweep listed four candidates in one pass, found the
project free for each, and started four rooms (09:05); a clean fix round then opened a fifth beside a running room of
another task (10:39, 88ab4049 next to b803a76e); a handover heir added a sixth (11:07, 1b878ff1). The sweep and the
fix round counted differently from the dispatch endpoint, and the fix round did not count at all.

The same rule now also holds the rig-wide lanes (`rooms.max_running`) - see tests/test_one_start_gate.py. Everything
below runs the real rule; only the canvas conversation list and the policy file are stubbed.
"""
import os

import pytest

import conftest


def _places():
    from rigcore.common import places
    return places


def _room(cid, task, status="running", merged=""):
    return {"id": cid, "execution_status": status, "updated_at": "2026-10-04T10:00:00Z",
            "tags": {"project": "libs/@foundation", "task": task, "merged": merged}}


def _admit(holding, task, limit, safe, replaces="", owner=False):
    """The project half of `admit`: lanes are not asked (`max_running=None`)."""
    rooms = [{"cid": h["cid"], "task": h["task"], "projects": ["p"], "holds": True, "lane": False, "reviewer": False}
             for h in holding]
    return _places().admit(rooms, ["p"], task, {"p": {"parallel_rooms": limit, "parallel_safe": safe}}, None,
                           replaces=replaces, owner=owner)


@pytest.fixture
def dispatch(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)       # binds the real rigcore.admission
    import rigcore.admission as admission
    state = {"rooms": [], "policy": {}}
    monkeypatch.setattr(admission._canvas, "conversations", lambda limit=10: list(state["rooms"]))
    monkeypatch.setattr(admission._records, "project_policy_all", lambda: state["policy"])
    monkeypatch.setattr(admission._canvas, "room_step", lambda cid, created="": None)    # age unknown: a silent room holds
    admission._GRANTS.clear()
    return admission, state


# ------------------------------------------------------------------------------------------ the rule itself

def test_a_task_is_one_place_however_many_rooms_it_has():
    p = _places()
    holding = [{"cid": "a8aba80b", "task": "t1"}, {"cid": "7d1ab530", "task": "t1"}]
    assert len(p.places_of(holding)) == 1
    assert _admit(holding, "t2", 1, False)["code"] == "limit"
    assert _admit(holding, "t2", 2, False)["code"] == "unsafe"
    assert _admit(holding, "t2", 2, True) is None
    assert p.named(_admit(holding, "t2", 1, False)) == "a8aba80b"


def test_a_second_room_on_a_held_task_is_refused_but_a_continuation_uses_its_own_place():
    holding = [{"cid": "b803a76e", "task": "i18n-15"}]
    assert _admit(holding, "i18n-15", 1, False)["code"] == "on_it"
    assert _admit(holding, "i18n-15", 1, False, replaces="b803a76e") is None      # the explicit continuation
    assert _admit(holding, "test-14", 1, False, replaces="b803a76e") is None      # its place is given up, so it is free
    assert _admit(holding, "test-14", 1, False, replaces="someone-else")["code"] == "limit"   # another task needs a place
    assert _admit(holding, "i18n-15", 1, False, owner=True) is None                # the owner's explicit second room


def test_what_holds_a_place():
    p = _places()
    assert all(p.room_holds(s) for s in ("running", "starting", "idle", "waiting_for_confirmation"))
    assert not any(p.room_holds(s) for s in ("finished", "error", "stopped", "stuck"))      # stuck releases its place (owner, 2026-11-10)
    assert p.room_holds("paused") and not p.room_holds("paused", stale=True)
    # a silent room gives its place back once stale; a working one or one waiting for a person keeps it
    assert not any(p.room_holds(s, stale=True) for s in ("idle", "stuck"))
    assert all(p.room_holds(s, stale=True) for s in ("running", "starting", "waiting_for_confirmation"))
    assert not p.room_holds("running", merged=True)


# ------------------------------------------------------------------------------------------ the bridge's check

def test_the_fix_round_of_a_finished_room_waits_for_a_running_room_of_another_task(dispatch):
    """10:38: 79ddb4f4 (test-14, finished) asked for a clean round while b803a76e (i18n-15) was running."""
    d, state = dispatch
    state["rooms"] = [_room("b803a76e-1", "foundation-i18n-15"), _room("79ddb4f4-2", "foundation-test-14", "finished")]
    ok, why = d.may_start(["libs/@foundation"], "foundation-test-14", replaces="79ddb4f4-2")
    assert ok is False and "b803a76e" in why and "ліміт 1" in why


def test_a_room_that_still_holds_its_place_may_have_a_fix_round_without_a_second_place(dispatch):
    d, state = dispatch
    state["rooms"] = [_room("79ddb4f4-2", "foundation-test-14", "idle")]
    assert d.may_start(["libs/@foundation"], "foundation-test-14", replaces="79ddb4f4-2") == (True, "")


def test_a_sweep_approving_four_rooms_in_a_row_gets_one_place(dispatch):
    """09:05: 3dc446e3, 79ddb4f4, b803a76e and f63860d6 were each judged against an empty project."""
    d, state = dispatch
    state["rooms"] = []
    answers = [d.may_start(["libs/@foundation"], t, replaces="r-" + t)[0]
               for t in ("foundation-test-13", "foundation-test-14", "foundation-i18n-15", "foundation-test-12")]
    assert answers == [True, False, False, False]
    # the same task asking again (its own round, after the listing) is its own place and still passes
    assert d.may_start(["libs/@foundation"], "foundation-test-13", replaces="r-foundation-test-13")[0] is True


def test_a_read_only_question_leaves_no_place_behind(dispatch):
    d, _state = dispatch
    assert d.may_start(["libs/@foundation"], "t1", grant=False)[0] is True
    assert d.may_start(["libs/@foundation"], "t2", grant=False)[0] is True
    assert d._GRANTS == []


def test_a_grant_expires(dispatch):
    d, _state = dispatch
    assert d.may_start(["libs/@foundation"], "t1")[0] is True
    assert d.may_start(["libs/@foundation"], "t2")[0] is False
    d._GRANTS.save([dict(grant, until=0) for grant in d._GRANTS.load()])      # the grants are in a file now
    assert d.may_start(["libs/@foundation"], "t2")[0] is True


def test_a_limit_of_two_in_a_parallel_safe_project_lets_two_tasks_in_and_not_three(dispatch):
    d, state = dispatch
    state["policy"] = {"libs/@foundation": {"parallel_rooms": 2, "parallel_safe": True}}
    state["rooms"] = [_room("aaaaaaaa-1", "t1")]
    assert d.may_start(["libs/@foundation"], "t2")[0] is True
    assert d.may_start(["libs/@foundation"], "t3")[0] is False


def test_an_unsafe_project_with_a_limit_of_two_still_holds_the_second_task(dispatch):
    d, state = dispatch
    state["policy"] = {"libs/@foundation": {"parallel_rooms": 2, "parallel_safe": False}}
    state["rooms"] = [_room("aaaaaaaa-1", "t1")]
    ok, why = d.may_start(["libs/@foundation"], "t2")
    assert ok is False and "паралельної" in why


def test_a_list_that_cannot_be_read_is_busy_not_free(dispatch, monkeypatch):
    d, _state = dispatch

    def broken(limit=10):
        raise RuntimeError("canvas down")
    monkeypatch.setattr(d._canvas, "conversations", broken)
    assert d.may_start(["libs/@foundation"], "t1")[0] is False


def test_a_merged_or_finished_room_holds_nothing(dispatch):
    d, state = dispatch
    state["rooms"] = [_room("aaaaaaaa-1", "t1", "running", merged="true"), _room("bbbbbbbb-2", "t2", "finished")]
    state["policy"] = {}
    # the merged room still spends a lane (it is running) but holds no place: a lane is free (limit 2), the project is
    assert d.may_start(["libs/@foundation"], "t3")[0] is True


def test_auto_fix_round_and_escalation_do_not_run_without_a_place(tmp_path, monkeypatch):
    module, _router = conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.admission as d
    monkeypatch.setattr(d._canvas, "conversations", lambda limit=10: [_room("b803a76e-1", "foundation-i18n-15")])
    monkeypatch.setattr(d._records, "project_policy_all", lambda: {})
    d._GRANTS.clear()
    module.save_goal("79ddb4f4-2", {"branch": "task/x", "projects": ["libs/@foundation"],
                                    "task": "foundation-test-14", "test_green": False})
    module.save_goal("escalating-3", {"branch": "task/y", "projects": ["libs/@foundation"], "task": "foundation-test-14",
                                      "auto_fix_rounds": 2, "rounds_split": 1,
                                      "fix_rounds_history": [{"round": 1}, {"round": 2}], "test_green": False})
    module.preview_build_failed = lambda cid: False
    sent = []
    module.deliver_review = lambda *a, **k: sent.append(a) or True
    assert module.auto_fix_round("79ddb4f4-2") is False
    assert module.escalate_implementer("escalating-3") is False
    assert sent == [], "no round may be delivered while another task holds the only place"


# ------------------------------------------------------------------------------------------ one definition

def test_the_limit_is_read_in_one_place():
    """Only rigcore.common.places parses `parallel_rooms`; rig-autodispatch, review-server and goal-watch use it."""
    import re
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    hits = []
    for base, _dirs, files in os.walk(os.path.join(root, "devtools-stacks")):
        if "/data" in base.replace(os.sep, "/") or "node_modules" in base:
            continue
        for name in files:
            path = os.path.join(base, name)
            if os.path.getsize(path) > 3_000_000:
                continue
            try:
                text = open(path, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError):
                continue
            if re.search(r'int\(raw\.get\("parallel_rooms"', text):
                hits.append(os.path.relpath(path, root).replace(os.sep, "/"))
    assert hits == ["devtools-stacks/rig-core/rigcore/common/places.py"], hits
    ad = conftest.read_source(os.path.join(root, "devtools-stacks", "host-scripts", "rig-autodispatch"))
    assert "def project_parallel_of" not in ad and "_places.admit(" in ad
    rs = conftest.read_source(os.path.join(root, "devtools-stacks", "host-scripts", "review-server"))
    assert "_places.admit(" in rs and "_places.room_holds(" in rs
    gw = open(os.path.join(root, "devtools-stacks", "studio-bridge", "goal-watch.py"), encoding="utf-8").read()
    assert "b.may_resume(" in gw and "b.may_start(" in gw
