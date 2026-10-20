"""rig-review-2026-10-11-a-fix-round-counts-only-when-it-ran (docs/research/2026-10-11-why-rooms-do-not-merge.md, P3).

A fix round is charged only when the branch head moved. An heir that was created and never started is resumed once,
then released and its round given back; findings repeated against an unchanged head are not a repeat; the
safe-code-changes pre-tool hook does not stop a reviewer or a command that only reads; and an heir that sits silent holds
its project's place for an hour, not six.
"""
import importlib.util
import os
import time

import conftest  # noqa: F401
import pytest

from test_review_calibration_2026_10_06 import _stub_landing  # noqa: F401

FINDING = {"severity": "major", "where": "app/b.py:2", "what": "the new file crashes on import -> guard it"}


def _fb():
    import rigcore.common.fixbudget as fb
    return fb


# ------------------------------------------------------------------------------ 4. charged only when it ran

def test_a_round_that_left_the_head_where_it_was_is_given_back_and_the_author_moves_up_a_rung(bridge):
    import rigcore.review.fixround as fixround
    row = {"auto_fix_rounds": 1, "rounds_split": 1,
           "fix_rounds_history": [{"round": 1, "lane": None, "model": "m", "head": "aaaa111", "at": 1.0}]}
    assert fixround.settle_fix_round(row, "aaaa111") is True
    assert row["auto_fix_rounds"] == 0 and row["fix_rounds_refunded"] == 1 and row["repeat_escalations"] == 1
    assert row["fix_rounds_history"][-1]["no_commit"] and row["fix_rounds_history"][-1]["refunded"]
    assert fixround.settle_fix_round(row, "aaaa111") is False, "a round is settled once"
    assert row["auto_fix_rounds"] == 0


def test_a_round_whose_head_moved_stays_charged(bridge):
    import rigcore.review.fixround as fixround
    row = {"auto_fix_rounds": 1, "rounds_split": 1,
           "fix_rounds_history": [{"round": 1, "head": "aaaa111", "at": 1.0}]}
    assert fixround.settle_fix_round(row, "bbbb222") is False
    assert row["auto_fix_rounds"] == 1 and row["fix_rounds_history"][-1]["settled"] and "refunded" not in row["fix_rounds_history"][-1]


def test_an_old_entry_with_no_head_is_left_alone(bridge):
    import rigcore.review.fixround as fixround
    row = {"auto_fix_rounds": 1, "rounds_split": 1, "fix_rounds_history": [{"round": 1, "lane": None}]}
    assert fixround.settle_fix_round(row, "aaaa111") is False and row["auto_fix_rounds"] == 1


def test_a_task_gets_at_most_two_rounds_back(bridge):
    import rigcore.review.fixround as fixround
    row = {"auto_fix_rounds": 2, "rounds_split": 1, "fix_rounds_refunded": 2,
           "fix_rounds_history": [{"round": 2, "head": "aaaa111", "at": 1.0}]}
    assert fixround.settle_fix_round(row, "aaaa111") is True
    assert row["auto_fix_rounds"] == 2 and not row["fix_rounds_history"][-1].get("refunded") and "repeat_escalations" not in row


def test_refund_never_goes_below_zero_and_migrates_a_pre_split_record():
    fb = _fb()
    assert fb.refund({"auto_fix_rounds": 0, "rounds_split": 1}) is False
    old = {"auto_fix_rounds": 3, "fix_rounds_history": [{}, {}]}                  # pre-split: reads as 2 review rounds
    assert fb.refund(old) is True and fb.review_rounds(old) == 1 and old["rounds_split"] == 1
    assert "fix_rounds_refunded" in fb.COUNTER_KEYS, "an heir carries what was already given back"


def test_the_round_entry_records_the_head_it_was_sent_at_and_its_heir(bridge, monkeypatch):
    import rigcore.review.fixround as fixround
    monkeypatch.setattr(fixround._git, "branch_head", lambda cid, project: "aaaa111")
    entry = fixround.round_entry("p1", {"projects": ["demo"]}, 2, "strong", "m", heir="h1")
    assert entry["head"] == "aaaa111" and entry["heir"] == "h1" and entry["round"] == 2 and entry["at"] > 0
    assert "heir" not in fixround.round_entry("p1", {"projects": ["demo"]}, 2, None, "m")


