"""rig-dispatch-2026-11-21-start-conversation-*: `start_conversation` (356 lines on origin/future) is cut into named phases over a `_Start` carrier, the
way `rigcore/loop.py` cut `events_loop`. Each phase holds the statements of its block unchanged; these tests pin that the phases exist, that
`start_conversation` keeps only the lines that join them, and that a phase called with stubs answers what the block answered."""
import ast
import os
import uuid

import pytest

import conftest

DISPATCH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "rig-core", "rigcore", "dispatch.py")


def _function(name):
    tree = ast.parse(open(DISPATCH, encoding="utf-8").read())
    return next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)


def _lines(name):
    node = _function(name)
    return node.end_lineno - node.lineno + 1


@pytest.fixture
def dispatch(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.dispatch as dispatch
    monkeypatch.setattr(dispatch._config, "SNAP_DIR", str(tmp_path / "snap"))
    monkeypatch.setattr(dispatch._config, "NATIVE_WORKTREE", True)
    monkeypatch.setattr(dispatch._admission, "task_done_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(dispatch._admission, "task_hold_refusal", lambda *a, **kw: "")
    monkeypatch.setattr(dispatch._admission, "may_start", lambda *a, **kw: (True, ""))
    monkeypatch.setattr(dispatch._quiesce, "quiesce_hold_refusal", lambda: "")
    return dispatch


def _carrier(dispatch, text="x", **kw):
    args = dict(title="t", projects=["p"], tools_profile=None, tier=None, force=False, needs_claim=True, parent=None, work_dir=None, extra_tools=None,
                no_topic=False, inherit_from=None, max_iterations=None, keep_native_branch=False, agent_profile=None, before_brief=None,
                reviewer=False, owner=False, of=None, topic_by_caller=False, role=None, task="", reader=None)
    args.update(kw)
    return dispatch._Start(text, **args)


def test_start_conversation_is_shorter_than_it_was_and_the_guards_phase_exists():
    assert _lines("start_conversation") <= 90, "start_conversation was 356 lines; the guards (66), canvas-room (215) and first-brief (23) blocks left it"
    assert [a.arg for a in _function("_start_guards").args.args] == ["d"]
    assert [a.arg for a in _function("_create_canvas_room").args.args] == ["d"]
    assert [a.arg for a in _function("_send_first_brief").args.args] == ["d"]
    assert any(isinstance(n, ast.ClassDef) and n.name == "_Start" for n in ast.parse(open(DISPATCH, encoding="utf-8").read()).body)


def test_the_guards_let_a_start_go_on_and_leave_what_the_next_phase_reads(dispatch):
    d = _carrier(dispatch, task="p-1-stage")
    assert dispatch._start_guards(d) is d
    assert str(uuid.UUID(d.room_cid)) == d.room_cid
    assert (d.native_tree, d.continuing, d.named_task, d.room_task) == (True, False, "p-1-stage", "p-1-stage")
    heir = _carrier(dispatch, inherit_from="pred-1", role="heir", task="p-2")
    assert dispatch._start_guards(heir) is heir and heir.continuing is True and heir.named_task == "p-2"


def test_the_guards_refuse_with_none_and_queue_a_new_task_but_not_a_continuation(dispatch, monkeypatch):
    queued = []
    monkeypatch.setattr(dispatch, "queue_task", lambda *a, **kw: queued.append((a, kw)))
    monkeypatch.setattr(dispatch._admission, "may_start", lambda *a, **kw: (False, "the lanes are full"))
    assert dispatch._start_guards(_carrier(dispatch, task="p-1")) is None
    assert dispatch.NO_PLACE[0] == "the lanes are full" and queued == [((("x", "t", ["p"], None, "the lanes are full")), {"task": "p-1"})]
    assert dispatch._start_guards(_carrier(dispatch, parent="pred", task="p-1")) is None and len(queued) == 1
    d = _carrier(dispatch, force=True)
    assert dispatch._start_guards(d) is d, "force skips the places"


def test_the_guards_refuse_a_done_task_a_hold_and_the_quiesce_window_each_with_its_own_log_line(dispatch, monkeypatch):
    logged = []
    monkeypatch.setattr(dispatch._common, "log", lambda tag, text, *a, **k: logged.append(text))
    for name, owner, text in (("task_done_refusal", dispatch._admission, "done on base"), ("task_hold_refusal", dispatch._admission, "parked"),
                              ("quiesce_hold_refusal", dispatch._quiesce, "window")):
        monkeypatch.setattr(owner, name, (lambda *a, **kw: text) if name != "quiesce_hold_refusal" else (lambda: text))
        del logged[:]
        assert dispatch._start_guards(_carrier(dispatch, force=True, task="p-1")) is None
        assert logged == ["the room does not start: %s" % text]
        monkeypatch.setattr(owner, name, (lambda *a, **kw: "") if name != "quiesce_hold_refusal" else (lambda: ""))


def test_start_conversation_stops_where_the_guards_refused(dispatch, monkeypatch):
    monkeypatch.setattr(dispatch, "_start_guards", lambda d: None)
    monkeypatch.setattr(dispatch._backend, "is_canvas", lambda: (_ for _ in ()).throw(AssertionError("went on past a refusal")))
    assert dispatch.start_conversation("x", "t", projects=["p"]) is None


CID = "11111111-2222-3333-4444-555555555555"


def _to_the_create(dispatch, monkeypatch, **kw):
    """`_create_canvas_room` with every external call stubbed: a room spec, a canvas that creates the room `CID`, no tree, no topic."""
    import types
    spec = types.SimpleNamespace(room_cid=CID, lane="", key_required=False)
    monkeypatch.setattr(dispatch, "room_spec", lambda *a, **k: spec)
    monkeypatch.setattr(dispatch, "key_required_for", lambda *a, **k: False)
    monkeypatch.setattr(dispatch, "create_room", lambda spec: {"id": CID, "rig_profile_id": "prof"})
    monkeypatch.setattr(dispatch, "arm_conversation", lambda cid: None)
    monkeypatch.setattr(dispatch, "push_secrets", lambda cid: None)
    monkeypatch.setattr(dispatch, "room_keyed_fields", lambda *a, **k: {})
    monkeypatch.setattr(dispatch, "chat_room", lambda *a, **k: False)
    monkeypatch.setattr(dispatch._git, "snapshot_tree", lambda cid, projects: None)
    monkeypatch.setattr(dispatch._git, "tree_missing", lambda path: False)
    monkeypatch.setattr(dispatch._records, "set_goal", lambda cid, text: None)
    monkeypatch.setattr(dispatch._records, "remember_goal", lambda cid, text, projects: None)
    monkeypatch.setattr(dispatch._notify, "main_chat", lambda: None)
    d = _carrier(dispatch, needs_claim=False, **kw)
    d.room_cid, d.native_tree, d.continuing, d.named_task, d.room_task = CID, False, False, "", ""
    return d


def test_the_canvas_room_phase_creates_the_room_and_leaves_what_the_brief_phase_reads(dispatch, monkeypatch):
    d = _to_the_create(dispatch, monkeypatch, text="work in " + dispatch._prompts.WORKTREE_SLOT)
    assert dispatch._create_canvas_room(d) is d
    assert d.created == {"id": CID, "rig_profile_id": "prof"} and d.profile_id == "prof"
    assert d.outbox_hint == "" and d.room_tree == "" and d.text == "work in " + CID[:8]


def test_the_canvas_room_phase_refuses_a_reviewer_with_no_tree_and_a_released_directory(dispatch, monkeypatch):
    d = _to_the_create(dispatch, monkeypatch, reviewer=True)
    monkeypatch.setattr(dispatch._git, "_tree_of", lambda path: "")
    with pytest.raises(RuntimeError, match="a reviewer without a tree of its own \(no directory\)"):
        dispatch._create_canvas_room(d)
    d = _to_the_create(dispatch, monkeypatch, work_dir="/gone/tree")
    monkeypatch.setattr(dispatch._git, "tree_missing", lambda path: True)
    with pytest.raises(RuntimeError, match="is a released tree"):
        dispatch._create_canvas_room(d)


def test_the_canvas_room_phase_drops_a_room_whose_key_was_refused_and_queues_a_new_task_once(dispatch, monkeypatch):
    queued, dropped, noted = [], [], []
    d = _to_the_create(dispatch, monkeypatch, task="p-1")

    def refuse(spec):
        raise dispatch.RoomRefused(CID, "no key", kind="key")
    monkeypatch.setattr(dispatch, "create_room", refuse)
    monkeypatch.setattr(dispatch._records, "move_unstarted_goal", lambda old, new: None)
    monkeypatch.setattr(dispatch, "note_mint_refused", lambda why: noted.append(why))
    monkeypatch.setattr(dispatch, "drop_unstarted_room", lambda cid, why: dropped.append((cid, why)))
    monkeypatch.setattr(dispatch, "queue_task", lambda *a, **kw: queued.append((a, kw)))
    assert dispatch._create_canvas_room(d) is None
    assert noted == ["no key"] and dropped == [(CID, "no key")] and dispatch.NO_PLACE[0] == dispatch.KEY_REFUSED[0] == "no key"
    assert queued == [(("x", "t", ["p"], None, "no key"), {"task": "p-1"})]


def test_start_conversation_joins_the_guards_and_the_canvas_room_in_order(dispatch, monkeypatch):
    calls = []
    monkeypatch.setattr(dispatch._backend, "is_canvas", lambda: True)
    monkeypatch.setattr(dispatch, "_start_guards", lambda d: calls.append("guards") or d)
    monkeypatch.setattr(dispatch, "_create_canvas_room", lambda d: calls.append("room") or None)
    assert dispatch.start_conversation("x", "t", projects=["p"]) is None and calls == ["guards", "room"]


def _brief_carrier(dispatch, monkeypatch, sent, **kw):
    d = _carrier(dispatch, text="the task", **kw)
    d.created, d.native_tree, d.outbox_hint, d.profile_id, d.room_tree = {"id": CID}, False, "", "", "/workspace/p"
    monkeypatch.setattr(dispatch._canvas, "send_message", lambda cid, text: sent.append((cid, text)))
    monkeypatch.setattr(dispatch._git, "worktree_brief", lambda cid, projects, workdir="": "TREE %s %s" % (projects, workdir))
    return d


def test_the_brief_phase_sends_the_text_to_a_profile_built_room_in_a_given_directory(dispatch, monkeypatch):
    sent = []
    d = _brief_carrier(dispatch, monkeypatch, sent)
    d.profile_id = "reviewer"
    assert dispatch._send_first_brief(d) == {"id": CID} and sent == [(CID, "the task")]


def test_the_brief_phase_sends_the_assignment_with_the_trees_brief_and_the_outbox_hint_to_a_native_tree(dispatch, monkeypatch):
    sent = []
    d = _brief_carrier(dispatch, monkeypatch, sent)
    d.native_tree, d.outbox_hint = True, "the outbox"
    assert dispatch._send_first_brief(d) == {"id": CID}
    assert sent == [(CID, "TREE ['p'] /workspace/p\n\nthe task\n\nthe outbox")]
    del sent[:]
    d.outbox_hint = ""
    dispatch._send_first_brief(d)
    assert sent == [(CID, "TREE ['p'] /workspace/p\n\nthe task")]


def test_the_brief_phase_answers_none_for_a_room_with_no_id_and_a_refused_send_does_not_stop_the_start(dispatch, monkeypatch):
    sent = []
    d = _brief_carrier(dispatch, monkeypatch, sent)
    d.native_tree, d.created = True, {}
    assert dispatch._send_first_brief(d) is None and sent == []
    d.created = {"id": CID}
    logged = []
    monkeypatch.setattr(dispatch._common, "log", lambda tag, text, *a, **k: logged.append((tag, text)))
    monkeypatch.setattr(dispatch._canvas, "send_message", lambda cid, text: (_ for _ in ()).throw(OSError("canvas down")))
    assert dispatch._send_first_brief(d) == {"id": CID} and logged == [("native tree:", "the task was not sent: canvas down")]


def test_start_conversation_answers_what_the_brief_phase_answers(dispatch, monkeypatch):
    monkeypatch.setattr(dispatch._backend, "is_canvas", lambda: True)
    monkeypatch.setattr(dispatch, "_start_guards", lambda d: d)
    monkeypatch.setattr(dispatch, "_create_canvas_room", lambda d: d)
    monkeypatch.setattr(dispatch, "_send_first_brief", lambda d: {"id": CID})
    assert dispatch.start_conversation("x", "t", projects=["p"]) == {"id": CID}
