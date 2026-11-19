"""The worker ladder of a rejected task (docs/research/2026-10-12-rejected-task-ladder.md): the first attempt runs on the code lane,
the first counted rejection moves the next attempt to `strong`, a rejected strong attempt splits the task, a stage is parked instead;
a lane that failed the task once is never given it again, every switch lands in the goal record.

Replays room 8d7a5ef7's shape (rounds on one weak lane). Gateway, canvas and goal store are stubbed; the decisions are the real code
(`rigcore.common.ladder`, `rigcore.lanes.rotate_worker`, `rigcore.review.fixround.auto_fix_round`, review-server's `first_rung_lane`,
room-failures' record)."""
import io
import json

import conftest
import pytest

import rigcore.common.ladder as ladder

TIERS = [{"alias": "code", "model": "x"}, {"alias": "strong", "model": "y"},
         {"alias": "plan-paid", "model": "z", "costs": True, "budget": 5.0}]


# --------------------------------------------------------------------------------------------- pure rules
def test_the_first_attempt_is_on_the_code_lane_whatever_the_task_looks_like():
    # a large-looking task is not a reason for a stronger first rung any more: it is split before its first dispatch
    for text in ("Change app/A.php, app/B.php, app/C.php and tests/D.php together.", "Split the 3,058-line class into modules.",
                 "---\nsize: large\n---\nrename a variable", "make the checkout work", ""):
        lane, why = ladder.first_rung(text)
        assert lane == "code" and "code lane" in why, text
    # the task file's own routing (a scout's `lane:`) still wins; money and the presiding lane never route
    assert ladder.first_rung("---\nlane: fast\n---\nx")[0] == "fast"
    assert ladder.first_rung("---\nlane: plan-paid\n---\nx")[0] == "code"


def test_the_ladder_is_own_lane_then_strong_and_nothing_pay_as_you_go():
    assert ladder.build_ladder("code") == ["code", "strong"]
    assert ladder.build_ladder("code-fb2") == ["code", "strong"]
    assert ladder.build_ladder("provider/code") == ["code", "strong"]
    assert ladder.build_ladder("strong") == ["strong"]
    assert ladder.build_ladder("plan-paid") == ["plan-paid"]
    assert ladder.build_ladder("last-chance") == ["last-chance"]
    assert ladder.build_ladder("code", "reasoning") == ["code", "reasoning"]
    assert ladder.next_lane("code") == "strong" and ladder.next_lane("strong") == "" and ladder.next_lane("plan") == "strong"


def test_the_first_counted_rejection_moves_the_next_attempt_to_strong():
    lad = ["code", "strong"]
    usable = set(lad)
    assert [ladder.pick_lane(lad, {}, n, usable) for n in (0, 1, 2)] == ["code", "strong", "strong"]


def test_a_lane_that_failed_the_task_once_is_never_picked_again():
    lad = ["code", "strong"]
    assert ladder.pick_lane(lad, {"code": 1}, 1, set(lad)) == "strong"
    assert ladder.pick_lane(lad, {"code": 1, "strong": 1}, 2, set(lad)) is None
    assert ladder.pick_lane(lad, {"strong": 1}, 3, set(lad)) == "code"          # strong spent, code never failed: back down


def test_next_step_names_the_rung_and_ends_in_split_for_a_task_and_park_for_a_stage_of_a_stage():
    lad = ["code", "strong"]
    first = ladder.next_step(lad, {"code": 1}, 1, set(lad), "t1")
    assert (first["rung"], first["lane"]) == ("strong", "strong") and "1 counted rejection" in first["why"]
    assert ladder.next_step(lad, {}, 0, set(lad), "t1")["rung"] == "code"
    done = ladder.next_step(lad, {"code": 1, "strong": 1}, 2, set(lad), "t1")
    assert (done["rung"], done["lane"]) == ("split", "") and "code=1, strong=1" in done["why"]
    stage = ladder.next_step(lad, {"code": 1, "strong": 1}, 2, set(lad), "t1-s2-the-step-s1-a-part")
    assert (stage["rung"], stage["lane"]) == ("park", "") and "not split again" in stage["why"]
    assert ladder.is_stage("pf-03-s0-make-the-check") and not ladder.is_stage("pf-04-stripe-gets-a-json-title")
    assert ladder.next_step(["strong"], {"strong": 1}, 1, {"strong"}, "t1")["rung"] == "split"     # started on strong: one rejection


