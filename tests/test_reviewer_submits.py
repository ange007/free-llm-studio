"""rig-review-2026-10-18-a-reviewer-spends-its-steps-on-tests-and-never-submits.

Reviewer room 180df90e (kontrl-api-40) used 80 of 80 steps: 97 terminal calls, 22 `run_tests`, one call to a tool that does not exist, and no
`submit_review_v2`. Nothing told it the limit was near, a message sent to it after the limit woke it for 39 more steps and still no verdict, and the
second reviewer started from zero. Four rules, each tested on that room's shape (`Log.shape_180df90e`):

1. a live reviewer hears the budget rungs with reviewer wording (`supervise.reviewpace` -> `nudges.nudge_budget(role=reviewer)`);
2. a reviewer that ended on its step limit gave no verdict: a void round (`void_why: max_steps`), not nudged back to life, and the next reviewer's
   brief carries its last test run;
3. the same test call made again with no change between is a loop, for a work room and for a reviewer (`testruns.repeated_run`, `testloop`);
4. the wiring: the loop runs both passes.
"""
import conftest  # noqa: F401
import importlib
import itertools
import json

import pytest

testruns = nudges = None     # bound before each test (`_current_modules`): another test's bridge load drops every rigcore module from sys.modules


@pytest.fixture(autouse=True)
def _current_modules():
    global testruns, nudges
    testruns = importlib.import_module("rigcore.common.testruns")
    nudges = importlib.import_module("rigcore.supervise.nudges")

REVIEW_TOOL = "submit_review_v4"
SPECS = ([("Tests\\Feature\\DApi\\TaskChatTest", 420), ("Tests\\Feature\\DApi\\TaskChatTest", 600)] + [("TaskChatTest", 600)] * 10
         + [("TmpPushProbeTest", 420)] * 2 + [("DeviceTokenGuardTest", 420)] + [("TmpPushProbeTest --in=1f8e8dfe", 420)] * 7)


