"""rigcore.superseded: an older attempt idle in error/paused behind a newer one is closed; nothing else is."""
import rigcore.superseded as sup

NOW = 1_800_000_000.0


def _stamp(hours_ago):
    import datetime
    return datetime.datetime.fromtimestamp(NOW - hours_ago * 3600, datetime.timezone.utc).isoformat()


def room(cid, status, created_h, updated_h, task="t1", project="p", **tags):
    return {"id": cid, "execution_status": status, "created_at": _stamp(created_h), "updated_at": _stamp(updated_h),
            "tags": dict({"task": task, "project": project}, **tags)}


def test_an_old_idle_attempt_behind_a_newer_one_is_a_candidate():
    rooms = [room("old11111", "error", 100, 90), room("new22222", "running", 10, 0)]
    assert [(r["id"], n) for r, n in sup.candidates(rooms, {}, NOW)] == [("old11111", "new22222")]


def test_only_error_and_paused_idle_past_the_setting_are_closed():
    rooms = [room("a1111111", "finished", 100, 90), room("b2222222", "running", 100, 90),
             room("c3333333", "error", 100, 5), room("n4444444", "running", 10, 0)]
    assert sup.candidates(rooms, {}, NOW) == []
    assert [r["id"] for r, _ in sup.candidates([room("c3333333", "paused", 100, 5), rooms[3]], {}, NOW, hours=4)] == ["c3333333"]


def test_the_newest_attempt_a_reviewer_another_task_and_marked_records_are_left_alone():
    rooms = [room("old11111", "error", 100, 90), room("new22222", "error", 10, 9),
             room("rev33333", "paused", 100, 90, reviewof="old11111"), room("oth44444", "paused", 100, 90, task="t2"),
             room("mrg55555", "paused", 100, 90), room("par66666", "paused", 100, 90), room("sup77777", "paused", 100, 90)]
    goals = {"mrg55555": {"merged": True}, "par66666": {"parked": "b"}, "sup77777": {"superseded_by": "x"}}
    assert sorted(r["id"] for r, _ in sup.candidates(rooms, goals, NOW)) == ["old11111"]


def test_close_marks_the_record_keeps_the_branch_and_revokes_the_key(monkeypatch):
    saved, outcomes, revoked = {}, [], []
    monkeypatch.setattr(sup._records, "save_goal", lambda cid, row: saved.update({cid: dict(row)}))
    monkeypatch.setattr(sup._records, "card_record_outcome", lambda *a, **k: outcomes.append(a))
    rooms = [room("old11111", "error", 100, 90), room("new22222", "running", 10, 0)]
    goals = {"old11111": {"task": "t1", "branch": "task/t1-old11111"}}
    closed, skipped = sup.run(rooms, goals, NOW, 24, lambda r: False, lambda cid: revoked.append(cid) or ["alias"], apply=True)
    assert closed == [("old11111", "t1", "new22222")] and not skipped and revoked == ["old11111"]
    assert saved["old11111"]["superseded_by"] == "new22222" and saved["old11111"]["parked"] == "task/t1-old11111"
    assert "branch" not in saved["old11111"] and outcomes


def test_a_tree_with_uncommitted_work_is_skipped_and_a_dry_run_writes_nothing(monkeypatch):
    monkeypatch.setattr(sup._records, "save_goal", lambda *a: (_ for _ in ()).throw(AssertionError("wrote")))
    rooms = [room("old11111", "error", 100, 90), room("dir22222", "paused", 100, 90, project="q"),
             room("new33333", "running", 10, 0), room("new44444", "running", 10, 0, project="q")]
    dirty = lambda r: r["id"] == "dir22222"                                        # noqa: E731
    closed, skipped = sup.run(rooms, {}, NOW, 24, dirty, lambda cid: [])
    assert closed == [("old11111", "t1", "new33333")] and skipped == [("dir22222", "t1", "new44444")]
