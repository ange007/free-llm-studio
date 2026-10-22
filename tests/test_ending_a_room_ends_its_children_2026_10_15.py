"""rig-room-2026-10-15-ending-a-room-leaves-its-reviewer-running-and-dead-rooms-lock-projects.

Defect 1: the operator abandoned room 7b328731 (pie-js-39); its reviewer 99b54456 (`reviewof` it, working in its tree) went on 40
minutes and ran vitest in the canonical tree; the dispatcher then refused every pie-js task for "changed files could not be read".
Defect 2: finished rooms e580220f and f7144cd6, on tasks long in `done/`, held @foundation and kontrl. Tier 1, no network: the
canvas, the goal records and the disk are stubbed; the rules run for real."""
import conftest
import pytest

SUBJECT = "7b328731" + "a" * 24
REVIEWER = "99b54456" + "b" * 24
TREE = "/workspace/.worktrees/7b328731/pie-js"


def _conv(cid, tags=None, where="", parent=""):
    return {"id": cid, "tags": tags or {}, "workspace": {"working_dir": where}, "parent_conversation_id": parent,
            "execution_status": "running"}


# ------------------------------------------------------------------------------------------ children of a room
def test_children_are_reviewers_parented_rooms_and_rooms_inside_its_tree():
    import rigcore.common.places as P
    listed = [_conv(SUBJECT, where=TREE),
              _conv(REVIEWER, {"reviewof": SUBJECT[:8]}, where=TREE),
              _conv("c1" * 16, {}, where=TREE + "/src"),
              _conv("c2" * 16, {}, parent=SUBJECT),
              _conv("c3" * 16, {"reviewof": "ffffffff"}, where="/workspace/.worktrees/ffffffff/pie-js"),
              _conv("c4" * 16, {}, where="/workspace/components/pie-js")]
    assert P.child_rooms(SUBJECT, listed, TREE) == [REVIEWER, "c1" * 16, "c2" * 16]
    assert P.child_rooms(SUBJECT, listed, "/workspace/components/pie-js") == [REVIEWER, "c2" * 16], "the canonical tree is nobody's own"


# ------------------------------------------------------------------------------------------ stopping takes the children along
def test_stop_before_removal_stops_the_reviewer_first(monkeypatch):
    import rigcore.canvas as C
    stopped, status = [], {}

    def get(path, **kw):
        if path == "/conversations/search":
            return {"items": [_conv(SUBJECT, where=TREE), _conv(REVIEWER, {"reviewof": SUBJECT[:8]}, where=TREE)]}
        cid = path.rsplit("/", 1)[1]
        return dict(_conv(cid, where=TREE), execution_status=status.get(cid, "running"))
    monkeypatch.setattr(C, "oh_get", get)
    monkeypatch.setattr(C, "agent_control", lambda cid, action: (stopped.append(cid), status.__setitem__(cid, "paused")))
    monkeypatch.setattr(C.time, "sleep", lambda s: None)
    assert C.stop_before_removal(SUBJECT) is True
    assert stopped == [REVIEWER, SUBJECT]
    status.clear()
    stopped.clear()
    assert C.stop_before_removal(REVIEWER, children=False) is True and stopped == [REVIEWER]


def test_a_reviewer_that_will_not_stop_makes_the_answer_false(monkeypatch):
    import rigcore.canvas as C

    def get(path, **kw):
        if path == "/conversations/search":
            return {"items": [_conv(REVIEWER, {"reviewof": SUBJECT[:8]}, where=TREE)]}
        cid = path.rsplit("/", 1)[1]
        return dict(_conv(cid, where=TREE), execution_status="running" if cid == REVIEWER else "paused")
    monkeypatch.setattr(C, "oh_get", get)
    monkeypatch.setattr(C, "agent_control", lambda cid, action: None)
    assert C.stop_before_removal(SUBJECT, wait_s=0) is False