class Log:
    """A conversation's events, oldest first, each action followed by its observation."""

    def __init__(self):
        self.events, self.steps, self._n = [], [], itertools.count(1)

    def _stamp(self):
        n = next(self._n)
        return "2026-10-18T12:%02d:%02d.%06d" % (n // 60, n % 60, n)

    def act(self, tool, text="ok", **data):
        aid = "a%d" % len(self.steps)
        action = {"command": data.get("command", "")} if tool == "terminal" else {"data": data, "kind": "MCPToolAction"}
        self.events.append({"kind": "ActionEvent", "id": aid, "tool_name": tool, "action": action, "timestamp": self._stamp()})
        self.events.append({"kind": "ObservationEvent", "id": "o" + aid, "action_id": aid, "tool_name": tool, "timestamp": self._stamp(),
                            "observation": {"content": [{"type": "text", "text": text}]}})
        self.steps.append(len(self.events))
        return aid

    def run_tests(self, filter, timeout=420, exit_code=1, denied=False):
        body = {"app": "kontrl", "command": "tests kontrl %s" % filter, "exit_code": None if denied else exit_code, "denied": denied,
                "output": "DENIED" if denied else "\x1b[31mFAILED\x1b[0m Tests\\Feature\\X::it_works\n" + "ok line\n" * 300 + "Tests: 1 failed, 11 passed"}
        return self.act("run_tests", "[Tool 'run_tests' executed.] " + json.dumps(body), app="kontrl", filter=filter, timeout=timeout)

    def terminal(self, command):
        return self.act("terminal", "out", command=command)

    def error(self, code="MaxIterationsReached", detail="Agent reached maximum iterations limit (80)."):
        self.events.append({"kind": "ConversationErrorEvent", "id": "e%d" % len(self.events), "code": code, "detail": detail,
                            "classification": {"kind": "agent_action", "retryable": False}, "timestamp": self._stamp()})

    def until(self, steps):
        """Everything up to and including the `steps`-th action and its answer."""
        return self.events[:self.steps[steps - 1]] if steps else []

    @classmethod
    def shape_180df90e(cls, ended=True):
        """80 steps: 22 test runs in the real order, 55 terminal reads, a probe test written by the reviewer, a call to `invoke`; then the limit."""
        log = cls()
        reads = itertools.cycle(["git diff master...HEAD --stat", "sed -n '1,80p' app/Listeners/Send.php", "grep -rn workTask app", "git show HEAD:app/A.php"])
        for i, (flt, timeout) in enumerate(SPECS):
            if i == 12:
                log.terminal("cat > tests/TmpPushProbeTest.php <<'EOF'\n<?php class TmpPushProbeTest {}\nEOF")
            if i == 9:
                log.act("invoke", "Tool 'invoke' not found", summary="Grep for the workTask relation")
            for _ in range(2):
                log.terminal(next(reads))
            log.run_tests(flt, timeout)
        while len(log.steps) < 80:
            log.terminal(next(reads))
        if ended:
            log.error()
        return log


def _call(tool="run_tests", **data):
    return {"kind": "ActionEvent", "id": "x", "tool_name": tool, "action": {"data": data, "kind": "MCPToolAction"}}


# ------------------------------------------------------------------------------------------------------ the test calls, read from events

def test_the_real_room_made_the_same_test_call_over_and_over_with_nothing_changed():
    log = Log.shape_180df90e()
    calls = [e for e in log.events if testruns.is_test_call(e)]
    assert len(calls) == 22 and sum(1 for e in log.events if e.get("kind") == "ActionEvent") == 80
    found = testruns.repeated_run(log.events, 3)
    assert found["count"] == 9 and found["shape"] == "identical", "TmpPushProbeTest: 2 + 7 runs since the probe was written, the `--in` word and the timeout ignored"
    first = next(n for n in range(1, 81) if testruns.repeated_run(log.until(n), 3))
    early = testruns.repeated_run(log.until(first), 3)
    assert first <= 15 and early["what"] == "run_tests(app=kontrl, filter=TaskChatTest)" and early["count"] == 3, "named at step %d, with 65 steps still to spend" % first


def test_a_call_is_the_same_call_whatever_its_place_or_timeout_and_a_change_between_starts_the_count_again():
    same = [_call(app="a", filter="T", timeout=420), _call(app="a", filter="T --in=abc123", timeout=600, worktree="w1"), _call(app="a", filter="T")]
    assert len({testruns.signature(e) for e in same}) == 1
    assert testruns.signature(_call(app="a", filter="T")) != testruns.signature(_call(app="a", filter="U"))
    assert testruns.repeated_run(same, 3)["count"] == 3 and testruns.repeated_run(same, 4) is None
    edit = {"kind": "ActionEvent", "id": "e", "tool_name": "file_editor", "action": {"command": "str_replace", "path": "/w/a.php"}}
    view = {"kind": "ActionEvent", "id": "v", "tool_name": "file_editor", "action": {"command": "view", "path": "/w/a.php"}}
    assert testruns.repeated_run(same[:2] + [edit, same[2]], 3) is None, "an edit between: the answer may differ now"
    assert testruns.repeated_run(same[:2] + [view, same[2]], 3)["count"] == 3, "reading a file changes nothing"


@pytest.mark.parametrize("command,edits", [("sed -i 's/a/b/' app/A.php", True), ("git apply fix.patch", True), ("cat > x.php <<EOF", True),
                                           ("git checkout -- app", True), ("git diff master...HEAD 2>/dev/null", False),
                                           ("grep -rn 'a => b' app", False), ("sed -n '1,9p' a.php", False), ("ls > /dev/null", False)])
def test_what_counts_as_a_change_between_two_test_runs(command, edits):
    assert testruns.is_edit({"kind": "ActionEvent", "tool_name": "terminal", "action": {"command": command}}) is edits


def test_the_last_run_that_ran_is_kept_without_colour_codes_and_cut_to_its_end():
    log = Log()
    log.run_tests("TaskChatTest", exit_code=1)
    log.run_tests("TaskChatTest", denied=True)
    log.terminal("git diff")
    got = testruns.last_run(log.events)
    assert got["call"] == "tests kontrl TaskChatTest" and got["exit_code"] == 1, "a denied call is not a result"
    assert got["output"].startswith("...") and got["output"].endswith("Tests: 1 failed, 11 passed") and "\x1b" not in got["output"]
    assert len(got["output"]) <= testruns.OUTPUT_TAIL_CHARS + 3
    assert testruns.last_run([]) is None and testruns.last_run(Log().events) is None


# ------------------------------------------------------------------------------------------------------ the fake rig

class Rig:
    """What the bridge sees: goal records, a canvas that shows a reviewer's events so far, and a room that records what was said to it."""

    def __init__(self, monkeypatch, log=None, status="running", rungs="0.5,0.75,0.9"):
        self.log, self.status, self.visible = log or Log(), status, 0
        self.rows, self.said, self.sent, self.chat = {}, [], [], []
        import rigcore.review.spent as spent
        monkeypatch.setattr(spent._canvas, "fetch_events", self._fetch)
        monkeypatch.setattr(nudges._canvas, "conversation_status", lambda cid: self.status)
        monkeypatch.setattr(nudges._canvas, "conversation_details", lambda cid: {"max_iterations": 80})
        monkeypatch.setattr(nudges._records, "iter_goals", lambda: [(cid, dict(row)) for cid, row in self.rows.items()])
        monkeypatch.setattr(nudges._records, "recall_goal", lambda cid: dict(self.rows.get(cid) or {}))
        monkeypatch.setattr(nudges._records, "update_goal", self._update)
        monkeypatch.setattr(nudges._room, "inject", lambda key, cid, text, via=None: self.sent.append((key, cid, text)) or True)
        monkeypatch.setattr(nudges._notify, "say", lambda chat, text, **kw: self.chat.append(text))
        monkeypatch.setattr(nudges._notify, "conv_target", lambda cid: ("chat", None))
        monkeypatch.setattr(nudges._handover, "calls_budget", self._no_calls)
        monkeypatch.setattr(nudges._config, "BUDGET_RUNGS", rungs)
        import rigcore.supervise.reviewpace as pace
        monkeypatch.setattr(pace._notify, "conv_target", lambda cid: ("chat", None))
        pace._DUE[0] = 0.0

    @staticmethod
    def _no_calls(cid, row):
        raise AssertionError("a reviewer has no chain of calls: nothing asks for a ceiling")

    def _update(self, cid, fn):
        row = self.rows.setdefault(cid, {})
        fn(row)
        return row

    def _fetch(self, cid, since=None, kinds=None, limit=100):
        shown = self.log.until(self.visible) if self.visible is not None else self.log.events
        return [e for e in shown if (not kinds or e["kind"] in kinds) and (not since or e["timestamp"] >= since)]

    def texts(self, prefix):
        return [text for _k, _c, text in self.sent if text.startswith(prefix)]


def _walk(rig, rcid="rev1", stride=4, upto=80):
    """The bridge's pass every few steps while the reviewer works: returns the step count at which each message was sent."""
    import rigcore.supervise.reviewpace as pace
    when = []
    for steps in range(stride, upto + 1, stride):
        rig.visible, before = steps, len(rig.sent)
        pace.pace_reviewer(rcid, "parent")
        when += [(steps, text) for _k, _c, text in rig.sent[before:]]
    return when


# ------------------------------------------------------------------------------------------------------ 1. the budget rungs reach a reviewer

def test_a_reviewer_is_told_at_each_rung_how_many_steps_it_has_left_and_to_submit(monkeypatch):
    rig = Rig(monkeypatch, Log.shape_180df90e())
    rig.rows["rev1"] = {"review_of": "parent"}
    when = [(steps, text) for steps, text in _walk(rig) if text.startswith("Budget:")]
    assert [steps for steps, _t in when] == [40, 60, 72], "50, 75 and 90 percent of its 80 steps"
    assert when[0][1] == nudges._i18n.tr("budget_hint_reviewer", "40 of 80 steps used, 40 left", REVIEW_TOOL)
    assert when[2][1] == nudges._i18n.tr("budget_hint_reviewer", "72 of 80 steps used, 8 left", REVIEW_TOOL)
    for _steps, text in when:
        assert "Submit your verdict now with what you have" in text and REVIEW_TOOL in text and "Run no more tests" in text
        assert "commit" not in text and "wrap up" not in text and "DONE WHEN" not in text, "the work room's wording is for a room that edits"
    assert [key for key, _c, _t in rig.sent] == ["reviewer:rev1"] * len(rig.sent)
    assert rig.rows["rev1"]["budget_told"] == 3 and rig.rows["rev1"]["budget_steps"] == 80, "kept on the reviewer's own record: it has no binding"
    told = [nudges._i18n.t("nudge.reviewer_budget_told", pct=p) for p in (50, 75, 90)]
    assert not [text for text in rig.chat if text in told], "the person is not told: it asks nothing of them (owner 2026-10-22: Telegram carries only what needs the owner)"


def test_the_reviewer_message_is_fixed_wording_with_only_the_numbers_changing(monkeypatch):
    import re
    rig = Rig(monkeypatch, Log.shape_180df90e())
    rig.rows["rev1"] = {"review_of": "parent"}
    _walk(rig)
    shapes = {re.sub(r"\d+", "N", text) for text in rig.texts("Budget:")}
    assert len(shapes) == 1 and all(len(text) < 400 for text in rig.texts("Budget:"))


def test_a_reviewer_that_is_not_running_or_has_submitted_or_is_landed_is_left_alone(monkeypatch):
    import rigcore.supervise.reviewpace as pace
    log = Log.shape_180df90e(ended=False)
    for status in ("error", "paused", "finished", "idle"):
        rig = Rig(monkeypatch, log, status=status)
        rig.rows["rev1"] = {"review_of": "parent"}
        _walk(rig, upto=80)
        assert rig.sent == [], "a message with `run` would resume a stopped room: %s" % status
    rig = Rig(monkeypatch, log)
    rig.rows.update({"rev1": {"review_of": "parent", "verdict_taken": True}, "work": {"task": "x"}})
    rig.visible = 72
    assert pace.pace_reviewers(now=1000.0) == 0 and rig.sent == []
    submitted = Log.shape_180df90e(ended=False)
    submitted.act(REVIEW_TOOL, state="ok", summary="fine", findings=[])
    submitted.events[-2]["action"] = {"state": "ok", "summary": "fine", "findings": []}
    rig = Rig(monkeypatch, submitted)
    rig.rows["rev1"] = {"review_of": "parent"}
    rig.visible = len(submitted.steps)
    assert pace.pace_reviewer("rev1", "parent") is False and rig.sent == []


def test_the_pass_runs_at_most_every_pace_seconds_and_one_unreadable_reviewer_does_not_stop_the_rest(monkeypatch):
    import rigcore.supervise.reviewpace as pace
    rig = Rig(monkeypatch, Log.shape_180df90e(ended=False))
    rig.rows.update({"bad": {"review_of": "parent"}, "rev1": {"review_of": "parent"}})
    rig.visible = 60
    real = rig._fetch

    def flaky(cid, **kw):
        if cid == "bad":
            raise OSError("canvas down")
        return real(cid, **kw)
    monkeypatch.setattr(pace._canvas, "fetch_events", flaky)
    assert pace.pace_reviewers(now=100.0) == 1
    sent = len(rig.sent)
    assert pace.pace_reviewers(now=100.0 + pace._config.REVIEWER_PACE_EVERY / 2) == 0 and len(rig.sent) == sent
    assert pace.pace_reviewers(now=100.0 + pace._config.REVIEWER_PACE_EVERY + 1) == 0


def test_a_work_room_still_hears_the_work_wording_and_the_stage_not_the_goal_record(monkeypatch):
    stage = {}
    monkeypatch.setattr(nudges._records, "_stage", lambda key: stage)
    monkeypatch.setattr(nudges._records, "_set_stage", lambda key, **kw: stage.update(kw))
    monkeypatch.setattr(nudges._records, "recall_goal", lambda cid: {"inherit_of": ""})
    monkeypatch.setattr(nudges._canvas, "conversation_details", lambda cid: {"max_iterations": 300})
    monkeypatch.setattr(nudges._handover, "calls_budget", lambda cid, row: None)
    sent = []
    monkeypatch.setattr(nudges._room, "inject", lambda key, cid, text, via=None: sent.append(text) or True)
    monkeypatch.setattr(nudges._notify, "say", lambda chat, text, **kw: None)
    monkeypatch.setattr(nudges._config, "BUDGET_RUNGS", "0.5,0.75,0.9")
    assert nudges.nudge_budget("room:c", "c", "chat", None, [{"kind": "ActionEvent", "tool_name": "terminal"}] * 150) is True
    assert sent == [nudges._i18n.tr("budget_hint", "150 of 300 steps used, 150 left")] and stage["budget_told"] == 1


# ------------------------------------------------------------------------------------------------------ 3. the same test again is a loop

def test_the_same_test_run_again_gets_the_loop_advice_for_a_work_room(monkeypatch):
    import rigcore.supervise.testloop as testloop
    stage, sent = {}, []
    monkeypatch.setattr(nudges._records, "_stage", lambda key: stage)
    monkeypatch.setattr(nudges._records, "_set_stage", lambda key, **kw: stage.update(kw))
    monkeypatch.setattr(testloop._room, "inject", lambda key, cid, text, via=None: sent.append(text) or True)
    monkeypatch.setattr(testloop._notify, "say", lambda chat, text, **kw: None)
    log = Log()
    for _ in range(2):
        log.run_tests("TaskChatTest")
    assert testloop.nudge_repeated_tests("room:c", "c", "chat", None, log.events) is False, "twice is a re-run, not yet a loop"
    log.run_tests("TaskChatTest", timeout=600)
    assert testloop.nudge_repeated_tests("room:c", "c", "chat", None, log.events) is True
    assert len(sent) == 1 and sent[0].startswith("You repeated the same action 3 times: run_tests(app=kontrl, filter=TaskChatTest)")
    assert "Tests: 1 failed, 11 passed" in sent[0] and "submit_task_outcome_v2" in sent[0], "the work room's own tail"
    assert testloop.nudge_repeated_tests("room:c", "c", "chat", None, log.events) is False, "said once for this run of calls"
    for _ in range(2):
        log.run_tests("TaskChatTest")
    assert testloop.nudge_repeated_tests("room:c", "c", "chat", None, log.events) is False
    log.run_tests("TaskChatTest")
    assert testloop.nudge_repeated_tests("room:c", "c", "chat", None, log.events) is True and len(sent) == 2, "again after three more"
    log.act("file_editor", command="str_replace", path="/w/a.php")
    for _ in range(3):
        log.run_tests("TaskChatTest")
    assert testloop.nudge_repeated_tests("room:c", "c", "chat", None, log.events) is True and len(sent) == 3, "a change between made it a new loop"


def test_a_cooldown_that_refused_the_advice_is_tried_again_and_the_switch_can_turn_it_off(monkeypatch):
    import rigcore.supervise.testloop as testloop
    stage, allow, sent = {}, [False], []

    def inject(key, cid, text, via=None):
        if allow[0]:
            sent.append(text)
        return allow[0]
    monkeypatch.setattr(nudges._records, "_stage", lambda key: stage)
    monkeypatch.setattr(nudges._records, "_set_stage", lambda key, **kw: stage.update(kw))
    monkeypatch.setattr(testloop._room, "inject", inject)
    monkeypatch.setattr(testloop._notify, "say", lambda chat, text, **kw: None)
    log = Log()
    for _ in range(3):
        log.run_tests("TaskChatTest")
    assert testloop.nudge_repeated_tests("room:c", "c", "chat", None, log.events) is False and "testloop_told" not in stage
    allow[0] = True
    assert testloop.nudge_repeated_tests("room:c", "c", "chat", None, log.events) is True
    monkeypatch.setattr(testloop._config, "REPEAT_TEST_AT", 0)
    assert testloop.nudge_repeated_tests("room:d", "d", "chat", None, log.events) is False


def test_the_180df90e_reviewer_is_told_to_stop_re_running_tests_before_its_budget_is_half_gone(monkeypatch):
    rig = Rig(monkeypatch, Log.shape_180df90e())
    rig.rows["rev1"] = {"review_of": "parent"}
    when = [(steps, text) for steps, text in _walk(rig) if text.startswith("You repeated")]
    assert when and when[0][0] <= 16, "the third TaskChatTest run is at step 15, a cycle of four steps later at most"
    for _steps, text in when:
        assert REVIEW_TOOL in text and "submit_task_outcome_v2" not in text, "a reviewer has no outcome tool: it is told to judge and submit"
        assert "run_tests(app=kontrl, filter=" in text
    assert len(when) >= 2, "the probe test, run nine times after the reviewer wrote it, is named too"
    assert rig.rows["rev1"]["testloop_told"], "kept on the reviewer's own record"


# ------------------------------------------------------------------------------------------------------ 2. the step limit is a void round

def test_the_step_limit_is_read_from_the_error_and_only_when_nothing_followed_it():
    import rigcore.room as room
    log = Log.shape_180df90e()
    assert room.max_steps_stop(log.events) is True
    resumed = Log.shape_180df90e()
    resumed.terminal("git diff")
    assert room.max_steps_stop(resumed.events) is False, "it acted again: it was resumed, not stopped there"
    other = Log.shape_180df90e(ended=False)
    other.error(code="ServiceUnavailable", detail="gateway timed out")
    assert room.max_steps_stop(other.events) is False
    other.error(code="X", detail="Agent reached maximum iterations limit (300).")
    assert room.max_steps_stop(other.events) is True and room.max_steps_stop([]) is False and room.max_steps_stop(None) is False


def _verdict_world(monkeypatch, log, status="error"):
    import rigcore.review.verdict as verdict
    newest_first = list(reversed(log.events))
    monkeypatch.setattr(verdict._canvas, "oh_get", lambda path, **kw: {"items": newest_first[:kw.get("limit", 40)]} if "events" in path else {"execution_status": status})
    monkeypatch.setattr(verdict._canvas, "events_target", lambda cid: cid)
    monkeypatch.setattr(verdict._room, "last_agent_text", lambda cid: "")
    monkeypatch.setattr(verdict._records, "recall_goal", lambda cid: {})
    return verdict


def test_a_reviewer_that_ended_on_its_step_limit_has_no_verdict_at_once(bridge, monkeypatch):
    from rigcore import findings
    verdict = _verdict_world(monkeypatch, Log.shape_180df90e())
    assert verdict.reviewer_verdict("rev1")[0] == findings.VERDICT_NONE, "status `error`, no tool call, the limit: not `still speaking`"
    assert _verdict_world(monkeypatch, Log.shape_180df90e(), status="running").reviewer_verdict("rev1")[0] is None, "resumed by a message: running, no action yet"
    running = Log.shape_180df90e(ended=False)
    assert _verdict_world(monkeypatch, running, status="running").reviewer_verdict("rev1")[0] is None, "a reviewer that is still working is not void"


def test_a_verdict_it_did_give_before_the_limit_stands(bridge, monkeypatch):
    log = Log.shape_180df90e(ended=False)
    log.act(REVIEW_TOOL, state="ok", summary="fine", findings=[])
    log.events[-2]["action"] = {"state": "ok", "summary": "fine", "findings": []}
    log.error()
    assert _verdict_world(monkeypatch, log).reviewer_verdict("rev1")[0] == "ok"


def _landing_world(bridge, monkeypatch, log, reviewer_verdict, head="h1"):
    """A task `P` with a reviewer `R` that read `head`; what the reviewer's conversation shows is `log`."""
    import rigcore.review.landing as landing
    import rigcore.review.spent as spent
    import rigcore.review.start as start
    from test_review_calibration_2026_10_06 import _stub_landing
    _stub_landing(bridge, monkeypatch, branch_head=head)
    bridge.module.save_goal("P", {"branch": "task/x", "projects": ["demo"], "review_started_head": head})
    bridge.module.save_goal("R", {"review_of": "P", "branch": "task/x", "review_lane": "strong", "review_read_head": head,
                                  "review_pick": {"model": "nvidia_nim/moonshotai/kimi-k3", "lane": "strong", "reason": "independent"}})
    monkeypatch.setattr(landing._revverdict, "reviewer_verdict", lambda rcid: reviewer_verdict)
    monkeypatch.setattr(spent._canvas, "fetch_events", lambda cid, since=None, kinds=None, limit=100: [e for e in log.events if e["kind"] in (kinds or [e["kind"]])])
    monkeypatch.setattr(landing._revwatch, "retire_reviewer", lambda rcid: True)
    started, notes, nudges_sent = [], [], []
    monkeypatch.setattr(start, "retry_void_round", lambda cid, prow: started.append(cid) or "newrev1234")
    monkeypatch.setattr(landing._notify, "card_note", lambda cid, text: notes.append((cid, text)) or True)
    monkeypatch.setattr(landing._revverdict, "verdict_nudge_once", lambda rcid: nudges_sent.append(rcid) or True)
    return landing, started, notes, nudges_sent


def test_a_reviewer_that_used_all_its_steps_is_a_void_round_and_is_not_nudged_back_to_life(bridge, monkeypatch):
    from rigcore import findings
    landing, started, notes, nudged = _landing_world(bridge, monkeypatch, Log.shape_180df90e(), (findings.VERDICT_NONE, ""))
    assert landing.land_reviewer_verdict("R") == findings.VERDICT_NONE
    assert nudged == [], "`Your verdict was text` woke 180df90e for 39 more steps and still no verdict"
    parent = bridge.module.recall_goal("P")
    assert not parent.get("review_rounds") and parent["review_void"] == 1, "not a review: the round count does not move"
    last = parent["review_rounds_history"][-1]
    assert last["void"] is True and last["void_why"] == "max_steps"
    assert parent["review_void_models"] == ["nvidia_nim/moonshotai/kimi-k3"] and not parent["review_ok"]
    assert started == ["P"], "one other reader is started at once"
    assert bridge.module.recall_goal("R")["verdict_taken"] is True
    i18n = landing._i18n
    assert notes == [("P", i18n.t("review.reviewer.max_steps", rcid="R", tail=i18n.t("review.reviewer.max_steps_new", new="newrev12")))], \
        "the card says the round does not count and names the second reader"


def test_the_last_test_run_of_that_reviewer_is_kept_for_the_next_one(bridge, monkeypatch):
    from rigcore import findings
    import rigcore.review.spent as spent
    landing, _s, _n, _u = _landing_world(bridge, monkeypatch, Log.shape_180df90e(), (findings.VERDICT_NONE, ""))
    landing.land_reviewer_verdict("R")
    kept = bridge.module.recall_goal("P")[spent.CARRIED_KEY]
    assert kept["head"] == "h1" and kept["call"] == "tests kontrl TmpPushProbeTest --in=1f8e8dfe"
    assert kept["exit_code"] == 1 and kept["output"].endswith("Tests: 1 failed, 11 passed")
    block = spent.carry_block(bridge.module.recall_goal("P"), "h1")
    assert "ran out of steps without a verdict" in block and "TmpPushProbeTest" in block and "exit code 1" in block and "Do not run that call again" in block
    assert spent.carry_block(bridge.module.recall_goal("P"), "h2") == "", "the head moved: the result no longer describes it"
    assert spent.carry_block({}, "h1") == "" and spent.carry_block(bridge.module.recall_goal("P"), "") == ""


def test_a_real_verdict_ends_the_streak_and_drops_what_was_carried(bridge, monkeypatch):
    from rigcore import findings
    import rigcore.review.spent as spent
    landing, _s, _n, _u = _landing_world(bridge, monkeypatch, Log.shape_180df90e(), (findings.VERDICT_OK, "fine"))
    bridge.module.save_goal("P", dict(bridge.module.recall_goal("P"), **{spent.CARRIED_KEY: {"head": "h1", "call": "x", "exit_code": 1, "output": "o"}}))
    landing.land_reviewer_verdict("R")
    parent = bridge.module.recall_goal("P")
    assert parent["review_rounds"] == 1 and spent.CARRIED_KEY not in parent


def test_a_reviewer_that_finished_with_no_verdict_but_not_on_the_limit_is_still_asked_once_for_the_tool(bridge, monkeypatch):
    from rigcore import findings
    log = Log.shape_180df90e(ended=False)
    landing, started, _n, nudged = _landing_world(bridge, monkeypatch, log, (findings.VERDICT_NONE, "VERDICT: accept"))
    assert landing.land_reviewer_verdict("R") is None and nudged == ["R"], "unchanged: text is asked for once, the round is not spent"
    assert not started and not bridge.module.recall_goal("P").get("review_void")


def test_a_second_void_round_in_a_row_starts_no_third_reader_and_the_card_says_so(bridge, monkeypatch):
    from rigcore import findings
    landing, started, notes, _u = _landing_world(bridge, monkeypatch, Log.shape_180df90e(), (findings.VERDICT_NONE, ""))
    bridge.module.save_goal("P", dict(bridge.module.recall_goal("P"), review_void=1, review_void_models=["kimi-k3"]))
    landing.land_reviewer_verdict("R")
    assert started == [] and bridge.module.recall_goal("P")["review_stop"]
    i18n = landing._i18n
    assert notes == [("P", i18n.t("review.reviewer.max_steps", rcid="R", tail=i18n.t("review.reviewer.max_steps_none")))]


def test_the_next_reviewers_brief_carries_the_last_run_when_the_head_is_the_same(bridge, monkeypatch):
    import rigcore.review.start as start
    import rigcore.review.spent as spent
    carried = {spent.CARRIED_KEY: {"head": "h1", "call": "tests kontrl TaskChatTest", "exit_code": 1, "output": "Tests: 1 failed"}}
    for head, expect in (("h1", True), ("h2", False)):
        made = {}
        monkeypatch.setattr(start, "review_refused", lambda *a, **k: "")
        monkeypatch.setattr(start._records, "recall_goal", lambda cid: dict({"task": "x", "branch": "task/x"}, **carried))
        monkeypatch.setattr(start._records, "save_goal", lambda cid, row: None)
        monkeypatch.setattr(start._records, "update_goal", lambda cid, fn: None)
        monkeypatch.setattr(start._git, "branch_head", lambda cid, project, head=head: head)
        monkeypatch.setattr(start._independence, "pick_for_task", lambda cid, row, **k: {"lane": "review", "reason": "i", "author_model": "m", "author_source": "s"})
        monkeypatch.setattr(start._git, "ensure_task_tree", lambda *a: (True, ""))
        monkeypatch.setattr(start._git, "task_home", lambda cid, row=None: "")
        monkeypatch.setattr(start._revtree, "ensure", lambda cid, projects, branch: ("/workspace/.worktrees/rev/x", ""))
        monkeypatch.setattr(start._git, "base_branch_name", lambda p: "master")
        monkeypatch.setattr(start._static, "_bundle_task_file_text", lambda cid, projects: "")
        monkeypatch.setattr(start._dispatch, "start_conversation", lambda brief, **kw: made.update(brief=brief) or {"id": "r1", "rig_lane": "review"})
        monkeypatch.setattr(start._canvas, "oh_get", lambda *a, **k: {})
        assert start.start_reviewer("P", [], "task/x", "t") == "r1"
        assert ("tests kontrl TaskChatTest" in made["brief"] and "Do not run that call again" in made["brief"]) is expect
        assert made["brief"].startswith("You review branch task/x")


# ------------------------------------------------------------------------------------------------------ 4. the loop runs both passes

def test_the_loop_runs_the_reviewer_pace_pass_and_the_repeated_test_guard():
    import inspect
    import rigcore.loop as loop
    fast = inspect.getsource(loop._fast_passes).replace("\r\n", "\n")
    assert '_guard("review pace:", 100, _reviewpace.pace_reviewers' in fast
    assert fast.index("_reviewpace.pace_reviewers") < fast.index("collect_reviewer_verdicts"), "paced before a verdict is collected"
    run = inspect.getsource(loop._watch_run).replace("\r\n", "\n")
    assert 'if fresh and status == "running":\n        _guard("repeat tests:", 140, _testloop.nudge_repeated_tests, *p.ids, evs)' in run


def test_the_new_texts_are_in_the_catalogues_a_model_reads_and_a_person_reads():
    import rigcore.common.i18n as i18n
    for key in ("budget_hint_reviewer", "loop_tail_reviewer", "review_prior_test"):
        assert key in i18n.MODEL_KEYS and key in i18n.MSG_EN and key not in i18n.MSG_UK
    for key in ("nudge.reviewer_budget_told", "nudge.tests_repeated", "review.reviewer.max_steps", "review.reviewer.max_steps_new",
                "review.reviewer.max_steps_none"):
        assert i18n.t(key, pct=1, count=1, rcid="r", tail="t", new="n") != key, "%s is in the catalogue (en and uk are kept in step by test_user_text_catalogue)" % key
