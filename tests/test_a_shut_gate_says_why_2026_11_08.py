"""2026-11-08: ten finished rooms ended with merge_ok false and no merge_why; four good `done`s were refused only because the acceptance quote
was not in the room's own tool outputs, while the bridge's own measured run of the same head (`test_line` / `check_line`) was green.

A shut gate always carries a sentence and a code, whichever sub-gate refused without words; and the runner-attested green line of the task's
check on the same head (`runverdict.acceptance_proven`) counts as a place the quote may come from - a bare green run stands for no check."""
import conftest  # noqa: F401
import pytest
import rigcore.common.mergecode as mc
import rigcore.merge.policy as policy

SILENT = ("", None, "   ")
HEAD = "abc12345"
GREEN = {"review_ok": True, "test_green": True}


def _wire(monkeypatch, row, **stubs):
    store = dict(row)
    monkeypatch.setattr(policy._records, "recall_goal", lambda cid: dict(store))
    monkeypatch.setattr(policy._records, "save_goal", lambda cid, r: store.update(r))
    monkeypatch.setattr(policy._records, "row_projects", lambda r: [])
    clear = {"_heirok.approval_refusal": lambda cid, r: "", "_strength.weak_refusal": lambda r: "",
             "_validate.validate_gate": lambda cid, r: (True, ""), "_hygiene.hygiene_gate": lambda cid, r: (True, ""),
             "_tests.run_still_valid": lambda cid, r: (True, "")}
    clear.update(stubs)
    for dotted, fn in clear.items():
        owner, name = dotted.split(".")
        monkeypatch.setattr(getattr(policy, owner), name, fn)
    monkeypatch.setattr(policy, "owner_merge_overlap", lambda projects, branch: (True, ""))
    monkeypatch.setattr(policy, "branch_without_source_change", lambda cid, projects, branch: (None, ""))
    monkeypatch.setattr(policy, "diff_is_docs_only", lambda projects, branch: None)
    monkeypatch.setattr(policy, "core_pin_gate", lambda projects, branch: (True, ""))
    monkeypatch.setattr(policy, "review_approval_stale", lambda cid, r: "")
    return store


def _silent(name, silent):
    """The sub-gates of `merge_gate` that can refuse, one by one, each refusing with `silent` as its sentence."""
    return {"heir": {"_heirok.approval_refusal": lambda cid, r: silent},
            "validate": {"_validate.validate_gate": lambda cid, r: (False, silent)},
            "run_old": {"_tests.run_still_valid": lambda cid, r: (False, silent)},
            "hygiene": {"_hygiene.hygiene_gate": lambda cid, r: (False, silent)}}[name]


@pytest.mark.parametrize("name", ("validate", "run_old", "hygiene"))
@pytest.mark.parametrize("silent", SILENT)
def test_every_silent_refusal_publishes_a_sentence_and_a_code(monkeypatch, name, silent):
    store = _wire(monkeypatch, GREEN, **_silent(name, silent))
    allowed, why = policy.merge_allowed("c1")
    assert allowed is False and str(why or "").strip() and getattr(why, "code", ""), repr(why)
    policy.publish_merge_gate("c1")
    assert store["merge_ok"] is False and str(store["merge_why"]).strip() and store["merge_code"], store


@pytest.mark.parametrize("silent", SILENT)
def test_a_silent_heir_refusal_and_a_silent_core_pin_refusal_are_given_words(monkeypatch, silent):
    if silent:                                     # an empty heir answer is "no refusal"; a blank-but-truthy one is a refusal without words
        _wire(monkeypatch, {"review_ok": True}, **_silent("heir", silent))
        assert str(policy.merge_allowed("c1")[1]).strip()
    store = _wire(monkeypatch, GREEN)
    monkeypatch.setattr(policy, "core_pin_gate", lambda projects, branch: (False, silent))
    allowed, why, carried = policy.merge_verdict("c1")
    assert allowed is False and str(why).strip() and why.code == mc.OTHER and carried is False
    policy.publish_merge_gate("c1")
    assert str(store["merge_why"]).strip() and store["merge_code"] == mc.OTHER


def test_a_refusal_that_has_words_keeps_its_own_code_and_words(monkeypatch):
    _wire(monkeypatch, {"review_ok": True, "test_green": False, "test_line": "3 failed"})
    allowed, why, _ = policy.merge_verdict("c1")
    assert allowed is False and "3 failed" in why and why.code == mc.RED


# ---- the bridge's own run is a place the quote may come from
def _quote(monkeypatch, row, quote, seen_text="nothing useful"):
    import rigcore.review.claim as claim
    events = [{"kind": "ObservationEvent", "observation": {"content": [{"type": "text", "text": seen_text}]}}]
    monkeypatch.setattr(claim._canvas, "fetch_events", lambda cid, kinds=None, limit=100: events)
    monkeypatch.setattr(claim._records, "recall_goal", lambda cid: dict(row))
    monkeypatch.setattr(claim._git, "row_head", lambda cid, r: HEAD)
    return claim.quote_problem_of("c1", "done", quote)


RUN = {"test_green": True, "test_head": HEAD, "test_line": "components/pie-js: Tests: 492 passed, 492 total"}
CHECK = {"check_cmd": "pytest t.py", "check_green": True, "check_head": HEAD, "check_line": "t.py::test_a PASSED 1 passed in 0.2s",
         "check_evidence": {"command": "pytest t.py", "requested_head": HEAD, "verdict": "green",
                             "steps": [{"command": "pytest t.py", "tested_head": HEAD, "exit": 0, "verdict": "green"}]}}


def test_a_quote_from_the_bridges_green_run_of_the_same_head_is_accepted(monkeypatch):
    # the runner-attested green of the task's check on this head is the place the quote may come from
    assert _quote(monkeypatch, CHECK, "1 passed in 0.2s") == ""
    # a bare green run stands for no check the runner did not attest: no proof, no acceptance
    assert _quote(monkeypatch, RUN, "Tests: 492 passed, 492 total") != ""


def test_a_quote_from_the_bridges_run_of_another_head_or_a_red_run_is_not(monkeypatch):
    assert _quote(monkeypatch, dict(RUN, test_head="ffff0000"), "Tests: 492 passed, 492 total")
    assert _quote(monkeypatch, dict(RUN, test_green=False), "Tests: 492 passed, 492 total")
    assert _quote(monkeypatch, dict(CHECK, check_green=None), "1 passed in 0.2s")
    # an attested run of a head nobody named, or a red one, does not vouch for the head the gate asked about
    foreign = dict(CHECK, check_evidence={"command": "pytest t.py", "requested_head": "ffff0000", "verdict": "green",
                                        "steps": [{"command": "pytest t.py", "tested_head": "ffff0000", "exit": 0, "verdict": "green"}]})
    assert _quote(monkeypatch, foreign, "1 passed in 0.2s")
    red = dict(CHECK, check_green=False, check_evidence={"command": "pytest t.py", "requested_head": HEAD, "verdict": "red",
                                                        "steps": [{"command": "pytest t.py", "tested_head": HEAD, "exit": 1, "verdict": "red"}]})
    assert _quote(monkeypatch, red, "1 passed in 0.2s")


def test_a_quote_in_neither_place_is_still_refused_and_the_rooms_own_output_still_counts(monkeypatch):
    assert _quote(monkeypatch, RUN, "Tests: 999 passed")
    assert _quote(monkeypatch, {}, "ran fine ok", seen_text="ran fine ok") == ""
