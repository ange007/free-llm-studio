"""After rooms of a task were rejected the rig decides by what the rooms have in common (`rigcore.common.attempts`), not by counting to six
(live 2026-10-18: pie-js-42 "6 rooms were opened ... edit the task file", pie-js-32-s2 burned rooms until every rung rejected it; a room is ~68 M tokens).

escalate  the same finding came back and no room ran above its own lane: the next room starts on the strong lane, once;
split     the findings sit in many files and the splitter CAN cut the task (a task or a stage, not a stage of a stage, not run_whole, not split, no
          stage-0 carry); since 2026-10-24 also the same finding after the strong lane, or the backstop count, while the task can be cut;
park      the same, for a task that cannot be cut: the owner is told which findings repeated and what was tried;
and only rooms that WORKED count (a reviewer, a duplicate, a room the rig removed before it ran are no attempt), and an heir's carried review,
findings and lanes are its predecessor's evidence, never a second room raising them.
"""
import json

import conftest
import pytest

from rigcore.common import attempts, editsig, parked, roomburn


@pytest.fixture(autouse=True)
def _two_cuts():
    """These tests hold the re-split of a stage: the depth bound of two cuts (`lifecycle.cut_depth_max` = 2). The default is one cut since 2026-11-20
    (tests/test_split_rules_2026_11_20.py)."""
    conftest.pin_setting("lifecycle.cut_depth_max", 2)

LATER = 4102444800.0
WHOLE = "---\nid: t-1\nacceptance: x\n---\n# T\n\nDo it.\n"


def finding(where, what, severity="major", **extra):
    return dict({"where": where, "what": what, "severity": severity}, **extra)


def room(cid, created, findings, lane="code", verdict="changes", task="t-1", **extra):
    row = {"_cid": cid, "task": task, "project": "libs/x", "created": created, "review_verdict": verdict, "review_findings": list(findings),
           "review_rounds_history": [{"round": 1, "at": LATER, "verdict": verdict, "findings": list(findings)}],
           "model_ladder": {"own": "code", "lanes": ["code", "strong"]}, "model_failures": {lane: 1}}
    row.update(extra)
    return row


KEY = finding("src/doc.ts:40", "paintStack computes the lowerStackKey from this.objects but paints the passed slice")
KEY2 = finding("src/doc.ts:210", "the lowerStackKey is computed from this.objects, not the slice that paintStack paints")
SPREAD = [finding("src/f%d.ts:1" % i, "unrelated problem number %d in this module" % i) for i in range(4)]


def repo(tmp_path, text=WHOLE, task="t-1", stages=()):
    """A projects root with the task file under libs/x (and stage files), for the answers that need to know the task can be cut."""
    tasks = tmp_path / "libs" / "x" / "docs" / "TASKS"
    tasks.mkdir(parents=True, exist_ok=True)
    (tasks / (task + ".md")).write_text(text, encoding="utf-8")
    for name in stages:
        (tasks / (name + ".md")).write_text("---\nid: %s\n---\nx\n" % name, encoding="utf-8")
    return str(tmp_path)


def decide_rows(rows, task="t-1", after=2, root=""):
    return parked.attempt_decision(rows, "libs/x", task, after=after, root=root)


def two_spread():
    return [room("a", "2026-10-01T00:00:00Z", SPREAD[:2]), room("b", "2026-10-02T00:00:00Z", SPREAD[2:])]


# ------------------------------------------------------------------------------------------------------ the evidence

def test_one_rejected_room_decides_nothing_the_ladder_alone_moves_the_next_one():
    assert decide_rows([room("a", "2026-10-01T00:00:00Z", [KEY])])["action"] == "continue"