def test_a_review_of_the_head_the_round_was_sent_at_does_not_charge_it_and_does_not_count_a_repeat(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    import rigcore.findings as F
    import rigcore.review.fixround as fixround
    seen = F.mark_repeats([FINDING], {}, 1)[2]
    bridge.module.save_goal("nc1", {"branch": "task/x", "projects": ["demo"], "review_rounds": 1, "review_verdict": "changes",
                                    "review_last_head": "bbbbbbb2", "review_started_head": "bbbbbbb2",
                                    "review_findings": [FINDING], "review_finding_seen": seen,
                                    "auto_fix_rounds": 1, "rounds_split": 1,
                                    "fix_rounds_history": [{"round": 1, "head": "bbbbbbb2", "at": 1.0, "heir": "h1"}]})
    bridge.module.land_review_round("nc1", "strong", bridge.module.VERDICT_CHANGES, [dict(FINDING)], "t")
    saved = bridge.module.recall_goal("nc1")
    entry = saved["review_rounds_history"][-1]
    assert saved["review_repeats"] == 0 and "repeat_of" not in str(entry["findings"]) and entry.get("unchanged_head")
    assert entry["fix_round_no_commit"] is True and saved["fix_rounds_refunded"] == 1 and saved["auto_fix_rounds"] == 0
    assert saved["repeat_escalations"] == 1, "the author moves up because the round never ran, not because of a repeat"
    assert fixround and saved["fix_rounds_history"][-1]["no_commit"]


def test_the_same_finding_against_a_moved_head_is_still_a_repeat(bridge, monkeypatch):
    _stub_landing(bridge, monkeypatch)
    import rigcore.findings as F
    seen = F.mark_repeats([FINDING], {}, 1)[2]
    bridge.module.save_goal("nc2", {"branch": "task/x", "projects": ["demo"], "review_rounds": 1, "review_verdict": "changes",
                                    "review_last_head": "aaaaaaa1", "review_started_head": "bbbbbbb2",
                                    "review_findings": [FINDING], "review_finding_seen": seen,
                                    "auto_fix_rounds": 1, "rounds_split": 1,
                                    "fix_rounds_history": [{"round": 1, "head": "aaaaaaa1", "at": 1.0}]})
    bridge.module.land_review_round("nc2", "strong", bridge.module.VERDICT_CHANGES, [dict(FINDING)], "t")
    saved = bridge.module.recall_goal("nc2")
    assert saved["review_repeats"] == 1 and saved["review_rounds_history"][-1]["repeat_of"] == [1]
    assert saved["auto_fix_rounds"] == 1, "the round ran: the head moved"


# -------------------------------------- 4. an heir that never started is resumed once, then released and given back

def _heir_world(monkeypatch, bridge, *, status="paused", calls=1, head="aaaa111", age=3600.0, resumed=0.0):
    import rigcore.review.sweeps as S
    now = 1_000_000.0
    bridge.module.save_goal("parent1", {"handed_over": "heir1", "branch": "task/x", "projects": ["demo"],
                                        "auto_fix_rounds": 0, "rounds_split": 1})
    entry = {"round": 1, "head": "aaaa111", "at": now - age, "heir": "heir1"}
    if resumed:
        entry["resumed"] = now - resumed
    bridge.module.save_goal("heir1", {"branch": "task/x", "projects": ["demo"], "inherit_of": "parent1",
                                      "auto_fix_rounds": 1, "rounds_split": 1, "fix_rounds_history": [entry]})
    calls_made = {"resume": [], "abandon": [], "notes": []}
    monkeypatch.setattr(S._canvas, "oh_get", lambda path: {"execution_status": status})
    monkeypatch.setattr(S._git, "branch_head", lambda cid, project: head)
    monkeypatch.setattr(S._room, "conversation_calls", lambda cid: calls)
    monkeypatch.setattr(S._room, "resume_or_push", lambda cid, restore=False: calls_made["resume"].append((cid, restore)))
    monkeypatch.setattr(S._handover, "abandon_heir", lambda cid: calls_made["abandon"].append(cid))
    monkeypatch.setattr(S._notify, "card_note", lambda cid, text: calls_made["notes"].append(cid) or True)
    return S, now, calls_made


def test_an_heir_that_never_started_is_resumed_once_after_the_grace(bridge, monkeypatch):
    S, now, made = _heir_world(monkeypatch, bridge)
    assert S.check_unstarted_fix_rounds(now) == 1
    assert made["resume"] == [("heir1", True)] and not made["abandon"]
    assert bridge.module.recall_goal("heir1")["fix_rounds_history"][-1]["resumed"] == now
    assert S.check_unstarted_fix_rounds(now + 60) == 0, "one resume, then a grace to let it start"


def test_an_heir_still_idle_one_grace_after_its_resume_is_released_and_its_round_not_charged(bridge, monkeypatch):
    S, now, made = _heir_world(monkeypatch, bridge, resumed=S_GRACE + 60)
    assert S.check_unstarted_fix_rounds(now) == 1
    assert made["abandon"] == ["heir1"] and not made["resume"]
    heir = bridge.module.recall_goal("heir1")["fix_rounds_history"][-1]
    assert heir["released"] and heir["refunded"] and heir["settled"]
    parent = bridge.module.recall_goal("parent1")
    assert "handed_over" not in parent and parent["auto_fix_rounds"] == 0, "the predecessor never counted the round"
    assert made["notes"] == ["parent1"]
    assert S.check_unstarted_fix_rounds(now + 10) == 0, "settled: not released twice"


S_GRACE = 15 * 60


def test_an_heir_that_is_working_or_has_worked_or_moved_the_branch_is_left_alone(bridge, monkeypatch):
    S, now, made = _heir_world(monkeypatch, bridge, status="running")
    assert S.check_unstarted_fix_rounds(now) == 0 and not made["resume"] and not made["abandon"]
    S, now, made = _heir_world(monkeypatch, bridge, calls=40)
    assert S.check_unstarted_fix_rounds(now) == 0 and not made["resume"] and not made["abandon"]
    S, now, made = _heir_world(monkeypatch, bridge, head="cccc333")
    assert S.check_unstarted_fix_rounds(now) == 0 and not made["abandon"]
    assert bridge.module.recall_goal("heir1")["fix_rounds_history"][-1]["settled"] is True


def test_a_young_round_is_not_judged_yet(bridge, monkeypatch):
    S, now, made = _heir_world(monkeypatch, bridge, age=60.0)
    assert S.check_unstarted_fix_rounds(now) == 0 and not made["resume"]


def test_the_check_is_gated_and_runs_from_the_stale_verdict_sweep(bridge, monkeypatch):
    import rigcore.review.sweeps as S
    ran = []
    monkeypatch.setattr(S, "check_unstarted_fix_rounds", lambda now=None: ran.append(now) or 0)
    monkeypatch.setattr(S, "sweep_stale_changes_verdicts", lambda dry_run=False: 0)
    S._FIX_ROUNDS_CHECKED_AT[0] = 0.0
    S.maybe_sweep_stale_changes_verdicts()
    S.maybe_sweep_stale_changes_verdicts()
    assert len(ran) == 1


# --------------------------------------------------------------------------------- 5. the safe-code-changes hook

def _hook():
    spec = importlib.util.spec_from_file_location(
        "skill_on_tool_p3", os.path.join(conftest.REPO_ROOT, "devtools-stacks", "canvas-workspace", "skill-on-tool.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("command", [
    "git branch --show-current", "git status", "git status --short && git log --oneline -5", "ls -la", "cat README.md",
    "git -C /workspace/vicus diff main...task/x 2>&1 | head -50", "git show task/x:src/a.ts", "sed -n '1,40p' src/a.ts",
    "cd /workspace/vicus && git rev-parse HEAD", "find . -name '*.php' | head", "git worktree list", "git branch -a",
])
def test_a_command_that_only_reads_does_not_get_the_safe_code_changes_rules(command):
    hook = _hook()
    assert hook.read_only_command(command) is True, command
    assert hook.exempt_from_safe_code_changes({"working_dir": "/workspace/vicus"}, {"command": command}) == "read-only command"


@pytest.mark.parametrize("command", [
    "git commit -m x", "git add -A", "git branch new-branch", "git checkout task/x", "git status > out.txt", "rm -rf build",
    "sed -i 's/a/b/' f", "find . -delete", "cat a | tee b", "git worktree remove x", "echo $(git reset --hard)", "git push",
])
def test_a_command_that_changes_something_still_gets_them(command):
    hook = _hook()
    assert hook.read_only_command(command) is False, command
    assert hook.exempt_from_safe_code_changes({"working_dir": "/workspace/vicus"}, {"command": command}) == ""


def test_a_reviewers_own_tree_is_exempt_whatever_it_runs():
    hook = _hook()
    event = {"working_dir": "/workspace/.worktrees/rev-abcd1234/vicus"}
    assert hook.exempt_from_safe_code_changes(event, {"command": "git commit -m x"}) == "reviewer room"


def test_the_hook_lets_a_first_read_only_terminal_call_through_without_spending_the_skill(monkeypatch, tmp_path, capsys):
    hook = _hook()
    import io
    import json
    monkeypatch.setattr(hook, "STATE_DIR", str(tmp_path))
    event = {"tool_name": "terminal", "session_id": "room0001", "working_dir": "/workspace/vicus",
             "tool_input": {"command": "git branch --show-current"}}
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(event)))
    assert hook.main() == 0 and capsys.readouterr().out == ""
    assert os.listdir(str(tmp_path)) == [], "nothing was recorded as injected, so the rules still arrive at the first real git write"


