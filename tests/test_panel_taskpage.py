"""`GET /api/dash/task-page` is assembled by `rigcore.panel.taskpage`: why a task is not merged yet, its stages, its
attempts, the check, the assumptions, the spend and the Review section. Nothing here decides: the state is
`rigcore.panel.states`, whether a merge is allowed is the bridge's `merge_ok`, the owner's buttons are the inbox card's.

The owner's edits to a task file are `rigcore.panel.taskfile`: pure text edits, and one commit through
`rigcore.split.commit_files` (tested here against a real throwaway git repository, never a project).
"""
import os
import subprocess

import conftest  # noqa: F401  (puts rigcore on sys.path the way every other test does)
from rigcore.panel import taskfile as tf
from rigcore.panel import taskpage as tp

CID = "aaaaaaaa-1111-2222-3333-444444444444"
OLD = "bbbbbbbb-1111-2222-3333-444444444444"


def room(cid=CID, **fields):
    return dict({"room_id": cid, "cid": cid, "status": "finished", "queue": "reasoning", "created": "2026-10-03T21:00:00Z",
                 "updated": "2026-10-03T22:00:00Z", "model": "nvidia_nim/nvidia/nemotron-3-super-120b-a12b",
                 "merge_ok": False, "merge_why": "останній прогін червоний: 3 failed", "branch": "task/x"}, **fields)


def row(task="demo-1", **fields):
    return dict({"id": task, "boxes": 4, "todo": 2, "blocked_on": "", "depends_on": "", "owner_hold": None, "age": 0.5,
                 "about": "about it", "acceptance": "it works", "assumptions": [], "room": {}}, **fields)


def page(**kw):
    kw.setdefault("rooms", [room()])
    kw.setdefault("row", row(room=kw["rooms"][0] if kw["rooms"] else {}))
    kw.setdefault("goals", {})
    kw.setdefault("card", {})
    return tp.task_page("demo", "demo-1", kw.pop("row"), kw.pop("rooms"), kw.pop("goals"), kw.pop("card"), **kw)


def items(out):
    return {i["key"]: (i["status"], i["code"]) for i in out["why"]["items"]}


# ------------------------------------------------------------------ why it is not merged yet

def test_every_gate_condition_is_its_own_line_and_the_bridges_merge_ok_has_the_last_word():
    goal = {"review_ok": False, "review_rounds": 3, "review_verdict": "changes", "review_findings": [{"what": "x"}],
            "test_green": False, "test_line": "3 failed / 446 passed", "check_cmd": "php artisan test", "check_green": False,
            "check_state": "red", "check_line": "1 failed"}
    card = {"hygiene": {"ok": False, "line": "2 files", "items": [{"project": "demo", "path": "a.log", "what": "junk"}]},
            "validate": {"ok": True, "line": "0 errors"}}
    out = page(goals={CID: goal}, card=card)
    assert items(out) == {"review": ("no", "changes"), "run": ("no", "red"), "check": ("no", "red"), "hygiene": ("no", "fail"),
                          "validate": ("ok", "ok"), "gate": ("no", "shut"), "automerge": ("na", "off")}
    assert out["why"]["gate"] == {"open": False, "why": "останній прогін червоний: 3 failed"}
    hygiene = [i for i in out["why"]["items"] if i["key"] == "hygiene"][0]
    assert hygiene["vars"]["items"] == [{"project": "demo", "path": "a.log", "kind": "", "what": "junk"}]


def test_an_open_gate_is_the_bridges_answer_and_nothing_recomputed_here():
    out = page(rooms=[room(merge_ok=True, merge_why="зелений прогін")], goals={CID: {"review_ok": True, "test_green": False}},
               automerge=True)
    assert out["why"]["gate"]["open"] is True, "merge_ok wins over a stale test_green in the record"
    assert items(out)["automerge"] == ("ok", "on")


def test_a_task_with_no_room_has_no_checklist_and_nothing_to_decide():
    out = page(rooms=[], row=row())
    assert out["why"]["items"] == [] and out["cid"] == ""
    assert all(not d["on"] and d["off"] == "no_room" for d in out["review"]["decide"].values())


def test_base_note_and_the_previous_attempts_ending_are_carried():
    old = room(OLD, created="2026-10-01T10:00:00Z", status="error", outcome_note="done, але прогін червоний")
    out = page(rooms=[room(base_note="база: master"), old])
    assert out["why"]["base_note"] == "база: master"
    assert out["why"]["previous"] == {"cid8": OLD[:8], "ending": "done, але прогін червоний", "error": None}