def test_a_lane_that_did_not_fail_but_is_down_is_not_a_reason_to_split():
    lad = ["code", "strong"]
    waiting = ladder.next_step(lad, {"code": 1}, 1, {"code"}, "t1")           # strong never tried, not usable now
    assert (waiting["rung"], waiting["lane"]) == ("strong", "") and "not usable" in waiting["why"]


def test_failures_are_credited_once_to_the_lane_that_ran_them():
    f, a = ladder.credit_failures({}, 0, 2, "code")
    assert (f, a) == ({"code": 2}, 2)
    f, a = ladder.credit_failures(f, a, 3, "strong")
    assert (f, a) == ({"code": 2, "strong": 1}, 3)
    assert ladder.credit_failures(f, a, 3, "strong") == (f, 3)           # asked again: no double count


# --------------------------------------------------------------------------------------------- rotate_worker
@pytest.fixture
def rot(tmp_path, monkeypatch):
    conftest.load_bridge(tmp_path)
    import rigcore.lanes as L
    store = {"row": {"branch": "task/x", "projects": ["demo"]}, "model": "code", "switches": [],
             "tiers": TIERS, "switch_ok": True}
    monkeypatch.setattr(L._records, "recall_goal", lambda cid: json.loads(json.dumps(store["row"])))
    monkeypatch.setattr(L._records, "save_goal", lambda cid, row: store.__setitem__("row", row))
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: store["model"])
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: store["tiers"])

    def fake_switch(cid, name, tries=2):
        store["switches"].append(name)
        if store["switch_ok"]:
            store["model"] = name
        return store["switch_ok"]
    monkeypatch.setattr(L, "switch_and_verify", fake_switch)
    return L, store


def step(L, store, rounds):
    """One fix round decision, as `auto_fix_round` makes it, then the round 'runs' and fails."""
    return L.rotate_worker("cid", json.loads(json.dumps(store["row"])), rounds)


def test_replaying_a_room_moves_it_to_strong_at_once_and_splits_after_the_strong_attempt_fails(rot):
    L, store = rot
    got = [step(L, store, r) for r in range(0, 3)]
    assert got == [("switched", "strong"), ("split", ""), ("split", "")]
    row = store["row"]
    assert [(s["failed_rounds"], s["from"], s["to"]) for s in row["model_switches"]] == [(1, "code", "strong")]
    assert row["model_ladder"]["lanes"] == ["code", "strong"]
    assert row["model_failures"] == {"code": 1, "strong": 2}
    assert store["switches"] == ["strong"], "a spent ladder switches nothing"
    assert row["ladder_state"]["rung"] == "split" and row["ladder_state"]["lane"] == ""


def test_a_stage_of_a_stage_whose_ladder_is_spent_is_parked_not_split(rot):
    L, store = rot
    store["row"]["task"] = "pf-03-s1-the-first-step-s1-a-part"
    assert step(L, store, 0) == ("switched", "strong")
    assert step(L, store, 1) == ("park", "")
    assert store["row"]["ladder_state"]["rung"] == "park"


def test_a_room_dispatched_on_strong_splits_after_its_first_rejection(rot):
    L, store = rot
    store["model"] = "strong"
    assert step(L, store, 0) == ("split", "")
    assert store["switches"] == []
    assert store["row"]["ladder_state"]["rung"] == "split"


def test_a_strong_lane_that_is_down_makes_the_round_wait_instead_of_splitting_or_resending(rot):
    L, store = rot
    store["tiers"] = [TIERS[0]]                                  # strong is not on the gateway right now
    assert step(L, store, 0) == ("wait", "")                     # code already failed the task: nothing goes to it again
    assert store["row"]["ladder_state"]["rung"] == "strong" and store["row"]["ladder_state"]["lane"] == ""
    assert not store["switches"]


def test_a_switch_that_does_not_take_is_reported_and_recorded_as_failed(rot):
    L, store = rot
    store["switch_ok"] = False
    assert step(L, store, 0) == ("switch_failed", "strong")
    assert [(s["to"], s["failed"]) for s in store["row"]["model_switches"]] == [("strong", True)]
    assert store["model"] == "code"


def test_without_strong_on_the_gateway_the_old_reasoning_lane_stands_in(rot):
    L, store = rot
    store["tiers"] = [{"alias": "code"}, {"alias": "reasoning"}]
    assert step(L, store, 0) == ("switched", "reasoning")
    store["tiers"] = []                                          # an unreadable gateway is not "no strong"
    store["model"], store["row"] = "code", {"branch": "b"}
    assert L.rotate_worker("cid", {"branch": "b"}, 0) == ("switched", "reasoning")