def test_the_same_finding_in_two_rooms_on_the_own_lane_escalates_once_with_those_findings():
    rows = [room("a", "2026-10-01T00:00:00Z", [KEY]), room("b", "2026-10-02T00:00:00Z", [KEY2])]       # worded differently, same file and words
    got = decide_rows(rows)
    assert got["action"] == "escalate" and got["lane"] == "strong" and [x["where"] for x in got["findings"]] == [KEY2["where"]]
    assert "strong" in got["why"] and "src/doc.ts" in got["why"]


def test_escalation_is_not_offered_when_a_room_already_ran_on_the_strong_lane_or_a_third_room_failed():
    rows = [room("a", "2026-10-01T00:00:00Z", [KEY]), room("b", "2026-10-02T00:00:00Z", [KEY2], lane="strong")]
    got = decide_rows(rows)
    assert got["action"] == "park", "the stronger lane returned the same finding: nobody else can fix it"
    assert "a, b" in got["why"] and "code, strong" in got["why"] and "src/doc.ts" in got["why"] and "edit the task file" not in got["why"]
    three = rows[:1] + [room("b", "2026-10-02T00:00:00Z", [KEY2]), room("c", "2026-10-03T00:00:00Z", [KEY])]
    assert decide_rows(three)["action"] == "park", "an escalation is offered for the room right after the decision point only"


def test_findings_spread_over_many_files_split_a_task_that_can_be_cut(tmp_path):
    got = decide_rows(two_spread(), root=repo(tmp_path))
    assert got["action"] == "split" and "src/f3.ts" in got["why"]


def test_a_task_that_cannot_be_cut_is_never_told_to_split_and_the_backstop_parks_it(tmp_path):
    rows = two_spread()
    assert decide_rows(rows)["action"] == "continue", "no root: nobody knows it can be cut"
    cases = {
        "run_whole": repo(tmp_path / "w", WHOLE.replace("acceptance: x", "acceptance: x\nrun_whole: yes")),
        "already split": repo(tmp_path / "s", stages=["t-1-s1-the-first"]),
        "says split": repo(tmp_path / "b", WHOLE.replace("acceptance: x", "acceptance: x\nblocked_on: split into stages: t-1-s1")),
        "carries a stage 0": repo(tmp_path / "c", WHOLE.replace("acceptance: x", "acceptance: x\ncarried_from: t-0")),
        "is a stage 0": repo(tmp_path / "z", WHOLE.replace("acceptance: x", "acceptance: x\ncheck_expect: runs")),
        "no file": str(tmp_path / "nothing"),
    }
    for why, root in cases.items():
        assert decide_rows(rows, root=root)["action"] == "continue", why
        assert parked.cut_possible(root, "libs/x", "t-1") is False, why
    third = rows + [room("c", "2026-10-03T00:00:00Z", [finding("src/g.ts:1", "a third unrelated thing in another file")])]
    for why, root in cases.items():
        assert decide_rows(third, root=root)["action"] == "park", "%s: the third failed room parks it" % why
    monkey = pytest.MonkeyPatch()
    try:
        monkey.setenv("AUTODISPATCH_SPLIT", "off")
        assert decide_rows(rows, root=repo(tmp_path / "ok"))["action"] == "continue", "the splitter is switched off"
    finally:
        monkey.undo()
    assert decide_rows(rows, root=repo(tmp_path / "ok"))["action"] == "split"


def test_a_stage_is_cut_once_more_and_a_stage_of_a_stage_never(tmp_path):
    stage = "t-1-s2-the-step"
    rows = [dict(r, task=stage) for r in two_spread()]
    root = repo(tmp_path, task=stage)
    assert decide_rows(rows, task=stage, root=root)["action"] == "split", "owner, 2026-10-24: a stage whose rooms burned is cut smaller"
    assert parked.cut_possible(root, "libs/x", stage) is True
    deeper = stage + "-s1-a-part"
    rows = [dict(r, task=deeper) for r in two_spread()]
    root = repo(tmp_path / "deep", task=deeper)
    assert decide_rows(rows, task=deeper, root=root)["action"] == "continue"
    assert parked.cut_possible(root, "libs/x", deeper) is False, "the bound: a stage of a stage is never cut again"


