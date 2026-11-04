"""A refusal that was a measurement gap, or came from older gate rules, is measured again (owner, 2026-10-10).

Rooms whose review said ok and did not merge: 977d7d89 ("не перевірив перетин (HTTPConnectionPool ...)": a canvas outage
read as a standing refusal), 6cd89d63 / 3be1fca4 / 880cacb2 / 5e70572b (a red run judged before the base comparison, cached
on `test_head` forever). Every record now stamps the `GATE_RULES` it was judged under; a blocking verdict from another
version is measured once more. Everything is stubbed at the module boundary: no canvas, no git, no network."""
import sys

import pytest

import conftest

CID = "c" * 32


class Boom(Exception):
    pass


@pytest.fixture
def world(tmp_path, monkeypatch):
    bridge, _ = conftest.load_bridge(tmp_path)
    mods = sys.modules
    row = {"branch": "task/x", "projects": ["proj"], "test_head": "h1", "test_by": "місток", "test_green": False,
           "test_line": "Tests: 3 failed", "hygiene_head": "h1", "hygiene_findings": [{"kind": "junk", "path": "a"}],
           "hygiene_line": "x", "hygiene_clean_tries": 3}
    monkeypatch.setattr(mods["rigcore.records"], "recall_goal", lambda cid: row)
    monkeypatch.setattr(mods["rigcore.records"], "save_goal", lambda cid, r: None)
    monkeypatch.setattr(mods["rigcore.records"], "card_update", lambda cid, change: None)
    monkeypatch.setattr(mods["rigcore.git"], "branch_head", lambda cid, project: "h1")
    return mods, row


def _gate_passes_the_cache(mods):
    """True when gate_run went past its cache (the next call, `restore_retired_tree`, is where the stub raises)."""
    def stop(*a, **k):
        raise Boom()
    mods["rigcore.gate.check"].restore_retired_tree = stop
    try:
        mods["rigcore.gate.tests"].gate_run(CID)
    except Boom:
        return True
    return False


def test_a_red_record_without_the_current_stamp_is_measured_again(world):
    mods, row = world
    assert _gate_passes_the_cache(mods)                       # an unstamped red predates the base comparison


def test_a_red_record_with_the_current_stamp_is_trusted(world):
    mods, row = world
    row["test_rules"] = mods["rigcore.common.config"].GATE_RULES
    assert not _gate_passes_the_cache(mods)


def test_a_green_record_is_not_re_measured_for_a_rule_bump(world):
    mods, row = world
    row["test_green"] = True
    assert not _gate_passes_the_cache(mods)


def test_a_blocking_hygiene_record_of_older_rules_is_scanned_again(world, monkeypatch):
    mods, row = world
    hyg = mods["rigcore.gate.hygiene"]
    scans = []
    monkeypatch.setattr(hyg, "_scan_all", lambda cid, projects, branch: scans.append(1) or [])
    hyg.hygiene_check(CID)
    assert scans == [1] and row["hygiene_rules"] == mods["rigcore.common.config"].GATE_RULES
    hyg.hygiene_check(CID)                                    # stamped and clean now: the head cache holds
    assert scans == [1]


def test_a_current_blocking_hygiene_record_is_cached(world, monkeypatch):
    mods, row = world
    hyg = mods["rigcore.gate.hygiene"]
    row["hygiene_rules"] = mods["rigcore.common.config"].GATE_RULES
    monkeypatch.setattr(hyg, "_scan_all", lambda *a: pytest.fail("rescanned a current record"))
    hyg.hygiene_check(CID)


def test_a_skipped_clean_up_is_retried_a_few_passes(world, monkeypatch):
    mods, row = world
    hyg = mods["rigcore.gate.hygiene"]
    row["hygiene_rules"] = mods["rigcore.common.config"].GATE_RULES
    row["hygiene_clean_tries"] = 0
    row["hygiene_findings"] = [{"project": "proj", "kind": "junk", "path": "out.backup", "status": "A"}]
    scans = []
    monkeypatch.setattr(hyg, "_scan_all", lambda cid, projects, branch: scans.append(1) or row["hygiene_findings"])
    monkeypatch.setattr(hyg, "hygiene_clean_branch", lambda *a: [])
    monkeypatch.setattr(hyg, "autoclean_on", lambda project: True)
    monkeypatch.setattr(hyg, "hygiene_card_publish", lambda *a: None)
    for _ in range(5):
        hyg.hygiene_check(CID)
    assert len(scans) == hyg.CLEAN_TRIES                      # tried, then the finding stands and is cached


def _refused(mods, row, why, code):
    """`row` as `publish_merge_gate` leaves it: the refusal, its code and the inputs it was decided on - so only the code says whether it is asked again."""
    row.update({"merge_ok": False, "merge_why": str(why), "merge_code": code})
    row["merge_inputs"] = mods["rigcore.common.mergecode"].inputs_key(row)


