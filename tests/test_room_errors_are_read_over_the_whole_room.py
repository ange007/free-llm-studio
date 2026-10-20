"""rig-records-2026-10-13-room-outcome-audit-reads-only-the-newest-event, second half: the audit read the room's END (`rigcore.common.lastevent`) and so never
saw what went wrong on the way - five rejected tool calls before a step limit are one last event. `rigcore.common.roomerrors` groups every error of the whole room
by event kind, tool and message prefix, counts them, and keeps the tool list a "Tool 'X' not found" error carries; the audit records it on the task's mark.
The shapes are the three rooms measured on 2026-10-18 (a1fa90f1, daf6e88a, 180df90e), text trimmed."""
import json

import conftest  # noqa: F401
from rigcore.common import lastevent, roomerrors


def agent_error(tool, text, stamp):
    return {"kind": "AgentErrorEvent", "source": "agent", "tool_name": tool, "error": text, "timestamp": stamp,
            "classification": {"kind": "agent_action", "retryable": True, "user_action": "retry"}}


def steps_error(limit, stamp):
    return {"kind": "ConversationErrorEvent", "source": "environment", "code": "MaxIterationsReached", "timestamp": stamp,
            "detail": "Agent reached maximum iterations limit (%d)." % limit,
            "classification": {"kind": "agent_action", "retryable": False, "user_action": "none"}}


THINK_MISSING = "Error validating tool 'think': 1 validation error for ThinkAction\nthought\n  Field required [type=missing, input_value={}, input_type=dict]"
VALIDATE_LIST = "Error validating tool 'validate_code': 1 validation error for MCPValidateCodeAction\npaths\n  Input should be a valid list [type=list_type]"
GOAL = {"kind": "ConversationStateUpdateEvent", "key": "goal", "value": "x", "timestamp": "2026-10-18T14:12:58.45"}
ACTION = {"kind": "ActionEvent", "timestamp": "2026-10-18T14:12:59"}

# a1fa90f1: five tool-validation errors, no end error
VALIDATION_ROOM = [agent_error("think", THINK_MISSING, "2026-10-18T13:00:19"), ACTION, agent_error("think", THINK_MISSING, "2026-10-18T13:17:45")] + [
    agent_error("validate_code", VALIDATE_LIST.replace("1 validation error", "%d validation error%s" % (n, "s" if n > 1 else "")), "2026-10-18T13:44:%02d" % (30 + n)) for n in (1, 1, 2)]

# daf6e88a: file_editor validation x3 (two shapes), a run_unit_spec validation, the step limit (500) and a goal update after it
STEP_LIMIT_ROOM = [
    agent_error("file_editor", "Error validating tool 'file_editor': 1 validation error for FileEditorAction\nview_range\n  Input should be a valid list", "2026-10-18T03:49:21"),
    agent_error("file_editor", "Error validating tool 'file_editor': Unterminated string starting at: line 1 column 293 (char 292). Arguments: unparseable JSON", "2026-10-18T07:04:07"),
    agent_error("file_editor", "Error validating tool 'file_editor': 1 validation error for FileEditorAction\ncommand\n  Input should be 'view'", "2026-10-18T14:43:55"),
    agent_error("serverkit_run_unit_spec", "Error validating tool 'serverkit_run_unit_spec': 1 validation error for MCPServerkitRunUnitSpecAction\nspec\n  Field required", "2026-10-18T16:29:44"),
    steps_error(500, "2026-10-18T16:43:27"), GOAL]

# 180df90e: a tool that does not exist, a think validation error, and the step limit (80)
NOT_FOUND_ROOM = [
    agent_error("invoke", "Tool 'invoke' not found. Available: ['terminal', 'submit_review_v2', 'finish', 'think', 'run_tests', 'run_unit_spec', 'validate_code']", "2026-10-18T13:18:22"),
    steps_error(80, "2026-10-18T14:12:58"),
    agent_error("think", "Error validating tool 'think': 1 validation error for ThinkAction\ncommand\n  Extra inputs are not permitted", "2026-10-18T14:33:31")]