# ------------------------------------------------------------------------------------ 6. an heir holds a place an hour

def test_places_stale_shortens_only_an_heirs_hold():
    import rigcore.common.places as P
    long_ago, now = 1000.0, 1000.0 + 2 * 3600
    assert P.stale({"inherit_of": "p"}, long_ago, now) is True and P.HEIR_HOLD_H == 1.0
    assert P.stale({}, long_ago, now) is False and P.stale(None, long_ago, now) is False
    assert P.stale({}, long_ago, long_ago + 7 * 3600) is True


def test_a_paused_heir_stops_holding_its_project_after_an_hour_and_an_ordinary_room_after_six(bridge, monkeypatch):
    import rigcore.admission as A
    held = {"heir0001": {"inherit_of": "parent01"}, "room0001": {}}
    ago = {}
    monkeypatch.setattr(A._records, "recall_goal", lambda cid: held.get(cid) or {})
    monkeypatch.setattr(A._canvas, "room_step", lambda cid, created="": time.time() - ago[cid])

    def stale(cid, seconds):
        ago[cid] = seconds
        return A._places.stale(A._records.recall_goal(cid), A._canvas.room_step(cid))
    assert stale("heir0001", 2 * 3600) is True
    assert stale("heir0001", 1200) is False
    assert stale("room0001", 2 * 3600) is False
    assert stale("room0001", 7 * 3600) is True


def test_rig_autodispatch_reads_the_same_rule(tmp_path):
    goal_dir = tmp_path / "goals"
    goal_dir.mkdir()
    import json
    (goal_dir / "heir0001.goal.json").write_text(json.dumps({"inherit_of": "parent01"}), encoding="utf-8")
    ad = conftest.load_autodispatch(tmp_path, env={"AUTODISPATCH_GOAL_DIR": str(goal_dir)})
    now = time.time()
    assert ad.room_still_holds({"cid": "heir0001", "status": "paused", "last_step": now - 2 * 3600}) is False
    assert ad.room_still_holds({"cid": "plain001", "status": "paused", "last_step": now - 2 * 3600}) is True
