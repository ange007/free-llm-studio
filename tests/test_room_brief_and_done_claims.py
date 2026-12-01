"""The room brief names the one test runner, and a `done` must quote a real result (independent review 2026-10-18, 7 days of rooms).

Rooms typed vitest / npm test 158 times in the terminal (refused every time), and room 528d0de5 reported done with acceptance_quote
"Tests would pass" without running anything.
"""
import importlib
import json

import conftest

import rigcore.common.prompts as prompts

CHECK = "npx vitest run src/__tests__/a.spec.js"


def _fresh(name):
    conftest._purge_rigcore()
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module(name)


def test_the_green_done_when_names_the_calls_as_the_only_runner_and_the_exit_when_one_cannot_run():
    text = prompts.done_when(CHECK, "", app="pie-js", worktree="0877cd56")
    assert "Run these exact calls yourself before you finish" in text
    for runner in ("vitest", "npm test", "phpunit", "playwright"):
        assert runner in text
    assert "the terminal refuses vitest, npm test, phpunit and playwright: these calls are the only test runner" in text
    assert "Run the task's check and the tests of the files you changed, not the whole suite." in text
    assert "Copy acceptance_quote from the output of one of these calls; 'would pass' is not a result." in text
    assert "state=blocked with that file:line and stop" in text


def test_a_stage_0_and_a_measuring_brief_get_the_runner_rule_but_not_the_green_claim():
    for expect in ("runs", "measures"):
        text = prompts.done_when(CHECK, "", app="pie-js", worktree="0877cd56", expect=expect)
        assert prompts.RUN_THEM in text and "the only test runner" in text
        assert "acceptance_quote from the output" not in text and "green" not in text


def test_a_quote_that_promises_a_pass_is_not_a_result_even_when_the_outputs_cannot_be_read():
    outcome = _fresh("rigcore.outcome")
    assert outcome.quote_problem("Tests would pass", None)
    assert outcome.quote_problem("the suite should pass after this change", None)
    assert outcome.quote_problem("Tests: 3 passed, 3 total", None) == ""
    assert outcome.quote_problem("", "anything") == ""


def test_a_quote_is_found_in_the_rooms_own_tool_outputs_or_it_is_refused():
    outcome = _fresh("rigcore.outcome")
    events = [{"kind": "ObservationEvent", "observation": {"content": [{"type": "text", "text": "ran 3 specs\nTests:  3 passed,\n 3 total"}]}},
              {"kind": "ActionEvent", "action": {"command": "echo Tests: 9 passed"}}]
    haystack = outcome.tool_output_text(events)
    assert outcome.quote_problem("Tests: 3 passed, 3 total", haystack) == ""
    assert outcome.quote_problem("`Tests: 3 passed ... 3 total`", haystack) == ""
    assert outcome.quote_problem("Tests: 9 passed", haystack), "the room's own command is not an output"


def test_a_done_over_a_bad_quote_is_not_accepted_and_a_good_one_is():
    outcome = _fresh("rigcore.outcome")
    row = {"outcome": "done", "outcome_quote_problem": "the acceptance quote promises a pass"}
    assert outcome.done_claim_problem(row) == "the acceptance quote promises a pass"
    assert outcome.done_claim_problem(dict(row, outcome_quote_problem="")) == ""
    assert outcome.done_claim_problem(dict(row, outcome="partial")) == ""
    assert outcome.done_claim_problem(None) == ""


def test_the_reviewer_checks_the_quote_against_the_observations_only_for_a_done(monkeypatch):
    reviewer = _fresh("rigcore.review.claim")
    import rigcore.canvas as canvas
    seen = [{"kind": "ObservationEvent", "observation": {"content": [{"type": "text", "text": "Tests: 3 passed, 3 total"}]}}]
    monkeypatch.setattr(canvas, "fetch_events", lambda cid, kinds=None, limit=100: seen)
    assert reviewer.quote_problem_of("c1", "done", "Tests: 3 passed, 3 total") == ""
    assert reviewer.quote_problem_of("c1", "done", "Tests: 7 passed") != ""
    assert reviewer.quote_problem_of("c1", "partial", "Tests would pass") == ""

    def boom(*args, **kwargs):
        raise RuntimeError("canvas down")
    monkeypatch.setattr(canvas, "fetch_events", boom)
    assert reviewer.quote_problem_of("c1", "done", "Tests: 7 passed") == "", "unreadable outputs: only the 'would pass' rule applies"
    assert reviewer.quote_problem_of("c1", "done", "Tests would pass") != ""


