"""s4 of rig-bridge-2026-09-30-a-fix-round-makes-the-branch-worse-and-nothing-notices: a fix round runs in a
fresh room briefed by a handover note (<= ~2k tokens, one completion on the `strong` lane, fact-checked),
when the room's context is past a threshold or the s3 ladder just switched the worker lane.

Fixture shaped like room 8d7a5ef7 (vicus-prod-47). The canvas, the gateway and git are stubbed; the
decisions are the real code (`rigcore.common.handover_note`, `rigcore.handover.clean_round`,
`rigcore.review.fixround.auto_fix_round`, room-failures' record)."""
import json
import os

import conftest
import pytest

import rigcore.common.handover_note as N

FIX = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures",
                                  "round_regression_8d7a5ef7.json"), encoding="utf-8"))
ON_BRANCH = {"app/Services/ReadPoints.php", "tests/Feature/ReadPointsTest.php", "composer.json", "composer.lock"}
FINDINGS = [{"where": "app/Services/ReadPoints.php", "what": "The level enum case is not defined.",
             "severity": "major"},
            {"what": "Points are not rounded down for a partial read.", "severity": "minor"}]
REGRESSIONS = [{"round": 2, "best_round": 0, "from": "c222222", "to": "a000000",
                "reasons": ["видалено або спорожнено тестові файли: tests/Feature/PaymentGatewayTest.php"]},
               {"round": 4, "best_round": 0, "from": "e444444", "to": "a000000",
                "reasons": ["більше червоних тестів: 12 проти 0"]}]
REPLY = json.dumps({
    "tried": ["Round 1 changed app/Enums/Level.php and left 6 tests failing.",
              "Round 3 used an enum case that does not exist in app/Services/ReadPoints.php.",
              "Round 4 added a package that composer.lock does not know."],
    "do_not": ["Do not delete assertions from tests/Feature/ReadPointsTest.php.",
               "Do not touch tests/Feature/PaymentGatewayTest.php.",
               "Do not add bensampo/laravel-enum."]})


def goal_row():
    return {"objective": FIX["objective"], "branch": "task/vicus-prod-47", "projects": ["vicus"], "task": "vicus-prod-47",
            "review_findings": FINDINGS, "auto_fix_rounds": 2, "test_line": FIX["rounds"][4]["test_line"],
            "round_snapshots": [{"round": r["round"], "head": r["head"], "line": r["test_line"],
                                "worse": r["round"] in (2, 4)} for r in FIX["rounds"]],
            "round_regressions": REGRESSIONS,
            "fix_rounds_history": [{"round": 1, "lane": None, "model": "gpt-oss-20b"},
                                   {"round": 2, "lane": "strong", "model": "nemotron-3-ultra"}]}


# ------------------------------------------------------------------------------------------ pure note rules
def test_a_reply_is_read_from_fences_and_prose_and_garbage_is_none():
    assert N.parse_reply(REPLY)["do_not"][0].startswith("Do not delete")
    assert N.parse_reply("Here you go:\n```json\n%s\n```" % REPLY)["tried"]
    assert N.parse_reply("sure, no json") is None
    assert N.parse_reply('{"tried": [], "do_not": []}') is None
    assert N.parse_reply("[1, 2]") is None


def test_a_line_naming_a_file_that_is_not_on_the_branch_is_dropped():
    kept, gone = N.verify_lines(json.loads(REPLY)["tried"], lambda p: p in ON_BRANCH)
    assert len(kept) == 2 and len(gone) == 1 and "Level.php" in gone[0]
    kept, gone = N.verify_lines(["Do not add bensampo/laravel-enum."], lambda p: False)
    assert kept and not gone                                       # no file named: nothing to verify


def test_the_note_never_exceeds_two_thousand_tokens_whatever_it_is_fed():
    row = goal_row()
    row["objective"] = "task " * 5000
    many = [{"where": "app/F%d.php" % i, "what": "finding %d " % i + "x" * 600} for i in range(60)]
    note = N.render_note(row, many, tried=["tried " + "y" * 200] * 40, do_not=["never " + "z" * 200] * 40,
                         branch="task/x", checkpoint="a" * 40)
    assert N.est_tokens(note) <= N.NOTE_TOKENS
    assert "## Task" in note and "Task branch: `task/x`" in note


def test_the_standing_do_not_list_is_always_there_and_findings_are_copied_verbatim():
    note = N.rule_note(goal_row(), FINDINGS, "task/vicus-prod-47", "a000000")
    for line in N.STANDING_DO_NOT:
        assert line in note
    assert "app/Services/ReadPoints.php - The level enum case is not defined." in note
    assert "round 2 was worse than round 0" in note
    assert "TASK: " + FIX["objective"] in note


