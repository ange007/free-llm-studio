"""I2 round 9: a room key the panel did not mint loses no task and costs no churn; the last definite "on" outlives a failed ask; an unread hold begun blind
is not lifted by an old clearance.

Pinned here (offline, no gateway, no canvas):
  * goal-watch's queue, through the real `start_conversation` and `queue_task`: a queued start refused for its key keeps its entry (stamped `retry_after`,
    no copy written), the next entry is tried in the same pass, nothing is announced as started, and the next pass does not try it again before its time
  * after one refusal the "mint refused" memo (`dispatch.mint_refused_recently`, the state folder: every process) refuses a start that must have a key BEFORE
    its canvas create and before its record - no room is created, waited for and deleted per attempt; a last-chance room and a room of no task are not held;
    the memo ends with `waits.KEY_MINT_RETRY_S`
  * a refused room's record is discarded only after the canvas confirmed its DELETE; otherwise it is kept, closed
  * a key-refused heir is no failed handover: one catalogue notice ("no key for the heir yet"), no `handover_create_failed`, nothing counted toward the hold
  * a native-tree create retried under a fresh id: the lineage record moves to the id the room really has
  * the bridge's run-budget ask: after the panel's definite "on", a failed ask holds a paid move and never makes `known_off` true, until the panel says off
  * an unread-spend hold begun while the task file could not be read: a `cleared_on` already in the file lifts nothing; a value first seen later does
"""
import io
import json
import os
import sys
import time
import types

import pytest

import conftest
import rigcore.budget as budget
import rigcore.common.config as config
import rigcore.common.places as places
import rigcore.common.runstate as runstate

GOAL_WATCH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py")
KEY_WHY = "no key could be minted for this room, so it was not started: the panel did not mint one"


# ---------------------------------------------------------------------------------------------- the bridge's start path, offline

