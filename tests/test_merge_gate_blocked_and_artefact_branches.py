"""The merge gate must not open on a room like 55e3c847 (task pie-js-25-the-desktop-e2e-suite-has-26-
standing-failures): its own outcome was `blocked` ("not solved"), and its branch held only two
auto-commits of Playwright artefacts (`test-results/`) and rebuilt `examples/*.js` bundles - yet it read
merge_ok=true, "чисто - нічого зайвого" and "Задача закрила план".

Three rules, each with the 55e3c847 shape and one real mergeable branch that stays mergeable:
  1. a room whose own outcome is blocked/partial/wrong-task is never merge_ok (merge_why names it);
  2. test-runner artefacts are hygiene junk;
  3. a branch whose only non-junk changes are generated bundles has no source change.
"""

ARTEFACT_ONLY = [
    "test-results/.last-run.json",
    "test-results/desktop-a-chromium/error-context.md",
    "test-results/desktop-b-chromium/error-context.md",
]
BUNDLE_ONLY = ARTEFACT_ONLY + ["examples/pie-core.js", "examples/pie-element.js"]
REAL_FIX = ["examples/pie-core.js", "packages/core/src/history.ts", "tests/history.test.ts"]


def _row(**extra):
    row = {"branch": "task/components-pie-js-pie-js-25-55e3c847", "projects": ["components/pie-js"],
           "review_ok": True, "review_rounds": 1, "test_green": True, "test_scope": "повний",
           "test_line": "components/pie-js: Tests: 492 passed"}
    row.update(extra)
    return row


def _wire(bridge, files):
    """Everything but the two rules under test passes; the branch's diff lists exactly `files`."""
    m = bridge.module
    m.validate_gate = lambda cid, row=None: (True, "ok")
    m.run_still_valid = lambda cid, row: (True, "")
    m.hygiene_gate = lambda cid, row=None: (True, "чисто")
    m.owner_merge_overlap = lambda projects, branch: (True, "no overlap")

    def fake_post(path, body, *a, **k):
        cmd = body.get("command", "")
        if "diff --name-only" in cmd:
            return {"stdout": "\n".join(files) + "\n===READIGNORE===\n"}
        return {"stdout": ""}
    m.oh_post = fake_post


def test_blocked_outcome_is_never_mergeable(bridge):
    cid = "gate-blocked-outcome"
    bridge.module.save_goal(cid, _row(outcome="blocked",
                                      outcome_note="the desktop suite still fails, not solved"))
    _wire(bridge, REAL_FIX)                    # even with a real source change and a green run
    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is False
    assert why.startswith("кімната сама каже: blocked"), why
    assert "not solved" in why


def test_partial_and_wrong_task_outcomes_block_and_done_does_not(bridge):
    _wire(bridge, REAL_FIX)
    for state in ("partial", "wrong-task"):
        cid = "gate-outcome-" + state
        bridge.module.save_goal(cid, _row(outcome=state))
        allowed, why = bridge.module.merge_allowed(cid)
        assert allowed is False and state in why, (state, why)
    bridge.module.save_goal("gate-outcome-done", _row(outcome="done"))
    assert bridge.module.merge_allowed("gate-outcome-done")[0] is True
    bridge.module.save_goal("gate-outcome-none", _row())
    assert bridge.module.merge_allowed("gate-outcome-none")[0] is True


def test_the_merge_card_does_not_claim_the_plan_was_closed(bridge):
    row = _row(outcome="blocked", outcome_note="not solved")
    assert "blocked" in bridge.module.room_outcome_blocks(row)
    assert bridge.module.room_outcome_blocks(_row(outcome="done")) == ""
    assert bridge.module.room_outcome_blocks(_row()) == ""


def test_test_runner_artefacts_are_hygiene_junk(bridge):
    lines = list(bridge.module.HYGIENE_JUNK_DEFAULT)
    hygiene = bridge.module
    for path in ("test-results/.last-run.json", "test-results/x/error-context.md",
                 "packages/a/playwright-report/index.html", "blob-report/r.zip", "coverage/lcov.info",
                 ".nyc_output/out.json", "packages/core/tsconfig.tsbuildinfo", "e2e/.last-run.json"):
        assert hygiene.path_is_junk(path, lines), path
    for path in ("src/results.ts", "packages/core/src/history.ts", "docs/test-results.md"):
        assert not hygiene.path_is_junk(path, lines), path


def test_artefact_only_branch_has_no_source_change(bridge):
    cid = "gate-artefacts-only"
    bridge.module.save_goal(cid, _row())
    _wire(bridge, ARTEFACT_ONLY)
    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is False
    assert "немає змін коду" in why, why


def test_bundle_only_branch_has_no_source_change(bridge):
    """55e3c847 itself: artefacts plus rebuilt examples/pie-core.js and pie-element.js."""
    cid = "gate-bundles-only"
    bridge.module.save_goal(cid, _row())
    _wire(bridge, BUNDLE_ONLY)
    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is False
    assert "немає змін коду" in why, why


def test_readignore_of_the_project_counts_as_generated(bridge):
    cid = "gate-readignore"
    bridge.module.save_goal(cid, _row())
    _wire(bridge, ["gen/schema.js"])
    plain = bridge.module.oh_post

    def with_readignore(path, body, *a, **k):
        if "diff --name-only" in body.get("command", ""):
            return {"stdout": "gen/schema.js\n===READIGNORE===\n# built\ngen/\n"}
        return plain(path, body)
    bridge.module.oh_post = with_readignore
    assert bridge.module.merge_allowed(cid)[0] is False


def test_a_real_source_fix_stays_mergeable(bridge):
    cid = "gate-real-fix"
    bridge.module.save_goal(cid, _row(outcome="done"))
    _wire(bridge, REAL_FIX)
    allowed, why = bridge.module.merge_allowed(cid)
    assert allowed is True, why
    assert "492 passed" in why


def test_an_unreadable_diff_does_not_block(bridge):
    """Unknown is not "no source change": a probe that answers nothing leaves the other gates in charge."""
    cid = "gate-unreadable"
    bridge.module.save_goal(cid, _row())
    _wire(bridge, [])
    assert bridge.module.merge_allowed(cid)[0] is True