def test_the_owner_hold_keeps_the_backstop_when_the_ladder_says_split_but_the_cut_cannot_happen(tmp_path):
    state = {"rung": "split", "lane": "", "why": "every rung rejected the task", "at": LATER, "rejections": 2}
    rows = [room(c, "2026-10-0%dT00:00:00Z" % i, [finding("src/f%d.ts:1" % i, "thing %d is wrong here" % i)], ladder_state=state) for i, c in enumerate("abc", 1)]
    whole = repo(tmp_path / "ok")
    assert parked.owner_hold_detail(rows, {}, "libs/x", "t-1", None, root=whole) == ("", ""), "it can be cut: the dispatcher cuts it"
    stuck = repo(tmp_path / "w", WHOLE.replace("acceptance: x", "acceptance: x\nrun_whole: yes"))
    kind, why = parked.owner_hold_detail(rows, {}, "libs/x", "t-1", None, root=stuck)
    assert kind == "rejected", "run_whole: the cut is impossible, so the plain count of rejected rooms holds the task"


def test_different_small_findings_continue_one_lane_up_until_the_third_room_then_the_owner_is_asked_with_the_last_findings():
    a = room("a", "2026-10-01T00:00:00Z", [finding("src/a.ts:1", "rename the exported helper everywhere")])
    b = room("b", "2026-10-02T00:00:00Z", [finding("src/b.ts:1", "missing null check before the lookup")])
    got = decide_rows([a, b])
    assert got["action"] == "continue" and got["lane"] == "strong", "never the same lane as the room that failed"
    assert [x["where"] for x in got["findings"]] == ["src/b.ts:1"]
    c = room("c", "2026-10-03T00:00:00Z", [finding("src/c.ts:1", "the test asserts the wrong unit")], lane="strong")
    got = decide_rows([a, b, c])
    assert got["action"] == "park" and "the test asserts the wrong unit" in got["why"]


def test_the_setting_moves_the_decision_point_and_the_backstop_with_it(monkeypatch):
    import rigcore.common.settings as S
    rows = [room("a", "2026-10-01T00:00:00Z", [KEY]), room("b", "2026-10-02T00:00:00Z", [KEY2])]
    assert decide_rows(rows, after=3)["action"] == "continue", "decide after three rooms: two are not enough yet"
    monkeypatch.setattr(S, "get", lambda key, project=None: 4)
    assert attempts.decide_after() == 4 and attempts.backstop() == 5
    other = [room(c, "2026-10-0%dT00:00:00Z" % i, [finding("src/f%d.ts:1" % i, "thing %d is wrong here" % i)]) for i, c in enumerate("abcd", 1)]
    assert parked.attempt_decision(other, "libs/x", "t-1")["action"] == "continue", "four failed rooms: below the backstop of five"
    assert parked.rejected_hold(other, "libs/x", "t-1") is None, "the plain count follows the setting too"
    assert parked.attempt_decision(other + [room("e", "2026-10-05T00:00:00Z", [finding("src/z.ts:1", "fifth thing")])], "libs/x", "t-1")["action"] == "park"
    same = [dict(room(c, "2026-10-0%dT00:00:00Z" % i, [KEY]), model_failures={}) for i, c in enumerate("abcd", 1)]
    assert parked.attempt_decision(same, "libs/x", "t-1")["action"] == "escalate", "the escalation stays reachable with a later decision point"


def test_minor_findings_are_no_evidence():
    nits = [room("a", "2026-10-01T00:00:00Z", [dict(KEY, severity="minor")]), room("b", "2026-10-02T00:00:00Z", [dict(KEY2, severity="nit")])]
    assert decide_rows(nits)["action"] == "continue"