def test_the_panel_stops_the_reviewer_when_the_subject_is_abandoned_or_deleted(tmp_path, monkeypatch):
    rs = conftest.load_review_server(tmp_path)
    live = {SUBJECT: "running", REVIEWER: "running"}
    stopped = []
    items = [_conv(SUBJECT, where=TREE), _conv(REVIEWER, {"reviewof": SUBJECT[:8]}, where=TREE)]

    def canvas(path, **kw):
        if "search" in path:
            return {"items": items}
        cid = path.split("/")[3]
        return dict(_conv(cid, where=TREE), execution_status=live[cid])
    monkeypatch.setattr(rs, "canvas", canvas)
    monkeypatch.setattr(rs, "interrupt_room", lambda cid, timeout=120: (stopped.append(cid), live.__setitem__(cid, "paused")))
    monkeypatch.setattr(rs.time, "sleep", lambda s: None)
    assert rs.stop_room_before_removal(SUBJECT) is True
    assert stopped == [REVIEWER, SUBJECT]
    source = conftest.read_source(conftest.REVIEW_SERVER_PATH)
    release = source[source.index("def _release_stuck_room"):source.index("def _outofsteps_card_path")]
    assert release.index("stop_room_before_removal(cid, who=") < release.index('method="DELETE"'), "abandon and requeue stop before they delete"
    assert release.index("stop_room_before_removal(cid, who=") < release.index('_operator_mark(cid, "abandon" if park else "end")'), "the reviewers are stopped, then marked"


# ------------------------------------------------------------------------------------------ a reviewer of an ended subject
@pytest.fixture
def tree(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path, free_project=False)
    import rigcore.gate.tree as T
    return T


def _canvas(T, monkeypatch, known):
    def get(path, **kw):
        cid = path.rsplit("/", 1)[1]
        if cid not in known:
            raise RuntimeError("GET %s -> 404 not found" % path)
        return {"id": cid, "tags": {}, "workspace": {"working_dir": known[cid]}}
    monkeypatch.setattr(T._canvas, "oh_get", get)


def test_a_reviewer_of_an_abandoned_subject_may_not_run(tree, monkeypatch):
    _canvas(tree, monkeypatch, {})                                             # abandoning deletes the conversation
    ok, why = tree.room_may_run("r" * 32, {}, {"reviewof": SUBJECT})
    assert ok is False and "gone" in why


def test_a_reviewer_of_a_merged_closed_or_retired_subject_may_not_run(tree, monkeypatch):
    _canvas(tree, monkeypatch, {SUBJECT: "/x"})
    for key in ("merged", "closed", "retired"):
        monkeypatch.setattr(tree._records, "recall_goal", lambda cid, key=key: {key: True})
        ok, why = tree.room_may_run("r" * 32, {}, {"reviewof": SUBJECT})
        assert ok is False and key in why, key


def test_a_reviewer_whose_subject_tree_is_gone_may_not_run_and_a_live_one_may(tree, monkeypatch, tmp_path):
    _canvas(tree, monkeypatch, {SUBJECT: "/x"})
    monkeypatch.setattr(tree._records, "recall_goal", lambda cid: {})
    root = tmp_path / "projects"
    live = root / ".worktrees" / "7b328731" / "pie-js"
    live.mkdir(parents=True)
    (live / ".git").write_text("gitdir: x\n")
    gone = root / ".worktrees" / "12345678" / "pie-js"
    assert tree.room_may_run("r" * 32, {}, {"reviewof": SUBJECT}, local_dir=str(gone))[0] is False
    assert tree.room_may_run("r" * 32, {}, {"reviewof": SUBJECT}, local_dir=str(live)) == (True, "")
    assert tree.room_may_run("r" * 32, {}, {"reviewof": SUBJECT}, operator=True, local_dir=str(gone)) == (True, ""), "their own call"


def test_fail_closed_includes_reviewers(tree, monkeypatch):
    _canvas(tree, monkeypatch, {})
    acted = []
    monkeypatch.setattr(tree._canvas, "stop_before_removal", lambda cid, wait_s=10.0, children=True: acted.append(cid) or True)
    monkeypatch.setattr(tree._records, "mark_operator_stop", lambda cid, why: True)
    monkeypatch.setattr(tree._notify, "say_conv", lambda cid, text: None)
    monkeypatch.setattr(tree._notify, "say_all", lambda text: None)
    assert tree.fail_closed_child(REVIEWER, SUBJECT) is True and acted == [REVIEWER]
    assert tree.fail_closed_child(REVIEWER, SUBJECT) is False, "told and stopped once"
    assert tree.fail_closed_child("e" * 32, "") is False, "no subject: not a reviewer"