# ------------------------------------------------------------------------------------------ clean_round
@pytest.fixture
def clean(tmp_path, monkeypatch):
    b, _router = conftest.load_bridge(tmp_path)
    import rigcore.handover as H
    st = {"events": 700, "handed": [], "checkpoints": [], "notes": [], "prompts": [], "model": "code",
          "reply": REPLY, "hand_ok": True, "b": b}
    b.save_goal("parent", goal_row())
    monkeypatch.setattr(H, "event_total", lambda cid: st["events"])
    monkeypatch.setattr(H._room, "conversation_model", lambda cid: st["model"])
    monkeypatch.setattr(H._gateway, "litellm_tiers", lambda: [{"alias": "code"}, {"alias": "strong"}])

    def completion(lane, system, user, **kw):
        st["prompts"].append((lane, system, user, kw))
        if isinstance(st["reply"], Exception):
            raise st["reply"]
        return st["reply"]
    monkeypatch.setattr(H._gateway, "gateway_chat_completion", completion)
    monkeypatch.setattr(H._rounds, "checkpoint_sha", lambda cid, p: "a000000" + "0" * 33)
    monkeypatch.setattr(H._rounds, "paths_on_branch", lambda p, br, paths: {x for x in paths if x in ON_BRANCH})
    monkeypatch.setattr(H._rounds, "copy_checkpoint", lambda src, dst, p: st["checkpoints"].append((src, dst)) or "a")
    monkeypatch.setattr(H._notify, "card_note", lambda cid, text, keyboard=None: st["notes"].append(text))
    monkeypatch.setattr(H._records, "binding_key_for", lambda cid: "room:parent")

    def hand_over(key, cid, chat_id, thread, row, projects, branch, text, notice, carry=None, heir_lane=None):
        st["handed"].append({"key": key, "cid": cid, "branch": branch, "text": text, "carry": carry,
                             "heir_lane": heir_lane, "projects": projects})
        if not st["hand_ok"]:
            return None
        # what the real one does to the two records
        row["handed_over"] = "heir"
        b.save_goal(cid, row)
        b.save_goal("heir", dict(carry or {}))
        return "heir"
    monkeypatch.setattr(H, "_hand_over", hand_over)
    return H, st


def test_the_trigger_is_the_ceiling_measure_at_half_or_a_switched_lane(clean):
    H, _ = clean
    assert H._config.CLEAN_ROUND_EVENTS == H._config.HANDOVER_EVENTS // 2
    assert H.clean_round_reason(H._config.CLEAN_ROUND_EVENTS - 1, False) == ""
    assert H.clean_round_reason(H._config.CLEAN_ROUND_EVENTS, False) == "context"
    assert H.clean_round_reason(None, False) == ""                 # the canvas could not say: stay
    assert H.clean_round_reason(1, True) == "lane_switch"          # even a tiny room: the new model starts clean


def test_a_small_room_on_the_same_lane_stays_where_it_is(clean):
    H, st = clean
    st["events"] = 100
    assert H.clean_round("parent", "fix it", False, "") is None
    assert not st["handed"] and not st["prompts"]


def test_a_big_room_hands_the_round_to_a_fresh_room_with_a_checked_note(clean):
    H, st = clean
    heir = H.clean_round("parent", "fix it", False, "")
    assert heir == "heir"
    (call,) = st["handed"]
    assert call["branch"] == "task/vicus-prod-47" and call["key"] == "room:parent"
    text = call["text"]
    assert N.est_tokens(text) <= N.NOTE_TOKENS
    # facts from the record, verbatim
    assert "app/Services/ReadPoints.php - The level enum case is not defined." in text
    assert "Points are not rounded down for a partial read." in text
    # the model's lines: the ones naming absent files are gone, the others stay
    assert "app/Enums/Level.php" not in text and "PaymentGatewayTest.php" not in text.split("## Worse rounds")[0]
    assert "Do not delete assertions from tests/Feature/ReadPointsTest.php." in text
    assert "Do not add bensampo/laravel-enum." in text
    assert "Round 3 used an enum case" in text
    for line in N.STANDING_DO_NOT:
        assert line in text
    # one completion, on the lane by name (never a pinned model)
    (lane, system, user, kw) = st["prompts"][0]
    assert lane == "strong" and len(st["prompts"]) == 1
    assert "TASK:" in user and "OPEN FINDINGS" in user
    # the heir keeps the ladder, the rounds and the checkpoint
    carry = call["carry"]
    assert carry["auto_fix_rounds"] == 2 and carry["round_snapshots"] and carry["round_regressions"]
    assert carry["objective"] == carry["task_block"] == "TASK: " + FIX["objective"]
    assert st["checkpoints"] == [("parent", "heir")]
    # and it is recorded on both rooms
    for cid in ("parent", "heir"):
        (entry,) = st["b"].recall_goal(cid)["clean_rounds"]
        assert entry["reason"] == "context" and entry["to"] == "heir" and entry["from"] == "parent"
        assert entry["note"] == "model" and entry["dropped"] == 2 and entry["events"] == 700
    assert st["b"].recall_goal("parent")["handed_over"] == "heir"


