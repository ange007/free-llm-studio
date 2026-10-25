"""The bridge's stale-verdict auto-fix sweep (bridge.py `stale_changes_candidates` /
`sweep_stale_changes_verdicts` / `maybe_sweep_stale_changes_verdicts`).

Live incident (rig-bridge-2026-09-27-stale-sweep-defects): at 11:27:47 UTC the sweep started an
automatic fix round 1 on 0c6429f5, the broken-worktree legacy attempt of pie-js-15, while pie-js-12's
reviewer already had a live room on the same project. Fixed same-session by adding
`worktree_healthy()` (now `gate.tree.room_tree_ready`), `recommended_attempt_cids()` and `may_start()` to
`stale_changes_candidates()`'s own filter chain - each logs why a room passed or was skipped.
"""
import conftest


def _changes_row(**extra):
    row = {"branch": "task/x", "projects": ["demo-proj"], "task": "fix-thing",
           "worktree": "/workspace/.worktrees/r/demo-proj",
           "review_verdict": "changes", "review_findings": [{"text": "fix this"}]}
    row.update(extra)
    return row


def _tree_is(monkeypatch, ok, why="здорове"):
    """What `gate.tree.room_tree_ready` answers: a healthy or repaired tree, or one that cannot be repaired."""
    import rigcore.gate.tree as tree
    monkeypatch.setattr(tree, "room_tree_ready", lambda cid, row=None: (ok, why))


def _wire_room_status(bridge_module, statuses):
    """statuses: {cid: execution_status}."""
    bridge_module.oh_get = lambda endpoint, **params: (
        {"execution_status": statuses.get(endpoint.rsplit("/", 1)[-1])}
        if endpoint.startswith("/conversations/") else {})


def test_candidate_needs_a_changes_verdict_with_findings_and_no_round_yet(bridge, monkeypatch):
    bridge.module.recommended_attempt_cids = lambda: {}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    _tree_is(monkeypatch, True)
    _wire_room_status(bridge.module, {"already-rounded": "finished", "no-findings": "finished",
                                      "ok-verdict": "finished"})
    bridge.module.save_goal("already-rounded", _changes_row(auto_fix_rounds=1, rounds_split=1))
    bridge.module.save_goal("no-findings", _changes_row(review_findings=[]))
    bridge.module.save_goal("ok-verdict", _changes_row(review_verdict="ok"))
    candidates = bridge.module.stale_changes_candidates()
    assert candidates == []


def test_sweep_skips_a_broken_worktree(bridge, monkeypatch):
    cid = "broken-worktree-room"
    bridge.module.save_goal(cid, _changes_row(worktree="/workspace/.worktrees/%s/demo-proj" % cid))
    bridge.module.recommended_attempt_cids = lambda: {}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    _tree_is(monkeypatch, False, "cannot be repaired")
    _wire_room_status(bridge.module, {cid: "finished"})
    assert bridge.module.stale_changes_candidates() == []


def test_sweep_skips_a_superseded_or_non_recommended_attempt(bridge, monkeypatch):
    """0c6429f5's own shape: a legacy duplicate the panel does not recommend for its task."""
    outdated, recommended = "outdated-attempt", "recommended-attempt"
    bridge.module.save_goal(outdated, _changes_row())
    bridge.module.save_goal(recommended, _changes_row())
    bridge.module.recommended_attempt_cids = lambda: {"fix-thing": recommended}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    _tree_is(monkeypatch, True)
    _wire_room_status(bridge.module, {outdated: "finished", recommended: "finished"})
    candidates = bridge.module.stale_changes_candidates()
    assert [cid for cid, _row in candidates] == [recommended]


def test_sweep_skips_a_superseded_or_parked_attempt_directly(bridge, monkeypatch):
    cid = "superseded-room"
    bridge.module.save_goal(cid, _changes_row(superseded_by="winner-room"))
    bridge.module.recommended_attempt_cids = lambda: {}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    _tree_is(monkeypatch, True)
    _wire_room_status(bridge.module, {cid: "finished"})
    assert bridge.module.stale_changes_candidates() == []


def test_sweep_skips_a_project_with_a_live_room(bridge, monkeypatch):
    cid = "wants-a-round"
    bridge.module.save_goal(cid, _changes_row())
    bridge.module.recommended_attempt_cids = lambda: {}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (False, "busy")   # pie-js-12's reviewer, live
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    _tree_is(monkeypatch, True)
    _wire_room_status(bridge.module, {cid: "finished"})
    assert bridge.module.stale_changes_candidates() == []


def test_sweep_skips_a_room_still_mid_turn(bridge, monkeypatch):
    cid = "still-running"
    bridge.module.save_goal(cid, _changes_row())
    bridge.module.recommended_attempt_cids = lambda: {}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    _tree_is(monkeypatch, True)
    _wire_room_status(bridge.module, {cid: "running"})
    assert bridge.module.stale_changes_candidates() == []


def test_sweep_runs_once_for_a_valid_candidate_as_round_1(bridge, monkeypatch):
    cid = "valid-candidate"
    bridge.module.save_goal(cid, _changes_row())
    bridge.module.recommended_attempt_cids = lambda: {"fix-thing": cid}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    _tree_is(monkeypatch, True)
    _wire_room_status(bridge.module, {cid: "finished"})

    candidates = bridge.module.stale_changes_candidates()
    assert [c for c, _r in candidates] == [cid]

    delivered = []
    bridge.module.deliver_review = lambda cid_, branch, note, projects=None: delivered.append(cid_) or True
    bridge.module.project_policy = lambda projects: "auto-review"
    bridge.module.card_note = lambda cid_, text: None

    ran = bridge.module.sweep_stale_changes_verdicts()
    assert ran == 1
    assert delivered == [cid]
    row = bridge.module.recall_goal(cid)
    assert row["auto_fix_rounds"] == 1