def test_the_same_finding_means_the_same_content_not_a_shared_stopword():
    a = attempts.facts(room("a", "2026-10-01T00:00:00Z", [finding("src/doc.ts:1", "the value is not the same as that one")]), None, True)["findings"]
    b = attempts.facts(room("b", "2026-10-02T00:00:00Z", [finding("src/doc.ts:9", "this function should check the null value there")]), None, True)["findings"]
    assert not attempts.same_issue(a[0], b[0]), "stopwords and short words are not content"
    one = attempts.facts(room("a", "x", [finding("src/doc.ts:1", "cache key ignores the viewport zoom")]), None, True)["findings"][0]
    two = attempts.facts(room("b", "x", [finding("src/doc.ts:2", "viewport zoom is missing from the cache key")]), None, True)["findings"][0]
    assert attempts.same_issue(one, two), "three content words in common (cache, viewport, zoom)"
    other_file = dict(two, file="src/other.ts")
    assert not attempts.same_issue(one, other_file)
    long = attempts.facts(room("a", "x", [finding("src/doc.ts:1", "alpha beta gamma delta epsilon zeta eta theta")]), None, True)["findings"][0]
    short = attempts.facts(room("b", "x", [finding("src/doc.ts:1", "alpha beta")]), None, True)["findings"][0]
    assert not attempts.same_issue(long, short), "a short finding inside a long one is not the same issue (union, not the shorter, is the denominator)"
    hashed = dict(one, what="entirely different words", hash=one["hash"])
    assert attempts.same_issue(one, hashed), "the arbiter's hash agrees"


# ---------------------------------------------------- an heir's carried record is not a second room raising the finding

def carried_heir(cid="b", created="2026-10-02T00:00:00Z", **extra):
    """A ceiling-cut heir of room `a`: it holds only what it was carried - the findings, the rounds (older than itself), the ladder."""
    row = {"_cid": cid, "task": "t-1", "project": "libs/x", "created": created, "inherit_of": "a", "ceiling_cut": True,
           "review_verdict": "changes", "review_findings": [KEY],
           "review_rounds_history": [{"round": 1, "at": 1000.0, "verdict": "changes", "findings": [KEY]}],
           "model_ladder": {"own": "code", "lanes": ["code", "strong"]}, "model_failures": {"code": 1, "strong": 1},
           "model_switches": [{"at": 1500.0, "from": "code", "to": "strong"}], "fix_rounds_history": [{"round": 1, "lane": "strong", "at": 1600.0}]}
    row.update(extra)
    return row


def test_a_ceiling_cut_heir_without_a_review_of_its_own_is_not_a_second_room_with_the_same_finding():
    first = room("a", "2026-10-01T00:00:00Z", [KEY], lane="strong")
    heir = carried_heir()
    facts = attempts.facts(heir, parked._own_rounds(heir), parked.has_own_review(heir))
    assert facts["findings"] == [] and facts["lanes"] == [], "carried findings and lanes are the predecessor's, not the heir's"
    got = decide_rows([first, heir])
    assert got["action"] == "continue", "two rooms but one of them never had a verdict: no false park, no repeat"


def test_an_heirs_lanes_are_only_the_entries_dated_after_it_was_made():
    heir = carried_heir(model_switches=[{"at": 1500.0, "from": "code", "to": "strong"}, {"at": LATER, "from": "strong", "to": "last-chance"}],
                        fix_rounds_history=[{"round": 1, "lane": "strong", "at": 1600.0}])
    assert attempts.lanes_run(heir) == ["last-chance"]
    assert attempts.lanes_run(dict(heir, inherit_of="")) == ["code", "strong", "last-chance"], "a room nobody inherited from owns its undated record"