# ------------------------------------------------------------------------------------------ dead rooms hold nothing
def _projects(tmp_path, done=(), open_=()):
    tasks = tmp_path / "projects" / "libs" / "@foundation" / "docs" / "TASKS"
    (tasks / "done").mkdir(parents=True)
    for name in done:
        (tasks / "done" / (name + ".md")).write_text("---\nseverity: low\n---\n# t\n")
    for name in open_:
        (tasks / (name + ".md")).write_text("---\nseverity: low\n---\n# t\n")
    return str(tmp_path / "projects")


def test_a_finished_room_on_a_done_task_holds_nothing(tmp_path):
    import rigcore.admission as A
    root = _projects(tmp_path, done=["foundation-test-13"])
    why = A.room_holds_nothing_why({"review_verdict": "changes"}, {}, "libs/@foundation", "foundation-test-13", "", root)
    assert "done/" in why


def test_a_finished_room_awaiting_a_fix_round_on_an_open_task_still_holds(tmp_path):
    import rigcore.admission as A
    root = _projects(tmp_path, open_=["foundation-test-14"])
    held = {"review_verdict": "changes", "review_findings": "x", "branch": "task/b"}
    assert A.room_holds_nothing_why(held, {}, "libs/@foundation", "foundation-test-14", "", root) == ""
    alive = tmp_path / "projects" / ".worktrees" / "abcdef12" / "@foundation"
    alive.mkdir(parents=True)
    (alive / ".git").write_text("gitdir: x\n")
    assert A.room_holds_nothing_why(held, {}, "libs/@foundation", "foundation-test-14", str(alive), root) == ""


def test_a_closed_abandoned_or_treeless_room_holds_nothing(tmp_path):
    import rigcore.admission as A
    root = _projects(tmp_path, open_=["t"])
    for held in ({"closed": True}, {"merged": True}, {"retired": True}, {"abandoned": True}):
        assert A.room_holds_nothing_why(held, {}, "libs/@foundation", "t", "", root), held
    (tmp_path / "projects" / ".worktrees").mkdir()
    gone = str(tmp_path / "projects" / ".worktrees" / "12345678" / "@foundation")
    assert "tree" in A.room_holds_nothing_why({}, {}, "libs/@foundation", "t", gone, root)


def test_the_dispatcher_lock_and_the_panel_admission_read_one_predicate(tmp_path):
    root = _projects(tmp_path, done=["foundation-test-13"], open_=["foundation-test-14"])
    goals = tmp_path / "goals"
    goals.mkdir()
    ad = conftest.load_autodispatch(tmp_path, env={"AUTODISPATCH_GOAL_DIR": str(goals), "PROJECTS_ROOT": root})
    ad.PROJECTS_ROOT = root
    rows = [{"cid": "f7144cd6", "status": "idle", "project": "libs/@foundation", "task": "foundation-test-13"},
            {"cid": "89d20f2c", "status": "idle", "project": "libs/@foundation", "task": "foundation-test-14"}]
    busy, _troubled, _released, _errors = ad.project_locks(rows)
    assert [h["cid"] for h in busy["libs/@foundation"]] == ["89d20f2c"], "the room on the done task holds nothing"
    source = conftest.read_source(conftest.REVIEW_SERVER_PATH)
    assert source.count("_admission.room_holds_nothing_why(") >= 2, "the panel's admission asks the same predicate"


# ------------------------------------------------------------------------------------------ a reviewer is no overlap
def test_a_reviewer_whose_files_cannot_be_read_is_no_overlap(tmp_path, monkeypatch):
    ad = conftest.load_autodispatch(tmp_path)
    monkeypatch.setattr(ad, "task_named_paths", lambda project, task: ["src/a.js"])
    monkeypatch.setattr(ad, "room_branch_files", lambda project, branch, workdir="": None)
    reviewer = {"cid": "99b54456", "branch": "task/x", "workdir": "", "task": "t", "reviewer": True}
    writer = dict(reviewer, cid="7b328731", reviewer=False)
    assert ad.holding_overlap("pie-js", "t2", [reviewer]) == ""
    assert "could not be read" in ad.holding_overlap("pie-js", "t2", [writer])
    assert "could not be read" in ad.holding_overlap("pie-js", "t2", [reviewer, writer])
    monkeypatch.setattr(ad, "task_named_paths", lambda project, task: [])
    assert ad.holding_overlap("pie-js", "t2", [reviewer]) == "", "only a reviewer there: no overlap, whatever the task names"