def test_sweep_dry_run_lists_candidates_but_runs_nothing(bridge, monkeypatch):
    cid = "dry-run-candidate"
    bridge.module.save_goal(cid, _changes_row())
    bridge.module.recommended_attempt_cids = lambda: {}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    _tree_is(monkeypatch, True)
    _wire_room_status(bridge.module, {cid: "finished"})
    ran = bridge.module.sweep_stale_changes_verdicts(dry_run=True)
    assert ran == 1
    row = bridge.module.recall_goal(cid)
    assert row.get("auto_fix_rounds") is None, "a dry run must not actually spend a round"


def test_sweep_never_exceeds_two_rounds_via_auto_fix_round_cap(bridge, monkeypatch):
    """The sweep's own round accounting is auto_fix_round()'s (tested directly in
    test_auto_fix_loop.py); here the candidate list itself already excludes anything with a round on
    record (`if row.get('auto_fix_rounds'): continue`), so a room already at the cap never becomes a
    candidate a second time."""
    cid = "already-at-cap"
    bridge.module.save_goal(cid, _changes_row(auto_fix_rounds=2, rounds_split=1))
    bridge.module.recommended_attempt_cids = lambda: {}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    _tree_is(monkeypatch, True)
    _wire_room_status(bridge.module, {cid: "finished"})
    assert bridge.module.stale_changes_candidates() == []


def test_maybe_sweep_only_runs_once_per_hour(bridge, monkeypatch):
    calls = []
    bridge.module.sweep_stale_changes_verdicts = lambda dry_run=False: calls.append(1) or 0
    bridge.module._STALE_CHANGES_SWEPT_AT[0] = 0.0
    bridge.module.maybe_sweep_stale_changes_verdicts()
    bridge.module.maybe_sweep_stale_changes_verdicts()
    assert calls == [1], "a second call inside the same hour must not sweep again"


def test_a_room_whose_old_counter_was_only_hygiene_is_a_candidate_again(bridge, monkeypatch):
    """c19f5a55's shape, with the shared counter: a hygiene round set `auto_fix_rounds` to 1 and the review's `changes`
    was never handed to the room. No review fix round was ever sent (no `fix_rounds_history`), so the sweep takes it."""
    cid = "hygiene-only"
    bridge.module.save_goal(cid, _changes_row(auto_fix_rounds=1))
    bridge.module.recommended_attempt_cids = lambda: {}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    _tree_is(monkeypatch, True)
    _wire_room_status(bridge.module, {cid: "finished"})
    assert [c for c, _r in bridge.module.stale_changes_candidates()] == [cid]


def test_the_sweep_asks_room_tree_ready_which_repairs_instead_of_skipping(bridge, monkeypatch):
    """The sweep used to skip a broken tree forever (f63860d6, four times); it now asks `room_tree_ready`."""
    cid = "repaired"
    bridge.module.save_goal(cid, _changes_row())
    bridge.module.recommended_attempt_cids = lambda: {}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    asked = []
    import rigcore.gate.tree as tree
    monkeypatch.setattr(tree, "room_tree_ready", lambda c, row=None: asked.append(c) or (True, ""))
    _wire_room_status(bridge.module, {cid: "finished"})
    assert [c for c, _r in bridge.module.stale_changes_candidates()] == [cid] and asked == [cid]


def test_a_conflicting_branch_gets_its_round_only_once_the_rig_has_started_the_merge(bridge, monkeypatch):
    """rig-merge-2026-10-24: the round used to tell the room to merge the base (`deny-git-writes` refuses `git merge`). The rig starts the merge in
    the room's tree; the round names the files with markers and stays in the room (an open merge cannot move to a clean-round heir's tree)."""
    import rigcore.review.fixround as fixround
    cid = "conflicting-room"
    bridge.module.save_goal(cid, _changes_row())
    bridge.module.recommended_attempt_cids = lambda: {"fix-thing": cid}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (False, "demo-proj: conflicts with the base")
    _tree_is(monkeypatch, True)
    _wire_room_status(bridge.module, {cid: "finished"})
    delivered, heirs = [], []
    bridge.module.deliver_review = lambda cid_, branch, note, projects=None: delivered.append(note) or True
    bridge.module.project_policy = lambda projects: "auto-review"
    bridge.module.card_note = lambda cid_, text: None
    monkeypatch.setattr(fixround._hooks, "request_clean_round", lambda *a: heirs.append(a) or None)
    mark = {"state": "dirty"}
    monkeypatch.setattr(fixround._refresh, "reconcile_branch", lambda c, row: mark)
    assert bridge.module.sweep_stale_changes_verdicts() == 0 and delivered == [], "the merge could not be started now: no round asking the room for it"
    mark.update(state="marked", files=["app/a.php", "app/b.php"])
    assert bridge.module.sweep_stale_changes_verdicts() == 1
    assert "app/a.php, app/b.php" in delivered[0] and "rig has started the merge" in delivered[0] and "Merge the base" not in delivered[0]
    assert heirs == [], "the open merge stays in this room's tree"