def test_an_heirs_own_rejected_review_counts_and_its_carried_round_does_not():
    first = room("a", "2026-10-01T00:00:00Z", [KEY2])
    own = {"round": 2, "at": LATER, "verdict": "changes", "findings": [KEY]}
    heir = carried_heir(ceiling_cut=False, review_rounds_history=carried_heir()["review_rounds_history"] + [own])
    assert parked.has_own_review(heir) and parked.rejected_by_review(heir)
    got = decide_rows([first, heir])
    assert got["action"] == "escalate" and [x["where"] for x in got["findings"]] == [KEY["where"]]


def test_a_carried_verdict_is_not_a_rejection_of_the_heir_but_a_carried_bare_verdict_of_a_plain_room_is():
    assert parked.has_own_review(carried_heir()) is False
    assert parked.rejected_by_review(carried_heir()) is False
    assert parked.has_own_review({"review_verdict": "changes", "created": "2026-10-01T00:00:00Z"}) is True


def test_the_stale_changes_sweep_does_not_start_a_round_on_an_heirs_carried_verdict(bridge, monkeypatch):
    import rigcore.gate.tree as tree
    monkeypatch.setattr(tree, "room_tree_ready", lambda cid, row=None: (True, "ok"))
    bridge.module.recommended_attempt_cids = lambda: {}
    bridge.module.may_start = lambda projects, task, replaces="", grant=True, **kw: (True, "")
    bridge.module.merge_tree_clean = lambda projects, branch: (True, "clean")
    bridge.module.oh_get = lambda endpoint, **params: {"execution_status": "finished"}
    base = {"branch": "task/x", "projects": ["demo-proj"], "task": "fix-thing", "worktree": "/workspace/.worktrees/r/demo-proj",
            "review_verdict": "changes", "review_findings": [{"text": "fix this"}], "created": "2026-10-02T00:00:00Z"}
    bridge.module.save_goal("heir-carried", dict(base, inherit_of="pred", review_rounds_history=[{"round": 1, "at": 1000.0, "verdict": "changes"}]))
    bridge.module.save_goal("plain-room", dict(base, task="other-thing"))
    candidates = bridge.module.stale_changes_candidates()
    assert [cid for cid, _row in candidates] == ["plain-room"], "the heir's findings are in its brief; its carried `changes` starts no round"


# ------------------------------------------------------------------------------------------ the pie-js-32-s2 sequence

def test_pie_js_32_s2_a_park_made_on_carried_counts_lifts_when_the_heirs_own_review_is_ok(tmp_path):
    """725be743 rejected once; its heir ad90de1a carried the verdict and the counts, was cut by the calls ceiling and the ladder parked the stage;
    the heir's own review then landed ok."""
    stage = "t-1-s2-cache-paint-stack"
    pred = room("725be743", "2026-10-16T03:31:38Z", [KEY], task=stage, review_rounds_history=[{"round": 1, "at": 1792160028.0, "verdict": "changes", "findings": [KEY]}])
    park_at = 1792293480.0
    heir = carried_heir("ad90de1a", "2026-10-17T23:43:42Z", task=stage, inherit_of="725be743", review_rounds_history=[
        {"round": 1, "at": 1792160028.0, "verdict": "changes", "findings": [KEY]}])
    parks = {"libs/x/%s" % stage: {"kind": "ladder", "why": "every rung rejected this stage", "cid": "ad90de1a", "branch": "task/b", "at": park_at}}
    kind, why = parked.owner_hold_detail([pred, heir], parks, "libs/x", stage, None)
    assert kind == "ladder", "while the heir has no verdict of its own the park stands"
    approved = dict(heir, review_verdict="ok", review_ok=True, review_rounds_history=heir["review_rounds_history"] + [
        {"round": 2, "at": park_at + 3900.0, "verdict": "ok", "findings": []}])
    assert parked.owner_hold_detail([pred, approved], parks, "libs/x", stage, None) == ("", ""), "its own review is ok after the park: lifted"
    early = dict(heir, review_verdict="ok", review_rounds_history=heir["review_rounds_history"] + [{"round": 2, "at": park_at - 10.0, "verdict": "ok"}])
    assert parked.owner_hold_detail([pred, early], parks, "libs/x", stage, None)[0] == "ladder", "an approval from before the park does not lift it"
    other = {"libs/x/%s" % stage: dict(parks["libs/x/%s" % stage], kind="red_gate_same")}
    assert parked.owner_hold_detail([pred, approved], other, "libs/x", stage, None)[0] == "red_gate_same", "only the ladder's own parks lift this way"