def test_a_connection_error_reading_the_overlap_is_a_refusal_the_next_pass_asks_again(world, monkeypatch):
    mods, row = world
    policy = mods["rigcore.merge.policy"]

    def down(path, body):
        raise ConnectionError("HTTPConnectionPool(host='agent-canvas', port=8000): Max retries exceeded")
    monkeypatch.setattr(mods["rigcore.canvas"], "oh_post", down)
    ok, why = policy.owner_merge_overlap(["proj"], "task/x")
    assert ok is False and policy.OVERLAP_UNMEASURED in why and why.code == mods["rigcore.common.mergecode"].UNMEASURED
    asked = []
    monkeypatch.setattr(policy, "publish_merge_gate", lambda cid: asked.append(cid))
    _refused(mods, row, why, why.code)
    assert policy.republish_remeasurable_refusal(CID) is True and asked == [CID]


def test_a_real_verdict_or_a_merged_room_is_not_asked_again(world, monkeypatch):
    mods, row = world
    policy = mods["rigcore.merge.policy"]
    monkeypatch.setattr(policy, "publish_merge_gate", lambda cid: pytest.fail("asked"))
    _refused(mods, row, "proj: незакомічене в основній теці (a.ts)", "other")
    assert policy.republish_remeasurable_refusal(CID) is False
    _refused(mods, row, policy.OVERLAP_UNMEASURED, "unmeasured")
    row.update({"merged": True})
    assert policy.republish_remeasurable_refusal(CID) is False
    row.update({"merged": False, "merge_ok": True})
    assert policy.republish_remeasurable_refusal(CID) is False


def test_no_green_run_starts_the_measured_run_and_junk_starts_the_clean_up_then_the_gate_is_asked_again(world, monkeypatch):
    """Approved rooms foundation-test-12/-13/-14 and 9a484c74 waited for a person: "no green run recorded" / "junk in the
    branch" are things the rig measures or cleans itself (owner, 2026-10-10)."""
    mods, row = world
    policy = mods["rigcore.merge.policy"]
    calls = []
    monkeypatch.setattr(mods["rigcore.gate.tests"], "gate_run", lambda cid: calls.append("run") or (True, "ok"))
    monkeypatch.setattr(mods["rigcore.gate.check"], "check_gate_run", lambda cid: calls.append("check") or (None, ""))
    monkeypatch.setattr(mods["rigcore.gate.hygiene"], "hygiene_check", lambda cid: calls.append("hyg") or ([], ""))
    monkeypatch.setattr(mods["rigcore.gate.check"], "restore_retired_tree", lambda cid, r, head: "")
    monkeypatch.setattr(mods["rigcore.records"], "update_goal", lambda cid, fn: fn(row))
    monkeypatch.setattr(mods["rigcore.canvas"], "conversation_status", lambda cid: "finished")
    asked = []
    monkeypatch.setattr(policy, "publish_merge_gate", lambda cid: asked.append(cid))
    _refused(mods, row, "зеленого прогону не зафіксовано - невідоме це не зелене", "no_run")
    assert policy.republish_remeasurable_refusal(CID) is True
    assert calls == ["run", "check"] and asked == [CID]
    assert policy.republish_remeasurable_refusal(CID) is True        # throttled: same head, just measured
    assert calls == ["run", "check"]
    row.update({"merge_heal_head": ""})
    _refused(mods, row, "у гілці сміття (1): сміття/ігнороване: 1", "outside")
    assert policy.republish_remeasurable_refusal(CID) is True
    assert calls == ["run", "check", "hyg"] and row["hygiene_head"] == ""


def test_a_room_in_the_middle_of_a_turn_is_not_measured_behind_its_back(world, monkeypatch):
    mods, row = world
    policy = mods["rigcore.merge.policy"]
    monkeypatch.setattr(mods["rigcore.gate.tests"], "gate_run", lambda cid: pytest.fail("measured a busy room"))
    monkeypatch.setattr(mods["rigcore.canvas"], "conversation_status", lambda cid: "running")
    code = mods["rigcore.common.mergecode"]
    assert policy.self_heal_refusal(CID, code.GateWhy("зеленого прогону не зафіксовано - x", code.NO_RUN)) is False
    monkeypatch.setattr(mods["rigcore.gate.tests"], "gate_run", lambda cid: (True, "ok"))
    monkeypatch.setattr(mods["rigcore.gate.check"], "check_gate_run", lambda cid: (None, ""))
    monkeypatch.setattr(mods["rigcore.records"], "update_goal", lambda cid, fn: fn(row))
    assert policy.self_heal_refusal(CID, code.GateWhy("зеленого прогону не зафіксовано - x", code.NO_RUN), force=True) is True   # a pressed button
    assert policy.self_heal_refusal(CID, "зеленого прогону не зафіксовано - x", force=True) is False, "the words alone measure nothing"