# ------------------------------------------------------------------ the state is the one vocabulary

def test_the_header_state_is_states_py_s_answer():
    out = page(row=row(room=room(merge_ok=True, status="finished")), rooms=[room(merge_ok=True)])
    assert (out["state"], out["next_actor"], out["reason"]["code"]) == ("mergeable", "owner", "merge_ok")
    assert out["next"]["kind"] == "merge", "the owner's card for this task is the inbox's, buttons and all"
    assert {a["key"] for a in out["next"]["actions"]} == {"merge", "park", "reviewer"}


def test_an_open_question_of_the_room_is_the_next_card():
    ask = {CID: {"cid": CID, "question": "A or B?", "options": ["A", "B"], "multi": False, "default": "", "wait_minutes": 0,
                 "asked_at": 0, "chosen": []}}
    out = page(asks=ask)
    assert out["state"] == "needs" and out["next"]["kind"] == "ask" and out["next"]["ask"]["options"] == ["A", "B"]


def test_a_closed_task_with_a_merged_room_reads_merged():
    out = page(row={}, rooms=[room(merged=True)])
    assert out["state"] == "merged" and out["open"] is False and out["next"] is None


# ------------------------------------------------------------------ stages, attempts, check, assumptions, spend

def test_stages_come_in_depends_on_order_each_with_its_own_state_and_merged_ones_are_counted():
    siblings = [row("demo-1", blocked_on="split into demo-1-s1, demo-1-s2, demo-1-s3"),
                row("demo-1-s3", parent_task="demo-1", depends_on="demo-1-s2"),
                row("demo-1-s2", parent_task="demo-1", depends_on="demo-1-s1"),
                row("demo-1-s1", parent_task="demo-1", room=room("cccccccc-0", merge_ok=True))]
    out = page(row=siblings[0], rooms=[], siblings=siblings, closed=["demo-1-s0-make-the-check", "other"])
    assert out["umbrella"] is True
    assert [s["id"] for s in out["stages"]["rows"]] == ["demo-1-s1", "demo-1-s2", "demo-1-s3"]
    assert [s["state"] for s in out["stages"]["rows"]] == ["mergeable", "waiting", "waiting"]
    assert (out["stages"]["merged"], out["stages"]["total"]) == (1, 4)


def test_attempts_carry_lane_full_route_switches_clean_rounds_and_regressions_newest_first():
    goal_old = {"model_switches": [{"at": 1, "from": "reasoning", "to": "plan-paid", "why": "4 failed rounds", "failed_rounds": 4}],
                "clean_rounds": [{"at": 2, "reason": "lane_switch", "events": 2663, "note_tokens": 315, "worker_lane": "strong"}],
                "round_regressions": [{"round": 3, "best_round": 2, "reasons": ["32 червоних проти 12"], "reasons_en": ["32 red vs 12"]}]}
    out = page(rooms=[room(), room(OLD, created="2026-10-01T10:00:00Z", queue="plan-paid", last_chance_usd=0.41, spend=0.5)],
               goals={OLD: goal_old})
    first, second = out["attempts"]
    assert (first["cid"], first["current"], first["lane"]) == (CID, True, "reasoning")
    assert first["model"] == "nvidia_nim/nvidia/nemotron-3-super-120b-a12b", "the full route, never shortened"
    assert second["switches"][0]["to"] == "plan-paid" and second["clean_rounds"][0]["events"] == 2663
    assert second["regressions"][0]["reasons"] == ["32 червоних проти 12"]


def test_spend_is_shown_only_when_something_was_paid():
    assert page()["spend"] is None
    out = page(rooms=[room(last_chance_usd=0.41, spend=0.49)])
    assert out["spend"] == {"total": 0.49, "last_chance": 0.41}


def test_check_and_assumptions_come_from_the_record_and_the_task_file():
    goal = {"check_cmd": "php artisan test --filter=X", "check_state": "unmeasured", "check_line": "no tree"}
    out = page(goals={CID: goal}, row=row(assumptions=["a -> b"], room=room()))
    assert out["check"]["code"] == "unmeasured" and out["check"]["vars"]["cmd"].startswith("php artisan")
    assert out["assumptions"] == ["a -> b"]


# ------------------------------------------------------------------ the Review section