def test_only_a_clear_since_the_owner_cleared_the_task_counts(tmp_path):
    root = repo(tmp_path, WHOLE + "cleared_on: 2026-10-17\n".replace("\n", "\n", 1))
    rows = [room("a", "2026-10-10T00:00:00Z", [KEY]), room("b", "2026-10-11T00:00:00Z", [KEY2])]
    assert decide_rows(rows)["action"] == "escalate"
    since = parked._parks_epoch("2026-10-12T00:00:00")
    assert parked.attempt_decision(rows, "libs/x", "t-1", since=since)["action"] == "continue", "rooms before the owner's clearing are history"
    assert parked.cleared_since(str(tmp_path / "snaps"), str(tmp_path), "libs/x", "never") is None
    assert root


# ------------------------------------------------------------------------------------------ only real attempts count

def test_only_rooms_that_worked_are_attempts():
    ok = room("a", "2026-10-01T00:00:00Z", [KEY])
    reviewer = dict(room("r", "2026-10-01T01:00:00Z", [KEY]), review_of="a")
    duplicate = {"_cid": "d", "task": "t-1", "project": "libs/x", "created": "2026-10-01T02:00:00Z"}          # made and removed: no work, no review
    killed = {"_cid": "k", "task": "t-1", "project": "libs/x", "created": "2026-10-01T03:00:00Z", "inherit_of": "a"}
    assert [r["_cid"] for r in parked.real_attempts([ok, reviewer, duplicate, killed], "libs/x", "t-1")] == ["a"]
    committed = dict(duplicate, _cid="w", checkpoint_heads=["abc"])
    assert [r["_cid"] for r in parked.real_attempts([ok, duplicate, committed], "libs/x", "t-1")] == ["a", "w"]
    assert decide_rows([ok, reviewer, duplicate, killed])["action"] == "continue", "one real room: nothing to decide yet"


def test_a_room_the_rig_removed_before_it_ran_gives_its_version_count_back(tmp_path):
    folder = str(tmp_path)
    editsig.observe(folder, "p", "t", "sig", now=1)
    editsig.note_room(folder, "p", "t")
    editsig.note_room(folder, "p", "t")
    editsig.unnote_room(folder, "p", "t")
    assert editsig.read_sig_store(folder)["p/t"]["rooms"] == 1
    editsig.unnote_room(folder, "p", "t")
    editsig.unnote_room(folder, "p", "t")
    assert editsig.read_sig_store(folder)["p/t"]["rooms"] == 0, "never below zero"
    assert editsig.unnote_room(folder, "p", "never-seen") in (False, None, True)


