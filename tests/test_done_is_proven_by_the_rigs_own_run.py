"""A `done` is proven by the rig's own evidence, never by a literal quote (pie-js-53 stage s2: 11 rooms in 25 hours for one test file; room 2953e9b4 said
done with a review ok in one round and was classed "ended badly: done over a bad run (the acceptance quote is in no output of the room's own calls)", and
every later room was cut from the base citing that verdict).

Rules under test, with fixtures shaped like that room:
  * the task's check measured green on the head by the rig: the quote is a soft note, the attempt is never bad, even a refusal (`partial`) over the quote;
  * no measurement of the head yet, the review approved it: the check is measured (no new room); only a red or unrunnable check makes the attempt bad;
  * a red check on the head is bad;
  * no runnable check: the quote rule stands, but the quote is searched in the full raw log an observation points to;
  * redispatch judges the newest attempt, not the old one ranked "recommended".
"""
import io
import json
import subprocess

import conftest

import rigcore.common.i18n as i18n
import rigcore.outcome as outcome
import rigcore.review.claim as claim

HEAD = "a" * 40
CHECK = "npx vitest run packages/core/src/__tests__/menu.spec.ts"
QUOTE = "Tests 8 passed (8)"
NOT_FOUND = "the acceptance quote is not in any output of the room's own tool calls: Tests 8 passed (8)"


def _row(**extra):
    row = {"outcome": "done", "outcome_quote": QUOTE, "outcome_quote_problem": NOT_FOUND, "check_cmd": CHECK}
    row.update(extra)
    return row


def _proof(command=CHECK, tested=HEAD):
    return {"command": command, "requested_head": HEAD, "verdict": "green",
            "steps": [{"command": command, "tested_head": tested, "exit": 0, "verdict": "green"}]}


# ---------------------------------------------------------------- the rig's own green run is the proof

def test_a_head_the_rig_measured_green_is_never_bad_over_a_quote():
    row = _row(check_green=True, check_head=HEAD, check_evidence=_proof())
    assert outcome.attempt_ended_badly(row, None, HEAD) == ""
    assert outcome.done_claim_problem(row, HEAD) == ""
    assert outcome.soft_quote_note(row, HEAD) == i18n.t("outcome.quote_soft", problem=NOT_FOUND)          # kept as a note


def test_a_refusal_over_the_quote_is_no_bad_attempt_when_the_head_is_green():
    row = _row(outcome="partial", outcome_claimed="done", check_green=True, check_head=HEAD, check_evidence=_proof())
    assert outcome.attempt_ended_badly(row, None, HEAD) == ""
    assert outcome.attempt_ended_badly(dict(row, check_green=None), None, HEAD)           # the same row with no measurement: the room said partial


def test_a_green_run_of_another_head_does_not_vouch():
    row = _row(check_green=True, check_head="b" * 40, check_evidence=_proof(tested="b" * 40))
    assert "acceptance quote" in outcome.attempt_ended_badly(row, None, HEAD)


def test_broad_legacy_or_wrong_command_green_does_not_replace_acceptance():
    suite = dict(outcome="done", outcome_quote_problem=NOT_FOUND, test_green=True, test_head=HEAD)
    assert outcome.done_claim_problem(suite, HEAD) == NOT_FOUND
    row = _row(check_green=True, check_head=HEAD)
    assert outcome.done_claim_problem(row, HEAD) == NOT_FOUND
    assert outcome.done_claim_problem(dict(row, check_evidence=_proof("npm test")), HEAD) == NOT_FOUND
    assert outcome.done_claim_problem(dict(row, check_evidence=_proof(tested="b" * 40)), HEAD) == NOT_FOUND


def test_a_red_check_on_the_head_is_a_bad_attempt_even_with_a_good_quote():
    row = {"outcome": "done", "check_cmd": CHECK, "check_green": False, "check_head": HEAD, "check_line": "menu.spec.ts: 2 failed"}
    why = outcome.attempt_ended_badly(row, None, HEAD)
    assert i18n.t("outcome.check_red", line="")[:20] in why and "2 failed" in why