def test_a_lane_switch_makes_the_round_clean_and_the_heir_starts_on_the_new_lane(clean):
    H, st = clean
    st["events"] = 50
    assert H.clean_round("parent", "fix it", True, "strong") == "heir"
    assert st["handed"][0]["heir_lane"] == "strong"
    assert st["b"].recall_goal("heir")["clean_rounds"][0]["reason"] == "lane_switch"


def test_without_a_switch_the_heir_stays_on_the_lane_the_room_was_on(clean):
    H, st = clean
    st["model"] = "litellm_proxy/reasoning"
    H.clean_round("parent", "fix it", False, "")
    assert st["handed"][0]["heir_lane"] == "reasoning"


def test_when_the_completion_fails_the_note_is_built_by_rules_and_the_round_still_goes(clean):
    H, st = clean
    st["reply"] = RuntimeError("strong -> 429")
    assert H.clean_round("parent", "fix it", False, "") == "heir"
    text = st["handed"][0]["text"]
    assert "app/Services/ReadPoints.php - The level enum case is not defined." in text
    assert "round 4 was worse than round 0" in text
    assert st["b"].recall_goal("heir")["clean_rounds"][0]["note"] == "rules"


def test_a_reply_that_is_not_json_falls_back_to_the_rule_note(clean):
    H, st = clean
    st["reply"] = "I could not do that."
    H.clean_round("parent", "fix it", False, "")
    assert st["b"].recall_goal("heir")["clean_rounds"][0]["note"] == "rules"


def test_an_unverifiable_branch_drops_every_line_that_names_a_file(clean, monkeypatch):
    H, st = clean
    monkeypatch.setattr(H._rounds, "paths_on_branch", lambda p, br, paths: (_ for _ in ()).throw(RuntimeError("git")))
    H.clean_round("parent", "fix it", False, "")
    text = st["handed"][0]["text"]
    assert "Do not add bensampo/laravel-enum." in text and "Round 3 used" not in text


def test_a_refused_handover_leaves_the_round_in_the_same_room(clean):
    H, st = clean
    st["hand_ok"] = False
    assert H.clean_round("parent", "fix it", False, "") is None
    assert not st["b"].recall_goal("parent").get("handed_over")
    assert not st["b"].recall_goal("parent").get("clean_rounds")


def test_the_switch_can_turn_clean_rounds_off_and_a_handed_over_room_is_not_moved_twice(clean, monkeypatch):
    H, st = clean
    monkeypatch.setattr(H._config, "CLEAN_ROUNDS_OFF", True)
    assert H.clean_round("parent", "x", True, "strong") is None
    monkeypatch.setattr(H._config, "CLEAN_ROUNDS_OFF", False)
    row = st["b"].recall_goal("parent")
    row["handed_over"] = "someone"
    st["b"].save_goal("parent", row)
    assert H.clean_round("parent", "x", True, "strong") is None
    assert not st["handed"]


# ------------------------------------------------------------------------------------------ the fix loop
def wire_loop(clean, monkeypatch, rounds=0):
    """`rounds` fix rounds so far: the first counted rejection (0) already makes the ladder switch to `strong`."""
    H, st = clean
    b = st["b"]
    row = b.recall_goal("parent")
    row["auto_fix_rounds"] = rounds
    b.save_goal("parent", row)
    import rigcore.lanes as L
    b.project_policy = lambda projects: "auto-review"
    st["delivered"] = []
    b.deliver_review = lambda cid, branch, note, projects=None: st["delivered"].append(cid) or True
    b.card_note = lambda cid, text: None
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: [{"alias": "code"}, {"alias": "strong"}])
    monkeypatch.setattr(L._room, "conversation_model", lambda cid: st["model"])
    monkeypatch.setattr(L, "switch_and_verify", lambda cid, name, tries=2: st.__setitem__("model", name) or True)
    return b


def test_auto_fix_round_in_a_big_room_goes_to_the_heir_and_is_counted_there(clean, monkeypatch):
    H, st = clean
    b = wire_loop(clean, monkeypatch)
    assert b.auto_fix_round("parent") is True
    assert st["delivered"] == []                                   # the findings travel in the note
    assert len(st["handed"]) == 1
    heir = b.recall_goal("heir")
    assert heir["auto_fix_rounds"] == 1 and heir["fix_rounds_history"][-1]["round"] == 1