# ---- review of fix/room-brief-tests: what a real MCP result looks like, a test named "should pass", a corrected quote

def test_a_quote_is_found_in_an_mcp_json_result_with_escaped_newlines_and_colour_codes():
    outcome = _fresh("rigcore.outcome")
    result = json.dumps({"exit_code": 0, "output": "\x1b[32m✓\x1b[0m a.spec.ts\n\x1b[1mTests\x1b[22m  3 passed (3)\n"})
    events = [{"kind": "ObservationEvent", "observation": {"content": [{"type": "text", "text": result}]}}]
    haystack = outcome.tool_output_text(events)
    assert outcome.quote_problem("Tests  3 passed (3)", haystack) == ""
    assert outcome.quote_problem("TESTS 3 PASSED (3)", haystack) == "", "case and whitespace do not matter"
    escaped = {"kind": "ObservationEvent", "observation": {"text": "Tests\\u001b[0m 3 passed\\n(3)"}}
    assert outcome.quote_problem("Tests 3 passed (3)", outcome.tool_output_text([escaped])) == ""


def test_a_real_test_name_that_says_should_pass_is_a_result_when_the_output_has_it():
    outcome = _fresh("rigcore.outcome")
    haystack = outcome.tool_output_text([{"kind": "ObservationEvent", "observation": {"text": "ok validates email > should pass for a valid email"}}])
    assert outcome.quote_problem("should pass for a valid email", haystack) == ""
    assert outcome.quote_problem("should pass for a valid email", None), "with no outputs to check against, the words decide"
    assert outcome.quote_problem("Tests would pass", haystack), "a promise that no output shows is still refused"


def test_a_quote_the_outputs_cannot_back_does_not_outweigh_the_gates_own_green_run():
    outcome = _fresh("rigcore.outcome")
    row = {"outcome": "done", "outcome_quote_problem": "not in any output", "check_cmd": "npm test", "check_green": True, "check_head": "h1",
           "check_evidence": {"command": "npm test", "requested_head": "h1", "verdict": "green",
                               "steps": [{"command": "npm test", "tested_head": "h1", "exit": 0, "verdict": "green"}]}}
    assert outcome.done_claim_problem(row, "h1") == ""
    assert outcome.done_claim_problem(dict(row, check_green=False), "h1") == "not in any output"
    # a green run without runner attestation is not the head's proof: the quote stands
    plain = {"outcome": "done", "outcome_quote_problem": "not in any output", "test_green": True, "test_head": "h1"}
    assert outcome.done_claim_problem(plain, "h1") == "not in any output"
    assert outcome.done_claim_problem(dict(plain, test_head=""), "h1") == "not in any output"
    # a green counts for the head it measured: another head, or a head nobody named, does not outweigh the quote
    assert outcome.done_claim_problem(plain, "h2") == "not in any output"
    assert outcome.done_claim_problem(plain) == "not in any output"


def test_a_corrected_quote_with_the_same_notes_is_judged_again(bridge, monkeypatch):
    reviewer = importlib.import_module("rigcore.review.claim")      # the instance the bridge fixture loaded: no purge
    import rigcore.canvas as canvas
    import rigcore.records as records
    args = {"state": "done", "acceptance_quote": "Tests would pass", "notes": "same notes"}
    event = {"kind": "ActionEvent", "tool_name": reviewer._outcome.OUTCOME_TOOL, "action": args}
    monkeypatch.setattr(canvas, "oh_get", lambda *a, **k: {"items": [event]})
    monkeypatch.setattr(canvas, "events_target", lambda cid: cid)
    monkeypatch.setattr(canvas, "fetch_events", lambda cid, kinds=None, limit=100: [
        {"kind": "ObservationEvent", "observation": {"text": "Tests: 3 passed, 3 total"}}])
    monkeypatch.setattr(reviewer, "say_outcome", lambda *a, **k: None)
    monkeypatch.setattr(reviewer, "reject_done_over_bad_run", lambda cid: "")
    reviewer.capture_outcome("room-q")
    assert records.recall_goal("room-q")["outcome_quote_problem"]
    args["acceptance_quote"] = "Tests: 3 passed, 3 total"
    reviewer.capture_outcome("room-q")
    assert records.recall_goal("room-q")["outcome_quote_problem"] == ""