def test_handover_burn_of_an_infra_room_gives_the_count_back(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.handover as H
    monkeypatch.setattr(H._config, "SNAP_DIR", str(tmp_path))
    editsig.observe(str(tmp_path), "libs/x", "t-1", "sig", now=1)
    editsig.note_room(str(tmp_path), "libs/x", "t-1")
    H._burn("empty", "heir0000", "parent00", {"task": "t-1"}, ["libs/x"], infra=True)
    assert editsig.read_sig_store(str(tmp_path))["libs/x/t-1"]["rooms"] == 0
    assert roomburn.opened_since(roomburn.read(str(tmp_path)), "libs/x", "t-1", 0) == 0
    editsig.note_room(str(tmp_path), "libs/x", "t-1")
    H._burn("empty", "heir0001", "parent00", {"task": "t-1"}, ["libs/x"])               # an empty by the room's own fault stays counted
    assert editsig.read_sig_store(str(tmp_path))["libs/x/t-1"]["rooms"] == 1


# ------------------------------------------------------------------ what the dispatcher and the bridge read

def test_owner_hold_parks_with_the_findings_that_repeated_not_with_a_bare_count():
    rows = [room("a", "2026-10-01T00:00:00Z", [KEY]), room("b", "2026-10-02T00:00:00Z", [KEY2], lane="strong")]
    kind, why = parked.owner_hold_detail(rows, {}, "libs/x", "t-1", None)
    assert kind == "rejected" and "src/doc.ts" in why and "code, strong" in why


def test_owner_hold_does_not_hold_an_escalation_and_ladder_end_says_split_for_spread_findings_it_can_cut(tmp_path):
    rows = [room("a", "2026-10-01T00:00:00Z", [KEY]), room("b", "2026-10-02T00:00:00Z", [KEY2])]
    assert parked.owner_hold_detail(rows, {}, "libs/x", "t-1", None) == ("", "")
    rows = two_spread()
    root = repo(tmp_path)
    rung, why = parked.ladder_end(rows, "libs/x", "t-1", decision=parked.attempt_decision(rows, "libs/x", "t-1", root=root))
    assert rung == "split" and "src/f3.ts" in why
    assert parked.owner_hold_detail(rows, {}, "libs/x", "t-1", None, root=root) == ("", ""), "a split is not a hold: the dispatcher cuts the task"


def test_a_stage_the_ladder_parked_says_what_repeated_instead_of_every_rung_rejected(tmp_path):
    state = {"rung": "park", "lane": "", "why": "every rung rejected this stage", "at": LATER, "rejections": 3}
    stage = "t-1-s2-the-step-s1-a-part"
    rows = [room("a", "2026-10-01T00:00:00Z", [KEY], task=stage), room("b", "2026-10-02T00:00:00Z", [KEY2], task=stage, lane="strong", ladder_state=state)]
    rung, why = parked.ladder_end(rows, "libs/x", stage)
    assert rung == "park" and "src/doc.ts" in why and "every rung" not in why
    spread = [room("a", "2026-10-01T00:00:00Z", SPREAD[:2], task=stage), room("b", "2026-10-02T00:00:00Z", SPREAD[2:], task=stage, ladder_state=state)]
    assert parked.ladder_end(spread, "libs/x", stage, decision=parked.attempt_decision(spread, "libs/x", stage, root=repo(tmp_path, task=stage)))[0] == "park", \
        "a stage of a stage is never cut: the ladder's park stands"
    once = "t-1-s2-the-step"
    old = [dict(r, task=once) for r in rows]
    assert parked.ladder_end(old, "libs/x", once)[0] == "split", "a stage parked before the re-split existed is read under today's rule: cut once more"


def test_the_setting_is_registered_and_read(monkeypatch):
    import rigcore.common.settings as S
    assert S.get("rooms.decide_after") == 2
    monkeypatch.setattr(S, "get", lambda key, project=None: 4)
    assert attempts.decide_after() == 4
    monkeypatch.setattr(S, "get", lambda key, project=None: 1 / 0)
    assert attempts.decide_after() == attempts.DECIDE_AFTER


def test_the_lane_of_a_new_room_is_raised_never_the_failed_rooms_lane():
    rows = [room("a", "2026-10-01T00:00:00Z", [KEY]), room("b", "2026-10-02T00:00:00Z", [KEY2])]
    got = parked.attempt_decision(rows, "libs/x", "t-1", after=2)
    assert got["lane"] == "strong" and attempts.lane_rank(got["lane"]) > attempts.lane_rank("code")


@pytest.mark.parametrize("lane,rank", [("code", 0), ("fast", 0), ("strong", 1), ("reasoning", 1), ("litellm_proxy/strong-fb1", 1), ("last-chance", 2), ("plan-paid", 2)])
def test_lane_ranks(lane, rank):
    assert attempts.lane_rank(lane) == rank


def test_the_dispatcher_starts_the_new_room_one_lane_up_when_the_evidence_says_so(review_server, tmp_path, monkeypatch):
    rs = review_server
    task = tmp_path / "small.md"
    task.write_text("Fix the label on the checkout page.", encoding="utf-8")
    monkeypatch.setattr(rs, "SNAP_DIR", str(tmp_path))
    monkeypatch.setattr(rs, "PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(rs, "litellm_key", lambda: "k")
    monkeypatch.setattr(rs._gateway, "litellm_tiers", lambda url=None, key=None: [{"alias": "code"}, {"alias": "strong"}])
    own = {"own": "code", "lanes": ["code"]}
    a = dict(room("a", "2026-10-01T00:00:00Z", [KEY]), project="demo", projects=["demo"], model_ladder=own, model_failures={})
    b = dict(room("b", "2026-10-02T00:00:00Z", [KEY2]), project="demo", projects=["demo"], model_ladder=own, model_failures={})
    monkeypatch.setattr(rs._parked, "load_rows", lambda folder: [a, b])
    lane, why = rs.attempt_lane("demo", "t-1", str(task))
    assert lane == "strong" and "src/doc.ts" in why, "two rooms on code raised the same finding: the next one is on strong"


def test_a_stage_whose_ladder_ends_is_cut_again_and_a_stage_of_a_stage_is_parked_with_what_repeated(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.lanes as L
    carried = WHOLE.replace("acceptance: x", "acceptance: x\ncarried_from: t-1-s0-make-the-check")
    monkeypatch.setattr(L._parked, "final_on", lambda: False)     # the card path (2026-11-11: it comes after the one final room)
    cases = (("t-1-s2-the-step", "split", WHOLE, ""), ("t-1-s2-the-step-s1-a-part", "park", WHOLE, "src/doc.ts"),
             ("t-1-s3-the-last", "split", carried, L._i18n.t("lanes.stage_not_cut")))
    for task, status, text, said in cases:
        rows = [dict(r, task=task, project="libs/x", projects=["libs/x"], branch="task/b")
                for r in (room("a", "2026-10-01T00:00:00Z", [KEY]), room("b", "2026-10-02T00:00:00Z", [KEY2], lane="strong"))]
        monkeypatch.setattr(L._config, "CANVAS_PROJECT_ROOT", repo(tmp_path / task, text, task=task))
        store = {"row": dict(rows[1], ladder_state={"rung": status, "lane": "", "why": "every rung rejected this stage", "rejections": 3, "at": 1.0})}
        folder = tmp_path / ("snap-" + task)
        folder.mkdir()
        monkeypatch.setattr(L._config, "SNAP_DIR", str(folder))
        monkeypatch.setattr(L._records, "recall_goal", lambda cid, store=store: json.loads(json.dumps(store["row"])))
        monkeypatch.setattr(L._records, "save_goal", lambda cid, r, store=store: store.__setitem__("row", r))
        monkeypatch.setattr(L._notify, "card_note", lambda cid, text: None)
        monkeypatch.setattr(L._parked, "load_rows", lambda f, rows=rows: rows)
        assert L.end_ladder("cid", dict(store["row"]), status) is True
        if not said:
            assert store["row"]["ladder_state"]["rung"] == "split" and "task_parked" not in store["row"], "a stage whose rooms burned is cut once more"
            assert L._parked.read_parks(str(folder)) == {}, "cut, not parked"
        else:
            assert store["row"]["task_parked"] == "ladder" and L._parked.read_parks(str(folder))["libs/x/%s" % task]["kind"] == "ladder", task
            assert store["row"]["ladder_state"]["rung"] == "park" and said in store["row"]["ladder_state"]["why"], task