def test_a_room_pinned_by_hand_restarts_the_ladder_from_where_it_stands(rot):
    L, store = rot
    step(L, store, 0)
    store["model"] = "plan"                                      # the operator pinned it
    step(L, store, 1)
    assert store["row"]["model_ladder"]["own"] == "plan"
    assert store["row"]["model_ladder"]["lanes"] == ["plan", "strong"]


def test_a_room_whose_lane_cannot_be_read_still_gets_the_switch(rot):
    L, store = rot
    store["model"] = ""
    store["switch_ok"] = False                                   # an unverified switch stops the round
    assert step(L, store, 0) == ("switch_failed", "strong")


# --------------------------------------------------------------------------------------------- the fix loop
def test_auto_fix_round_follows_the_ladder_and_records_it(bridge, monkeypatch):
    b = bridge.module
    b.project_policy = lambda projects: "auto-review"
    delivered = []
    b.deliver_review = lambda cid, branch, note, projects=None: delivered.append(1) or True
    b.card_note = lambda cid, text: None
    import rigcore.lanes as L
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: TIERS)
    state = {"model": "code"}
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: state["model"])
    monkeypatch.setattr(L, "switch_and_verify", lambda cid, name, tries=2: state.__setitem__("model", name) or True)
    cid = "room-ladder"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "review_findings": [{"text": "x"}]})
    assert b.auto_fix_round(cid) is True                         # the first rejection: the round runs on strong
    assert state["model"] == "strong"
    row = b.recall_goal(cid)
    assert row["auto_fix_rounds"] == 1
    assert [s["to"] for s in row["model_switches"]] == ["strong"]
    assert row["fix_rounds_history"][-1]["lane"] == "strong"
    assert b.auto_fix_round(cid) is False                        # the strong attempt was rejected too: no round, the task is split
    assert len(delivered) == 1
    row = b.recall_goal(cid)
    assert row["ladder_state"]["rung"] == "split" and row["ladder_state"]["told"] is True
    assert row["auto_fix_rounds"] == 1 and not row.get("task_parked")


def test_auto_fix_round_is_refused_when_the_ladder_is_spent(bridge, monkeypatch):
    b = bridge.module
    b.project_policy = lambda projects: "auto-review"
    delivered = []
    b.deliver_review = lambda cid, branch, note, projects=None: delivered.append(1) or True
    b.card_note = lambda cid, text: None
    import rigcore.lanes as L
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: TIERS[:2])
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: "strong")
    cid = "room-spent"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "auto_fix_rounds": 1, "rounds_split": 1,
                      "review_findings": [{"text": "x"}],
                      "model_ladder": {"own": "code", "lanes": ["code", "strong"]},
                      "model_failures": {"code": 1, "strong": 1}, "model_attributed": 2})
    assert b.auto_fix_round(cid) is False
    assert not delivered
    assert b.recall_goal(cid)["ladder_state"]["rung"] == "split"


def test_a_stage_of_a_stage_that_is_spent_is_parked_with_the_owner_and_the_park_store_says_so(bridge, monkeypatch, tmp_path):
    b = bridge.module
    b.project_policy = lambda projects: "auto-review"
    b.deliver_review = lambda cid, branch, note, projects=None: True
    b.card_note = lambda cid, text: None
    import rigcore.lanes as L
    import rigcore.common.parked as parked
    monkeypatch.setattr(parked, "final_on", lambda: False)        # the card path (2026-11-11: it comes after the one final room)
    monkeypatch.setattr(L._config, "SNAP_DIR", str(tmp_path))
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: TIERS[:2])
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: "strong")
    cid = "room-stage"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "task": "t1-s2-the-step-s1-a-part", "auto_fix_rounds": 1, "rounds_split": 1,
                      "review_findings": [{"text": "x"}],
                      "model_ladder": {"own": "code", "lanes": ["code", "strong"]},
                      "model_failures": {"code": 1, "strong": 1}, "model_attributed": 2})
    assert b.auto_fix_round(cid) is False
    assert b.recall_goal(cid)["task_parked"] == "ladder"
    park = parked.read_parks(str(tmp_path))["demo/t1-s2-the-step-s1-a-part"]
    assert park["kind"] == "ladder" and "not split again" in park["why"]