@pytest.fixture
def world(tmp_path, monkeypatch):
    """The real bridge and `rigcore.dispatch` with a run budget set; every gate before the create open; the canvas create refuses the key (counted)."""
    b, _router = conftest.load_bridge(tmp_path, free_project=False)
    dispatch = sys.modules[b.start_conversation.__module__]
    adm = dispatch._admission
    snap = tmp_path / "snap"
    snap.mkdir()
    monkeypatch.setattr(dispatch._config, "SNAP_DIR", str(snap))
    monkeypatch.setattr(b, "SNAP_DIR", str(snap), raising=False)
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "3")
    monkeypatch.setattr(adm._budget, "reads_locally", lambda: True)
    monkeypatch.setattr(adm._quiesce, "quiesce_hold_refusal", lambda: "")
    monkeypatch.setattr(dispatch._quiesce, "quiesce_hold_refusal", lambda: "")
    monkeypatch.setattr(adm, "task_done_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(adm, "task_hold_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(adm, "may_start", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(dispatch, "projects_taken", lambda projects: [])
    monkeypatch.setattr(dispatch._backend, "is_canvas", lambda: True)
    monkeypatch.setattr(dispatch._canvas, "oh_post", lambda *a, **kw: {})
    deleted = []
    monkeypatch.setattr(dispatch.requests, "delete", lambda url, **kw: deleted.append(url) or types.SimpleNamespace(status_code=204))
    created = []

    def create(spec):
        created.append((spec.room_cid, spec.task, spec.lane))
        raise dispatch.RoomRefused(spec.room_cid, KEY_WHY, "key")
    monkeypatch.setattr(dispatch, "create_room", create)
    return types.SimpleNamespace(b=b, dispatch=dispatch, snap=snap, created=created, deleted=deleted)


def _goal_files(w):
    return sorted(n for n in os.listdir(str(w.snap)) if n.endswith(".goal.json"))


def _queue(w):
    folder = w.snap / "queue"
    return {n: json.loads((folder / n).read_text(encoding="utf-8")) for n in sorted(os.listdir(str(folder)))} if folder.is_dir() else {}


def _goal_watch_queue(w, monkeypatch, said, asked):
    """`start_next_queued` from goal-watch's own source, run against the real bridge module and the real dispatch."""
    src = open(GOAL_WATCH, encoding="utf-8").read()
    body = src[src.index("def start_next_queued"):src.index("# rig-canvas-66 (2)")]
    monkeypatch.setattr(w.b, "claim_of", lambda p: ("", 0), raising=False)
    monkeypatch.setattr(w.b, "claim_stale", lambda h: False, raising=False)
    monkeypatch.setattr(w.b, "may_start", lambda projects, task, **kw: asked.append(task) or (True, ""), raising=False)
    monkeypatch.setattr(w.b, "allowed_chats", lambda: [1], raising=False)
    monkeypatch.setattr(w.b, "say", lambda chat, text, *a, **kw: said.append(text), raising=False)
    ns = {"b": w.b, "os": os, "json": json, "time": time, "QUEUE_TTL_SECONDS": 86400, "QUEUE_RETRY_SECONDS": w.dispatch._waits.KEY_MINT_RETRY_S,
          "_dispatch": w.dispatch, "_fs": w.dispatch._fs}
    exec(compile(body, GOAL_WATCH, "exec"), ns)
    return ns["start_next_queued"]


def test_a_queued_start_refused_for_its_key_keeps_its_entry_and_the_next_entry_is_tried(world, monkeypatch, capsys):
    w = world
    w.dispatch.queue_task("first", "first", ["p"], None, "busy", task="T")
    w.dispatch.queue_task("second", "second", ["q"], None, "busy", task="U")
    before = _queue(w)
    assert len(before) == 2
    said, asked = [], []
    run = _goal_watch_queue(w, monkeypatch, said, asked)
    run()
    after = _queue(w)
    assert sorted(after) == sorted(before), "a refused start drops no entry and writes no copy (queue_task saw the entry on disk)"
    for name, entry in after.items():
        assert entry["retry_after"] > time.time() + 60 and "no key" in entry["retry_why"], name
    assert asked == ["T", "U"], "the refused head does not block the queue: the next entry is tried in the same pass"
    assert [c[1] for c in w.created] == ["T"], "after the first refusal the second start is refused before its canvas create"
    assert said == [] and "(None)" not in capsys.readouterr().out, "nothing is announced as started"
    run()                                                                         # the next pass: not tried again before its time
    assert asked == ["T", "U"] and len(w.created) == 1 and sorted(_queue(w)) == sorted(before)


def test_a_queued_start_refused_by_rule_is_dropped_as_before(world, monkeypatch, capsys):
    # A refusal by rule (the task done, held, parked, quiesced) sets neither KEY_REFUSED nor NO_PLACE: it is final, the entry goes - as it did before the
    # run budget; only a passing refusal (no key, no place now) keeps the entry for a retry.
    w = world
    w.dispatch.queue_task("done one", "done one", ["p"], None, "busy", task="T")
    said, asked = [], []
    run = _goal_watch_queue(w, monkeypatch, said, asked)
    monkeypatch.setattr(w.b, "start_conversation", lambda *a, **kw: None, raising=False)
    run()
    assert _queue(w) == {}, "a final refusal drops the entry"
    assert said == [] and "refused by rule" in capsys.readouterr().out


def test_after_a_refused_mint_no_room_is_created_until_the_memo_ends(world, monkeypatch):
    w, d = world, world.dispatch
    for _ in range(3):                                                            # a reviewer / fix round serving task T, retried every pass
        assert d.start_conversation("x", "rev", projects=["p"], of="pred-1", task="T", force=True) is None
    assert len(w.created) == 1, "repeated attempts within the window create no canvas room"
    assert d.KEY_REFUSED[0] and d.NO_PLACE[0] == d.KEY_REFUSED[0] and d.mint_refused_recently()
    assert _goal_files(w) == [], "a refusal before the create writes no record; the refused room's record went with its confirmed delete"
    assert len(w.deleted) == 1
    assert d.start_conversation("x", "chat", projects=["p"], force=True) is None and len(w.created) == 2      # a room of no task needs no key: created
    d.start_conversation("x", "rev", projects=["p"], of="pred-1", task="T", force=True, tier=d._ladder.LAST_CHANCE_LANE)
    assert d._ladder.base_lane(w.created[-1][2]) == d._ladder.LAST_CHANCE_LANE, "a last-chance room spends on the rung key: the memo does not hold it"
    count = len(w.created)
    monkeypatch.setattr(d._waits, "KEY_MINT_RETRY_S", 0)                         # the memo's window is over
    assert d.mint_refused_recently() == ""
    d.start_conversation("x", "rev", projects=["p"], of="pred-1", task="T", force=True)
    assert len(w.created) == count + 1, "after the window the panel is asked again"


def test_a_minted_key_ends_the_memo(world):
    d = world.dispatch
    d.note_mint_refused("the panel did not answer")
    assert d.mint_refused_recently() == "the panel did not answer"
    d.note_mint_answered()
    assert d.mint_refused_recently() == ""


# ---------------------------------------------------------------------------------------------- 5: the record goes only with a confirmed delete

@pytest.mark.parametrize("answer, kept", [(types.SimpleNamespace(status_code=204), False), (types.SimpleNamespace(status_code=404), False),
                                          (types.SimpleNamespace(status_code=500), True), (None, True), (RuntimeError("timeout"), True)])
def test_a_refused_rooms_record_is_discarded_only_after_a_confirmed_delete(world, monkeypatch, answer, kept):
    d = world.dispatch
    cid = "dead0000-1111-2222-3333-444455556666"
    d._records.update_goal(cid, lambda row: row.update(task="T", task_of="x"), light=True)

    def delete(url, **kw):
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(d.requests, "delete", delete)
    d.drop_unstarted_room(cid, KEY_WHY)
    row = d._records.peek_goal(cid)
    if not kept:
        assert row is None
        return
    assert row["task"] == "T" and row["closed"] == "true" and row["closed_at"] > 0 and row["unstarted"] == KEY_WHY
    assert places.ended_reason(row), "nothing resumes it"


# ---------------------------------------------------------------------------------------------- 7: a retried native-tree create

def test_the_lineage_moves_to_the_id_a_retried_native_tree_create_gave_the_room(world, monkeypatch):
    d = world.dispatch
    first, final = [], "f1a10000-0000-0000-0000-000000000001"

    def create(spec):
        first.append(spec.room_cid)
        spec.room_cid = final                                                     # `_create_room`'s retry: a fresh id, the answer's id is the one that exists
        return {"id": final, "rig_profile_id": "p"}

    class Stop(Exception):
        pass

    def arm(cid):
        raise Stop(cid)
    monkeypatch.setattr(d, "create_room", create)
    monkeypatch.setattr(d, "arm_conversation", arm)
    with pytest.raises(Stop):
        d.start_conversation("x", "rev", projects=["p"], of="pred-1", task="T", force=True)
    assert d._records.peek_goal(first[0]) is None, "no record is left under the id the room does not have"
    moved = d._records.peek_goal(final)
    assert moved["task"] == "T" and moved.get(d._ladder.KEY_STAMP) == d._ladder.KEY_STAMP_VERSION


def test_a_key_refusal_after_a_retried_create_leaves_no_record_under_either_id(world, monkeypatch):
    w, d = world, world.dispatch
    first, final = [], "f1a10000-0000-0000-0000-000000000002"

    def create(spec):
        first.append(spec.room_cid)
        raise d.RoomRefused(final, KEY_WHY, "key")
    monkeypatch.setattr(d, "create_room", create)
    assert d.start_conversation("x", "rev", projects=["p"], of="pred-1", task="T", force=True) is None
    assert d._records.peek_goal(first[0]) is None and d._records.peek_goal(final) is None and w.deleted[-1].endswith(final)


# ---------------------------------------------------------------------------------------------- 6: a key-refused heir

def test_a_key_refused_heir_is_no_failed_handover(world, monkeypatch):
    import rigcore.handover as handover
    d = handover._dispatch
    notices = []
    monkeypatch.setattr(handover._parked, "should_park", lambda *a, **kw: None)
    monkeypatch.setattr(handover._parked, "chain_of", lambda *a, **kw: [])
    monkeypatch.setattr(handover._git, "release_claims", lambda cid: None)
    monkeypatch.setattr(handover, "_restore_claims", lambda cid, projects: None)
    monkeypatch.setattr(handover, "_handover_warn", lambda *a, **kw: pytest.fail("a key wait is not a failed handover: %r" % (a,)))
    monkeypatch.setattr(handover._notify, "room_notice", lambda cid, text, outcome, detail: notices.append((cid, text, outcome)))

    def refused(text, **kw):
        d.KEY_REFUSED[0] = KEY_WHY
        return None
    monkeypatch.setattr(d, "start_conversation", refused)
    row = {"task": "T", "projects": ["p"], "branch": "task/p-T-aaaa1111"}
    for _ in range(2):
        assert handover._hand_over("", "pred-9", None, None, dict(row), ["p"], row["branch"], "brief", "%s") is None
    assert [n[2] for n in notices] == ["handover_heir_no_key"], "said once per predecessor"
    assert notices[0][1] == handover._i18n.t("handover.heir_no_key", why=KEY_WHY)
    assert handover._i18n.catalogue("uk").get("handover.heir_no_key") and handover._i18n.catalogue("en").get("handover.heir_no_key")


# ---------------------------------------------------------------------------------------------- round-10 LOWs: lock, said-mark, threads, timeout

def test_moving_the_lineage_never_raises_when_the_old_records_lock_times_out(world, monkeypatch):
    d = world.dispatch
    d._records.save_goal("old-1", {"task": "T", "projects": ["p"]})
    real = d._records.goal_lock
    calls = []

    def lock(cid, wait=None):
        calls.append(cid)
        if cid == "old-1" and len(calls) == 1:
            raise TimeoutError("busy")
        return real(cid, wait)
    monkeypatch.setattr(d._records, "goal_lock", lock)
    moved = d._records.move_unstarted_goal("old-1", "new-1")
    assert moved and moved["task"] == "T" and d._records.peek_goal("old-1") is None, "the move still happens, unlocked"
    monkeypatch.setattr(d._records, "goal_lock", lambda cid, wait=None: (_ for _ in ()).throw(TimeoutError("busy")))
    d._records.save_goal("old-2", {"task": "U"})
    d._records.move_unstarted_goal("old-2", "new-2")                                              # never raises, whatever the lock does


def test_the_heirs_key_wait_is_said_once_across_processes(world, monkeypatch):
    import rigcore.handover as handover
    d = handover._dispatch
    handover._records.save_goal("pred-77", {"task": "T", "projects": ["p"]})
    notices = []
    monkeypatch.setattr(handover._notify, "room_notice", lambda cid, text, outcome, detail: notices.append(outcome))
    handover._heir_key_wait("pred-77", KEY_WHY)
    handover._HANDOVER_WARNED.clear()                                             # a new process: goal-watch runs one per pass
    handover._heir_key_wait("pred-77", KEY_WHY)
    assert notices == ["handover_heir_no_key"] and handover._records.peek_goal("pred-77").get(handover.HEIR_KEY_SAID)
    handover._HANDOVER_WARNED.clear()
    handover._heir_key_wait("pred-no-record", KEY_WHY)                            # no record: said (in memory only), no record invented
    assert handover._records.peek_goal("pred-no-record") is None and len(notices) == 2


def test_the_refusal_cells_are_per_thread_and_keep_their_public_names(world):
    import threading
    d = world.dispatch
    d.KEY_REFUSED[0] = d.NO_PLACE[0] = "mine"
    seen = []

    def other():
        seen.append((d.KEY_REFUSED[0], d.NO_PLACE[0]))
        d.KEY_REFUSED[0] = "theirs"
    t = threading.Thread(target=other)
    t.start()
    t.join()
    assert seen == [("", "")] and d.KEY_REFUSED[0] == "mine" and d.NO_PLACE[0] == "mine"
    d.KEY_REFUSED[0] = d.NO_PLACE[0] = ""


def test_a_mint_that_only_timed_out_is_not_remembered_host_wide_but_a_refusal_is(world, monkeypatch):
    d = world.dispatch
    d._diskcache.keep(d.MINT_REFUSED_CACHE, {})

    def create(spec):
        raise d.RoomRefused(spec.room_cid, KEY_WHY, "key", transient=True)
    monkeypatch.setattr(d, "create_room", create)
    assert d.start_conversation("x", "rev", projects=["p"], task="T", force=True) is None
    assert d.mint_refused_recently() == "", "a timeout is a transient"
    monkeypatch.setattr(d, "create_room", lambda spec: (_ for _ in ()).throw(d.RoomRefused(spec.room_cid, KEY_WHY, "key")))
    assert d.start_conversation("x", "rev", projects=["p"], task="T", force=True) is None
    assert d.mint_refused_recently() == KEY_WHY, "a definite refusal is kept"
    d._diskcache.keep(d.MINT_REFUSED_CACHE, {})


def test_request_room_key_tells_a_timeout_from_a_refusal(world, monkeypatch, tmp_path):
    d = world.dispatch
    token = tmp_path / "t"
    token.write_text("x", encoding="utf-8")
    monkeypatch.setattr(d._config, "PANEL_BASE_URL", "http://panel.test")
    monkeypatch.setattr(d._config, "PANEL_TOKEN_FILE", str(token))

    def slow(*a, **kw):
        raise d.requests.exceptions.ReadTimeout("slow")
    monkeypatch.setattr(d.requests, "post", slow)
    assert d.request_room_key("c") is None and d.MINT_TIMED_OUT[0] is True
    monkeypatch.setattr(d.requests, "post", lambda *a, **kw: types.SimpleNamespace(status_code=503, json=lambda: {}))
    assert d.request_room_key("c") is None and d.MINT_TIMED_OUT[0] is False


# ---------------------------------------------------------------------------------------------- 3: the last definite "on"

@pytest.fixture
def door(tmp_path, monkeypatch):
    token = tmp_path / "panel-token"
    token.write_text("tok\n", encoding="utf-8")
    monkeypatch.setattr(config, "PANEL_BASE_URL", "http://panel.test:8099")
    monkeypatch.setattr(config, "PANEL_TOKEN_FILE", str(token))
    monkeypatch.delenv("RUN_BUDGET_CONFIGURED", raising=False)                    # the host's flag says nothing
    monkeypatch.setattr(budget, "reads_locally", lambda: False)
    monkeypatch.setattr(budget, "HOST_ASK_CACHE", {})
    monkeypatch.setattr(budget, "_CONFIGURED", {})


ON = lambda url, tok, body: {"ok": True, "hold": False, "reason": "", "budget_on": True}       # noqa: E731
OFF = lambda url, tok, body: {"ok": True, "hold": False, "reason": "", "budget_on": False}     # noqa: E731
FAIL = lambda url, tok, body: None                                                              # noqa: E731


def test_a_failed_ask_after_a_definite_on_holds_a_paid_move_and_never_reads_as_known_off(door):
    t0 = time.time()
    assert budget.ask_host("P", "T0", paid=True, ask=ON, now=t0) == (True, False, "")
    later = t0 + budget.HOST_ASK_CACHE_S + 10                                     # the "on" itself is no longer kept
    assert budget.ask_host("P", "T1", paid=True, ask=FAIL, now=later) == (True, True, budget.COULD_NOT_ASK)
    assert budget.known_off(now=later) is False, "a cached failure does not silence the checks right after a definite on"
    assert budget.configured(ask=FAIL, now=later) is True
    budget._CONFIGURED.clear()                                                    # another process of the host: the state folder still knows
    budget.HOST_ASK_CACHE.clear()
    assert budget.known_off(now=later + 1) is False
    assert budget.ask_host("P", "T2", paid=True, ask=FAIL, now=later + 1)[1] is True
    assert budget.ask_host("P", "T3", paid=False, ask=FAIL, now=later + 1)[1] is False      # a free move is never held


def test_the_panels_definite_off_ends_the_last_on(door):
    t0 = time.time()
    budget.ask_host("P", "T0", paid=True, ask=ON, now=t0)
    off_at = t0 + budget.HOST_PROBE_FAIL_KEEP_S + budget.HOST_ASK_CACHE_S + 10
    assert budget.ask_host("P", "T1", paid=True, ask=OFF, now=off_at) == (True, False, "")
    after = off_at + budget.HOST_ASK_CACHE_S + 10
    assert budget.ask_host("P", "T2", paid=True, ask=FAIL, now=after)[1] is False and budget.known_off(now=after) is True      # I10


def test_a_last_on_older_than_its_keep_stands_for_nothing(door):
    t0 = time.time()
    budget.ask_host("P", "T0", paid=True, ask=ON, now=t0)
    stale = t0 + budget.HOST_LAST_ON_KEEP_S + 10                                  # the last "on" is too old to stand for the budget now
    assert budget.ask_host("P", "T4", paid=True, ask=FAIL, now=stale)[1] is False and budget.known_off(now=stale) is True


def test_a_flag_off_written_after_the_last_on_ends_it_while_the_panel_is_down(door, monkeypatch):
    t0 = time.time()
    budget.ask_host("P", "T0", paid=True, ask=ON, now=t0)
    later = t0 + budget.HOST_ASK_CACHE_S + 10
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "off")                            # the owner turned it off and recreated the bridge ...
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED_AT", str(t0 + 5))                   # ... after the panel's last "on"
    assert budget.ask_host("P", "T1", paid=True, ask=FAIL, now=later)[1] is False
    assert budget.known_off(now=later) is True and budget.configured(ask=FAIL, now=later) is False


def test_a_stale_flag_off_written_before_the_last_on_never_wins(door, monkeypatch):
    t0 = time.time()
    budget.ask_host("P", "T0", paid=True, ask=ON, now=t0)
    later = t0 + budget.HOST_ASK_CACHE_S + 10
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED", "off")                            # the owner set a budget again and did not recreate the bridge
    monkeypatch.setenv("RUN_BUDGET_CONFIGURED_AT", str(t0 - 100))
    assert budget.ask_host("P", "T1", paid=True, ask=FAIL, now=later) == (True, True, budget.COULD_NOT_ASK)
    monkeypatch.delenv("RUN_BUDGET_CONFIGURED_AT")                                # an older host writes no stamp: nothing is judged newer
    budget._CONFIGURED.clear()
    budget.HOST_ASK_CACHE.clear()
    assert budget.ask_host("P", "T2", paid=True, ask=FAIL, now=later + 1)[1] is True


def test_rig_stack_env_stamps_the_flag_when_it_writes_it_and_the_bridge_compose_passes_it():
    root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "devtools-stacks")
    script = io.open(os.path.join(root, "host-scripts", "rig-stack-env"), encoding="utf-8").read()
    compose = io.open(os.path.join(root, "studio-bridge", "compose.yaml"), encoding="utf-8").read()
    assert budget.BRIDGE_FLAG_AT in script and "RUN_BUDGET_CONFIGURED_AT=${RUN_BUDGET_CONFIGURED_AT:-}" in compose