# ---------------------------------------------------------------- no measurement yet: the check is run, not the quote read

def test_an_approved_done_with_only_a_quote_problem_is_measured_before_it_is_judged():
    asked = []
    row = _row(review_ok=True, review_ok_head=HEAD)

    def measure(record, head):
        asked.append(head)
        return "pending"
    assert outcome.attempt_ended_badly(row, None, HEAD, measure) == ""                 # being measured: not bad
    assert asked == [HEAD]
    assert outcome.attempt_ended_badly(row, None, HEAD, lambda r, h: "green") == ""
    assert i18n.t("outcome.check_red", line="")[:20] in outcome.attempt_ended_badly(row, None, HEAD, lambda r, h: "red")
    assert i18n.t("outcome.check_unrunnable", line="")[:20] in outcome.attempt_ended_badly(row, None, HEAD, lambda r, h: "unrunnable")


def test_the_quote_rule_stands_when_the_review_did_not_approve_this_head():
    measure = lambda record, head: "green"                                              # noqa: E731
    assert outcome.attempt_ended_badly(_row(review_ok=True, review_ok_head="c" * 40), None, HEAD, measure)
    assert outcome.attempt_ended_badly(_row(), None, HEAD, measure)
    no_check = {"outcome": "done", "outcome_quote_problem": NOT_FOUND, "review_ok": True, "review_ok_head": HEAD}
    assert outcome.attempt_ended_badly(no_check, None, HEAD, measure)                  # no runnable check: the quote is all there is


def test_a_promise_to_pass_over_a_red_run_is_still_bad():
    row = {"outcome": "done", "outcome_quote_problem": "the acceptance quote promises a pass", "test_green": False, "test_line": "vicus: Tests: 12 failed",
           "review_ok": True, "review_ok_head": HEAD, "check_cmd": CHECK}
    assert "12 failed" in outcome.attempt_ended_badly(row, None, HEAD, lambda r, h: "green")


# ---------------------------------------------------------------- no runnable check: the quote is searched in the full raw log

def _observation(text):
    return {"kind": "ObservationEvent", "observation": {"content": [{"text": text}]}}


def test_the_quote_cut_out_of_an_observation_is_in_the_raw_file_it_points_to(tmp_path, monkeypatch):
    raw_dir = tmp_path / "sk-raw"
    raw_dir.mkdir()
    raw = raw_dir / "unit-20261118-0001.log"
    raw.write_text("RUN v2\n" + "noise\n" * 500 + " Test Files  1 passed (1)\n      Tests  8 passed (8)\n", encoding="utf-8")
    shown = "RUN v2\n[obs-cap:unit] full output saved to %s (3000 chars, 503 lines) - read it with grep -n\n" % raw
    events = [_observation(shown)]
    assert outcome.raw_log_paths(events) == [str(raw)]
    assert outcome.quote_problem(QUOTE, outcome.tool_output_text(events)) != ""                          # the observation alone has not got it
    monkeypatch.setattr(claim, "RAW_ROOTS", (str(raw_dir) + "/",))
    texts = claim.raw_log_texts(outcome.raw_log_paths(events))
    assert len(texts) == 1
    assert outcome.quote_problem(QUOTE, outcome.tool_output_text(events, texts)) == ""