def test_five_validation_errors_are_grouped_by_tool_and_counted():
    got = roomerrors.summarise(VALIDATION_ROOM)
    assert got["total"] == 5 and got["kinds"] == {"AgentErrorEvent": 5}
    assert got["tools"] == {"think": 2, "validate_code": 3}
    by_tool = {item["tool"]: item for item in got["groups"]}
    assert by_tool["think"]["count"] == 2 and by_tool["validate_code"]["count"] == 3, "the validation-error counts (1 vs 2) are not part of the prefix"
    assert [item["tool"] for item in got["groups"]] == ["validate_code", "think"], "most frequent first"
    assert by_tool["think"]["first"] == "2026-10-18T13:00:19" and by_tool["think"]["last"] == "2026-10-18T13:17:45"
    assert by_tool["think"]["retryable"] is True and got["missing_tools"] == {}


def test_a_step_limit_is_told_apart_by_the_panels_fail_kind_and_its_number_is_not_in_the_prefix():
    got = roomerrors.summarise(STEP_LIMIT_ROOM)
    assert got["total"] == 5 and got["kinds"] == {"AgentErrorEvent": 4, "ConversationErrorEvent": 1}
    assert got["fail_kinds"] == {"other": 4, "max_steps": 1}
    assert got["tools"] == {"file_editor": 3, "serverkit_run_unit_spec": 1}
    end = [item for item in got["groups"] if item["event"] == "ConversationErrorEvent"][0]
    assert end["fail_kind"] == "max_steps" and end["retryable"] is False and end["tool"] == ""
    assert "500" not in end["prefix"] and "limit (N)" in end["prefix"]
    other = roomerrors.summarise(NOT_FOUND_ROOM)
    assert [item["prefix"] for item in other["groups"] if item["fail_kind"] == "max_steps"] == [end["prefix"]], "limit 80 and limit 500 are one prefix"


def test_a_tool_that_was_not_found_carries_its_name_and_the_tool_list():
    got = roomerrors.summarise(NOT_FOUND_ROOM)
    assert got["missing_tools"] == {"invoke": 1}
    assert got["available"] == ["terminal", "submit_review_v2", "finish", "think", "run_tests", "run_unit_spec", "validate_code"]
    missing = [item for item in got["groups"] if item["tool"] == "invoke"][0]
    assert missing["prefix"] == "Tool 'invoke' not found.", "the list is not part of the prefix"
    assert roomerrors.short(got).endswith("no tool: invoke")


def test_the_whole_room_is_read_where_the_end_reader_sees_one_event():
    """`lastevent` is unchanged - the panel's cause of death is the max-iterations error - and `roomerrors` counts what lastevent cannot."""
    newest_first = list(reversed(STEP_LIMIT_ROOM))
    assert lastevent.last_error_event(newest_first)["code"] == "MaxIterationsReached"
    assert roomerrors.summarise(newest_first)["total"] == 5, "order does not matter"
    moved_on = [ACTION] + list(reversed(VALIDATION_ROOM))
    assert lastevent.last_error_event(moved_on) is None, "the room moved past its errors: no ending error"
    assert roomerrors.summarise(moved_on)["total"] == 5, "and the five are still what happened to it"


def test_a_room_without_errors_has_nothing_to_record():
    for events in ([], None, [ACTION, GOAL]):
        got = roomerrors.summarise(events)
        assert got["total"] == 0 and got["groups"] == [] and got["tools"] == {} and got["missing_tools"] == {}
        assert roomerrors.compact(got) == {} and roomerrors.short(got) == ""


def test_a_key_in_an_error_is_masked_in_what_is_kept():
    key = "sk-" + "a1B2c3D4e5F6g7H8"
    got = roomerrors.summarise([agent_error("terminal", "Error validating tool 'terminal': bad header Bearer %s sent" % key, "2026-10-18T01:00:00")])
    assert key not in json.dumps(got) and "•••" in got["groups"][0]["prefix"]


def test_a_compact_summary_keeps_the_top_groups_and_json_serialises():
    kept = roomerrors.compact(roomerrors.summarise(STEP_LIMIT_ROOM + NOT_FOUND_ROOM + VALIDATION_ROOM), top=3)
    assert kept["total"] == 13 and len(kept["top"]) == 3 and kept["missing_tools"] == ["invoke"] and kept["truncated"] is False
    assert set(kept["top"][0]) == {"event", "tool", "fail_kind", "prefix", "count"}
    assert json.loads(json.dumps(kept)) == kept


# --- the audit: the reader of the canvas, and the record on a task's mark

def filler(count):
    return [{"kind": "ActionEvent", "timestamp": "2026-10-18T12:00:00"} for _ in range(count)]