# --------------------------------------------------------------------------------------------- first rung
def test_review_server_starts_every_task_on_the_code_lane_when_the_gateway_has_it(review_server, tmp_path, monkeypatch):
    rs = review_server
    task = tmp_path / "big.md"
    task.write_text("Rework app/A.php app/B.php app/C.php app/D.php.", encoding="utf-8")
    small = tmp_path / "small.md"
    small.write_text("Fix the label on the checkout page.", encoding="utf-8")
    served = {"names": ["code", "strong"]}
    monkeypatch.setattr(rs, "litellm_key", lambda: "k")
    monkeypatch.setattr(rs._gateway, "litellm_tiers", lambda url=None, key=None: [{"alias": n} for n in served["names"]])
    assert rs.first_rung_lane(str(task))[0] == "code"
    assert rs.first_rung_lane(str(small))[0] == "code"
    served["names"] = ["strong"]
    lane, why = rs.first_rung_lane(str(task))
    assert lane == "" and "not on the gateway" in why
    served["names"] = ["code"]
    monkeypatch.setenv("FIRST_RUNG_OFF", "1")
    assert rs.first_rung_lane(str(task))[0] == ""


# --------------------------------------------------------------------------------------------- a new attempt starts where the task got to
REJECTED = {"_cid": "880cacb2xx", "model_ladder": {"own": "code", "lanes": ["code", "strong", "last-chance"]},
            "model_failures": {"code": 1}, "model_attributed": 1}


def test_reached_lane_reads_the_rejected_rooms_ladder_through_pick_lane():
    usable = {"code", "strong"}
    assert ladder.reached_lane(REJECTED, usable) == "strong"                         # 1 failed round: code is spent
    assert ladder.reached_lane(dict(REJECTED, model_failures={}, model_attributed=0), usable) == ""   # own lane: nothing to raise
    assert ladder.reached_lane({}, usable) == "" and ladder.reached_lane(None, usable) == ""
    # money is no rung: an old record's pay-as-you-go lane is dropped, and a spent ladder answers nothing
    spent = dict(REJECTED, model_failures={"code": 1, "strong": 1}, model_attributed=2)
    assert ladder.reached_lane(spent, usable) == "split", "every lane failed: the ladder ended - never \"\" (that means the first rung)"
    # the rejecting review is a failed round nobody credited yet
    fresh = dict(REJECTED, model_failures={}, model_attributed=0, review_rounds_history=[{"round": 1}])
    assert ladder.reached_lane(fresh, usable) == "strong"


def test_start_lane_is_never_below_the_reached_rung():
    assert ladder.start_lane("", "strong", REJECTED)[0] == "strong"
    assert ladder.start_lane("fast", "strong", REJECTED)[0] == "strong"              # a scout's lane is not on the ladder
    assert ladder.start_lane("strong", "strong", REJECTED) == ("", "")
    assert ladder.start_lane("last-chance", "strong", REJECTED) == ("", "")          # the file already asks for more
    assert "880cacb2" in ladder.start_lane("", "strong", REJECTED)[1]


def test_review_server_dispatches_on_the_rung_the_rejected_room_reached(review_server, tmp_path, monkeypatch):
    rs = review_server
    task = tmp_path / "small.md"
    task.write_text("Fix the label on the checkout page.", encoding="utf-8")
    rows = [dict(REJECTED, task="t1", projects=["demo"], review_verdict="changes", created="2026-10-08T20:00:00Z",
                 review_rounds_history=[{"at": "2026-10-08T21:00:00Z"}])]
    monkeypatch.setattr(rs, "litellm_key", lambda: "k")
    monkeypatch.setattr(rs._gateway, "litellm_tiers", lambda url=None, key=None: [{"alias": "code"}, {"alias": "strong"}])
    monkeypatch.setattr(rs._parked, "load_rows", lambda folder: rows)
    lane, why = rs.attempt_lane("demo", "t1", str(task))
    assert lane == "strong" and "880cacb2" in why
    assert rs.attempt_lane("demo", "other-task", str(task))[0] == "code"             # another task's record is not this task's: the first rung
    monkeypatch.setattr(rs._gateway, "litellm_tiers", lambda url=None, key=None: [{"alias": "code"}])
    assert rs.attempt_lane("demo", "t1", str(task))[0] == "code"                     # a lane the gateway does not serve is never chosen


# --------------------------------------------------------------------------------------------- room-failures
def test_room_failures_records_the_ladder_and_each_switch(tmp_path):
    import test_room_failures as T
    module = T.load_module(tmp_path)
    name = "3c1bfa24"
    with open(T.os.path.join(T.FIXTURES, name + ".json"), encoding="utf-8") as fh:
        fx = json.load(fh)
    goal = dict(fx["goal"], model_ladder={"own": "code", "lanes": ["code", "strong", "plan-paid"]},
                model_switches=[{"failed_rounds": 2, "from": "code", "to": "strong"}])
    rec = module.build_record(fx["cid"], fx["meta"], goal, fx["events"], fx["spend"], fx["stats"], {}, {})
    assert rec["model_ladder"]["lanes"] == ["code", "strong", "plan-paid"]
    assert rec["model_switches"][0]["to"] == "strong"
    assert "lanes: code > strong" in module.excerpt(rec)
    assert module.fingerprint(goal, "error") != module.fingerprint(fx["goal"], "error")