def test_every_no_run_refusal_starts_the_measured_run_whatever_its_words(world, monkeypatch):
    """Two efi rooms (bbb2fe7b, e74a57c1, 2026-10-25) were refused "the record has no head the run measured" and "the task check:
    unknown head - a new run is needed": both carry the code NO_RUN, and the rig runs that itself, as it does for "no green run"."""
    mods, row = world
    policy = mods["rigcore.merge.policy"]
    code = mods["rigcore.common.mergecode"]
    calls, asked = [], []
    monkeypatch.setattr(mods["rigcore.gate.tests"], "gate_run", lambda cid: calls.append("run") or (True, "ok"))
    monkeypatch.setattr(mods["rigcore.gate.check"], "check_gate_run", lambda cid: calls.append("check") or (None, ""))
    monkeypatch.setattr(mods["rigcore.records"], "update_goal", lambda cid, fn: fn(row))
    monkeypatch.setattr(mods["rigcore.canvas"], "conversation_status", lambda cid: "finished")
    monkeypatch.setattr(policy, "publish_merge_gate", lambda cid: asked.append(cid))
    _refused(mods, row, "у записі немає голови, яку виміряв прогін", code.NO_RUN)
    assert policy.republish_remeasurable_refusal(CID) is True and calls == ["run", "check"] and asked == [CID]
    row.update({"merge_heal_head": ""})
    assert policy.self_heal_refusal(CID, code.GateWhy("перевірка задачі: невідомо, на якій голові", code.NO_RUN), force=True) is True
    assert calls == ["run", "check", "run", "check"]
    row.update({"merge_heal_head": ""})
    _refused(mods, row, "рев'ю не проходило", code.NEEDS_REVIEW)
    assert policy.republish_remeasurable_refusal(CID) is False and calls == ["run", "check", "run", "check"]      # a verdict, not a gap


def test_an_open_gate_is_asked_again_at_start_unless_its_head_cannot_be_read(world, monkeypatch):
    """An open gate was judged by the rules of its day: the start pass asks it again, but a canvas that is not up yet closes nothing."""
    mods, row = world
    policy = mods["rigcore.merge.policy"]
    rows = {"open": {"merge_ok": True, "merge_code": "ok", "branch": "task/a", "projects": ["proj"]},
            "closed": {"merge_ok": False, "merge_code": "red", "branch": "task/b"}}
    rows["closed"]["merge_inputs"] = mods["rigcore.common.mergecode"].inputs_key(rows["closed"])    # answered on the inputs it holds: not asked
    asked = []
    monkeypatch.setattr(policy._records, "iter_goals", lambda *a, **kw: iter(list(rows.items())))
    monkeypatch.setattr(policy, "publish_merge_gate", lambda cid: asked.append(cid))
    assert policy.republish_unpublished_gates() == 1 and asked == ["open"]
    monkeypatch.setattr(mods["rigcore.git"], "branch_head", lambda cid, project: None)
    assert policy.republish_unpublished_gates() == 0 and asked == ["open"]
    # gate.on_read (2026-11-04): a refusal written before its inputs were kept beside it, or whose inputs moved since, is asked again too
    mc = mods["rigcore.common.mergecode"]
    del rows["closed"]["merge_inputs"]
    asked.clear()
    assert policy.republish_unpublished_gates() == 1 and asked == ["closed"]
    rows["closed"]["merge_inputs"] = mc.inputs_key(rows["closed"])
    assert policy.republish_unpublished_gates() == 0 and asked == ["closed"], "an answer on the same inputs is not asked again"
    rows["closed"]["test_green"] = True
    assert policy.republish_unpublished_gates() == 1 and asked == ["closed", "closed"]


def test_a_refusal_whose_inputs_moved_is_asked_again_and_only_then(world, monkeypatch):
    """030d9a39 (vbb, 2026-10-31): "done, but no acceptance quote" stayed after its quote problem was emptied: green, strongly approved, refused for days.
    The refusal now carries what it was decided on; a move of those inputs asks the gate again (`refusal_due_again`); off, the code alone decides."""
    mods, row = world
    policy = mods["rigcore.merge.policy"]
    asked = []
    monkeypatch.setattr(policy, "publish_merge_gate", lambda cid: asked.append(cid))
    monkeypatch.setattr(policy, "self_heal_refusal", lambda *a, **kw: False)
    row.update({"outcome": "done", "outcome_quote_problem": "the quote is in no output", "review_ok": True})
    _refused(mods, row, "кімната сказала done, але цитати приймання немає", "blocked")
    assert policy.republish_remeasurable_refusal(CID) is False and asked == []
    row["outcome_quote_problem"] = ""
    assert policy.republish_remeasurable_refusal(CID) is True and asked == [CID]
    settings = mods["rigcore.common.settings"]
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key, project=None: False if key == "gate.on_read" else real(key, project))
    assert policy.refusal_due_again(row) is False, "off: only the codes the rig measures itself are asked again"