def goal_with_rounds():
    hist = [{"round": 12, "model": "nemotron", "author_model": "gemini/g", "reviewer_model": "nemotron", "same_model": False,
             "verdict": "changes", "findings": [{"severity": "blocker", "where": "app/C.php:188", "what": "ACTIVE before checkout"}]},
            {"round": 3, "model": "n", "author_model": "n", "reviewer_model": "n", "same_model": True, "verdict": "changes",
             "findings": []}]
    log = [[r, "changes", r == 1] for r in range(1, 13)]
    return {"review_rounds_history": hist, "review_round_log": log, "review_findings": hist[0]["findings"], "review_verdict": "changes"}


def test_rounds_carry_author_reviewer_models_and_the_same_model_flag_older_rounds_only_their_verdict():
    rounds = tp.rounds_of(goal_with_rounds())
    assert [r["round"] for r in rounds] == list(range(12, 0, -1))
    twelve = rounds[0]
    assert (twelve["author"], twelve["reviewer"], twelve["same_model"], twelve["detail"]) == ("gemini/g", "nemotron", False, True)
    three = [r for r in rounds if r["round"] == 3][0]
    assert three["same_model"] is True and three["detail"] is True
    one = rounds[-1]
    assert one["detail"] is False and one["same_model"] is True and one["author"] == "", "an old round has no models to show"


def test_a_finding_is_anchored_to_file_and_line_and_one_without_a_line_is_not():
    assert tp.anchor("app/C.php:188") == {"file": "app/C.php", "line": 188}
    assert tp.anchor("app/C.php:188 (deleted line)") == {"file": "app/C.php", "line": 188}
    assert tp.anchor("somewhere in the tests") is None and tp.anchor("") is None
    out = page(goals={CID: goal_with_rounds()})
    finding = out["review"]["findings"][0]
    assert finding["anchor"] == {"file": "app/C.php", "line": 188} and finding["severity"] == "blocker"
    assert out["review"]["same_model"] == 2 and out["review"]["verdict"] == "changes"


def test_the_decisions_merge_is_off_while_the_gate_is_shut_and_overrule_only_then():
    shut = page()["review"]["decide"]
    assert shut["merge"] == {"on": False, "off": "gate"} and shut["overrule"]["on"] is True
    assert shut["fix"]["on"] and shut["park"]["on"]
    opened = page(rooms=[room(merge_ok=True)])["review"]["decide"]
    assert opened["merge"] == {"on": True, "off": None} and opened["overrule"] == {"on": False, "off": "gate_open"}


def test_the_card_record_brings_its_extra_actions_preview_and_notes():
    card = {"actions": ["fix", "overrule", "reviewer", "buildfix"], "preview": {"state": "failed", "errors": ["TS2304"]},
            "notes": [{"at": "2026-10-03T22:00", "text": "n", "sent": False}], "merge_check": ["ok"],
            "outcome": {"state": "refused", "text": "no", "at": "t", "source": "panel"}}
    got = page(card=card)["review"]["card"]
    assert got["actions"] == ["fix", "overrule", "reviewer", "buildfix"] and got["preview"]["state"] == "failed"
    assert got["notes"][0]["sent"] is False and got["outcome"]["state"] == "refused"
    assert page()["review"]["card"]["preview"] is None


def test_the_owners_unsent_comments_are_counted():
    assert page(draft={"comments": [{}, {}], "note": "hi"})["review"]["comments"] == 2


# ------------------------------------------------------------------ the task file edits

FILE = ("---\nid: demo-1\nassumptions:\n  - \"a -> b\"\n  - \"c -> d\"\nblocked_on: \"wants a split by a person: too big\"\n"
        "severity: minor\n---\n\n# demo-1\n\n- [x] one\n- [x] two\n")


def test_changing_an_assumption_rewrites_that_line_only():
    text, why = tf.set_assumption(FILE, 1, "c -> e")
    assert why == "" and '  - "c -> e"' in text and '  - "a -> b"' in text and '"c -> d"' not in text
    assert text.replace('"c -> e"', '"c -> d"') == FILE
    assert tf.set_assumption(FILE, 2, "x")[1] == "no such assumption"
    assert tf.set_assumption(FILE, 0, "  ")[1] == "the assumption is empty"
    assert tf.set_assumption("---\nid: x\n---\n", 0, "y")[1] == "the task has no assumptions"


