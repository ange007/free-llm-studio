"""automerge_conditions() (bridge.py): every gate an automatic merge must clear, on fixture room
records - the gate itself (merge_allowed), the stricter automerge-only verdict check (ok, no
overrule, nothing above minor), a clean merge-tree, no overlap between the branch's own files and the
owner's uncommitted work, the diff's own size/path and key-shape scans, and - when the project ships a
demo - that its preview actually came up.

Every sub-check this function calls is itself real, live code (`merge_tree_clean`, `owner_merge_overlap`,
`automerge_diff_check`, `automerge_key_shape_check`, `project_demo`, `card_load`) - monkeypatched here
to controlled answers so this test is about `automerge_conditions`' own wiring of them, not a
re-verification of each one (which would belong in its own test - `owner_merge_overlap` has its own in
`test_merge_gate.py`).
"""


def _wire_all_pass(bridge_module, *, findings=None, demo_project=None, preview_up=True):
    bridge_module.merge_tree_clean = lambda projects, branch: (True, "clean")
    bridge_module.owner_merge_overlap = lambda projects, branch: (True, "no overlap")
    bridge_module.automerge_diff_check = lambda projects, branch, cid=None: (True, "small enough")
    bridge_module.automerge_key_shape_check = lambda projects, branch: (True, "no keys")
    bridge_module.project_demo = lambda project, row=None: demo_project if project == demo_project else None
    bridge_module.card_load = lambda cid: {"preview": {"state": "up" if preview_up else "building"}}


def _row(**extra):
    row = {"branch": "task/x", "projects": ["demo-project"], "review_ok": True, "review_rounds": 1,
           "review_verdict": "ok", "test_green": True, "test_head": None, "test_scope": "повний"}
    row.update(extra)
    return row


def test_all_conditions_pass(bridge):
    cid = "auto-all-pass"
    bridge.module.save_goal(cid, _row())
    bridge.module.merge_allowed = lambda cid: (True, "green")
    _wire_all_pass(bridge.module)
    ok, checks = bridge.module.automerge_conditions(cid)
    assert ok is True
    assert all(passed for _n, passed, _d in checks)


def test_merge_gate_failure_fails_the_whole_thing(bridge):
    cid = "auto-gate-fail"
    bridge.module.save_goal(cid, _row())
    bridge.module.merge_allowed = lambda cid: (False, "red run")
    _wire_all_pass(bridge.module)
    ok, checks = bridge.module.automerge_conditions(cid)
    assert ok is False
    gate_check = next(c for c in checks if c[0] == "прогін і рев'ю (ворота)")
    assert gate_check[1] is False


def test_overruled_verdict_fails_automerges_stricter_check(bridge):
    """merge_allowed() alone does not see an overruled verdict - automerge_conditions()'s own,
    stricter check does (a human overrode the reviewer to let a manual merge through; that must not
    silently also authorize the *automatic* path)."""
    cid = "auto-overruled"
    bridge.module.save_goal(cid, _row(review_overruled=True))
    bridge.module.merge_allowed = lambda cid: (True, "green")
    _wire_all_pass(bridge.module)
    ok, checks = bridge.module.automerge_conditions(cid)
    assert ok is False
    verdict_check = next(c for c in checks if c[0] == "вердикт для автозлиття")
    assert verdict_check[1] is False


def test_major_finding_fails_the_stricter_check_even_with_verdict_ok(bridge):
    cid = "auto-major-finding"
    bridge.module.save_goal(cid, _row(review_findings=[{"severity": "major", "text": "leaks a key"}]))
    bridge.module.merge_allowed = lambda cid: (True, "green")
    _wire_all_pass(bridge.module)
    ok, checks = bridge.module.automerge_conditions(cid)
    assert ok is False


def test_dirty_merge_tree_fails(bridge):
    cid = "auto-dirty-tree"
    bridge.module.save_goal(cid, _row())
    bridge.module.merge_allowed = lambda cid: (True, "green")
    _wire_all_pass(bridge.module)
    bridge.module.merge_tree_clean = lambda projects, branch: (False, "conflicts in shared.py")
    ok, checks = bridge.module.automerge_conditions(cid)
    assert ok is False
    tree_check = next(c for c in checks if c[0] == "git merge-tree")
    assert tree_check[1] is False


def test_owner_overlap_fails_automerge(bridge):
    """rig-bridge-writeup-2026-09-28: the owner's own uncommitted work overlapping a file the branch
    touches still fails automerge - it just no longer fails on the mere presence of *any* dirt."""
    cid = "auto-owner-overlap"
    bridge.module.save_goal(cid, _row())
    bridge.module.merge_allowed = lambda cid: (True, "green")
    _wire_all_pass(bridge.module)
    bridge.module.owner_merge_overlap = lambda projects, branch: (
        False, "злиття торкається файлів, які ти змінив і не закомітив: demo-project: app/foo.py")
    ok, checks = bridge.module.automerge_conditions(cid)
    assert ok is False
    overlap_check = next(c for c in checks if c[0] == "перетин з незакоміченим")
    assert overlap_check[1] is False