# --------------------------------------------------------------------------------------------- the patch script
BASE = "11fdcc3"          # the commit right before this change: what the hosts run until the script is applied
PATCHED_AT = "94edcc0"    # the commit where the script and the files it produces were final
PATCHED = {
    "gateway": {"/usr/local/bin/model-plan": "devtools-stacks/litellm/model-plan",
                "/usr/local/bin/model-refusals": "devtools-stacks/litellm/model-refusals",
                "/etc/litellm/providers.yaml": "devtools-stacks/litellm/providers.yaml"},
    "devtools": {"/usr/local/bin/review-server": "devtools-stacks/host-scripts/review-server",
                 "/usr/local/bin/room-failures": "devtools-stacks/host-scripts/room-failures",
                 "/etc/rig.conf": "devtools-stacks/host-scripts/rig.conf"},
}


@pytest.mark.parametrize("host", ["gateway", "devtools"])
def test_the_patch_script_turns_the_pre_change_files_into_the_repo_files_and_is_idempotent(host, tmp_path):
    import os
    import subprocess
    import sys
    script = os.path.join(conftest.REPO_ROOT, "rig", ".a-failed-round-moves-the-worker-along-a-ladder.py")
    for live, repo in PATCHED[host].items():
        shown = subprocess.run(["git", "show", "%s:%s" % (BASE, repo)], cwd=conftest.REPO_ROOT,
                               capture_output=True)
        if shown.returncode != 0:
            pytest.skip("base commit %s is not in this checkout" % BASE)
        target = tmp_path / live.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(shown.stdout)
    cmd = [sys.executable, script, "--host", host, "--root", str(tmp_path)]
    first = subprocess.run(cmd, capture_output=True, text=True)
    assert first.returncode == 0, first.stderr
    for live, repo in PATCHED[host].items():
        # What the script must produce is the files AS THEY WERE when it shipped, not the working tree:
        # later changes (rig-model-2026-09-30-...-explicit-last-rung edits model-plan again) are their own
        # scripts' business, and pinning this one to today's file made every later edit fail it.
        pinned = subprocess.run(["git", "show", "%s:%s" % (PATCHED_AT, repo)], cwd=conftest.REPO_ROOT,
                                capture_output=True)
        if pinned.returncode != 0:
            pytest.skip("commit %s is not in this checkout" % PATCHED_AT)
        want = pinned.stdout
        got = (tmp_path / live.lstrip("/")).read_bytes()
        assert got.replace(b"\r\n", b"\n") == want.replace(b"\r\n", b"\n"), live
    second = subprocess.run(cmd, capture_output=True, text=True)
    assert second.returncode == 0 and second.stdout.count("already installed") == 3


def test_a_repeated_finding_moves_the_author_up_a_rung_at_once(rot):
    # 2026-10-10: the same finding came back round after round to the same lane. One repeat counts as a rung of failed rounds.
    L, store = rot
    store["row"]["repeat_escalations"] = 1
    assert step(L, store, 0) == ("switched", "strong")
    assert store["switches"] == ["strong"]


@pytest.mark.parametrize("answer,said,not_said", [
    (("wait", "run budget of $3.00 reached"), "the run budget holds the next rung", "the strong tier is unavailable"),
    (("wait", ""), "the strong tier is unavailable", "the run budget holds"),
])
def test_a_fix_round_that_waits_says_why_the_budget_or_the_tier(bridge, monkeypatch, answer, said, not_said):
    """LOW 9: a rung held by the run budget (`lanes.paid_switch_hold`) is not an outage of the strong tier - the journal line says which."""
    b = bridge.module
    b.project_policy = lambda projects: "auto-review"
    import rigcore.review.fixround as fixround
    lines = []
    monkeypatch.setattr(fixround._common, "log", lambda tag, text, *a, **k: lines.append(text))
    monkeypatch.setattr(fixround._lanes, "rotate_worker", lambda cid, row, rounds, record_only=False: answer)
    cid = "room-waits"
    b.save_goal(cid, {"branch": "task/x", "projects": ["demo"], "review_findings": [{"text": "x"}]})
    assert b.auto_fix_round(cid) is False
    text = " | ".join(lines)
    assert said in text and not_said not in text