def test_auto_fix_round_after_a_ladder_switch_is_clean_even_in_a_small_room(clean, monkeypatch):
    H, st = clean
    st["events"] = 40
    b = wire_loop(clean, monkeypatch, rounds=1)                    # the 2nd failed round -> the ladder switches
    assert b.auto_fix_round("parent") is True
    assert st["handed"][0]["heir_lane"] == "strong"
    assert b.recall_goal("heir")["clean_rounds"][0]["reason"] == "lane_switch"


def test_auto_fix_round_never_blocks_when_the_clean_round_is_refused(clean, monkeypatch):
    H, st = clean
    st["hand_ok"] = False
    b = wire_loop(clean, monkeypatch)
    assert b.auto_fix_round("parent") is True
    assert st["delivered"] == ["parent"]                           # the old path: findings into the same room
    assert b.recall_goal("parent")["auto_fix_rounds"] == 1


def test_a_small_room_whose_strong_lane_is_down_waits_and_spends_no_round(clean, monkeypatch):
    H, st = clean
    st["events"] = 10
    b = wire_loop(clean, monkeypatch)
    import rigcore.lanes as L
    monkeypatch.setattr(L._gateway, "litellm_tiers", lambda: [{"alias": "code"}])     # strong is not served now: nothing to switch to
    assert b.auto_fix_round("parent") is False                      # code already failed it: never re-sent there
    assert not st["delivered"] and not st["handed"]
    assert b.recall_goal("parent")["auto_fix_rounds"] == 0, "a round that was not sent is not spent"


def test_a_small_room_goes_to_a_clean_heir_on_strong_after_its_first_rejection(clean, monkeypatch):
    H, st = clean
    st["events"] = 10
    b = wire_loop(clean, monkeypatch)
    assert b.auto_fix_round("parent") is True
    assert st["handed"][0]["heir_lane"] == "strong" and not st["delivered"]


# ------------------------------------------------------------------------------------------ room-failures
def test_room_failures_records_clean_rounds(tmp_path):
    import test_room_failures as T
    module = T.load_module(tmp_path)
    with open(T.os.path.join(T.FIXTURES, "3c1bfa24.json"), encoding="utf-8") as fh:
        fx = json.load(fh)
    goal = dict(fx["goal"], clean_rounds=[{"reason": "context", "from": "a", "to": "b"}])
    rec = module.build_record(fx["cid"], fx["meta"], goal, fx["events"], fx["spend"], fx["stats"], {}, {})
    assert rec["clean_rounds"][0]["reason"] == "context" and rec["v"] == 4
    assert "clean rounds: 1 (context)" in module.excerpt(rec)
    assert module.fingerprint(goal, "error") != module.fingerprint(fx["goal"], "error")


def test_paths_on_branch_and_the_checkpoint_ref_against_a_real_repository(tmp_path, monkeypatch):
    import subprocess
    conftest.load_bridge(tmp_path)
    import rigcore.gate.rounds as R
    repo = tmp_path / "proj"
    (repo / "app" / "Services").mkdir(parents=True)
    (repo / "app" / "Services" / "ReadPoints.php").write_text("<?php\n")
    (repo / "composer.json").write_text("{}\n")
    ident = ["-c", "user.name=t", "-c", "user.email=t@t"]

    def git(*a):
        return subprocess.run(["git", "-C", str(repo)] + list(a), check=True, capture_output=True, text=True).stdout
    git("init", "-q", "-b", "task")
    git(*ident, "add", "-A")
    git(*ident, "commit", "-q", "-m", "x")

    def sh(script, timeout=150):
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout
    monkeypatch.setattr(R, "_sh", sh)
    monkeypatch.setattr(R._config, "CANVAS_PROJECT_ROOT", str(tmp_path))
    have = R.paths_on_branch("proj", "task", ["app/Services/ReadPoints.php", "ReadPoints.php", "composer.json",
                                              "app/Enums/Level.php", "Level.php", "oints.php", "x; rm -rf /"])
    assert have == {"app/Services/ReadPoints.php", "ReadPoints.php", "composer.json"}   # a partial name is no match
    assert R.checkpoint_sha("a", "proj") == ""
    head = git("rev-parse", "HEAD").strip()
    R._set_checkpoint("a", "proj", head)
    assert R.checkpoint_sha("a", "proj") == head
    assert R.copy_checkpoint("a", "b", "proj") == head and R.checkpoint_sha("b", "proj") == head


def test_sample_note_for_the_report(clean, capsys):
    H, st = clean
    H.clean_round("parent", "fix it", False, "")
    with capsys.disabled():
        print("\n=====SAMPLE NOTE=====\n" + st["handed"][0]["text"] + "\n=====END (%d tokens)====="
              % N.est_tokens(st["handed"][0]["text"]))