def test_demo_project_needs_its_preview_up(bridge):
    cid = "auto-demo-not-up"
    bridge.module.save_goal(cid, _row())
    bridge.module.merge_allowed = lambda cid: (True, "green")
    _wire_all_pass(bridge.module, demo_project="demo-project", preview_up=False)
    ok, checks = bridge.module.automerge_conditions(cid)
    assert ok is False
    preview_check = next(c for c in checks if c[0].startswith("прев'ю"))
    assert preview_check[1] is False


def test_demo_project_with_preview_up_passes(bridge):
    cid = "auto-demo-up"
    bridge.module.save_goal(cid, _row())
    bridge.module.merge_allowed = lambda cid: (True, "green")
    _wire_all_pass(bridge.module, demo_project="demo-project", preview_up=True)
    ok, checks = bridge.module.automerge_conditions(cid)
    assert ok is True


# --------------------------------------------------------------------------------------------------
# rig-bridge-2026-09-29 (operator addendum, item 3c): preview_merge_check() - "up" is not the only
# state that should let a merge through. Measured live: pie-js-17's preview read `failed`,
# poster-gen's read `expired` - neither says the branch's code is broken, and neither used to go
# anywhere on its own.

def test_preview_merge_check_up_passes(bridge):
    bridge.module.save_goal("pv-up", {"branch": "task/x"})
    bridge.module.card_load = lambda cid: {"preview": {"state": "up"}}
    ok, why = bridge.module.preview_merge_check("pv-up", "demo-project")
    assert ok is True and why == "up"


def test_preview_merge_check_expired_same_head_passes(bridge):
    bridge.module.save_goal("pv-expired", {"branch": "task/x"})
    bridge.module.branch_head = lambda cid, project: "deadbeef"
    bridge.module.card_load = lambda cid: {"preview": {"state": "expired", "head": "deadbeef"}}
    ok, why = bridge.module.preview_merge_check("pv-expired", "demo-project")
    assert ok is True, why


def test_preview_merge_check_expired_different_head_blocks(bridge):
    """The head moved since the last preview - "the same code already proved it builds" no longer
    applies, so this must not pass on the old head's proof alone."""
    bridge.module.save_goal("pv-expired-moved", {"branch": "task/x"})
    bridge.module.branch_head = lambda cid, project: "newhead1"
    bridge.module.card_load = lambda cid: {"preview": {"state": "expired", "head": "deadbeef"}}
    ok, _why = bridge.module.preview_merge_check("pv-expired-moved", "demo-project")
    assert ok is False


def test_preview_merge_check_failed_rebuilds_once_and_passes(bridge):
    bridge.module.save_goal("pv-failed-fixed", {"branch": "task/x"})
    bridge.module.branch_head = lambda cid, project: "headnow"
    calls = []
    store = {"preview": {"state": "failed", "head": "oldhead"}}

    def fake_card_load(cid):
        return store

    def fake_preview_set(cid, state, extra=None, drop=()):
        calls.append((state, extra))
        store["preview"] = dict(store["preview"], state=state, **(extra or {}))

    def fake_build_preview(cid):
        store["preview"]["state"] = "up"

    bridge.module.card_load = fake_card_load
    bridge.module._preview_set = fake_preview_set
    bridge.module.card_build_preview = fake_build_preview
    ok, why = bridge.module.preview_merge_check("pv-failed-fixed", "demo-project")
    assert ok is True, why
    assert "перезбірки" in why
    assert calls and calls[0][1] == {"rebuild_tried_head": "headnow"}


def test_preview_merge_check_failed_rebuild_still_fails_and_is_not_retried_again(bridge):
    bridge.module.save_goal("pv-failed-stuck", {"branch": "task/x"})
    bridge.module.branch_head = lambda cid, project: "headnow"
    store = {"preview": {"state": "failed", "head": "oldhead"}}
    builds = []

    def fake_card_load(cid):
        return store

    def fake_preview_set(cid, state, extra=None, drop=()):
        store["preview"] = dict(store["preview"], state=state, **(extra or {}))

    def fake_build_preview(cid):
        builds.append(1)
        store["preview"]["state"] = "failed"       # rebuild attempted, still broken

    bridge.module.card_load = fake_card_load
    bridge.module._preview_set = fake_preview_set
    bridge.module.card_build_preview = fake_build_preview
    ok1, _why1 = bridge.module.preview_merge_check("pv-failed-stuck", "demo-project")
    assert ok1 is False
    assert len(builds) == 1
    # a second call for the SAME head must not rebuild again - `rebuild_tried_head` already matches.
    ok2, why2 = bridge.module.preview_merge_check("pv-failed-stuck", "demo-project")
    assert ok2 is False
    assert len(builds) == 1, "must not rebuild twice for the same head"
    assert why2 == "failed"


def test_preview_merge_check_building_state_still_blocks(bridge):
    bridge.module.save_goal("pv-building", {"branch": "task/x"})
    bridge.module.card_load = lambda cid: {"preview": {"state": "building"}}
    ok, _why = bridge.module.preview_merge_check("pv-building", "demo-project")
    assert ok is False