def test_only_a_split_by_a_person_mark_is_cleared_never_another_reason():
    text, why = tf.clear_split_mark(FILE)
    assert why == "" and "blocked_on" not in text and "severity: minor" in text
    other = FILE.replace("wants a split by a person: too big", "owner: pick a vendor")
    assert tf.clear_split_mark(other) == (None, "the task is not waiting for a split by a person")


def test_a_note_is_appended_and_a_sent_back_task_gets_an_open_box():
    text, why = tf.add_note(FILE, "Use manual.\nSecond line.", "2026-10-04")
    assert why == "" and text.endswith("## Owner's note (2026-10-04)\n\nUse manual.\nSecond line.\n")
    again, _ = tf.add_note(FILE, "Not done: the cancel button.\nmore", "2026-10-04", reopen=True)
    assert again.rstrip().endswith("- [ ] Not done: the cancel button.")
    assert tf.add_note(FILE, "  ", "2026-10-04")[1] == "the note is empty"


def _repo(tmp_path):
    root = tmp_path / "proj"
    (root / "docs" / "TASKS").mkdir(parents=True)
    (root / ".freellm").mkdir()
    (root / ".freellm" / "branch").write_text("main\n")
    (root / "docs" / "TASKS" / "demo-1.md").write_text(FILE, encoding="utf-8", newline="\n")
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    for cmd in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "init"]):
        subprocess.run(["git", "-C", str(root)] + cmd, check=True, env=env, capture_output=True)
    return root


def test_an_edit_lands_as_one_commit_on_the_working_branch(tmp_path):
    root = _repo(tmp_path)
    sha, why = tf.edit(str(root), "assume", "demo-1", str(tmp_path), "2026-10-04", index=0, text="a -> z")
    assert why == "" and len(sha) >= 7
    assert '"a -> z"' in (root / "docs" / "TASKS" / "demo-1.md").read_text(encoding="utf-8")
    log = subprocess.run(["git", "-C", str(root), "log", "--format=%s"], capture_output=True, text=True).stdout.splitlines()
    assert len(log) == 2 and "assumption 0 changed by the owner" in log[0]


def test_an_edit_that_is_refused_writes_nothing(tmp_path):
    root = _repo(tmp_path)
    before = (root / "docs" / "TASKS" / "demo-1.md").read_text(encoding="utf-8")
    assert tf.edit(str(root), "assume", "demo-1", str(tmp_path), "d", index=9, text="x") == ("", "no such assumption")
    assert tf.edit(str(root), "nope", "demo-1", str(tmp_path), "d") == ("", "unknown edit")
    assert tf.edit(str(root), "whole", "missing", str(tmp_path), "d") == ("", "no such open task file")
    (root / "docs" / "TASKS" / "demo-1.md").write_text(before + "\nuncommitted\n", encoding="utf-8")
    sha, why = tf.edit(str(root), "note", "demo-1", str(tmp_path), "d", text="hi")
    assert sha == "" and "uncommitted edits" in why, "the owner's own work in the file is never overwritten"


def test_a_rooms_raw_failure_reaches_the_page_only_as_a_kind_and_scrubbed_text():
    key = "AIza" + "B" * 30
    old = room(OLD, created="2026-10-01T10:00:00Z", status="error", fail_detail="401 Unauthorized, key " + key)
    attempt = next(a for a in page(rooms=[room(), old])["attempts"] if a["cid8"] == OLD[:8])
    assert attempt["ending"] == "" and attempt["error"]["kind"] == "auth" and key not in attempt["error"]["raw"]


# ------------------------------------------------------------------ the 2026-10-04 live review 2

BLOCKERS = [{"severity": "blocker", "where": "", "what": "this undoes the fix that closed vicus-billing-12 and the e2e scenario for it"}] * 5


def test_the_review_row_agrees_with_the_review_section_a_returned_review_is_changes_even_with_a_reviewer_room_on_record():
    """vicus-e2e-60: the checklist said 'review is running' beside 5 open blocker findings, because the reviewer room's id stays on
    the record after its verdict and the running test came before the verdict test."""
    goal = {"review_verdict": "changes", "review_cid": "dddddddd-1111", "review_rounds": 4, "review_findings": BLOCKERS}
    out = page(goals={CID: goal})
    row_ = [i for i in out["why"]["items"] if i["key"] == "review"][0]
    assert (row_["status"], row_["code"]) == ("no", "changes")
    assert row_["vars"]["findings"] == len(out["review"]["findings"]) == 5 and row_["vars"]["blockers"] == 5
    assert out["review"]["verdict"] == "changes"
    running = page(goals={CID: {"review_cid": "dddddddd-1111", "review_rounds": 1}})
    assert items(running)["review"] == ("na", "running"), "a review still running, with no verdict, is running"