def test_a_raw_path_outside_the_log_directories_is_never_read(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("Tests 8 passed (8)", encoding="utf-8")
    assert claim.raw_log_texts([str(secret), "/sk-raw/../etc/passwd"]) == []


# ---------------------------------------------------------------- the claim is kept, not refused, while the check is measured

def test_a_done_with_only_a_quote_problem_is_kept_and_its_check_measured(monkeypatch):
    store = _row(branch="task/x-1")
    started = []
    monkeypatch.setattr(claim._records, "recall_goal", lambda cid: dict(store))
    monkeypatch.setattr(claim._records, "save_goal", lambda cid, row: store.update(row))
    monkeypatch.setattr(claim._git, "row_head", lambda cid, row: HEAD)
    monkeypatch.setattr(claim._check, "declared_check", lambda cid, row=None: CHECK)
    monkeypatch.setattr(claim._check, "measure_in_background", lambda cid, head: started.append((cid, head)) or "pending")
    assert claim.reject_done_over_bad_run("2953e9b4") == ""
    assert started == [("2953e9b4", HEAD)] and store["outcome"] == "done"                  # not ended as partial
    assert store["outcome_quote_deferred"].startswith(i18n.t("review.reviewer.quote_deferred", problem=NOT_FOUND)[:30])


def test_a_done_over_a_red_run_is_still_refused_with_a_check_declared(monkeypatch):
    store = _row(branch="task/x-1", test_green=False, test_line="vicus: Tests: 12 failed, 290 passed")
    monkeypatch.setattr(claim._records, "recall_goal", lambda cid: dict(store))
    monkeypatch.setattr(claim._records, "save_goal", lambda cid, row: store.update(row))
    monkeypatch.setattr(claim._git, "row_head", lambda cid, row: HEAD)
    monkeypatch.setattr(claim._check, "declared_check", lambda cid, row=None: CHECK)
    monkeypatch.setattr(claim._check, "measure_in_background", lambda cid, head: (_ for _ in ()).throw(AssertionError("a red run is not measured away")))
    monkeypatch.setattr(claim._notify, "card_note", lambda cid, text, keyboard=None: None)
    assert "12 failed" in claim.reject_done_over_bad_run("2953e9b4")
    assert store["outcome"] == "done" and "outcome_quote_deferred" not in store          # refused as before, nothing deferred


# ---------------------------------------------------------------- redispatch judges the NEWEST attempt

OLD_CID = "2953e9b4-0000-4000-8000-000000000001"
NEW_CID = "f38f0835-0000-4000-8000-000000000002"
TASK = "pie-js-53-s2"


def _git(root, *args):
    out = subprocess.run(("git", "-c", "safe.directory=" + str(root), "-C", str(root)) + args, capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, "git %s failed: %s" % (" ".join(args), out.stderr)
    return out.stdout.strip()


def _repo(tmp_path):
    """master plus two task branches, each one commit ahead; returns (projects, root, old branch, old tip, new branch, new tip)."""
    projects = tmp_path / "projects"
    root = projects / "demo-proj"
    root.mkdir(parents=True)
    _git(root, "init", "-q", "-b", "master")
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    (root / "a.txt").write_text("one\n", encoding="utf-8")
    _git(root, "add", "a.txt")
    _git(root, "commit", "-q", "-m", "init")
    out = []
    for name in ("task/demo-proj-%s-2953e9b4" % TASK, "task/demo-proj-%s-f38f0835" % TASK):
        _git(root, "checkout", "-q", "-b", name, "master")
        (root / "a.txt").write_text("work on " + name + "\n", encoding="utf-8")
        _git(root, "commit", "-q", "-am", "work")
        out += [name, _git(root, "rev-parse", "HEAD")]
    _git(root, "checkout", "-q", "master")
    return projects, root, out[0], out[1], out[2], out[3]


def _goal(tmp_path, cid, **fields):
    (tmp_path / "run-snapshots").mkdir(exist_ok=True)
    with io.open(str(tmp_path / "run-snapshots" / (cid + ".goal.json")), "w", encoding="utf-8") as fh:
        json.dump(fields, fh)


def _server(tmp_path, projects):
    path = tmp_path / "room-failures.jsonl"
    path.write_text("", encoding="utf-8")
    return conftest.load_review_server(tmp_path, env={"PROJECTS_ROOT": str(projects), "ROOM_FAILURES_OUT": str(path)})


def _room(branch, created, **extra):
    row = {"branch": branch, "task": TASK, "projects": ["demo-proj"], "created": created, "last_try": created, "outcome": "done"}
    row.update(extra)
    return row


def test_an_old_reviewed_room_with_a_quote_problem_does_not_follow_a_newer_room_with_a_green_head(tmp_path):
    projects, root, old_branch, old_tip, new_branch, new_tip = _repo(tmp_path)
    _goal(tmp_path, OLD_CID, **_room(old_branch, 1000, outcome_quote_problem=NOT_FOUND, review_ok=True, review_ok_head=old_tip, review_verdict="ok", check_cmd=CHECK))
    _goal(tmp_path, NEW_CID, **_room(new_branch, 2000, outcome_quote_problem=NOT_FOUND, check_cmd=CHECK, check_green=True, check_head=new_tip))
    rs = _server(tmp_path, projects)
    import rigcore.panel.worktrees as worktrees
    assert worktrees.newest_task_attempt("demo-proj", TASK)[1] == NEW_CID[:8]
    got = rs.redispatch_base("demo-proj", TASK)
    assert got is None or "2953e9b4" not in got["line"]                       # never a base cut "because of" the old room


def test_when_the_newest_attempt_is_itself_bad_the_line_names_it(tmp_path):
    projects, root, old_branch, old_tip, new_branch, new_tip = _repo(tmp_path)
    _goal(tmp_path, OLD_CID, **_room(old_branch, 1000, outcome_quote_problem=NOT_FOUND, review_ok=True, review_ok_head=old_tip, review_verdict="ok", check_cmd=CHECK))
    # its red-gate rounds spent: a red run whose round is still owed is continued, not judged (tests/test_red_gate_waits_for_a_place_2026_11_22.py)
    _goal(tmp_path, NEW_CID, **_room(new_branch, 2000, test_green=False, test_line="menu: Tests: 3 failed, 5 passed", test_head=new_tip, check_fix_rounds=2, rounds_split=1))
    got = _server(tmp_path, projects).redispatch_base("demo-proj", TASK)
    assert got["kind"] == "target" and "f38f0835" in got["line"] and "2953e9b4" not in got["line"]


def test_an_approved_done_is_continued_while_its_check_is_measured_and_bad_only_when_that_is_red(tmp_path, monkeypatch):
    projects, root, old_branch, old_tip, _new_branch, _new_tip = _repo(tmp_path)
    _git(root, "branch", "-D", _new_branch)
    _goal(tmp_path, OLD_CID, **_room(old_branch, 1000, outcome_quote_problem=NOT_FOUND, review_ok=True, review_ok_head=old_tip, review_verdict="ok", check_cmd=CHECK))
    rs = _server(tmp_path, projects)
    import rigcore.panel.worktrees as worktrees
    started = []
    monkeypatch.setattr(worktrees._gate_check, "measure_in_background", lambda cid, head: started.append(cid) or "pending")
    held = rs.redispatch_base("demo-proj", TASK)
    assert started == [OLD_CID] and held["ref"] == "" and "being measured" in held["refusal"]       # measured first; the tree is not handed over meanwhile
    _goal(tmp_path, OLD_CID, **_room(old_branch, 1000, outcome_quote_problem=NOT_FOUND, review_ok=True, review_ok_head=old_tip, review_verdict="ok", check_cmd=CHECK,
                                     check_unmeasured_head=old_tip, check_cause="named_test_missing"))
    assert rs.redispatch_base("demo-proj", TASK)["kind"] == "target"                  # the check itself is the defect: bad
    _goal(tmp_path, OLD_CID, **_room(old_branch, 1000, outcome_quote_problem=NOT_FOUND, review_ok=True, review_ok_head=old_tip, review_verdict="ok", check_cmd=CHECK,
                                     check_unmeasured_head=old_tip, check_cause="rig_unmeasured"))
    assert rs.redispatch_base("demo-proj", TASK) is None                              # the rig could not measure it: not held against the room