# ---------------------------------------------------------------------------------------------- 4: an unread hold begun blind

TEXT = "---\ntitle: T\nlane: code\nscout: skip\n---\nbody\n"
CLEARED = "---\ntitle: T\nlane: code\nscout: skip\ncleared_on: 2026-11-19\n---\nbody\n"
CLEARED_AGAIN = "---\ntitle: T\nlane: code\nscout: skip\ncleared_on: 2026-11-20\n---\nbody\n"


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    for name in ("runs", "goals"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("RIG_GOAL_DIR", str(tmp_path / "goals"))
    monkeypatch.setenv("AUTODISPATCH_RUNS_BUDGET_USD", "100")
    monkeypatch.setattr(budget, "_spend_route", lambda: ("http://spend.test/spend-window", "token"))
    monkeypatch.chdir(tmp_path)                                                   # no `docs/TASKS/T.md` here: the file cannot be read
    budget._TOLD.clear()
    runstate.ensure_run("P", "T", TEXT)
    return tmp_path


def _admit(ledger, text):
    room = {"_cid": "dead0000-1", "task": "T", "project": "P", "created": time.time() + 1, "keyed": "no: the shared key"}
    post = lambda url, token, alias, since, timeout: ({"ok": True, "columns": ["spend", "key_alias"], "rows": [[0.0, alias]]}, "")      # noqa: E731
    return budget.admit_run("P", "T", [room], text=text, post=post, lane_free=lambda lane: False, records_dir=str(ledger / "goals"))


def test_a_hold_begun_while_the_file_could_not_be_read_is_not_lifted_by_a_clearance_already_there(ledger):
    assert _admit(ledger, "")[0] is True                                          # the task file cannot be read: no clearance baseline
    held = runstate.read_run("P", "T")["usage"]["unread_held"]
    assert held["baseline"] is False
    time.sleep(0.01)
    assert _admit(ledger, CLEARED)[0] is True, "a cleared_on first seen only now may have been there all along: it sets the baseline"
    held = runstate.read_run("P", "T")["usage"]["unread_held"]
    assert held["baseline"] is True and "unread_lifted" not in runstate.read_run("P", "T")["usage"]
    time.sleep(0.01)
    assert _admit(ledger, CLEARED)[0] is True                                     # the same value again: still nothing
    time.sleep(0.01)
    assert _admit(ledger, CLEARED_AGAIN) == (False, ""), "a value first seen after a readable hold lifts it"
    assert runstate.read_run("P", "T")["usage"]["unread_lifted"]["cleared"] > held["at"]