def test_one_plain_line_says_what_would_merge_the_task_built_from_the_rows_the_list_shows():
    goal = {"review_verdict": "changes", "review_rounds": 4, "review_findings": BLOCKERS, "test_green": True, "test_line": "ok"}
    card = {"hygiene": {"ok": False, "line": "13 files", "items": []}, "validate": {"ok": True, "line": "ok"}}
    out = page(goals={CID: goal}, card=card)
    merge = out["why"]["merge"]
    assert merge["code"] == "need" and merge["vars"] == {"then": "owner"}
    assert [(n["key"], n["code"]) for n in merge["need"]] == [("review", "changes"), ("hygiene", "fail")]
    assert out["why"]["merge"]["need"][0]["vars"]["blockers"] == 5
    auto = page(goals={CID: goal}, card=card, automerge=True)["why"]
    assert auto["merge"]["vars"] == {"then": "auto"}
    assert [i for i in auto["items"] if i["key"] == "automerge"][0]["status"] == "na", "never a green tick while the gate is shut"
    assert items(page(goals={CID: goal}, card=card, automerge=True))["automerge"] == ("na", "waits")


def test_the_merge_line_is_auto_when_the_gate_is_open_and_the_rig_merges_and_the_owners_when_it_does_not():
    goal = {"review_ok": True, "test_green": True}
    clean = {"hygiene": {"ok": True, "line": "clean"}, "validate": {"ok": True, "line": "ok"}}
    shut_only = page(rooms=[room(merge_ok=False, merge_why="ворота: чекають гілку")], goals={CID: goal}, card=clean,
                     automerge=True)["why"]["merge"]
    assert shut_only == {"code": "need", "vars": {"then": "auto"},
                         "need": [{"key": "gate", "code": "shut", "vars": {"why": "ворота: чекають гілку"}}]}, "the gate's own reason when no row is unmet"
    opened = page(rooms=[room(merge_ok=True, merge_why="зелений")], goals={CID: goal}, card=clean, automerge=True)["why"]
    assert opened["merge"]["code"] == "auto" and items(page(rooms=[room(merge_ok=True)], goals={CID: goal}, automerge=True))["automerge"] == ("ok", "on")
    assert page(rooms=[room(merge_ok=True)], goals={CID: goal})["why"]["merge"]["code"] == "owner"
    merged = page(rooms=[room(merged="true")], row={})["why"]["merge"]
    assert merged["code"] == "merged" and merged["need"] == []


def test_a_finding_that_names_a_file_and_no_line_says_which_file_and_one_that_names_nothing_says_nothing():
    named = tp._finding({"severity": "Blocker", "where": "app/Billing/TariffChangePlan.php", "what": "x"})
    assert named["anchor"] is None and named["file"] == "app/Billing/TariffChangePlan.php" and named["severity"] == "blocker"
    assert tp._finding({"where": "app/C.php:188", "what": "x"})["file"] == "", "a finding with a line is anchored, not just filed"
    nothing = tp._finding({"where": "in the tests somewhere", "what": "x"})
    assert nothing["anchor"] is None and nothing["file"] == ""


def test_a_long_finding_is_cut_at_a_word_with_no_markdown_and_the_page_gets_the_whole_of_it_up_to_a_limit():
    text = "**blocker**: " + "undoing the fix `closed` " * 120
    got = tp._finding({"what": text})["what"]
    assert "**" not in got and "`" not in got and got.endswith("…") and len(got) <= tp.FINDING_TEXT + 1
    assert tp._finding({"what": "short one"})["what"] == "short one"


def test_hygiene_paths_git_quoted_with_octal_escapes_are_decoded_and_the_about_line_has_no_markdown():
    card = {"hygiene": {"ok": False, "line": "1", "items": [{"project": "vicus", "path": '"test-results/visual-\\320\\262.png"',
                                                              "kind": "junk", "what": "already ignored"}]}}
    out = page(card=card, row=row(about="У vicus **немає жодного виклику** `app/`", room=room()))
    hygiene = [i for i in out["why"]["items"] if i["key"] == "hygiene"][0]
    assert hygiene["vars"]["items"][0]["path"] == "test-results/visual-в.png"
    assert out["about"] == "У vicus немає жодного виклику app/"