def pager(log, size=2, seen=None):
    """A stand-in for `call`: the canvas's paged `events/search`, which ignores `kind__eq` (tests/test_fetch_events.py) and so answers every kind."""
    def call(url, method="GET", body=None, timeout=0):
        assert "/events/search?" in url and "kind__eq" not in url
        if seen is not None:
            seen.append(url)
        start = int(url.split("page_id=")[1]) if "page_id=" in url else 0
        more = start + size < len(log)
        return {"items": log[start:start + size], "next_page_id": str(start + size) if more else None}
    return call


def test_the_audit_pages_through_the_whole_log_and_keeps_both_error_kinds(room_outcome_audit):
    m, seen = room_outcome_audit, []
    m.call = pager(filler(3) + STEP_LIMIT_ROOM[:2] + filler(2) + STEP_LIMIT_ROOM[2:], seen=seen)
    got = m.room_errors("c" * 32)
    assert got["total"] == 5 and got["truncated"] is False and got["fail_kinds"] == {"other": 4, "max_steps": 1}
    assert len(seen) == 6 and sum("page_id=" in url for url in seen) == 5, "eleven events, two a page: six calls, each after the first by page id"


def test_a_read_that_fails_part_way_is_no_summary_not_a_partial_one(room_outcome_audit):
    m = room_outcome_audit
    good = pager(VALIDATION_ROOM)

    def call(url, method="GET", body=None, timeout=0):
        if "page_id=" in url:
            raise OSError("canvas down")
        return good(url)
    m.call = call
    assert m.room_errors("c" * 32) is None


def test_a_log_past_the_read_cap_says_so(room_outcome_audit):
    m = room_outcome_audit
    m.call = pager([agent_error("think", THINK_MISSING, "2026-10-18T13:00:%02d" % n) for n in range(6)], size=2)
    m.ERROR_PAGES = 2
    got = m.room_errors("c" * 32)
    assert got["truncated"] is True and got["total"] == 4
    exact = m.room_errors("c" * 32, pages=3)
    assert exact["truncated"] is False and exact["total"] == 6, "a log that ends on the last page allowed is not truncated"


def test_a_mark_carries_the_errors_of_the_whole_room(room_outcome_audit):
    m = room_outcome_audit
    m.call = pager(NOT_FOUND_ROOM[:1] + filler(3) + NOT_FOUND_ROOM[1:] + [GOAL])
    m.save = lambda data: None
    known = {"told": {}}
    m.note_verdict(known, "t", "kontrl", "c" * 32, "code", {"kind": "unknown", "why": "no goal record", "claim": ""}, 0)
    mark = known["told"]["t"]
    assert mark["kind"] == "unknown" and mark["errors"]["total"] == 3
    assert mark["errors"]["missing_tools"] == ["invoke"] and mark["errors"]["fail_kinds"] == {"other": 2, "max_steps": 1}


def test_an_unread_room_leaves_the_mark_without_errors_and_a_clean_one_too(room_outcome_audit):
    m = room_outcome_audit
    m.save = lambda data: None
    for answer in (None, roomerrors.summarise([ACTION])):
        m.room_errors = lambda cid, pages=None, answer=answer: answer
        known = {"told": {}}
        m.note_verdict(known, "t", "kontrl", "c" * 32, "code", {"kind": "unknown", "why": "w", "claim": ""}, 0)
        assert "errors" not in known["told"]["t"]


def test_the_command_line_prints_the_summaries_and_writes_nothing(room_outcome_audit, capsys):
    m = room_outcome_audit
    m.call = pager(VALIDATION_ROOM[:1])
    assert m.print_room_errors(["c" * 32]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["c" * 32]["total"] == 1
    m.room_errors = lambda cid, pages=None: None
    assert m.print_room_errors(["d" * 32]) == 1


def test_a_missing_test_tool_far_into_the_log_still_raises_the_notice(room_outcome_audit):
    """The audit asked the canvas for `kind__eq=AgentErrorEvent&limit=5`; the canvas ignores the filter, so it read the first five events of any kind and never saw an error."""
    m, sent = room_outcome_audit, []
    m.call = pager(filler(150) + [agent_error("run_npm_script", "Tool 'run_npm_script' not found. Available: ['terminal', 'finish']", "2026-10-18T12:30:00")], size=100)
    m.rig_notify = lambda text, *a, **kw: sent.append(kw)
    m.save = lambda data: None
    rooms = [{"id": "w1", "execution_status": "running", "tags": {"task": "t", "agentprofile": "default"}}]
    m.report_rooms_without_test_tools(rooms, {})
    assert len(sent) == 1 and sent[0]["room"] == "w1" and sent[0]["urgent"] is True
